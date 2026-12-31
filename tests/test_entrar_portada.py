"""Tarjetas 37 y 38 — la entrada de verdad y la portada pública.

Hasta aquí el login arrancaba por accidente: «/» era el estudio, su primer
fetch daba 401 y auth.js mandaba a Cognito. Con «/» convertido en portada que
no llama a la API, esa puerta desaparece. Estos tests fijan la nueva:

  · «/» sirve la portada; «/?algo» es un enlace viejo → 302 a /estudio/?algo.
  · /estudio/ es la principal (el mapa «Elige un área», server/web.py); el
    inicio clásico vive en /index.html: desde el 14-oct-2026 está en `todos`
    (server/migracion.py) y responde 302 a /estudio/; con la cookie de la
    clásica sigue sirviendo el index.html de siempre.
  · quien abre una pantalla sin sesión va a /entrar?volver=<ruta>.
  · /entrar solo acepta `volver` del propio dominio y no rebota sin fin.
  · auth.js hace UNA ida a Cognito aunque lleguen varios 401 juntos.
"""
import functools
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server import auth

RAIZ = Path(__file__).resolve().parent.parent
STATIC = RAIZ / "static"


@functools.lru_cache(maxsize=None)
def _portada() -> str:
    return (STATIC / "portada.html").read_text(encoding="utf-8")


@functools.lru_cache(maxsize=None)
def _entrar() -> str:
    return (STATIC / "entrar.html").read_text(encoding="utf-8")


@functools.lru_cache(maxsize=None)
def _callback() -> str:
    return (STATIC / "callback.html").read_text(encoding="utf-8")


NODE = shutil.which("node")


@pytest.fixture
def local(monkeypatch):
    monkeypatch.delenv("COGNITO_POOL_ID", raising=False)
    from server.app import app
    return TestClient(app)


@pytest.fixture
def nube(monkeypatch):
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "verificar", lambda t: (_ for _ in ()).throw(ValueError(t)))
    from server.app import app
    return TestClient(app)


# ---------------------------------------------------------------------------
# rutas

def test_raiz_sirve_la_portada(local):
    r = local.get("/")
    assert r.status_code == 200
    assert "Tu historia, convertida en" in r.text
    assert r.headers["cache-control"] == "no-cache"


