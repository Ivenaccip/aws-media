"""Suspender y reactivar la cuenta de un miembro desde el panel (plan de bajas de Skool, 16 dic 2026).

    POST /api/admin/miembros/suspender   {"correo"}   ya no puede entrar; sus datos quedan
    POST /api/admin/miembros/reactivar   {"correo"}   vuelve a entrar

Hace lo mismo que `tools/usuarios.py suspender|reactivar`, pero con un botón: en Cognito deshabilita la
cuenta y cierra sus sesiones (o la habilita), y luego lo anota en su fila de `miembros`
(`pipeline/dynamo/skool_eventos.py`) para que el panel lo enseñe. El aviso de privacidad dice que la
revisión de quién sigue en la comunidad es a mano: esto es esa mano. Nadie se suspende solo.

Reglas, las mismas que el panel (`server/panel_admin_api.py`), salvo que aquí SÍ se escribe:
  - **Solo el grupo `admin`, por el ROUTER**, y solo con el OS en DynamoDB.
  - El correo va en el cuerpo, no en la ruta: así no queda en ningún log de rutas.
  - **Nadie se suspende a sí mismo**: un admin que se encierra solo ya no puede deshacerlo.
  - **Ni correos ni texto en los logs**: la acción y la clase del error.
  - Errores `{"codigo", "texto"}` con el texto listo para mostrarse.
"""
from __future__ import annotations

import json
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from server import auth

log = logging.getLogger("miembros_admin")

PREFIJO = "/api/admin/miembros"
LARGO_MAXIMO_CORREO = 254
LARGO_MAXIMO_CUERPO = 2_048

ERRORES: dict[str, tuple[int, str]] = {
    "no_admin": (403, "Solo para administradores"),
    "no_nube": (503, "Suspender anota en las tablas del OS en DynamoDB, y este entorno todavía no "
                     "las usa."),
    "no_disponible": (503, "Este entorno no tiene el pool de cuentas configurado."),
    "correo_invalido": (422, "Ese correo no es válido."),
    "sin_cuenta": (404, "Esa persona no tiene cuenta en la plataforma: no hay nada que suspender."),
    "eres_tu": (422, "No puedes suspender tu propia cuenta."),
    "cognito_fallo": (503, "Cognito no respondió. No se cambió nada; inténtalo en unos minutos."),
    "sin_anotar": (503, "La cuenta ya cambió en Cognito, pero no se pudo anotar en el panel. Vuelve "
                        "a intentarlo: repetirlo no hace daño."),
}


def falla(codigo: str) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto})


def _exigir_admin() -> None:
    """La dependencia DEL ROUTER, igual que la del panel."""
    if not auth.es_admin():
        raise falla("no_admin")
    if db.os_backend() != "dynamo":
        raise falla("no_nube")


router = APIRouter(prefix=PREFIJO, tags=["miembros-admin"], dependencies=[Depends(_exigir_admin)])


async def _correo(request: Request) -> str:
    """El correo del cuerpo JSON, normalizado. 422 si no hay uno válido."""
    from tools import usuarios
    crudo = await request.body()
    try:
        cuerpo = json.loads(crudo) if len(crudo) <= LARGO_MAXIMO_CUERPO else None
    except (ValueError, RecursionError):
        cuerpo = None
    valor = cuerpo.get("correo") if isinstance(cuerpo, dict) else None
    if not isinstance(valor, str):
        raise falla("correo_invalido")
    correo, rechazo, _ = usuarios.revisar(valor)
    if rechazo or len(correo) > LARGO_MAXIMO_CORREO:
        raise falla("correo_invalido")
    return correo


def _cognito():
    pool = os.getenv("COGNITO_POOL_ID", "").strip()
    if not pool:
        raise falla("no_disponible")
    import boto3
    return boto3.client("cognito-idp"), pool


def _sub_de(cli, pool: str, correo: str) -> str:
    """El sub de su cuenta en Cognito. 404 si no tiene cuenta."""
    from tools import usuarios
    try:
        return usuarios._sub(cli.admin_get_user(UserPoolId=pool, Username=correo))
    except Exception as err:  # noqa: BLE001
        if type(err).__name__ == "UserNotFoundException" or \
                (getattr(err, "response", {}) or {}).get("Error", {}).get("Code") == "UserNotFoundException":
            raise falla("sin_cuenta") from None
        log.warning("miembros: Cognito no respondió al buscar la cuenta (%s)", type(err).__name__)
        raise falla("cognito_fallo") from None


def _respuesta(datos: dict) -> JSONResponse:
    return JSONResponse(datos, headers={"Cache-Control": "no-store"})


def _suspender(correo: str) -> dict:
    from pipeline.dynamo import skool_eventos as sk
    cli, pool = _cognito()
    if _sub_de(cli, pool, correo) == db.usuario_actual():
        raise falla("eres_tu")
    try:
        cli.admin_disable_user(UserPoolId=pool, Username=correo)
        cli.admin_user_global_sign_out(UserPoolId=pool, Username=correo)
    except Exception as err:  # noqa: BLE001
        log.warning("miembros: suspender falló en Cognito (%s)", type(err).__name__)
        raise falla("cognito_fallo") from None
    try:
        anotado = sk.suspender(correo)
    except Exception as err:  # noqa: BLE001
        log.warning("miembros: suspender no se anotó (%s)", type(err).__name__)
        raise falla("sin_anotar") from None
    log.info("miembros: suspendida una cuenta (fila: %s)", anotado)
    return {"estado": "suspendida", "anotado": anotado}


def _reactivar(correo: str) -> dict:
    from pipeline.dynamo import skool_eventos as sk
    cli, pool = _cognito()
    _sub_de(cli, pool, correo)
    try:
        cli.admin_enable_user(UserPoolId=pool, Username=correo)
    except Exception as err:  # noqa: BLE001
        log.warning("miembros: reactivar falló en Cognito (%s)", type(err).__name__)
        raise falla("cognito_fallo") from None
    try:
        anotado = sk.reactivar(correo)
    except Exception as err:  # noqa: BLE001
        log.warning("miembros: reactivar no se anotó (%s)", type(err).__name__)
        raise falla("sin_anotar") from None
    log.info("miembros: reactivada una cuenta (fila: %s)", anotado)
    return {"estado": "activa", "anotado": anotado}


@router.post("/suspender")
async def suspender(request: Request):
    correo = await _correo(request)
    return _respuesta(await run_in_threadpool(_suspender, correo))


@router.post("/reactivar")
async def reactivar(request: Request):
    correo = await _correo(request)
    return _respuesta(await run_in_threadpool(_reactivar, correo))
