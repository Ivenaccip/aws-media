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
asistente (/api/automatiza/*, que no lee Aurora).

OS·45 — los créditos tienen su propio interruptor, `creditos` en infra/entornos.py:
donde va en False el CDK pone `CREDITOS=apagados` (y el monedero en
`CREDITOS_BACKEND=off`), y lo que cobra de él da 410 igual que la app vieja:
el saldo (/api/creditos), Imagen (y su moderador y sus estilos), la Copiadora,
competencia y clip. Lo que esas herramientas dejaron en S3 ya está en el índice de
OS·74 (`tools/indice_imagen.py`). Los workers descartan sus trabajos
(worker/lambda_worker.py) y el alta deja de abonar cortesía (tools/usuarios.py).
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


# OS·45 · lo que cobra del monedero. Mismos prefijos por segmento.
VARIABLE_CREDITOS = "CREDITOS"
CODIGO_CREDITOS = "creditos_apagados"
TEXTO_CREDITOS = ("Esta parte de la app se apagó en este entorno: los créditos y las "
                  "herramientas que cobraban de ellos se retiraron.")
RUTAS_CREDITOS: tuple[str, ...] = (
    "/api/creditos",          # el saldo y el buzón del monedero
    "/api/imagenes",          # Imagen: crear, editar, listar, archivo y pedidos
    "/api/estilos",           # los estilos de Imagen
    "/api/moderar",           # el guardrail del brief, antes de cobrar
    "/api/estilo",            # la Copiadora de estilos
    "/api/competencia",
    "/api/clip",
    "/crear-imagenes.html",
    "/editor-imagenes.html",
)


def apagada() -> bool:
    return os.getenv(VARIABLE, "").strip().lower() == "apagada"


def creditos_apagados() -> bool:
    return os.getenv(VARIABLE_CREDITOS, "").strip().lower() == "apagados"


def _bajo(ruta: str, prefijo: str) -> bool:
    return ruta == prefijo or ruta.startswith(prefijo + "/")


def ruta_apagada(ruta: str) -> bool:
    """¿Esta ruta es de la app vieja? No mira el interruptor."""
    if _bajo(ruta, MEDIA):
        return ruta != MEDIA_SIGUE
    return any(_bajo(ruta, p) for p in RUTAS_APAGADAS)


def ruta_de_creditos(ruta: str) -> bool:
    """¿Esta ruta cobra del monedero (OS·45)? No mira el interruptor."""
    return any(_bajo(ruta, p) for p in RUTAS_CREDITOS)


def respuesta() -> JSONResponse:
    return JSONResponse(status_code=410, content={"codigo": CODIGO, "texto": TEXTO})


def respuesta_creditos() -> JSONResponse:
    return JSONResponse(status_code=410, content={"codigo": CODIGO_CREDITOS,
                                                  "texto": TEXTO_CREDITOS})


async def middleware(request, call_next):
    """Corta antes de auth y antes del código de la ruta: no despierta a Aurora."""
    ruta = request.url.path
    if apagada() and ruta_apagada(ruta):
        return respuesta()
    if creditos_apagados() and ruta_de_creditos(ruta):
        return respuesta_creditos()
    return await call_next(request)
