"""OS·43.2 — «Pregúntale a la clase»: `pipeline/aula_pregunta.py`, el tope diario en DynamoDB
(`pipeline/dynamo/pregunta.py`) y el API (`server/os_pregunta_api.py`).

Pinecone, la moderación y el catálogo van con dobles; DynamoDB con moto (`os_dynamo`). Sin red."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import aula_pregunta, db, moderacion
from pipeline.aula_catalogo import Familia, Leccion
from pipeline.aula_trozos import MARCA_CONTEXTO
from pipeline.buscador import Hallazgo
from pipeline.dynamo import costos
from pipeline.dynamo import pregunta as estado_dynamo
from server import os_pregunta_api

U = aula_pregunta.Umbrales(parcial=0.3, alta=0.7)

LECCIONES = [
    Leccion("cl-01", "Claude 101", 1, "Qué es Claude", "https://loom.example/cl-01"),
    Leccion("cl-02", "Claude 101", 2, "Darle contexto", "https://loom.example/cl-02"),
    Leccion("cl-03", "Claude 101", 3, "Proyectos", "https://loom.example/cl-03"),
    Leccion("mk-01", "Marketing v2.0", 1, "Ganchos", "https://loom.example/mk-01"),
    Leccion("pr-01", "Prompting", 1, "El primer prompt", "https://loom.example/pr-01"),
    Leccion("oc-01", "Claude 101", 9, "Oculta", "https://loom.example/oc-01", visible=False),
]
FAMILIAS = [Familia("Academia de Fundamentos", ("Prompting",), primero=True),
            Familia("Claude", ("Claude 101",)), Familia("Marketing", ("Marketing v2.0",))]

LARGO = ("Para darle contexto a Claude empieza por decirle quién eres, qué quieres lograr y "
         "qué ya intentaste; luego pega los documentos que importan y pídele que pregunte antes.")


def trozo(leccion, n, puntaje, inicio=None, fin=None, cuerpo="lo que se dijo en la clase"):
    return Hallazgo(f"{leccion}#v#{n}", leccion, puntaje, inicio, fin,
                    f"Curso · Lección\n{MARCA_CONTEXTO}línea generada\n{cuerpo}")


def resumen(leccion, puntaje):
    return Hallazgo(f"{leccion}#r#0", leccion, puntaje, None, None,
                    "Curso · Lección\nresumen de la lección entera")


# ---------------------------------------------------------------------------
# umbrales y fragmento

def test_sin_umbrales_esta_apagada():
    assert aula_pregunta.umbrales("") is None
    assert aula_pregunta.umbrales("  ") is None


def test_umbrales_se_leen_parcial_y_alta():
    assert aula_pregunta.umbrales("0.3,0.7") == U
    assert aula_pregunta.umbrales(" 0.5 , 0.5 ") == aula_pregunta.Umbrales(0.5, 0.5)


@pytest.mark.parametrize("valor", ["0.3", "a,b", "0.7,0.3", "0,0.5", "0.3,1.2", "0.1,0.2,0.3"])
def test_umbrales_mal_escritos_no_se_adivinan(valor):
    with pytest.raises(aula_pregunta.UmbralesInvalidos):
        aula_pregunta.umbrales(valor)


def test_fragmento_es_lo_que_se_dijo_cortado_en_palabra():
    f = aula_pregunta.fragmento(trozo("cl-02", 1, 0.9, cuerpo=LARGO))
    assert "contexto" in f and "línea generada" not in f and "Curso" not in f
    assert len(f) <= aula_pregunta.LARGO_FRAGMENTO + 1 and f.endswith("…")
    assert not f[:-1].endswith(" ")
    corto = aula_pregunta.fragmento(trozo("cl-02", 1, 0.9, cuerpo="dile quién eres"))
    assert corto == "dile quién eres"


# ---------------------------------------------------------------------------
# responder: la forma del contrato

def test_respuesta_alta_con_mejor_otras_ruta_y_antes():
    hallazgos = [trozo("cl-03", 1, 0.95, 300, 330, LARGO), trozo("cl-03", 2, 0.5, 340, 360),
                 trozo("mk-01", 1, 0.4, 10, 40), trozo("cl-01", 1, 0.1, 0, 20)]
    r = aula_pregunta.responder(hallazgos, LECCIONES, FAMILIAS, U)
    assert set(r) == {"cobertura", "mejor", "otras", "ruta", "antes"}
    assert r["cobertura"] == "alta"
    assert r["mejor"] == {"leccion_id": "cl-03", "titulo": "Proyectos",
                          "url": "https://loom.example/cl-03", "inicio_s": 300,
                          "fragmento": aula_pregunta.fragmento(hallazgos[0])}
    assert r["otras"] == [{"leccion_id": "mk-01", "titulo": "Ganchos",
                           "url": "https://loom.example/mk-01", "inicio_s": 10}]
    assert [p["leccion_id"] for p in r["ruta"]] == ["cl-03", "mk-01"]   # cl-01 no pasa el corte
    p = r["ruta"][0]
    assert (p["familia"], p["curso"], p["orden"]) == ("Claude", "Claude 101", 3)
    assert p["tramos"] == [{"inicio_s": 300, "fin_s": 360,
                            "fragmento": aula_pregunta.fragmento(hallazgos[0])}]
    assert r["antes"] == {"leccion_id": "cl-02", "orden": 2, "titulo": "Darle contexto",
                          "url": "https://loom.example/cl-02"}


def test_cobertura_parcial_entre_los_dos_umbrales():
    r = aula_pregunta.responder([trozo("cl-02", 1, 0.5, 60, 90)], LECCIONES, FAMILIAS, U)
    assert r["cobertura"] == "parcial" and r["mejor"]["leccion_id"] == "cl-02"


def test_ninguna_no_muestra_nada():
    r = aula_pregunta.responder([trozo("cl-02", 1, 0.29, 60, 90)], LECCIONES, FAMILIAS, U)
    assert r == {"cobertura": "ninguna", "mejor": None, "otras": [], "ruta": [], "antes": None}
    assert aula_pregunta.responder([], LECCIONES, FAMILIAS, U)["cobertura"] == "ninguna"


def test_por_resumen_el_minuto_sale_de_su_mejor_trozo():
    hallazgos = [resumen("cl-02", 0.9), trozo("cl-02", 4, 0.2, 120, 150, "minuto real")]
    r = aula_pregunta.responder(hallazgos, LECCIONES, FAMILIAS, U)
    assert r["mejor"]["inicio_s"] == 120 and r["mejor"]["fragmento"] == "minuto real"
    assert "resumen" not in r["mejor"]["fragmento"]


def test_solo_resumen_va_sin_minuto_ni_fragmento():
    r = aula_pregunta.responder([resumen("cl-02", 0.9)], LECCIONES, FAMILIAS, U)
    assert r["mejor"]["inicio_s"] is None and r["mejor"]["fragmento"] == ""
    assert r["ruta"][0]["tramos"] == []


def test_lecciones_ocultas_o_fuera_del_catalogo_no_salen():
    hallazgos = [trozo("oc-01", 1, 0.99, 0, 10), trozo("borrada", 1, 0.98, 0, 10),
                 trozo("cl-02", 1, 0.5, 0, 10)]
    r = aula_pregunta.responder(hallazgos, LECCIONES, FAMILIAS, U)
    assert r["mejor"]["leccion_id"] == "cl-02"
    assert {p["leccion_id"] for p in r["ruta"]} == {"cl-02"}


def test_fundamentos_va_primero_en_la_ruta():
    hallazgos = [trozo("cl-02", 1, 0.9, 0, 10), trozo("pr-01", 1, 0.4, 0, 10)]
    r = aula_pregunta.responder(hallazgos, LECCIONES, FAMILIAS, U)
    assert [p["leccion_id"] for p in r["ruta"]] == ["pr-01", "cl-02"]
    assert r["ruta"][0]["familia"] == "Academia de Fundamentos"


def test_antes_no_se_repite_si_ya_va_en_la_ruta():
    hallazgos = [trozo("cl-02", 1, 0.9, 0, 10), trozo("cl-01", 1, 0.5, 0, 10)]
    assert aula_pregunta.responder(hallazgos, LECCIONES, FAMILIAS, U)["antes"] is None


def test_otras_tiene_tope():
    lecciones = [Leccion(f"x-{i}", "Claude 101", i, f"L{i}", f"https://x/{i}") for i in range(1, 9)]
    hallazgos = [trozo(f"x-{i}", 1, 0.9 - i / 100, 0, 10) for i in range(1, 9)]
    r = aula_pregunta.responder(hallazgos, lecciones, [], U)
    assert len(r["otras"]) == aula_pregunta.MAX_OTRAS


# ---------------------------------------------------------------------------
# el tope diario en DynamoDB

def test_tope_diario_suma_hasta_el_tope(os_dynamo):
    assert estado_dynamo.pregunta_estado("u1")["usos"] == 0
    for n in range(1, 4):
        assert estado_dynamo.pregunta_sumar("u1", 3)["usos"] == n
    assert estado_dynamo.pregunta_sumar("u1", 3) is None
    assert estado_dynamo.pregunta_estado("u1")["usos"] == 3
    assert estado_dynamo.pregunta_estado("u2")["usos"] == 0       # por persona


def test_tope_diario_se_renueva_a_la_medianoche_de_mexico(os_dynamo):
    os_dynamo.reloj("2026-12-09 05:59:00+00")                     # 23:59 del 8 en México
    estado_dynamo.pregunta_sumar("u1", 2)
    estado_dynamo.pregunta_sumar("u1", 2)
    assert estado_dynamo.pregunta_sumar("u1", 2) is None
    est = estado_dynamo.pregunta_estado("u1")
    assert est["renueva_en_s"] == 60 and est["se_renueva"].endswith("T00:00:00-06:00")
    os_dynamo.reloj("2026-12-09 06:00:01+00")                     # 00:00:01 del 9
    assert estado_dynamo.pregunta_estado("u1")["usos"] == 0
    assert estado_dynamo.pregunta_sumar("u1", 2)["usos"] == 1


# ---------------------------------------------------------------------------
# el API

class MotorFalso:
    def __init__(self, hallazgos=None, error=None):
        self.hallazgos = hallazgos if hallazgos is not None else [trozo("cl-02", 1, 0.9, 60, 90)]
        self.error = error
        self.llamadas = []

    def buscar(self, consulta, *, lecciones, k, rerank):
        self.llamadas.append({"consulta": consulta, "lecciones": list(lecciones), "k": k,
                              "rerank": rerank})
        if self.error:
            raise self.error
        return self.hallazgos


@pytest.fixture
def api(os_dynamo, monkeypatch):
    monkeypatch.setenv("PINECONE_API_KEY", "prueba")
    monkeypatch.setenv("AULA_UMBRALES", "0.3,0.7")
    monkeypatch.setattr(db, "usuario_actual", lambda: "u1")
    os_pregunta_api._catalogo.cache_clear()
    monkeypatch.setattr(os_pregunta_api, "_catalogo", lambda: (LECCIONES, FAMILIAS))
    motor = MotorFalso()
    monkeypatch.setattr(os_pregunta_api, "_motor", lambda: motor)
    eventos = []

    async def revisar(texto, **kw):
        eventos.append(("moderar", kw))
        return api.veredicto
    monkeypatch.setattr(moderacion, "revisar", revisar)
    monkeypatch.setattr(costos, "sumar", lambda h, u, usd: eventos.append(("costo", h, u, usd)) or True)

    app = FastAPI()
    app.include_router(os_pregunta_api.router)

    class Api:
        pass
    api = Api()
    api.cliente, api.motor, api.eventos, api.dyn = TestClient(app), motor, eventos, os_dynamo
    api.veredicto = moderacion.Veredicto(permitido=True)
    return api


def pedir(api, texto="¿Cómo le doy contexto a Claude?"):
    return api.cliente.post("/api/os/pregunta", json={"texto": texto})


def detalle(r):
    d = r.json()["detail"]
    assert isinstance(d, dict) and {"codigo", "texto"} <= set(d)
    return d


def test_camino_feliz(api):
    r = pedir(api)
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["cobertura"] == "alta" and c["mejor"]["leccion_id"] == "cl-02"
    assert (c["tope"], c["usos"], c["quedan"]) == (20, 1, 19)
    assert {"ruta", "antes", "otras", "renueva_en_s", "se_renueva"} <= set(c)
    assert r.headers["cache-control"] == "no-store"
    # busca solo lo visible, con k y rerank del contrato
    llamada = api.motor.llamadas[0]
    assert "oc-01" not in llamada["lecciones"] and "cl-02" in llamada["lecciones"]
    assert (llamada["k"], llamada["rerank"]) == (aula_pregunta.K, aula_pregunta.RERANK)
    # moderada sin trazas y falla cerrado; el costo va sin precio
    assert api.eventos[0] == ("moderar", {"falla_cerrado": True, "sin_trazas": True})
    assert api.eventos[-1] == ("costo", "pregunta", "u1", None)
    assert estado_dynamo.pregunta_estado("u1")["usos"] == 1


def test_sin_respuesta_no_gasta_un_uso_pero_si_anota_el_costo(api):
    api.motor.hallazgos = [trozo("cl-02", 1, 0.1, 0, 10)]
    r = pedir(api)
    assert r.status_code == 200 and r.json()["cobertura"] == "ninguna"
    assert r.json()["usos"] == 0
    assert ("costo", "pregunta", "u1", None) in api.eventos


def test_estado(api):
    pedir(api)
    c = api.cliente.get("/api/os/pregunta/estado").json()
    assert (c["usos"], c["quedan"], c["encendida"]) == (1, 19, True)


@pytest.mark.parametrize("cuerpo", [{"texto": "corto"}, {"texto": "x" * 501}, {"texto": 5},
                                    {}, [], {"texto": "hola\x00 mundo largo"}])
def test_texto_invalido(api, cuerpo):
    r = api.cliente.post("/api/os/pregunta", json=cuerpo)
    assert r.status_code == 422 and detalle(r)["codigo"] == "texto_invalido"
    assert api.motor.llamadas == [] and api.eventos == []


def test_cuerpo_roto(api):
    r = api.cliente.post("/api/os/pregunta", content=b"{no es json",
                         headers={"content-type": "application/json"})
    assert detalle(r)["codigo"] == "texto_invalido"


@pytest.mark.parametrize("quitar", ["AULA_UMBRALES", "PINECONE_API_KEY"])
def test_apagada_sin_umbrales_o_sin_clave(api, monkeypatch, quitar):
    monkeypatch.delenv(quitar)
    r = pedir(api)
    assert r.status_code == 503 and detalle(r)["codigo"] == "no_disponible"
    assert api.motor.llamadas == [] and api.eventos == []
    assert api.cliente.get("/api/os/pregunta/estado").json()["encendida"] is False


def test_umbrales_mal_escritos_la_apagan(api, monkeypatch):
    monkeypatch.setenv("AULA_UMBRALES", "0.9,0.1")
    assert detalle(pedir(api))["codigo"] == "no_disponible"


def test_sin_dynamo_no_disponible(api, monkeypatch):
    monkeypatch.delenv("OS_BACKEND")
    assert detalle(pedir(api))["codigo"] == "no_disponible"


def test_sin_clases(api, monkeypatch):
    monkeypatch.setattr(os_pregunta_api, "_catalogo", lambda: ([LECCIONES[-1]], []))
    r = pedir(api)
    assert r.status_code == 503 and detalle(r)["codigo"] == "sin_clases"


def test_tope_diario_antes_de_moderar_y_buscar(api):
    for _ in range(20):
        estado_dynamo.pregunta_sumar("u1", 20)
    r = pedir(api)
    assert r.status_code == 429
    d = detalle(r)
    assert d["codigo"] == "tope_diario" and (d["usos"], d["quedan"]) == (20, 0)
    assert api.motor.llamadas == [] and api.eventos == []


def test_tope_alcanzado_mientras_buscaba_no_entrega(api, monkeypatch):
    monkeypatch.setattr(estado_dynamo, "pregunta_sumar", lambda u, t: None)
    r = pedir(api)
    assert r.status_code == 429 and detalle(r)["codigo"] == "tope_diario"
    assert "mejor" not in r.text
    assert ("costo", "pregunta", "u1", None) in api.eventos     # la búsqueda se pagó igual


def test_moderacion_rechaza_sin_repetir_la_pregunta(api):
    texto = "¿Cómo le doy contexto a Claude para algo prohibido?"
    api.veredicto = moderacion.Veredicto(permitido=False, motivo=f"El texto «{texto}» no pasa")
    r = pedir(api, texto)
    assert r.status_code == 422 and detalle(r)["codigo"] == "rechazado"
    assert texto not in r.text
    assert api.motor.llamadas == []


def test_moderacion_caida_falla_cerrado(api):
    api.veredicto = moderacion.Veredicto(permitido=False, caido=True)
    r = pedir(api)
    assert r.status_code == 503 and detalle(r)["codigo"] == "no_disponible"
    assert api.motor.llamadas == []


def test_pinecone_falla_sin_filtrar_el_error(api):
    api.motor.error = RuntimeError("api key pcsk_secreta inválida")
    r = pedir(api)
    assert r.status_code == 503 and detalle(r)["codigo"] == "no_disponible"
    assert "pcsk" not in r.text
    assert estado_dynamo.pregunta_estado("u1")["usos"] == 0


def test_estado_falla_cerrado(api, monkeypatch):
    def roto(u):
        raise RuntimeError("DynamoDB no responde")
    monkeypatch.setattr(estado_dynamo, "pregunta_estado", roto)
    r = pedir(api)
    assert r.status_code == 503 and "DynamoDB" not in r.text
    assert api.motor.llamadas == []


def test_el_router_esta_montado_y_protegido():
    from server import auth
    from server.app import app
    rutas = app.openapi()["paths"]
    assert "post" in rutas["/api/os/pregunta"] and "get" in rutas["/api/os/pregunta/estado"]
    fuente = (Path(__file__).resolve().parent.parent / "server" / "app.py").read_text(encoding="utf-8")
    assert fuente.index("include_router(os_pregunta_router)") < fuente.index('app.mount("/"')
    assert "/api/os/pregunta".startswith(auth.PREFIJOS_PROTEGIDOS)
    assert not "/api/os/pregunta".startswith(auth.PREFIJOS_PUBLICOS)


def test_las_claves_viajan_a_ssm():
    from tools import ssm_env
    assert {"PINECONE_API_KEY", "AULA_UMBRALES"} <= set(ssm_env.CLAVES)
    assert "PINECONE_API_KEY" not in ssm_env.SOLO_PROD
