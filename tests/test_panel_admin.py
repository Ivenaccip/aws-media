"""El panel de administrador del OS en solo lectura (HANDOFF-ADMIN R1 a R3):
`server/panel_admin_api.py` sobre `pipeline/dynamo/panel.py`.

Lo que se fija aquí:

  - **La puerta es del router**: 401 sin token, 403 sin el grupo `admin`, en TODA ruta que cuelgue
    de /api/admin/panel (se enumeran del esquema de la app real, así que una ruta nueva entra sola).
  - **Solo DynamoDB**: con Aurora o con json, 503 `no_nube`. Y solo GET: el panel no escribe.
  - **R1** trae el contador del mes con el correo y el nombre de cada sub, valida el mes y no
    inventa a nadie (un sub sin fila sale sin correo; una llamada sin usuario, marcada).
  - **R2** cuadra con lo que el invitador ya lee: el export vigente es el de
    `invitaciones_miembros_vigentes` y la última invitación es la última fila de la persona.
  - **R3** cuadra con el bot: el cupo de hoy es `invitaciones_gastado_desde(corte)`, `toca` es
    `toca_correr` y los atorados son `inv.atorados`.
  - Si DynamoDB falla, 503 limpio: ni el mensaje de la excepción ni correos en la respuesta o el log.

Los datos se arman con los escritores REALES del invitador y del contador (`db.invitaciones_*`,
`costos.sumar`): el panel lee lo que ellos escriben, no filas hechas a mano para la prueba. El reloj
va fijo (`os_dynamo.reloj`), así que las fechas no se vencen.
"""
from __future__ import annotations

import ast
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from pipeline import db
from pipeline import invitaciones as inv
from pipeline.dynamo import costos, panel
from server import auth, panel_admin_api

RAIZ = Path(__file__).resolve().parent.parent
PREFIJO = "/api/admin/panel"
# Las vistas que leen DynamoDB. Comunicación lee StickyHive (tests/test_comunicacion.py)
DE_DYNAMO = {("GET", PREFIJO + "/costos"), ("GET", PREFIJO + "/miembros"),
             ("GET", PREFIJO + "/invitador")}
ESPERADAS = DE_DYNAMO | {
             ("GET", PREFIJO + "/comunicacion/mensajes"),
             ("GET", PREFIJO + "/comunicacion/mensajes/{uid}"),
             ("GET", PREFIJO + "/comunicacion/automatizaciones"),
             ("GET", PREFIJO + "/comunicacion/automatizaciones/{uid}")}
UID_DE_PRUEBA = "00000000-0000-4000-8000-000000000000"

UTC = timezone.utc
AHORA = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
CORTE = inv.corte_del_dia(AHORA)                    # 2026-12-07 09:00 UTC
C = CORTE.isoformat()
ANTES = (AHORA - timedelta(hours=1)).isoformat()
V1, V2 = "2026-11-20T10:00:00+00:00", "2026-12-05T10:00:00+00:00"


# ===========================================================================
# la puerta

def rutas_del_panel() -> set[tuple[str, str]]:
    """(método, ruta) de TODO lo que cuelga de /api/admin/panel en la app real, por el esquema
    OpenAPI (que aplana los routers incluidos)."""
    from server.app import app
    paths = app.openapi()["paths"]
    return {(m.upper(), p) for p, ops in paths.items() if p.startswith(PREFIJO)
            for m in ops if m in ("get", "post", "put", "patch", "delete")}


@pytest.fixture
def con_cognito(monkeypatch):
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")

    def verificar(token):
        if token == "VENCIDO":
            raise ValueError("token vencido")
        return {"sub": "sub-" + token, "cognito:groups": ["admin"] if token == "ADMIN" else []}
    monkeypatch.setattr(auth, "verificar", verificar)
    from server.app import app
    return TestClient(app)


def test_la_enumeracion_encuentra_todas_las_rutas():
    """Si esto devolviera pocas, las pruebas de abajo pasarían sin probar nada."""
    assert rutas_del_panel() == ESPERADAS


def test_el_panel_solo_lee():
    assert {m for m, _ in rutas_del_panel()} == {"GET"}


