"""OS·78 — «Tiene cuenta» sin Aurora: el login anota el sub de Cognito en la fila del miembro.

Lo que se fija aquí:

  - `cuentas.guardar_sub` escribe SOLO `sub` (y `correo` si la fila es nueva): lo del export de
    Skool sobrevive, y un export que llega después no borra el sub.
  - Una fila nueva no cuenta como «está en el export» (no tiene `visto_en`).
  - Mismo sub otra vez → no escribe. Otro sub → gana el del login. Un sub vive en una sola fila.
  - El panel (R2) cuenta a la persona con cuenta y R1 encuentra su correo por el sub.
  - El middleware de login lo llama con el OS en DynamoDB, solo con correo verificado, una vez
    por persona y proceso; con Aurora no hace nada; si DynamoDB falla, el request sigue y el log
    no lleva ni el correo ni el sub.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from pipeline import db
from pipeline.dynamo import cuentas, panel
from server import auth


@pytest.fixture
def dyn(os_dynamo):
    os_dynamo.reloj("2026-12-09 18:00:00+00")
    return os_dynamo


def _fila(dyn, correo: str) -> dict | None:
    return dyn.tabla("miembros").get_item(Key={"pk": correo, "sk": "MIEMBRO"}).get("Item")


# ===========================================================================
# la función

def test_crea_la_fila_si_no_existe_y_no_la_mete_al_export(dyn):
    assert cuentas.guardar_sub("  Ana@X.com ", "sub-ana") is True
    assert _fila(dyn, "ana@x.com") == {"pk": "ana@x.com", "sk": "MIEMBRO",
                                       "correo": "ana@x.com", "sub": "sub-ana"}
    assert cuentas.sub_de("ANA@x.com") == "sub-ana"
    assert db.invitaciones_miembros_vigentes() == []          # sin visto_en: no es del export


def test_no_pisa_lo_del_export_y_el_export_no_pisa_el_sub(dyn):
    visto = "2026-12-05T10:00:00+00:00"
    db.invitaciones_guardar_miembros([{"correo": "bea@x.com", "nombre": "Bea", "plan": "anual",
                                       "estado": "ok"}], visto)
    antes = _fila(dyn, "bea@x.com")
    assert cuentas.guardar_sub("bea@x.com", "sub-bea") is True
    despues = _fila(dyn, "bea@x.com")
    assert despues == {**antes, "sub": "sub-bea"}
    # llega otro export: el sub se queda
    db.invitaciones_guardar_miembros([{"correo": "bea@x.com", "nombre": "Bea R.", "plan": "anual",
                                       "estado": "ok"}], "2026-12-08T10:00:00+00:00")
    assert _fila(dyn, "bea@x.com")["sub"] == "sub-bea"


def test_mismo_sub_no_escribe_y_otro_sub_gana(dyn):
    assert cuentas.guardar_sub("ana@x.com", "sub-1") is True
    assert cuentas.guardar_sub("ana@x.com", "sub-1") is False
    assert cuentas.guardar_sub("ana@x.com", "sub-2") is True      # la cuenta que sí entra
    assert cuentas.sub_de("ana@x.com") == "sub-2"


def test_un_sub_vive_en_una_sola_fila(dyn):
    cuentas.guardar_sub("viejo@x.com", "sub-ana")
    cuentas.guardar_sub("nuevo@x.com", "sub-ana")                # cambió de correo en Cognito
    assert cuentas.sub_de("nuevo@x.com") == "sub-ana"
    assert cuentas.sub_de("viejo@x.com") is None
    assert _fila(dyn, "viejo@x.com") is not None                 # la fila se queda, sin sub


@pytest.mark.parametrize("correo,sub", [("", "s"), ("sin-arroba", "s"), ("a@x.com", ""),
                                        (None, "s"), ("a@x.com", None)])
def test_sin_correo_o_sin_sub_no_escribe(dyn, correo, sub):
    with pytest.raises(ValueError):
        cuentas.guardar_sub(correo, sub)
    assert dyn.tabla("miembros").scan()["Items"] == []


def test_el_panel_la_ve_con_cuenta(dyn):
    cuentas.guardar_sub("ana@x.com", "sub-ana")
    r2 = panel.miembros()
    assert r2["resumen"]["con_cuenta"] == 1
    assert r2["miembros"][0]["tiene_cuenta"] is True
    assert panel.correos_de(["sub-ana"]) == {"sub-ana": {"correo": "ana@x.com", "nombre": None}}


# ===========================================================================
# el login de hoy (server/auth.py)

@pytest.fixture
def login(monkeypatch):
    """La app con Cognito encendido y un verificador falso: el token «ANA» es ana@x.com."""
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "_cuentas_anotadas", set())
    claims = {
        "ANA": {"sub": "sub-ana", "email": "Ana@X.com", "email_verified": True},
        "SINVERIFICAR": {"sub": "sub-x", "email": "x@x.com", "email_verified": False},
        "SINCORREO": {"sub": "sub-y"},
    }
    monkeypatch.setattr(auth, "verificar", lambda t: dict(claims[t], **{"cognito:groups": []}))
    from server.app import app
    cli = TestClient(app)
    return lambda token: cli.get("/api/auth/yo-no-existe", headers={"Authorization": f"Bearer {token}"})


def test_el_login_anota_la_cuenta_una_vez(dyn, login, monkeypatch):
    llamadas = []
    real = cuentas.guardar_sub
    monkeypatch.setattr(cuentas, "guardar_sub", lambda c, s: llamadas.append((c, s)) or real(c, s))
    login("ANA")
    login("ANA")
    assert llamadas == [("ana@x.com", "sub-ana")]
    assert cuentas.sub_de("ana@x.com") == "sub-ana"


def test_sin_correo_verificado_no_anota(dyn, login):
    login("SINVERIFICAR")
    login("SINCORREO")
    assert dyn.tabla("miembros").scan()["Items"] == []


def test_con_aurora_no_toca_dynamo(login, monkeypatch):
    monkeypatch.delenv("OS_BACKEND", raising=False)
    monkeypatch.setattr(cuentas, "guardar_sub", lambda c, s: pytest.fail("no debía llamarse"))
    assert login("ANA").status_code != 401


def test_si_dynamo_falla_el_request_sigue_y_el_log_no_dice_quien(dyn, login, monkeypatch, caplog):
    def falla(c, s):
        raise RuntimeError(f"boom {c} {s}")
    monkeypatch.setattr(cuentas, "guardar_sub", falla)
    with caplog.at_level(logging.WARNING, logger="auth"):
        r = login("ANA")
    assert r.status_code != 401 and r.status_code < 500
    assert "OS·78" in caplog.text
    assert "ana@x.com" not in caplog.text.lower() and "sub-ana" not in caplog.text
    assert auth._cuentas_anotadas == set()                       # se reintenta en el siguiente
