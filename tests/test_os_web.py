"""OS·48 — el OS (os/dist) servido en /os/ (o en «/» como principal) por `server/os_web.py`, y su
etapa en el Dockerfile."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import os_web

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def dist_falso(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(
        '<!doctype html><script type="module" src="./assets/index-abc.js"></script>', encoding="utf-8")
    (tmp_path / "assets" / "index-abc.js").write_text("console.log('os')", encoding="utf-8")
    return tmp_path


def _cliente(dist, principal=False):
    app = FastAPI()
    montadas = os_web.montar(app, dist, principal=principal)
    return TestClient(app, follow_redirects=False), montadas


def test_sin_dist_no_se_monta_nada(tmp_path):
    assert _cliente(tmp_path)[1] == []


def test_sirve_el_index_y_revalida(dist_falso):
    c, montadas = _cliente(dist_falso)
    assert montadas == ["/os/assets", "/os"]
    r = c.get("/os/")
    assert r.status_code == 200 and "index-abc.js" in r.text
    assert r.headers["cache-control"] == "no-cache"


def test_los_assets_son_inmutables(dist_falso):
    c, _ = _cliente(dist_falso)
    r = c.get("/os/assets/index-abc.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]


def test_sin_barra_va_con_302_relativo(dist_falso):
    c, _ = _cliente(dist_falso)
    r = c.get("/os")
    assert r.status_code == 302 and r.headers["location"] == "/os/"
    assert r.headers["cache-control"] == "no-store"


def test_un_asset_que_no_existe_da_404(dist_falso):
    c, _ = _cliente(dist_falso)
    assert c.get("/os/assets/no-existe.js").status_code == 404


def test_el_html_no_pide_sesion_pero_el_api_si():
    from server import auth
    assert not "/os/".startswith(auth.PREFIJOS_PROTEGIDOS)
    assert "/api/os/pregunta".startswith(auth.PREFIJOS_PROTEGIDOS)


def test_en_la_app_real_os_va_antes_que_la_raiz():
    fuente = (RAIZ / "server" / "app.py").read_text(encoding="utf-8")
    assert fuente.index("os_web.montar(app)") < fuente.index('app.mount("/"')


def test_el_os_usa_rutas_relativas_y_router_por_hash():
    """Si `base` deja de ser './', el index pediría /assets/… y no /os/assets/…."""
    vite = (RAIZ / "os" / "vite.config.ts").read_text(encoding="utf-8")
    assert re.search(r"base:\s*'\./'", vite)


def test_la_etapa_os_del_dockerfile_prueba_compila_y_entra_a_la_imagen():
    codigo = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    web = re.findall(r"^FROM node:(\S+) AS web$", codigo, re.M)
    os_ = re.findall(r"^FROM node:(\S+) AS os$", codigo, re.M)
    assert os_ and os_ == web, "la etapa os usa el mismo Node que la etapa web"
    etapa = codigo[codigo.index("AS os"):codigo.index("FROM python:")]
    assert etapa.index("npm ci") < etapa.index("npm test") < etapa.index("npm run build")
    assert "COPY --from=os /repo/os/dist os/dist" in codigo
    assert codigo.index("COPY . .") < codigo.index("COPY --from=os")
    assert "os/dist/" in (RAIZ / ".dockerignore").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# El OS como principal (OS_PRINCIPAL=1; pedido del dueño, 11 dic 2026)

def test_la_bandera_sale_del_entorno(monkeypatch):
    monkeypatch.delenv("OS_PRINCIPAL", raising=False)
    assert not os_web.es_principal()
    monkeypatch.setenv("OS_PRINCIPAL", "0")
    assert not os_web.es_principal()
    monkeypatch.setenv("OS_PRINCIPAL", "1")
    assert os_web.es_principal()


def test_sin_bandera_la_raiz_no_es_del_os(dist_falso):
    c, _ = _cliente(dist_falso)
    assert c.get("/").status_code == 404
    assert c.get("/estudio/").status_code == 404


def test_sin_dist_la_bandera_no_monta_nada(tmp_path):
    assert _cliente(tmp_path, principal=True)[1] == []


def test_principal_sirve_el_os_en_la_raiz(dist_falso):
    c, montadas = _cliente(dist_falso, principal=True)
    assert montadas == ["/", "/assets", "/os/assets"]
    for url in ("/", "/?utm_source=skool"):
        r = c.get(url)
        assert r.status_code == 200 and "index-abc.js" in r.text, url
        assert r.headers["cache-control"] == "no-cache"
    assert c.head("/").status_code == 200


def test_principal_los_assets_van_en_la_raiz_y_siguen_en_os(dist_falso):
    c, _ = _cliente(dist_falso, principal=True)
    for url in ("/assets/index-abc.js", "/os/assets/index-abc.js"):
        r = c.get(url)
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"], url
    assert c.get("/assets/no-existe.js").status_code == 404


@pytest.mark.parametrize("url,destino", [
    ("/os", "/"), ("/os/", "/"), ("/os/?x=1", "/?x=1"),
    ("/estudio", "/"), ("/estudio/", "/"), ("/estudio/?blotato=conectar", "/?blotato=conectar"),
])
def test_principal_os_y_estudio_llevan_a_la_raiz(dist_falso, url, destino):
    c, _ = _cliente(dist_falso, principal=True)
    r = c.get(url)
    assert r.status_code == 302 and r.headers["location"] == destino
    assert r.headers["cache-control"] == "no-store"


def test_principal_le_gana_a_lo_que_se_registra_despues(dist_falso):
    """En la app real la portada («/»), /estudio/ (server/web.py) y static/ («/») se registran
    después de os_web.montar: con la bandera, gana el OS; sin ella, siguen ellos."""
    from fastapi.responses import PlainTextResponse

    def app_como_la_real(principal):
        app = FastAPI()
        os_web.montar(app, dist_falso, principal=principal)
        app.add_api_route("/", lambda: PlainTextResponse("portada"), methods=["GET"])
        app.add_api_route("/estudio/", lambda: PlainTextResponse("estudio"), methods=["GET"])
        return TestClient(app, follow_redirects=False)

    c = app_como_la_real(True)
    assert "index-abc.js" in c.get("/").text
    assert c.get("/estudio/").headers["location"] == "/"
    c = app_como_la_real(False)
    assert c.get("/").text == "portada"
    assert c.get("/estudio/").text == "estudio"


def test_en_la_app_real_os_va_antes_que_la_portada_y_el_estudio():
    fuente = (RAIZ / "server" / "app.py").read_text(encoding="utf-8")
    i = fuente.index("os_web.montar(app)")
    assert i < fuente.index("def _portada(") < fuente.index('app.mount("/"')
    assert i < fuente.index("def _estudio_sin_barra(")
    assert i < fuente.index("web.montar(app)")
