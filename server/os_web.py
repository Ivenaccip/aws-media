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
"""
from __future__ import annotations

from pathlib import Path

from fastapi.responses import RedirectResponse
from starlette.staticfiles import StaticFiles

from server.web import INMUTABLE, NO_STORE

DIST = Path(__file__).resolve().parent.parent / "os" / "dist"
RAIZ = "/os"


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


def montar(app, dist: Path = DIST) -> list[str]:
    """Monta os/dist en /os/ si está compilado. Devuelve lo montado (vacío si no hay dist)."""
    if not (dist / "index.html").is_file():
        return []
    montadas = []

    async def sin_barra():
        return RedirectResponse(f"{RAIZ}/", status_code=302, headers=NO_STORE)

    app.add_api_route(RAIZ, sin_barra, methods=["GET", "HEAD"], include_in_schema=False, name="os-sin-barra")
    if (dist / "assets").is_dir():
        app.mount(f"{RAIZ}/assets", _Assets(directory=dist / "assets"), name="os-assets")
        montadas.append(f"{RAIZ}/assets")
    app.mount(RAIZ, _Pagina(directory=dist, html=True), name="os")
    montadas.append(RAIZ)
    return montadas
