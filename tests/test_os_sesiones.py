"""Las próximas sesiones en vivo del OS salen del calendario real de Skool (StickyHive `list_events`).

Lo que se fija aquí:

  - Cada evento se limpia: título sin el emoji del principio y sin espacios dobles, inicio y fin en
    UTC (vengan con «-06:00», «-05:00» o «Z»), fin de una hora si no trae. Sin título, sin inicio o
    sin id, no entra. No se guarda la descripción, la portada ni la llamada.
  - `list_events` corre en segundo plano: se pregunta a `get_job` hasta que termina; si falla o no
    termina a tiempo, es un error (nunca una lista vacía que borre el calendario).
  - Si no hay sesiones por venir (vacaciones), se busca 14 y 28 días después.
  - GET /api/os/sesiones guarda en DynamoDB y no vuelve a preguntar a StickyHive en 3 días; lo ya
    pasado se filtra al leer y la que está en vivo cuenta.
  - Un admin fuerza con `?actualizar=1`; a los demás se les ignora.
  - Si StickyHive falla se enseña lo guardado y no se le pregunta en 10 minutos; sin nada guardado,
    503 `sin_calendario`. El log no lleva títulos ni el mensaje de StickyHive.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import aula_stickyhive as sh
from pipeline import comunicacion as com
from pipeline import db
from pipeline import sesiones as ses
from pipeline.dynamo import sesiones as dyn
from server import auth, os_sesiones_api

UTC = timezone.utc


def _ev(id_: str, titulo: str, inicio: str, fin: str | None = None, **extra) -> dict:
    e = {"id": id_, "metadata": {"title": titulo, "description": "Texto largo de la sesión",
                                 "coverImage": "https://assets.example/portada.jpg",
                                 "location": "{\"location_type\":5}", "timezone": "America/Mexico_City"},
         "startTime": inicio, **extra}
    if fin:
        e["endTime"] = fin
    return e


# El calendario como lo dio StickyHive el 18 dic 2026 (viernes), recortado.
CALENDARIO = [
    _ev("producto", "🔨 Clase de Producto", "2026-12-18T20:00:00Z", "2026-12-18T21:00:00Z"),
    _ev("onboarding", "👣Primeros Pasos (Onboarding)", "2026-12-21T18:00:00-06:00", "2026-12-21T19:00:00-06:00"),
    _ev("creando", "🤝 Creando Contigo (Soporte)", "2026-12-22T19:00:00-05:00", "2026-12-22T20:00:00-05:00"),
    _ev("creando", "🤝 Creando Contigo (Soporte)", "2026-12-23T19:00:00-05:00", "2026-12-23T20:00:00-05:00"),
    _ev("zero", "🚀 De Zero a Uno", "2026-12-24T18:00:00-06:00", "2026-12-24T19:00:00-06:00"),
    _ev("marketing", "📢 Marketing  con IA", "2026-12-25T15:00:00-05:00", "2026-12-25T16:00:00-05:00"),
    _ev("onboarding", "👣Primeros Pasos (Onboarding)", "2026-12-28T18:00:00-06:00", "2026-12-28T19:00:00-06:00"),
]


class MCPFalso:
    """Lo mínimo de `ClienteMCP`: `list_events` deja un trabajo en cola y `get_job` lo entrega."""

    def __init__(self, eventos=None, *, por_fecha=None, cola=1, falla=None):
        self.eventos, self.por_fecha, self.cola, self.falla = eventos or [], por_fecha, cola, falla
        self.llamadas: list[tuple[str, dict]] = []
        self._pendiente = 0
        self._lista: list = []

    def herramienta(self, nombre, argumentos):
        self.llamadas.append((nombre, dict(argumentos)))
        if self.falla:
            raise self.falla
        if nombre == "list_events":
            self._lista = (self.por_fecha(argumentos["cal_date"]) if self.por_fecha else self.eventos)
            self._pendiente = self.cola
            if not self.cola:
                return {"count": len(self._lista), "events": self._lista}
            return {"status": "queued", "job_id": "job-1", "tool": "list_events"}
        if nombre == "get_job":
            assert argumentos == {"job_id": "job-1"}
            self._pendiente -= 1
            if self._pendiente > 0:
                return {"job_id": "job-1", "status": "working", "result": None}
            return {"job_id": "job-1", "status": "completed",
                    "result": {"count": len(self._lista), "events": self._lista}}
        raise AssertionError(nombre)

    def cuantas(self, nombre="list_events") -> int:
        return sum(1 for n, _ in self.llamadas if n == nombre)


def _sin_espera(_s):
    return None


# ===========================================================================
# limpiar cada evento

def test_el_titulo_pierde_el_emoji_y_los_espacios_dobles():
    assert ses.titulo_limpio("🤝 Creando Contigo (Soporte)") == "Creando Contigo (Soporte)"
    assert ses.titulo_limpio("👣Primeros Pasos (Onboarding)") == "Primeros Pasos (Onboarding)"
    assert ses.titulo_limpio("📢 Marketing  con IA") == "Marketing con IA"
    assert ses.titulo_limpio("¿Qué sigue? 2026") == "¿Qué sigue? 2026"
    assert ses.titulo_limpio("🎉🎉") == "" and ses.titulo_limpio(None) == ""


@pytest.mark.parametrize("texto, esperado", [
    ("2026-12-21T18:00:00-06:00", datetime(2026, 12, 22, 0, 0, tzinfo=UTC)),
    ("2026-12-22T19:00:00-05:00", datetime(2026, 12, 23, 0, 0, tzinfo=UTC)),
    ("2026-12-18T20:00:00Z", datetime(2026, 12, 18, 20, 0, tzinfo=UTC)),
    ("2026-12-18T20:00:00.5+0000", datetime(2026, 12, 18, 20, 0, tzinfo=UTC)),
    ("2026-12-18 20:00:00", datetime(2026, 12, 18, 20, 0, tzinfo=UTC)),
    ("mañana", None), ("2026-13-40T00:00:00Z", None), (None, None), (1797897600, None),
])
def test_las_fechas_pasan_a_utc(texto, esperado):
    assert ses.instante(texto) == esperado


def test_un_evento_queda_con_lo_que_usa_la_pantalla():
    s = ses.normalizar(CALENDARIO[2])
    assert s == {"id": "creando", "titulo": "Creando Contigo (Soporte)",
                 "inicio": "2026-12-23T00:00:00Z", "fin": "2026-12-23T01:00:00Z"}


def test_sin_fin_dura_una_hora_y_sin_lo_basico_no_entra():
    assert ses.normalizar(_ev("a", "Clase", "2026-12-18T20:00:00Z"))["fin"] == "2026-12-18T21:00:00Z"
    assert ses.normalizar(_ev("a", "Clase", "2026-12-18T20:00:00Z", "2026-12-18T19:00:00Z"))["fin"] \
        == "2026-12-18T21:00:00Z"
    assert ses.normalizar(_ev("a", "🎉", "2026-12-18T20:00:00Z")) is None
    assert ses.normalizar(_ev("a", "Clase", "pronto")) is None
    assert ses.normalizar(_ev("", "Clase", "2026-12-18T20:00:00Z")) is None
    assert ses.normalizar("no es un evento") is None


# ===========================================================================
# el trabajo en segundo plano de StickyHive

def test_espera_el_trabajo_hasta_que_termina():
    mcp = MCPFalso(CALENDARIO, cola=3)
    esperas: list[float] = []
    eventos = ses.resolver(mcp, mcp.herramienta("list_events", {"cal_date": 1}), dormir=esperas.append)
    assert eventos == CALENDARIO
    assert mcp.cuantas("get_job") == 3 and esperas == list(ses.ESPERAS_JOB[:3])


def test_si_el_trabajo_falla_o_no_termina_es_error():
    class Fallido(MCPFalso):
        def herramienta(self, nombre, argumentos):
            if nombre == "get_job":
                return {"job_id": "job-1", "status": "failed", "error": "algo"}
            return super().herramienta(nombre, argumentos)
    mcp = Fallido(CALENDARIO)
    with pytest.raises(ses.SinEventos):
        ses.resolver(mcp, mcp.herramienta("list_events", {"cal_date": 1}), dormir=_sin_espera)

    lento = MCPFalso(CALENDARIO, cola=99)
    with pytest.raises(ses.SinEventos, match="a tiempo"):
        ses.resolver(lento, lento.herramienta("list_events", {"cal_date": 1}), dormir=_sin_espera)

    with pytest.raises(ses.SinEventos):
        ses.resolver(MCPFalso(), {"status": "queued"}, dormir=_sin_espera)


def test_trae_lo_que_viene_ordenado_y_sin_repetir():
    ahora = datetime(2026, 12, 18, 20, 30, tzinfo=UTC)   # la Clase de Producto va en vivo
    mcp = MCPFalso(CALENDARIO + [CALENDARIO[1]] + [_ev("viejo", "Ya pasó", "2026-12-17T18:00:00Z")])
    lista = ses.traer(mcp, ahora, dormir=_sin_espera)
    assert [s["id"] for s in lista] == ["producto", "onboarding", "creando", "creando", "zero",
                                        "marketing", "onboarding"]
    assert mcp.llamadas[0] == ("list_events", {"cal_date": int(ahora.timestamp())})
    assert mcp.cuantas() == 1


def test_si_no_hay_nada_por_venir_busca_mas_adelante():
    """Vacaciones: las dos semanas que vienen están vacías y la siguiente sesión es en enero."""
    ahora = datetime(2026, 12, 18, 22, 0, tzinfo=UTC)
    enero = _ev("onboarding", "👣Primeros Pasos (Onboarding)", "2027-01-11T18:00:00-06:00")
    salto = int(ses.SALTO.total_seconds())
    base_ = int(ahora.timestamp())

    def por_fecha(cal):
        return {base_: [CALENDARIO[0]], base_ + salto: [], base_ + 2 * salto: [enero]}[cal]
    mcp = MCPFalso(por_fecha=por_fecha)
    lista = ses.traer(mcp, ahora, dormir=_sin_espera)
    assert [s["inicio"] for s in lista] == ["2027-01-12T00:00:00Z"]
    assert [a["cal_date"] for n, a in mcp.llamadas if n == "list_events"] == \
        [base_, base_ + salto, base_ + 2 * salto]

    nada = MCPFalso(por_fecha=lambda cal: [])
    assert ses.traer(nada, ahora, dormir=_sin_espera) == []
    assert nada.cuantas() == ses.SALTOS


# ===========================================================================
# GET /api/os/sesiones

@pytest.fixture
def api(os_dynamo, monkeypatch):
    os_dynamo.reloj("2026-12-18 20:30:00+00")
    estado = {"mcp": MCPFalso(CALENDARIO), "admin": False}
    monkeypatch.setattr(com, "cliente", lambda: estado["mcp"])
    monkeypatch.setattr(auth, "es_admin", lambda: estado["admin"])
    monkeypatch.setattr(ses.time, "sleep", _sin_espera)
    app = FastAPI()
    app.include_router(os_sesiones_api.router)

    class Api:
        pass
    a = Api()
    a.c, a.dyn, a.estado = TestClient(app), os_dynamo, estado
    return a


def _detalle(r) -> dict:
    d = r.json()["detail"]
    assert {"codigo", "texto"} <= set(d)
    return d


def test_la_primera_visita_trae_y_guarda(api):
    r = api.c.get("/api/os/sesiones")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, max-age=300"
    cuerpo = r.json()
    assert cuerpo["actualizado_en"] == "2026-12-18T20:30:00Z"
    assert len(cuerpo["sesiones"]) == os_sesiones_api.MAX
    assert cuerpo["sesiones"][0] == {"id": "producto", "titulo": "Clase de Producto",
                                     "inicio": "2026-12-18T20:00:00Z", "fin": "2026-12-18T21:00:00Z"}
    guardado = dyn.leer()
    assert len(guardado["sesiones"]) == 7 and guardado["fallo_en"] is None
    fila = api.dyn.tabla("sistema").get_item(Key={"pk": "SESIONES", "sk": "CALENDARIO"})["Item"]
    assert "Texto largo" not in fila["sesiones"] and "portada" not in fila["sesiones"]


def test_en_tres_dias_no_vuelve_a_preguntar_y_filtra_lo_pasado(api):
    api.c.get("/api/os/sesiones")
    api.dyn.reloj("2026-12-21 12:00:00+00")      # 2 días y medio después
    r = api.c.get("/api/os/sesiones")
    assert api.estado["mcp"].cuantas() == 1
    assert [s["id"] for s in r.json()["sesiones"]][:2] == ["onboarding", "creando"]

    api.dyn.reloj("2026-12-21 20:30:00+00")      # 3 días justos
    api.estado["mcp"] = MCPFalso(CALENDARIO[3:])
    r = api.c.get("/api/os/sesiones")
    assert api.estado["mcp"].cuantas() == 1
    assert r.json()["actualizado_en"] == "2026-12-21T20:30:00Z"
    assert r.json()["sesiones"][0]["inicio"] == "2026-12-24T00:00:00Z"


def test_un_admin_fuerza_y_los_demas_no(api):
    api.c.get("/api/os/sesiones")
    r = api.c.get("/api/os/sesiones?actualizar=1")
    assert api.estado["mcp"].cuantas() == 1 and r.headers["cache-control"] == "private, max-age=300"

    api.estado["admin"] = True
    r = api.c.get("/api/os/sesiones?actualizar=1")
    assert r.status_code == 200 and api.estado["mcp"].cuantas() == 2
    assert r.headers["cache-control"] == "no-store"


def test_si_stickyhive_falla_se_ensena_lo_guardado_y_espera(api, caplog):
    api.c.get("/api/os/sesiones")
    api.dyn.reloj("2026-12-22 12:00:00+00")
    api.estado["mcp"] = MCPFalso(falla=sh.ErrorPost("StickyHive respondió 500: Creando Contigo secreto"))
    with caplog.at_level(logging.INFO):
        r = api.c.get("/api/os/sesiones")
    assert r.status_code == 200 and r.json()["actualizado_en"] == "2026-12-18T20:30:00Z"
    assert r.json()["sesiones"][0]["inicio"] == "2026-12-23T00:00:00Z"
    nuestro = "\n".join(r.getMessage() for r in caplog.records if r.name == "os_sesiones_api")
    assert "ErrorPost" in nuestro
    for prohibido in ("Creando", "secreto", "Producto", "500"):
        assert prohibido not in nuestro

    api.dyn.reloj("2026-12-22 12:09:00+00")       # dentro de los 10 minutos: no pregunta
    api.c.get("/api/os/sesiones")
    assert api.estado["mcp"].cuantas() == 1
    api.dyn.reloj("2026-12-22 12:10:00+00")
    api.estado["mcp"] = MCPFalso(CALENDARIO[4:])
    r = api.c.get("/api/os/sesiones")
    assert api.estado["mcp"].cuantas() == 1 and r.json()["actualizado_en"] == "2026-12-22T12:10:00Z"
    assert dyn.leer()["fallo_en"] is None


def test_sin_nada_guardado_y_sin_stickyhive_no_hay_aviso(api, monkeypatch):
    def sin_clave():
        raise com.SinClave("Falta STICKYHIVE_API_KEY")
    monkeypatch.setattr(com, "cliente", sin_clave)
    r = api.c.get("/api/os/sesiones")
    assert r.status_code == 503 and _detalle(r)["codigo"] == "sin_calendario"
    assert r.headers["cache-control"] == "no-store"

    api.estado["admin"] = True
    r = api.c.get("/api/os/sesiones?actualizar=1")
    assert r.status_code == 503 and _detalle(r)["codigo"] == "sin_stickyhive"


def test_el_admin_que_fuerza_ve_por_que_fallo(api):
    api.estado["admin"] = True
    api.estado["mcp"] = MCPFalso(falla=sh.SinAcceso("StickyHive rechazó la clave (401)"))
    r = api.c.get("/api/os/sesiones?actualizar=1")
    assert _detalle(r)["codigo"] == "stickyhive_sin_acceso"
    api.estado["mcp"] = MCPFalso(falla=sh.ErrorPost("StickyHive no respondió (Timeout)"))
    r = api.c.get("/api/os/sesiones?actualizar=1")
    assert _detalle(r)["codigo"] == "stickyhive_no_responde"


def test_sin_dynamo_no_disponible(api, monkeypatch):
    monkeypatch.setattr(db, "os_backend", lambda: "json")
    r = api.c.get("/api/os/sesiones")
    assert r.status_code == 503 and _detalle(r)["codigo"] == "no_disponible"


def test_la_ruta_pide_sesion_y_esta_en_la_app():
    from pathlib import Path

    from server.app import app
    assert "get" in app.openapi()["paths"]["/api/os/sesiones"]
    fuente = (Path(__file__).resolve().parent.parent / "server" / "app.py").read_text(encoding="utf-8")
    assert fuente.index("include_router(os_sesiones_router)") < fuente.index('app.mount("/"')
    assert "/api/os/sesiones" not in auth.RUTAS_PUBLICAS
    assert "/api/os/sesiones".startswith(auth.PREFIJOS_PROTEGIDOS)
    assert not "/api/os/sesiones".startswith(auth.PREFIJOS_PUBLICOS)


def test_la_vigencia_es_de_tres_dias():
    """Decisión del dueño (18 dic 2026). Si cambia, que cambie aquí a propósito."""
    assert ses.VIGENCIA == timedelta(days=3) and ses.REINTENTO == timedelta(minutes=10)
