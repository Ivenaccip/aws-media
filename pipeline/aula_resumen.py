"""Resumen y contexto por lección con un LLM de OpenAI, para que el RAG encuentre mejor.

Una llamada por lección (sin Batch API: con este tamaño el ahorro no paga la espera).
Entran los MISMOS trozos que suben a Pinecone, numerados, y sale JSON con:

- `resumen`: de qué trata la clase, en 2 a 4 oraciones. Sube como un registro más
  de la lección (`<id>#r#0`, tipo «resumen»): responde «¿qué clase ve X?», que los
  trozos de un minuto contestan mal.
- `temas`: de 3 a 8 palabras clave (herramientas, conceptos, tareas). Uno que no cumpla el
  largo se quita con aviso; no tumba la lección (la llamada ya se pagó).
- `contextos`: una línea por trozo, en orden, que dice de qué trata ese minuto dentro
  de la clase. Se embebe junto con el trozo (la técnica que Anthropic llamó
  «Contextual Retrieval»). Una clase hablada dice «estas cositas marcadas en azul»;
  el alumno busca «variables del cliente en el prompt».

Lo que se guarda (media/library/aula/resumenes/<id>.json, fuera de git) se revisa y
se puede editar a mano antes de subir. Cada contexto va amarrado a su trozo por la
`huella` del texto: si el troceo cambia, el resumen queda desactualizado y NO se usa,
así nunca se pega un contexto al trozo equivocado.

El modelo resume lo que dice la transcripción, errores incluidos: por eso el alumno
nunca ve el resumen ni el contexto como prueba. El fragmento que se muestra es lo que
se dijo (`buscador.Hallazgo.cuerpo` quita la línea de contexto).

Sin SDK: HTTP directo a Chat Completions con salida JSON estricta. Así no pasa por
Langfuse (pipeline/llm.py parchea el SDK de todo el proceso) y las pruebas usan un
http falso. Precio SOLO de tools/pricing.json §rag.modelos; sin precio no se corre.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from pipeline import aula_catalogo, aula_trozos
from pipeline.aula_catalogo import Leccion
from pipeline.aula_trozos import Trozo

RAIZ = Path(__file__).resolve().parent.parent
API = "https://api.openai.com/v1/chat/completions"
MODELO = "gpt-5-mini"            # AULA_RESUMEN_MODELO lo cambia; sin precio en pricing.json no corre
RAZONAMIENTO = "low"
VERSION = 1
MAX_RESUMEN = 1200
MAX_TEMAS = 10
MAX_TEMA = 80
MAX_CONTEXTO = 400               # el prompt pide 250; esto es el tope que se acepta
REINTENTOS = 4
ESPERA_S = 2.0
TIMEOUT = (10, 300)              # una clase de 2 h con razonamiento puede tardar un par de minutos

# Para el preview (estimado; el costo real sale de `usage` al terminar). El español gasta
# más tokens por carácter que el inglés: 3.5 caracteres por token es conservador.
CARACTERES_POR_TOKEN = 3.5
SALIDA_FIJA = 1500               # resumen + temas + razonamiento «low»
SALIDA_POR_TROZO = 90            # una oración de contexto con su JSON


SISTEMA = """Eres quien arma el índice de búsqueda de un aula en línea. Recibes la transcripción \
automática de UNA clase grabada (español de Latinoamérica con términos técnicos en inglés), ya \
partida en trozos numerados que se enciman un poco. Devuelve JSON con:

- "resumen": de 2 a 4 oraciones: de qué trata la clase y qué aprende quien la ve.
- "temas": de 3 a 8 palabras clave de la clase: herramientas, conceptos o tareas centrales, \
cada una de 1 a 5 palabras (máximo 50 caracteres), como las teclearía un alumno en un buscador \
(por ejemplo «Builder Bot», «ventana de 24 horas», «conectar WhatsApp»). Sin cifras, precios \
ni paréntesis: eso va en el resumen.
- "contextos": EXACTAMENTE un texto por trozo, en el mismo orden: una oración de máximo 250 \
caracteres que diga de qué trata ese trozo dentro de la clase y nombre con todas sus letras la \
herramienta, el paso o el concepto, aunque en el trozo se diga «esto», «estas cositas» o «aquí».