def test_un_no_admin_recibe_403_en_todas_las_rutas(con_cognito):
    for metodo, ruta in sorted(rutas_del_panel()):
        r = con_cognito.request(metodo, ruta, headers={"Authorization": "Bearer ALUMNA"})
        assert r.status_code == 403, (ruta, r.status_code, r.text)
        assert r.json()["detail"] == {"codigo": "no_admin", "texto": "Solo para administradores"}


def test_sin_token_o_con_token_vencido_recibe_401_en_todas_las_rutas(con_cognito):
    for metodo, ruta in sorted(rutas_del_panel()):
        for cabeceras in ({}, {"Authorization": "Bearer VENCIDO"}):
            r = con_cognito.request(metodo, ruta, headers=cabeceras)
            assert r.status_code == 401, (ruta, cabeceras, r.status_code)


def test_un_admin_pasa_la_puerta(con_cognito, os_dynamo, monkeypatch):
    # Comunicación lee StickyHive: aquí va un cliente falso (las pruebas de su contenido están en
    # tests/test_comunicacion.py)
    from pipeline import comunicacion as com

    class Falso:
        def herramienta(self, nombre, args):
            uid = UID_DE_PRUEBA
            return {"list_sequences": {"sequences": []}, "list_workflows": {"workflows": []},
                    "get_sequence": {"uid": uid, "name": "s"},
                    "get_workflow": {"uid": uid, "name": "w"}}[nombre]
    monkeypatch.setattr(com, "cliente", lambda: Falso())
    for metodo, ruta in sorted(rutas_del_panel()):
        ruta = ruta.replace("{uid}", UID_DE_PRUEBA)
        r = con_cognito.request(metodo, ruta, headers={"Authorization": "Bearer ADMIN"})
        assert r.status_code == 200, (ruta, r.status_code, r.text)


def test_la_dependencia_esta_en_el_router_y_ningun_handler_la_llama_a_mano():
    r = panel_admin_api.router
    assert [d.dependency for d in r.dependencies] == [panel_admin_api._exigir_admin]
    for ruta in r.routes:
        assert any(d.call is panel_admin_api._exigir_admin
                   for d in ruta.dependant.dependencies), ruta.path
    arbol = ast.parse((RAIZ / "server" / "panel_admin_api.py").read_text(encoding="utf-8"))
    llamadas = [n for n in ast.walk(arbol) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == "_exigir_admin"]
    assert not llamadas, "un handler llama _exigir_admin a mano: la puerta es del router"


def test_ningun_otro_modulo_declara_rutas_bajo_el_panel():
    for f in (RAIZ / "server").glob("*.py"):
        if f.name == "panel_admin_api.py":
            continue
        codigo = "\n".join(l.split("#", 1)[0] for l in f.read_text(encoding="utf-8").splitlines())
        assert "/api/admin/panel" not in codigo, f"{f.name} declara rutas bajo /api/admin/panel"


def test_el_router_va_antes_del_montaje_de_los_estaticos():
    from server.app import app
    raiz = max(i for i, r in enumerate(app.routes) if type(r).__name__ == "Mount" and r.path == "")
    incluidos = [i for i, r in enumerate(app.routes)
                 if getattr(r, "original_router", None) is panel_admin_api.router]
    assert incluidos and max(incluidos) < raiz


@pytest.mark.parametrize("estado", [None, "json", "postgres"])
def test_sin_dynamo_responde_503_no_nube(monkeypatch, estado):
    """En local con json y en un entorno que todavía lee Aurora, el panel no tiene de dónde leer."""
    monkeypatch.delenv("COGNITO_POOL_ID", raising=False)
    if estado:
        monkeypatch.setenv("STATE_BACKEND", estado)
    else:
        monkeypatch.delenv("STATE_BACKEND", raising=False)
    from server.app import app
    for _, ruta in sorted(ESPERADAS):
        r = TestClient(app).get(ruta)
        assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_nube", ruta


# ===========================================================================
# R1 · costos

@pytest.fixture
def dyn(os_dynamo):
    os_dynamo.reloj("2026-12-07 18:00:00+00")
    return os_dynamo


@pytest.fixture
def cliente(dyn):
    from server.app import app
    return TestClient(app)


