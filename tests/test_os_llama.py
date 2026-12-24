"""La votación del nombre de la llama (24 dic 2026): `/api/os/llama` y `/api/admin/llama`.

Lo que se fija aquí:

  - GET sin nada → abierta, no vio, sin voto ni insignia, cierra «2027-01-15».
  - POST visto anota la PRIMERA vez y repetirlo no cambia nada.
  - POST voto: Lama, Lami u «otro» con nombre; también marca visto; la insignia existe si hay voto.
  - Un voto por persona: el segundo da 409 `ya_votaste` con el voto que quedó; ocho a la vez dejan uno.
  - El nombre de «otro»: de 1 a 20 caracteres, sin espacios de sobra ni invisibles.
  - El cierre: un segundo antes se vota; en el instante del cierre y después, 409 `votacion_cerrada`.
  - Sin fila de miembro: GET vacío y POST 503 `sin_cuenta`; nunca se crea la fila.
  - Sin sesión: 401 del middleware. Sin DynamoDB: 503. La persona sale del token, no del cuerpo.
  - Ni el PUT del avance ni otro export de Skool borran el voto.
  - El log no lleva el nombre propuesto ni el correo.
  - Admin: 403 a quien no es admin; conteo, vistos y propuestas agrupadas sin mayúsculas ni acentos,
    sin un solo correo ni nombre de miembro.
"""
from __future__ import annotations

import logging
import threading
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import db
from pipeline.dynamo import cuentas
from pipeline.dynamo import llama as dyn
from server import auth, os_llama_api

MIEMBROS = [("ana@x.com", "sub-ana", "Ana"), ("beto@x.com", "sub-beto", "Beto"),
            ("caro@x.com", "sub-caro", "Caro"), ("dani@x.com", "sub-dani", "Dani"),
            ("eli@x.com", "sub-eli", "Eli")]
ANTES = "2026-12-24 18:00:00+00"


def _sembrar(os_dynamo):
    os_dynamo.reloj(ANTES)
    db.invitaciones_guardar_miembros([{"correo": c, "nombre": n, "plan": "anual", "estado": "ok"}
                                      for c, _, n in MIEMBROS], "2026-12-05T10:00:00+00:00")
    for c, s, _ in MIEMBROS:
        cuentas.guardar_sub(c, s)


@pytest.fixture
def api(os_dynamo, monkeypatch):
    _sembrar(os_dynamo)
    usuario = {"sub": "sub-ana"}
    monkeypatch.setattr(db, "usuario_actual", lambda: usuario["sub"])
    app = FastAPI()
    app.include_router(os_llama_api.router)

    class Api:
        pass
    a = Api()
    a.c, a.dyn, a.usuario = TestClient(app), os_dynamo, usuario
    return a


def _fila(api, correo="ana@x.com") -> dict:
    return api.dyn.tabla("miembros").get_item(Key={"pk": correo, "sk": "MIEMBRO"})["Item"]


VACIO = {"abierta": True, "visto": False, "voto": None, "insignia": False, "cierra": "2027-01-15"}


# ---------------------------------------------------------------- leer y ver

def test_get_sin_nada(api):
    r = api.c.get("/api/os/llama")
    assert r.status_code == 200 and r.json() == VACIO
    assert r.headers["cache-control"] == "no-store"


def test_visto_anota_la_primera_vez_y_es_idempotente(api):
    r = api.c.post("/api/os/llama/visto")
    assert r.status_code == 200 and r.json() == {**VACIO, "visto": True}
    primera = _fila(api)["llama_visto"]
    assert primera == "2026-12-24 18:00:00.000000"
    api.dyn.reloj("2026-12-25 09:00:00+00")
    assert api.c.post("/api/os/llama/visto").json() == {**VACIO, "visto": True}
    assert _fila(api)["llama_visto"] == primera
    assert api.c.get("/api/os/llama").json()["visto"] is True


# ---------------------------------------------------------------- votar

