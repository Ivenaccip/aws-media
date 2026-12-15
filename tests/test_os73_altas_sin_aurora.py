"""OS·73 — las altas y la bitácora del envío manual ya no necesitan Aurora.

Con los créditos apagados (OS·45, `CREDITOS=apagados`) el alta es solo Cognito más
`miembros` en DynamoDB. Lo que faltaba era la orilla de `tools/usuarios.py`:

- `main` ya no exige los ARN de Aurora para `alta` cuando no hay créditos;
- el envío manual se anota con `OS_BACKEND=dynamo` aunque no haya base;
- `lista` no le pregunta saldos a Aurora cuando no hay créditos.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from pipeline import db

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def usuarios_mod():
    spec = importlib.util.spec_from_file_location("usuarios_os73", REPO / "tools" / "usuarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def sin_aurora(monkeypatch):
    for var in ("DB_CLUSTER_ARN", "DB_SECRET_ARN", "OS_BACKEND", "CREDITOS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(db, "ejecutar", lambda *a, **k: pytest.fail("no debe tocar Aurora"))


def _correr(mod, monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["usuarios.py", *argv])
    mod.main()


def test_con_dynamo_el_envio_manual_se_anota_sin_base(usuarios_mod, monkeypatch, capsys, sin_aurora):
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    anotados = []
    monkeypatch.setattr(db, "invitaciones_anotar_manual",
                        lambda correo, reenviar, detalle=None: anotados.append((correo, reenviar)) or 1)
    usuarios_mod.anotar_envio_manual("a@x.com", reenviar=False)
    assert anotados == [("a@x.com", False)]
    assert "anotado para el invitador" in capsys.readouterr().out


def test_sin_dynamo_ni_base_sigue_sin_anotar(usuarios_mod, monkeypatch, sin_aurora):
    monkeypatch.setattr(db, "invitaciones_anotar_manual",
                        lambda *a, **k: pytest.fail("sin base ni DynamoDB no se anota"))
    usuarios_mod.anotar_envio_manual("a@x.com", reenviar=False)


def test_alta_sin_creditos_no_pide_los_arn_de_aurora(usuarios_mod, monkeypatch, sin_aurora):
    monkeypatch.setenv("CREDITOS", "apagados")
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    hechas, anotadas = [], []
    monkeypatch.setattr(usuarios_mod, "alta",
                        lambda pool, correo, plan, reenviar=False: hechas.append(correo) or "sub-1")
    monkeypatch.setattr(usuarios_mod, "anotar_envio_manual",
                        lambda correo, reenviar: anotadas.append(correo))
    _correr(usuarios_mod, monkeypatch, "alta", "a@x.com")
    assert hechas == ["a@x.com"] and anotadas == ["a@x.com"]


def test_con_creditos_el_alta_sigue_pidiendo_la_base(usuarios_mod, monkeypatch, capsys, sin_aurora):
    monkeypatch.setattr(usuarios_mod, "alta", lambda *a, **k: pytest.fail("no debe llegar al alta"))
    with pytest.raises(SystemExit) as fin:
        _correr(usuarios_mod, monkeypatch, "alta", "a@x.com")
    assert fin.value.code == 2
    assert "faltan --cluster-arn" in capsys.readouterr().err


def test_adoptar_sin_creditos_se_niega_sin_pedir_la_base(usuarios_mod, monkeypatch, sin_aurora):
    monkeypatch.setenv("CREDITOS", "apagados")
    with pytest.raises(SystemExit) as fin:
        _correr(usuarios_mod, monkeypatch, "adoptar", "a@x.com")
    assert "se apagaron" in str(fin.value.code)


def test_lista_sin_creditos_no_pregunta_saldos(usuarios_mod, monkeypatch, capsys, sin_aurora):
    monkeypatch.setenv("CREDITOS", "apagados")
    monkeypatch.setenv("DB_CLUSTER_ARN", "arn:prueba")
    monkeypatch.setenv("DB_SECRET_ARN", "arn:prueba")
    monkeypatch.setattr(db, "saldo_creditos", lambda *a, **k: pytest.fail("sin créditos no hay saldo"))

    class Paginas:
        def paginate(self, UserPoolId):
            yield {"Users": [{"Attributes": [{"Name": "email", "Value": "a@x.com"},
                                             {"Name": "sub", "Value": "sub-1"}],
                              "Enabled": True, "UserStatus": "CONFIRMED"}]}

    class Cognito:
        def get_paginator(self, nombre):
            return Paginas()

    monkeypatch.setattr(usuarios_mod, "_cognito", lambda pool=None: Cognito())
    usuarios_mod.lista("us-east-1_x")
    salida = capsys.readouterr().out
    assert "a@x.com" in salida and "saldo" not in salida
