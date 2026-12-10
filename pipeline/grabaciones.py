"""Grabaciones · la lógica pura del contrato v1 (docs/AULA-GRABACIONES.md, «Contrato v1»).

Una clase de `/api/admin/clases` con `curso` es una LECCIÓN del Aula. Subir, procesar, aprobar el post,
sustituir y retirar son cambios a esa clase: el API crea la operación y el worker la avanza. Aquí vive
lo que no toca red ni base:

  - los PASOS de cada tipo de operación, en orden, y cómo se arma una operación nueva;
  - el COSTO estimado antes de procesar (precios SOLO de tools/pricing.json: AssemblyAI por segundo y
    el resumen por tokens; Pinecone y StickyHive no tienen tarifa y se dicen «sin precio»);
  - los estados del post y la validación del texto que aprueba el admin;
  - la familia de un curso, con la lista de `familias` del catálogo.

Decisiones del dueño (9-dic-2026, C-D1 a C-D6): el catálogo vive en la tabla `clases`; la clase sale en
«Pregúntale a la clase» antes de aprobar el post; el post lo redactamos nosotros y siempre lo aprueba el
admin; en Loom lo retirado queda privado y en «Retiradas»; las clases nuevas nacen públicas en Loom;
sustituir es en el mismo lugar y solo lo hace un admin.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from pathlib import Path

from pipeline import aula_resumen, aula_trozos, transcripcion

RAIZ = Path(__file__).resolve().parent.parent
TERMINOS = RAIZ / "media" / "library" / "aula" / "terminos.txt"

# Loom acepta hasta 4 GB por video (decimal: rechazar antes es mejor que fallar a media subida). La
# subida a S3 de S1 deja 5 GB; una grabación que pase de esto no se procesa.
MAX_BYTES = 4 * 1000 ** 3

# ---------------------------------------------------------------------------
# operaciones y pasos

NUEVA, SUSTITUIR, RETIRAR = "nueva", "sustituir", "retirar"
TIPOS = (NUEVA, SUSTITUIR, RETIRAR)

PASOS: dict[str, tuple[str, ...]] = {
    NUEVA: ("transcribir", "trocear", "resumir", "subir_rag", "subir_loom", "subir_aula",
            "publicar", "redactar_post", "publicar_post"),
    SUSTITUIR: ("transcribir", "trocear", "resumir", "subir_loom", "subir_aula", "cambio",
                "retirar_loom", "borrar_post", "redactar_post", "publicar_post"),
    RETIRAR: ("ocultar", "retirar_aula", "borrar_rag", "borrar_post", "retirar_loom"),
}
# G4: `subir_aula` deja la lección del Aula de Skool en BORRADOR con su video y su resumen (sustituir
# le cambia el video a la página de la vieja); `publicar` / `cambio` la publican; `retirar_aula` la
# despublica, antes de que el video de Loom se haga privado (que nadie vea un video roto).

# estados de un paso
PENDIENTE, EN_CURSO, HECHO, ERROR, OMITIDO = "pendiente", "en_curso", "hecho", "error", "omitido"
ESTADOS_PASO = (PENDIENTE, EN_CURSO, HECHO, ERROR, OMITIDO)

# estados de una operación
OP_EN_CURSO, OP_ESPERANDO, OP_HECHA, OP_ERROR = "en_curso", "esperando_aprobacion", "hecha", "error"

# estados del post (el post NO bloquea la clase: C2)
SIN_REDACTAR, POR_APROBAR, PUBLICANDO, PUBLICADO, POST_OMITIDO, POST_ERROR = (
    "sin_redactar", "por_aprobar", "publicando", "publicado", "omitido", "error")
ESTADOS_POST = (SIN_REDACTAR, POR_APROBAR, PUBLICANDO, PUBLICADO, POST_OMITIDO, POST_ERROR)
POST_MAX = 3000

# lo que no tiene tarifa en tools/pricing.json: la pantalla dice «sin precio confirmado», nunca $0
SIN_PRECIO = ("pinecone", "stickyhive")


class TextoInvalido(ValueError):
    """El texto del post no sirve (vacío, demasiado largo o con caracteres de control)."""


def operacion_nueva(tipo: str, *, creada_por: str, ahora: str, costo: dict | None = None,
                    hechos: tuple[str, ...] = (), omitidos: tuple[str, ...] = ()) -> dict:
    """La operación tal como se guarda en la clase: todos sus pasos en `pendiente` (salvo `hechos` y
    `omitidos`). `creada_por` es el id del admin; el correo se pone al mostrarla, nunca en un log."""
    if tipo not in TIPOS:
        raise ValueError(f"grabaciones: tipo desconocido {tipo!r}")
    pasos = []
    for paso in PASOS[tipo]:
        estado = HECHO if paso in hechos else OMITIDO if paso in omitidos else PENDIENTE
        pasos.append({"paso": paso, "estado": estado, "error": None, "intentos": 0})
    op = {"tipo": tipo, "estado": OP_EN_CURSO, "pasos": pasos, "creada_por": creada_por,
          "creada": ahora, "actualizada": ahora}
    if costo is not None:
        op["costo"] = costo
    if all(p["estado"] in (HECHO, OMITIDO) for p in pasos):
        op["estado"] = OP_HECHA
    return op


def reintentar(op: dict, *, ahora: str) -> dict:
    """La misma operación otra vez en curso: los pasos con `error` vuelven a `pendiente` (conservan
    sus intentos) y los hechos se quedan hechos: no se vuelve a pagar lo que ya se hizo."""
    pasos = [dict(p, estado=PENDIENTE, error=None) if p["estado"] == ERROR else dict(p)
             for p in op["pasos"]]
    return dict(op, pasos=pasos, estado=OP_EN_CURSO, actualizada=ahora)


def paso_actual(op: dict | None) -> str | None:
    """El paso que corre (o el primero pendiente) mientras la operación sigue; None si ya terminó."""
    if not op or op.get("estado") not in (OP_EN_CURSO, OP_ERROR):
        return None
    for estado in (EN_CURSO, ERROR, PENDIENTE):
        for p in op.get("pasos") or []:
            if p.get("estado") == estado:
                return p["paso"]
    return None


# ---------------------------------------------------------------------------
# el costo, antes de procesar

def _pricing() -> dict:
    return json.loads((RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))


def con_terminos(ruta: Path = TERMINOS) -> bool:
    """¿Hay términos clave? Suben la tarifa de AssemblyAI (el add-on de keyterms)."""
    try:
        return any(l.strip() and not l.lstrip().startswith("#")
                   for l in ruta.read_text(encoding="utf-8").splitlines())
    except OSError:
        return False


# Lo que se dice en una hora de clase, para estimar el resumen ANTES de transcribir. Es un estimado
# (la clase real puede hablar más o menos); el costo real se anota con lo que cobra cada proveedor.
CARACTERES_POR_MINUTO = 900


def costo(duracion_s: float, *, tipo: str = NUEVA, pricing: dict | None = None,
          terminos: bool | None = None) -> dict:
    """El costo estimado de procesar una grabación de `duracion_s` segundos.

    {"estimado_usd": float, "partidas": [{"concepto", "usd"}], "sin_precio": [...]}
    `usd` None en una partida = no hay tarifa en pricing.json (y su concepto va en `sin_precio`); el
    total suma solo lo que tiene precio. Retirar no cuesta nada que tenga tarifa."""
    pricing = _pricing() if pricing is None else pricing
    terminos = con_terminos() if terminos is None else terminos
    partidas: list[dict] = []
    sin_precio: list[str] = []
    if tipo in (NUEVA, SUSTITUIR):
        partidas.append({"concepto": "transcribir",
                         "usd": round(transcripcion.costo_usd(duracion_s, terminos, pricing), 4)})
        caracteres = duracion_s / 60 * CARACTERES_POR_MINUTO
        trozos = max(1, math.ceil(caracteres / aula_trozos.MAX_CARACTERES))
        entrada = int((len(aula_resumen.SISTEMA) + caracteres) / aula_resumen.CARACTERES_POR_TOKEN) + 1
        salida = aula_resumen.SALIDA_FIJA + aula_resumen.SALIDA_POR_TROZO * trozos
        usd = aula_resumen.costo_usd(aula_resumen.modelo(), entrada, salida, pricing=pricing)
        partidas.append({"concepto": "resumir", "usd": None if usd is None else round(usd, 4)})
        if usd is None:
            sin_precio.append("resumir")
    for proveedor in SIN_PRECIO:
        partidas.append({"concepto": proveedor, "usd": None})
        sin_precio.append(proveedor)
    total = sum(p["usd"] for p in partidas if p["usd"] is not None)
    return {"estimado_usd": round(total, 4), "partidas": partidas, "sin_precio": sin_precio}


def mismo_costo(visto: float, actual: float) -> bool:
    """¿El costo que vio el admin es el de ahora? Medio centavo de tolerancia por el redondeo."""
    return abs(float(visto) - float(actual)) < 0.005


# ---------------------------------------------------------------------------
# el post y el título

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f  ﻿]")


def validar_texto_post(valor) -> str:
    """El texto que aprueba el admin: 1 a POST_MAX caracteres, con saltos de línea y sin controles."""
    if not isinstance(valor, str):
        raise TextoInvalido("texto")
    texto = unicodedata.normalize("NFC", valor).replace("\r\n", "\n").strip()
    if not texto or len(texto) > POST_MAX or _CONTROL.search(texto):
        raise TextoInvalido("texto")
    try:
        texto.encode("utf-8")
    except UnicodeEncodeError:
        raise TextoInvalido("texto") from None
    return texto


def _comparable(titulo: str) -> str:
    return " ".join(unicodedata.normalize("NFC", titulo).split()).casefold()


def mismo_titulo(escrito, titulo: str) -> bool:
    """La confirmación fuerte de «Retirar»: el título escrito igual al de la clase (sin importar
    mayúsculas ni espacios de más)."""
    return isinstance(escrito, str) and _comparable(escrito) == _comparable(titulo)


# ---------------------------------------------------------------------------
# familias y cursos

def familia_de(curso: str | None, familias: list[dict]) -> str | None:
    """La familia del curso según la lista de `familias` del catálogo, o None."""
    if not curso:
        return None
    for f in familias:
        if curso in (f.get("cursos") or []):
            return f.get("nombre")
    return None


def cursos(familias: list[dict]) -> list[str]:
    return [c for f in familias for c in (f.get("cursos") or [])]


def validar_familias(valor) -> list[dict]:
    """La lista de familias que se guarda: [{"nombre", "primero"?, "cursos": [...]}], sin cursos
    repetidos. Es la misma forma que `familias` en media/library/aula/catalogo.json."""
    if not isinstance(valor, list):
        raise ValueError("familias: tiene que ser una lista")
    vistos: set[str] = set()
    salida = []
    for f in valor:
        if not isinstance(f, dict) or not isinstance(f.get("nombre"), str) or not f["nombre"].strip():
            raise ValueError("familias: cada una lleva «nombre»")
        lista = f.get("cursos")
        if not isinstance(lista, list) or not all(isinstance(c, str) and c.strip() for c in lista):
            raise ValueError(f"familias: «{f['nombre']}» lleva una lista de cursos")
        for c in lista:
            if c in vistos:
                raise ValueError(f"familias: el curso «{c}» está en dos familias")
            vistos.add(c)
        fila = {"nombre": f["nombre"], "cursos": list(lista)}
        if f.get("primero"):
            fila["primero"] = True
        salida.append(fila)
    return salida


# «Curso nuevo» (E1): agregar un curso a una familia desde el panel.

NOMBRE_MAX = 80


class NombreInvalido(ValueError):
    """Un nombre de familia o de curso vacío, con controles o de más de NOMBRE_MAX caracteres."""


class CursoEnOtraFamilia(ValueError):
    def __init__(self, familia: str):
        super().__init__(familia)
        self.familia = familia


def limpiar_nombre(valor) -> str:
    """El nombre como se guarda: NFC, sin espacios de más (dentro ni en las orillas)."""
    if not isinstance(valor, str):
        raise NombreInvalido(valor)
    nombre = " ".join(unicodedata.normalize("NFC", valor).split())
    if not nombre or len(nombre) > NOMBRE_MAX or _CONTROL.search(nombre):
        raise NombreInvalido(valor)
    return nombre


def agregar_curso(familias: list[dict], familia, curso) -> list[dict] | None:
    """La lista con `curso` dentro de `familia`, o None si ya estaba ahí (nada que escribir).

    Los nombres se comparan sin importar mayúsculas ni espacios, y se guardan como se escribieron
    la primera vez. Una familia que no existe se crea al final, sin «primero». Un curso que ya está
    en OTRA familia es `CursoEnOtraFamilia` (no se mueve: moverlo cambiaría la ruta del alumno)."""
    familia, curso = limpiar_nombre(familia), limpiar_nombre(curso)
    clave_f, clave_c = _comparable(familia), _comparable(curso)
    nuevas = [dict(f, cursos=list(f.get("cursos") or [])) for f in familias]
    destino = None
    for f in nuevas:
        if any(_comparable(c) == clave_c for c in f["cursos"]):
            if _comparable(f["nombre"]) != clave_f:
                raise CursoEnOtraFamilia(f["nombre"])
            return None
        if _comparable(f["nombre"]) == clave_f:
            destino = f
    if destino is None:
        destino = {"nombre": familia, "cursos": []}
        nuevas.append(destino)
    destino["cursos"].append(curso)
    return validar_familias(nuevas)
