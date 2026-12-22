"""OS·44 — la ficha y el avance del roadmap se guardan en DynamoDB (`/api/os/avance`).

Lo que se fija aquí:

  - GET sin haber guardado → avance null y versión 0; PUT con versión 0 lo crea; cada PUT sube 1.
  - El avance vive en la fila del miembro (por el sub del token) y no toca lo del export ni el sub;
    un export que llega después no lo borra.
  - Si otro equipo guardó en medio → 409 `version_vieja` con lo que hay; no se pisa.
  - Validación estricta: campo desconocido, camino que no está en `caminos.json`, rangos, tipos.
  - Sin fila de miembro → GET vacío y PUT 503 `sin_cuenta`; nunca se crea la fila.
  - Cuando `hechos` sube: `os_avanzo` y una fila PASO en `actividad`. Si baja, nada.
  - Sin DynamoDB → 503 `no_disponible`; si DynamoDB falla, el log no lleva lo que escribió.
  - GET y PUT devuelven el `plan` del export («anual», «mensual» o null) para los beneficios del OS;
    el PUT no lo cambia aunque lo manden.
  - La copia desde Aurora se niega si ya hay avance guardado (lo borraría).
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
from boto3.dynamodb.conditions import Key
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import db
from pipeline.dynamo import avance as dyn
from pipeline.dynamo import cuentas
from server import os_avance_api

SUB = "sub-ana"
CORREO = "ana@x.com"
TEXTO = "Vendo pasteles por encargo y quiero más pedidos. Tengo 3 horas a la semana."


@pytest.fixture
def api(os_dynamo, monkeypatch):
    os_dynamo.reloj("2026-12-13 18:00:00+00")
    db.invitaciones_guardar_miembros([{"correo": CORREO, "nombre": "Ana", "plan": "anual",
                                       "estado": "ok"}], "2026-12-05T10:00:00+00:00")
    cuentas.guardar_sub(CORREO, SUB)
    usuario = {"sub": SUB}
    monkeypatch.setattr(db, "usuario_actual", lambda: usuario["sub"])
    app = FastAPI()
    app.include_router(os_avance_api.router)

    class Api:
        pass
    a = Api()
    a.c, a.dyn, a.usuario = TestClient(app), os_dynamo, usuario
    return a


def _fila(api) -> dict:
    return api.dyn.tabla("miembros").get_item(Key={"pk": CORREO, "sk": "MIEMBRO"})["Item"]


def _pasos(api) -> list[dict]:
    return api.dyn.tabla("actividad").query(KeyConditionExpression=Key("pk").eq(CORREO))["Items"]


def _guardar(api, version: int, **avance):
    return api.c.put("/api/os/avance", json={"version": version, "avance": avance})


def _detalle(r) -> dict:
    d = r.json()["detail"]
    assert {"codigo", "texto"} <= set(d)
    return d


# ===========================================================================
# camino feliz

def test_sin_guardar_es_null_y_version_cero(api):
    r = api.c.get("/api/os/avance")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"avance": None, "version": 0, "actualizado_en": None, "plan": "anual"}


def test_guardar_y_leer(api):
    r = _guardar(api, 0, texto=TEXTO, para=["Para mi negocio"], nivel="La uso a veces",
                 busca="Ahorrar tiempo en mi trabajo", camino="mi-negocio", horas=3, armado=True,
                 hechos=2, misiones={"sesion": True, "otra": False}, cerrados={"herr": True},
                 ficha={"meta": "más pedidos", "tiempo": "3 horas a la semana"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["version"] == 1 and d["actualizado_en"].startswith("2026-12-13 18:00:00")
    assert d["avance"]["misiones"] == {"sesion": True}          # las false no se guardan
    leido = api.c.get("/api/os/avance").json()
    assert leido == d
    assert leido["avance"] == {
        "texto": TEXTO, "para": ["Para mi negocio"], "nivel": "La uso a veces",
        "busca": "Ahorrar tiempo en mi trabajo", "camino": "mi-negocio", "horas": 3,
        "armado": True, "sencillo": False, "hechos": 2, "misiones": {"sesion": True},
        "cerrados": {"herr": True}, "ficha": {"meta": "más pedidos", "tiempo": "3 horas a la semana"}}


def test_lo_que_falta_toma_su_valor_inicial(api):
    assert _guardar(api, 0, camino="audiencia").json()["avance"] == {**dyn.CAMPOS,
                                                                    "camino": "audiencia"}


def test_cada_guardado_sube_la_version(api):
    assert _guardar(api, 0, hechos=1).json()["version"] == 1
    assert _guardar(api, 1, hechos=2).json()["version"] == 2
    assert _guardar(api, 2, hechos=2, armado=True).json()["version"] == 3
    assert api.c.get("/api/os/avance").json()["avance"]["armado"] is True


def test_no_toca_lo_del_export_ni_el_sub_y_el_export_no_lo_borra(api):
    antes = _fila(api)
    _guardar(api, 0, texto=TEXTO)
    despues = _fila(api)
    assert {k: v for k, v in despues.items() if not k.startswith("os")} == antes
    assert despues["os_empezo"] == despues["os_actualizado"]
    db.invitaciones_guardar_miembros([{"correo": CORREO, "nombre": "Ana R.", "plan": "anual",
                                       "estado": "ok"}], "2026-12-12T10:00:00+00:00")
    assert api.c.get("/api/os/avance").json()["avance"]["texto"] == TEXTO
    assert _fila(api)["sub"] == SUB


def test_os_empezo_es_el_primer_guardado(api):
    _guardar(api, 0)
    api.dyn.reloj("2026-12-14 09:00:00+00")
    _guardar(api, 1, hechos=1)
    f = _fila(api)
    assert f["os_empezo"].startswith("2026-12-13") and f["os_actualizado"].startswith("2026-12-14")


# ===========================================================================
# dos equipos

def test_version_vieja_no_pisa_y_devuelve_lo_que_hay(api):
    _guardar(api, 0, hechos=3)                    # equipo A
    _guardar(api, 1, hechos=4)                    # equipo A otra vez
    r = _guardar(api, 1, hechos=1)                # equipo B leyó la versión 1
    assert r.status_code == 409
    d = _detalle(r)
    assert d["codigo"] == "version_vieja"
    assert d["actual"]["version"] == 2 and d["actual"]["avance"]["hechos"] == 4
    assert api.c.get("/api/os/avance").json()["avance"]["hechos"] == 4


def test_version_cero_con_avance_guardado_es_vieja(api):
    _guardar(api, 0, hechos=1)
    r = _guardar(api, 0, hechos=0)                # otro navegador que nunca leyó
    assert r.status_code == 409 and _detalle(r)["actual"]["version"] == 1


# ===========================================================================
# validación

@pytest.mark.parametrize("avance", [
    {"nombre": "Ana"},                               # no se guarda: viene del export
    {"camino": "otro-camino"},
    {"camino": 0},                                   # el número de antes del 12 dic
    {"hechos": 17}, {"hechos": -1}, {"hechos": True}, {"hechos": 2.5},
    {"horas": 0}, {"horas": 13},
    {"armado": "si"},
    {"texto": "x" * (dyn.MAX_TEXTO + 1)}, {"texto": "a\x00b"},
    {"para": "Para mi negocio"}, {"para": ["x"] * (dyn.MAX_PARA + 1)}, {"para": [1]},
    {"misiones": {"con espacio": True}}, {"misiones": {"ok": "si"}}, {"misiones": []},
    {"ficha": {"otra": "x"}}, {"ficha": {"meta": "x" * (dyn.MAX_FICHA + 1)}},
])
def test_avance_invalido(api, avance):
    r = _guardar(api, 0, **avance)
    assert r.status_code == 422 and _detalle(r)["codigo"] == "avance_invalido"
    assert "os" not in _fila(api)


@pytest.mark.parametrize("cuerpo", [
    {"avance": {}}, {"version": -1, "avance": {}}, {"version": True, "avance": {}},
    {"version": "1", "avance": {}}, {"version": 0, "avance": None}, {"version": 0, "avance": []},
    [], "texto",
])
def test_cuerpo_invalido(api, cuerpo):
    r = api.c.put("/api/os/avance", json=cuerpo)
    assert r.status_code == 422 and _detalle(r)["codigo"] == "avance_invalido"


def test_json_roto_y_cuerpo_enorme(api):
    r = api.c.put("/api/os/avance", content=b"{no", headers={"content-type": "application/json"})
    assert r.status_code == 422
    r = api.c.put("/api/os/avance", content=b" " * (40 * 1024))
    assert r.status_code == 422


def test_los_caminos_son_los_de_caminos_json():
    assert dyn.ids_de_caminos() == {"desde-cero", "mi-negocio", "vender-ia", "audiencia"}


def test_para_sin_repetidos_ni_vacios(api):
    r = _guardar(api, 0, para=["Para mi negocio", " Para mi negocio ", ""])
    assert r.json()["avance"]["para"] == ["Para mi negocio"]


# ===========================================================================
# la historia: cuándo avanzó

def test_al_subir_hechos_anota_el_paso(api):
    _guardar(api, 0, hechos=2)
    api.dyn.reloj("2026-12-15 12:00:00+00")
    _guardar(api, 1, hechos=5)
    pasos = sorted(_pasos(api), key=lambda f: f["sk"])
    assert [(p["tipo"], int(p["de"]), int(p["a"])) for p in pasos] == [("PASO", 0, 2), ("PASO", 2, 5)]
    assert pasos[1]["sk"].startswith("2026-12-15 12:00:00") and pasos[1]["sk"].endswith("#PASO#05")
    assert _fila(api)["os_avanzo"].startswith("2026-12-15")


def test_sin_subir_hechos_no_anota(api):
    _guardar(api, 0, hechos=3)
    api.dyn.reloj("2026-12-20 12:00:00+00")
    _guardar(api, 1, hechos=3, armado=True)
    _guardar(api, 2, hechos=1)                       # empezar de nuevo
    assert len(_pasos(api)) == 1
    assert _fila(api)["os_avanzo"].startswith("2026-12-13")


def test_si_anotar_el_paso_falla_el_guardado_queda(api, monkeypatch, caplog):
    real = dyn.base.tabla

    class Rota:
        def put_item(self, **kw):
            raise RuntimeError("actividad no responde")

    monkeypatch.setattr(dyn.base, "tabla", lambda n: Rota() if n == "actividad" else real(n))
    with caplog.at_level(logging.WARNING):
        r = _guardar(api, 0, hechos=1, texto=TEXTO)
    assert r.status_code == 200 and r.json()["version"] == 1
    assert CORREO not in caplog.text and TEXTO not in caplog.text


# ===========================================================================
# sin cuenta, sin DynamoDB, DynamoDB caído

def test_sin_fila_de_miembro(api):
    api.usuario["sub"] = "sub-sin-fila"
    assert api.c.get("/api/os/avance").json() == {"avance": None, "version": 0,
                                                  "actualizado_en": None, "plan": None}
    r = _guardar(api, 0, hechos=1)
    assert r.status_code == 503 and _detalle(r)["codigo"] == "sin_cuenta"
    filas = api.dyn.tabla("miembros").scan()["Items"]
    assert all("os" not in f for f in filas) and len(filas) == 1


def test_el_sub_se_movio_a_otra_fila(api):
    _guardar(api, 0, hechos=1)
    cuentas.guardar_sub("nuevo@x.com", SUB)          # cambió de correo en Cognito
    assert api.c.get("/api/os/avance").json()["version"] == 0     # la fila nueva no tiene avance
    assert _guardar(api, 0, hechos=2).json()["version"] == 1
    assert api.dyn.tabla("miembros").get_item(
        Key={"pk": "nuevo@x.com", "sk": "MIEMBRO"})["Item"]["os"]["hechos"] == 2


def test_sin_dynamo_no_disponible(api, monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "postgres")
    for r in (api.c.get("/api/os/avance"), _guardar(api, 0)):
        assert r.status_code == 503 and _detalle(r)["codigo"] == "no_disponible"


def test_dynamo_caido_no_disponible_y_el_log_no_lleva_el_contenido(api, monkeypatch, caplog):
    def roto(*a, **kw):
        raise RuntimeError(f"DynamoDB no responde {CORREO}")
    monkeypatch.setattr(dyn, "fila_de", roto)
    with caplog.at_level(logging.WARNING):
        r1 = api.c.get("/api/os/avance")
        r2 = _guardar(api, 0, texto=TEXTO)
    for r in (r1, r2):
        assert r.status_code == 503 and _detalle(r)["codigo"] == "no_disponible"
        assert "DynamoDB" not in r.text
    assert CORREO not in caplog.text and TEXTO not in caplog.text


# ===========================================================================
# montaje y la copia desde Aurora

def test_el_router_esta_montado_y_protegido():
    from server import auth
    from server.app import app
    rutas = app.openapi()["paths"]
    assert {"get", "put"} <= set(rutas["/api/os/avance"])
    fuente = (Path(__file__).resolve().parent.parent / "server" / "app.py").read_text(encoding="utf-8")
    assert fuente.index("include_router(os_avance_router)") < fuente.index('app.mount("/"')
    assert "/api/os/avance".startswith(auth.PREFIJOS_PROTEGIDOS)
    assert not "/api/os/avance".startswith(auth.PREFIJOS_PUBLICOS)


def test_la_copia_desde_aurora_ve_el_avance_como_de_la_app():
    from tools import aurora_a_dynamo as ad
    assert ad.de_la_app("miembros", {"pk": CORREO, "sk": "MIEMBRO", "os_version": 1})
    assert not ad.de_la_app("miembros", {"pk": CORREO, "sk": "MIEMBRO", "sub": SUB})
    assert ad.de_la_app("actividad", {"pk": CORREO, "sk": "x#PASO#01", "tipo": "PASO"})
    assert not ad.de_la_app("actividad", {"pk": CORREO, "sk": "x#INVITACION#1",
                                          "tipo": "INVITACION"})


# ===========================================================================
# el plan del export (los beneficios del OS)

def test_el_plan_viaja_en_get_y_put_y_el_put_no_lo_cambia(api):
    r = _guardar(api, 0, hechos=1)
    assert r.status_code == 200 and r.json()["plan"] == "anual"
    # mandarlo en el avance no cuela: es un campo desconocido
    r = api.c.put("/api/os/avance", json={"version": 1, "avance": {"hechos": 2, "plan": "mensual"}})
    assert r.status_code == 422 and _detalle(r)["codigo"] == "avance_invalido"
    assert api.c.get("/api/os/avance").json()["plan"] == "anual"
    assert _fila(api)["plan"] == "anual"


def test_el_plan_sigue_al_export(api):
    """Si el export lo cambia (se pasó a mensual), el siguiente GET ya lo dice."""
    db.invitaciones_guardar_miembros([{"correo": CORREO, "nombre": "Ana", "plan": "mensual",
                                       "estado": "ok"}], "2026-12-06T10:00:00+00:00")
    assert api.c.get("/api/os/avance").json()["plan"] == "mensual"


@pytest.mark.parametrize("plan", [None, "fai", "", "ANUAL"])
def test_un_plan_que_no_es_anual_ni_mensual_sale_null(plan):
    assert dyn.plan_de({"plan": plan}) is None
    assert dyn.plan_de({}) is None
