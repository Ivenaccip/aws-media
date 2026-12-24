"""D-M4 — el contador de costos de IA en DynamoDB (`pipeline/dynamo/costos.py`) y su enganche
en COI (`server/coi_api.py`).

Lo que se fija aquí:

  - Cada llamada SUMA (`ADD`, atómico) dólares y llamadas en la fila del mes, la herramienta y
    el miembro. Muchas a la vez no se pisan.
  - Sin tarifa no se inventan dólares: la llamada va a `sin_precio`.
  - El mes es el de UTC (como factura el proveedor), no el de México.
  - Anotar nunca tumba la llamada: `sumar` no lanza, y COI responde igual si el contador
    falla o tarda.
  - COI anota toda llamada al modelo que respondió (también las que no gastaron un uso), y
    ninguna que no llegó a responder.
  - La fila solo lleva números y llaves: nada de lo que la persona escribió.
  - Cada llamada también suma en su DÍA (UTC) dentro de la misma fila y la misma escritura, y
    deja la hora de la última llamada: el mes es exactamente la suma de sus días, salvo lo
    anotado antes del desglose, que va a `sin_dia` y no a un día inventado.
"""
from __future__ import annotations

import re
import time
import uuid
from decimal import Decimal

import pytest

from pipeline import coi, db, llm, moderacion
from pipeline.dynamo import costos
from server import coi_api
from test_coi_mundo import casa_de_prueba  # noqa: F401 — «De la casa» de prueba para el API
from test_dynamo_coi import en_hilos

TEXTO = "Quiero un plan para mi canal de cocina con recetas de mi abuela"
_ATRIBUTOS = {"pk", "sk", "herramienta", "usuario", "usd", "llamadas", "sin_precio", "ultima"}


def _solo_llaves_y_numeros(fila: dict) -> bool:
    return all(k in _ATRIBUTOS or costos._DIA.fullmatch(k) for k in fila)


def _filas(os_dynamo) -> list[dict]:
    return os_dynamo.base.limpio(os_dynamo.base.recorrer_todo(os_dynamo.tabla("sistema")))


# ---------------------------------------------------------------------------
# sumar y leer

def test_sin_dynamo_no_anota_ni_toca_aws(monkeypatch):
    monkeypatch.delenv("OS_BACKEND", raising=False)
    monkeypatch.setattr(costos.base, "tabla", lambda *_: pytest.fail("no debía tocar DynamoDB"))
    assert costos.sumar("coi", "sub-ana", 0.01) is False


def test_suma_dolares_y_llamadas_por_miembro_y_herramienta(os_dynamo):
    os_dynamo.reloj("2026-12-07 18:00:00+00")
    T = "2026-12-07 18:00:00.000000"
    assert costos.sumar("coi", "sub-ana", 0.0015)
    assert costos.sumar("coi", "sub-ana", 0.0025)
    assert costos.sumar("coi", "sub-beto", 0.001)
    assert costos.sumar("imagen", "sub-ana", 0.04)
    mes = costos.del_mes("2026-12")
    assert mes["mes"] == "2026-12"
    assert mes["herramientas"] == {
        "coi": {"usd": 0.005, "llamadas": 3, "sin_precio": 0, "miembros": 2},
        "imagen": {"usd": 0.04, "llamadas": 1, "sin_precio": 0, "miembros": 1}}
    assert mes["total"] == {"usd": 0.045, "llamadas": 4, "sin_precio": 0, "miembros": 2}
    assert mes["por_miembro"] == [
        {"herramienta": "imagen", "usuario": "sub-ana", "usd": 0.04, "llamadas": 1, "sin_precio": 0, "ultima": T},
        {"herramienta": "coi", "usuario": "sub-ana", "usd": 0.004, "llamadas": 2, "sin_precio": 0, "ultima": T},
        {"herramienta": "coi", "usuario": "sub-beto", "usd": 0.001, "llamadas": 1, "sin_precio": 0, "ultima": T}]
    # el actual por defecto
    assert costos.del_mes() == mes


