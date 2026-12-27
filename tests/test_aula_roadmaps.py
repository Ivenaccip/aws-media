"""Roadmaps A (23 dic 2026): los 4 roadmaps aprobados, su validador y GET /api/os/roadmap/{camino}.

Lo que se fija aquí:

  - El archivo real pasa el validador, entra en la imagen y trae los 4 caminos de caminos.json.
  - HERRAMIENTAS y TIPOS_OBRA son copia de HERR y TipoObra del front (os/src/data/contenido.ts).
  - El validador rechaza cada forma mala: pasos de más o de menos, semana fuera de orden, entrega que
    no va al final o que lleva clase, lección fuera del catálogo o del camino o repetida, herramienta u
    obra desconocida, título largo, minutos raros, liga o título de clase en el archivo.
  - La clase sale del catálogo vivo, no del archivo; `url` es null si la lección no está en línea o la
    liga es el relleno «POR-LLENAR»; `clase` es null en un paso sin clase o si la lección ya no está.
  - «Pregúntale a la clase» usa la misma regla de liga (vacía en lugar de null: su contrato es string).
  - La ruta: 200 con los 16 pasos, 404 `camino_desconocido`, 503 `no_disponible` sin DynamoDB o si
    falla, y el log no lleva nada más que el tipo de error.
"""
from __future__ import annotations

import copy
import json
import logging
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline import aula_catalogo, aula_pregunta, aula_roadmaps
from server import os_roadmap_api

RAIZ = Path(__file__).resolve().parent.parent
CONTENIDO_TS = RAIZ / "os" / "src" / "data" / "contenido.ts"


@pytest.fixture(scope="module")
def lecciones():
    return aula_catalogo.cargar_con_familias()[0]


@pytest.fixture(scope="module")
def caminos():
    return aula_roadmaps.caminos_de()


