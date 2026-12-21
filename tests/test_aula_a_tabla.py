"""G2 (docs/AULA-GRABACIONES.md, C-D1): el catálogo del Aula pasa a la tabla `clases` y «Pregúntale a
la clase» lo lee de ahí. La herramienta es tools/aula_a_tabla.py; la tabla, el DynamoDB falso de moto."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import aula_a_tabla  # noqa: E402

from pipeline import aula_catalogo, db  # noqa: E402
from server import os_pregunta_api  # noqa: E402

pytest.importorskip("moto")

CATALOGO = {
    "version": 1,
    "familias": [{"nombre": "Academia de Fundamentos", "primero": True, "cursos": ["Prompting"]},
                 {"nombre": "Claude", "cursos": ["Claude 101"]}],
    "lecciones": [
        {"id": "prompting-01", "curso": "Prompting", "orden": 1, "titulo": "Qué es un prompt",
         "url": "https://www.skool.com/POR-LLENAR-prompting-01", "archivo": "Prompting/P_1.mp4"},
        {"id": "prompting-02", "curso": "Prompting", "orden": 2, "titulo": "Contexto",
         "url": "https://www.skool.com/POR-LLENAR-prompting-02", "archivo": "Prompting/P_2.mp4"},
        {"id": "claude-101-01", "curso": "Claude 101", "orden": 1, "titulo": "Bienvenida",
         "url": "https://www.skool.com/c101-1", "archivo": "Claude 101/C_1.mp4", "visible": False},
    ],
}
LOOM = {"version": 1, "carpetas": {"Prompting": "ari:carpeta"},
        "videos": {"Prompting/P_1.mp4": {"ari": "ari:loom:1", "url": "https://www.loom.com/share/uno",
                                         "carpeta": "ari:carpeta", "visibilidad": "PUBLIC",
                                         "titulo": "Prompting · 1. Qué es un prompt"}}}


@pytest.fixture
def d(os_dynamo):
    from pipeline.dynamo import clases as clases_d
    return clases_d


@pytest.fixture
def archivos(tmp_path):
    cat, loom = tmp_path / "catalogo.json", tmp_path / "loom.json"
    cat.write_text(json.dumps(CATALOGO, ensure_ascii=False), encoding="utf-8")
    loom.write_text(json.dumps(LOOM), encoding="utf-8")
    trans = tmp_path / "transcripts"
    trans.mkdir()
    (trans / "prompting-02.canonical.json").write_text(json.dumps({"source": {"duration": 754.2}}))
    return cat, loom, trans


def importar(d, archivos, loom_estado=None):
    cat, loom, trans = archivos
    lecciones, familias = aula_catalogo.cargar_con_familias(cat)
    estado = loom_estado if loom_estado is not None else json.loads(loom.read_text())
    pasos = aula_a_tabla.planear(lecciones, estado, d.lecciones_del_aula())
    return pasos, aula_a_tabla.aplicar(pasos, familias, d, transcripts=trans)


def _por_leccion(d) -> dict:
    return {f["leccion_id"]: f for f in d.lecciones_del_aula()}


# ---------------------------------------------------------------------------
# el plan y la escritura

def test_el_id_de_cada_leccion_del_catalogo_real_es_fijo_unico_y_valido():
    lecciones = aula_catalogo.cargar()
    ids = [aula_a_tabla.id_de(l.id) for l in lecciones]
    assert len(set(ids)) == len(lecciones)
    assert all(re.fullmatch(r"cl-[0-9a-f]{8}", i) for i in ids)
    assert ids == [aula_a_tabla.id_de(l.id) for l in lecciones]
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{8,64}", aula_a_tabla.clave_de(l.id)) for l in lecciones)


def test_importa_cada_leccion_en_linea_con_su_liga_de_loom_y_sin_post(d, archivos):
    pasos, hecho = importar(d, archivos)
    assert [p.accion for p in pasos] == ["crear"] * 3
    assert hecho["creadas"] == 3 and hecho["familias_escritas"] == 1
    filas = _por_leccion(d)
    uno = filas["prompting-01"]
    assert uno["id"] == aula_a_tabla.id_de("prompting-01") and uno["clave"] == "aula-prompting-01"
    assert (uno["curso"], uno["numero"], uno["origen"], uno["estado"]) == ("Prompting", 1, "liga", "lista")
    assert uno["publicada"] is True and uno["post"] == {"estado": "omitido"}
    assert uno["liga"] == "https://www.loom.com/share/uno"
    assert uno["loom"] == {"ari": "ari:loom:1", "url": "https://www.loom.com/share/uno",
                           "carpeta": "ari:carpeta", "visibilidad": "PUBLIC"}
    assert uno["archivo"] == "Prompting/P_1.mp4" and uno["creado_por"] == "import-catalogo"
    assert filas["prompting-02"]["liga"].endswith("POR-LLENAR-prompting-02")
    assert filas["prompting-02"]["duracion_s"] == 754.2 and "loom" not in filas["prompting-02"]
    assert filas["claude-101-01"]["publicada"] is False
    assert d.familias_leer()[0] == {"nombre": "Academia de Fundamentos", "cursos": ["Prompting"],
                                    "primero": True}
    assert d.historial(uno["id"])[0]["accion"] == "importar"


def test_volver_a_correr_no_duplica_ni_pisa_las_familias(d, archivos):
    importar(d, archivos)
    d.familias_guardar([{"nombre": "Otra", "cursos": ["Prompting"]}])     # la cambió el admin
    pasos, hecho = importar(d, archivos)
    assert {p.accion for p in pasos} == {"igual"}
    assert hecho["igual"] == 3 and "creadas" not in hecho and hecho["familias_ya_estaban"] == 1
    assert len(d.lecciones_del_aula()) == 3
    assert d.familias_leer() == [{"nombre": "Otra", "cursos": ["Prompting"]}]


def test_una_liga_nueva_de_loom_se_actualiza_y_sin_loom_no_se_pisa_la_del_admin(d, archivos):
    importar(d, archivos)
    dos = _por_leccion(d)["prompting-02"]
    d.clases_editar(dos["id"], {"liga": "https://www.skool.com/la-buena"})     # la editó el admin
    loom = json.loads(json.dumps(LOOM))
    loom["videos"]["Prompting/P_1.mp4"]["url"] = "https://www.loom.com/share/otra"
    pasos, hecho = importar(d, archivos, loom)
    assert {p.leccion.id: p.accion for p in pasos} == {"prompting-01": "ligar", "prompting-02": "igual",
                                                       "claude-101-01": "igual"}
    assert hecho["ligadas"] == 1
    filas = _por_leccion(d)
    assert filas["prompting-01"]["liga"] == "https://www.loom.com/share/otra"
    assert filas["prompting-02"]["liga"] == "https://www.skool.com/la-buena"


SKOOL_P2 = "https://www.skool.com/irremplazables/classroom/00fb9fa3?md=" + "b" * 32


def _con_skool(archivos):
    """OS·43.4: el catálogo ya trae la liga de la lección de Skool de prompting-02."""
    cat = archivos[0]
    datos = json.loads(cat.read_text(encoding="utf-8"))
    datos["lecciones"][1]["url"] = SKOOL_P2
    cat.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def test_con_liga_de_skool_en_el_catalogo_esa_es_la_liga_y_queda_su_pagina(d, archivos):
    _con_skool(archivos)
    importar(d, archivos)
    dos = _por_leccion(d)["prompting-02"]
    assert dos["liga"] == SKOOL_P2, "lo que ve el alumno es la lección de Skool"
    assert dos["aula"] == {"pagina": "b" * 32, "curso_id": "04dbf9e6a11a428582da2a6a10602122",
                           "url": SKOOL_P2, "estado": "publicada", "importada": True}
    assert "aula" not in _por_leccion(d)["prompting-01"]


def test_volver_a_correr_con_la_liga_de_skool_la_pone_sin_tocar_loom(d, archivos):
    importar(d, archivos)                                   # antes de OS·43.4: POR-LLENAR
    _con_skool(archivos)
    pasos, hecho = importar(d, archivos)
    assert {p.leccion.id: p.accion for p in pasos}["prompting-02"] == "ligar"
    assert hecho["ligadas"] == 1
    dos = _por_leccion(d)["prompting-02"]
    assert dos["liga"] == SKOOL_P2 and dos["aula"]["pagina"] == "b" * 32
    assert d.historial(dos["id"])[0]["accion"] == "ligar_skool"
    pasos, hecho = importar(d, archivos)
    assert {p.accion for p in pasos} == {"igual"}, "una tercera corrida no cambia nada"


def test_el_catalogo_real_trae_ligas_de_skool_validas():
    """OS·43.4: cada liga ya llenada es de una lección de nuestra comunidad, ninguna se repite y sus
    cursos están en el mapa de Skool."""
    from pipeline import aula_skool
    lecciones = aula_catalogo.cargar()
    llenas = [l for l in lecciones if "POR-LLENAR" not in l.url]
    regs = [aula_skool.de_url(l.url) for l in llenas]
    assert llenas and all(regs), [l.id for l, r in zip(llenas, regs) if not r]
    assert len({r["pagina"] for r in regs}) == len(regs)
    assert all(r["curso_id"] for r in regs)


def test_no_escribe_si_el_lugar_ya_es_de_otra_clase_ni_toca_una_retirada(d, archivos):
    d.leccion_crear(id_="cl-00000001", clave="otra-clave-1", numero=2, titulo="Otra", resumen=None,
                    grabada_en=None, origen="archivo", liga=None, creado_por="u1", curso="Prompting")
    pasos, hecho = importar(d, archivos)
    choca = next(p for p in pasos if p.leccion.id == "prompting-02")
    assert choca.accion == "choca" and "cl-00000001" in choca.detalle
    assert hecho["creadas"] == 2 and hecho["choca"] == 1
    uno = _por_leccion(d)["prompting-01"]
    d.clases_retirar(uno["id"], {"tipo": "retirar"})
    pasos, _ = importar(d, archivos)
    assert next(p for p in pasos if p.leccion.id == "prompting-01").accion == "retirada"
    assert d.clases_obtener(uno["id"])["archivada_en"]


def test_las_lecciones_reales_del_catalogo_entran_todas(d, tmp_path):
    lecciones, familias = aula_catalogo.cargar_con_familias()
    pasos = aula_a_tabla.planear(lecciones, {"videos": {}}, [])
    assert {p.accion for p in pasos} == {"crear"}
    hecho = aula_a_tabla.aplicar(pasos, familias, d, transcripts=tmp_path)
    assert hecho["creadas"] == len(lecciones)
    tabla, fam = aula_catalogo.desde_tabla(d.lecciones_del_aula(), d.familias_leer())
    assert {(l.id, l.curso, l.orden, l.titulo, l.url, l.visible) for l in tabla} == \
           {(l.id, l.curso, l.orden, l.titulo, l.url, l.visible) for l in lecciones}
    assert fam == familias


# ---------------------------------------------------------------------------
# la herramienta: solo dev

def test_la_herramienta_escribe_solo_en_dev_aunque_el_entorno_diga_otra_cosa(os_dynamo, archivos,
                                                                             monkeypatch, capsys):
    cat, loom, _ = archivos
    os_dynamo.tablas.crear_todas(os_dynamo.cliente, "aws-media-os-dev")
    monkeypatch.setenv("OS_TABLAS", "aws-media-os")          # lo que traería un .env de prod
    assert aula_a_tabla.main(["--catalogo", str(cat), "--loom", str(loom)]) == 0
    salida = capsys.readouterr().out
    assert "aws-media-os-dev-clases" in salida and "ENSAYO" in salida and "por crear: 3" in salida
    assert "https://www.loom.com" not in salida                # ninguna liga en pantalla
    dev = os_dynamo.base._recurso().Table("aws-media-os-dev-clases")
    assert dev.scan()["Count"] == 0                            # el ensayo no escribe
    assert aula_a_tabla.main(["--catalogo", str(cat), "--loom", str(loom), "--confirmar"]) == 0
    assert "creadas: 3" in capsys.readouterr().out
    assert sum(1 for i in dev.scan()["Items"] if i["sk"] == "CLASE") == 3
    assert os_dynamo.base._recurso().Table("prueba-os-clases").scan()["Count"] == 0


def test_en_prod_escribe_en_la_tabla_de_prod_solo_si_tecleas_prod(os_dynamo, archivos, monkeypatch,
                                                                  capsys):
    cat, loom, _ = archivos
    os_dynamo.tablas.crear_todas(os_dynamo.cliente, "aws-media-os")
    os_dynamo.tablas.crear_todas(os_dynamo.cliente, "aws-media-os-dev")
    monkeypatch.setenv("OS_TABLAS", "aws-media-os-dev")      # lo que traería un .env de dev
    prod = os_dynamo.base._recurso().Table("aws-media-os-clases")
    dev = os_dynamo.base._recurso().Table("aws-media-os-dev-clases")
    args = ["--catalogo", str(cat), "--loom", str(loom), "--entorno", "prod"]

    assert aula_a_tabla.main(args) == 0                       # el ensayo no pregunta ni escribe
    salida = capsys.readouterr().out
    assert "aws-media-os-clases" in salida and "ENSAYO" in salida and "--entorno prod" in salida
    assert prod.scan()["Count"] == 0

    monkeypatch.setattr("builtins.input", lambda _: "prod")   # cualquier otra cosa cancela
    assert aula_a_tabla.main(args + ["--confirmar"]) == 1
    assert "Cancelado" in capsys.readouterr().out and prod.scan()["Count"] == 0

    monkeypatch.setattr("builtins.input", lambda _: "PROD")
    assert aula_a_tabla.main(args + ["--confirmar"]) == 0
    assert "creadas: 3" in capsys.readouterr().out
    assert sum(1 for i in prod.scan()["Items"] if i["sk"] == "CLASE") == 3
    assert dev.scan()["Count"] == 0, "prod no toca dev"


# ---------------------------------------------------------------------------
# «Pregúntale a la clase» lee de la tabla

def test_pregunta_lee_el_catalogo_de_la_tabla_y_si_esta_vacia_del_json(d, archivos, monkeypatch):
    os_pregunta_api._olvidar_catalogo()
    desde_json = os_pregunta_api._catalogo()
    assert len(desde_json[0]) == len(aula_catalogo.cargar())          # tabla sin lecciones: el JSON
    importar(d, archivos)
    os_pregunta_api._olvidar_catalogo()
    lecciones, familias = os_pregunta_api._catalogo()
    assert sorted(l.id for l in lecciones) == ["claude-101-01", "prompting-01", "prompting-02"]
    assert aula_catalogo.ids_buscables(lecciones) == ["prompting-01", "prompting-02"]
    assert [f.nombre for f in familias] == ["Academia de Fundamentos", "Claude"]
    # retirar se nota al vencer la caché
    uno = _por_leccion(d)["prompting-01"]
    d.clases_retirar(uno["id"], {"tipo": "retirar"})
    assert "prompting-01" in [l.id for l in os_pregunta_api._catalogo()[0]]   # aún en caché
    os_pregunta_api._olvidar_catalogo()
    assert "prompting-01" not in [l.id for l in os_pregunta_api._catalogo()[0]]
    os_pregunta_api._olvidar_catalogo()


def test_pregunta_sin_dynamo_usa_el_json(monkeypatch):
    monkeypatch.setenv("OS_BACKEND", "json")
    os_pregunta_api._olvidar_catalogo()
    assert db.os_backend() == "json"
    assert len(os_pregunta_api._catalogo()[0]) == len(aula_catalogo.cargar())
    os_pregunta_api._olvidar_catalogo()


def test_mientras_se_sustituye_sale_la_leccion_en_linea():
    vieja = {"id": "cl-0000000a", "curso": "Prompting", "numero": 1, "titulo": "Vieja",
             "leccion_id": "prompting-01", "liga": "https://www.loom.com/share/vieja", "publicada": True}
    nueva = {"id": "cl-00000001", "curso": "Prompting", "numero": 1, "titulo": "Nueva",
             "leccion_id": "prompting-01", "sustituye": "cl-0000000a", "publicada": False}
    retirada = {"id": "cl-0000000b", "curso": "Prompting", "numero": 2, "titulo": "Fuera",
                "leccion_id": "prompting-02", "publicada": False, "archivada_en": "2026-12-09"}
    lecciones, _ = aula_catalogo.desde_tabla([nueva, vieja, retirada], [])
    assert [(l.id, l.titulo, l.visible) for l in lecciones] == [("prompting-01", "Vieja", True)]
    # tras el `cambio`: la vieja archivada, la nueva en línea
    lecciones, _ = aula_catalogo.desde_tabla(
        [dict(vieja, archivada_en="2026-12-10", publicada=False), dict(nueva, publicada=True)], [])
    assert [(l.titulo, l.visible) for l in lecciones] == [("Nueva", True)]


def test_una_leccion_importada_sale_en_el_admin_y_se_puede_retirar(d, archivos):
    importar(d, archivos)
    filas = d.clases_listar()
    uno = next(f for f in filas if f.get("leccion_id") == "prompting-01")
    assert uno["curso"] == "Prompting" and uno["origen"] == "liga" and uno["publicada"]
    assert d.clases_retirar(uno["id"], {"tipo": "retirar"})["publicada"] is False
