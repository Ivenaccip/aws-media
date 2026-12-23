"""tools/aula_quitar_cursos.py: quita cursos enteros del RAG del Aula en dev (catálogo, tabla y
Pinecone). Sin AWS ni Pinecone: la tabla y el motor van con dobles."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

pytest.importorskip("boto3")

import aula_quitar_cursos as aq  # noqa: E402

from pipeline import aula_catalogo  # noqa: E402
from pipeline.dynamo import clases as clases_dynamo  # noqa: E402
import pipeline.buscador_pinecone as buscador_pinecone  # noqa: E402

TUTORIAL = [
    {"id": "empieza-aqui-01", "curso": "Empieza aquí", "orden": 1, "titulo": "Empieza aquí 1",
     "url": "https://www.skool.com/POR-LLENAR-empieza-aqui-01", "archivo": "Empieza aqui/EA_1.mp4"},
    {"id": "onboarding-01", "curso": "Onboarding", "orden": 1,
     "titulo": "Diferencia entre VIP y Premium", "url": "https://www.skool.com/POR-LLENAR-onboarding-01",
     "archivo": "Onboarding/OB_1.mp4"},
    {"id": "onboarding-pro-01", "curso": "Onboarding Pro NEO", "orden": 1, "titulo": "Bienvenida",
     "url": "https://www.skool.com/POR-LLENAR-onboarding-pro-01", "archivo": "Onboarding Pro/OP_1.mp4"},
]


class MotorDoble:
    """Lo que el script usa de BuscadorPinecone."""
    ultimo: "MotorDoble | None" = None

    def __init__(self, clave: str, *, indice: str | None = None):
        assert clave == "clave-de-dev"
        assert indice == "aula-dev", "es herramienta de dev: nunca el índice de prod"
        self.nombre = indice
        self.ids = {"empieza-aqui-01#v#0", "empieza-aqui-01#r#0", "onboarding-01#v#0",
                    "onboarding-pro-01#v#0", "onboarding-pro-01#v#1", "prompting-01#v#0"}
        self.borrados: list[str] = []
        MotorDoble.ultimo = self

    def describir(self):
        return SimpleNamespace(host="https://aula-v1.ejemplo")

    def listar_ids(self, prefijo: str) -> list[str]:
        return sorted(i for i in self.ids if i.startswith(prefijo))

    def borrar(self, ids: list[str]) -> None:
        self.borrados += ids
        self.ids -= set(ids)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Un catálogo de prueba (el real + 3 lecciones del tutorial), la tabla y Pinecone dobles."""
    datos = json.loads(aula_catalogo.RUTA.read_text(encoding="utf-8"))
    datos["lecciones"] = TUTORIAL + datos["lecciones"]
    catalogo = tmp_path / "catalogo.json"
    catalogo.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    filas = [
        {"id": "cl-1", "curso": "Empieza aquí", "leccion_id": "empieza-aqui-01", "numero": 1,
         "titulo": "Empieza aquí 1"},
        {"id": "cl-2", "curso": "Onboarding", "leccion_id": "onboarding-01", "numero": 1,
         "titulo": "Diferencia entre VIP y Premium", "archivada_en": "2026-12-12T00:00:00Z"},
        {"id": "cl-3", "curso": "Onboarding Pro NEO", "leccion_id": "onboarding-pro-01", "numero": 1,
         "titulo": "Bienvenida"},
        {"id": "cl-4", "curso": "Prompting", "leccion_id": "prompting-01", "numero": 1,
         "titulo": "Introducción"},
    ]
    archivadas: list[str] = []
    monkeypatch.setenv("OS_BACKEND", "memoria")      # el script los pisa; monkeypatch los devuelve
    monkeypatch.setenv("OS_TABLAS", "aws-media-os")
    monkeypatch.setattr(clases_dynamo, "lecciones_del_aula", lambda: [dict(f) for f in filas])
    monkeypatch.setattr(clases_dynamo, "clases_archivar", lambda id_: archivadas.append(id_) or True)
    monkeypatch.setattr(buscador_pinecone, "BuscadorPinecone", MotorDoble)
    monkeypatch.setattr(aq, "clave_pinecone_dev", lambda: "clave-de-dev")
    return SimpleNamespace(catalogo=catalogo, archivadas=archivadas)


def test_el_catalogo_real_ya_no_trae_los_cursos_del_tutorial():
    lecciones, _ = aula_catalogo.cargar_con_familias()
    assert not [l.id for l in lecciones if l.curso in aq.CURSOS]


def test_ensayo_no_cambia_nada(entorno, capsys):
    antes = entorno.catalogo.read_text(encoding="utf-8")
    assert aq.main(["--catalogo", str(entorno.catalogo)]) == 0
    assert entorno.catalogo.read_text(encoding="utf-8") == antes
    assert entorno.archivadas == []
    assert MotorDoble.ultimo.borrados == []
    salida = capsys.readouterr().out
    assert "ENSAYO" in salida and "aws-media-os-dev-clases" in salida
    assert "3 de " in salida and "2 clases vivas por archivar (1 ya archivadas)" in salida


def test_confirmar_quita_de_la_tabla_pinecone_y_catalogo(entorno, capsys):
    assert aq.main(["--catalogo", str(entorno.catalogo), "--confirmar"]) == 0
    assert entorno.archivadas == ["cl-1", "cl-3"]           # la ya archivada no se toca
    motor = MotorDoble.ultimo
    assert sorted(motor.borrados) == ["empieza-aqui-01#r#0", "empieza-aqui-01#v#0",
                                      "onboarding-01#v#0", "onboarding-pro-01#v#0",
                                      "onboarding-pro-01#v#1"]
    assert motor.ids == {"prompting-01#v#0"}
    datos = json.loads(entorno.catalogo.read_text(encoding="utf-8"))
    assert not [l for l in datos["lecciones"] if l["curso"] in aq.CURSOS]
    assert "prompting-01" in {l["id"] for l in datos["lecciones"]}
    assert "quedan 0 con esos prefijos" in capsys.readouterr().out


def test_un_solo_curso_no_toca_los_de_nombre_parecido(entorno):
    """«onboarding-01#» no es prefijo de «onboarding-pro-01#…»."""
    assert aq.main(["--catalogo", str(entorno.catalogo), "--curso", "Onboarding", "--confirmar"]) == 0
    assert entorno.archivadas == []                          # su única fila ya estaba archivada
    motor = MotorDoble.ultimo
    assert motor.borrados == ["onboarding-01#v#0"]
    assert {"onboarding-pro-01#v#0", "onboarding-pro-01#v#1"} <= motor.ids
    cursos = {l["curso"] for l in json.loads(entorno.catalogo.read_text(encoding="utf-8"))["lecciones"]}
    assert "Onboarding" not in cursos and "Onboarding Pro NEO" in cursos
