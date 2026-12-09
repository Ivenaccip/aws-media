"""OS·75/76 — la app vieja se apaga por entorno (server/app_vieja.py).

Con APP_VIEJA=apagada, sus rutas dan 410 con {"codigo","texto"} antes de auth y
de Aurora; /automatiza deja de servirse; los workers descartan sus trabajos. Lo
que usa el OS sigue igual. Sin la variable, nada cambia.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from server import app_vieja, auth

# Lo que el OS usa y NO se apaga (mensaje de la sesión del panel, 9 dic, y el mapa
# de rutas). /api/creditos, Imagen y la Copiadora son de OS·45: tampoco aquí.
DEL_OS = ("/api/admin/panel", "/api/admin/clases", "/api/coi", "/api/biblioteca",
          "/api/os", "/api/acceso", "/api/automatiza", "/api/auth")
DE_OS45 = ("/api/creditos", "/api/imagenes", "/api/estilo", "/api/competencia", "/api/clip")


def _rutas_de_la_app() -> set[str]:
    from server.app import app
    return set(app.openapi()["paths"])


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setenv("COGNITO_POOL_ID", "us-east-1_TESTPOOL")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "clienteweb123")
    monkeypatch.setattr(auth, "verificar", lambda token: {"sub": "sub-" + token,
                                                          "cognito:groups": ["admin"]})
    from server.app import app
    return TestClient(app)


def test_cada_prefijo_apagado_existe_en_la_app():
    """Un prefijo que ya no corresponde a ninguna ruta no apaga nada."""
    rutas = _rutas_de_la_app()
    for prefijo in app_vieja.RUTAS_APAGADAS + (app_vieja.MEDIA,):
        assert any(r == prefijo or r.startswith(prefijo + "/") for r in rutas), prefijo


def test_nada_del_os_queda_apagado():
    rutas = _rutas_de_la_app()
    del_os = [r for r in rutas if r.startswith(DEL_OS + DE_OS45)]
    assert len(del_os) > 20, "la enumeración tiene que encontrar las rutas del OS"
    for r in del_os:
        assert not app_vieja.ruta_apagada(r), r
    assert not app_vieja.ruta_apagada("/api/media/config")
    assert not app_vieja.ruta_apagada("/os/")
    assert not app_vieja.ruta_apagada("/api/mixto")   # por segmento, no por texto


@pytest.mark.parametrize("ruta", [
    "/api/admin/resumen", "/api/admin/usuarios/abc", "/api/admin/costes/sync",
    "/api/mix", "/api/mix/encender", "/api/proyectos", "/api/proyectos/7/guion",
    "/api/slots", "/api/edicion/proyectos", "/api/editar/x", "/api/shorts/x",
    "/api/trabajos", "/api/pagos/stripe", "/api/media/presign", "/editor/video-1",
    "/editor/video-1/api/data",
])
def test_la_app_vieja_apagada_responde_410_sin_token(monkeypatch, cliente, ruta):
    """Antes de auth: sin token también es 410, y no se llega al código que
    despertaría a Aurora."""
    monkeypatch.setenv("APP_VIEJA", "apagada")
    r = cliente.get(ruta)
    assert r.status_code == 410, (ruta, r.status_code)
    assert r.json() == {"codigo": app_vieja.CODIGO, "texto": app_vieja.TEXTO}
    assert cliente.post(ruta, json={}).status_code == 410


def test_sin_la_variable_nada_cambia(monkeypatch, cliente):
    monkeypatch.delenv("APP_VIEJA", raising=False)
    assert cliente.get("/api/mix").status_code == 401        # auth, como siempre
    monkeypatch.setenv("APP_VIEJA", "encendida")
    assert cliente.get("/api/mix").status_code == 401


def test_lo_del_os_sigue_con_la_app_vieja_apagada(monkeypatch, cliente):
    monkeypatch.setenv("APP_VIEJA", "apagada")
    assert cliente.get("/api/coi/estado").status_code == 401  # pasa a auth, no 410
    assert cliente.get("/api/admin/panel/costos").status_code != 410
    assert cliente.get("/api/media/config").status_code != 410


def test_automatiza_no_se_sirve_con_la_app_vieja_apagada(monkeypatch):
    from pipeline import publico
    monkeypatch.setenv("JOBS_BACKEND", "aws")
    monkeypatch.setenv("PUBLICO_QUEUE_URL", "https://sqs.example/cola")
    monkeypatch.delenv("APP_VIEJA", raising=False)
    assert publico.publicado()
    monkeypatch.setenv("APP_VIEJA", "apagada")
    assert not publico.publicado()


def test_automatiza_da_404_con_la_app_vieja_apagada(monkeypatch, cliente):
    monkeypatch.setenv("APP_VIEJA", "apagada")
    assert cliente.get("/automatiza").status_code == 404
    assert cliente.get("/api/publico/estado").status_code == 404


def _sqs(*tipos):
    return {"Records": [{"body": json.dumps({"tipo": t, "user_id": "u",
                                             "proyecto_id": "p"})} for t in tipos]}


def test_el_worker_descarta_los_trabajos_de_la_app_vieja(monkeypatch):
    from worker import lambda_worker as w
    llamados = []
    monkeypatch.setattr(w, "_preparar", lambda *a: llamados.append("preparar"))
    monkeypatch.setattr(w, "_smoke", lambda: llamados.append("smoke"))
    monkeypatch.setenv("APP_VIEJA", "apagada")
    w.handler(_sqs("preparar", "smoke"), None)
    assert llamados == []
    for evento in ({"tipo": "mix_reloj"}, {"tipo": "sync_costes"},
                   {"detail-type": "Step Functions Execution Status Change", "detail": {}}):
        assert w.handler(evento, None)["ignorado"] == "app_vieja_apagada"

    monkeypatch.delenv("APP_VIEJA")
    w.handler(_sqs("preparar"), None)
    assert llamados == ["preparar"]


def test_los_trabajos_de_os45_no_son_de_esta_lista():
    from worker import lambda_worker as w
    assert not w.TIPOS_APP_VIEJA & {"imagen", "estilo_analizar", "competencia", "clip"}


def test_el_worker_publico_descarta_con_la_app_vieja_apagada(monkeypatch):
    from worker import publico as wp
    procesadas = []
    monkeypatch.setattr(wp, "procesar", lambda c: procesadas.append(c))
    monkeypatch.setenv("APP_VIEJA", "apagada")
    cuerpo = {"Records": [{"body": json.dumps({"tipo": "automatiza", "corrida_id": 3})}]}
    assert wp.handler(cuerpo, None)["ignorado"] == "app_vieja_apagada"
    assert procesadas == []
