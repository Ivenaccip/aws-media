"""Bajas de Skool (plan de bajas, 16 dic 2026): StickyHive avisa, la plataforma anota, el admin decide.

  - `pipeline/dynamo/skool_eventos.py` anota en la fila del miembro: un aviso repetido o atrasado no
    cambia nada, no crea miembros y no pisa lo del export (ni el export pisa lo anotado).
  - `es_baja` decide quién va en «Bajas por revisar»: tiene cuenta, no está suspendida y salió de
    Skool (StickyHive lo dijo o el export vigente ya no la trae) sin regresar después.
  - `POST /api/skool/eventos` (`server/skool_eventos_api.py`) es pública para Cognito pero pide el
    secreto compartido, en el encabezado o en el JSON. Solo anota. Ni correos en el log.
  - `POST /api/admin/miembros/suspender|reactivar` (`server/miembros_admin_api.py`) es solo del grupo
    `admin`, por el router. Va a Cognito (aquí, el falso de moto) y luego lo anota. Nadie se
    suspende a sí mismo.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from pipeline import db
from pipeline.dynamo import panel
from pipeline.dynamo import skool_eventos as sk
from server import auth, miembros_admin_api, skool_eventos_api

UTC = timezone.utc
SECRETO = "secreto-de-prueba-0123456789"
RUTA = "/api/skool/eventos"
V1, V2 = "2026-11-20T10:00:00+00:00", "2026-12-05T10:00:00+00:00"


def t(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


@pytest.fixture
def dyn(os_dynamo):
    os_dynamo.reloj("2026-12-16 18:00:00+00")
    return os_dynamo


def _fila(correo, **kw):
    fila = {"correo": correo, "nombre": correo.split("@")[0].title(), "plan": "anual",
            "categoria": "anual", "precio": "$197", "ingreso": "2026-10-01T00:00:00+00:00",
            "estado": "ok"}
    fila.update(kw)
    return fila


def _miembro(dyn, correo, sub=None):
    db.invitaciones_guardar_miembros([_fila(correo)], V2)
    if sub:
        dyn.tabla("miembros").update_item(
            Key={"pk": correo, "sk": "MIEMBRO"}, UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "sub"}, ExpressionAttributeValues={":s": sub})


def _leer(dyn, correo):
    return dyn.tabla("miembros").get_item(Key={"pk": correo, "sk": "MIEMBRO"},
                                          ConsistentRead=True).get("Item")


# ===========================================================================
# anotar

def test_anotar_guarda_el_instante_y_lo_repetido_o_atrasado_no_cambia_nada(dyn):
    _miembro(dyn, "ana@x.com")
    assert sk.anotar("ana@x.com", "member_churned", t("2026-12-10T10:00:00")) == sk.ANOTADO
    assert _leer(dyn, "ana@x.com")["skool_se_fue"] == "2026-12-10 10:00:00.000000"
    assert sk.anotar("ana@x.com", "member_churned", t("2026-12-10T10:00:00")) == sk.REPETIDO
    assert sk.anotar("ana@x.com", "member_churned", t("2026-12-01T10:00:00")) == sk.REPETIDO
    assert _leer(dyn, "ana@x.com")["skool_se_fue"] == "2026-12-10 10:00:00.000000", "el viejo no pisa"
    assert sk.anotar("ANA@x.com ", "member_churned", t("2026-12-12T10:00:00")) == sk.ANOTADO
    assert _leer(dyn, "ana@x.com")["skool_se_fue"] == "2026-12-12 10:00:00.000000"


def test_cada_evento_tiene_su_campo(dyn):
    _miembro(dyn, "ana@x.com")
    cuando = t("2026-12-10T10:00:00")
    sk.anotar("ana@x.com", "member_cancelling", cuando, acceso_termina=t("2027-01-10T00:00:00"),
              skool_id="x" * 100)
    sk.anotar("ana@x.com", "member_renewed", cuando)
    sk.anotar("ana@x.com", "member_card_declined", cuando)
    f = _leer(dyn, "ana@x.com")
    assert {k: f.get(k) for k in ("skool_cancela", "skool_acceso_termina", "skool_regreso",
                                  "skool_tarjeta", "skool_se_fue")} == {
        "skool_cancela": "2026-12-10 10:00:00.000000",
        "skool_acceso_termina": "2027-01-10 00:00:00.000000",
        "skool_regreso": "2026-12-10 10:00:00.000000",
        "skool_tarjeta": "2026-12-10 10:00:00.000000", "skool_se_fue": None}
    assert f["skool_id"] == "x" * sk.LARGO_ID
    with pytest.raises(ValueError):
        sk.anotar("ana@x.com", "member_reactivated", cuando)


def test_sin_fila_no_inventa_al_miembro(dyn):
    assert sk.anotar("nadie@x.com", "member_churned", t("2026-12-10T10:00:00")) == sk.SIN_MIEMBRO
    assert _leer(dyn, "nadie@x.com") is None
    assert sk.suspender("nadie@x.com") is False and sk.reactivar("nadie@x.com") is False
    assert _leer(dyn, "nadie@x.com") is None


def test_la_carga_del_export_y_los_avisos_conviven(dyn):
    _miembro(dyn, "ana@x.com")
    sk.anotar("ana@x.com", "member_churned", t("2026-12-10T10:00:00"))
    sk.suspender("ana@x.com")
    db.invitaciones_guardar_miembros([_fila("ana@x.com", nombre="Ana Nueva")], V2)
    f = _leer(dyn, "ana@x.com")
    assert (f["nombre"], f["skool_se_fue"], f["suspendido_en"]) == (
        "Ana Nueva", "2026-12-10 10:00:00.000000", "2026-12-16 18:00:00.000000")


def test_suspender_y_reactivar_dejan_su_marca(dyn):
    _miembro(dyn, "ana@x.com")
    assert sk.suspender("ana@x.com") is True
    assert _leer(dyn, "ana@x.com")["suspendido_en"] == "2026-12-16 18:00:00.000000"
    dyn.reloj("2026-12-17 09:00:00+00")
    assert sk.reactivar("ana@x.com") is True
    f = _leer(dyn, "ana@x.com")
    assert "suspendido_en" not in f and f["reactivado_en"] == "2026-12-17 09:00:00.000000"


# ===========================================================================
# el alta (member_joined): crea la fila o la completa; lo del CSV gana

def test_el_alta_crea_la_fila_con_el_formato_de_la_carga(dyn):
    assert sk.alta(" Ana@X.com", t("2026-12-16T17:55:00"), nombre="  Ana   Pérez ",
                   skool_id="u1") == sk.NUEVO
    f = _leer(dyn, "ana@x.com")
    assert {k: v for k, v in f.items()} == {
        "pk": "ana@x.com", "sk": "MIEMBRO", "correo": "ana@x.com", "nombre": "Ana Pérez",
        "estado": "ok", "visto_en": "2026-12-16 18:00:00.000000",
        "creado": "2026-12-16 18:00:00.000000", "ingreso": "2026-12-16 17:55:00.000000",
        "skool_entro": "2026-12-16 17:55:00.000000", "skool_id": "u1"}
    assert "sub" not in f and "plan" not in f, "sin cuenta ni plan: el CSV llena el plan"


def test_un_alta_repetida_no_cambia_nada(dyn):
    sk.alta("ana@x.com", t("2026-12-16T17:55:00"), nombre="Ana")
    antes = _leer(dyn, "ana@x.com")
    dyn.reloj("2026-12-16 18:10:00+00")
    assert sk.alta("ana@x.com", t("2026-12-16T18:06:00"), nombre="Otra") == sk.REPETIDO
    assert _leer(dyn, "ana@x.com") == antes


def test_lo_del_csv_gana_y_el_csv_llena_el_plan_despues(dyn):
    db.invitaciones_guardar_miembros([_fila("ana@x.com", nombre="Ana del CSV", estado="excluido",
                                            ingreso="2026-10-01T00:00:00+00:00")], V1)
    assert sk.alta("ana@x.com", t("2026-12-16T17:55:00"), nombre="Ana de Skool") == sk.ANOTADO
    f = _leer(dyn, "ana@x.com")
    assert (f["nombre"], f["estado"], f["ingreso"], f["plan"]) == (
        "Ana del CSV", "excluido", "2026-10-01 00:00:00.000000", "anual")
    assert f["visto_en"] == "2026-12-16 18:00:00.000000", "entra al export vigente"
    # un alta nueva y luego la carga: el plan llega con el CSV y la entrada se queda
    sk.alta("beto@x.com", t("2026-12-16T17:55:00"), nombre="Beto")
    db.invitaciones_guardar_miembros([_fila("beto@x.com", plan="mensual", categoria="mensual",
                                            ingreso="2026-12-16T00:00:00+00:00")], V2)
    b = _leer(dyn, "beto@x.com")
    assert (b["plan"], b["ingreso"], b["skool_entro"]) == (
        "mensual", "2026-12-16 00:00:00.000000", "2026-12-16 17:55:00.000000")


def test_el_alta_no_toca_la_cuenta(dyn):
    dyn.tabla("miembros").put_item(Item={"pk": "ana@x.com", "sk": "MIEMBRO", "correo": "ana@x.com",
                                         "sub": "sub-ana"})
    assert sk.alta("ana@x.com", t("2026-12-16T17:55:00")) == sk.ANOTADO
    assert _leer(dyn, "ana@x.com")["sub"] == "sub-ana"


def test_un_correo_sospechoso_entra_por_revisar(dyn):
    sk.alta("ana@gmial.com", t("2026-12-16T17:55:00"), estado="revisar")
    assert _leer(dyn, "ana@gmial.com")["estado"] == "revisar"
    with pytest.raises(ValueError):
        sk.alta("ana@x.com", t("2026-12-16T17:55:00"), estado="vip")


def test_quien_se_fue_y_vuelve_a_entrar_deja_de_ser_baja(dyn):
    _miembro(dyn, "ana@x.com", "sub-ana")
    sk.alta("ana@x.com", t("2026-11-01T10:00:00"))
    sk.anotar("ana@x.com", "member_churned", t("2026-12-01T10:00:00"))
    assert panel.miembros()["resumen"]["bajas"] == 1
    # un alta vieja que llega tarde no la regresa
    assert sk.alta("ana@x.com", t("2026-11-20T10:00:00")) == sk.REPETIDO
    assert panel.miembros()["resumen"]["bajas"] == 1
    assert sk.alta("ana@x.com", t("2026-12-15T10:00:00")) == sk.ANOTADO
    assert panel.miembros()["resumen"]["bajas"] == 0


def test_el_alta_entra_al_export_vigente_del_invitador(dyn):
    db.invitaciones_guardar_miembros([_fila("viejo@x.com")], V2)
    sk.alta("nueva@x.com", t("2026-12-16T17:55:00"), nombre="Nueva")
    vigentes = {f["correo"]: f for f in db.invitaciones_miembros_vigentes()}
    assert set(vigentes) == {"viejo@x.com", "nueva@x.com"}
    m = {x["correo"]: x for x in panel.miembros()["miembros"]}["nueva@x.com"]
    assert (m["en_export"], m["plan"], m["skool"]["entro"]) == (
        True, None, "2026-12-16 17:55:00.000000")


# ===========================================================================
# es_baja y el panel

VIG = "2026-12-05 10:00:00.000000"


@pytest.mark.parametrize("fila,vigente,en_export,esperado", [
    ({}, VIG, True, False),                                                   # sin nada
    ({"skool_se_fue": "2026-12-10 10:00:00"}, VIG, True, False),              # sin cuenta
    ({"sub": "s", "skool_se_fue": "2026-12-10 10:00:00"}, VIG, True, True),   # se fue
    ({"sub": "s", "skool_se_fue": "2026-12-10 10:00:00",
      "skool_regreso": "2026-12-11 10:00:00"}, VIG, True, False),             # y regresó
    ({"sub": "s", "skool_se_fue": "2026-12-10 10:00:00",
      "skool_regreso": "2026-12-01 10:00:00"}, VIG, True, True),              # regresó antes
    ({"sub": "s", "skool_se_fue": "2026-12-10 10:00:00",
      "suspendido_en": "2026-12-12 10:00:00"}, VIG, True, False),             # ya suspendida
    ({"sub": "s", "skool_cancela": "2026-12-10 10:00:00"}, VIG, True, False),  # aún tiene acceso
    ({"sub": "s", "skool_tarjeta": "2026-12-10 10:00:00"}, VIG, True, False),  # solo la tarjeta
    ({"sub": "s", "visto_en": "2026-11-20 10:00:00.000000"}, VIG, False, True),  # el export ya no la trae
    ({"sub": "s", "visto_en": "2026-11-20 10:00:00.000000",
      "skool_regreso": "2026-12-06 10:00:00"}, VIG, False, False),            # y StickyHive dice que volvió
    ({"sub": "s"}, VIG, False, False),                                        # cuenta sin export (tester)
    ({"sub": "s", "visto_en": "2026-11-20 10:00:00.000000"}, None, False, False),  # sin cargas
])
def test_es_baja(fila, vigente, en_export, esperado):
    assert sk.es_baja(fila, vigente, en_export) is esperado


def test_el_panel_cuenta_las_bajas_y_trae_lo_de_skool(dyn):
    _miembro(dyn, "ana@x.com", "sub-ana")         # se fue según StickyHive
    _miembro(dyn, "beto@x.com", "sub-beto")       # se fue y la suspendieron
    _miembro(dyn, "caro@x.com", "sub-caro")       # cancela, aún tiene acceso
    _miembro(dyn, "dani@x.com")                   # se fue, pero nunca tuvo cuenta
    for correo in ("ana@x.com", "beto@x.com", "dani@x.com"):
        sk.anotar(correo, "member_churned", t("2026-12-10T10:00:00"))
    sk.suspender("beto@x.com")
    sk.anotar("caro@x.com", "member_cancelling", t("2026-12-10T10:00:00"),
              acceso_termina=t("2027-01-10T00:00:00"))
    d = panel.miembros()
    por = {m["correo"]: m for m in d["miembros"]}
    assert {c for c, m in por.items() if m["baja"]} == {"ana@x.com"}
    assert d["resumen"]["bajas"] == 1
    assert por["ana@x.com"]["skool"]["se_fue"] == "2026-12-10 10:00:00.000000"
    assert por["beto@x.com"]["suspendido_en"] == "2026-12-16 18:00:00.000000"
    assert por["caro@x.com"]["skool"] == {
        "entro": None, "se_fue": None, "cancela": "2026-12-10 10:00:00.000000",
        "acceso_termina": "2027-01-10 00:00:00.000000", "regreso": None, "tarjeta": None}
    assert "skool_id" not in por["ana@x.com"]


# ===========================================================================
# POST /api/skool/eventos

@pytest.fixture
def api(dyn, monkeypatch):
    """La app con Cognito activo (la ruta es pública para él) y el secreto puesto."""
    monkeypatch.setenv(skool_eventos_api.VAR_SECRETO, SECRETO)
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")

    def verificar(token):
        raise ValueError("la ruta de StickyHive no debe pedir token de Cognito")
    monkeypatch.setattr(auth, "verificar", verificar)
    from server.app import app
    return TestClient(app)


def _aviso(**kw):
    cuerpo = {"secreto": SECRETO, "evento": "member_churned", "correo": "ana@x.com",
              "cuando": "2026-12-10T10:00:00.000Z", "skool_id": "abc123"}
    cuerpo.update(kw)
    return {k: v for k, v in cuerpo.items() if v is not None}


def test_el_aviso_propio_se_anota(dyn, api):
    _miembro(dyn, "ana@x.com")
    r = api.post(RUTA, json=_aviso())
    assert r.status_code == 200 and r.json() == {"resultado": "anotado"}
    assert r.headers["cache-control"] == "no-store"
    f = _leer(dyn, "ana@x.com")
    assert (f["skool_se_fue"], f["skool_id"]) == ("2026-12-10 10:00:00.000000", "abc123")
    assert api.post(RUTA, json=_aviso()).json() == {"resultado": "repetido"}
    assert api.post(RUTA, json=_aviso(correo="nadie@x.com")).json() == {"resultado": "sin_miembro"}


def test_el_secreto_puede_ir_en_el_encabezado(dyn, api):
    _miembro(dyn, "ana@x.com")
    r = api.post(RUTA, json=_aviso(secreto=None), headers={"Authorization": "Bearer " + SECRETO})
    assert r.status_code == 200 and r.json() == {"resultado": "anotado"}


def test_acepta_el_formato_de_stickyhive_anidado(dyn, api):
    _miembro(dyn, "ana@x.com")
    cuerpo = {"event_name": "member.cancelling",
              "data": {"secreto": SECRETO,
                       "member": {"email": "Ana@X.com", "access_ends_at": "2027-01-10T00:00:00Z"}}}
    r = api.post(RUTA, json=cuerpo)
    assert r.status_code == 200 and r.json() == {"resultado": "anotado"}
    f = _leer(dyn, "ana@x.com")
    assert (f["skool_cancela"], f["skool_acceso_termina"]) == (
        "2026-12-16 18:00:00.000000", "2027-01-10 00:00:00.000000"), "sin fecha propia: la de llegada"


@pytest.mark.parametrize("cuando", ["{{member.churned_at}}", "", "2030-01-01T00:00:00Z"])
def test_una_fecha_ilegible_o_del_futuro_vale_la_hora_de_llegada(dyn, api, cuando):
    _miembro(dyn, "ana@x.com")
    assert api.post(RUTA, json=_aviso(cuando=cuando)).status_code == 200
    assert _leer(dyn, "ana@x.com")["skool_se_fue"] == "2026-12-16 18:00:00.000000"


@pytest.mark.parametrize("secreto,cabecera", [
    (None, None), ("otro", None), ("", None), (None, "Bearer otro"), (None, "Basic " + SECRETO)])
def test_sin_el_secreto_correcto_es_401(dyn, api, caplog, secreto, cabecera):
    _miembro(dyn, "ana@x.com")
    cuerpo = _aviso(secreto=secreto)
    if secreto is None:
        cuerpo.pop("secreto", None)
    with caplog.at_level(logging.INFO):
        r = api.post(RUTA, json=cuerpo, headers={"Authorization": cabecera} if cabecera else {})
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "no_autorizado"
    assert "skool_se_fue" not in _leer(dyn, "ana@x.com")
    assert "ana@x.com" not in caplog.text and SECRETO not in caplog.text


@pytest.mark.parametrize("cuerpo,codigo,status", [
    (b"no es json", "cuerpo_invalido", 400),
    (b"[1, 2]", "cuerpo_invalido", 400),
    (b"", "cuerpo_invalido", 400),
    (b'{"x": "' + b"a" * 20_000 + b'"}', "cuerpo_invalido", 400),
])
def test_un_cuerpo_que_no_es_un_objeto_es_400(api, cuerpo, codigo, status):
    r = api.post(RUTA, content=cuerpo, headers={"Content-Type": "application/json"})
    assert r.status_code == status and r.json()["detail"]["codigo"] == codigo


@pytest.mark.parametrize("cambio,codigo", [
    ({"evento": "member_reactivated"}, "evento_invalido"),   # no es de pagos: no se anota
    ({"evento": None}, "evento_invalido"),
    ({"correo": "no-es-correo"}, "correo_invalido"),
    ({"correo": None}, "correo_invalido"),
    ({"correo": "{{member.email}}"}, "correo_invalido"),
])
def test_evento_o_correo_invalidos_son_422(api, cambio, codigo):
    r = api.post(RUTA, json=_aviso(**cambio))
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == codigo


def test_sin_secreto_configurado_es_503(api, monkeypatch):
    monkeypatch.delenv(skool_eventos_api.VAR_SECRETO)
    r = api.post(RUTA, json=_aviso())
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_sin_dynamo_es_503(monkeypatch):
    monkeypatch.setenv(skool_eventos_api.VAR_SECRETO, SECRETO)
    monkeypatch.delenv("OS_BACKEND", raising=False)
    monkeypatch.delenv("COGNITO_POOL_ID", raising=False)
    from server.app import app
    r = TestClient(app).post(RUTA, json=_aviso())
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_nube"


def test_si_dynamo_falla_es_503_sin_datos_en_el_log(dyn, api, monkeypatch, caplog):
    def revienta(*a, **kw):
        raise RuntimeError("ana@x.com no se pudo")
    monkeypatch.setattr(sk, "anotar", revienta)
    with caplog.at_level(logging.INFO):
        r = api.post(RUTA, json=_aviso())
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_guardado"
    assert "ana@x.com" not in r.text and "ana@x.com" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_el_log_lleva_el_evento_y_el_resultado_sin_correo(dyn, api, caplog):
    _miembro(dyn, "ana@x.com")
    with caplog.at_level(logging.INFO, logger="skool_eventos"):
        api.post(RUTA, json=_aviso())
    assert "skool: member_churned anotado" in caplog.text
    assert "ana@x.com" not in caplog.text and "abc123" not in caplog.text


def test_el_secreto_sube_a_ssm_en_los_dos_entornos():
    from tools import ssm_env
    assert skool_eventos_api.VAR_SECRETO in ssm_env.CLAVES
    assert skool_eventos_api.VAR_SECRETO not in ssm_env.SOLO_PROD   # dev prueba con el botón de StickyHive


def test_el_alta_propia_crea_la_fila(dyn, api):
    r = api.post(RUTA, json=_aviso(evento="member_joined", cuando=None, correo="Ana@X.com",
                                   nombre="Ana Pérez"))
    assert r.status_code == 200 and r.json() == {"resultado": "nuevo"}
    f = _leer(dyn, "ana@x.com")
    assert (f["nombre"], f["estado"], f["skool_id"], f["skool_entro"]) == (
        "Ana Pérez", "ok", "abc123", "2026-12-16 18:00:00.000000"), "sin fecha: la de llegada"
    assert api.post(RUTA, json=_aviso(evento="member_joined", correo="ana@x.com")).json() == {
        "resultado": "repetido"}


def test_el_alta_de_stickyhive_toma_el_nombre_del_miembro_y_no_el_de_la_comunidad(dyn, api):
    cuerpo = {"event_name": "member.joined",
              "data": {"secreto": SECRETO, "community": {"name": "Irremplazables"},
                       "member": {"email": "beto@x.com", "first_name": "Beto",
                                  "last_name": "Ruiz", "id": "u9"}}}
    assert api.post(RUTA, json=cuerpo).json() == {"resultado": "nuevo"}
    f = _leer(dyn, "beto@x.com")
    assert (f["nombre"], f["skool_id"]) == ("Beto Ruiz", "u9")


def test_el_alta_con_variables_sin_llenar_no_guarda_basura(dyn, api):
    r = api.post(RUTA, json=_aviso(evento="member_joined", nombre="{{member.name}}",
                                   skool_id="{{member.id}}"))
    assert r.json() == {"resultado": "nuevo"}
    f = _leer(dyn, "ana@x.com")
    assert "nombre" not in f and "skool_id" not in f


def test_el_alta_de_un_dominio_sospechoso_entra_por_revisar(dyn, api):
    api.post(RUTA, json=_aviso(evento="member_joined", correo="ana@gmial.com"))
    assert _leer(dyn, "ana@gmial.com")["estado"] == "revisar"


def test_la_ruta_es_publica_solo_para_cognito():
    assert RUTA in auth.RUTAS_PUBLICAS
    from server.app import app
    assert RUTA not in app.openapi()["paths"], "no sale en el esquema público"


# ===========================================================================
# POST /api/admin/miembros/suspender|reactivar

ADMIN_PREF = miembros_admin_api.PREFIJO


class CognitoFalso:
    """Lo mínimo del pool que usan suspender y reactivar (moto no trae Cognito sin `joserfc`, que no
    está en requirements.txt). Un correo desconocido da el mismo ClientError que el servicio real."""

    def __init__(self, correos):
        self.cuentas = {c: {"sub": "sub-" + c.split("@")[0], "habilitada": True} for c in correos}
        self.llamadas = []
        self.falla = None

    def _cuenta(self, kw):
        from botocore.exceptions import ClientError
        assert kw["UserPoolId"] == POOL
        if kw["Username"] not in self.cuentas:
            raise ClientError({"Error": {"Code": "UserNotFoundException", "Message": "x"}},
                              "AdminGetUser")
        return self.cuentas[kw["Username"]]

    def _anotar(self, nombre, kw):
        self.llamadas.append((nombre, kw["Username"]))
        if self.falla == nombre:
            raise RuntimeError("Cognito se cayó")

    def admin_get_user(self, **kw):
        cuenta = self._cuenta(kw)
        self._anotar("get", kw)
        return {"Username": kw["Username"], "Enabled": cuenta["habilitada"],
                "UserAttributes": [{"Name": "sub", "Value": cuenta["sub"]}]}

    def admin_disable_user(self, **kw):
        self._anotar("disable", kw)
        self._cuenta(kw)["habilitada"] = False

    def admin_user_global_sign_out(self, **kw):
        self._anotar("signout", kw)

    def admin_enable_user(self, **kw):
        self._anotar("enable", kw)
        self._cuenta(kw)["habilitada"] = True


POOL = "us-east-1_TESTPOOL"


@pytest.fixture
def cognito(dyn, monkeypatch):
    """El pool falso con Ana y con la cuenta del propio admin. El token «ADMIN» es el del admin (su
    sub es el de yo@x.com) y «ALUMNA» no tiene el grupo."""
    falso = CognitoFalso(["ana@x.com", "yo@x.com"])
    monkeypatch.setenv("COGNITO_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(miembros_admin_api, "_cognito", lambda: (falso, POOL))

    def verificar(token):
        if token == "VENCIDO":
            raise ValueError("token vencido")
        sub = falso.cuentas["yo@x.com"]["sub"] if token == "ADMIN" else "sub-" + token
        return {"sub": sub, "cognito:groups": ["admin"] if token == "ADMIN" else []}
    monkeypatch.setattr(auth, "verificar", verificar)
    from server.app import app
    falso.app = TestClient(app)
    falso.subs = {c: v["sub"] for c, v in falso.cuentas.items()}
    return falso


def _habilitada(cognito, correo):
    return cognito.cuentas[correo]["habilitada"]


def _post(cognito, accion, cuerpo, token="ADMIN"):
    return cognito.app.post(f"{ADMIN_PREF}/{accion}", json=cuerpo,
                            headers={"Authorization": "Bearer " + token} if token else {})


def rutas_de_miembros():
    from server.app import app
    return {(m.upper(), p) for p, ops in app.openapi()["paths"].items()
            if p.startswith(ADMIN_PREF) for m in ops}


def test_las_rutas_de_miembros_son_dos_y_escriben():
    assert rutas_de_miembros() == {("POST", ADMIN_PREF + "/suspender"),
                                   ("POST", ADMIN_PREF + "/reactivar")}


def test_la_puerta_es_del_router():
    r = miembros_admin_api.router
    assert [d.dependency for d in r.dependencies] == [miembros_admin_api._exigir_admin]


@pytest.mark.parametrize("accion", ["suspender", "reactivar"])
def test_solo_un_admin_entra(cognito, accion):
    for token, status in ((None, 401), ("VENCIDO", 401), ("ALUMNA", 403)):
        r = _post(cognito, accion, {"correo": "ana@x.com"}, token)
        assert r.status_code == status, (token, r.text)
    assert _habilitada(cognito, "ana@x.com") is True


def test_suspender_deshabilita_en_cognito_y_lo_anota(dyn, cognito, caplog):
    _miembro(dyn, "ana@x.com", cognito.subs["ana@x.com"])
    sk.anotar("ana@x.com", "member_churned", t("2026-12-10T10:00:00"))
    assert panel.miembros()["resumen"]["bajas"] == 1
    with caplog.at_level(logging.INFO):
        r = _post(cognito, "suspender", {"correo": " Ana@X.com "})
    assert r.status_code == 200 and r.json() == {"estado": "suspendida", "anotado": True}
    assert r.headers["cache-control"] == "no-store"
    assert _habilitada(cognito, "ana@x.com") is False
    assert _leer(dyn, "ana@x.com")["suspendido_en"] == "2026-12-16 18:00:00.000000"
    assert panel.miembros()["resumen"]["bajas"] == 0, "ya no está por revisar"
    assert "ana@x.com" not in caplog.text.lower()

    r = _post(cognito, "reactivar", {"correo": "ana@x.com"})
    assert r.status_code == 200 and r.json() == {"estado": "activa", "anotado": True}
    assert _habilitada(cognito, "ana@x.com") is True
    assert "suspendido_en" not in _leer(dyn, "ana@x.com")


def test_suspender_a_quien_no_tiene_fila_igual_lo_hace_en_cognito(dyn, cognito):
    r = _post(cognito, "suspender", {"correo": "ana@x.com"})
    assert r.status_code == 200 and r.json() == {"estado": "suspendida", "anotado": False}
    assert _habilitada(cognito, "ana@x.com") is False
    assert _leer(dyn, "ana@x.com") is None, "no inventa la fila"


@pytest.mark.parametrize("accion", ["suspender", "reactivar"])
def test_sin_cuenta_es_404(cognito, accion):
    r = _post(cognito, accion, {"correo": "nadie@x.com"})
    assert r.status_code == 404 and r.json()["detail"]["codigo"] == "sin_cuenta"


def test_nadie_se_suspende_a_si_mismo(cognito):
    r = _post(cognito, "suspender", {"correo": "yo@x.com"})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "eres_tu"
    assert _habilitada(cognito, "yo@x.com") is True


@pytest.mark.parametrize("cuerpo", [{}, {"correo": 5}, {"correo": "no-es-correo"}, ["ana@x.com"],
                                    {"correo": "a" * 300 + "@x.com"}])
def test_correo_invalido_es_422(cognito, cuerpo):
    r = _post(cognito, "suspender", cuerpo)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "correo_invalido"


def test_un_cuerpo_roto_es_422_con_el_formato_de_siempre(cognito):
    r = cognito.app.post(ADMIN_PREF + "/suspender", content=b"{roto",
                         headers={"Authorization": "Bearer ADMIN",
                                  "Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "correo_invalido"


@pytest.mark.parametrize("paso", ["get", "disable", "signout"])
def test_si_cognito_falla_es_503_y_no_se_anota(dyn, cognito, caplog, paso):
    _miembro(dyn, "ana@x.com", cognito.subs["ana@x.com"])
    cognito.falla = paso
    with caplog.at_level(logging.INFO):
        r = _post(cognito, "suspender", {"correo": "ana@x.com"})
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "cognito_fallo"
    assert "suspendido_en" not in _leer(dyn, "ana@x.com")
    assert "ana@x.com" not in caplog.text and "RuntimeError" in caplog.text


def test_suspender_cierra_sus_sesiones(dyn, cognito):
    _post(cognito, "suspender", {"correo": "ana@x.com"})
    assert cognito.llamadas == [("get", "ana@x.com"), ("disable", "ana@x.com"),
                                ("signout", "ana@x.com")]


def test_sin_pool_es_503_no_disponible(dyn, monkeypatch):
    monkeypatch.delenv("COGNITO_POOL_ID", raising=False)     # en local, sin Cognito: es admin
    from server.app import app
    r = TestClient(app).post(ADMIN_PREF + "/suspender", json={"correo": "ana@x.com"})
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_sin_dynamo_es_503_no_nube(monkeypatch):
    monkeypatch.delenv("OS_BACKEND", raising=False)
    monkeypatch.delenv("COGNITO_POOL_ID", raising=False)
    from server.app import app
    r = TestClient(app).post(ADMIN_PREF + "/suspender", json={"correo": "ana@x.com"})
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_nube"


def test_el_router_va_antes_del_montaje_de_los_estaticos():
    from server.app import app
    raiz = max(i for i, r in enumerate(app.routes) if type(r).__name__ == "Mount" and r.path == "")
    for router in (miembros_admin_api.router, skool_eventos_api.router):
        incluidos = [i for i, r in enumerate(app.routes)
                     if getattr(r, "original_router", None) is router]
        assert incluidos and max(incluidos) < raiz
