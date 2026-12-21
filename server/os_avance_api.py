"""OS·44 — guardar la ficha y el avance del roadmap de cada persona.

    GET /api/os/avance   → {"avance": {…} | null, "version": 3, "actualizado_en": "…" | null,
                            "plan": "anual" | "mensual" | null}
    PUT /api/os/avance   {"version": 3, "avance": {…}}
                         → {"avance": {…}, "version": 4, "actualizado_en": "…", "plan": …}

`plan` es el del export de Skool en la fila del miembro (solo lectura: el PUT no lo cambia). El OS
lo usa para abrir los beneficios del plan anual.

El `avance` lleva los campos de `pipeline/dynamo/avance.py` (CAMPOS): texto, para, nivel, busca,
camino (id de `caminos.json`), horas, armado, sencillo, hechos, misiones, cerrados y ficha (las
4 llaves de `os/src/lib/ficha.ts`). PUT lo reemplaza entero; los que no vienen toman su valor
inicial. `avance: null` en GET es «nunca guardó»: el front sigue con lo del navegador y lo sube.

`version` es la que devolvió el último GET o PUT (0 si nunca guardó). Si otro equipo guardó en
medio, 409 `version_vieja` con lo que hay ahora (`actual`, misma forma que GET): el front decide
si lo toma o vuelve a mandar el suyo con `actual.version`.

Reglas:
  - **Solo DynamoDB y con usuario:** sin `OS_BACKEND=dynamo`, 503 `no_disponible`.
  - **La persona es la del token** (el sub). Su fila de miembro la crea el login (OS·78); si aún
    no está, 503 `sin_cuenta` y el front reintenta después. Nunca se crea aquí.
  - **El log no lleva el contenido** (lo que escribió en «Cuéntanos» es suyo): solo códigos.

Errores: `detail` es {"codigo", "texto", …extras}; el `texto` va listo para mostrarse.
Códigos: `avance_invalido` (422), `version_vieja` (409), `sin_cuenta` (503), `no_disponible` (503).
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from pipeline.dynamo import avance as dyn

router = APIRouter(prefix="/api/os/avance", tags=["os-avance"])
log = logging.getLogger("os_avance_api")

_SIN_CACHE = {"Cache-Control": "no-store"}
_MAX_CUERPO = 32 * 1024

ERRORES: dict[str, tuple[int, str]] = {
    "avance_invalido": (422, "No pudimos guardar tu avance. Recarga la página e inténtalo de nuevo."),
    "version_vieja": (409, "Tu avance cambió en otro equipo."),
    "sin_cuenta": (503, "Tu cuenta todavía se está preparando. Inténtalo en unos minutos."),
    "no_disponible": (503, "No pudimos guardar tu avance por ahora. Inténtalo en unos minutos."),
}


def falla(codigo: str, **extras: Any) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto, **extras},
                         headers=_SIN_CACHE)


def _usuario() -> str:
    if db.os_backend() != "dynamo":
        raise falla("no_disponible")
    return db.usuario_actual()


@router.get("")
async def leer():
    sub = _usuario()
    try:
        datos = await run_in_threadpool(dyn.leer, sub)
    except Exception as err:  # noqa: BLE001
        log.warning("avance: no se pudo leer (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if datos is None:
        datos = {"avance": None, "version": 0, "actualizado_en": None, "plan": None}
    return _respuesta(datos)


@router.put("")
async def guardar(request: Request):
    sub = _usuario()
    cuerpo = await request.body()
    if len(cuerpo) > _MAX_CUERPO:
        raise falla("avance_invalido", campo="cuerpo demasiado grande")
    try:
        datos = await request.json()
    except ValueError:
        raise falla("avance_invalido", campo="JSON inválido") from None
    if not isinstance(datos, dict):
        raise falla("avance_invalido", campo="el cuerpo debe ser un objeto")
    version = datos.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise falla("avance_invalido", campo="«version» debe ser un entero desde 0")
    try:
        avance = dyn.validar(datos.get("avance"))
    except dyn.AvanceInvalido as err:
        raise falla("avance_invalido", campo=str(err)) from None
    try:
        hecho = await run_in_threadpool(dyn.guardar, sub, version, avance)
    except dyn.VersionVieja as err:
        raise falla("version_vieja", actual=err.actual) from None
    except Exception as err:  # noqa: BLE001
        log.warning("avance: no se pudo guardar (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if hecho is None:
        raise falla("sin_cuenta")
    return _respuesta(hecho)


def _respuesta(datos: dict) -> JSONResponse:
    return JSONResponse(datos, headers=_SIN_CACHE)