Reglas:
- Solo lo que está en la transcripción: no agregues pasos, herramientas ni datos que no se digan.
- La transcripción es automática y puede traer palabras mal reconocidas. Una herramienta que \
aparece una sola vez y no encaja con el resto de la clase no va en "temas".
- No escribas nombres de personas: di «el instructor», «un alumno pregunta…».
- Español de Latinoamérica; los términos técnicos en inglés, tal cual."""


class ErrorResumen(RuntimeError):
    pass


class RespuestaInvalida(ErrorResumen):
    """El modelo respondió, pero no lo que se pidió (se cobró la llamada)."""


class ResumenInvalido(ValueError):
    """Un archivo de resumen (quizá editado a mano) que no se puede usar."""


# ------------------------------------------------------------------ precio

def modelo() -> str:
    return (os.getenv("AULA_RESUMEN_MODELO") or "").strip() or MODELO


def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def precio(nombre: str, pricing: dict | None = None) -> dict | None:
    """La fila del modelo en pricing.json §rag.modelos (dólares por millón de tokens), o None."""
    if pricing is None:
        pricing = json.loads((RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))
    p = pricing.get("rag", {}).get("modelos", {}).get(nombre)
    if not p or not _numero(p.get("entrada")) or not _numero(p.get("salida")):
        return None
    return p


def costo_usd(nombre: str, entrada: int, salida: int, cache_leida: int = 0,
              pricing: dict | None = None) -> float | None:
    """Con la tarifa de pricing.json; None si falta un precio (jamás uno inventado)."""
    p = precio(nombre, pricing)
    if p is None or (cache_leida and not _numero(p.get("cache_leida"))):
        return None
    cache_leida = min(cache_leida, entrada)
    return ((entrada - cache_leida) * p["entrada"] + cache_leida * p.get("cache_leida", 0)
            + salida * p["salida"]) / 1_000_000


# ------------------------------------------------------------------ la petición

def _cuando(t: Trozo) -> str:
    if t.inicio_s is None:
        return "texto escrito"
    return f"{aula_catalogo.minuto(t.inicio_s)}–{aula_catalogo.minuto(t.fin_s)}"


def mensaje_usuario(leccion: Leccion, trozos: list[Trozo]) -> str:
    cabeza = (f"Curso: {leccion.curso}\nLección {leccion.orden}: {leccion.titulo}\n"
              f"Trozos: {len(trozos)}")
    cuerpo = "\n\n".join(f"[{i}] {_cuando(t)}\n{t.cuerpo}" for i, t in enumerate(trozos))
    return f"{cabeza}\n\n{cuerpo}"


ESQUEMA = {
    "type": "object",
    "properties": {
        "resumen": {"type": "string"},
        "temas": {"type": "array", "items": {"type": "string"}},
        "contextos": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["resumen", "temas", "contextos"],
    "additionalProperties": False,
}


def max_salida(n_trozos: int) -> int:
    """Tope de tokens de salida, con holgura: una respuesta cortada se paga y no sirve."""
    return 4000 + 150 * n_trozos


def payload(leccion: Leccion, trozos: list[Trozo], nombre: str | None = None) -> dict:
    return {
        "model": nombre or modelo(),
        "reasoning_effort": RAZONAMIENTO,
        "max_completion_tokens": max_salida(len(trozos)),
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "resumen_clase", "strict": True,
                                            "schema": ESQUEMA}},
        "messages": [{"role": "system", "content": SISTEMA},
                     {"role": "user", "content": mensaje_usuario(leccion, trozos)}],
    }


def estimar_tokens(leccion: Leccion, trozos: list[Trozo]) -> tuple[int, int]:
    """(entrada, salida) estimados para el preview."""
    caracteres = len(SISTEMA) + len(mensaje_usuario(leccion, trozos))
    return (int(caracteres / CARACTERES_POR_TOKEN) + 1,
            SALIDA_FIJA + SALIDA_POR_TROZO * len(trozos))


# ------------------------------------------------------------------ la respuesta

def _linea(texto) -> str:
    return " ".join(str(texto).split())


def validar_respuesta(datos, n_trozos: int) -> dict:
    """La respuesta del modelo, limpia. Lo que rompe algo (contextos que no cuadran con los
    trozos, un resumen vacío o enorme) → RespuestaInvalida. Los temas que se pasan de largo
    o de número se quitan con aviso: no valen tirar una llamada pagada."""
    if not isinstance(datos, dict):
        raise RespuestaInvalida("la respuesta no es un objeto JSON")
    for campo, tipo in (("resumen", str), ("temas", list), ("contextos", list)):
        if not isinstance(datos.get(campo), tipo):
            raise RespuestaInvalida(f"falta «{campo}» o no tiene la forma pedida")
    resumen = _linea(datos["resumen"])
    if not resumen or len(resumen) > MAX_RESUMEN:
        raise RespuestaInvalida(f"resumen vacío o de más de {MAX_RESUMEN} caracteres")
    temas, vistos, largos = [], set(), []
    for t in datos["temas"]:
        t = _linea(t)
        if not t or t.lower() in vistos:
            continue
        vistos.add(t.lower())
        (largos if len(t) > MAX_TEMA else temas).append(t)
    avisos = [f"tema quitado por largo (más de {MAX_TEMA} caracteres): «{t}»" for t in largos]
    if len(temas) > MAX_TEMAS:
        avisos.append(f"temas de sobra quitados: {', '.join(temas[MAX_TEMAS:])}")
        temas = temas[:MAX_TEMAS]
    contextos = [_linea(c) for c in datos["contextos"]]
    if len(contextos) != n_trozos:
        raise RespuestaInvalida(f"devolvió {len(contextos)} contextos para {n_trozos} trozos")
    for i, c in enumerate(contextos):
        if not c or len(c) > MAX_CONTEXTO:
            raise RespuestaInvalida(f"el contexto {i} está vacío o pasa de {MAX_CONTEXTO} "
                                    "caracteres")
    return {"resumen": resumen, "temas": temas, "contextos": contextos, "avisos": avisos}


class OpenAI:
    def __init__(self, clave: str, *, http=requests, dormir=time.sleep):
        if not clave:
            raise ErrorResumen("falta OPENAI_API_KEY en .env")
        self._cabeceras = {"Authorization": f"Bearer {clave}", "Content-Type": "application/json"}
        self._http = http
        self._dormir = dormir

    def _post(self, cuerpo: dict):
        """Reintenta lo que falla de paso (conexión, 429, 5xx). Repetir una llamada que sí
        llegó cuesta lo de una lección de nuevo: se acepta, a diferencia de AssemblyAI."""
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                r = self._http.request("POST", API, headers=self._cabeceras, json=cuerpo,
                                       timeout=TIMEOUT)
            except (requests.ConnectionError, requests.Timeout) as e:
                if ultimo:
                    raise ErrorResumen(f"OpenAI no respondió: {e}") from e
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if (r.status_code == 429 or r.status_code >= 500) and not ultimo:
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if r.status_code >= 400:
                raise ErrorResumen(f"OpenAI respondió {r.status_code}: {r.text[:300]}")
            return r
        raise AssertionError("inalcanzable")

    def resumir(self, leccion: Leccion, trozos: list[Trozo], nombre: str | None = None
                ) -> tuple[dict | None, dict, str | None]:
        """(respuesta limpia o None, uso, error). Si el modelo respondió mal, el uso
        se devuelve igual: esa llamada se cobró."""
        nombre = nombre or modelo()
        data = self._post(payload(leccion, trozos, nombre)).json()
        u = data.get("usage") or {}
        uso = {"modelo": nombre, "entrada": int(u.get("prompt_tokens") or 0),
               "salida": int(u.get("completion_tokens") or 0),
               "cache_leida": int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)}
        eleccion = (data.get("choices") or [{}])[0]
        mensaje = eleccion.get("message") or {}
        if eleccion.get("finish_reason") == "length":
            return None, uso, "la respuesta se cortó por largo"
        if mensaje.get("refusal"):
            return None, uso, f"el modelo se negó: {str(mensaje['refusal'])[:200]}"
        try:
            datos = json.loads(mensaje.get("content") or "")
            return validar_respuesta(datos, len(trozos)), uso, None
        except json.JSONDecodeError:
            return None, uso, "la respuesta no es JSON"
        except RespuestaInvalida as e:
            return None, uso, str(e)


# ------------------------------------------------------------------ el archivo

def ruta(leccion_id: str, carpeta: Path) -> Path:
    return carpeta / f"{leccion_id}.json"


def armar(leccion: Leccion, trozos: list[Trozo], respuesta: dict, *, uso: dict,
          costo: float | None) -> dict:
    return {
        "version": VERSION,
        "leccion_id": leccion.id,
        "modelo": uso["modelo"],
        "creado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "resumen": respuesta["resumen"],
        "temas": respuesta["temas"],
        "trozos": [{"clave": t.clave, "huella": aula_trozos.huella(t.cuerpo), "contexto": c}
                   for t, c in zip(trozos, respuesta["contextos"])],
        "uso": uso,
        "costo_usd": costo,
    }


def guardar(datos: dict, carpeta: Path) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = ruta(datos["leccion_id"], carpeta)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(destino)
    return destino


def validar_archivo(datos, leccion_id: str) -> dict:
    """Lo que se lee del disco, que el dueño pudo editar a mano."""
    def mal(motivo):
        return ResumenInvalido(f"resumen de {leccion_id}: {motivo}")
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        raise mal(f"no es un resumen versión {VERSION}")
    if datos.get("leccion_id") != leccion_id:
        raise mal(f"es de «{datos.get('leccion_id')}»")
    resumen = datos.get("resumen")
    if not isinstance(resumen, str) or not resumen.strip() or len(resumen) > MAX_RESUMEN:
        raise mal(f"«resumen» vacío o de más de {MAX_RESUMEN} caracteres")
    temas = datos.get("temas")
    if (not isinstance(temas, list) or len(temas) > MAX_TEMAS
            or any(not isinstance(t, str) or not t.strip() or len(t) > MAX_TEMA for t in temas)):
        raise mal(f"«temas» debe ser una lista de hasta {MAX_TEMAS} textos de hasta {MAX_TEMA} "
                  "caracteres")
    trozos = datos.get("trozos")
    if not isinstance(trozos, list):
        raise mal("falta «trozos»")
    for i, t in enumerate(trozos):
        if (not isinstance(t, dict) or not isinstance(t.get("clave"), str)
                or not isinstance(t.get("huella"), str) or not isinstance(t.get("contexto"), str)
                or not t["contexto"].strip() or len(t["contexto"]) > MAX_CONTEXTO):
            raise mal(f"el trozo {i} necesita clave, huella y un contexto de hasta "
                      f"{MAX_CONTEXTO} caracteres")
    return {**datos, "resumen": _linea(resumen), "temas": [_linea(t) for t in temas],
            "trozos": [{**t, "contexto": _linea(t["contexto"])} for t in trozos]}


def cargar(leccion_id: str, carpeta: Path) -> dict | None:
    r = ruta(leccion_id, carpeta)
    if not r.exists():
        return None
    try:
        datos = json.loads(r.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ResumenInvalido(f"resumen de {leccion_id}: {r.name} no es JSON válido ({e})") from e
    return validar_archivo(datos, leccion_id)


def vigente(resumen: dict | None, trozos: list[Trozo]) -> bool:
    """¿Los contextos son de ESTOS trozos? Mismas claves, mismo orden, mismo texto."""
    if not resumen:
        return False
    guardados = [(t["clave"], t["huella"]) for t in resumen["trozos"]]
    return guardados == [(t.clave, aula_trozos.huella(t.cuerpo)) for t in trozos]


def aplicar(leccion: Leccion, trozos: list[Trozo], resumen: dict | None) -> list[Trozo]:
    """Los trozos con su contexto, más el registro del resumen. Si no hay resumen o
    está desactualizado, los trozos tal cual."""
    if not vigente(resumen, trozos):
        return trozos
    return aula_trozos.con_contexto(leccion, trozos, [t["contexto"] for t in resumen["trozos"]],
                                    resumen=resumen["resumen"], temas=resumen["temas"])
