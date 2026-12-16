"""OS·48 — sirve Irremplazables OS v4 (os/, compilado en os/dist) en /os/.

El OS va en la misma imagen y el mismo dominio que el API (D-H6): usa la sesión de Cognito de
siempre (la cookie `token`) sin CORS ni otro login. Es una sola página con router por hash
(#/inicio, #/roadmap…) y rutas relativas (`base: './'` en os/vite.config.ts), así que basta con
servir la carpeta tal cual.

Caché, igual que el Estudio (server/web.py):
  · /os/assets/*: nombres con hash → un año e `immutable`;
  · el HTML: `no-cache`, para que un deploy llegue en la siguiente carga.

El montaje es CONDICIONAL: sin os/dist (pytest, un clon sin `npm run build`) no se monta nada.
En la imagen, os/dist siempre existe: la etapa `os` del Dockerfile lo construye o falla el build.
Tiene que llamarse ANTES de `app.mount("/", …)` de static/: ese montaje se queda con todo.

El HTML no pide sesión (como /estudio/): lo que protege los datos es el API (/api/* exige el
token). `/os` sin barra lleva a `/os/` con un 302 relativo al sitio, no el 307 con URL absoluta de
StaticFiles (armada con el Host que llegue; detrás de API Gateway no es el de afuera).

OS como principal (pedido del dueño, 11 dic 2026; OS·48). Con OS_PRINCIPAL=1 en el entorno
(`os_principal` en infra/entornos.py: dev sí, prod no) el OS deja de vivir en /os/ y pasa a «/»:
  · «/» sirve el index del OS (con cualquier query: los utm_* no lo cambian) y /assets/* sus
    archivos con hash. El index pide ./assets/…, que desde «/» es /assets/….
  · /os y /os/ llevan a «/» con un 302. El navegador conserva el #/ruta (#/admin sigue igual).
    /os/assets/* se sigue sirviendo: una pestaña abierta antes del deploy no se rompe.
  · /estudio y /estudio/ (la principal del Estudio) llevan a «/» con su query. Ahí aterriza el
    login (static/callback.html y /entrar mandan a /estudio/), así que quien entra cae en el OS.
    Las pantallas de adentro del Estudio (/estudio/central/…) no cambian: cuándo se apaga el
    Estudio entero es D-H1.
Para ganarle a la portada y al /estudio/ de server/web.py, `montar` se llama en server/app.py
ANTES de la ruta «/» y de `web.montar`: en Starlette gana la primera ruta que casa.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

from server.web import INMUTABLE, NO_STORE

DIST = Path(__file__).resolve().parent.parent / "os" / "dist"
RAIZ = "/os"
VARIABLE = "OS_PRINCIPAL"


def es_principal() -> bool:
    """¿El OS es la página principal en este entorno? (OS_PRINCIPAL=1, lo pone el CDK)."""
    return os.environ.get(VARIABLE) == "1"


class _Assets(StaticFiles):
    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = INMUTABLE
        return resp


class _Pagina(StaticFiles):
    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def montar(app, dist: Path = DIST, principal: bool | None = None) -> list[str]:
    """Monta os/dist si está compilado: en /os/ o, como principal, en «/». Devuelve lo montado
    (vacío si no hay dist; sin dist la principal sigue siendo la portada)."""
    if not (dist / "index.html").is_file():
        return []
    if principal is None:
        principal = es_principal()
    montadas = []

    def _a(destino: str):
        async def redirigir(request: Request):
            q = f"?{request.url.query}" if request.url.query else ""
            return RedirectResponse(f"{destino}{q}", status_code=302, headers=NO_STORE)
        return redirigir

    if principal:
        index = dist / "index.html"

        async def pagina():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

        app.add_api_route("/", pagina, methods=["GET", "HEAD"], include_in_schema=False, name="os-principal")
        montadas.append("/")
        for i, ruta in enumerate((RAIZ, f"{RAIZ}/", "/estudio", "/estudio/")):
            app.add_api_route(ruta, _a("/"), methods=["GET", "HEAD"], include_in_schema=False, name=f"os-a-la-raiz-{i}")
        if (dist / "assets").is_dir():
            app.mount("/assets", _Assets(directory=dist / "assets"), name="os-assets-raiz")
            montadas.append("/assets")
    else:
        app.add_api_route(RAIZ, _a(f"{RAIZ}/"), methods=["GET", "HEAD"], include_in_schema=False, name="os-sin-barra")
    if (dist / "assets").is_dir():
        app.mount(f"{RAIZ}/assets", _Assets(directory=dist / "assets"), name="os-assets")
        montadas.append(f"{RAIZ}/assets")
    if not principal:
        app.mount(RAIZ, _Pagina(directory=dist, html=True), name="os")
        montadas.append(RAIZ)
    return montadas
