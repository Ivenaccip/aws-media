"""E4 · Comunicación del panel: las secuencias (mensajes directos) y las automatizaciones de
StickyHive, en solo lectura (`pipeline/comunicacion.py` y sus rutas en `server/panel_admin_api.py`).

Lo que se fija:
  - la traducción: cómo entra un miembro, las esperas, los mensajes, las ramas de una condición;
  - un correo con imágenes en base64 sale como texto con «[imagen]» y sin el `reply_to`;
  - las automatizaciones van agrupadas por los disparadores que eligió el dueño, en su orden;
  - los errores de StickyHive salen como `{codigo, texto}` y el log no lleva textos de nadie.

Las respuestas de StickyHive copian la FORMA de las reales (10 dic 2026), con textos inventados.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from pipeline import aula_stickyhive as sh
from pipeline import comunicacion as com

U1 = "95017038-3c0b-4605-87de-c279ee462fe7"
U2 = "655b0c7f-c99b-43d7-9b49-b61e9115ac29"
W1 = "879b8277-1350-4b50-933b-9834a2085cc6"
W2 = "8e804bf7-9f30-40ea-8714-2b3a1b10362f"
W3 = "47931177-c31f-40c4-8789-27f88b1286f8"

SECUENCIAS = {"count": 2, "sequences": [
    {"uid": U1, "name": "Primeros pasos", "description": "", "is_enabled": True,
     "auto_enroll_trigger": {"type": "tag_added", "config": {"tag": "Primeros Pasos"}},
     "auto_enroll_conditions": [], "exit_conditions": [], "daily_enrollment_limit": 50,
     "step_count": 4, "active_enrollments": 0, "updated_at": "2026-10-21T20:53:01+00:00"},
    {"uid": U2, "name": "Bienvenida", "description": "Saluda", "is_enabled": False,
     "auto_enroll_trigger": {"type": "member_joined"},
     "auto_enroll_conditions": [{"days": 7, "type": "joined_days_ago"}],
     "exit_conditions": [{"type": "member_replied"}], "daily_enrollment_limit": 30,
     "step_count": 2, "active_enrollments": 3, "updated_at": "2026-11-13T01:53:57+00:00"},
]}

SECUENCIA = {**SECUENCIAS["sequences"][1], "steps": [
    {"uid": "a", "position": 0, "branch_key": "default", "delay_value": 0, "delay_unit": "days",
     "action_type": "delay", "action_config": {"delay_unit": "days", "delay_value": 2}, "is_enabled": True},
    {"uid": "b", "position": 1, "branch_key": "default", "delay_value": 0, "delay_unit": "days",
     "action_type": "send_dm", "action_config": {"message_template": "Hola {{member.first_name}}"},
     "is_enabled": False},
    {"uid": "c", "position": 2, "branch_key": "default", "delay_value": 4, "delay_unit": "days",
     "action_type": "condition", "action_config": {"rules": [{"type": "member_posted", "since_enrollment": True}]},
     "is_enabled": True, "branches": {
         "true": [{"uid": "d", "action_type": "add_tag", "action_config": {"tag_name": "Activo"},
                   "delay_value": 0, "delay_unit": "days", "is_enabled": True}],
         "false": [{"uid": "e", "action_type": "add_tag", "action_config": {"tag_name": "Callado"},
                    "delay_value": 1, "delay_unit": "hours", "is_enabled": True}]}},
], "enrollment_stats": {"active": 3, "paused": 0, "completed": 27, "exited": 1, "cancelled": 0}}

AUTOMATIZACIONES = {"count": 3, "workflows": [
    {"uid": W1, "name": "Rescate", "description": "Si se calla", "is_enabled": True,
     "trigger_type": "member_inactive", "actions_count": 2, "daily_limit": 20,
     "last_run_at": "2026-12-09T22:35:08+00:00"},
    {"uid": W2, "name": "Primer post", "description": "", "is_enabled": False,
     "trigger_type": "member_first_post", "actions_count": 2, "daily_limit": 50, "last_run_at": None},
    {"uid": W3, "name": "Solicitudes", "description": "", "is_enabled": False,
     "trigger_type": "member_requested", "actions_count": 2, "daily_limit": 200, "last_run_at": None},
]}

IMAGEN = '<img src="data:image/png;base64,' + "A" * 50_000 + '">'
AUTOMATIZACION = {**AUTOMATIZACIONES["workflows"][0], "version": 1, "actions_today": 3,
                  "stats": {"total_runs": 17, "successful_runs": 16, "failed_runs": 1, "pending_actions": 0},
                  "config": {"trigger": {"type": "member_inactive", "config": {"inactive_days": 14}},
                             "cooldown_days": 30, "sender_user_id": "u-123",
                             "steps": [
                                 {"step_id": "1", "step_type": "action", "is_enabled": True,
                                  "action_type": "send_dm", "config": {"message_template": "¡Hola!"}},
                                 {"step_id": "2", "step_type": "action", "is_enabled": True,
                                  "action_type": "send_email",
                                  "config": {"subject": "Te extrañamos", "reply_to": "alguien@ejemplo.com",
                                             "body_html": "<p>Hola &amp; adiós</p><p>" + IMAGEN + "</p>"}},
                             ]}}


class Falso:
    def __init__(self, respuestas):
        self.respuestas, self.llamadas = respuestas, []

    def herramienta(self, nombre, args):
        self.llamadas.append((nombre, args))
        r = self.respuestas[nombre]
        if isinstance(r, Exception):
            raise r
        return r


FALSO = {"list_sequences": SECUENCIAS, "get_sequence": SECUENCIA,
         "list_workflows": AUTOMATIZACIONES, "get_workflow": AUTOMATIZACION}


# ===========================================================================
# la traducción

def test_secuencias_prendidas_primero_y_como_entra_cada_una():
    d = com.secuencias(Falso(FALSO))
    assert [s["nombre"] for s in d["secuencias"]] == ["Primeros pasos", "Bienvenida"]
    s1, s2 = d["secuencias"]
    assert s1["entrada"] == "Cuando recibe la etiqueta «Primeros Pasos»."
    assert s1["descripcion"] is None
    assert s2["entrada"] == "Un miembro entra."
    assert s2["condiciones"] == ["Solo si entró hace 7 días."]
    assert s2["salida"] == ["Sale si contesta."]
    assert (s2["pasos_total"], s2["en_curso"], s2["limite_diario"]) == (2, 3, 30)


def test_el_detalle_de_una_secuencia_trae_esperas_mensajes_y_ramas():
    f = Falso(FALSO)
    d = com.secuencia(f, U2)
    assert f.llamadas == [("get_sequence", {"sequence_uid": U2})]
    espera, dm, cond = d["pasos"]
    assert (espera["tipo"], espera["texto"]) == ("espera", "2 días")
    assert (dm["tipo"], dm["texto"], dm["prendido"]) == ("mensaje", "Hola {{member.first_name}}", False)
    assert (cond["tipo"], cond["espera"]) == ("condicion", "4 días")
    assert cond["texto"] == "¿Publicó algo desde que empezó?"
    assert [(r["nombre"], [p["texto"] for p in r["pasos"]]) for r in cond["ramas"]] == [
        ("Si se cumple", ["Activo"]), ("Si no se cumple", ["Callado"])]
    assert cond["ramas"][1]["pasos"][0]["espera"] == "1 hora"
    assert d["inscritos"] == {"en_curso": 3, "pausados": 0, "terminaron": 27, "salieron": 1, "cancelados": 0}


def test_automatizaciones_agrupadas_por_los_disparadores_del_dueno():
    d = com.automatizaciones(Falso(FALSO))
    assert [g["tipo"] for g in d["disparadores"]] == [t for t, _ in com.DISPARADORES]
    por = {g["tipo"]: g for g in d["disparadores"]}
    assert [a["id"] for a in por["member_inactive"]["automatizaciones"]] == [W1]
    assert [a["id"] for a in por["member_first_post"]["automatizaciones"]] == [W2]
    assert por["member_joined"]["automatizaciones"] == []
    # un disparador que no eligió el dueño no sale
    assert all(a["id"] != W3 for g in d["disparadores"] for a in g["automatizaciones"])


def test_el_correo_sale_como_texto_sin_imagenes_ni_reply_to():
    d = com.automatizacion(Falso(FALSO), W1)
    assert d["cuando"] == "Se vuelve inactivo (14 días sin actividad)."
    assert d["pausa_por_miembro"] == "30 días"
    dm, correo = d["pasos"]
    assert (dm["tipo"], dm["texto"]) == ("mensaje", "¡Hola!")
    assert correo["tipo"] == "correo" and correo["asunto"] == "Te extrañamos"
    assert correo["texto"] == "Hola & adiós\n[imagen]"
    import json
    crudo = json.dumps(d, ensure_ascii=False)
    assert "ejemplo.com" not in crudo and "base64" not in crudo and "u-123" not in crudo
    assert d["corridas"] == {"total": 17, "bien": 16, "fallaron": 1, "pendientes": 0}


def test_un_texto_largo_se_corta_y_un_paso_raro_no_truena():
    p = com.paso("send_dm", {"message_template": "x" * (com.TEXTO_MAX + 10)})
    assert len(p["texto"]) == com.TEXTO_MAX + 1 and p["texto"].endswith("…")
    raro = com.paso_de_automatizacion({"action_type": "stripe_create_coupon", "config": None})
    assert (raro["tipo"], raro["nombre"]) == ("otro", "stripe_create_coupon")
    assert com.paso_de_secuencia(None)["tipo"] == "otro"


@pytest.mark.parametrize("accion", ["webhook_custom", "webhook_send", "webhook"])
def test_un_aviso_a_otro_sistema_no_ensena_su_configuracion(accion):
    """Las automatizaciones de bajas de Skool (docs/os-v4/HANDOFF-ADMIN.md) llevan el secreto de
    /api/skool/eventos en su `custom_data`: el panel dice qué hace el paso, nunca qué manda."""
    import json
    cfg = {"event_name": "member_churned", "include_all_data": True, "url": "https://x.example/api",
           "custom_data": '{"secreto": "s3creto-de-prueba", "correo": "{{member.email}}"}',
           "headers": {"Authorization": "Bearer s3creto-de-prueba"}}
    p = com.paso_de_automatizacion({"action_type": accion, "config": cfg})
    assert (p["nombre"], p["texto"], p["asunto"]) == ("Avisa a otro sistema", None, None)
    crudo = json.dumps(p, ensure_ascii=False)
    assert "s3creto" not in crudo and "example" not in crudo and "member.email" not in crudo


def test_sin_clave_no_se_crea_el_cliente(monkeypatch):
    monkeypatch.delenv("STICKYHIVE_API_KEY", raising=False)
    with pytest.raises(com.SinClave):
        com.cliente()


# ===========================================================================
# las rutas

@pytest.fixture
def admin(monkeypatch, os_dynamo):
    from server import auth
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "verificar", lambda t: {"sub": "sub-admin", "cognito:groups": ["admin"]})
    from server.app import app
    c = TestClient(app)
    c.headers["Authorization"] = "Bearer ADMIN"
    return c


def con(monkeypatch, respuestas):
    f = Falso(respuestas)
    monkeypatch.setattr(com, "cliente", lambda: f)
    return f


P = "/api/admin/panel/comunicacion"


def test_las_rutas_devuelven_lo_traducido_sin_cache(admin, monkeypatch):
    con(monkeypatch, FALSO)
    r = admin.get(P + "/mensajes")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert len(r.json()["secuencias"]) == 2
    assert admin.get(P + "/mensajes/" + U2).json()["pasos"][1]["tipo"] == "mensaje"
    assert len(admin.get(P + "/automatizaciones").json()["disparadores"]) == len(com.DISPARADORES)
    assert admin.get(P + "/automatizaciones/" + W1).json()["pasos"][1]["tipo"] == "correo"


def test_un_id_que_no_es_de_stickyhive_es_422_sin_llamarlo(admin, monkeypatch):
    f = con(monkeypatch, FALSO)
    r = admin.get(P + "/mensajes/no-es-un-uid")
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "id_invalido"
    assert f.llamadas == []


@pytest.mark.parametrize("error,codigo,status", [
    (sh.SinAcceso("StickyHive rechazó la clave (401)"), "stickyhive_sin_acceso", 503),
    (sh.ErrorPost("get_sequence: Sequence not found"), "no_existe", 404),
    (sh.ErrorPost("StickyHive respondió 500: Hola {{member.first_name}} secreto"), "stickyhive_no_responde", 503),
    (RuntimeError("cualquier cosa"), "stickyhive_no_responde", 503),
])
def test_los_errores_de_stickyhive_salen_limpios(admin, monkeypatch, caplog, error, codigo, status):
    con(monkeypatch, {**FALSO, "get_sequence": error})
    with caplog.at_level(logging.WARNING):
        r = admin.get(P + "/mensajes/" + U1)
    assert r.status_code == status and r.json()["detail"]["codigo"] == codigo
    assert "secreto" not in r.text and "secreto" not in caplog.text
    assert "member" not in caplog.text


def test_sin_clave_en_el_entorno_503(admin, monkeypatch):
    monkeypatch.delenv("STICKYHIVE_API_KEY", raising=False)
    r = admin.get(P + "/automatizaciones")
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "sin_stickyhive"
