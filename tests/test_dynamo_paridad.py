"""M2 — el backend de DynamoDB del OS tiene las MISMAS funciones que pipeline/db.py.

Los endpoints llaman `db.coi_tomar(...)`, `db.invitaciones_reclamar(...)`, etc. y no saben
dónde vive el estado: con OS_BACKEND=dynamo, `db._os` despacha a la función del mismo nombre
en `pipeline/dynamo/<sección>.py`. Si una falta o cambia de argumentos, el endpoint revienta
en producción y no aquí. Estas pruebas lo cazan antes."""
import importlib
import inspect

import pytest

from pipeline import db


def _pares():
    for nombre, seccion in sorted(db._OS_FUNCIONES.items()):
        yield pytest.param(nombre, seccion, id=f"{seccion}.{nombre}")


def test_las_cuatro_secciones_del_os_estan_marcadas():
    from collections import Counter
    assert Counter(db._OS_FUNCIONES.values()) == {
        "invitaciones": 18, "clases": 11, "biblioteca": 7, "coi": 4}


@pytest.mark.parametrize("nombre,seccion", list(_pares()))
def test_cada_funcion_del_os_existe_en_dynamo_con_la_misma_firma(nombre, seccion):
    modulo = importlib.import_module(f"pipeline.dynamo.{seccion}")
    assert hasattr(modulo, nombre), f"falta {nombre} en pipeline/dynamo/{seccion}.py"
    original = inspect.signature(inspect.unwrap(getattr(db, nombre)))
    nueva = inspect.signature(getattr(modulo, nombre))
    assert [(p.name, p.kind, p.default) for p in nueva.parameters.values()] == \
           [(p.name, p.kind, p.default) for p in original.parameters.values()], nombre


def test_sin_os_backend_el_os_sigue_a_state_backend(monkeypatch):
    monkeypatch.delenv("OS_BACKEND", raising=False)
    monkeypatch.setenv("STATE_BACKEND", "postgres")
    assert db.os_backend() == "postgres" and db.os_en_nube()
    monkeypatch.setenv("STATE_BACKEND", "json")
    assert db.os_backend() == "json" and not db.os_en_nube()


def test_con_os_backend_dynamo_el_os_va_a_dynamo_aunque_la_edicion_siga_en_aurora(monkeypatch):
    monkeypatch.setenv("STATE_BACKEND", "postgres")
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    assert db.os_backend() == "dynamo" and db.os_en_nube()
    assert db.backend() == "postgres"          # la app de edición no se entera


def test_el_despacho_se_decide_en_cada_llamada(monkeypatch):
    """Sin OS_BACKEND la función original corre (y habla con Aurora vía `ejecutar`); con
    OS_BACKEND=dynamo, la de pipeline/dynamo, sin reimportar nada."""
    llamadas = []
    monkeypatch.setattr(db, "ejecutar", lambda sql, params=None: llamadas.append(sql) or [])
    monkeypatch.delenv("OS_BACKEND", raising=False)
    assert db.invitaciones_interruptor() is None
    assert llamadas, "sin OS_BACKEND tenía que ir a Aurora"
    modulo = importlib.import_module("pipeline.dynamo.invitaciones")
    monkeypatch.setattr(modulo, "invitaciones_interruptor", lambda: {"modo": "dynamo"})
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    llamadas.clear()
    assert db.invitaciones_interruptor() == {"modo": "dynamo"}
    assert not llamadas