@pytest.mark.parametrize("cuerpo, voto", [
    ({"opcion": "lama"}, {"opcion": "lama", "nombre": "Lama"}),
    ({"opcion": "lami"}, {"opcion": "lami", "nombre": "Lami"}),
    ({"opcion": "lama", "nombre": "Otra cosa"}, {"opcion": "lama", "nombre": "Lama"}),
    ({"opcion": "otro", "nombre": "Chispa"}, {"opcion": "otro", "nombre": "Chispa"}),
    ({"opcion": "otro", "nombre": "x" * 20}, {"opcion": "otro", "nombre": "x" * 20}),
    ({"opcion": "otro", "nombre": "Ñandú de luz"}, {"opcion": "otro", "nombre": "Ñandú de luz"}),
])
def test_votar(api, cuerpo, voto):
    r = api.c.post("/api/os/llama/voto", json=cuerpo)
    assert r.status_code == 200, r.text
    esperado = {**VACIO, "visto": True, "voto": voto, "insignia": True}
    assert r.json() == esperado
    assert api.c.get("/api/os/llama").json() == esperado
    guardado = _fila(api)["llama_voto"]
    assert guardado["opcion"] == voto["opcion"] and guardado["en"] == "2026-12-24 18:00:00.000000"
    assert ("nombre" in guardado) is (voto["opcion"] == "otro")
    assert "llama_insignia" not in _fila(api) and "os" not in _fila(api)


def test_el_nombre_se_guarda_en_nfc(api):
    r = api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Lu\u0301z"})  # u + acento
    assert r.status_code == 200 and r.json()["voto"]["nombre"] == "Lúz"
    assert _fila(api)["llama_voto"]["nombre"] == "L\u00faz"


def test_voto_doble_409_con_el_voto_que_quedo(api):
    assert api.c.post("/api/os/llama/voto", json={"opcion": "lami"}).status_code == 200
    r = api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["codigo"] == "ya_votaste" and d["texto"]
    assert d["actual"]["voto"] == {"opcion": "lami", "nombre": "Lami"} and d["actual"]["insignia"] is True
    assert _fila(api)["llama_voto"]["opcion"] == "lami" and "nombre" not in _fila(api)["llama_voto"]


def test_ocho_a_la_vez_dejan_un_solo_voto(api):
    resultados: list = []
    opciones = [("lama", None), ("lami", None)] * 2 + [("otro", f"N{i}") for i in range(4)]

    def uno(opcion, nombre):
        try:
            resultados.append(("ok", dyn.votar("sub-ana", opcion, nombre)))
        except dyn.YaVotaste as err:
            resultados.append(("ya", err.actual))
    hilos = [threading.Thread(target=uno, args=o) for o in opciones]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    ok = [e for t, e in resultados if t == "ok"]
    ya = [e for t, e in resultados if t == "ya"]
    assert len(ok) == 1 and len(ya) == 7
    assert all(e["voto"] == ok[0]["voto"] for e in ya)
    assert _fila(api)["llama_voto"]["opcion"] == ok[0]["voto"]["opcion"]


@pytest.mark.parametrize("cuerpo, campo", [
    ({"opcion": "otro", "nombre": ""}, "de 1 a 20"),
    ({"opcion": "otro", "nombre": "x" * 21}, "de 1 a 20"),
    ({"opcion": "otro"}, "hace falta «nombre»"),
    ({"opcion": "otro", "nombre": None}, "debe ser texto"),
    ({"opcion": "otro", "nombre": 7}, "debe ser texto"),
    ({"opcion": "otro", "nombre": " Chispa"}, "espacios de sobra"),
    ({"opcion": "otro", "nombre": "Chispa "}, "espacios de sobra"),
    ({"opcion": "otro", "nombre": "Chi  spa"}, "espacios de sobra"),
    ({"opcion": "otro", "nombre": "Chi\tspa"}, "carácter"),
    ({"opcion": "otro", "nombre": "Chi\nspa"}, "carácter"),
    ({"opcion": "otro", "nombre": "Chi\u200bspa"}, "carácter"),
    ({"opcion": "otro", "nombre": "Chi\u00a0spa"}, "carácter"),
    ({"opcion": "otro", "nombre": "Chi\x00spa"}, "carácter"),
    ({"opcion": "Lama"}, "lama, lami u otro"),
    ({"opcion": "nadie"}, "lama, lami u otro"),
    ({}, "lama, lami u otro"),
    ({"opcion": "lama", "correo": "beto@x.com"}, "campo desconocido"),
    ({"opcion": "lama", "sub": "sub-beto"}, "campo desconocido"),
])
def test_voto_invalido_422(api, cuerpo, campo):
    r = api.c.post("/api/os/llama/voto", json=cuerpo)
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert d["codigo"] == "voto_invalido" and campo in d["campo"] and d["texto"]
    assert "llama_voto" not in _fila(api)