def test_la_fila_solo_lleva_llaves_y_numeros(os_dynamo):
    os_dynamo.reloj("2026-12-07 18:00:00+00")
    costos.sumar("coi", "sub-ana", 0.002)
    costos.sumar("coi", "sub-ana", None)
    (fila,) = _filas(os_dynamo)
    assert fila == {"pk": "COSTO#2026-12", "sk": "coi#sub-ana", "herramienta": "coi",
                    "usuario": "sub-ana", "usd": 0.002, "llamadas": 2, "sin_precio": 1,
                    "d07_usd": 0.002, "d07_llamadas": 2, "d07_sin_precio": 1,
                    "ultima": "2026-12-07 18:00:00.000000"}
    assert _solo_llaves_y_numeros(fila)


def test_cada_llamada_suma_en_su_dia_utc_y_el_mes_cuadra(os_dynamo):
    os_dynamo.reloj("2026-12-01 03:00:00+00")      # 30 de noviembre en México: ya es el 1 en UTC
    costos.sumar("coi", "sub-ana", 0.001)
    os_dynamo.reloj("2026-12-07 10:00:00+00")
    costos.sumar("coi", "sub-ana", 0.002)
    costos.sumar("coi", "sub-beto", None)
    costos.sumar("imagen", "sub-ana", 0.04)
    os_dynamo.reloj("2026-12-31 23:59:59+00")
    costos.sumar("coi", "sub-beto", 0.003)
    mes = costos.del_mes("2026-12")
    assert [d["dia"] for d in mes["dias"]] == [f"2026-12-{n:02d}" for n in range(1, 32)]
    por = {d["dia"][-2:]: d for d in mes["dias"]}
    assert por["01"] == {"dia": "2026-12-01", "usd": 0.001, "llamadas": 1, "sin_precio": 0, "miembros": 1}
    # ana en dos herramientas y beto: dos miembros, no tres
    assert por["07"] == {"dia": "2026-12-07", "usd": 0.042, "llamadas": 3, "sin_precio": 1, "miembros": 2}
    assert por["31"] == {"dia": "2026-12-31", "usd": 0.003, "llamadas": 1, "sin_precio": 0, "miembros": 1}
    assert por["02"] == {"dia": "2026-12-02", "usd": 0, "llamadas": 0, "sin_precio": 0, "miembros": 0}
    assert mes["sin_dia"] == {"usd": 0, "llamadas": 0, "sin_precio": 0}
    for c in ("llamadas", "sin_precio"):
        assert sum(d[c] for d in mes["dias"]) == mes["total"][c]
    assert sum(d["usd"] for d in mes["dias"]) == pytest.approx(mes["total"]["usd"])
    assert {(m["herramienta"], m["usuario"]): m["ultima"] for m in mes["por_miembro"]} == {
        ("coi", "sub-ana"): "2026-12-07 10:00:00.000000",
        ("imagen", "sub-ana"): "2026-12-07 10:00:00.000000",
        ("coi", "sub-beto"): "2026-12-31 23:59:59.000000"}


def test_lo_anotado_antes_del_desglose_va_al_total_y_a_sin_dia(os_dynamo):
    """dev anota costos desde M4: esas filas no traen días ni `ultima`. No se reparten en un día
    inventado."""
    os_dynamo.tabla("sistema").put_item(Item={
        "pk": "COSTO#2026-12", "sk": "coi#sub-ana", "herramienta": "coi", "usuario": "sub-ana",
        "usd": Decimal("0.005"), "llamadas": 4, "sin_precio": 1})
    os_dynamo.tabla("sistema").put_item(Item={
        "pk": "COSTO#2026-12", "sk": "coi#sub-beto", "herramienta": "coi", "usuario": "sub-beto",
        "usd": Decimal("0.001"), "llamadas": 1})
    os_dynamo.reloj("2026-12-07 18:00:00+00")
    costos.sumar("coi", "sub-ana", 0.002)
    mes = costos.del_mes("2026-12")
    assert (mes["total"]["usd"], mes["total"]["llamadas"]) == (0.008, 6)
    assert mes["sin_dia"] == {"usd": 0.006, "llamadas": 5, "sin_precio": 1}
    assert [(d["dia"], d["llamadas"]) for d in mes["dias"] if d["llamadas"]] == [("2026-12-07", 1)]
    assert {m["usuario"]: m["ultima"] for m in mes["por_miembro"]} == {
        "sub-ana": "2026-12-07 18:00:00.000000", "sub-beto": None}


