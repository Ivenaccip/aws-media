"""Las próximas sesiones en vivo del OS, del calendario real de Skool (lo pidió el dueño el 18 dic 2026).

    GET /api/os/sesiones              → {"sesiones": [{id, titulo, inicio, fin}], "actualizado_en": "…Z"}
    GET /api/os/sesiones?actualizar=1 → lo mismo, pero un admin lo vuelve a pedir a StickyHive YA

`inicio` y `fin` van en UTC («2026-12-22T00:00:00Z»): el OS los pasa a la hora de CDMX y a la de
Bogotá y Quito. Van las que no han terminado (la que está en vivo cuenta), hasta MAX, por fecha.

Cómo se llena (`pipeline/sesiones.py`):
  - Se guarda en DynamoDB (`pipeline/dynamo/sesiones.py`) y se vuelve a pedir a StickyHive cada
    3 días (VIGENCIA). La primera visita después de eso espera la respuesta (unos segundos).
  - `?actualizar=1` es para el admin, después de cambiar algo en Skool (p. ej. cancelar las
    sesiones de las vacaciones): se abre la liga en el navegador con su sesión. A quien no es
    admin se le ignora (recibe lo guardado).
  - Si StickyHive falla: se enseña lo guardado y no se le vuelve a preguntar en 10 minutos. Si
    nunca se ha guardado nada, 503 `sin_calendario` y el OS no enseña el aviso.

Reglas:
  - **Con sesión** (cuelga de /api/, el middleware pide token) y **solo DynamoDB**: sin
    `OS_BACKEND=dynamo`, 503 `no_disponible`.
  - **El log no lleva títulos, ligas ni el mensaje de StickyHive**: solo la clase del error.

Errores: `detail` es {"codigo", "texto"}. Para el admin que fuerza: `sin_stickyhive` (el entorno
no tiene STICKYHIVE_API_KEY), `stickyhive_sin_acceso` (la rechazó), `stickyhive_no_responde`.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from pipeline import aula_stickyhive as sh
from pipeline import comunicacion as com
from pipeline import db
from pipeline import sesiones as ses
from pipeline.dynamo import base
from pipeline.dynamo import sesiones as dyn
from server import auth

router = APIRouter(prefix="/api/os/sesiones", tags=["os-sesiones"])
log = logging.getLogger("os_sesiones_api")

MAX = 5
_CACHE = {"Cache-Control": "private, max-age=300"}
_SIN_CACHE = {"Cache-Control": "no-store"}

ERRORES: dict[str, tuple[int, str]] = {
    "no_disponible": (503, "No pudimos leer el calendario por ahora."),
    "sin_calendario": (503, "Todavía no tenemos el calendario de Skool."),
    "sin_stickyhive": (503, "Este entorno no tiene la clave de StickyHive (STICKYHIVE_API_KEY)."),
    "stickyhive_sin_acceso": (503, "StickyHive rechazó la clave de este entorno."),
    "stickyhive_no_responde": (503, "StickyHive no respondió. Se sigue enseñando lo guardado."),
}


def falla(codigo: str) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto}, headers=_SIN_CACHE)


def _codigo_de(err: Exception) -> str:
    if isinstance(err, com.SinClave):
        return "sin_stickyhive"
    if isinstance(err, sh.SinAcceso):
        return "stickyhive_sin_acceso"
    return "stickyhive_no_responde"


def _traer_y_guardar(ahora) -> dict:
    sesiones = ses.traer(com.cliente(), ahora)
    dyn.guardar(sesiones, ahora)
    return {"sesiones": sesiones, "actualizado_en": ahora, "fallo_en": None}


@router.get("")
def leer(actualizar: bool = False):
    if db.os_backend() != "dynamo":
        raise falla("no_disponible")
    ahora = base.ahora()
    try:
        guardado = dyn.leer()
    except Exception as err:  # noqa: BLE001
        log.warning("sesiones: no se pudo leer DynamoDB (%s)", type(err).__name__)
        raise falla("no_disponible") from None

    forzar = actualizar and auth.es_admin()
    if forzar or ses.toca_traer(guardado, ahora):
        try:
            guardado = _traer_y_guardar(ahora)
            log.info("sesiones: calendario de Skool traído (%d por venir)", len(guardado["sesiones"]))
        except Exception as err:  # noqa: BLE001 — nunca el mensaje: puede traer texto de StickyHive
            log.warning("sesiones: no se pudo traer el calendario (%s)", type(err).__name__)
            try:
                dyn.anotar_fallo(ahora)
            except Exception as err2:  # noqa: BLE001
                log.warning("sesiones: tampoco se pudo anotar la falla (%s)", type(err2).__name__)
            if forzar:
                raise falla(_codigo_de(err)) from None

    if guardado is None or guardado.get("actualizado_en") is None:
        raise falla("sin_calendario")
    return JSONResponse({"sesiones": ses.por_venir(guardado["sesiones"], ahora, MAX),
                         "actualizado_en": ses.iso(guardado["actualizado_en"])},
                        headers=_SIN_CACHE if forzar else _CACHE)
