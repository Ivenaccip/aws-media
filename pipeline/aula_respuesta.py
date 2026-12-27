"""«Pregúntale a la clase» redacta la respuesta (pedido del dueño, 24 dic 2026).

Antes (y todavía con el interruptor apagado): Pinecone + rerank y los umbrales de `AULA_UMBRALES`,
sin IA (`pipeline/aula_pregunta.py`). Con `AULA_PREGUNTA_IA=1` (lo pone el CDK desde
`infra/entornos.py`, `pregunta_ia`): la búsqueda trae los fragmentos más parecidos SIN el rerank de
Pinecone, y el modelo de COI (`coi.modelo()`, razonamiento «low», sin trazas) los lee y contesta
en párrafos con citas. Lo usan el API (`server/os_pregunta_api.py`) y la medición
(`tools/medir_pregunta.py`).

**Contesta siempre** (decisión del dueño, 24 dic 2026): primero con las clases y, si no alcanzan,
con conocimiento general del modelo. Un párrafo con citas sale de las clases; uno con `citas: []`
es conocimiento general. Si la pregunta no es de los temas de la comunidad, `fuera_de_tema` y una
línea fija del servidor, sin contestar.

El contrato del 200:

    {"cobertura": "alta" | "parcial" | "ninguna",
     "fuera_de_tema": bool,
     "respuesta": {"parrafos": [{"texto", "citas": [1, 2]}]},     ← nunca null en un 200
     "fuentes": [{"n", "leccion_id", "curso", "titulo", "url", "inicio_s", "fragmento"}],
     "mejor", "otras", "ruta", "antes"}      ← los de siempre, armados con las fuentes citadas

Reglas que viven aquí y no en el prompt:

- **Lo que se muestra de las clases sale del catálogo y del fragmento, nunca del modelo:** el
  modelo solo devuelve párrafos con los NÚMEROS de los fragmentos que cita. Título, curso, liga,
  minuto y fragmento los pone el servidor. Las ligas que escriba el modelo se quitan del texto.
- **Citas que existen:** una cita a un número que no se entregó se tira; el párrafo se queda, y
  si ya no le queda ninguna cita se muestra como conocimiento general.
- **La cobertura la fija el servidor** con las citas válidas y lo que dijo el modelo: «ninguna»
  si no queda ninguna cita (y `fuentes` vacía); «parcial» si hay citas y además párrafos de
  conocimiento general, o si el modelo dijo «parcial» o «ninguna»; «alta» si no.
- **Las fuentes se renumeran** 1, 2, 3… en el orden en que se citan por primera vez, y las citas de
  los párrafos con ellas: el front no ve los números internos.
- **La pregunta y los fragmentos son datos:** van al modelo como UN JSON (`mensaje`), así un
  fragmento no puede cerrar su bloque y hacerse pasar por instrucciones; el prompt lo dice y el
  servidor no confía en lo que vuelva (salida estructurada + todo lo de arriba).
- Nada de esto guarda ni registra la pregunta ni la respuesta.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from pipeline import aula_catalogo, aula_pregunta, coi, llm
from pipeline.aula_catalogo import Familia, Leccion
from pipeline.buscador import Hallazgo

K = 20                       # fragmentos que se piden a Pinecone, sin rerank
MAX_SALIDA_TOKENS = 2000     # incluye el razonamiento «low»; la respuesta mide unos 300
MAX_PARRAFOS = 4
MAX_FALLOS_DIARIOS = 20      # «fuera de tema» y fallos del modelo por persona y día de México
COBERTURAS = ("alta", "parcial", "ninguna")
# Lo que se muestra con `fuera_de_tema`: fijo, del servidor (así el modelo no contesta por ahí).
FUERA_DE_TEMA = ("Esa pregunta no es de los temas de la comunidad (inteligencia artificial, "
                 "negocio, marketing y herramientas digitales), así que aquí no la contesto. "
                 "Pregúntame algo de esos temas y con gusto te ayudo.")

# El plazo: la Lambda corta a 29 s y la puerta a 30. Moderación + búsqueda + modelo caben en
# PRESUPUESTO_S; el modelo se lleva lo que sobre (hasta PLAZO_MODELO_S) y se guarda MARGEN_S para
# sumar el uso, anotar el costo y responder.
PRESUPUESTO_S = 27.0
PLAZO_BUSQUEDA_S = 8.0
PLAZO_MODELO_S = 18.0
MIN_MODELO_S = 4.0
MARGEN_S = 3.0

_CITA_EN_TEXTO = re.compile(r"\s*\[\s*\d+(?:\s*[,;y]\s*\d+)*\s*\]")
_LIGA = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# La pantalla pinta texto plano: las negritas de Markdown saldrían como asteriscos.
_NEGRITAS = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]")

ESQUEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "respuesta_de_la_clase",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["fuera_de_tema", "cobertura", "parrafos"],
            "properties": {
                "fuera_de_tema": {"type": "boolean"},
                "cobertura": {"type": "string", "enum": list(COBERTURAS)},
                "parrafos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["texto", "citas"],
                        "properties": {
                            "texto": {"type": "string"},
                            "citas": {"type": "array", "items": {"type": "integer"}},
                        },
                    },
                },
            },
        },
    },
}


class SalidaInvalida(ValueError):
    """Lo que devolvió el modelo no es el JSON del formato, o no trae nada que mostrar: no se
    entrega y cuenta como fallo."""


@dataclass(frozen=True)
class Redaccion:
    """Lo que queda de la salida del modelo después de validarla."""
    cobertura: str
    parrafos: list[dict]             # [{"texto", "citas"}], con las citas ya renumeradas
    citados: list["Fragmento"]       # citados[i] es la fuente n = i + 1
    fuera_de_tema: bool = False


def encendida() -> bool:
    """El interruptor del entorno (`AULA_PREGUNTA_IA`, lo pone el CDK). Apagado = como antes."""
    return (os.getenv("AULA_PREGUNTA_IA") or "").strip() == "1"


def instrucciones() -> str:
    """`prompts/pregunta_system.md` (o su versión en Langfuse con `LANGFUSE_PROMPTS=1`)."""
    from pipeline.config import load_prompt
    return str(load_prompt("pregunta_system"))


@dataclass(frozen=True)
class Fragmento:
    n: int
    hallazgo: Hallazgo
    leccion: Leccion


def fragmentos(hallazgos: list[Hallazgo], catalogo: dict[str, Leccion]) -> list[Fragmento]:
    """Los fragmentos que lee el modelo, numerados desde 1 en el orden de la búsqueda: solo lo que
    se dijo (sin los resúmenes de lección), de lecciones que siguen en el catálogo y visibles, y
    con texto."""
    elegidos: list[Fragmento] = []
    for h in hallazgos:
        l = catalogo.get(h.leccion_id)
        if l is None or not l.visible or h.es_resumen or not h.cuerpo.strip():
            continue
        elegidos.append(Fragmento(len(elegidos) + 1, h, l))
        if len(elegidos) == K:
            break
    return elegidos


def mensaje(pregunta: str, frags: list[Fragmento]) -> str:
    """Lo que va como mensaje del usuario: UN JSON con la pregunta y los fragmentos."""
    return json.dumps({
        "pregunta": pregunta,
        "fragmentos": [{"n": f.n, "curso": f.leccion.curso, "leccion": f.leccion.titulo,
                        "texto": " ".join(f.hallazgo.cuerpo.split())} for f in frags],
    }, ensure_ascii=False)


async def redactar(pregunta: str, frags: list[Fragmento], *, plazo: float) -> tuple[str, dict]:
    """Una llamada al modelo, sin trazas y con salida estructurada. Devuelve `(texto, uso)` como
    `llm.chat_texto`. Las excepciones salen: quien llama decide qué cuenta como fallo."""
    return await llm.chat_texto(instrucciones(), mensaje(pregunta, frags),
                                razonamiento=coi.razonamiento(), max_tokens=MAX_SALIDA_TOKENS,
                                timeout=plazo, modelo=coi.modelo(), formato=ESQUEMA)


def _limpio(texto: str) -> str:
    texto = _LIGA.sub("", _CITA_EN_TEXTO.sub("", _CONTROL.sub("", texto)))
    texto = _NEGRITAS.sub(r"\1", texto)
    return " ".join(texto.split())


def validar(salida: str, frags: list[Fragmento]) -> Redaccion:
    """De lo que devolvió el modelo a una `Redaccion`, con las citas ya renumeradas contra
    `citados`. Lanza SalidaInvalida si no es el JSON del formato o si no queda ningún párrafo
    (eso no se entrega)."""
    try:
        datos = json.loads(salida)
    except (TypeError, ValueError):
        raise SalidaInvalida("no es JSON") from None
    if not isinstance(datos, dict) or not isinstance(datos.get("fuera_de_tema"), bool) \
            or datos.get("cobertura") not in COBERTURAS or not isinstance(datos.get("parrafos"), list):
        raise SalidaInvalida("no trae fuera_de_tema, cobertura y párrafos")
    if datos["fuera_de_tema"]:
        return Redaccion("ninguna", [{"texto": FUERA_DE_TEMA, "citas": []}], [], True)

    por_n = {f.n: f for f in frags}
    nuevo: dict[int, int] = {}            # número del modelo → número que ve el front
    citados: list[Fragmento] = []
    parrafos: list[dict] = []
    for p in datos["parrafos"]:
        if not isinstance(p, dict) or not isinstance(p.get("texto"), str) \
                or not isinstance(p.get("citas"), list):
            continue
        texto = _limpio(p["texto"])
        if not texto:
            continue
        citas = []
        for c in p["citas"]:
            if isinstance(c, bool) or not isinstance(c, int) or c not in por_n:
                continue
            if c not in nuevo:
                nuevo[c] = len(citados) + 1
                citados.append(por_n[c])
            if nuevo[c] not in citas:
                citas.append(nuevo[c])
        parrafos.append({"texto": texto, "citas": citas})
        if len(parrafos) == MAX_PARRAFOS:
            break
    if not parrafos:
        raise SalidaInvalida("sin párrafos")
    # una fuente que solo citaba un párrafo que no entró no se muestra: se renumera de nuevo
    usados = sorted({c for p in parrafos for c in p["citas"]})
    if len(usados) != len(citados):
        otra = {viejo: i + 1 for i, viejo in enumerate(usados)}
        citados = [citados[v - 1] for v in usados]
        parrafos = [{"texto": p["texto"], "citas": [otra[c] for c in p["citas"]]} for p in parrafos]
    if not citados:
        cobertura = "ninguna"
    elif any(not p["citas"] for p in parrafos) or datos["cobertura"] != "alta":
        cobertura = "parcial"
    else:
        cobertura = "alta"
    return Redaccion(cobertura, parrafos, citados)


def armar(r: Redaccion, lecciones: list[Leccion], familias: list[Familia]) -> dict:
    """La respuesta del contrato. `mejor`, `otras`, `ruta` y `antes` (la pantalla vieja) salen de
    las fuentes citadas: la primera citada es `mejor`. Sin fuentes («ninguna»), van vacíos."""
    base = {"fuera_de_tema": r.fuera_de_tema, "respuesta": {"parrafos": r.parrafos}}
    if not r.citados:
        return {**aula_pregunta.vacia(), **base, "cobertura": "ninguna", "fuentes": []}
    citados = r.citados
    fuentes = [{"n": i + 1, "leccion_id": f.leccion.id, "curso": f.leccion.curso,
                "titulo": f.leccion.titulo, "url": aula_pregunta._liga(f.leccion),
                "inicio_s": f.hallazgo.inicio_s, "fragmento": aula_pregunta.fragmento(f.hallazgo)}
               for i, f in enumerate(citados)]
    primera = citados[0]
    mejor = {k: fuentes[0][k] for k in ("leccion_id", "titulo", "url", "inicio_s", "fragmento")}
    otras, vistas = [], {primera.leccion.id}
    for fu in fuentes[1:]:
        if fu["leccion_id"] not in vistas and len(otras) < aula_pregunta.MAX_OTRAS:
            vistas.add(fu["leccion_id"])
            otras.append({k: fu[k] for k in ("leccion_id", "titulo", "url", "inicio_s")})
    catalogo = aula_catalogo.por_id(lecciones)
    orden = aula_catalogo.orden_de_lecciones(lecciones, familias)
    ruta = aula_pregunta.ruta([f.hallazgo for f in citados], catalogo, orden, corte=float("-inf"))
    return {**base, "cobertura": r.cobertura, "fuentes": fuentes,
            "mejor": mejor, "otras": otras, "ruta": ruta,
            "antes": aula_pregunta.antes(lecciones, primera.leccion.id, orden, ruta)}