@pytest.mark.parametrize("mes, dias", [("2026-11", 30), ("2027-02", 28), ("2028-02", 29), ("2027-01", 31)])
def test_los_dias_son_los_del_calendario_aunque_no_haya_llamadas(os_dynamo, mes, dias):
    d = costos.del_mes(mes)
    assert len(d["dias"]) == dias and d["dias"][-1]["dia"] == f"{mes}-{dias}"
    assert not any(x["llamadas"] or x["usd"] for x in d["dias"])


def test_filtrar_por_herramienta_deja_solo_lo_suyo_y_presentes_no_se_filtra(os_dynamo):
    """El selector del panel: con `herramienta`, total, días, sin_dia y miembros son solo suyos;
    `presentes` sigue diciendo qué herramientas tuvieron llamadas en el mes."""
    os_dynamo.tabla("sistema").put_item(Item={   # anotada antes del desglose por día
        "pk": "COSTO#2026-12", "sk": "imagen#sub-carla", "herramienta": "imagen",
        "usuario": "sub-carla", "usd": Decimal("0.5"), "llamadas": 2})
    os_dynamo.reloj("2026-12-03 12:00:00+00")
    costos.sumar("coi", "sub-ana", 0.001)
    costos.sumar("imagen", "sub-ana", 0.04)
    os_dynamo.reloj("2026-12-05 12:00:00+00")
    costos.sumar("coi", "sub-beto", None)
    todo = costos.del_mes("2026-12")
    assert (todo["herramienta"], todo["presentes"]) == (None, ["coi", "imagen"])
    assert (todo["total"]["llamadas"], todo["total"]["miembros"]) == (5, 3)
    coi = costos.del_mes("2026-12", "coi")
    assert (coi["herramienta"], coi["presentes"]) == ("coi", ["coi", "imagen"])
    assert coi["total"] == {"usd": 0.001, "llamadas": 2, "sin_precio": 1, "miembros": 2}
    assert list(coi["herramientas"]) == ["coi"]
    assert {m["herramienta"] for m in coi["por_miembro"]} == {"coi"}
    assert [(d["dia"][-2:], d["llamadas"], d["miembros"]) for d in coi["dias"] if d["llamadas"]] == [
        ("03", 1, 1), ("05", 1, 1)]
    assert coi["sin_dia"] == {"usd": 0, "llamadas": 0, "sin_precio": 0}
    imagen = costos.del_mes("2026-12", "imagen")
    assert imagen["total"] == {"usd": 0.54, "llamadas": 3, "sin_precio": 0, "miembros": 2}
    assert imagen["sin_dia"] == {"usd": 0.5, "llamadas": 2, "sin_precio": 0}
    # la suma de las herramientas por separado es el mes completo
    assert coi["total"]["usd"] + imagen["total"]["usd"] == pytest.approx(todo["total"]["usd"])
    for n, d in enumerate(todo["dias"]):
        assert d["llamadas"] == coi["dias"][n]["llamadas"] + imagen["dias"][n]["llamadas"]


def test_una_herramienta_sin_llamadas_en_el_mes_da_ceros(os_dynamo):
    costos.sumar("coi", "sub-ana", 0.001)
    d = costos.del_mes(costos.mes_de(), "imagen")
    assert d["total"] == {"usd": 0, "llamadas": 0, "sin_precio": 0, "miembros": 0}
    assert d["por_miembro"] == [] and d["herramientas"] == {} and d["presentes"] == ["coi"]
    assert not any(x["llamadas"] for x in d["dias"])


