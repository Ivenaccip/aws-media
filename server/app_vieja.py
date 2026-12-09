"""OS·75 y OS·76 — la app vieja se apaga por entorno, sin borrar código.

La app de edición (editor, proyectos, ediciones, shorts, media), MIX, los pagos,
el panel de admin viejo (server/admin_api.py) y /automatiza siguen en Aurora
aunque el OS ya viva en DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md, «Lo que todavía
usa Aurora»). Se apagan antes que Aurora, primero en dev.

El interruptor es `app_vieja` en infra/entornos.py. Donde va en False, el CDK
pone `APP_VIEJA=apagada` en la Lambda del API y en los workers, y entonces:

- las rutas de abajo responden 410 con `{"codigo","texto"}`, antes de llegar a
  su código, así que no despiertan a Aurora;
- /automatiza deja de servirse, igual que en prod sin RAG·30
  (pipeline/publico.py `publicado`);
- los workers descartan los trabajos de la app vieja (worker/lambda_worker.py,
  worker/publico.py).

Lo que el OS usa no se toca: COI, biblioteca, la pestaña de clases del admin, el
panel nuevo (server/panel_admin_api.py), la pregunta del OS, /api/acceso y el
asistente (/api/automatiza/*, que no lee Aurora). Los créditos, Imagen y la Copiadora son
de OS·45 (sesión «Fase 1 y RAG») y por eso no están en la lista.
"""
from __future__ import annotations

import os

from fastapi.responses import JSONResponse

VARIABLE = "APP_VIEJA"

CODIGO = "app_apagada"
TEXTO = ("Esta parte de la app se apagó en este entorno: la app de edición se "
         "retira junto con Aurora.")

# Prefijos por segmento: «/api/mix» apaga /api/mix y /api/mix/..., no /api/mixto.
RUTAS_APAGADAS: tuple[str, ...] = (
    # OS·76 · la app de edición
    "/editor",            # editor, importar, overlays, publicar, b-roll
    "/api/proyectos",
    "/api/slots",
    "/api/edicion",       # incluye /api/edicion/proyectos
    "/api/editar",
    "/api/shorts",
    "/api/trabajos",
    "/api/pagos",
    # OS·76 · MIX
    "/api/mix",
    # OS·75 · el panel de admin viejo. El nuevo y la pestaña de clases siguen.
    "/api/admin/resumen",
    "/api/admin/usuarios",
    "/api/admin/costes",
)

# /api/media guarda proyectos del editor en Aurora; solo /config es de entorno.
MEDIA = "/api/media"
MEDIA_SIGUE = "/api/media/config"


def apagada() -> bool:
    return os.getenv(VARIABLE, "").strip().lower() == "apagada"


def _bajo(ruta: str, prefijo: str) -> bool:
    return ruta == prefijo or ruta.startswith(prefijo + "/")


def ruta_apagada(ruta: str) -> bool:
    """¿Esta ruta es de la app vieja? No mira el interruptor."""
    if _bajo(ruta, MEDIA):
        return ruta != MEDIA_SIGUE
    return any(_bajo(ruta, p) for p in RUTAS_APAGADAS)


def respuesta() -> JSONResponse:
    return JSONResponse(status_code=410, content={"codigo": CODIGO, "texto": TEXTO})


async def middleware(request, call_next):
    """Corta antes de auth y antes del código de la ruta: no despierta a Aurora."""
    if apagada() and ruta_apagada(request.url.path):
        return respuesta()
    return await call_next(request)
