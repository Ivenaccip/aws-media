"""PR C (24 dic 2026): las preguntas de «Pregúntale a la clase» se guardan SIN NOMBRE 30 días para
mejorar las clases (pipeline/dynamo/preguntas_clase.py), con interruptor por entorno (dev sí, prod
no), y el admin las lee en GET /api/admin/preguntas (server/preguntas_admin_api.py)."""
from __future__ import annotations

import logging
from datetime import date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import aula_respuesta, db, moderacion
from pipeline.dynamo import preguntas_clase as guardadas
from server import auth, os_pregunta_api, preguntas_admin_api
from test_os_pregunta import FAMILIAS, LECCIONES
from test_os_pregunta_ia import GENERAL, ia, pedir, salida  # noqa: F401 — `ia` es la fixture

PREGUNTA = "¿Cómo le doy contexto a Claude?"


def filas(os_dynamo) -> list[dict]:
    r = os_dynamo.tabla("sistema").query(
        KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": guardadas.PK})
    return r["Items"]


# ---------------------------------------------------------------------------
# tapar lo que identifica

@pytest.mark.parametrize("crudo, limpio", [
    ("Escríbeme a ana.perez+ia@gmail.com y te paso más", "Escríbeme a [correo] y te paso más"),
    ("Mi WhatsApp es 55 1234 5678, ¿cómo conecto el bot?", "Mi WhatsApp es [teléfono], ¿cómo conecto el bot?"),
    ("Llama al +52 (55) 1234-5678 o al 5512345678", "Llama al [teléfono] o al [teléfono]"),
    ("Mira https://mi-negocio.com/precios?x=1 y dime", "Mira [liga] y dime"),
    ("Mi página es www.pasteles.mx", "Mi página es [liga]"),
    ("Mi tienda es pasteles-ana.com.mx/menu, ¿la mejoro?", "Mi tienda es [liga], ¿la mejoro?"),
    ("¿Cobro 5 000 pesos en 2026 por 3 pasos?", "¿Cobro 5 000 pesos en 2026 por 3 pasos?"),
    ("¿Claude 3.5 o GPT-6? ¿Y el plan de 20 dólares?", "¿Claude 3.5 o GPT-6? ¿Y el plan de 20 dólares?"),
    ("La clase del 2026-12-20 y la del 20/12/2026, ¿cuál veo?",
     "La clase del 2026-12-20 y la del 20/12/2026, ¿cuál veo?"),
    ("Entra a (https://x.example/a). ¿Sirve?", "Entra a ([liga]). ¿Sirve?"),
])
def test_tapar_correos_telefonos_y_ligas(crudo, limpio):
    assert guardadas.tapar(crudo) == limpio


# ---------------------------------------------------------------------------
# guardar: sin nadie y sin hora

def test_guardar_sin_nombre_ni_hora(os_dynamo):
    os_dynamo.reloj("2026-12-24 17:43:12+00")                   # 11:43 en México
    guardadas.guardar("Mi correo es ana@x.com, ¿cómo le doy contexto?", "alta",
                      ["cl-02", "mk-01", "cl-02"])
    [f] = filas(os_dynamo)
    assert set(f) == {"pk", "sk", "texto", "dia", "cobertura", "clases", "caduca"}
    assert f["texto"] == "Mi correo es [correo], ¿cómo le doy contexto?"
    assert (f["dia"], f["cobertura"], f["clases"]) == ("2026-12-24", "alta", ["cl-02", "mk-01"])
    assert guardadas._SK.match(f["sk"]) and f["sk"].startswith("2026-12-24#")
    # la caducidad sale del día (medianoche de México), no del instante: no dice la hora
    assert int(f["caduca"]) == int(datetime.fromisoformat("2027-01-23T00:00:00-06:00").timestamp())
    assert "u1" not in str(f)


def test_dos_preguntas_del_mismo_dia_no_dicen_cual_fue_primero(os_dynamo):
    os_dynamo.reloj("2026-12-24 15:00:00+00")
    for i in range(6):
        guardadas.guardar(f"Pregunta {i}", "alta", [])
    sks = [f["sk"] for f in filas(os_dynamo)]
    assert len(set(sks)) == 6 and all(s.startswith("2026-12-24#") for s in sks)


def test_guardar_no_acepta_otra_cobertura(os_dynamo):
    with pytest.raises(ValueError):
        guardadas.guardar("hola", "fuera_de_tema", [])
    assert filas(os_dynamo) == []


def test_la_caducidad_vive_en_una_sola_constante(os_dynamo, monkeypatch):
    assert guardadas.DIAS == 30
    monkeypatch.setattr(guardadas, "DIAS", 7)
    assert guardadas.caduca(date(2026, 12, 24)) == int(
        datetime.fromisoformat("2026-12-31T00:00:00-06:00").timestamp())
    assert guardadas.primer_dia(date(2026, 12, 24)) == date(2026, 12, 18)


# ---------------------------------------------------------------------------
# listar: lo vencido no se ve aunque el TTL no lo haya borrado

def sembrar(os_dynamo, dias_y_coberturas):
    for dia, cobertura, clases in dias_y_coberturas:
        os_dynamo.reloj(f"{dia} 18:00:00+00")
        guardadas.guardar(f"Pregunta del {dia} ({cobertura})", cobertura, clases)


def test_listar_descarta_lo_de_mas_de_30_dias(os_dynamo):
    sembrar(os_dynamo, [("2026-11-24", "alta", ["cl-02"]),        # 31 días antes: vencida
                        ("2026-11-25", "parcial", ["cl-02"]),     # el día 30: todavía se ve
                        ("2026-12-24", "ninguna", [])])
    os_dynamo.reloj("2026-12-24 20:00:00+00")
    r = guardadas.listar()
    assert [p["dia"] for p in r["preguntas"]] == ["2026-12-24", "2026-11-25"]
    assert r["total"] == 2 and r["por_cobertura"] == {"alta": 0, "parcial": 1, "ninguna": 1}
    assert len(filas(os_dynamo)) == 3                             # sigue en la tabla


def test_listar_filtra_y_cuenta(os_dynamo):
    sembrar(os_dynamo, [("2026-12-20", "alta", ["cl-02", "mk-01"]), ("2026-12-21", "alta", ["cl-02"]),
                        ("2026-12-22", "parcial", ["mk-01"]), ("2026-12-23", "ninguna", [])])
    os_dynamo.reloj("2026-12-24 20:00:00+00")
    r = guardadas.listar("alta")
    assert r["por_cobertura"] == {"alta": 2, "parcial": 1, "ninguna": 1}       # sin el filtro
    assert r["total"] == 2 and r["por_clase"] == [("cl-02", 2), ("mk-01", 1)]  # con el filtro
    assert [p["dia"] for p in r["preguntas"]] == ["2026-12-21", "2026-12-20"]
    assert r["preguntas"][1] == {"texto": "Pregunta del 2026-12-20 (alta)", "dia": "2026-12-20",
                                 "cobertura": "alta", "clases": ["cl-02", "mk-01"]}
    assert r["siguiente"] is None
    with pytest.raises(ValueError):
        guardadas.listar("mucha")


def test_listar_pagina_con_cursor(os_dynamo):
    sembrar(os_dynamo, [(f"2026-12-{d:02d}", "alta", []) for d in range(1, 13)])
    os_dynamo.reloj("2026-12-24 20:00:00+00")
    vistos, desde, paginas = [], None, 0
    while True:
        r = guardadas.listar(desde=desde, por_pagina=5)
        vistos += [p["dia"] for p in r["preguntas"]]
        paginas += 1
        assert r["total"] == 12
        if r["siguiente"] is None:
            break
        desde = r["siguiente"]
    assert paginas == 3 and vistos == [f"2026-12-{d:02d}" for d in range(12, 0, -1)]


@pytest.mark.parametrize("cursor", ["basura", "!!", guardadas._cursor("PREGUNTA_CLASE"),
                                    guardadas._cursor("2026-12-01#zz")])
def test_un_cursor_que_no_es_nuestro_no_pasa(os_dynamo, cursor):
    with pytest.raises(guardadas.CursorInvalido):
        guardadas.listar(desde=cursor)


# ---------------------------------------------------------------------------
# el API de la pregunta: qué se guarda y qué no

@pytest.fixture
def guarda(ia, monkeypatch):
    monkeypatch.setenv("AULA_GUARDA_PREGUNTAS", "1")
    return ia


def test_con_el_interruptor_se_guarda_lo_que_gasto_uso(guarda):
    guarda.dyn.reloj("2026-12-24 18:00:00+00")
    r = pedir(guarda, "Soy ana@x.com, ¿cómo le doy contexto a Claude?")
    c = r.json()
    assert r.status_code == 200 and c["guarda"] is True and c["usos"] == 1
    [f] = filas(guarda.dyn)
    assert (f["texto"], f["dia"]) == ("Soy [correo], ¿cómo le doy contexto a Claude?", "2026-12-24")
    assert (f["cobertura"], f["clases"]) == ("alta", ["cl-02", "mk-01"])
    assert "Dile quién eres" not in str(f) and "u1" not in str(f)     # ni la respuesta ni quién
    assert guarda.cliente.get("/api/os/pregunta/estado").json()["guarda"] is True


def test_ninguna_tambien_se_guarda(guarda):
    guarda.salida = salida("ninguna", [{"texto": GENERAL, "citas": []}])
    assert pedir(guarda).json()["cobertura"] == "ninguna"
    [f] = filas(guarda.dyn)
    assert (f["cobertura"], f["clases"]) == ("ninguna", [])


@pytest.mark.parametrize("caso", ["fuera_de_tema", "rechazada", "falla_el_modelo", "tope"])
def test_no_se_guarda_lo_que_no_gasto_uso(guarda, monkeypatch, caso):
    if caso == "fuera_de_tema":
        guarda.salida = salida(fuera_de_tema=True)
    elif caso == "rechazada":
        guarda.veredicto = moderacion.Veredicto(permitido=False, motivo="No pasa")
    elif caso == "falla_el_modelo":
        guarda.error = RuntimeError("caído")
    else:
        from pipeline.dynamo import pregunta as estado_dynamo
        monkeypatch.setattr(estado_dynamo, "pregunta_sumar", lambda u, t: None)
    pedir(guarda)
    assert filas(guarda.dyn) == []


def test_si_no_se_puede_guardar_la_respuesta_sale_igual(guarda, monkeypatch, caplog):
    def roto(*a):
        raise RuntimeError("DynamoDB no responde: ¿Cómo le doy contexto a Claude?")
    monkeypatch.setattr(guardadas, "guardar", roto)
    with caplog.at_level(logging.DEBUG):
        r = pedir(guarda)
    assert r.status_code == 200 and r.json()["guarda"] is True and r.json()["usos"] == 1
    texto = "\n".join(x.getMessage() for x in caplog.records)
    assert "no se guardó la pregunta (RuntimeError)" in texto and "contexto" not in texto
    assert "guardada=0" in texto


def test_el_log_no_lleva_el_texto_de_lo_guardado(guarda, caplog):
    # INFO, el nivel de la app (server/app.py): el DEBUG de botocore sí trae los parámetros de la
    # escritura, por eso la app nunca baja de INFO
    with caplog.at_level(logging.INFO):
        pedir(guarda, "¿Cómo le explico a Claude mi negocio de pasteles veganos?")
    texto = "\n".join(x.getMessage() for x in caplog.records)
    assert "pasteles" not in texto and "guardada=1" in texto


@pytest.mark.parametrize("valor", [None, "0", "", "true"])
def test_con_el_interruptor_apagado_no_se_guarda_nada(ia, monkeypatch, valor):
    if valor is None:
        monkeypatch.delenv("AULA_GUARDA_PREGUNTAS", raising=False)
    else:
        monkeypatch.setenv("AULA_GUARDA_PREGUNTAS", valor)
    c = pedir(ia).json()
    assert c["guarda"] is False and filas(ia.dyn) == []
    assert ia.cliente.get("/api/os/pregunta/estado").json()["guarda"] is False


def test_sin_la_respuesta_redactada_no_se_guarda_y_todo_es_como_hoy(ia, monkeypatch):
    monkeypatch.setenv("AULA_GUARDA_PREGUNTAS", "1")
    monkeypatch.delenv("AULA_PREGUNTA_IA")
    monkeypatch.setenv("AULA_UMBRALES", "0.3,0.7")
    c = pedir(ia).json()
    assert "guarda" not in c and filas(ia.dyn) == []
    assert "guarda" not in ia.cliente.get("/api/os/pregunta/estado").json()


# ---------------------------------------------------------------------------
# GET /api/admin/preguntas

@pytest.fixture
def admin(os_dynamo, monkeypatch):
    es_admin = {"si": True}
    monkeypatch.setattr(auth, "es_admin", lambda: es_admin["si"])
    monkeypatch.setattr(db, "os_backend", lambda: "dynamo")
    os_pregunta_api._olvidar_catalogo()
    monkeypatch.setattr(os_pregunta_api, "_catalogo", lambda: (LECCIONES, FAMILIAS))
    app = FastAPI()
    app.include_router(preguntas_admin_api.router)
    c = TestClient(app)
    c.es_admin, c.dyn = es_admin, os_dynamo
    return c


def test_admin_ve_las_preguntas_con_titulos(admin):
    sembrar(admin.dyn, [("2026-12-23", "alta", ["cl-02", "borrada"]), ("2026-12-24", "ninguna", [])])
    admin.dyn.reloj("2026-12-24 20:00:00+00")
    r = admin.get("/api/admin/preguntas")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    c = r.json()
    assert set(c) == {"total", "por_cobertura", "por_clase", "preguntas", "siguiente"}
    assert c["total"] == 2 and c["por_cobertura"] == {"alta": 1, "parcial": 0, "ninguna": 1}
    assert c["por_clase"] == [{"leccion_id": "borrada", "titulo": "borrada", "veces": 1},
                              {"leccion_id": "cl-02", "titulo": "Darle contexto", "veces": 1}]
    assert c["preguntas"][0] == {"texto": "Pregunta del 2026-12-24 (ninguna)", "dia": "2026-12-24",
                                 "cobertura": "ninguna", "clases": []}
    assert c["preguntas"][1]["clases"] == [{"leccion_id": "cl-02", "titulo": "Darle contexto"},
                                           {"leccion_id": "borrada", "titulo": "borrada"}]
    assert c["siguiente"] is None


def test_admin_filtra_y_pagina(admin, monkeypatch):
    monkeypatch.setattr(guardadas, "POR_PAGINA", 2)
    sembrar(admin.dyn, [(f"2026-12-{d:02d}", "parcial", ["cl-02"]) for d in range(10, 15)]
            + [("2026-12-15", "alta", [])])
    admin.dyn.reloj("2026-12-24 20:00:00+00")
    c = admin.get("/api/admin/preguntas?cobertura=parcial").json()
    assert c["total"] == 5 and [p["dia"] for p in c["preguntas"]] == ["2026-12-14", "2026-12-13"]
    assert c["por_clase"] == [{"leccion_id": "cl-02", "titulo": "Darle contexto", "veces": 5}]
    c2 = admin.get(f"/api/admin/preguntas?cobertura=parcial&desde={c['siguiente']}").json()
    assert [p["dia"] for p in c2["preguntas"]] == ["2026-12-12", "2026-12-11"]


@pytest.mark.parametrize("consulta, codigo", [("cobertura=mucha", "cobertura_invalida"),
                                              ("desde=basura", "desde_invalido")])
def test_admin_parametros_invalidos(admin, consulta, codigo):
    r = admin.get(f"/api/admin/preguntas?{consulta}")
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == codigo


def test_quien_no_es_admin_no_las_ve(admin):
    admin.es_admin["si"] = False
    r = admin.get("/api/admin/preguntas")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "no_admin"


def test_admin_sin_dynamo(admin, monkeypatch):
    monkeypatch.setattr(db, "os_backend", lambda: "postgres")
    assert admin.get("/api/admin/preguntas").json()["detail"]["codigo"] == "no_nube"


def test_la_ruta_vive_en_la_app_con_la_puerta(os_dynamo, monkeypatch):
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "verificar",
                        lambda t: {"sub": "sub-" + t, "cognito:groups": ["admin"] if t == "ADMIN" else []})
    from server.app import app
    c = TestClient(app)
    assert c.get("/api/admin/preguntas").status_code == 401
    assert c.get("/api/admin/preguntas", headers={"Authorization": "Bearer ana"}).status_code == 403