def _con_cuenta(dyn, correo: str, sub: str, nombre: str | None = None) -> None:
    """Lo que deja la copia de Aurora (M3) en la fila del miembro que tiene cuenta."""
    item = {"pk": correo, "sk": "MIEMBRO", "correo": correo, "sub": sub}
    if nombre:
        item["nombre"] = nombre
    dyn.tabla("miembros").put_item(Item=item)


def test_costos_trae_el_correo_y_el_nombre_de_cada_sub(dyn, cliente):
    _con_cuenta(dyn, "ana@x.com", "sub-ana", "Ana")
    costos.sumar("coi", "sub-ana", 0.004)
    costos.sumar("coi", "sub-ana", None)                 # sin tarifa
    costos.sumar("coi", "sub-fantasma", 0.001)           # un sub sin fila en miembros
    costos.sumar("coi", None, 0.002)                     # una llamada sin usuario
    r = cliente.get(PREFIJO + "/costos?mes=2026-12")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["mes"] == "2026-12"
    assert d["total"] == {"usd": 0.007, "llamadas": 4, "sin_precio": 1, "miembros": 3}
    filas = {m["usuario"]: m for m in d["por_miembro"]}
    assert filas["sub-ana"] == {"herramienta": "coi", "usuario": "sub-ana", "usd": 0.004,
                                "llamadas": 2, "sin_precio": 1, "correo": "ana@x.com",
                                "nombre": "Ana", "sin_usuario": False,
                                "ultima": "2026-12-07 18:00:00.000000"}
    assert (filas["sub-fantasma"]["correo"], filas["sub-fantasma"]["sin_usuario"]) == (None, False)
    assert (filas[costos.SIN_USUARIO]["correo"], filas[costos.SIN_USUARIO]["sin_usuario"]) == (None, True)
    # del que más gasta al que menos, como el contador
    assert [m["usuario"] for m in d["por_miembro"]] == ["sub-ana", costos.SIN_USUARIO, "sub-fantasma"]


def test_por_persona_suma_sus_herramientas_y_va_del_uso_mas_reciente(dyn, cliente):
    _con_cuenta(dyn, "ana@x.com", "sub-ana", "Ana")
    _con_cuenta(dyn, "beto@x.com", "sub-beto", "Beto")
    for sub, usd in (("sub-viejo", "0.5"), ("sub-viejo2", "0.1")):   # anotados antes del desglose
        dyn.tabla("sistema").put_item(Item={"pk": "COSTO#2026-12", "sk": f"coi#{sub}", "herramienta": "coi",
                                            "usuario": sub, "usd": Decimal(usd), "llamadas": 3})
    dyn.reloj("2026-12-03 12:00:00+00")
    costos.sumar("coi", "sub-ana", 0.004)
    dyn.reloj("2026-12-04 12:00:00+00")
    costos.sumar("imagen", "sub-ana", 0.01)
    dyn.reloj("2026-12-05 12:00:00+00")
    costos.sumar("coi", "sub-beto", 0.001)
    dyn.reloj("2026-12-07 18:00:00+00")
    d = cliente.get(PREFIJO + "/costos?mes=2026-12").json()
    assert [p["usuario"] for p in d["por_persona"]] == ["sub-beto", "sub-ana", "sub-viejo", "sub-viejo2"]
    assert d["por_persona"][1] == {"usuario": "sub-ana", "correo": "ana@x.com", "nombre": "Ana",
                                   "sin_usuario": False, "usd": 0.014, "llamadas": 2, "sin_precio": 0,
                                   "ultima": "2026-12-04 12:00:00.000000"}
    assert d["por_persona"][2]["ultima"] is None
    assert sum(p["usd"] for p in d["por_persona"]) == pytest.approx(d["total"]["usd"])
    assert len(d["dias"]) == 31 and d["sin_dia"] == {"usd": 0.6, "llamadas": 6, "sin_precio": 0}