@pytest.fixture(scope="module")
def reales():
    return json.loads(aula_roadmaps.RUTA.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- el archivo real

def test_el_archivo_real_pasa_el_validador(caminos, lecciones):
    datos = aula_roadmaps.cargar()
    assert list(datos["caminos"]) == list(caminos) == ["desde-cero", "mi-negocio", "vender-ia", "audiencia"]
    assert all(len(p) == aula_roadmaps.PASOS for p in datos["caminos"].values())


def test_entra_en_la_imagen():
    # Sin esto el API no encuentra el archivo en la imagen (media/ no viaja, salvo la lista blanca).
    assert "!media/library/aula/roadmaps.json" in (RAIZ / ".dockerignore").read_text(encoding="utf-8")


def test_herramientas_y_tipos_de_obra_son_copia_del_front():
    ts = CONTENIDO_TS.read_text(encoding="utf-8")
    herr = re.findall(r"\{ cat: '[^']+', t: '([^']+)'", ts)
    tipos = re.search(r"export type TipoObra = ([^;]+);", ts).group(1)
    assert tuple(herr) == aula_roadmaps.HERRAMIENTAS
    assert tuple(re.findall(r"'([^']+)'", tipos)) == aula_roadmaps.TIPOS_OBRA


def test_el_archivo_no_trae_ligas_ni_titulos_de_clase(reales):
    texto = aula_roadmaps.RUTA.read_text(encoding="utf-8")
    assert "http" not in texto.replace(texto[texto.index('"nota"'):texto.index('"caminos"')], "")
    for pasos in reales["caminos"].values():
        assert all(set(p) <= aula_roadmaps.CLAVES for p in pasos)


def test_cada_camino_usa_cursos_que_existen(caminos, lecciones):
    cursos = {l.curso for l in lecciones}
    assert "Edición con IA" in caminos["audiencia"]["cursos"] and "Blotato" not in caminos["audiencia"]["cursos"]
    assert {"Marketing y Creación de Contenido con IA", "Blotato"} <= set(caminos["vender-ia"]["cursos"])
    for c in caminos.values():
        assert set(c["cursos"]) <= cursos, c["id"]


# ---------------------------------------------------------------- el validador

def _valido(lecciones) -> tuple[dict, dict]:
    """Un archivo chico y bueno: 1 camino, 16 pasos con clase, tarea y entrega."""
    cursos = ["Prompting", "Claude 101"]
    ids = [l.id for l in lecciones if l.curso in cursos][:12]
    assert len(ids) == 12
    camino = {"uno": {"id": "uno", "cursos": cursos}}
    pasos, k = [], 0
    for s in range(1, 5):
        for j in range(3):
            pasos.append({"s": s, "leccion": ids[k], "t": f"Paso {k + 1}", "m": 30})
            k += 1
        cuarto = ({"s": s, "ent": True, "t": "Tu entrega", "m": 30, "obra": {"tipo": "Entrega", "t": "Algo"}}
                  if s % 2 else {"s": s, "t": "Guarda tu prompt", "m": 20, "h": "Biblioteca de prompts"})
        pasos.append(cuarto)
    return {"version": 1, "nota": "x", "caminos": {"uno": pasos}}, camino


def _errores(datos, camino, lecciones) -> str:
    return " | ".join(aula_roadmaps.validar(datos, camino, lecciones))


def test_el_archivo_chico_de_prueba_es_valido(lecciones):
    datos, camino = _valido(lecciones)
    assert aula_roadmaps.validar(datos, camino, lecciones) == []


@pytest.mark.parametrize("cambio, espera", [
    (lambda p: p.pop(), "debe tener 16 pasos"),
    (lambda p: p.append(dict(p[-1])), "debe tener 16 pasos"),
    (lambda p: p[4].update(s=1), "«s» debe ser 2"),
    (lambda p: p[0].update(s=True), "«s» debe ser 1"),
    (lambda p: p[2].update(ent=True), "la entrega va al final de su semana"),
    (lambda p: p[3].update(leccion=p[0]["leccion"]), "la entrega no lleva clase"),
    (lambda p: p[3].update(ent=False), "«ent» solo puede ser true"),
    (lambda p: p[1].update(leccion=p[0]["leccion"]), "se repite en el camino"),
    (lambda p: p[1].update(leccion="no-existe-01"), "no está en el catálogo"),
    (lambda p: p[1].update(leccion="flash-02"), "que no es curso del camino"),
    (lambda p: p[7].update(h="Martillo"), "no está en HERR"),
    (lambda p: p[3].update(obra={"tipo": "Video", "t": "Tu video"}), "«obra» debe ser"),
    (lambda p: p[3].update(obra={"tipo": "Entrega"}), "«obra» debe ser"),
    (lambda p: p[0].update(t="x" * 61), "«t» debe ser texto"),
    (lambda p: p[0].update(t=" con espacio"), "«t» debe ser texto"),
    (lambda p: p[0].update(t="con\u200binvisible"), "«t» debe ser texto"),
    (lambda p: p[0].update(m=0), "«m» debe ser un entero"),
    (lambda p: p[0].update(m=True), "«m» debe ser un entero"),
    (lambda p: p[0].update(m=241), "«m» debe ser un entero"),
    (lambda p: p[0].update(url="https://www.skool.com/x"), "campos que no van"),
    (lambda p: p[0].update(titulo="La clase"), "campos que no van"),
    (lambda p: p[7].pop("h"), "un paso es una clase, una tarea con herramienta o la entrega"),
    (lambda p: p[0].update(premio=1), "«premio» solo puede ser true"),
])
def test_el_validador_rechaza(lecciones, cambio, espera):
    datos, camino = _valido(lecciones)
    cambio(datos["caminos"]["uno"])
    assert espera in _errores(datos, camino, lecciones)


def test_los_caminos_deben_ser_los_de_caminos_json(lecciones):
    datos, camino = _valido(lecciones)
    otro = copy.deepcopy(datos)
    otro["caminos"]["dos"] = otro["caminos"]["uno"]
    assert "los caminos deben ser los de caminos.json" in _errores(otro, camino, lecciones)
    vacio = {"version": 1, "nota": "x", "caminos": {}}
    assert "los caminos deben ser los de caminos.json" in _errores(vacio, camino, lecciones)
    assert "«version»" in _errores({**datos, "version": 0}, camino, lecciones)
    assert "{version, nota, caminos}" in _errores({**datos, "extra": 1}, camino, lecciones)


def test_cargar_junta_todos_los_errores(tmp_path, lecciones):
    datos, camino = _valido(lecciones)
    datos["caminos"]["uno"][0]["m"] = 0
    datos["caminos"]["uno"][1]["h"] = "Martillo"
    ruta = tmp_path / "roadmaps.json"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    with pytest.raises(aula_roadmaps.RoadmapsInvalidos, match="«m».*Martillo"):
        aula_roadmaps.cargar(ruta, caminos=camino, lecciones=lecciones)


# ---------------------------------------------------------------- la liga y la clase

@pytest.mark.parametrize("url, sale", [
    ("https://www.skool.com/comunidad/classroom/abcd1234?md=" + "a" * 32, True),
    ("http://ejemplo.com/clase", True),
    ("https://www.skool.com/POR-LLENAR-claude-101-01", False),
    ("https://www.skool.com/por-llenar-x", False),
    ("javascript:alert(1)", False),
    ("ftp://ejemplo.com/x", False),
    ("https://", False),
    ("", False),
    (None, False),
    (12, False),
])
def test_liga_publica(url, sale):
    assert (aula_catalogo.liga_publica(url) is not None) is sale


def test_la_clase_sale_del_catalogo_vivo(reales, lecciones):
    por_id = aula_catalogo.por_id(lecciones)
    paso = next(p for p in reales["caminos"]["mi-negocio"] if p.get("leccion"))
    viva = replace(por_id[paso["leccion"]], titulo="Título de la tabla", url="https://ejemplo.com/viva")
    otras = [l for l in lecciones if l.id != paso["leccion"]] + [viva]
    r = aula_roadmaps.armar("mi-negocio", reales, otras)
    primero = r["pasos"][reales["caminos"]["mi-negocio"].index(paso)]
    assert primero["clase"] == {"leccion_id": viva.id, "titulo": "Título de la tabla", "curso": viva.curso,
                                "url": "https://ejemplo.com/viva", "inicio_s": None}
    assert primero["t"] == paso["t"] and primero["leccion"] == paso["leccion"]


def test_url_null_si_no_esta_en_linea_o_es_relleno_y_clase_null_si_ya_no_existe(reales, lecciones):
    pasos = reales["caminos"]["desde-cero"]
    con_clase = [i for i, p in enumerate(pasos) if p.get("leccion")]
    oculta, borrada = pasos[con_clase[0]]["leccion"], pasos[con_clase[1]]["leccion"]
    vivas = [replace(l, visible=False) if l.id == oculta else l for l in lecciones if l.id != borrada]
    r = aula_roadmaps.armar("desde-cero", reales, vivas)["pasos"]
    assert r[con_clase[0]]["clase"]["url"] is None and r[con_clase[0]]["clase"]["titulo"]
    assert r[con_clase[1]]["clase"] is None
    # claude-101-01 todavía tiene la liga de relleno: sale sin url (paso 9 de «Desde cero»)
    relleno = next(i for i, p in enumerate(pasos) if p.get("leccion") == "claude-101-01")
    assert r[relleno]["clase"]["leccion_id"] == "claude-101-01" and r[relleno]["clase"]["url"] is None
    for i, p in enumerate(pasos):
        if not p.get("leccion"):
            assert r[i]["clase"] is None


def test_camino_que_no_existe(reales, lecciones):
    assert aula_roadmaps.armar("no-existe", reales, lecciones) is None


def test_pregunta_a_la_clase_no_manda_la_liga_de_relleno(lecciones):
    l = aula_catalogo.por_id(lecciones)["claude-101-01"]
    assert "POR-LLENAR" in l.url
    assert aula_pregunta._ficha(l, None)["url"] == ""
    buena = replace(l, url="https://ejemplo.com/clase")
    assert aula_pregunta._ficha(buena, None)["url"] == "https://ejemplo.com/clase"


# ---------------------------------------------------------------- la ruta

@pytest.fixture
def api(monkeypatch, lecciones):
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    monkeypatch.setattr(os_roadmap_api, "_lecciones", lambda: lecciones)
    os_roadmap_api._roadmaps.cache_clear()
    app = FastAPI()
    app.include_router(os_roadmap_api.router)
    yield TestClient(app)
    os_roadmap_api._roadmaps.cache_clear()


@pytest.mark.parametrize("camino", ["desde-cero", "mi-negocio", "vender-ia", "audiencia"])
def test_get_devuelve_los_16_pasos(api, camino):
    r = api.get(f"/api/os/roadmap/{camino}")
    assert r.status_code == 200
    d = r.json()
    assert d["camino"] == camino and d["version"] == 1 and len(d["pasos"]) == 16
    assert [p["s"] for p in d["pasos"]] == [s for s in range(1, 5) for _ in range(4)]
    for p in d["pasos"]:
        assert "clase" in p
        if p["clase"] is not None:
            assert set(p["clase"]) == {"leccion_id", "titulo", "curso", "url", "inicio_s", "palabras"}
            assert p["clase"]["leccion_id"] == p["leccion"]


@pytest.mark.parametrize("camino", ["no-existe", "Desde-Cero", "x" * 41, "a_b"])
def test_camino_desconocido_404(api, camino):
    r = api.get(f"/api/os/roadmap/{camino}")
    assert r.status_code == 404
    assert r.json()["detail"]["codigo"] == "camino_desconocido"
    assert r.json()["detail"]["texto"]


def test_sin_dynamo_503(api, monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "postgres")
    r = api.get("/api/os/roadmap/desde-cero")
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_si_la_tabla_falla_503_y_el_log_solo_lleva_el_tipo(api, monkeypatch, caplog):
    def roto():
        raise RuntimeError("ana@x.com se cayó la tabla")
    monkeypatch.setattr(os_roadmap_api, "_lecciones", roto)
    with caplog.at_level(logging.WARNING, logger="os_roadmap_api"):
        r = api.get("/api/os/roadmap/desde-cero")
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"
    assert "RuntimeError" in caplog.text and "ana@x.com" not in caplog.text


def test_archivo_invalido_en_la_imagen_503(api, monkeypatch):
    def invalido():
        raise aula_roadmaps.RoadmapsInvalidos("x")
    monkeypatch.setattr(aula_roadmaps, "cargar", invalido)
    r = api.get("/api/os/roadmap/desde-cero")
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_la_app_monta_la_ruta_y_pide_sesion():
    from server import app as app_mod
    from server import auth
    assert "/api/os/roadmap/{camino}" in app_mod.app.openapi()["paths"]
    assert not any(r.startswith("/api/os/roadmap") for r in auth.RUTAS_PUBLICAS)
