"""El panel de administrador del OS, en SOLO LECTURA (docs/os-v4/HANDOFF-ADMIN.md, R1 a R3).

    GET /api/admin/panel/costos?mes=AAAA-MM&herramienta=coi
                                              R1 · costos de IA del mes (el contador de D-M4), de
                                                   todas las herramientas o de una
    GET /api/admin/panel/miembros             R2 · el export de Skool, quién tiene cuenta y su
                                                   última invitación
    GET /api/admin/panel/invitador            R3 · el invitador de un vistazo (D-H3: monitor)

Lo lee `pipeline/dynamo/panel.py`. Todo se calcula al abrir (D-H5): sin tareas programadas.

Reglas, las mismas que `server/clases_admin_api.py`:

  - **Solo el grupo `admin`, por el ROUTER.** `_exigir_admin` es una dependencia del router: una
    ruta nueva no puede olvidarla. `tests/test_panel_admin.py` recorre las rutas de la app y exige
    401 sin token y 403 sin el grupo en TODO lo que cuelgue de `/api/admin/panel`. Cuando exista el
    rol coach (D-H4), lo que él pueda ver va en un router propio que declare su puerta; este se
    queda solo para `admin` (costos e invitador no son para coach).
  - **Solo DynamoDB.** Estas vistas no tienen gemelo en Aurora: si `OS_BACKEND` no es `dynamo`, 503
    `no_nube` (en local con json, o en un entorno que todavía lee Aurora).
  - **Nada se escribe.** Solo hay GET.
  - **Ni correos ni texto de nadie en los logs**: el log lleva la vista y la clase del error. Los
    correos van en la respuesta, que solo ve un admin.
  - Errores `{"codigo", "texto"}` con el texto listo para mostrarse; respuestas con
    `Cache-Control: no-store` (llevan correos).
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from pipeline import db
from server import auth

log = logging.getLogger("panel_admin")

PREFIJO = "/api/admin/panel"
_SIN_CACHE = {"Cache-Control": "no-store"}

ERRORES: dict[str, tuple[int, str]] = {
    "no_admin": (403, "Solo para administradores"),
    "no_nube": (503, "El panel lee las tablas del OS en DynamoDB, y este entorno todavía no las "
                     "usa."),
    "no_disponible": (503, "El panel no pudo leer los datos ahora. Inténtalo en unos minutos."),
    "mes_invalido": (422, "El mes va como año-mes, por ejemplo 2026-12."),
    "herramienta_invalida": (422, "La herramienta va en minúsculas, por ejemplo coi."),
}


def falla(codigo: str, texto: str | None = None) -> HTTPException:
    status, base = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto or base})


def _exigir_admin() -> None:
    """La dependencia DEL ROUTER. 403 si el token no trae el grupo `admin` (sin token, el
    middleware ya respondió 401); 503 si el estado del OS no vive en DynamoDB."""
    if not auth.es_admin():
        raise falla("no_admin")
    if db.os_backend() != "dynamo":
        raise falla("no_nube")


router = APIRouter(prefix=PREFIJO, tags=["panel-admin"], dependencies=[Depends(_exigir_admin)])


def _leer(vista: str, fn: Callable, *args) -> Any:
    """Una lectura del panel. Si DynamoDB falla, 503 limpio: el mensaje de la excepción no sale
    (trae nombres de tablas y de la cuenta)."""
    try:
        return fn(*args)
    except Exception as err:  # noqa: BLE001 — solo la clase del error va al log
        log.warning("panel: la vista %s falló (%s)", vista, type(err).__name__)
        raise falla("no_disponible") from None


def _respuesta(datos: dict) -> JSONResponse:
    return JSONResponse(datos, headers=_SIN_CACHE)


@router.get("/costos")
def costos(mes: str | None = None, herramienta: str | None = None):
    from pipeline.dynamo import costos as contador, panel
    if mes and not contador.MES.fullmatch(mes):
        raise falla("mes_invalido")
    # Una herramienta que no anota (o que no existe) NO es error: es un mes en ceros. Solo se
    # rechaza lo que no podría ser el nombre de una.
    if herramienta and not contador.HERRAMIENTA.fullmatch(herramienta):
        raise falla("herramienta_invalida")
    return _respuesta(_leer("costos", panel.costos, mes or None, herramienta or None))


@router.get("/miembros")
def miembros():
    from pipeline.dynamo import panel
    return _respuesta(_leer("miembros", panel.miembros))


@router.get("/invitador")
def invitador():
    from pipeline.dynamo import panel
    return _respuesta(_leer("invitador", panel.invitador))
