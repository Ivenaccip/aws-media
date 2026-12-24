"""Las preguntas de «Pregúntale a la clase» guardadas sin nombre, para el panel del admin.

    GET /api/admin/preguntas[?cobertura=alta|parcial|ninguna][&desde=<siguiente>]
      → {"total", "por_cobertura": {"alta", "parcial", "ninguna"},
         "por_clase": [{"leccion_id", "titulo", "veces"}],
         "preguntas": [{"texto", "dia", "cobertura", "clases": [{"leccion_id", "titulo"}]}],
         "siguiente": "<cursor>" | null}

Solo admin. Lo guarda `server/os_pregunta_api.py` con `AULA_GUARDA_PREGUNTAS=1` (dev sí, prod no);
la forma y las reglas viven en `pipeline/dynamo/preguntas_clase.py`:

  - Solo los últimos `preguntas_clase.DIAS` días (30), de lo más nuevo a lo más viejo, aunque el
    TTL de DynamoDB todavía no haya borrado lo vencido.
  - `por_cobertura` es de todo (sin el filtro); `total`, `por_clase` y `preguntas` respetan
    `?cobertura`. 50 por página; `siguiente` es un cursor opaco para `?desde=`, null al final.
  - Los títulos salen del catálogo de hoy; una lección que ya no está muestra su `leccion_id`.
  - No hay quién ni hora: la fila no los tiene.

Errores, como los otros del admin: 403 `no_admin`, 503 `no_nube` y `no_disponible`, 422
`cobertura_invalida` y `desde_invalido`.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from pipeline.dynamo import preguntas_clase
from server import auth

log = logging.getLogger("preguntas_admin_api")

ERRORES: dict[str, tuple[int, str]] = {
    "no_admin": (403, "Solo para administradores"),
    "no_nube": (503, "Las preguntas guardadas solo existen con el OS en DynamoDB."),
    "no_disponible": (503, "No se pudieron leer las preguntas. Inténtalo en unos minutos."),
    "cobertura_invalida": (422, "La cobertura es alta, parcial o ninguna."),
    "desde_invalido": (422, "Esa página ya no existe. Vuelve a la primera."),
}


def falla(codigo: str) -> HTTPException:
    status, texto = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto})


def _exigir_admin() -> None:
    """La dependencia DEL ROUTER, igual que la del panel: 403 si el token no trae el grupo
    `admin` (sin token, el middleware ya respondió 401); 503 si el OS no vive en DynamoDB."""
    if not auth.es_admin():
        raise falla("no_admin")
    if db.os_backend() != "dynamo":
        raise falla("no_nube")


router = APIRouter(prefix="/api/admin/preguntas", tags=["preguntas-admin"],
                   dependencies=[Depends(_exigir_admin)])


def _titulos() -> dict[str, str]:
    from server import os_pregunta_api
    lecciones, _ = os_pregunta_api._catalogo()
    return {l.id: l.titulo for l in lecciones}


@router.get("")
async def listar(request: Request):
    cobertura = request.query_params.get("cobertura") or None
    desde = request.query_params.get("desde") or None
    if cobertura is not None and cobertura not in preguntas_clase.COBERTURAS:
        raise falla("cobertura_invalida")
    try:
        datos = await run_in_threadpool(preguntas_clase.listar, cobertura, desde)
    except preguntas_clase.CursorInvalido:
        raise falla("desde_invalido") from None
    except Exception as err:  # noqa: BLE001
        log.warning("preguntas admin: no se pudo leer (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    try:
        titulos = await run_in_threadpool(_titulos)
    except Exception as err:  # noqa: BLE001 — sin catálogo, el id hace de título
        log.warning("preguntas admin: el catálogo no carga (%s)", type(err).__name__)
        titulos = {}

    def clase(leccion_id: str) -> dict:
        return {"leccion_id": leccion_id, "titulo": titulos.get(leccion_id, leccion_id)}

    return JSONResponse({
        "total": datos["total"],
        "por_cobertura": datos["por_cobertura"],
        "por_clase": [{**clase(l), "veces": n} for l, n in datos["por_clase"]],
        "preguntas": [{**p, "clases": [clase(c) for c in p["clases"]]} for p in datos["preguntas"]],
        "siguiente": datos["siguiente"],
    }, headers={"Cache-Control": "no-store"})