@pytest.mark.parametrize("herramienta", ["", "COI", "coi#x", "a b", "1coi", 3, "x" * 40])
def test_leer_con_una_herramienta_rara_es_error(os_dynamo, herramienta):
    with pytest.raises(ValueError):
        costos.del_mes("2026-12", herramienta)


def test_las_conocidas_son_nombres_validos_y_coi_va_primero():
    assert costos.CONOCIDAS[:2] == ("coi", "biblioteca")
    assert all(costos.HERRAMIENTA.fullmatch(h) for h in costos.CONOCIDAS)
    assert len(set(costos.CONOCIDAS)) == len(costos.CONOCIDAS)


def test_la_biblioteca_no_anota_costos():
    """Si un día la Biblioteca llama a un modelo, tiene que anotar con `sumar("biblioteca", …)`:
    hoy su API no importa el contador, ni a ningún cliente de modelos."""
    from pathlib import Path
    texto = (Path(__file__).resolve().parent.parent / "server" / "biblioteca_api.py").read_text("utf-8")
    assert "costos" not in texto and "llm" not in texto


@pytest.mark.parametrize("usd", [None, float("nan"), float("inf"), -0.01, True, "0.01"])
def test_sin_tarifa_no_se_inventan_dolares(os_dynamo, usd):
    assert costos.sumar("coi", "sub-ana", usd)
    (fila,) = _filas(os_dynamo)
    assert "usd" not in fila and (fila["llamadas"], fila["sin_precio"]) == (1, 1)
    assert costos.del_mes()["herramientas"]["coi"] == {"usd": 0.0, "llamadas": 1, "sin_precio": 1,
                                                        "miembros": 1}


def test_cero_dolares_es_un_precio_conocido(os_dynamo):
    assert costos.sumar("coi", "sub-ana", 0)
    (fila,) = _filas(os_dynamo)
    assert (fila["usd"], fila["llamadas"], fila.get("sin_precio", 0)) == (0, 1, 0)


def test_el_mes_es_el_de_utc(os_dynamo):
    # 31 de diciembre a las 21:00 en México = 1 de enero en UTC: el proveedor ya factura enero
    os_dynamo.reloj("2027-01-01 03:00:00+00")
    costos.sumar("coi", "sub-ana", 0.001)
    assert costos.del_mes("2027-01")["total"]["llamadas"] == 1
    assert costos.del_mes("2026-12")["total"]["llamadas"] == 0


def test_sin_usuario_cuenta_aparte(os_dynamo):
    costos.sumar("coi", None, 0.001)
    costos.sumar("coi", "", 0.001)
    (fila,) = _filas(os_dynamo)
    assert (fila["usuario"], fila["llamadas"]) == (costos.SIN_USUARIO, 2)


@pytest.mark.parametrize("herramienta", ["", "COI", "coi#x", "a b", "1coi", None, "x" * 40])
def test_una_herramienta_rara_no_se_anota(os_dynamo, herramienta):
    assert costos.sumar(herramienta, "sub-ana", 0.001) is False
    assert _filas(os_dynamo) == []


def test_muchas_a_la_vez_no_se_pisan(os_dynamo):
    def pestana(i):
        for _ in range(25):
            assert costos.sumar("coi", f"sub-{i % 2}", 0.000123)
    en_hilos(8, pestana)
    mes = costos.del_mes()
    assert mes["total"]["llamadas"] == 200
    assert Decimal(str(mes["total"]["usd"])) == Decimal("0.000123") * 200
    assert [m["llamadas"] for m in mes["por_miembro"]] == [100, 100]


def test_si_dynamodb_falla_sumar_no_lanza(os_dynamo, caplog):
    os_dynamo.cliente.delete_table(TableName="prueba-os-sistema")
    assert costos.sumar("coi", "sub-ana", 0.001) is False
    assert "no se pudo anotar" in caplog.text and "sub-ana" not in caplog.text


