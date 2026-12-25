"""24 dic 2026 — la primera pregunta de dev dio 503: la primera moderación sin trazas de un contenedor
cargaba el SDK de OpenAI y el prompt DENTRO de sus 8 s. Ahora `moderacion.calentar` lo hace antes, en
un hilo, fuera de ese plazo (COI y «Pregúntale a la clase»), y GET /estado lo arranca sin esperarlo.
Sin red."""
from __future__ import annotations

import io
import logging
import re
import sys
import time

import pytest

from pipeline import llm, moderacion
from test_coi_mundo import TEXTO, cliente, esperar, mundo  # noqa: F401
from test_os_pregunta_ia import ia, pedir  # noqa: F401 — `ia` es la fixture


@pytest.fixture
def frio(monkeypatch):
    """Un contenedor recién levantado: nada precalentado. Cuenta las cargas."""
    monkeypatch.setattr(moderacion, "_calentado", None)
    estado = {"veces": 0, "demora": 0.0, "error": None, "prompts": []}

    def cargar():
        estado["veces"] += 1
        time.sleep(estado["demora"])
        if estado["error"]:
            raise estado["error"]

    monkeypatch.setattr(llm, "calentar_sin_trazas", cargar)
    monkeypatch.setattr(moderacion, "load_prompt", lambda n: estado["prompts"].append(n) or "")
    return estado


# ---------------------------------------------------------------------------
# lo que se calienta

def test_calentar_sin_trazas_no_sale_a_la_red_ni_toca_el_cliente_ni_pide_clave(monkeypatch):
    import httpx
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(llm, "_client_sin_trazas", None)

    def sin_red(*a, **k):
        raise AssertionError("el precalentado no debe salir a la red")
    monkeypatch.setattr(httpx.AsyncClient, "send", sin_red)
    monkeypatch.setattr(httpx.Client, "send", sin_red)
    llm.calentar_sin_trazas()
    assert llm._client_sin_trazas is None and "openai.resources.chat" in sys.modules


def test_calentar_carga_el_sdk_y_el_prompt_de_la_moderacion_una_vez(frio):
    import asyncio
    assert asyncio.run(moderacion.calentar()) >= 0
    assert moderacion.caliente() and frio["veces"] == 1 and frio["prompts"] == ["moderar_system"]
    assert asyncio.run(moderacion.calentar()) == 0 and frio["veces"] == 1


def test_si_tarda_de_mas_se_modera_igual_y_termina_en_el_fondo(frio, caplog):
    import asyncio
    frio["demora"] = 0.4
    with caplog.at_level(logging.WARNING):
        ms = asyncio.run(moderacion.calentar(plazo=0.05))
    assert 40 <= ms < 400 and not moderacion.caliente()
    assert "el precalentado pasó de" in caplog.text
    assert esperar(moderacion.caliente) and frio["veces"] == 1


def test_si_falla_no_truena_no_dice_el_texto_y_se_reintenta(frio, caplog):
    import asyncio
    frio["error"] = RuntimeError("detalle que no debe salir")
    with caplog.at_level(logging.WARNING):
        asyncio.run(moderacion.calentar())
    assert "no se pudo precalentar (RuntimeError)" in caplog.text
    assert "detalle" not in caplog.text and not moderacion.caliente()
    frio["error"] = None
    asyncio.run(moderacion.calentar())
    assert moderacion.caliente() and frio["veces"] == 2


def test_dos_esperas_a_la_vez_cargan_una_sola_vez(frio):
    import asyncio
    frio["demora"] = 0.2

    async def dos():
        return await asyncio.gather(moderacion.calentar(), moderacion.calentar())
    asyncio.run(dos())
    assert frio["veces"] == 1


# ---------------------------------------------------------------------------
# «Pregúntale a la clase»: el precalentado no cuenta en el plazo de la moderación

def test_la_carga_lenta_ya_no_tumba_la_primera_pregunta(ia, frio, monkeypatch):
    from server import os_pregunta_api
    frio["demora"] = 0.5                                   # la carga del SDK, lenta
    monkeypatch.setattr(os_pregunta_api, "_PLAZO_MODERACION_S", 0.3)
    r = pedir(ia)
    assert r.status_code == 200, r.text
    assert frio["veces"] == 1


