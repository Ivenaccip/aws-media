"""OS·43.2 — «Pregúntale a la clase»: de los hallazgos del buscador a la respuesta del API.

Lógica pura, sin FastAPI ni base: la usa `server/os_pregunta_api.py`. El contrato es el de
§5.2 de `docs/os-v4/HANDOFF-RAG.md` más la ruta de la decisión 8 de `docs/AULA-RAG.md`:

    {"cobertura": "alta" | "parcial" | "ninguna",
     "mejor": {leccion_id, titulo, url, inicio_s, fragmento} | null,
     "otras": [{leccion_id, titulo, url, inicio_s}],
     "ruta":  [{leccion_id, familia, curso, orden, titulo, url,
                tramos: [{inicio_s, fin_s, fragmento}]}],
     "antes": {leccion_id, orden, titulo, url} | null}

- **Sin IA en v1:** todo sale de la búsqueda (Pinecone + rerank).
- **`cobertura`** sale del puntaje del rerank de la mejor lección contra dos umbrales
  (`AULA_UMBRALES="parcial,alta"`). Se calibran en R7; mientras no estén, el API responde
  `no_disponible` (la pregunta está apagada). El de `parcial` es también el corte de la ruta.
- **Con `ninguna`** no se muestra nada: `mejor` null y listas vacías. Una lección que no
  contesta con seguridad no se presenta como respuesta.
- **Lo que se ve es lo que se dijo:** el fragmento sale del cuerpo del trozo, nunca del
  resumen ni de la línea de contexto. Si la lección entró por su resumen, el minuto y el
  fragmento salen de su mejor trozo (como `_para_mostrar` de la herramienta).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from pipeline import aula_catalogo, buscador
from pipeline.aula_catalogo import Familia, Leccion
from pipeline.buscador import Hallazgo

MIN_TEXTO = 10
MAX_TEXTO = 500
TOPE_DIARIO = 20            # preguntas con respuesta por persona y día de México
K = 20                      # hallazgos que se piden a Pinecone
RERANK = 8                  # los que se quedan tras el rerank
MAX_OTRAS = 4
LARGO_FRAGMENTO = 140


class UmbralesInvalidos(ValueError):
    pass


@dataclass(frozen=True)
class Umbrales:
    parcial: float
    alta: float


def umbrales(valor: str | None = None) -> Umbrales | None:
    """Los umbrales de `cobertura`, de `AULA_UMBRALES` («0.3,0.7»: parcial y alta). None si no
    están: la pregunta queda apagada. Mal escritos lanzan UmbralesInvalidos (no se adivinan)."""
    crudo = os.getenv("AULA_UMBRALES", "") if valor is None else valor
    if not crudo.strip():
        return None
    try:
        parcial, alta = (float(x) for x in crudo.split(","))
    except ValueError:
        raise UmbralesInvalidos("AULA_UMBRALES va como «parcial,alta», p. ej. «0.3,0.7»") from None
    if not 0.0 < parcial <= alta <= 1.0:
        raise UmbralesInvalidos("AULA_UMBRALES: hace falta 0 < parcial ≤ alta ≤ 1")
    return Umbrales(parcial, alta)


def fragmento(h: Hallazgo) -> str:
    """Los primeros 140 caracteres de lo que se dijo, cortados en palabra."""
    cuerpo = " ".join(h.cuerpo.split())
    if len(cuerpo) <= LARGO_FRAGMENTO:
        return cuerpo
    corto = cuerpo[:LARGO_FRAGMENTO].rsplit(" ", 1)[0]
    return corto + "…"


def _para_mostrar(h: Hallazgo, hallazgos: list[Hallazgo]) -> Hallazgo | None:
    """El trozo que respalda a `h`: él mismo, o si `h` es el resumen, el mejor trozo de su
    lección que también salió. None si solo salió el resumen."""
    if not h.es_resumen:
        return h
    trozos = [x for x in hallazgos if x.leccion_id == h.leccion_id and not x.es_resumen]
    return max(trozos, key=lambda x: x.puntaje, default=None)


def _liga(l: Leccion) -> str:
    """La liga para el front: «» si no es una liga real (no http(s), o el relleno «POR-LLENAR»).
    Va vacía y no null porque el contrato dice `url: string`; el front no enlaza una liga vacía."""
    return aula_catalogo.liga_publica(l.url) or ""


def _ficha(l: Leccion, h: Hallazgo | None) -> dict:
    return {"leccion_id": l.id, "titulo": l.titulo, "url": _liga(l),
            "inicio_s": h.inicio_s if h is not None else None}


def cobertura(puntaje: float, u: Umbrales) -> str:
    if puntaje >= u.alta:
        return "alta"
    if puntaje >= u.parcial:
        return "parcial"
    return "ninguna"


def vacia() -> dict:
    return {"cobertura": "ninguna", "mejor": None, "otras": [], "ruta": [], "antes": None}


def responder(hallazgos: list[Hallazgo], lecciones: list[Leccion], familias: list[Familia],
              u: Umbrales) -> dict:
    """La respuesta del contrato a partir de los hallazgos de UNA búsqueda."""
    catalogo = aula_catalogo.por_id(lecciones)
    # en Pinecone pero ya no en el catálogo (o ya no visible): no se muestra
    hallazgos = [h for h in hallazgos
                 if h.leccion_id in catalogo and catalogo[h.leccion_id].visible]
    mejores = buscador.mejor_por_leccion(hallazgos)
    if not mejores or cobertura(mejores[0].puntaje, u) == "ninguna":
        return vacia()

    h = mejores[0]
    l = catalogo[h.leccion_id]
    respaldo = _para_mostrar(h, hallazgos)
    mejor = {**_ficha(l, respaldo), "fragmento": fragmento(respaldo) if respaldo else ""}
    otras = [_ficha(catalogo[x.leccion_id], _para_mostrar(x, hallazgos))
             for x in mejores[1:] if x.puntaje >= u.parcial][:MAX_OTRAS]

    orden = aula_catalogo.orden_de_lecciones(lecciones, familias)
    r = ruta(hallazgos, catalogo, orden, corte=u.parcial)
    return {"cobertura": cobertura(h.puntaje, u), "mejor": mejor, "otras": otras,
            "ruta": r, "antes": antes(lecciones, l.id, orden, r)}


def ruta(hallazgos: list[Hallazgo], catalogo: dict, orden, *, corte: float) -> list[dict]:
    """La ruta del contrato: las lecciones de `hallazgos` (con puntaje ≥ `corte`) en el orden del
    curso, con sus tramos. `orden` es `aula_catalogo.orden_de_lecciones(...)`. También la usa la
    respuesta redactada (`pipeline/aula_respuesta.py`) con las fuentes que citó."""
    paradas = buscador.ruta_por_curso(hallazgos, orden.llaves, libres=orden.libres, corte=corte)
    return [{"leccion_id": p.leccion_id,
             "familia": orden.familia_de.get(catalogo[p.leccion_id].curso),
             "curso": catalogo[p.leccion_id].curso,
             "orden": catalogo[p.leccion_id].orden,
             "titulo": catalogo[p.leccion_id].titulo,
             "url": _liga(catalogo[p.leccion_id]),
             "tramos": [{"inicio_s": t.inicio_s, "fin_s": t.fin_s,
                         "fragmento": fragmento(t.mejor)}
                        for t in p.tramos if not t.mejor.es_resumen]}
            for p in paradas]


def antes(lecciones: list[Leccion], leccion_id: str, orden, r: list[dict]) -> dict | None:
    """La lección anterior a `leccion_id` en su curso, si no va ya en la ruta `r`."""
    previa = aula_catalogo.anterior(lecciones, leccion_id, orden.llaves)
    if previa is None or previa.id in {p["leccion_id"] for p in r}:
        return None
    return {"leccion_id": previa.id, "orden": previa.orden, "titulo": previa.titulo,
            "url": _liga(previa)}