def test_leer_si_falla_lanza_y_un_mes_raro_es_error(os_dynamo):
    with pytest.raises(ValueError):
        costos.del_mes("2026-13")
    with pytest.raises(ValueError):
        costos.del_mes("dic")
    os_dynamo.cliente.delete_table(TableName="prueba-os-sistema")
    with pytest.raises(Exception):
        costos.del_mes("2026-12")


def test_no_se_mezcla_con_las_otras_filas_de_sistema(os_dynamo):
    os_dynamo.tabla("sistema").put_item(Item={"pk": "CONTADOR", "sk": "invitaciones_envios", "n": 7})
    costos.sumar("coi", "sub-ana", 0.001)
    assert costos.del_mes()["total"]["llamadas"] == 1


# ---------------------------------------------------------------------------
# el enganche en COI (el API completo sobre DynamoDB, modelo y moderación doblados)

class Modelo:
    def __init__(self):
        self.error, self.fin, self.llamadas = None, "stop", 0
        self.veredicto = moderacion.Veredicto(permitido=True)
        self.uso = {"modelo": coi.modelo(), "entrada": 1500, "salida": 700, "cache_leida": 1000}

    async def moderar(self, texto, **kw):
        return self.veredicto

    async def chat(self, system, user, **kw):
        self.llamadas += 1
        if self.error:
            raise self.error
        return ("#CONTEXTO\na\n#OBJETIVO\nb\n#INSTRUCCIONES\nc", {**self.uso, "fin": self.fin})


@pytest.fixture
def api(os_dynamo, monkeypatch, casa_de_prueba):  # noqa: F811
    from fastapi.testclient import TestClient
    from server.app import app
    modelo = Modelo()
    persona = {"u": "u-" + uuid.uuid4().hex[:10]}
    monkeypatch.setenv("OPENAI_API_KEY", "sk-de-mentira")
    monkeypatch.setattr(db, "usuario_actual", lambda: persona["u"])
    monkeypatch.setattr(moderacion, "revisar", modelo.moderar)
    monkeypatch.setattr(llm, "chat_texto", modelo.chat)
    return type("Api", (), {"c": TestClient(app), "modelo": modelo, "persona": persona,
                            "dyn": os_dynamo})()


def _pedir(api):
    return api.c.post("/api/coi", json={"texto": TEXTO})


def test_coi_anota_cada_respuesta_con_su_costo_de_la_tarifa(api):
    assert _pedir(api).status_code == 200
    assert _pedir(api).status_code == 200
    precio = coi.costo_usd(api.modelo.uso)
    assert precio is not None and precio > 0, "el modelo de COI tiene tarifa en pricing.json"
    (m,) = costos.del_mes()["por_miembro"]
    assert m.pop("ultima") is not None
    assert m == {"herramienta": "coi", "usuario": api.persona["u"],
                 "usd": round(precio * 2, 6), "llamadas": 2, "sin_precio": 0}


def test_coi_sin_tarifa_cuenta_la_llamada_sin_dolares(api):
    api.modelo.uso = {**api.modelo.uso, "modelo": "modelo-sin-tarifa"}
    assert _pedir(api).status_code == 200
    assert costos.del_mes()["herramientas"]["coi"] == {"usd": 0.0, "llamadas": 1, "sin_precio": 1,
                                                        "miembros": 1}


def test_coi_una_respuesta_incompleta_no_gasta_uso_pero_si_se_pago(api):
    api.modelo.fin = "length"
    r = _pedir(api)
    assert r.status_code == 502 and db.coi_estado(api.persona["u"])["usos"] == 0
    assert costos.del_mes()["total"]["llamadas"] == 1


@pytest.mark.parametrize("caso", ["modelo_falla", "moderacion_rechaza"])
def test_coi_si_el_modelo_no_respondio_no_se_anota(api, caso):
    if caso == "modelo_falla":
        api.modelo.error = RuntimeError("boom")
    else:
        api.modelo.veredicto = moderacion.Veredicto(permitido=False, motivo="no pasa")
    assert _pedir(api).status_code in (422, 502)
    assert costos.del_mes()["total"]["llamadas"] == 0


