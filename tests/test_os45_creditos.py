"""OS·45 — los créditos se apagan por entorno (server/app_vieja.py, `creditos` en infra/entornos.py).

Con CREDITOS=apagados: lo que cobra del monedero da 410 antes de auth y de Aurora, el worker
descarta sus trabajos, y el alta de `tools/usuarios.py` es solo Cognito (el sub va a `miembros`),
sin INSERT en `usuarios`, sin cortesía y sin slots. Sin la variable, nada cambia.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pipeline import creditos, db
from server import app_vieja, auth

REPO = Path(__file__).resolve().parent.parent
POOL = "us-east-1_TESTPOOL"
DEL_OS = ("/api/admin/panel", "/api/admin/clases", "/api/coi", "/api/biblioteca",
          "/api/os", "/api/acceso", "/api/automatiza", "/api/auth", "/api/media/config")


def _rutas_de_la_app() -> set[str]:
    """Todas, también las que no salen en el esquema (las páginas de Imagen)."""
    from server.app import app
    return set(app.openapi()["paths"]) | {r.path for r in app.routes if getattr(r, "path", None)}


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setenv("COGNITO_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "verificar", lambda token: {"sub": "sub-" + token,
                                                          "cognito:groups": ["admin"]})
    from server.app import app
    return TestClient(app)


# --- rutas -----------------------------------------------------------------------------------

def test_cada_prefijo_de_creditos_existe_en_la_app():
    """Un prefijo que ya no corresponde a ninguna ruta no apaga nada."""
    rutas = _rutas_de_la_app()
    for prefijo in app_vieja.RUTAS_CREDITOS:
        assert any(r == prefijo or r.startswith(prefijo + "/") for r in rutas), prefijo


def test_nada_del_os_queda_apagado_con_los_creditos():
    rutas = _rutas_de_la_app()
    del_os = [r for r in rutas if r.startswith(DEL_OS)]
    assert len(del_os) > 20, "la enumeración tiene que encontrar las rutas del OS"
    for r in del_os:
        assert not app_vieja.ruta_de_creditos(r), r
    assert not app_vieja.ruta_de_creditos("/api/estilosx")   # por segmento, no por texto
    assert not app_vieja.ruta_de_creditos("/api/clipboard")


def test_las_dos_listas_no_se_pisan():
    for p in app_vieja.RUTAS_CREDITOS:
        assert not app_vieja.ruta_apagada(p), p


@pytest.mark.parametrize("ruta", [
    "/api/creditos", "/api/imagenes", "/api/imagenes/editar", "/api/imagenes/x/archivo",
    "/api/imagenes/pedidos/7", "/api/estilos", "/api/moderar", "/api/estilo",
    "/api/estilo/analizar", "/api/competencia", "/api/competencia/cuentas",
    "/api/competencia/informes/3", "/api/clip", "/api/clip/config", "/api/clip/generar",
    "/crear-imagenes.html", "/editor-imagenes.html",
])
def test_con_los_creditos_apagados_responde_410_sin_token(monkeypatch, cliente, ruta):
    """Antes de auth: sin token también es 410, y no se llega al código que cobra."""
    monkeypatch.setenv("CREDITOS", "apagados")
    r = cliente.get(ruta)
    assert r.status_code == 410, (ruta, r.status_code)
    assert r.json() == {"codigo": app_vieja.CODIGO_CREDITOS, "texto": app_vieja.TEXTO_CREDITOS}
    assert cliente.post(ruta, json={}).status_code == 410


def test_sin_la_variable_los_creditos_siguen(monkeypatch, cliente):
    monkeypatch.delenv("CREDITOS", raising=False)
    assert cliente.get("/api/creditos").status_code == 401         # auth, como siempre
    monkeypatch.setenv("CREDITOS", "encendidos")
    assert cliente.get("/api/creditos").status_code == 401


def test_la_app_vieja_apagada_no_apaga_los_creditos(monkeypatch, cliente):
    """Dos interruptores: APP_VIEJA solo no toca el monedero (prod podría apagar uno sin el otro)."""
    monkeypatch.setenv("APP_VIEJA", "apagada")
    monkeypatch.delenv("CREDITOS", raising=False)
    assert cliente.get("/api/creditos").status_code == 401


def test_lo_del_os_sigue_con_los_creditos_apagados(monkeypatch, cliente):
    monkeypatch.setenv("CREDITOS", "apagados")
    monkeypatch.setenv("APP_VIEJA", "apagada")
    assert cliente.get("/api/coi/estado").status_code == 401        # pasa a auth, no 410
    assert cliente.get("/api/admin/panel/costos").status_code != 410
    assert cliente.get("/api/media/config").status_code != 410


@pytest.mark.parametrize("valor,apagados", [("apagados", True), (" Apagados ", True),
                                            ("", False), ("off", False), ("apagada", False)])
def test_creditos_apagados_lee_la_variable(monkeypatch, valor, apagados):
    monkeypatch.setenv("CREDITOS", valor)
    assert creditos.apagados() is apagados
    assert app_vieja.creditos_apagados() is apagados


def test_apagados_no_es_el_off_del_dev_local(monkeypatch):
    """CREDITOS_BACKEND=off es también el dev local de siempre: no basta para apagar el alta."""
    monkeypatch.delenv("CREDITOS", raising=False)
    monkeypatch.setenv("CREDITOS_BACKEND", "off")
    assert not creditos.apagados()


# --- worker ----------------------------------------------------------------------------------

def _sqs(*tipos):
    return {"Records": [{"body": json.dumps({"tipo": t, "user_id": "u", "estilo_id": "e",
                                             "url": "x", "plataforma": "ig", "informe_id": "i",
                                             "cuentas": [], "clip_id": "c", "imagen_id": "m"})}
                        for t in tipos]}


@pytest.fixture
def trabajos_falsos(monkeypatch):
    llamados = []
    falsos = {
        "worker.estilo_analizar": SimpleNamespace(analizar=lambda *a, **k: llamados.append("estilo")),
        "worker.competencia_analizar": SimpleNamespace(analizar=lambda *a, **k: llamados.append("competencia")),
        "worker.clip_generar": SimpleNamespace(generar=lambda *a, **k: llamados.append("clip")),
    }
    for nombre, mod in falsos.items():
        monkeypatch.setitem(sys.modules, nombre, mod)
    return llamados


def test_el_worker_descarta_los_trabajos_que_cobran(monkeypatch, trabajos_falsos):
    from worker import lambda_worker as w
    monkeypatch.setenv("CREDITOS", "apagados")
    w.handler(_sqs("estilo_analizar", "competencia", "clip", "imagen"), None)
    assert trabajos_falsos == []


def test_sin_la_variable_el_worker_los_corre(monkeypatch, trabajos_falsos):
    from worker import lambda_worker as w
    monkeypatch.delenv("CREDITOS", raising=False)
    w.handler(_sqs("estilo_analizar", "competencia", "clip"), None)
    assert trabajos_falsos == ["estilo", "competencia", "clip"]


def test_los_tipos_de_creditos_no_son_de_la_app_vieja():
    from worker import lambda_worker as w
    assert w.TIPOS_CREDITOS == {"imagen", "estilo_analizar", "competencia", "clip"}
    assert not w.TIPOS_CREDITOS & w.TIPOS_APP_VIEJA


# --- tools/usuarios.py -----------------------------------------------------------------------

class CognitoFalso:
    def __init__(self):
        self.llamadas = []

    def admin_create_user(self, **kw):
        self.llamadas.append(("create", kw))
        return {"User": {"Attributes": [{"Name": "sub", "Value": "sub-nuevo"}]}}

    def admin_get_user(self, **kw):
        self.llamadas.append(("get", kw))
        return {"UserAttributes": [{"Name": "sub", "Value": "sub-nuevo"}]}


@pytest.fixture
def usuarios_mod(monkeypatch):
    spec = importlib.util.spec_from_file_location("usuarios_os45", REPO / "tools" / "usuarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    falso = CognitoFalso()
    monkeypatch.setattr(mod, "_cognito", lambda pool=None: falso)
    for nombre in ("ejecutar", "abonar_creditos", "fijar_slots", "saldo_creditos"):
        monkeypatch.setattr(db, nombre, lambda *a, _n=nombre, **k: pytest.fail(f"tocó Aurora: {_n}"))
    mod.falso = falso
    return mod


@pytest.fixture
def subs(monkeypatch):
    from pipeline.dynamo import cuentas
    anotados = []
    monkeypatch.setattr(cuentas, "guardar_sub", lambda correo, sub: anotados.append((correo, sub)) or True)
    return anotados


@pytest.mark.parametrize("plan", ["mensual", "anual"])
def test_el_alta_sin_creditos_es_solo_cognito(usuarios_mod, subs, monkeypatch, capsys, plan):
    monkeypatch.setenv("CREDITOS", "apagados")
    assert usuarios_mod.alta(POOL, "nuevo@x.com", plan) == "sub-nuevo"
    assert [n for n, _ in usuarios_mod.falso.llamadas] == ["create"]
    assert subs == [("nuevo@x.com", "sub-nuevo")]
    salida = capsys.readouterr().out
    assert "sin créditos en este entorno" in salida and "créditos de cortesía" not in salida


def test_si_no_se_anota_el_sub_el_alta_sigue(usuarios_mod, monkeypatch, capsys):
    """La cuenta ya existe y el correo salió: un fallo de DynamoDB no la vuelve «a medias»."""
    from pipeline.dynamo import cuentas

    def revienta(correo, sub):
        raise RuntimeError("sin tabla")
    monkeypatch.setattr(cuentas, "guardar_sub", revienta)
    monkeypatch.setenv("CREDITOS", "apagados")
    assert usuarios_mod.alta(POOL, "nuevo@x.com", "anual") == "sub-nuevo"
    assert "primer login" in capsys.readouterr().out


@pytest.mark.parametrize("os_backend,anotado", [("dynamo", True), (None, False)])
def test_m5_con_creditos_y_el_os_en_dynamo_el_alta_anota_el_sub(usuarios_mod, subs, monkeypatch,
                                                                capsys, os_backend, anotado):
    """M5 (prod): créditos en Aurora y el OS en DynamoDB. El alta hace lo de siempre en Aurora y,
    además, deja el sub en `miembros` para que el panel la cuente con cuenta desde el alta."""
    monkeypatch.delenv("CREDITOS", raising=False)
    if os_backend:
        monkeypatch.setenv("OS_BACKEND", os_backend)
    else:
        monkeypatch.delenv("OS_BACKEND", raising=False)
    aurora = []
    monkeypatch.setattr(db, "ejecutar", lambda sql, params=None: aurora.append("usuarios") or [])
    monkeypatch.setattr(db, "abonar_creditos", lambda *a, **k: aurora.append("cortesia") or 30)
    monkeypatch.setattr(db, "fijar_slots", lambda *a, **k: aurora.append("slots"))
    assert usuarios_mod.alta(POOL, "nuevo@x.com", "anual") == "sub-nuevo"
    assert aurora == ["usuarios", "cortesia", "slots"]
    assert subs == ([("nuevo@x.com", "sub-nuevo")] if anotado else [])
    assert ("sub anotado en miembros" in capsys.readouterr().out) is anotado


def test_m5_si_no_se_anota_el_sub_el_alta_con_creditos_sigue(usuarios_mod, monkeypatch, capsys):
    from pipeline.dynamo import cuentas

    def revienta(correo, sub):
        raise RuntimeError("sin tabla")
    monkeypatch.setattr(cuentas, "guardar_sub", revienta)
    monkeypatch.delenv("CREDITOS", raising=False)
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    monkeypatch.setattr(db, "ejecutar", lambda sql, params=None: [])
    monkeypatch.setattr(db, "abonar_creditos", lambda *a, **k: 30)
    monkeypatch.setattr(db, "fijar_slots", lambda *a, **k: None)
    assert usuarios_mod.alta(POOL, "nuevo@x.com", "anual") == "sub-nuevo"
    assert "primer login" in capsys.readouterr().out


def test_reenviar_sin_creditos_tampoco_toca_aurora(usuarios_mod, subs, monkeypatch):
    monkeypatch.setenv("CREDITOS", "apagados")
    usuarios_mod.alta(POOL, "nuevo@x.com", "mensual", reenviar=True)
    assert usuarios_mod.falso.llamadas[0][1]["MessageAction"] == "RESEND"
    assert subs == []


@pytest.mark.parametrize("orden,args", [("adoptar", ("ivenaccip@gmail.com", "piloto")),
                                        ("slots", ("a@x.com", "ilimitado"))])
def test_lo_de_la_app_vieja_se_niega_sin_creditos(usuarios_mod, monkeypatch, orden, args):
    monkeypatch.setenv("CREDITOS", "apagados")
    with pytest.raises(SystemExit, match="OS·45"):
        getattr(usuarios_mod, orden)(POOL, *args)
    assert usuarios_mod.falso.llamadas == [], "ni siquiera pregunta a Cognito"



def test_importar_no_abre_aurora():
    """Para E3b (sin Aurora en dev): importar el monedero, la base, el alta, el invitador, el
    worker o la app no crea ningún cliente de boto3; solo una llamada a `db.ejecutar` lo haría.
    En un proceso aparte, para no recargar módulos que otros tests ya parcharon."""
    import subprocess
    codigo = (
        "import os, boto3\n"
        "os.environ.update(STATE_BACKEND='postgres', DB_CLUSTER_ARN='arn:x', DB_SECRET_ARN='arn:y',"
        " CREDITOS='apagados', CREDITOS_BACKEND='off')\n"
        "creados = []\n"
        "boto3.client = lambda *a, **k: creados.append(a)\n"
        "import pipeline.creditos, pipeline.db, tools.usuarios, worker.invitador\n"
        "import worker.lambda_worker, server.app\n"
        "assert creados == [], creados\n"
    )
    r = subprocess.run([sys.executable, "-c", codigo], cwd=REPO, capture_output=True, text=True,
                       encoding="utf-8",
                       timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
