"""/temario — el «Diccionario de la IA», la página pública con las palabras técnicas de las clases.

  · abre sin sesión en dev y en producción: con la app vieja apagada y sin /automatiza;
  · cabe en la CSP de lo público (nada en línea) y sus archivos salen;
  · las palabras están completas y sus enlaces llevan a palabras que existen;
  · cada grupo tiene su color (dueño, 26-dic-2026), escrito solo en glosario.css, y todo lo
    que se lee encima contrasta lo suficiente.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from server import diccionario
from server.diccionario import datos
from tests.test_m20_paleta import CON_SU_PALETA, _colores

RAIZ = Path(__file__).resolve().parent.parent
STATIC = RAIZ / "static"
HTML = (STATIC / "glosario.html").read_text(encoding="utf-8")
JS = "\n".join((STATIC / n).read_text(encoding="utf-8") for n in ("glosario.js", "glosario-mapa.js", "glosario-entrada.js"))
CSS = (STATIC / "glosario.css").read_text(encoding="utf-8")


GLOSARIO = json.loads(diccionario.js()[0].removeprefix("const GLOSARIO = ").rstrip().rstrip(";"))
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
@pytest.mark.parametrize("ruta", ["/temario", "/temario?termino=token", "/temario/palabras", "/temario/token"])
def test_abre_sin_sesion_y_con_su_csp(nube, metodo, ruta):
    r = getattr(nube, metodo)(ruta, follow_redirects=False)
    assert r.status_code == 200
    assert "'unsafe-inline'" not in r.headers["content-security-policy"]
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-cache"


def test_solo_se_indexa_en_el_dominio(nube):
    assert nube.get("/temario").headers["x-robots-tag"] == "noindex, nofollow"
    r = nube.get("/temario", headers={"host": "irremplazables.xyz"})
    assert "x-robots-tag" not in r.headers


@pytest.mark.parametrize("ruta", ["/temario/", "/glosario", "/glosario/", "/glosario.html"])
def test_las_otras_direcciones_llevan_a_la_limpia_con_su_palabra(nube, ruta):
    r = nube.get(f"{ruta}?termino=token", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/temario?termino=token"
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("ruta, va", [("/glosario/token", "/temario/token"), ("/glosario/palabras", "/temario/palabras"),
                                      ("/glosario/token/", "/temario/token"), ("/temario/token/", "/temario/token"),
                                      ("/temario/palabras/", "/temario/palabras")])
def test_las_palabras_de_la_direccion_de_antes_llevan_a_la_nueva(nube, ruta, va):
    r = nube.get(ruta, follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == va
    assert nube.get("/glosario/nada", follow_redirects=False).status_code == 404


def test_todo_lo_que_pide_la_pagina_sale(nube):
    pide = set(re.findall(r'(?:src|href)="(/[\w./-]+\.\w+)"', HTML)) | set(re.findall(r"url\('(/[^']+)'\)", CSS + JS)) | set(re.findall(r"\.src = '(/[^']+)'", JS))
    assert {"/glosario.css", "/glosario.js", "/glosario-mapa.js", "/glosario-datos.js", "/glosario-grano.png", "/llms.txt", "/temario/palabras.md"} <= pide
    assert len(pide) == 14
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
    for r in ("/temario$", "/temario?", "/temario/", "/sitemap.xml$", "/glosario$", "/glosario?", "/glosario/", "/glosario.css", "/glosario.js", "/glosario-"):
        assert f"Allow: {r}" in reglas, r
    assert "Sitemap: https://irremplazables.xyz/sitemap.xml" in reglas


# Los nombres que publica cada quien (27-dic-2026): OpenAI, Anthropic, Perplexity, Google, Bing y Apple.
ASISTENTES = ["OAI-SearchBot", "ChatGPT-User", "GPTBot", "Claude-SearchBot", "Claude-User", "ClaudeBot", "PerplexityBot",
              "Perplexity-User", "Googlebot", "Google-Extended", "Bingbot", "Applebot", "Applebot-Extended"]


@pytest.mark.parametrize("copia", ["static/robots.txt", "server/sin_automatiza/robots.txt"])
def test_los_asistentes_tienen_las_reglas_de_todos(copia):
    """Un solo grupo: un bot con grupo propio ignora el de «*» y se quedaría sin el Disallow."""
    lineas = [r for r in (RAIZ / copia).read_text(encoding="utf-8").splitlines() if r and not r.startswith("#")]
    agentes = [r.split(": ", 1)[1] for r in lineas if r.startswith("User-agent:")]
    assert agentes == ["*", *ASISTENTES] and all(r.startswith("User-agent:") for r in lineas[:len(agentes)])
    assert {"Allow: /llms.txt$", "Allow: /llms-full.txt$", "Allow: /temario/", "Disallow: /"} <= set(lineas)


@pytest.mark.parametrize("con_automatiza", [False, True])
def test_robots_no_se_queda_guardado_cuatro_horas(nube, monkeypatch, con_automatiza):
    monkeypatch.setattr("pipeline.publico.publicado", lambda: con_automatiza)
    r = nube.get("/robots.txt")
    assert ("/automatiza$" in r.text) is con_automatiza
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache" and r.headers["cloudflare-cdn-cache-control"] == "max-age=60"


@pytest.mark.parametrize("ruta,tipo", [("/llms.txt", "text/plain"), ("/llms-full.txt", "text/plain"),
                                       ("/temario/token.md", "text/markdown"), ("/temario/palabras.md", "text/markdown")])
def test_lo_de_los_asistentes_abre_sin_sesion(nube, ruta, tipo):
    r = nube.get(ruta, headers={"host": "irremplazables.xyz"})
    assert r.status_code == 200 and r.headers["content-type"] == f"{tipo}; charset=utf-8" and "x-robots-tag" not in r.headers
    assert nube.head(ruta).status_code == 200 and nube.get(ruta).headers["x-robots-tag"] == "noindex, nofollow"
    assert nube.get(ruta, headers={"if-none-match": r.headers["etag"]}).status_code == 304
    if ruta.endswith(".md"):     # la original, para el buscador, es la página
        assert r.headers["link"] == f'<https://irremplazables.xyz{ruta[:-3]}>; rel="canonical"'


def test_llms_txt_trae_las_76_y_todo_lo_que_enlaza_abre(nube):
    texto = nube.get("/llms.txt").text
    lineas = texto.splitlines()
    assert lineas[0].startswith("# ") and lineas[2].startswith("> ") and texto.count("\n# ") == 0      # llmstxt.org
    assert [l[3:] for l in lineas if l.startswith("## ")] == [*GLOSARIO["familias"], "Herramienta gratis", "Todo junto"]
    enlaces = re.findall(r"^- \[[^\]]+\]\(https://irremplazables\.xyz([^)]+)\): .", texto, re.M)
    assert {f"/temario/{i}.md" for i in IDS} | {"/coi", "/llms-full.txt", "/temario/palabras", "/temario"} == set(enlaces) and len(enlaces) == 80
    for ruta in enlaces:
        assert nube.get(ruta, follow_redirects=False).status_code == 200, ruta


@pytest.mark.parametrize("p", PALABRAS, ids=lambda p: p["id"])
def test_cada_palabra_en_texto_dice_lo_mismo(p):
    texto, completo, pagina = diccionario.texto(p["id"]), diccionario.llms_completo(), diccionario.pagina(p["id"])
    assert texto.startswith(f"# {p['nombre']}\n\n> {p['significado']}\n") and p["ejemplo"] in texto
    assert f"## {p['nombre']}\n\n> {p['significado']}\n" in completo and "[[" not in texto + completo
    assert "miembros" not in texto and "skool.com" not in texto
    assert f'<link rel="alternate" type="text/markdown" href="/temario/{p["id"]}.md">' in pagina
    assert '<link rel="describedby" type="text/plain" href="/llms.txt">' in pagina


def test_lo_que_no_existe_en_texto_es_404(nube):
    assert nube.get("/temario/nada.md").status_code == nube.get("/temario/.md").status_code == 404


def test_el_sitemap_trae_coi_el_mapa_la_lista_y_las_76(nube):
    r = nube.get("/sitemap.xml", headers={"host": "irremplazables.xyz"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml") and "x-robots-tag" not in r.headers
    urls = re.findall(r"<loc>https://irremplazables\.xyz([^<]+)</loc>", r.text)
    assert urls[:3] == ["/coi", "/temario", "/temario/palabras"] and set(urls[3:]) == {f"/temario/{i}" for i in IDS} and len(urls) == 79
    for u in urls:
        assert nube.get(u, follow_redirects=False).status_code == 200, u
    assert nube.get("/sitemap.xml").headers["x-robots-tag"] == "noindex, nofollow"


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


# ---------------------------------------------------------------------------
# los colores

def _lum(h: str) -> float:
    canales = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in canales)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste(a: str, b: str) -> float:
    claro, oscuro = sorted((_lum(a), _lum(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def _mezcla(encima: str, debajo: str, alfa: float) -> str:
    return "#" + "".join(f"{round(int(encima[i:i + 2], 16) * alfa + int(debajo[i:i + 2], 16) * (1 - alfa)):02x}"
                         for i in (1, 3, 5))


def _temas() -> dict[str, dict[str, str]]:
    bloques = re.findall(r'^body(?:\[data-familia="(\d)"\])?\{(--mapa[^}]+)\}', CSS, re.M)
    return {f or "todo": dict(re.findall(r"--(\w+):(#[0-9a-f]{6})", cuerpo)) for f, cuerpo in bloques}


def test_cada_grupo_tiene_su_color_y_ninguno_se_repite():
    grupos = [str(i) for i in range(len(GLOSARIO["familias"]))]
    temas = _temas()
    assert sorted(temas) == sorted([*grupos, "todo"])
    assert len({t["panel"] for t in temas.values()}) == len(temas)
    puntos = dict(re.findall(r"--punto-(\d):(#[0-9a-f]{6})", CSS))
    assert sorted(puntos) == grupos and len(set(puntos.values())) == len(grupos)
    for f, color in puntos.items():      # las bolitas del mapa completo, sobre negro
        assert _contraste(color, temas["todo"]["mapa"]) >= 4.5, f


@pytest.mark.parametrize("grupo", sorted(_temas()))
def test_todo_se_puede_leer_en_cada_color(grupo):
    """WCAG AA. Los rótulos chicos van a .86 de opacidad: se miden así."""
    tema = _temas()[grupo]
    assert set(re.findall(r"opacity:(\.\d+)", CSS)) == {".86"}
    for fondo in (tema["mapa"], tema["panel"]):
        assert _contraste(tema["tinta"], fondo) >= 4.5
        assert _contraste(_mezcla(tema["tinta"], fondo, 0.86), fondo) >= 4.5


def test_la_lista_y_las_palabras_llevan_los_colores_del_sistema_de_diseno():
    """Dueño, 27-dic-2026: «in the style of irremplazables design system». Los valores son los
    del OS; si allá cambia la marca, esto avisa."""
    os_ = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", (RAIZ / "os/src/styles/tokens.css").read_text(encoding="utf-8")))
    aqui = dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", CSS))
    for nuestro, suyo in {"lienzo": "ink-100", "tarjeta": "white", "apagado": "ink-50", "filo": "ink-200", "letra": "ink-950",
                          "letra-2": "ink-600", "ambar": "gold-600", "ambar-claro": "gold-500", "ambar-suave": "gold-50",
                          "ambar-filo": "gold-200"}.items():
        assert aqui[nuestro] == os_[suyo], nuestro
    for letra, fondo in (("letra", "lienzo"), ("letra-2", "lienzo"), ("letra-2", "tarjeta"), ("letra-2", "apagado"),
                         ("letra-2", "ambar-suave"), ("letra", "ambar"), ("letra", "ambar-claro"), ("tarjeta", "letra")):
        assert _contraste(aqui[letra], aqui[fondo]) >= 4.5, (letra, fondo)
    assert f'<meta name="theme-color" content="{aqui["lienzo"]}">' in diccionario.lista()


def test_los_colores_solo_se_escriben_en_el_css():
    """El mapa los lee de ahí: un color suelto en el JS se quedaría atrás al cambiar uno."""
    # coi-publica.css escribe los suyos en su :root: lo vigila tests/test_coi_visita.py
    for nombre in CON_SU_PALETA - {"glosario.css", "coi-publica.css"}:
        texto = re.sub(r"&#\w*", "", (STATIC / nombre).read_text(encoding="utf-8"))
        assert _colores(texto) <= {"#0b0b0c"}, nombre       # theme-color, antes de que corra el JS


def test_el_logo_lleva_a_la_comunidad_en_skool():
    """Dueño, 26-dic-2026: tocar el logo abre la comunidad."""
    marca = re.search(r'<a id="marca".*?</a>', HTML, re.S).group(0)
    assert 'href="https://www.skool.com/irremplazables"' in marca
    assert 'rel="noopener"' in marca and "aria-label=" in marca
    assert {"/glosario-irremplazables-blanco.png", "/glosario-irremplazables-negro.png"} == set(re.findall(r'src="([^"]+)"', marca))


def test_la_entrada_dice_el_nombre_y_no_estorba_sin_javascript():
    """Dueño, 27-dic-2026: al entrar se ve el logo con «Diccionario de la IA» y luego el mapa."""
    assert HTML.index('id="entrada"') < HTML.index('id="mapa"')
    assert "<p>Diccionario de la IA</p>" in HTML and '<div id="entrada" aria-hidden="true">' in HTML
    # sin JS nadie la quita: taparía el aviso de <noscript>
    assert "@media(scripting:none){#entrada{display:none}}" in CSS


def test_para_la_gente_se_llama_diccionario():
    """Dueño, 27-dic-2026. «glosario» queda solo en los nombres de archivo."""
    visible = re.sub(r"<!--.*?-->|(?:https://irremplazables\.xyz)?/glosario[\w./-]*", "", HTML, flags=re.S)
    assert "<title>Diccionario de la IA en español" in visible
    assert "glosario" not in visible.lower()


# ---------------------------------------------------------------------------
# la lista y la página de cada palabra (dueño, 27-dic-2026)

def _enlaces(html: str) -> set[str]:
    return set(re.findall(r'href="/temario/([a-z0-9-]+)["#]', html)) - {"palabras"}


def test_la_lista_lleva_a_las_76_por_seccion(nube):
    html = nube.get("/temario/palabras").text
    assert _enlaces(html) == IDS
    for f, familia in enumerate(GLOSARIO["familias"]):
        seccion = html.split(f'<section id="g{f}"', 1)[1].split("</section>", 1)[0]
        assert familia in seccion and _enlaces(seccion) == {p["id"] for p in PALABRAS if p["familia"] == f}


@pytest.mark.parametrize("p", PALABRAS, ids=lambda p: p["id"])
def test_cada_palabra_tiene_su_pagina_con_enlaces_que_existen(nube, p):
    r = nube.get(f"/temario/{p['id']}", headers={"host": "irremplazables.xyz"})
    assert r.status_code == 200 and "x-robots-tag" not in r.headers
    assert f'<link rel="canonical" href="https://irremplazables.xyz/temario/{p["id"]}">' in r.text
    articulo = r.text.split("<article>", 1)[1].split("</article>", 1)[0]
    assert len(re.sub(r"<[^>]+>", "", articulo).split()) > 110, "la explicación larga"
    assert "[[" not in articulo and "\n## " not in articulo
    en_texto = _enlaces(articulo)
    assert en_texto and p["id"] not in en_texto
    assert _enlaces(r.text) <= IDS
    assert not re.search(r"<a\b[^>]*>(?:(?!</a>).)*<a\b", r.text, re.S), "un enlace dentro de otro"
    assert not re.search(r'\sstyle=|\son[a-z]+=|<script(?! type="application/ld\+json">)(?![^>]*\bsrc=)', r.text), "algo en línea"


def test_los_textos_y_las_formas_son_los_de_las_76():
    textos = list((datos.AQUI / "palabras").glob("*.md"))
    assert {a.stem for a in textos} == IDS
    assert all(x in IDS for p in datos.copia()[1] for x in p["sin_enlazar"])
    for a in textos:
        assert {id_ for id_, _ in diccionario._A_MANO.findall(a.read_text(encoding="utf-8"))} <= IDS - {a.stem}, a.name


def test_enlaza_sola_cada_palabra_y_no_se_equivoca():
    def enlaces(texto, propia="lead"):
        return re.findall(r'href="/temario/([a-z0-9-]+)">([^<]+)<', diccionario.enlazar(texto, propia))
    assert enlaces("La ventana de contexto y los tokens.") == [("ventana-de-contexto", "ventana de contexto"), ("token", "tokens")]
    assert enlaces("Prompts para Veo") == [("prompt", "Prompts"), ("veo", "Veo")]
    assert enlaces("te veo en api.mitienda.com/token, persona") == []      # «veo», direcciones, uso común
    assert enlaces("Un lead y otro lead en el CRM, el CRM") == [("crm", "CRM")]    # ni a sí misma ni dos veces
    assert enlaces("actúa como [[persona|persona]]") == [("persona", "persona")]
    assert "&lt;b&gt;" in diccionario.enlazar("<b>", "lead")


def test_palabra_que_no_existe_es_404(nube):
    r = nube.get("/temario/<b>nada", headers={"host": "irremplazables.xyz"})
    assert r.status_code == 404 and r.headers["x-robots-tag"] == "noindex, nofollow"
    assert "/temario/palabras" in r.text and "<b>nada" not in r.text


def test_lo_que_piden_la_lista_y_las_palabras_sale(nube):
    for ruta in ("/temario/palabras", "/temario/token"):
        for archivo in set(re.findall(r'(?:src|href)="(/[\w./-]+\.\w+)"', nube.get(ruta).text)):
            assert nube.get(archivo).status_code == 200, archivo


def test_el_mapa_lleva_a_la_lista_y_a_la_explicacion():
    assert 'id="ver-lista" href="/temario/palabras"' in HTML and 'id="completa"' in HTML
    assert "$('#completa').href = `/temario/${p.id}`" in JS


# ---------------------------------------------------------------------------
# buscadores, asistentes y redes

def _ficha(html: str) -> dict[str, dict]:
    bloques = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert len(bloques) == 1
    datos = json.loads(bloques[0])
    assert datos["@context"] == "https://schema.org"
    return {x["@type"]: x for x in datos["@graph"]}


@pytest.mark.parametrize("p", PALABRAS, ids=lambda p: p["id"])
def test_la_ficha_de_cada_palabra_dice_lo_mismo_que_la_pagina(p):
    html = diccionario.pagina(p["id"])
    ficha = _ficha(html)
    url = f"https://irremplazables.xyz/temario/{p['id']}"
    assert ficha["DefinedTerm"]["name"] == p["nombre"] and ficha["DefinedTerm"]["description"] == p["significado"]
    assert "alternateName" not in ficha["DefinedTerm"]       # `tambien` son pistas del buscador, no sinónimos
    assert ficha["Article"]["about"]["@id"] == ficha["DefinedTerm"]["@id"] and ficha["Article"]["mainEntityOfPage"] == url
    assert ficha["Article"]["publisher"]["sameAs"] == ["https://www.skool.com/irremplazables"]
    assert ficha["DefinedTerm"]["url"] == url == ficha["BreadcrumbList"]["itemListElement"][-1]["item"]
    assert len(re.search(r"<title>(.*?)</title>", html).group(1)) <= 60
    assert '<meta property="og:image" content="https://irremplazables.xyz/glosario-og.png">' in html


def test_la_ficha_de_la_lista_trae_las_76():
    conjunto = _ficha(diccionario.lista())["DefinedTermSet"]
    assert [t["name"] for t in conjunto["hasDefinedTerm"]] == [p["nombre"] for p in PALABRAS]
    assert {t["inDefinedTermSet"] for t in conjunto["hasDefinedTerm"]} == {conjunto["@id"]}


def test_la_imagen_para_compartir_mide_lo_que_dice():
    png = (STATIC / "glosario-og.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) < 300_000
    assert (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")) == (1200, 630)
    assert 'content="https://irremplazables.xyz/glosario-og.png"' in HTML


# ---------------------------------------------------------------------------
# lo que usa el OS

def test_ninguna_palabra_lleva_a_una_clase_sin_liga():
    """Dos salen de una lección que todavía no está en Skool: dicen la clase, sin enlace."""
    for p in PALABRAS:
        assert "POR-LLENAR" not in diccionario.pagina(p["id"]), p["id"]
    assert '<p class="clase"><b>Claude 101' in diccionario.pagina("scraping")
    assert "includes('POR-LLENAR')" in JS


def test_cada_palabra_lleva_a_preguntarle_a_la_clase():
    assert 'href="/os/#/herramientas/pregunta?palabra=Semilla%20%28seed%29"' in diccionario.pagina("semilla")


def test_las_palabras_de_una_respuesta():
    r = diccionario.en_textos(["Cada token cuenta en la ventana de contexto.", "Los tokens y el prompt."])
    assert [p["id"] for p in r] == ["token", "ventana-de-contexto", "prompt"]
    assert set(r[0]) == {"id", "nombre", "significado"}
    assert len(diccionario.en_textos(["token, prompt, API, JSON, CSV, n8n, bot y HTML"])) == 6
    assert [p["id"] for p in diccionario.en_textos(["La IA lee tu prompt."])] == ["prompt"]   # «IA» sale en casi todas
    assert diccionario.en_textos(["nada que ver"]) == [] == diccionario.en_textos([])


def test_las_palabras_de_una_clase():
    token = next(p for p in PALABRAS if p["id"] == "token")
    ids = {p["id"] for p in diccionario.de_clase(token["clase"]["url"])}
    assert ids == {p["id"] for p in PALABRAS if p["clase"]["url"] == token["clase"]["url"]} and len(ids) > 1
    assert diccionario.de_clase(None) == [] == diccionario.de_clase("https://www.skool.com/POR-LLENAR-claude-101-03")