def test_coi_cada_persona_en_su_fila(api):
    primera = api.persona["u"]
    _pedir(api)
    api.persona["u"] = "u-otra"
    _pedir(api)
    _pedir(api)
    por_miembro = {m["usuario"]: m["llamadas"] for m in costos.del_mes()["por_miembro"]}
    assert por_miembro == {"u-otra": 2, primera: 1}
    assert costos.del_mes()["total"]["miembros"] == 2


def test_coi_responde_aunque_el_contador_falle(api):
    api.dyn.cliente.delete_table(TableName="prueba-os-sistema")
    r = _pedir(api)
    assert r.status_code == 200 and r.json()["usos"] == 1


def test_coi_responde_aunque_el_contador_reviente(api, monkeypatch):
    def revienta(*_):
        raise RuntimeError("no debía salir de sumar, pero por si acaso")
    monkeypatch.setattr(costos, "sumar", revienta)
    r = _pedir(api)
    assert r.status_code == 200 and r.json()["usos"] == 1


def test_coi_no_espera_a_un_contador_lento(api, monkeypatch, caplog):
    """La respuesta sale al vencer el plazo; la escritura sigue en su hilo. Se mide con el `ms`
    del log de COI: el TestClient, al cerrar su bucle, espera a que terminen los hilos (la
    Lambda no)."""
    monkeypatch.setattr(coi_api, "_PLAZO_ANOTAR_S", 0.2)
    monkeypatch.setattr(costos, "sumar", lambda *_: time.sleep(2))
    caplog.set_level("INFO", logger="coi_api")
    r = _pedir(api)
    assert r.status_code == 200
    (ms,) = re.findall(r"\bms=(\d+)", caplog.text)     # no calentar_ms= ni moderacion_ms=
    assert int(ms) < 1500 and "no se anotó el costo (TimeoutError)" in caplog.text


def test_coi_nada_del_texto_llega_al_contador(api):
    _pedir(api)
    for fila in _filas(api.dyn):
        assert _solo_llaves_y_numeros(fila)
        assert not any(TEXTO in str(v) or "cocina" in str(v) for v in fila.values())


# ---------------------------------------------------------------------------
# tools/costos_os.py: el reporte de consola

def test_el_reporte_da_dolares_y_correos(os_dynamo, monkeypatch, capsys):
    import sys

    from tools import costos_os
    os_dynamo.tabla("miembros").put_item(Item={"pk": "ana@ejemplo.com", "sk": "MIEMBRO",
                                               "sub": "sub-ana"})
    os_dynamo.reloj("2026-12-07 18:00:00+00")
    costos.sumar("coi", "sub-ana", 0.0015)
    costos.sumar("coi", "sub-sin-fila", None)
    monkeypatch.setattr(costos_os, "_POR_OMISION", 1)
    monkeypatch.setattr("tools.aurora_a_dynamo.prefijo_de", lambda _: "prueba-os")
    monkeypatch.setattr(sys, "argv", ["costos_os.py", "--entorno", "dev", "--mes", "2026-12"])
    costos_os.main()
    texto = capsys.readouterr().out
    assert "2026-12 (mes en UTC)" in texto and "prueba-os-sistema" in texto
    assert "$0.0015 dólares" in texto and "centavos" not in texto
    assert "ana@ejemplo.com" in texto and "sub-sin-fila" not in texto   # solo el primero
    assert "--todos" in texto and "1 llamadas sin tarifa" in texto


def test_el_reporte_de_un_mes_vacio(os_dynamo, monkeypatch, capsys):
    import sys

    from tools import costos_os
    monkeypatch.setattr("tools.aurora_a_dynamo.prefijo_de", lambda _: "prueba-os")
    monkeypatch.setattr(sys, "argv", ["costos_os.py", "--entorno", "dev", "--mes", "2026-11"])
    costos_os.main()
    assert "No hay llamadas anotadas en este mes." in capsys.readouterr().out