@pytest.mark.parametrize("crudo", [b"no es json", b"[1, 2]", b'"lama"', b"x" * 3000])
def test_cuerpo_que_no_sirve_422(api, crudo):
    r = api.c.post("/api/os/llama/voto", content=crudo, headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "voto_invalido"


def test_la_persona_sale_del_token(api):
    api.usuario["sub"] = "sub-beto"
    assert api.c.post("/api/os/llama/voto", json={"opcion": "lami"}).status_code == 200
    assert _fila(api, "beto@x.com")["llama_voto"]["opcion"] == "lami"
    assert "llama_voto" not in _fila(api, "ana@x.com")


# ---------------------------------------------------------------- el cierre

def test_el_cierre_es_el_15_de_enero_completo_en_cdmx():
    assert dyn.CIERRE.isoformat() == "2027-01-16T06:00:00+00:00"
    assert dyn.ULTIMO_DIA.isoformat() == "2027-01-15"


def test_un_segundo_antes_del_cierre_se_vota(api):
    api.dyn.reloj((dyn.CIERRE - timedelta(seconds=1)).isoformat())
    assert api.c.get("/api/os/llama").json()["abierta"] is True
    r = api.c.post("/api/os/llama/voto", json={"opcion": "lama"})
    assert r.status_code == 200 and r.json()["abierta"] is True


@pytest.mark.parametrize("despues", [0, 1, 86400])
def test_en_el_cierre_y_despues_no_se_vota(api, despues):
    api.dyn.reloj((dyn.CIERRE + timedelta(seconds=despues)).isoformat())
    assert api.c.get("/api/os/llama").json() == {**VACIO, "abierta": False}
    r = api.c.post("/api/os/llama/voto", json={"opcion": "lama"})
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "votacion_cerrada"
    assert "llama_voto" not in _fila(api)
    # ver la ventana sigue funcionando
    assert api.c.post("/api/os/llama/visto").json() == {**VACIO, "abierta": False, "visto": True}


def test_quien_voto_sigue_viendo_su_voto_despues_del_cierre(api):
    api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
    api.dyn.reloj((dyn.CIERRE + timedelta(days=3)).isoformat())
    d = api.c.get("/api/os/llama").json()
    assert d["abierta"] is False and d["insignia"] is True and d["voto"]["nombre"] == "Chispa"


# ---------------------------------------------------------------- sin cuenta, sin sesión, sin DynamoDB

def test_sin_fila_de_miembro(api):
    api.usuario["sub"] = "sub-sin-fila"
    assert api.c.get("/api/os/llama").json() == VACIO
    for ruta, cuerpo in (("/api/os/llama/visto", None), ("/api/os/llama/voto", {"opcion": "lama"})):
        r = api.c.post(ruta, json=cuerpo)
        assert r.status_code == 503 and r.json()["detail"]["codigo"] == "sin_cuenta", ruta
    filas = api.dyn.tabla("miembros").scan()["Items"]
    assert len(filas) == len(MIEMBROS) and not any("llama_visto" in f or "llama_voto" in f for f in filas)


def test_sin_dynamo_503(api, monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "postgres")
    for metodo, ruta in (("GET", "/api/os/llama"), ("POST", "/api/os/llama/visto"),
                         ("POST", "/api/os/llama/voto")):
        r = api.c.request(metodo, ruta, json={"opcion": "lama"})
        assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible", ruta


@pytest.fixture
def con_cognito(os_dynamo, monkeypatch):
    """La app entera con el middleware de verdad: «Bearer ADMIN» es admin, «Bearer ana» no."""
    _sembrar(os_dynamo)
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")

    def verificar(token):
        return {"sub": "sub-" + token, "cognito:groups": ["admin"] if token == "ADMIN" else []}
    monkeypatch.setattr(auth, "verificar", verificar)
    from server.app import app
    return TestClient(app)


def test_sin_sesion_401(con_cognito):
    for metodo, ruta in (("GET", "/api/os/llama"), ("POST", "/api/os/llama/visto"),
                         ("POST", "/api/os/llama/voto"), ("GET", "/api/admin/llama")):
        r = con_cognito.request(metodo, ruta, json={"opcion": "lama"})
        assert r.status_code == 401, (ruta, r.status_code)


def test_con_sesion_de_verdad_vota_quien_trae_el_token(con_cognito, os_dynamo):
    r = con_cognito.post("/api/os/llama/voto", json={"opcion": "lami"},
                         headers={"Authorization": "Bearer ana"})
    assert r.status_code == 200 and r.json()["insignia"] is True
    fila = os_dynamo.tabla("miembros").get_item(Key={"pk": "ana@x.com", "sk": "MIEMBRO"})["Item"]
    assert fila["llama_voto"]["opcion"] == "lami"


# ---------------------------------------------------------------- lo demás no borra el voto

def test_ni_el_avance_ni_otro_export_borran_el_voto(api, monkeypatch):
    from server import os_avance_api
    api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
    app = FastAPI()
    app.include_router(os_avance_api.router)
    avance = TestClient(app)
    r = avance.put("/api/os/avance", json={"version": 0, "avance": {"camino": "desde-cero", "hechos": 3}})
    assert r.status_code == 200, r.text
    db.invitaciones_guardar_miembros([{"correo": "ana@x.com", "nombre": "Ana", "plan": "mensual",
                                       "estado": "ok"}], "2026-12-26T10:00:00+00:00")
    fila = _fila(api)
    assert fila["llama_voto"]["nombre"] == "Chispa" and fila["llama_visto"]
    assert fila["os"]["hechos"] == 3 and fila["plan"] == "mensual"
    assert api.c.get("/api/os/llama").json()["voto"] == {"opcion": "otro", "nombre": "Chispa"}


# ---------------------------------------------------------------- el log

def test_el_log_no_lleva_el_nombre_ni_el_correo(api, monkeypatch, caplog):
    # INFO: lo que sí llega al log de la Lambda (las trazas DEBUG de boto no están encendidas)
    with caplog.at_level(logging.INFO):
        api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
        api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
        api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chi  spa"})

        def roto(*a, **k):
            raise RuntimeError("ana@x.com Chispa")
        monkeypatch.setattr(dyn, "votar", roto)
        monkeypatch.setattr(dyn, "leer", roto)
        api.usuario["sub"] = "sub-beto"
        r = api.c.post("/api/os/llama/voto", json={"opcion": "otro", "nombre": "Chispa"})
        assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"
        assert api.c.get("/api/os/llama").status_code == 503
    texto = caplog.text
    assert "RuntimeError" in texto
    assert "Chispa" not in texto and "ana@x.com" not in texto and "beto@x.com" not in texto


# ---------------------------------------------------------------- admin

def _votos(os_dynamo):
    dyn.votar("sub-ana", "otro", "Chispa")
    dyn.votar("sub-beto", "otro", "chispa")
    dyn.votar("sub-caro", "otro", "Chíspa")
    dyn.votar("sub-dani", "lama", None)
    dyn.marcar_visto("sub-eli")          # vio y no votó


def test_admin_conteo_y_propuestas_agrupadas(con_cognito, os_dynamo):
    _votos(os_dynamo)
    r = con_cognito.get("/api/admin/llama", headers={"Authorization": "Bearer ADMIN"})
    assert r.status_code == 200, r.text
    assert r.json() == {"abierta": True, "cierra": "2027-01-15", "total": 4, "vistos": 5,
                        "conteo": {"lama": 1, "lami": 0, "otro": 3},
                        "propuestas": [{"nombre": "Chispa", "votos": 3}]}
    assert r.headers["cache-control"] == "no-store"
    for _, _, nombre in MIEMBROS:
        assert nombre not in r.text
    assert "@" not in r.text and "sub-" not in r.text


def test_admin_ordena_por_votos_y_desempata_por_nombre(os_dynamo):
    _sembrar(os_dynamo)
    for sub, nombre in (("sub-ana", "Zuri"), ("sub-beto", "Abi"), ("sub-caro", "zuri"),
                        ("sub-dani", "Mora")):
        dyn.votar(sub, "otro", nombre)
    r = dyn.resumen()
    assert r["propuestas"] == [{"nombre": "Zuri", "votos": 2}, {"nombre": "Abi", "votos": 1},
                               {"nombre": "Mora", "votos": 1}]


def test_admin_sin_votos(con_cognito):
    r = con_cognito.get("/api/admin/llama", headers={"Authorization": "Bearer ADMIN"})
    assert r.json() == {"abierta": True, "cierra": "2027-01-15", "total": 0, "vistos": 0,
                        "conteo": {"lama": 0, "lami": 0, "otro": 0}, "propuestas": []}


def test_un_no_admin_recibe_403(con_cognito):
    r = con_cognito.get("/api/admin/llama", headers={"Authorization": "Bearer ana"})
    assert r.status_code == 403
    assert r.json()["detail"] == {"codigo": "no_admin", "texto": "Solo para administradores"}


def test_admin_sin_dynamo_503(con_cognito, monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "postgres")
    r = con_cognito.get("/api/admin/llama", headers={"Authorization": "Bearer ADMIN"})
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_nube"


def test_clave_de_nombre():
    assert dyn.clave_de_nombre("Chíspa") == dyn.clave_de_nombre("CHISPA") == "chispa"
    assert dyn.clave_de_nombre("Ñandú de luz") == "nandu de luz"
