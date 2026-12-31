"""COI sin cuenta (página /coi, dueño, 31-dic-2026): `GET` y `POST /api/coi/visita`.

3 al día por dispositivo, contados en el servidor y atados a una cookie que vence a la medianoche
de México. Como la cookie se puede borrar, el gasto lo cuidan otros frenos: intentos por conexión,
intentos entre todos y cuántos se arman a la vez. Corre sobre DynamoDB en memoria (`os_dynamo`),
con la sesión encendida y sin doblar la identidad: si algo pidiera el usuario, reventaría. El
modelo y la moderación van doblados; lo que comparte con los miembros está en test_coi_api.py."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipeline import coi, db, llm, moderacion, publico
from pipeline.dynamo import coi as dyn
from server import auth
from test_coi_mundo import SECRETO, TEXTO
from test_dynamo_coi import Modelo
from test_glosario import _contraste

RAIZ = Path(__file__).resolve().parent.parent
RUTA = "/api/coi/visita"
A_LAS_2 = "2026-12-31 20:00:00+00"             # las 2 p. m. en México: faltan 10 h para la medianoche


@pytest.fixture
def web(os_dynamo, monkeypatch):
    from server.app import app
    web = type("Web", (), {})()
    web.modelo, web.dyn, web.app = Modelo(), os_dynamo, app
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_prueba")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "cliente")
    monkeypatch.setenv(publico.VAR_SAL, "sal-de-prueba")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-de-mentira")
    monkeypatch.setattr(moderacion, "revisar", web.modelo.moderar)
    monkeypatch.setattr(llm, "chat_texto", web.modelo.chat)
    os_dynamo.reloj(A_LAS_2)
    web.disp = lambda ip="203.0.113.7": TestClient(app, client=(ip, 5000))       # un dispositivo nuevo
    web.filas = lambda pk="COI_VISITA": [f for f in (os_dynamo.base.limpio(x) for x in os_dynamo.base.recorrer_todo(
        os_dynamo.tabla("sistema"), ConsistentRead=True)) if f["pk"].startswith(pk)]
    return web


def armar(c, texto=TEXTO, **kw):
    return c.post(RUTA, json={"texto": texto}, **kw)


def codigo(r):
    return r.json()["detail"]["codigo"]


# ── 3 al día por dispositivo ────────────────────────────────────────────────

def test_tres_al_dia_y_la_cuarta_dice_cuanto_falta(web):
    c = web.disp()
    e = c.get(RUTA)
    assert e.status_code == 200 and e.json() == {"tope": 3, "usos": 0, "quedan": 3, "renueva_en_s": 36000,
                                                 "se_renueva": "2027-01-01T00:00:00-06:00", "en_curso": False, "gratis": True}
    assert "set-cookie" not in e.headers and web.filas() == []           # mirar no deja nada
    assert [(r.status_code, r.json()["quedan"]) for r in (armar(c), armar(c), armar(c))] == [(200, 2), (200, 1), (200, 0)]
    r = armar(c)
    d = r.json()["detail"]
    assert r.status_code == 429 and d["codigo"] == "agotado" and web.modelo.llamadas == 3
    assert (d["tope"], d["quedan"], d["renueva_en_s"]) == (3, 0, 36000)
    assert d["texto"] == "Ya usaste tus 3 de hoy. Se renuevan a la medianoche, hora de México."
    assert armar(web.disp()).status_code == 200                          # otro dispositivo, los suyos


def test_a_la_medianoche_de_mexico_se_renuevan(web):
    c = web.disp()
    [armar(c) for _ in range(3)]
    web.dyn.reloj("2027-01-01 05:59:59+00")
    assert armar(c).status_code == 429
    web.dyn.reloj("2027-01-01 06:00:00+00")
    assert armar(c).json()["quedan"] == 2


# ── la cookie ───────────────────────────────────────────────────────────────

def test_la_cookie_es_un_numero_al_azar_que_vence_a_la_medianoche(web):
    c = web.disp()
    g = armar(c).headers["set-cookie"]
    m = re.fullmatch(r"coi_visita=([0-9a-f]{32}); HttpOnly; Max-Age=36000; Path=/api/coi/visita; SameSite=lax", g)
    assert m, g
    assert "set-cookie" not in armar(c).headers                          # se pone una vez y no se alarga
    assert armar(TestClient(web.app, base_url="https://irremplazables.xyz")).headers["set-cookie"].endswith("; Secure")
    # en la base va su huella, nunca el número
    fila = next(f for f in web.filas("COI_VISITA#") if f["usos"] == 2)
    assert fila["pk"] == "COI_VISITA#" + hashlib.sha256(m[1].encode()).hexdigest()[:32]
    assert m[1] not in json.dumps(web.filas(), default=str)


@pytest.mark.parametrize("rara", ["", "x", "A" * 32, "0" * 31, "0" * 33, "USUARIO#1"])
def test_una_cookie_inventada_estrena_dispositivo(web, rara):
    c = web.disp()
    r = c.post(RUTA, json={"texto": TEXTO}, headers={"cookie": f"coi_visita={rara}"})
    assert r.status_code == 200 and re.match(r"coi_visita=[0-9a-f]{32};", r.headers["set-cookie"])


def test_un_intento_que_falla_tambien_deja_la_cookie_y_no_gasta_uno(web):
    """Sin cookie en los fallos, los 20 intentos fallidos por dispositivo no frenarían a nadie."""
    c = web.disp()
    web.modelo.error = RuntimeError("boom")
    r = armar(c)
    assert r.status_code == 502 and "coi_visita=" in r.headers["set-cookie"]
    assert r.json()["detail"]["texto"] == "No pudimos armar tu COI ahora. Inténtalo de nuevo. No se gastó ninguno de tus usos de hoy."
    assert [f["fallos"] for f in web.filas("COI_VISITA#")] == [1]
    web.modelo.error = None
    assert armar(c).json()["quedan"] == 2


@pytest.mark.parametrize("cuerpo,cual", [({"texto": " "}, "vacio"), ({"texto": "a" * 2001}, "muy_largo"), ({}, "vacio")])
def test_un_texto_que_no_pasa_no_deja_cookie_ni_cuenta_intento(web, cuerpo, cual):
    r = web.disp().post(RUTA, json=cuerpo)
    assert r.status_code == 422 and codigo(r) == cual and "set-cookie" not in r.headers and web.filas() == []


# ── lo que cuida el gasto aunque se borre la cookie ─────────────────────────

def test_borrar_la_cookie_no_pasa_del_tope_de_la_conexion(web, monkeypatch):
    assert (coi.TOPE_VISITA, coi.TOPE_CONEXION, coi.TOPE_VISITAS) == (3, 30, 500)
    monkeypatch.setattr(coi, "TOPE_CONEXION", 4)
    assert [armar(web.disp()).status_code for _ in range(4)] == [200] * 4
    r = armar(web.disp())
    d = r.json()["detail"]
    assert r.status_code == 429 and d["codigo"] == "conexion" and d["renueva_en_s"] == 36000
    assert "set-cookie" not in r.headers and web.modelo.llamadas == 4
    assert armar(web.disp("198.51.100.9")).status_code == 200            # otra conexión sigue
    web.dyn.reloj("2027-01-01 06:00:00+00")
    assert armar(web.disp()).status_code == 200                          # y mañana, también esta


def test_entre_todos_hay_un_tope_y_el_que_no_cupo_no_gasta_el_de_su_conexion(web, monkeypatch):
    monkeypatch.setattr(coi, "TOPE_VISITAS", 2)
    assert [armar(web.disp(f"203.0.113.{n}")).status_code for n in (1, 2)] == [200, 200]
    r = armar(web.disp("203.0.113.3"))
    assert r.status_code == 429 and codigo(r) == "todas" and web.modelo.llamadas == 2
    assert sorted(f["n"] for f in web.filas("COI_VISITA_IP#")) == [0, 1, 1]
    assert [f["n"] for f in web.filas("COI_VISITA_TODAS")] == [2]


def test_los_intentos_que_fallan_cuentan_para_la_conexion(web, monkeypatch):
    monkeypatch.setattr(coi, "TOPE_CONEXION", 2)
    web.modelo.error = RuntimeError("boom")
    assert [armar(web.disp()).status_code for _ in range(3)] == [502, 502, 429]
    assert web.modelo.llamadas == 2


def test_a_lo_mas_cuatro_a_la_vez_y_el_lugar_se_libera(web):
    """La cuenta de AWS corre 10 Lambdas a la vez: los visitantes no se las quedan todas."""
    web.modelo.demora = 0.6
    salen, listos = [], threading.Barrier(7)

    def uno(n):
        c = web.disp(f"203.0.113.{n}")
        listos.wait()
        salen.append(armar(c))
    hilos = [threading.Thread(target=uno, args=(n,)) for n in range(7)]
    [h.start() for h in hilos]
    [h.join(30) for h in hilos]
    assert sorted(r.status_code for r in salen) == [200] * 4 + [503] * 3 and web.modelo.llamadas == 4
    assert {codigo(r) for r in salen if r.status_code == 503} == {"ocupado"}
    assert [f["n"] for f in web.filas("COI_VISITA_TODAS")] == [4]        # el que no entró no gastó intento
    assert not any("candado" in f for f in web.filas())
    web.modelo.demora = 0
    assert armar(web.disp()).status_code == 200


def test_el_lugar_de_una_lambda_que_murio_vence_solo(web, monkeypatch):
    monkeypatch.setattr(coi, "VISITAS_A_LA_VEZ", 1)
    assert dyn.visita_lugar("de-otra", 1, 60) == "0"
    assert codigo(armar(web.disp())) == "ocupado"
    web.dyn.reloj("2026-12-31 20:01:01+00")
    assert armar(web.disp()).status_code == 200


@pytest.mark.parametrize("quita", [publico.VAR_SAL, "OPENAI_API_KEY"])
def test_sin_sal_o_sin_clave_se_cierra(web, monkeypatch, quita):
    """Sin la sal no hay cómo contar por conexión: se cierra, no se abre sin tope."""
    monkeypatch.delenv(quita)
    r = armar(web.disp())
    assert r.status_code == 503 and codigo(r) == "no_disponible" and web.modelo.llamadas == 0


@pytest.mark.parametrize("funcion", ["visita_lugar", "visita_apartar"])
def test_si_no_se_puede_contar_no_se_arma(web, monkeypatch, funcion):
    def revienta(*a):
        raise RuntimeError("DynamoDB no responde")
    monkeypatch.setattr(dyn, funcion, revienta)
    r = armar(web.disp())
    assert r.status_code == 503 and codigo(r) == "no_disponible" and web.modelo.llamadas == 0
    assert "DynamoDB" not in r.text and not any("candado" in f for f in web.filas())


def test_solo_funciona_con_el_os_en_dynamo(web, monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "postgres")
    assert [web.disp().get(RUTA).status_code, armar(web.disp()).status_code] == [503, 503]


# ── quién puede llamarla ────────────────────────────────────────────────────

def test_solo_la_visita_va_sin_sesion(web):
    assert RUTA in auth.RUTAS_PUBLICAS and not any(p.startswith("/api/coi") for p in auth.PREFIJOS_PUBLICOS)
    c = web.disp()
    assert c.get("/api/coi/estado").status_code == c.post("/api/coi", json={"texto": TEXTO}).status_code == 401
    assert c.get("/api/coi/visita/otra").status_code == 401


@pytest.mark.parametrize("tipo", ["text/plain", "application/x-www-form-urlencoded", None])
def test_otro_sitio_no_puede_gastar_los_de_quien_lo_visita(web, tipo):
    """El navegador solo manda esos tipos a otro dominio sin pedir permiso, y aquí no se da."""
    r = web.disp().post(RUTA, content=json.dumps({"texto": TEXTO}), headers={"content-type": tipo} if tipo else {})
    assert r.status_code == 422 and web.modelo.llamadas == 0 and web.filas() == []
    p = web.disp().options(RUTA, headers={"origin": "https://otro.sitio", "access-control-request-method": "POST",
                                         "access-control-request-headers": "content-type"})
    assert "access-control-allow-origin" not in p.headers


def test_ni_el_texto_ni_la_ip_quedan_en_ningun_lado(web, caplog):
    caplog.set_level("DEBUG")
    web.modelo.fin = "stop"
    r = armar(web.disp(), f"{SECRETO} {TEXTO}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    guardado = json.dumps(web.filas(""), default=str)
    assert SECRETO not in guardado and "203.0.113.7" not in guardado
    nuestros = "\n".join(x.getMessage() for x in caplog.records if not x.name.startswith(("botocore", "urllib3", "asyncio", "httpx")))
    assert SECRETO not in nuestros and "203.0.113.7" not in nuestros


def test_todo_lo_de_los_visitantes_se_borra_solo(web):
    armar(web.disp())
    filas = web.filas("COI_VISITA")
    pasado = web.dyn.base.epoca(web.dyn.base.ahora()) + 86400
    assert len(filas) == 4 and all(f["caduca"] >= pasado for f in filas)      # dispositivo, conexión, todos y lugar


def test_su_costo_va_junto_a_nombre_de_los_visitantes(web):
    from pipeline.dynamo import costos, panel
    armar(web.disp("203.0.113.1"))
    armar(web.disp("203.0.113.2"))
    filas = panel.costos("2026-12", "coi")["por_miembro"]
    assert [(f["usuario"], f["nombre"], f["correo"], f["llamadas"]) for f in filas] == [
        (costos.VISITANTES, "Visitantes sin cuenta", None, 2)]


# ── la página ───────────────────────────────────────────────────────────────

XYZ = {"host": "irremplazables.xyz"}
PAGINA = (RAIZ / "static/coi-publica.html").read_text(encoding="utf-8")


def test_la_pagina_se_sirve_sin_sesion_y_se_indexa(web, monkeypatch):
    monkeypatch.setenv("COGNITO_DOMINIO", "login.ejemplo.com")
    c = web.disp()
    r = c.get("/coi", headers=XYZ)
    assert r.status_code == 200 and "x-robots-tag" not in r.headers and "set-cookie" not in r.headers
    csp = r.headers["content-security-policy"]
    assert "script-src 'self';" in csp and "connect-src 'self' https://login.ejemplo.com;" in csp
    assert "login.ejemplo.com" not in c.get("/temario").headers["content-security-policy"]
    assert c.head("/coi").status_code == 200 and c.get("/coi").headers["x-robots-tag"] == "noindex, nofollow"
    b = c.get("/coi/?utm_source=x", follow_redirects=False)
    assert (b.status_code, b.headers["location"]) == (301, "/coi?utm_source=x")
    assert c.get("/coi-publica.html", follow_redirects=False).headers["location"] == "/coi"
    for pieza in set(re.findall(r'(?:href|src)="(/[^"?]+\.[a-z0-9]+)"', PAGINA)):
        assert c.get(pieza).status_code == 200, pieza


def test_nada_en_linea_y_los_datos_para_google_dicen_lo_mismo_que_la_pagina():
    assert not re.search(r"\sstyle\s*=|<style|<[^>]*\son[a-z]+\s*=", PAGINA)
    guiones = re.findall(r"<script([^>]*)>(.*?)</script>", PAGINA, re.S)
    assert [a.strip() for a, _ in guiones] == ['type="application/ld+json"', 'src="/coi-publica.js" defer']
    app, preguntas = json.loads(guiones[0][1])["@graph"]
    visibles = re.findall(r"<summary>([^<]+)<svg.*?</summary><p>([^<]+)</p>", PAGINA)
    assert [(q["name"], q["acceptedAnswer"]["text"]) for q in preguntas["mainEntity"]] == visibles and len(visibles) == 4
    assert app["url"] == "https://irremplazables.xyz/coi" and '<link rel="canonical" href="https://irremplazables.xyz/coi">' in PAGINA


@pytest.mark.parametrize("copia", ["static/robots.txt", "server/sin_automatiza/robots.txt"])
def test_los_buscadores_pueden_leer_la_pagina(copia):
    reglas = (RAIZ / copia).read_text(encoding="utf-8").splitlines()
    assert {"Allow: /coi$", "Allow: /coi?", "Allow: /coi-"} <= set(reglas)


def test_los_colores_de_la_pagina_se_escriben_una_vez():
    css = (RAIZ / "static/coi-publica.css").read_text(encoding="utf-8")
    raiz = css[css.index(":root{"):css.index("}", css.index(":root{"))]
    assert not re.search(r"#[0-9a-f]{3,8}\b", css.replace(raiz, ""), re.I)
    claros = (RAIZ / "os/src/styles/tokens.css").read_text(encoding="utf-8").lower()
    for color in re.findall(r"#[0-9a-f]{6}", raiz):
        assert color in claros, color
    assert {c.lower() for c in re.findall(r"#[0-9a-f]{6}\b", PAGINA, re.I)} <= set(re.findall(r"#[0-9a-f]{6}", raiz))
    v = dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", raiz))
    for letra, fondo in (("tinta", "lienzo"), ("letra-2", "lienzo"), ("letra-2", "tarjeta"), ("letra-2", "apagado"),
                         ("tinta", "ambar"), ("tinta", "ambar-claro"), ("error", "lienzo"), ("error", "tarjeta")):
        assert _contraste(v[letra], v[fondo]) >= 4.5, (letra, fondo)


def test_el_script_no_guarda_nada_mas_que_lo_apartado_para_entrar():
    js = (RAIZ / "static/coi-publica.js").read_text(encoding="utf-8")
    assert "localStorage.setItem" not in js and "document.cookie" not in js and "innerHTML" not in js
    assert js.count("sessionStorage.setItem") == 1 and "sessionStorage.removeItem(APARTE)" in js
