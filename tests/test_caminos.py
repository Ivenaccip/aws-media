"""media/library/aula/caminos.json: los caminos del OS → cursos del Aula y temas de sus 4 semanas
(decisión del dueño, 12 dic 2026). Lo leen el OS (copia en os/src/data/caminos.json) y la
temporada del RAG (R6)."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline import aula_catalogo

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RAIZ / "media" / "library" / "aula" / "caminos.json"
COPIA_OS = RAIZ / "os" / "src" / "data" / "caminos.json"
TUTORIAL = {"Empieza aquí", "Onboarding", "Onboarding Pro NEO"}


def _caminos() -> list[dict]:
    datos = json.loads(FUENTE.read_text(encoding="utf-8"))
    assert datos["version"] == 1
    return datos["caminos"]


def test_la_copia_del_os_es_identica():
    assert COPIA_OS.read_bytes() == FUENTE.read_bytes(), (
        "os/src/data/caminos.json tiene que ser copia exacta de media/library/aula/caminos.json")


def test_entra_en_la_imagen():
    # Sin esto, las pruebas de la imagen no lo encuentran y la temporada del RAG tampoco.
    assert "!media/library/aula/caminos.json" in (RAIZ / ".dockerignore").read_text(encoding="utf-8")


def test_ids_y_nombres_unicos():
    caminos = _caminos()
    assert [c["id"] for c in caminos] == ["desde-cero", "mi-negocio", "vender-ia", "audiencia"]
    assert len({c["nombre"] for c in caminos}) == len(caminos)


def test_los_cursos_existen_en_el_catalogo_y_ninguno_es_del_tutorial():
    lecciones, _ = aula_catalogo.cargar_con_familias()
    cursos = {l.curso for l in lecciones}
    for c in _caminos():
        faltan = [x for x in c["cursos"] if x not in cursos]
        assert not faltan, f"{c['id']}: cursos que no están en el catálogo: {faltan}"
        assert not TUTORIAL & set(c["cursos"]), c["id"]
        assert len(set(c["cursos"])) == len(c["cursos"]), c["id"]


def test_fundamentos_va_primero_en_todos():
    _, familias = aula_catalogo.cargar_con_familias()
    fundamentos = [list(f.cursos) for f in familias if f.primero]
    assert len(fundamentos) == 1
    base = fundamentos[0]
    for c in _caminos():
        assert c["cursos"][:len(base)] == base, c["id"]
        assert len(c["cursos"]) > len(base), c["id"]


def test_cuatro_semanas_con_tema():
    for c in _caminos():
        assert len(c["semanas"]) == 4, c["id"]
        assert all(isinstance(t, str) and t.strip() == t and 0 < len(t) <= 40 for t in c["semanas"]), c["id"]
