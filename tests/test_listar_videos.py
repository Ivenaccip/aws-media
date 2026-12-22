"""tools/listar_videos.py: todos los videos del sistema (la tabla `clases`), en solo lectura.

Lo que se cuida: que salga TODO (en línea, oculto, en proceso, con error, retirado y las clases
sueltas) en el orden del Aula; que la tabla sea la del `--entorno` pida lo que pida OS_TABLAS; que no
escriba en la tabla; que no salgan ligas completas en pantalla ni nunca el correo de quien la creó."""
from __future__ import annotations

import csv
import sys
from decimal import Decimal
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import listar_videos as lv  # noqa: E402

pytest.importorskip("moto")

CORREO = "admin@ejemplo.com"
SKOOL_URL = "https://www.skool.com/irremplazables/classroom/abc?md=1"
LOOM_URL = "https://www.loom.com/share/uno"

FAMILIAS = [{"nombre": "Claude", "cursos": ["Claude 101"]},
            {"nombre": "Academia de Fundamentos", "primero": True, "cursos": ["Prompting"]}]


def _clase(pk: str, **campos) -> dict:
    return {"pk": pk, "sk": "CLASE", "id": pk, "creado_por": "import-catalogo", **campos}


FILAS = [
    _clase("cl-00000001", curso="Prompting", numero=2, titulo="Contexto", estado="lista",
           publicada=True, liga=SKOOL_URL, leccion_id="prompting-02", post={"estado": "omitido"},
           aula={"estado": "publicada", "url": SKOOL_URL}),
    _clase("cl-00000002", curso="Prompting", numero=1, titulo="Qué es un prompt", estado="lista",
           publicada=True, liga=LOOM_URL, loom={"url": LOOM_URL, "visibilidad": "PUBLIC"},
           duracion_s=Decimal("754.2"), leccion_id="prompting-01"),
    _clase("cl-00000003", curso="Claude 101", numero=1, titulo="Introducción", estado="lista",
           publicada=False, liga="https://www.skool.com/POR-LLENAR-claude-101-01"),
    _clase("cl-00000004", curso="Prompting", numero=3, titulo="La vieja", estado="lista",
           publicada=True, liga=SKOOL_URL, archivada_en="2026-12-20T10:00:00.000000Z",
           creado_por=CORREO),
    _clase("cl-00000005", curso="Curso nuevo", numero=1, titulo="Recién subida", estado="procesando",
           operacion={"tipo": "nueva", "creada_por": CORREO}, creado_por=CORREO),
    _clase("cl-00000006", numero=7, titulo="=Clase rara | con [corchetes]", estado="subido",
           video_key="clases/cl-00000006/original.mp4"),
    _clase("cl-00000007", curso="Claude 101", numero=2, titulo="Versión 1", estado="error"),
]


@pytest.fixture
def prod(os_dynamo, monkeypatch):
    """Las tablas de prod y de dev en el DynamoDB falso; las clases solo en prod."""
    for prefijo in ("aws-media-os", "aws-media-os-dev"):
        os_dynamo.tablas.crear_todas(os_dynamo.cliente, prefijo)
    monkeypatch.setenv("OS_TABLAS", "aws-media-os")
    from pipeline.dynamo import clases as d
    tabla = os_dynamo.base.tabla("clases")
    for fila in FILAS:
        tabla.put_item(Item=fila)
    tabla.put_item(Item={"pk": "NUMERO#5", "sk": "CANDADO", "id": "cl-00000001"})   # no es un video
    d.familias_guardar(FAMILIAS)
    monkeypatch.setenv("OS_TABLAS", "aws-media-os-dev")      # lo que traería un .env de dev
    return os_dynamo


def _items(os_dynamo, nombre: str) -> list[dict]:
    return os_dynamo.base._recurso().Table(nombre).scan()["Items"]


# ---------------------------------------------------------------------------
# las reglas sueltas

@pytest.mark.parametrize(("fila", "estado"), [
    ({"estado": "lista", "publicada": True}, lv.EN_LINEA),
    ({"estado": "lista", "publicada": False}, lv.OCULTA),
    ({"estado": "lista", "publicada": True, "archivada_en": "2026-12-01"}, lv.RETIRADA),
    ({"estado": "error"}, lv.ERROR),
    ({"estado": "procesando"}, lv.EN_PROCESO),
    ({"estado": "borrador"}, lv.EN_PROCESO),
])
def test_el_estado_es_el_que_vive_el_alumno(fila, estado):
    assert lv.estado_de(fila) == estado