def test_raiz_con_query_es_un_enlace_viejo_al_estudio(local):
    for q in ("p=abc123", "blotato=conectar"):
        r = local.get(f"/?{q}", follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == f"/estudio/?{q}"
        # como todos los 302 hacia el estudio: que ninguna caché lo guarde
        assert r.headers["cache-control"] == "no-store"


def _raiz_montada(cliente) -> bool:
    """¿Está compilada la principal (web/dist/estudio/index.html)? Sin web/dist
    (pytest en Windows) `todos` no redirige a un 404 y /estudio/ lleva al
    clásico (server/migracion.py registra esa otra ruta: se busca la de
    server/web.py por su nombre). En el contenedor del CI sí está."""
    return any(getattr(r, "name", "") == "web-raiz" for r in cliente.app.routes)


CLASICA = {"Cookie": "ui=clasica"}


def test_el_index_viejo_sirve_el_clasico_con_su_cookie(local):
    # con la cookie de la clásica, el index.html de siempre, con o sin web/dist; ya no en /estudio/ (ahí vive la principal)
    r = local.get("/index.html", headers=CLASICA, follow_redirects=False)
    assert r.status_code == 200
    assert r.text == (STATIC / "index.html").read_text(encoding="utf-8")
    r = local.get("/estudio?p=1", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/estudio/?p=1"
    assert r.headers["cache-control"] == "no-store"


def test_quien_eligio_la_clasica_vuelve_a_ella_desde_el_estudio(local):
    """La salida de emergencia dura lo que la cookie, no una carga: el login (callback.html, entrar.html), los «← Estudio» de las
    pantallas clásicas y el editor de cortes llevan a /estudio/, y con la cookie eso es el clásico, con su query. Con o sin web/dist."""
    for pedido, destino in (("/estudio/", "/index.html"), ("/estudio/?blotato=conectar", "/index.html?blotato=conectar")):
        r = local.get(pedido, headers=CLASICA, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == destino, pedido
        assert r.headers["cache-control"] == "no-store", pedido
    local.cookies.set("ui", "clasica")              # la del navegador: viaja también en el salto
    r = local.get("/estudio/", follow_redirects=True)
    assert r.status_code == 200 and r.text == (STATIC / "index.html").read_text(encoding="utf-8")
    assert len(r.history) == 1, "sin bucle: /index.html con la cookie se sirve"


def test_sin_la_principal_compilada_el_estudio_lleva_al_clasico(local):
    """Un clon sin `npm run build`: /estudio/ no tiene página, y el login y la portada llevan ahí. Lleva al clásico en vez de un 404."""
    if _raiz_montada(local):
        pytest.skip("web/dist está compilado: /estudio/ es la principal (lo prueba la de abajo)")
    r = local.get("/estudio/?blotato=conectar", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/index.html?blotato=conectar"


def test_head_contesta_como_get_en_las_entradas_del_estudio(local):
    """`curl -I` y los verificadores de enlaces: HEAD /estudio da el mismo 302 que GET (antes, 404) y HEAD /index.html el mismo que GET
    (antes, el 200 del clásico aunque GET redirigía)."""
    r = local.head("/estudio?p=1", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/estudio/?p=1" and r.headers["cache-control"] == "no-store"
    get, head = (m("/index.html?p=1", follow_redirects=False) for m in (local.get, local.head))
    assert head.status_code == get.status_code and head.headers.get("location") == get.headers.get("location")


def test_la_raiz_del_estudio_escrita_en_mayusculas_tambien_llega(local):
    """«/ESTUDIO» o «/Estudio» (sin barra) no son la ruta de «/estudio»: las corrige el 404 de server/web.py, como «/Estudio/marketing»."""
    if not _raiz_montada(local):
        pytest.skip("web/dist no está compilado: sin la principal web.py no corrige nada")
    for pedido, destino in (("/ESTUDIO", "/estudio/"), ("/Estudio?prompt=x", "/estudio/?prompt=x")):
        r = local.get(pedido, headers={"Accept": "text/html"}, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == destino, pedido
    r = local.get("/Estudio?prompt=x", follow_redirects=True)
    assert r.status_code == 200 and str(r.url).endswith("/estudio/marketing/distrito/imagen/?prompt=x")


def test_estudio_es_la_principal_y_el_index_viejo_lleva_a_ella(local):
    if not _raiz_montada(local):
        pytest.skip("web/dist no está compilado: sin la principal /estudio/ no se sirve ni se redirige")
    r = local.get("/estudio/?p=1", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"
    assert r.text != (STATIC / "index.html").read_text(encoding="utf-8"), "la principal no es el inicio clásico"
    r = local.get("/index.html?p=1", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/estudio/?p=1"
    assert r.headers["cache-control"] == "no-store"
    # la cadena de un enlace viejo termina en la principal, sin bucle: /?p=1 → /estudio/?p=1
    r = local.get("/?p=1", follow_redirects=True)
    assert r.status_code == 200 and str(r.url).endswith("/estudio/?p=1") and len(r.history) == 1


def test_entrar_existe(local):
    r = local.get("/entrar")
    assert r.status_code == 200 and "Entra a tu estudio" in r.text


def test_las_tres_son_publicas_con_cognito(nube):
    # sin token: ninguna de las tres puede pedir sesión, o no habría por dónde entrar
    # (y el aviso de privacidad y los términos se leen ANTES de tener cuenta)
    for ruta in ("/", "/entrar", "/callback.html", "/enlaces.js", "/privacidad", "/terminos", "/legal.css"):
        r = nube.get(ruta, follow_redirects=False)
        assert r.status_code == 200, ruta


def test_la_principal_y_las_paginas_por_nivel_son_publicas_con_cognito(nube):
    """/estudio/ y lo anidado se sirven llenos y sin 302 aunque no haya sesión: el HTML nunca se protege (server/auth.py solo
    protege /api/ y /editor/); lo que dispara el login es la primera llamada a /api/* de la página (auth.js la manda a /entrar).
    Hasta E5.2 /estudio/ respondía 302 a /estudio/inicio/; ni eso ni un 302 a /entrar son aceptables ahora."""
    if not _raiz_montada(nube):
        pytest.skip("web/dist no está compilado: sin la principal no hay /estudio/ que pedir")
    for ruta in ("/estudio/", "/estudio/marketing/", "/estudio/marketing/distrito/", "/estudio/marketing/distrito/imagen/"):
        r = nube.get(ruta, follow_redirects=False)
        assert r.status_code == 200 and "location" not in r.headers, ruta
    # lo que sí pide sesión sigue pidiéndola
    assert nube.get("/api/proyectos").status_code == 401
    r = nube.get("/editor/mi-video/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"].startswith("/entrar?volver=")


def test_sin_sesion_va_a_entrar_con_la_ruta_y_el_query(nube):
    r = nube.get("/editor/mi-video/?v=2", headers={"Accept": "text/html"},
                 follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/entrar?volver=%2Feditor%2Fmi-video%2F%3Fv%3D2"


def test_fetch_sin_sesion_sigue_siendo_401(nube):
    assert nube.get("/api/proyectos").status_code == 401


# ---------------------------------------------------------------------------
# portada

def test_portada_no_toca_la_api():
    # un 401 desde la portada mandaría a Cognito a un visitante que no tocó nada
    codigo = re.sub(r"<!--.*?-->", "", _portada(), flags=re.S)   # el comentario los cita
    assert "auth.js" not in codigo and "monedero.js" not in codigo
    assert "fetch(" not in codigo and "/api/" not in codigo


def test_portada_con_sesion_salta_al_estudio():
    cab = _portada().split("</head>")[0]
    assert "location.replace('/estudio/')" in cab
    assert "auth_refresh_token" in cab


def test_portada_lleva_a_entrar_y_tiene_vista_previa():
    assert _portada().count('href="/entrar"') == 2
    assert 'property="og:title"' in _portada() and 'property="og:description"' in _portada()


def test_enlace_de_la_comunidad_se_esconde_si_esta_vacio():
    js = (STATIC / "enlaces.js").read_text(encoding="utf-8")
    assert "comunidad:" in js and "^https:" in js
    for html in (_portada(), _entrar()):
        assert re.search(r'<span data-enlace-envoltura hidden> <a data-enlace="comunidad" hidden>', html)


def test_enlace_de_la_comunidad_apunta_a_skool():
    js = (STATIC / "enlaces.js").read_text(encoding="utf-8")
    assert "comunidad: 'https://www.skool.com/irremplazables'" in js


# ---------------------------------------------------------------------------
# pie de contacto y páginas legales

CORREO = 'href="mailto:hola@irremplazables.xyz"'


def _pie(html: str) -> str:
    m = re.search(r"<footer\b.*?</footer>", html, re.S)
    return m.group(0) if m else ""


def test_el_pie_lleva_el_correo_y_las_dos_paginas_legales():
    # el contacto y los dos documentos se alcanzan sin sesión, desde las dos
    # páginas que ve quien todavía no entra
    for nombre, html in (("portada", _portada()), ("entrar", _entrar())):
        pie = _pie(html)
        for trozo in (CORREO, 'href="/privacidad"', 'href="/terminos"'):
            assert trozo in pie, (nombre, trozo)


def test_el_pie_no_le_quita_nada_a_la_portada():
    # los «Entrar» siguen siendo dos y el pie no trae un tercero; sigue sin
    # tocar la API; y el pie no lleva ámbar: el único es «Entrar a mi estudio»
    assert _portada().count('href="/entrar"') == 2
    assert 'href="/entrar"' not in _pie(_portada())
    codigo = re.sub(r"<!--.*?-->", "", _portada(), flags=re.S)
    for prohibido in ("auth.js", "monedero.js", "fetch(", "/api/"):
        assert prohibido not in codigo, prohibido
    for html in (_portada(), _entrar()):
        reglas = re.findall(r"\.pie\b[^{]*\{[^}]*\}", html)
        assert reglas and not any("ambar" in r for r in reglas), reglas
        # área táctil de 44 px (docs/DISENO.md): el dibujo del enlace mide 13
        enlace = [r for r in reglas if re.match(r"\.pie a\s*\{", r)]
        assert enlace and "min-height: 44px" in enlace[0], reglas


def test_entrar_dice_que_al_entrar_se_aceptan_los_terminos():
    # los términos dicen «Los aceptas al entrar a tu cuenta»: /entrar lo tiene
    # que decir junto al botón y con los dos documentos a un toque, no solo en
    # el pie. Va dentro de la tarjeta, después del botón
    m = re.search(r'<p class="acepta">.*?</p>', _entrar(), re.S)
    assert m, "falta la línea de aceptación en /entrar"
    linea = m.group(0)
    assert "Al entrar aceptas" in linea
    assert 'href="/terminos"' in linea and 'href="/privacidad"' in linea
    puerta = _entrar().split('<div class="puerta">')[1].split("</main>")[0]
    assert puerta.index('id="entrar"') < puerta.index(linea)


LEGALES = ("/privacidad", "/terminos")


@pytest.mark.parametrize("ruta", LEGALES)
def test_las_paginas_legales_se_sirven_por_su_ruta(local, ruta):
    # se piden por la ruta y no leyendo el archivo: lo que se prueba es lo que
    # recibe el navegador
    r = local.get(ruta)
    assert r.status_code == 200, ruta
    assert r.headers["cache-control"] == "no-cache", ruta
    assert "text/html" in r.headers["content-type"], ruta
    assert CORREO in _pie(r.text), ruta
    assert 'href="/legal.css"' in r.text, ruta
    # `curl -I` y los verificadores de enlaces preguntan con HEAD
    assert local.head(ruta).status_code == 200, ruta


@pytest.mark.parametrize("ruta", LEGALES)
def test_las_paginas_legales_no_salen_con_pendientes(local, ruta):
    # CANDADO: mientras al texto le falte un dato del dueño («[POR ESCRIBIR:
    # …]»), este test falla y la página no puede llegar a producción. No se
    # arregla relajándolo: se arregla escribiendo el dato. Los comentarios del
    # HTML no cuentan (ahí sí se puede nombrar lo que ya no está).
    html = re.sub(r"<!--.*?-->", "", local.get(ruta).text, flags=re.S)
    for pendiente in ("{{", "Borrador", "[POR", "[VERIFICAR", "[ABOGADO"):
        assert pendiente not in html, (ruta, pendiente)
    # la lista de arriba es cerrada y un hueco con otra etiqueta se colaría; el
    # texto legal no usa corchetes para nada más, así que no pasa ninguno
    assert "[" not in html, (ruta, html[html.find("["):][:60])


@pytest.mark.parametrize("donde", ["local", "produccion"])
@pytest.mark.parametrize("ruta", LEGALES)
def test_las_paginas_legales_no_nombran_un_producto_que_no_se_sirve(local, ruta, donde,
                                                                    monkeypatch):
    # /automatiza es otro producto. Donde la app no la sirve (producción hasta
    # RAG·30: pipeline/publico.py `publicado`, decisión del 14-oct-2026) los
    # documentos no la pueden nombrar ni enlazar. Donde sí (dev, local)
    # nombrarla es legítimo —los dos documentos le dedican su sección 14—, pero
    # entonces cada enlace a ella tiene que llegar a una página que de verdad
    # se sirve. Antes se miraba si la app tenía la ruta; desde que la ruta
    # existe en todos lados y es el entorno el que la apaga, se pregunta por
    # lo que recibe el navegador, en los dos entornos.
    if donde == "produccion":
        monkeypatch.setenv("JOBS_BACKEND", "aws")
        monkeypatch.delenv("PUBLICO_QUEUE_URL", raising=False)
    html = re.sub(r"<!--.*?-->", "", local.get(ruta).text, flags=re.S)
    if local.get("/automatiza").status_code != 200:
        assert donde == "produccion", "local tiene que servir /automatiza"
        assert "/automatiza" not in html, ruta
        return
    assert donde == "local", "producción no puede servir /automatiza antes de RAG·30"
    enlaces = set(re.findall(r'href="(/automatiza[^"#]*)', html))
    assert enlaces, f"{ruta} nombra /automatiza pero no la enlaza"
    for enlace in sorted(enlaces):
        assert local.get(enlace).status_code == 200, (ruta, enlace)
    # y la sección que la explica existe: el índice no apunta al vacío
    assert 'href="#automatiza"' in html and 'id="automatiza"' in html, ruta


def test_la_hoja_de_las_legales_se_sirve_como_las_demas(local):
    r = local.get("/legal.css")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"


# ---------------------------------------------------------------------------
# /entrar y callback

def test_callback_ya_no_vuelve_a_la_portada():
    assert "|| '/estudio/'" in _callback()
    assert "location.replace('/')" not in _callback()


def test_las_pantallas_vuelven_al_estudio_no_a_la_portada():
    # /automatiza, sus legales (RAG·9/13) y la baja de novedades (RAG·35) son
    # para gente de fuera y sin sesión: «Irremplazables» lleva a la portada,
    # igual que en portada y entrar. El glosario, igual. En la página pública de COI es
    # «Ir a mi cuenta»: «/» es el OS
    for f in STATIC.glob("*.html"):
        if f.name in ("portada.html", "entrar.html", "automatiza.html",
                      "privacidad.html", "terminos.html", "baja.html", "baja-hecha.html",
                      "acceso.html", "glosario.html", "coi-publica.html"):
            continue
        t = f.read_text(encoding="utf-8")
        assert 'href="/"' not in t, f.name
        assert '"/?blotato' not in t, f.name


def _destino():
    """La función destino() de entrar.html, para correrla en node."""
    m = re.search(r"(  function destino\(\) \{.*?\n  \})", _entrar(), re.S)
    return "const ESTUDIO = '/estudio/';\n" + m.group(1)


@pytest.mark.skipif(not NODE, reason="sin node")
@pytest.mark.parametrize("volver, esperado", [
    (None, "/estudio/"),
    ("/editor/x/", "/editor/x/"),
    ("/crear.html?p=abc", "/crear.html?p=abc"),
    # las páginas por nivel, con su query y su ancla, vuelven tal cual tras el login
    ("/estudio/marketing/distrito/imagen/?prompt=x", "/estudio/marketing/distrito/imagen/?prompt=x"),
    ("/estudio/central/distrito/coi/#s", "/estudio/central/distrito/coi/#s"),
    ("https://malo.example/robar", "/estudio/"),
    ("//malo.example/robar", "/estudio/"),
    ("javascript:alert(1)", "/estudio/"),
    ("/entrar?volver=/entrar", "/estudio/"),
    ("/callback.html?code=1", "/estudio/"),
    ("/", "/estudio/"),
])
def test_entrar_solo_vuelve_al_propio_dominio(volver, esperado):
    q = "" if volver is None else "?volver=" + __import__("urllib.parse").parse.quote(volver, safe="")
    js = (f"const location = new URL('https://irremplazables.xyz/entrar{q}');\n"
          + _destino() + "\nconsole.log(destino());")
    out = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8", check=True)
    assert out.stdout.strip() == esperado


def test_entrar_tiene_guarda_contra_el_bucle():
    assert "entrar_visitas" in _entrar() and "30000" in _entrar() and ">= 3" in _entrar()
    # rehace la cookie (que es de sesión) antes de volver: sin eso, el bucle
    assert "segundosRestantes() > 60" in _entrar()
    assert "guardarTokens({ id_token:" in _entrar()


# ---------------------------------------------------------------------------
# auth.js: una sola ida a Cognito

_ARNES = r"""
const cuenta = { refresh: 0, authorize: 0, verifier: 0, api: 0 };
const REFRESCA = %(refresca)s;
const ls = new Map([['auth_id_token', 'VIEJO'], ['auth_refresh_token', 'RT']]);
const ss = new Map();
globalThis.localStorage = { getItem: k => ls.has(k) ? ls.get(k) : null,
  setItem: (k, v) => ls.set(k, v), removeItem: k => ls.delete(k) };
globalThis.sessionStorage = { getItem: k => ss.get(k) ?? null,
  setItem: (k, v) => { if (k === 'auth_verifier') cuenta.verifier++; ss.set(k, v); },
  removeItem: k => ss.delete(k) };
const loc = { origin: 'https://irremplazables.xyz', pathname: '/estudio/', search: '', protocol: 'https:' };
Object.defineProperty(loc, 'href', { get: () => 'https://irremplazables.xyz/estudio/',
  set: u => { if (u.includes('/oauth2/authorize')) cuenta.authorize++; } });
globalThis.location = loc;
globalThis.document = { cookie: '', body: null, visibilityState: 'visible', addEventListener: () => {} };
globalThis.setInterval = () => 0;   // la renovación en segundo plano (UI·9) no entra aquí
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
const espera = ms => new Promise(r => setTimeout(r, ms));
globalThis.fetch = async (url, init) => {
  if (url === '/api/auth/config') return { ok: true, status: 200,
    json: async () => ({ activo: true, dominio: 'x.auth', client_id: 'c' }) };
  if (String(url).includes('/oauth2/token')) {
    cuenta.refresh++;
    await espera(20);
    return REFRESCA ? { ok: true, json: async () => ({ id_token: 'NUEVO' }) } : { ok: false };
  }
  cuenta.api++;
  const t = init && init.headers && init.headers.get('Authorization');
  return { status: t === 'Bearer NUEVO' ? 200 : 401 };
};
require(process.argv[1]);
(async () => {
  const rs = Array.from({ length: 5 }, () => Promise.race([window.fetch('/api/x'), espera(300)]));
  const fin = await Promise.all(rs);
  await espera(50);
  cuenta.ok = fin.filter(r => r && r.status === 200).length;
  console.log(JSON.stringify(cuenta));
})();
"""


def _correr(refresca):
    js = _ARNES % {"refresca": "true" if refresca else "false"}
    out = subprocess.run([NODE, "-e", js, str(STATIC / "auth.js")],
                         capture_output=True, text=True, encoding="utf-8", check=True, timeout=30)
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(not NODE, reason="sin node")
def test_cinco_401_sin_refresco_dan_un_solo_login():
    c = _correr(refresca=False)
    assert (c["refresh"], c["authorize"], c["verifier"]) == (1, 1, 1), c


@pytest.mark.skipif(not NODE, reason="sin node")
def test_cinco_401_con_refresco_dan_un_solo_refresh_y_reintentan():
    c = _correr(refresca=True)
    assert c["refresh"] == 1 and c["authorize"] == 0 and c["ok"] == 5, c


def test_la_caja_de_aviso_respeta_hidden():
    # .aviso-caja pone display:flex, que le ganaba al atributo hidden: /entrar
    # enseñaba «No pudimos recuperar tu sesión» en la primera visita
    css = (STATIC / "carta.css").read_text(encoding="utf-8")
    assert ".aviso-caja[hidden] { display: none; }" in css


def test_si_no_carga_la_configuracion_no_manda_al_estudio_sin_sesion():
    # en producción, un fallo de red al pedir /api/auth/config se leía como
    # «no hay login» y /entrar mandaba al estudio; ahora muestra la entrada
    auth_js = (STATIC / "auth.js").read_text(encoding="utf-8")
    assert "{ activo: false, fallo: true }" in auth_js
    assert "if (c.fallo) { sinConexion = true; mostrar(false); return; }" in _entrar()
    assert _entrar().index("if (c.fallo)") < _entrar().index("if (!c.activo) { location.replace(volver)")
    assert 'id="sin-conexion" hidden' in _entrar()
