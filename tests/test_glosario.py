"""/glosario — la página pública con las palabras técnicas de las clases.

  · abre sin sesión en dev y en producción: con la app vieja apagada y sin /automatiza;
  · cabe en la CSP de lo público (nada en línea) y sus archivos salen;
  · las palabras están completas y sus enlaces llevan a palabras que existen;
  · sus colores salen de los tokens del OS (decisión del dueño, 22-dic-2026), no de la
    paleta que vigila tests/test_m20_paleta.py.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from tests.test_m20_paleta import CON_PALETA_DEL_OS, _colores

RAIZ = Path(__file__).resolve().parent.parent
STATIC = RAIZ / "static"
HTML = (STATIC / "glosario.html").read_text(encoding="utf-8")
JS = (STATIC / "glosario.js").read_text(encoding="utf-8")


def _glosario() -> dict:
    texto = (STATIC / "glosario-datos.js").read_text(encoding="utf-8")
    return json.loads(texto.split("const GLOSARIO =", 1)[1].rstrip().rstrip(";"))


GLOSARIO = _glosario()
PALABRAS = GLOSARIO["palabras"]
IDS = {p["id"] for p in PALABRAS}


@pytest.fixture
def nube(monkeypatch):
    """Como dev y prod: login exigido, sin /automatiza y con la app vieja apagada."""
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setenv("JOBS_BACKEND", "aws")
    monkeypatch.delenv("PUBLICO_QUEUE_URL", raising=False)
    monkeypatch.setenv("APP_VIEJA", "apagada")
    monkeypatch.setenv("CREDITOS", "apagados")
    from server.app import app
    return TestClient(app)


# ---------------------------------------------------------------------------
# la página

@pytest.mark.parametrize("metodo", ["get", "head"])
@pytest.mark.parametrize("ruta", ["/glosario", "/glosario?termino=token"])
def test_abre_sin_sesion_y_con_su_csp(nube, metodo, ruta):
    r = getattr(nube, metodo)(ruta, follow_redirects=False)
    assert r.status_code == 200
    assert "'unsafe-inline'" not in r.headers["content-security-policy"]
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-cache"


def test_solo_se_indexa_en_el_dominio(nube):
    assert nube.get("/glosario").headers["x-robots-tag"] == "noindex, nofollow"
    r = nube.get("/glosario", headers={"host": "irremplazables.xyz"})
    assert "x-robots-tag" not in r.headers


@pytest.mark.parametrize("ruta", ["/glosario/", "/glosario.html"])
def test_las_otras_direcciones_llevan_a_la_limpia_con_su_palabra(nube, ruta):
    r = nube.get(f"{ruta}?termino=token", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/glosario?termino=token"


def test_todo_lo_que_pide_la_pagina_sale(nube):
    css = (STATIC / "glosario.css").read_text(encoding="utf-8")
    pide = set(re.findall(r'(?:src|href)="(/[\w./-]+\.\w+)"', HTML)) | set(re.findall(r"url\('(/[^']+)'\)", css))
    assert {"/glosario.css", "/glosario.js", "/glosario-datos.js"} <= pide and len(pide) == 6
    for archivo in pide:
        assert nube.get(archivo).status_code == 200, archivo
    for fuente in (a for a in pide if a.endswith(".woff2")):
        r = nube.get(fuente)
        assert r.headers["content-type"] == "font/woff2" and "immutable" in r.headers["cache-control"]


def test_nada_en_linea():
    """Con style-src y script-src 'self' el navegador tira lo que vaya en línea sin
    avisar; también el style="…" que el JS meta con innerHTML."""
    html = re.sub(r"<!--.*?-->", "", HTML, flags=re.S)
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.I), "<script> en línea"
    assert not re.search(r"<style\b", html, re.I), "<style>"
    codigo = "\n".join(l for l in JS.splitlines() if not l.lstrip().startswith("//"))
    for texto in (html, codigo):
        assert not re.search(r"\sstyle\s*=\s*[\"']", texto, re.I), "atributo style="
        assert not re.search(r"<[^>]*\son[a-z]+\s*=", texto, re.I), "manejador on…= en línea"


@pytest.mark.parametrize("copia", ["static/robots.txt", "server/sin_automatiza/robots.txt"])
def test_los_buscadores_pueden_leerlo(copia):
    reglas = (RAIZ / copia).read_text(encoding="utf-8").splitlines()
    for r in ("/glosario$", "/glosario?", "/glosario.css", "/glosario.js", "/glosario-datos.js"):
        assert f"Allow: {r}" in reglas, r


# ---------------------------------------------------------------------------
# las palabras

def test_son_las_76_que_eligio_el_dueno():
    assert len(PALABRAS) == len(IDS) == 76
    assert len({p["nombre"] for p in PALABRAS}) == 76


@pytest.mark.parametrize("p", PALABRAS, ids=lambda p: p["id"])
def test_cada_palabra_esta_completa(p):
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", p["id"])
    assert p["nombre"] and p["significado"].endswith(".") and p["ejemplo"]
    assert 0 <= p["familia"] < len(GLOSARIO["familias"])
    assert p["sigue"] and set(p["sigue"]) <= IDS - {p["id"]}, "«Sigue con» lleva a una palabra que no existe"
    assert p["veces"] > 0
    url = urlparse(p["clase"]["url"])
    assert url.scheme == "https" and url.netloc == "www.skool.com"
    assert p["clase"]["nombre"] and re.fullmatch(r"\d+:\d\d(:\d\d)?", p["clase"]["minuto"])


def test_ninguna_familia_se_queda_sin_palabras():
    assert {p["familia"] for p in PALABRAS} == set(range(len(GLOSARIO["familias"])))


def test_los_enlaces_dentro_de_las_definiciones_existen():
    cruces = re.search(r"const CRUCES = \[(.*?)\n\];", JS, re.S).group(1)
    destinos = re.findall(r"\['[^']+', '([^']+)'\]", cruces)
    assert destinos and set(destinos) <= IDS


# ---------------------------------------------------------------------------
# los colores

def test_los_colores_salen_de_los_tokens_del_os():
    tokens = _colores((RAIZ / "os" / "src" / "styles" / "tokens.css").read_text(encoding="utf-8"))
    opacos = {c for c in tokens if c.startswith("#")}
    tonos = {tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in opacos}
    for nombre in CON_PALETA_DEL_OS:
        # los &#…; de las entidades no son colores
        for c in _colores(re.sub(r"&#\w*", "", (STATIC / nombre).read_text(encoding="utf-8"))):
            if c.startswith("#"):
                assert c in opacos, f"{nombre}: {c} no es un color del OS"
            else:       # sombras y brillos: un tono del OS, más claro
                assert tuple(int(x) for x in c[5:-1].split(",")[:3]) in tonos, f"{nombre}: {c}"