# ---------------------------------------------------------------------------
# el interruptor por entorno

def test_se_guarda_en_dev_y_prod_y_solo_con_la_respuesta_redactada():
    import dataclasses
    from infra.entornos import DEV, PROD
    assert DEV.guarda_preguntas is True and PROD.guarda_preguntas is True
    with pytest.raises(ValueError, match="guarda_preguntas"):
        dataclasses.replace(PROD, pregunta_ia=False)


@pytest.mark.parametrize("ruta", ["static/privacidad.html", "server/sin_automatiza/privacidad.html"])
def test_el_aviso_dice_lo_que_se_guarda(ruta):
    """Prod guarda las preguntas: las dos copias del aviso lo dicen, con el plazo del código."""
    from pathlib import Path
    texto = (Path(__file__).resolve().parents[1] / ruta).read_text(encoding="utf-8")
    assert "guardamos tu pregunta sin tu nombre" in texto
    assert f"<dt>Tus preguntas a la clase</dt><dd>{guardadas.DIAS} días;" in texto
    assert "para escribir la respuesta con los pedazos de las clases" in texto


def test_el_interruptor_no_viaja_a_ssm():
    from tools import ssm_env
    assert "AULA_GUARDA_PREGUNTAS" not in ssm_env.CLAVES


def test_guardar_usa_la_tabla_con_ttl():
    from pipeline.dynamo import tablas
    assert tablas.TABLAS["sistema"]["ttl"] == "caduca"