@pytest.mark.parametrize(("url", "de"), [
    (SKOOL_URL, lv.SKOOL), (LOOM_URL, lv.LOOM), ("https://www.skool.com/POR-LLENAR-x", lv.POR_LLENAR),
    ("", lv.SIN_LIGA), (None, lv.SIN_LIGA), ("https://otra.com/x", lv.OTRA),
])
def test_dice_de_donde_es_la_liga(url, de):
    assert lv.liga_de(url) == de


def test_una_celda_que_empieza_como_formula_no_se_vuelve_formula_en_sheets():
    assert lv._celda_csv("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert lv._celda_csv("-3") == "'-3" and lv._celda_csv("Hola") == "Hola" and lv._celda_csv(None) == ""


# ---------------------------------------------------------------------------
# la herramienta entera

def test_lista_todos_los_videos_de_prod_en_el_orden_del_aula(prod, capsys):
    antes = _items(prod, "aws-media-os-clases")
    assert lv.main(["--entorno", "prod"]) == 0
    salida = capsys.readouterr().out

    assert "Tabla: aws-media-os-clases (solo lee)" in salida
    assert "7 videos: 2 en línea · 1 oculta · 2 en proceso · 1 error · 1 retirada" in salida
    assert "Ligas: 2 skool · 1 loom · 1 por llenar · 3 sin liga · 0 otra" in salida
    # la familia marcada «primero» va al frente; lo que no tiene familia y las sueltas, al final
    orden = [salida.index(t) for t in ("Academia de Fundamentos", "Qué es un prompt", "Contexto",
                                       "La vieja", "Claude\n", "Introducción", "Versión 1",
                                       "Sin familia", "Recién subida", "Clases sueltas", "=Clase rara")]
    assert orden == sorted(orden)
    assert "  Prompting · 3" in salida and "12.6 min" in salida
    # ninguna liga completa en pantalla, ni el correo de nadie, ni la llave de S3
    assert "https://" not in salida and CORREO not in salida and "original.mp4" not in salida
    # solo leyó: la tabla de prod quedó igual y la de dev, vacía
    assert _items(prod, "aws-media-os-clases") == antes
    assert _items(prod, "aws-media-os-dev-clases") == []


def test_el_csv_y_el_documento_traen_las_ligas_y_nunca_el_correo(prod, capsys, tmp_path):
    hoja, doc = tmp_path / "videos.csv", tmp_path / "videos.md"
    assert lv.main(["--entorno", "prod", "--csv", str(hoja), "--md", str(doc)]) == 0
    salida = capsys.readouterr().out
    assert f"CSV: {hoja} (7 filas)" in salida and f"Documento: {doc}" in salida

    with hoja.open(encoding="utf-8-sig", newline="") as fh:
        filas = list(csv.DictReader(fh))
    assert [f["titulo"] for f in filas][:2] == ["Qué es un prompt", "Contexto"]
    uno = filas[0]
    assert (uno["liga"], uno["loom"], uno["loom_visibilidad"], uno["duracion_min"]) == (
        LOOM_URL, LOOM_URL, "PUBLIC", "12.6")
    assert filas[1]["aula_skool"] == "publicada" and filas[1]["post"] == "omitido"
    assert filas[-1]["titulo"].startswith("'=Clase rara")          # no se vuelve fórmula
    assert filas[-1]["curso"] == lv.SIN_CURSO and filas[-1]["familia"] == lv.SUELTAS

    texto = doc.read_text(encoding="utf-8")
    assert texto.startswith("# Videos del sistema — prod")
    assert "## Academia de Fundamentos" in texto and "### Prompting · 3" in texto
    assert f"[Skool](<{SKOOL_URL}>)" in texto and f"[Loom](<{LOOM_URL}>) (PUBLIC)" in texto
    assert "| por llenar |" in texto
    assert "\\=Clase rara \\| con \\[corchetes\\]" not in texto       # «=» no se escapa en Markdown
    assert "=Clase rara \\| con \\[corchetes\\]" in texto             # «|» y «[» sí
    for archivo in (hoja, doc):
        contenido = archivo.read_text(encoding="utf-8-sig")
        assert CORREO not in contenido and "original.mp4" not in contenido


def test_en_linea_deja_solo_lo_que_encuentra_preguntale(prod, capsys):
    assert lv.main(["--entorno", "prod", "--en-linea"]) == 0
    salida = capsys.readouterr().out
    assert "2 videos: 2 en línea · 0 oculta" in salida
    assert "La vieja" not in salida and "Introducción" not in salida and "Recién subida" not in salida


def test_en_dev_lee_la_tabla_de_dev_aunque_el_env_diga_prod(prod, monkeypatch, capsys):
    monkeypatch.setenv("OS_TABLAS", "aws-media-os")
    assert lv.main([]) == 0
    salida = capsys.readouterr().out
    assert "Tabla: aws-media-os-dev-clases" in salida and "0 videos" in salida
