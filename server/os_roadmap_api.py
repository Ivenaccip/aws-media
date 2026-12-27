"""Roadmaps A — el roadmap de cada camino (aprobado por el dueño el 23 dic 2026).

    GET /api/os/roadmap/{camino} → {"camino": "desde-cero", "version": 1,
                                    "pasos": [{s, t, m, leccion?, h?, ent?, premio?, obra?,
                                               "clase": {"leccion_id", "titulo", "curso",
                                                         "url" | null, "inicio_s": null,
                                                         "palabras": [{id, nombre, significado}]}
                                               | null}]}

Los pasos salen de `media/library/aula/roadmaps.json` (`pipeline/aula_roadmaps.py`, que lo valida al
cargarlo). La clase de cada paso sale del catálogo vivo, el mismo de «Pregúntale a la clase»: la tabla
`clases` con un minuto de caché (`os_pregunta_api._catalogo`). `url` es null si la lección no está en
línea o si su liga no es real (http(s) y sin el relleno «POR-LLENAR»): el front esconde «Ver clase».
`palabras` son las del «Diccionario de la IA» que se explican en esa clase (server/diccionario; la
página de cada una es /temario/<id>). `clase` es null en un paso sin clase o si la lección ya no está viva en la tabla.

Reglas:
  - **Con login de miembro:** la exige el middleware de `server/auth.py` para todo /api. Su 401 trae
    `detail` como texto, igual que en el resto del API; el front lo reconoce por el estado HTTP.
  - **Solo DynamoDB:** sin `OS_BACKEND=dynamo`, 503 `no_disponible`, como el avance.
  - El roadmap es el mismo para todos los del camino; el avance de cada quien vive en /api/os/avance.

Errores: `detail` = {"codigo", "texto"}; el `texto` va listo para mostrarse.
Códigos: `camino_desconocido` (404), `no_disponible` (503).
"""
from __future__ import annotations

import logging
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from pipeline import aula_roadmaps, db
from server import diccionario

router = APIRouter(prefix="/api/os/roadmap", tags=["os-roadmap"])
log = logging.getLogger("os_roadmap_api")

_SIN_CACHE = {"Cache-Control": "no-store"}

ERRORES: dict[str, tuple[int, str]] = {
    "camino_desconocido": (404, "Ese camino no existe. Elige uno de los caminos del OS."),
    "no_disponible": (503, "Tu roadmap no está disponible por ahora. Inténtalo en unos minutos."),
}


def falla(codigo: str) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto}, headers=_SIN_CACHE)


@lru_cache(maxsize=1)
def _roadmaps() -> dict:
    """El archivo validado, una vez por Lambda (viene en la imagen y no cambia sin deploy)."""
    return aula_roadmaps.cargar()


def _lecciones() -> list:
    from server import os_pregunta_api
    return os_pregunta_api._catalogo()[0]


def _armar(camino: str) -> dict | None:
    datos = aula_roadmaps.armar(camino, _roadmaps(), _lecciones())
    for paso in datos["pasos"] if datos else []:
        if paso["clase"]:
            paso["clase"]["palabras"] = diccionario.de_clase(paso["clase"]["url"])
    return datos


@router.get("/{camino}")
async def leer(camino: str):
    if db.os_backend() != "dynamo":
        raise falla("no_disponible")
    if not aula_roadmaps.PATRON_CAMINO.fullmatch(camino):
        raise falla("camino_desconocido")
    try:
        datos = await run_in_threadpool(_armar, camino)
    except Exception as err:           # archivo inválido en la imagen o la tabla no responde
        log.warning("roadmap: no se pudo armar (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if datos is None:
        raise falla("camino_desconocido")
    return datos