def test_costos_sin_mes_es_el_mes_actual_en_utc(dyn, cliente):
    dyn.reloj("2027-01-01 03:00:00+00")           # 31 de diciembre en México: ya es enero en UTC
    costos.sumar("coi", "sub-ana", 0.001)
    assert cliente.get(PREFIJO + "/costos").json()["mes"] == "2027-01"
    assert cliente.get(PREFIJO + "/costos?mes=").json()["mes"] == "2027-01"


def test_un_mes_sin_llamadas_trae_ceros(cliente):
    d = cliente.get(PREFIJO + "/costos?mes=2026-01").json()
    assert d["total"] == {"usd": 0, "llamadas": 0, "sin_precio": 0, "miembros": 0}
    assert d["por_miembro"] == [] and d["herramientas"] == {} and d["por_persona"] == []
    assert len(d["dias"]) == 31 and not any(x["llamadas"] for x in d["dias"])


def test_costos_de_una_herramienta_y_las_opciones_del_selector(dyn, cliente):
    _con_cuenta(dyn, "ana@x.com", "sub-ana", "Ana")
    costos.sumar("coi", "sub-ana", 0.004)
    costos.sumar("imagen", "sub-ana", 0.01)
    costos.sumar("imagen", "sub-beto", 0.02)
    todo = cliente.get(PREFIJO + "/costos?mes=2026-12").json()
    # primero las que elige el dueño, en su orden; después las del mes que no están ahí
    assert todo["herramienta"] is None and todo["opciones"] == ["coi", "biblioteca", "pregunta", "imagen"]
    r = cliente.get(PREFIJO + "/costos", params={"mes": "2026-12", "herramienta": "imagen"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["herramienta"] == "imagen" and d["opciones"] == ["coi", "biblioteca", "pregunta", "imagen"]
    assert d["total"] == {"usd": 0.03, "llamadas": 2, "sin_precio": 0, "miembros": 2}
    # misma `ultima` (mismo reloj): desempata el gasto; ana solo con lo suyo de imagen
    assert [(p["usuario"], p["usd"], p["correo"]) for p in d["por_persona"]] == [
        ("sub-beto", 0.02, None), ("sub-ana", 0.01, "ana@x.com")]
    assert {m["herramienta"] for m in d["por_miembro"]} == {"imagen"}
    # vacío = todas, como el mes vacío = el actual
    assert cliente.get(PREFIJO + "/costos?mes=2026-12&herramienta=").json()["total"] == todo["total"]


def test_un_mes_vacio_igual_ofrece_las_herramientas_que_anotan(cliente):
    d = cliente.get(PREFIJO + "/costos?mes=2026-01").json()
    assert d["opciones"] == ["coi", "biblioteca", "pregunta"] == list(costos.CONOCIDAS)
    d = cliente.get(PREFIJO + "/costos?mes=2026-01&herramienta=coi").json()
    assert d["herramienta"] == "coi" and d["total"]["llamadas"] == 0


def test_la_biblioteca_sale_en_ceros_aunque_coi_gaste(dyn, cliente):
    """La Biblioteca de prompts no llama a ningún modelo: en el selector, pero en ceros."""
    costos.sumar("coi", "sub-ana", 0.004)
    d = cliente.get(PREFIJO + "/costos?mes=2026-12&herramienta=biblioteca").json()
    assert d["herramienta"] == "biblioteca" and d["presentes"] == ["coi"]
    assert d["total"] == {"usd": 0, "llamadas": 0, "sin_precio": 0, "miembros": 0}
    assert d["por_persona"] == [] and d["herramientas"] == {}


@pytest.mark.parametrize("herramienta", ["COI", "coi#x", "a b", "1coi", "x" * 40, "../coi"])
def test_una_herramienta_mal_escrita_es_422(cliente, herramienta):
    r = cliente.get(PREFIJO + "/costos", params={"mes": "2026-12", "herramienta": herramienta})
    assert r.status_code == 422 and r.json()["detail"] == {
        "codigo": "herramienta_invalida", "texto": "La herramienta va en minúsculas, por ejemplo coi."}


@pytest.mark.parametrize("mes", ["2026-13", "2026-00", "diciembre", "2026-12-01", "26-12", " 2026-12"])
def test_un_mes_mal_escrito_es_422(cliente, mes):
    r = cliente.get(PREFIJO + "/costos", params={"mes": mes})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "mes_invalido"


def test_la_consola_y_el_panel_traducen_igual_el_sub(dyn):
    from tools import costos_os
    _con_cuenta(dyn, "ana@x.com", "sub-ana", "Ana")
    assert costos_os.correos({"sub-ana", "sub-nadie"}) == {"sub-ana": "ana@x.com"}
    assert panel.correos_de({"sub-ana", "sub-nadie", costos.SIN_USUARIO, ""}) == {
        "sub-ana": {"correo": "ana@x.com", "nombre": "Ana"}}


# ===========================================================================
# R2 · miembros

def _fila(correo, estado="ok", **kw):
    fila = {"correo": correo, "nombre": correo.split("@")[0].title(), "plan": "anual",
            "categoria": "anual", "precio": "$197", "ingreso": "2026-10-01T00:00:00+00:00",
            "estado": estado}
    fila.update(kw)
    return fila


def reclamar(correo, paso=0, detalle=None, *, tope=35):
    return db.invitaciones_reclamar(correo, paso, detalle, corte=C, tope=tope, desde=ANTES)


def _mundo_de_miembros(dyn):
    """a: con cuenta, invitada y con su R1 enviado. b: por revisar, su invitación falló.
    c: estaba en la primera carga y ya no en la vigente. d: excluida. e: nueva, nunca invitada.
    t: una cuenta (tester) que nunca vino en un export."""
    dyn.reloj("2026-11-20 12:00:00+00")
    db.invitaciones_guardar_miembros([_fila("A@x.com"), _fila("b@x.com", "revisar"),
                                      _fila("c@x.com")], V1)
    dyn.reloj("2026-12-05 12:00:00+00")
    db.invitaciones_guardar_miembros([_fila("a@x.com"), _fila("b@x.com"),
                                      _fila("d@x.com", "excluido"), _fila("e@x.com")], V2)
    dyn.tabla("miembros").update_item(Key={"pk": "a@x.com", "sk": "MIEMBRO"},
                                      UpdateExpression="SET #s = :s",
                                      ExpressionAttributeNames={"#s": "sub"},
                                      ExpressionAttributeValues={":s": "sub-a"})
    _con_cuenta(dyn, "t@x.com", "sub-t")
    db.invitaciones_anotar_historial("a@x.com", 0, "2026-11-21T10:00:00+00:00", "tanda1.txt")
    dyn.reloj("2026-12-07 18:00:00+00")
    id_, _ = reclamar("a@x.com", 1)
    db.invitaciones_marcar(id_, "enviado")
    id_, _ = reclamar("b@x.com", 0)
    db.invitaciones_marcar(id_, "fallo:InvalidParameterException")


def test_miembros_cada_quien_con_su_cuenta_y_su_ultima_invitacion(dyn, cliente):
    _mundo_de_miembros(dyn)
    r = cliente.get(PREFIJO + "/miembros")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    por = {m["correo"]: m for m in d["miembros"]}
    assert [m["correo"] for m in d["miembros"]] == sorted(por)
    assert set(por) == {"a@x.com", "b@x.com", "c@x.com", "d@x.com", "e@x.com", "t@x.com"}
    a = por["a@x.com"]
    assert (a["en_export"], a["tiene_cuenta"], a["estado"], a["enviados"]) == (True, True, "ok", 2)
    assert {k: a["ultima"][k] for k in ("paso", "nombre_paso", "origen", "resultado")} == {
        "paso": 1, "nombre_paso": "R1", "origen": "bot", "resultado": "enviado"}
    assert (a["nombre"], a["plan"], a["precio"]) == ("A", "anual", "$197")
    b = por["b@x.com"]
    assert (b["estado"], b["enviados"], b["ultima"]["resultado"]) == (
        "revisar", 0, "fallo:InvalidParameterException")
    assert por["c@x.com"]["en_export"] is False, "no vino en la carga vigente"
    assert (por["e@x.com"]["ultima"], por["e@x.com"]["enviados"]) == (None, 0)
    t = por["t@x.com"]
    assert (t["en_export"], t["tiene_cuenta"], t["estado"]) == (False, True, None)
    assert "sub" not in a, "el panel dice si tiene cuenta, no su sub"
    # sin avisos de StickyHive: los campos de bajas vienen vacíos (tests/test_skool_bajas.py)
    assert (a["skool"], a["suspendido_en"], a["baja"]) == (
        {"entro": None, "se_fue": None, "cancela": None, "acceso_termina": None, "regreso": None,
         "tarjeta": None}, None, False)
    assert d["resumen"] == {"total": 6, "en_export": 4, "con_cuenta": 2, "sin_cuenta": 3,
                            "revisar": 1, "excluidos": 1, "nunca_invitados": 2, "bajas": 0}


def test_miembros_cuadra_con_el_export_que_lee_el_invitador(dyn, cliente):
    """«Cuadra con tools/invitaciones.py estado»: mismo export vigente y mismos por revisar."""
    _mundo_de_miembros(dyn)
    d = cliente.get(PREFIJO + "/miembros").json()
    vigentes = db.invitaciones_miembros_vigentes()
    assert d["resumen"]["en_export"] == len(vigentes)
    assert {m["correo"] for m in d["miembros"] if m["en_export"]} == {m["correo"] for m in vigentes}
    assert ({m["correo"] for m in d["miembros"] if m["en_export"] and m["estado"] == "revisar"}
            == {m["correo"] for m in vigentes if m["estado"] == "revisar"})


def test_sin_ninguna_carga_nadie_esta_en_el_export(dyn, cliente):
    _con_cuenta(dyn, "t@x.com", "sub-t")
    d = cliente.get(PREFIJO + "/miembros").json()
    assert d["vigente_desde"] is None
    assert d["resumen"] == {"total": 1, "en_export": 0, "con_cuenta": 1, "sin_cuenta": 0,
                            "revisar": 0, "excluidos": 0, "nunca_invitados": 0, "bajas": 0}


# ===========================================================================
# R3 · el invitador

def test_el_invitador_sin_nada_puesto_esta_apagado(cliente):
    d = cliente.get(PREFIJO + "/invitador").json()
    assert d["interruptor"] == {"modo": "apagado", "tope": inv.TOPE_DEFECTO, "cada_dias": 1,
                                "frecuencia": "a diario", "nota": None, "creado": None,
                                "nunca_puesto": True}
    assert d["cupo"] == {"corte": "2026-12-07 09:00:00.000000", "tope": inv.TOPE_DEFECTO,
                         "envios_hoy": 0, "libre": inv.TOPE_DEFECTO,
                         "libre_bot": inv.TOPE_DEFECTO - inv.RESERVA_PAGINA,
                         "reserva_pagina": inv.RESERVA_PAGINA}
    assert (d["historial"], d["cargas"], d["revisar"], d["altas"], d["recientes"],
            d["atorados"], d["avisos"]) == ([], [], [], [], [], [], [])
    assert d["bot"]["disponible"] is False and "tools/invitaciones.py hoy" in d["bot"]["motivo"]
    assert d["reloj"]["siguiente_salida"] == "2026-12-08 16:00:00.000000", "las 16:00 de hoy ya pasaron"


def test_el_invitador_cuadra_con_lo_que_cuenta_el_bot(dyn, cliente):
    _mundo_de_miembros(dyn)
    db.invitaciones_ajustar("activo", tope=10, cada_dias=3, nota="arranca")
    id_ = db.invitaciones_reclamar_pagina("e@x.com", 0, corte=C, tope=10,
                                          desde=(AHORA - timedelta(hours=24)).isoformat())
    db.invitaciones_marcar(id_, "enviado")
    db.invitaciones_anotar("d@x.com", 0, "bot", "ensayo")
    d = cliente.get(PREFIJO + "/invitador").json()

    assert {k: d["interruptor"][k] for k in ("modo", "tope", "cada_dias", "frecuencia", "nota")} == {
        "modo": "activo", "tope": 10, "cada_dias": 3, "frecuencia": "cada 3 días", "nota": "arranca"}
    assert d["historial"] == [{"modo": "activo", "tope": 10, "cada_dias": 3, "frecuencia": "cada 3 días",
                               "nota": "arranca", "creado": d["interruptor"]["creado"]}]
    # el cupo: lo vivo desde el corte, igual que el bot
    assert d["cupo"]["envios_hoy"] == db.invitaciones_gastado_desde(C) == 2   # a (R1) y e (página)
    assert (d["cupo"]["libre"], d["cupo"]["libre_bot"]) == (8, 3)
    assert d["hoy"]["bot"] == {"enviado": 1, "fallo": 1, "ensayo": 1}
    assert d["hoy"]["pagina"] == {"enviado": 1}
    assert d["hoy"]["historial"] == {} and d["hoy"]["manual"] == {}
    # el reloj, con la misma función que el bot
    vivos = db.invitaciones_envios()
    assert d["reloj"]["toca"] == inv.toca_correr(3, vivos, inv.siguiente_salida(AHORA))
    assert d["reloj"]["ultima_corrida"].startswith("2026-12-07 18:00:00")
    # las cargas, de la última a la primera
    assert [c["filas"] for c in d["cargas"]] == [4, 3]
    assert [m["correo"] for m in d["revisar"]] == ["b@x.com"]
    # altas: los del export vigente que entraron en los últimos 14 días (a, b y c llegaron el 20
    # de nov y siguen contando desde ese día: la segunda carga no les cambia `creado`)
    assert [m["correo"] for m in d["altas"]] == ["d@x.com", "e@x.com"]
    # recientes: el más nuevo primero
    assert [e["correo"] for e in d["recientes"]][:2] == ["d@x.com", "e@x.com"]
    assert d["recientes"][-1]["origen"] == "historial"
    assert d["atorados"] == []


def test_un_envio_del_bot_que_se_quedo_enviando_sale_como_atorado(dyn, cliente):
    dyn.reloj("2026-12-07 16:00:00+00")
    reclamar("a@x.com", 0)                                   # la Lambda murió antes de marcar
    dyn.reloj("2026-12-07 18:00:00+00")
    d = cliente.get(PREFIJO + "/invitador").json()
    assert [(e["correo"], e["resultado"]) for e in d["atorados"]] == [("a@x.com", "enviando")]
    assert d["atorados"] == [e for e in d["recientes"] if e["resultado"] == "enviando"]


def test_tope_cero_y_frecuencia_larga_avisan(dyn, cliente):
    db.invitaciones_ajustar("activo", tope=0, cada_dias=10)
    d = cliente.get(PREFIJO + "/invitador").json()
    assert len(d["avisos"]) == 2
    assert "Tope 0" in d["avisos"][0] and "Cada 10 días" in d["avisos"][1]
    assert d["cupo"]["libre"] == 0


# ===========================================================================
# cuando DynamoDB falla

def test_si_dynamo_falla_503_sin_el_mensaje_ni_correos(dyn, cliente, monkeypatch, caplog):
    _mundo_de_miembros(dyn)
    secreto = "arn:aws:dynamodb:us-east-1:191241816158:table/aws-media-os-miembros a@x.com"

    def revienta(*_a, **_k):
        raise ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": secreto}},
                          "Query")
    monkeypatch.setattr(panel.base, "consultar_todo", revienta)
    monkeypatch.setattr(panel.base, "recorrer_todo", revienta)
    with caplog.at_level(logging.DEBUG):
        for _, ruta in sorted(DE_DYNAMO):
            r = cliente.get(ruta)
            assert r.status_code == 503, (ruta, r.status_code)
            assert r.json()["detail"]["codigo"] == "no_disponible"
            assert "arn:" not in r.text and "@" not in r.text
    assert "arn:" not in caplog.text and "@x.com" not in caplog.text
    assert "ClientError" in caplog.text


def test_el_panel_no_escribe_nada(dyn, cliente):
    """Abrir las tres vistas deja las tablas exactamente como estaban."""
    _mundo_de_miembros(dyn)
    costos.sumar("coi", "sub-a", 0.001)

    def foto():
        return {t: sorted(map(repr, dyn.base.recorrer_todo(dyn.tabla(t))))
                for t in dyn.tablas.TABLAS}
    antes = foto()
    for _, ruta in sorted(DE_DYNAMO):
        assert cliente.get(ruta).status_code == 200
    assert foto() == antes
