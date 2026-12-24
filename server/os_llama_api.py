"""La votación del nombre de la llama (24 dic 2026). Los datos: `pipeline/dynamo/llama.py`.

    GET  /api/os/llama        → {"abierta", "visto", "voto": {"opcion", "nombre"} | null,
                                 "insignia", "cierra": "2027-01-15"}
    POST /api/os/llama/visto  → lo mismo. Idempotente: el front lo llama al mostrar la ventana.
    POST /api/os/llama/voto   {"opcion": "lama" | "lami" | "otro", "nombre"?} → lo mismo. Un voto por
                                persona y no se cambia; también marca visto. `nombre` solo cuenta con
                                «otro». En la respuesta, `voto.nombre` es el que se ve: «Lama», «Lami»
                                o el que escribió.
    GET  /api/admin/llama     → {"abierta", "cierra", "total", "vistos", "conteo": {"lama", "lami",
                                 "otro"}, "propuestas": [{"nombre", "votos"}]}. Solo admin.

Reglas:
  - **La persona es la del token** (el sub), nunca la del cuerpo. Su fila de miembro la crea el login;
    sin fila, el GET responde «no vio ni votó» y los POST, 503 `sin_cuenta`. Nunca se crea aquí.
  - **Solo DynamoDB:** sin `OS_BACKEND=dynamo`, 503 `no_disponible` (el admin: 503 `no_nube`).
  - **El cierre** sale de `llama.CIERRE` (el 15 de enero de 2027 completo en Ciudad de México): a
    partir de ahí, votar da 409 `votacion_cerrada`. Ver la ventana sigue funcionando.
  - **El log no lleva el nombre propuesto ni el correo:** solo el tipo de error.

Errores: `detail` es {"codigo", "texto", …extras}; el `texto` va listo para mostrarse.
Códigos: `voto_invalido` (422, con `campo`), `ya_votaste` (409, con `actual`: el estado con el voto
que quedó), `votacion_cerrada` (409), `sin_cuenta` (503), `no_disponible` (503); en el admin,
`no_admin` (403) y `no_nube` (503).
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from pipeline.dynamo import llama as dyn
from server import auth

router = APIRouter(prefix="/api/os/llama", tags=["os-llama"])
log = logging.getLogger("os_llama_api")

_SIN_CACHE = {"Cache-Control": "no-store"}
_MAX_CUERPO = 2 * 1024

ERRORES: dict[str, tuple[int, str]] = {
    "voto_invalido": (422, "No pudimos guardar tu voto. Revisa el nombre e inténtalo de nuevo."),
    "ya_votaste": (409, "Ya votaste. ¡Gracias!"),
    "votacion_cerrada": (409, "La votación ya cerró. ¡Gracias por acompañarnos!"),
    "sin_cuenta": (503, "Tu cuenta todavía se está preparando. Inténtalo en unos minutos."),
    "no_disponible": (503, "No pudimos guardar tu voto por ahora. Inténtalo en unos minutos."),
    "no_admin": (403, "Solo para administradores"),
    "no_nube": (503, "La votación vive en las tablas del OS en DynamoDB, y este entorno todavía no "
                     "las usa."),
}


def falla(codigo: str, **extras: Any) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto, **extras}, headers=_SIN_CACHE)


def _usuario() -> str:
    if db.os_backend() != "dynamo":
        raise falla("no_disponible")
    return db.usuario_actual()


def _respuesta(datos: dict) -> JSONResponse:
    return JSONResponse(datos, headers=_SIN_CACHE)


@router.get("")
async def leer():
    sub = _usuario()
    try:
        datos = await run_in_threadpool(dyn.leer, sub)
    except Exception as err:  # noqa: BLE001
        log.warning("llama: no se pudo leer (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    return _respuesta(datos if datos is not None else dyn.estado(None))


@router.post("/visto")
async def visto():
    sub = _usuario()
    try:
        datos = await run_in_threadpool(dyn.marcar_visto, sub)
    except Exception as err:  # noqa: BLE001
        log.warning("llama: no se pudo anotar el visto (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if datos is None:
        raise falla("sin_cuenta")
    return _respuesta(datos)


@router.post("/voto")
async def votar(request: Request):
    sub = _usuario()
    if not dyn.abierta():
        raise falla("votacion_cerrada")
    cuerpo = await request.body()
    if len(cuerpo) > _MAX_CUERPO:
        raise falla("voto_invalido", campo="cuerpo demasiado grande")
    try:
        datos = await request.json()
    except ValueError:
        raise falla("voto_invalido", campo="JSON inválido") from None
    try:
        opcion, nombre = dyn.validar_voto(datos)
    except dyn.VotoInvalido as err:
        raise falla("voto_invalido", campo=str(err)) from None
    try:
        hecho = await run_in_threadpool(dyn.votar, sub, opcion, nombre)
    except dyn.YaVotaste as err:
        raise falla("ya_votaste", actual=err.actual) from None
    except Exception as err:  # noqa: BLE001
        log.warning("llama: no se pudo guardar el voto (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if hecho is None:
        raise falla("sin_cuenta")
    return _respuesta(hecho)


# ---------------------------------------------------------------------------
# el admin

def _exigir_admin() -> None:
    """La dependencia DEL ROUTER, igual que la del panel: 403 si el token no trae el grupo
    `admin` (sin token, el middleware ya respondió 401); 503 si el OS no vive en DynamoDB."""
    if not auth.es_admin():
        raise falla("no_admin")
    if db.os_backend() != "dynamo":
        raise falla("no_nube")


admin_router = APIRouter(prefix="/api/admin/llama", tags=["llama-admin"],
                         dependencies=[Depends(_exigir_admin)])


@admin_router.get("")
async def resumen():
    try:
        datos = await run_in_threadpool(dyn.resumen)
    except Exception as err:  # noqa: BLE001
        log.warning("llama admin: no se pudo leer (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    return _respuesta(datos)