def test_la_moderacion_lenta_si_falla_cerrado(ia, frio, monkeypatch):
    import asyncio
    from server import os_pregunta_api

    async def lenta(texto, **kw):
        await asyncio.sleep(1)
        return moderacion.Veredicto(permitido=True)
    monkeypatch.setattr(moderacion, "revisar", lenta)
    monkeypatch.setattr(os_pregunta_api, "_PLAZO_MODERACION_S", 0.2)
    r = pedir(ia)
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_el_log_dice_cuanto_tardo_solo_numeros(ia, frio, caplog):
    with caplog.at_level(logging.INFO):
        pedir(ia, "¿Cómo le explico a Claude mi negocio de pasteles veganos?")
    lineas = [r.getMessage() for r in caplog.records if "moderación ·" in r.getMessage()]
    assert len(lineas) == 1
    assert re.fullmatch(r"pregunta: moderación · calentar_ms=\d+ · moderacion_ms=\d+", lineas[0])
    assert "pasteles" not in caplog.text


def test_si_la_moderacion_no_responde_el_log_trae_los_numeros(ia, frio, monkeypatch, caplog):
    async def rota(texto, **kw):
        raise RuntimeError("eco: " + texto)
    monkeypatch.setattr(moderacion, "revisar", rota)
    with caplog.at_level(logging.INFO):
        r = pedir(ia, "¿Cómo le explico a Claude mi negocio de pasteles veganos?")
    assert r.status_code == 503
    assert re.search(r"la moderación no respondió \(RuntimeError\) · calentar_ms=\d+ · "
                     r"moderacion_ms=\d+", caplog.text)
    assert "pasteles" not in caplog.text


# ---------------------------------------------------------------------------
# GET /estado lo arranca y no lo espera

def test_estado_de_la_pregunta_arranca_el_precalentado_sin_esperarlo(ia, frio, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "prueba")
    frio["demora"] = 1.0
    inicio = time.monotonic()
    r = ia.cliente.get("/api/os/pregunta/estado")
    assert r.status_code == 200 and time.monotonic() - inicio < 0.8
    assert esperar(lambda: frio["veces"] == 1)
    assert esperar(moderacion.caliente)


@pytest.mark.parametrize("caso", ["sin_clave", "apagada"])
def test_estado_de_la_pregunta_no_precalienta_si_no_hace_falta(ia, frio, monkeypatch, caso):
    if caso == "sin_clave":
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OPENAI_API_KEY", "prueba")
        monkeypatch.delenv("AULA_PREGUNTA_IA")
        monkeypatch.delenv("AULA_UMBRALES", raising=False)
    assert ia.cliente.get("/api/os/pregunta/estado").status_code == 200
    time.sleep(0.05)
    assert frio["veces"] == 0 and moderacion._calentado is None


def test_estado_no_se_cae_si_no_puede_arrancar_el_hilo(ia, frio, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "prueba")

    def sin_hilos(*a, **k):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(moderacion, "calentar_en_fondo", sin_hilos)
    assert ia.cliente.get("/api/os/pregunta/estado").status_code == 200


# ---------------------------------------------------------------------------
# COI recibe lo mismo

def test_coi_estado_arranca_el_precalentado(cliente, mundo, frio, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPENAI_API_KEY", "prueba")
    frio["demora"] = 1.0
    inicio = time.monotonic()
    assert cliente.get("/api/coi/estado").status_code == 200
    assert time.monotonic() - inicio < 0.8
    assert esperar(moderacion.caliente)


def test_coi_la_carga_lenta_no_cuenta_en_el_plazo_de_la_moderacion(cliente, mundo, frio,  # noqa: F811
                                                                   monkeypatch):
    from pipeline import coi
    frio["demora"] = 0.5
    monkeypatch.setattr(coi, "PLAZO_MODERACION_S", 0.3)
    r = cliente.post("/api/coi", json={"texto": TEXTO})
    assert r.status_code == 200, r.text
    assert frio["veces"] == 1


# ---------------------------------------------------------------------------
# tools/medir_pregunta.py en la consola de Windows

def test_medir_pregunta_imprime_flechas_en_una_consola_cp1252(monkeypatch):
    from tools import medir_pregunta
    crudo = io.BytesIO()
    consola = io.TextIOWrapper(crudo, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", consola)
    assert medir_pregunta.main(["--solo", "1"]) == 0          # ensayo: no sale nada de la máquina
    consola.flush()
    assert "→".encode("utf-8") in crudo.getvalue()
