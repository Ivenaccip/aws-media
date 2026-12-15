"""OS·74 — el índice en S3 de lo creado con Imagen y la Copiadora (`tools/indice_imagen.py`).

Lo que se fija aquí:

  - Qué claves entran y con qué tipo; nada fuera de Imagen y la Copiadora.
  - El correo sale de Cognito y, si el sub ya no está en el pool, de la fila del miembro.
  - El .json y el .csv se escriben en `indices/imagen/` con la fecha y NUNCA pisan uno existente.
  - `indices/` está cerrado al CDN (el índice lleva correos).
  - En pantalla no salen ni correos ni subs.
  - Con prod se niega a escribir (regla del dueño, 9 dic 2026: solo dev).
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import datetime, timezone

import pytest

from pipeline import media_rutas
from tools import indice_imagen as ii

UTC = timezone.utc
CUANDO = datetime(2026, 12, 9, 18, 30, 5, tzinfo=UTC)


@pytest.mark.parametrize("clave,esperado", [
    ("imagenes/sub-a/0123456789ab.jpg", ("sub-a", "imagen")),
    ("imagenes/sub-a/editada.png", ("sub-a", "imagen")),
    ("usuarios/sub-a/clips/c1.mp4", ("sub-a", "clip")),
    ("usuarios/sub-a/clips/c1.json", ("sub-a", "clip_datos")),
    ("usuarios/sub-a/imagenes-pedidos/p1.json", ("sub-a", "pedido")),
    ("usuarios/sub-a/estilos/e1.json", ("sub-a", "estilo")),
    ("usuarios/sub-a/estilos/e1/muestra.jpg", ("sub-a", "estilo")),
    ("usuarios/sub-a/clips/c1.tmp", None),
    ("usuarios/sub-a/imagenes-pedidos/p1.jpg", None),
    ("usuarios/sub-a/otra-cosa/x.json", None),
    ("usuarios/sub-a/clips/", None),
    ("imagenes/sub-a/", None),
    ("imagenes/suelta.jpg", None),
    ("videos/proyecto/master.mp4", None),
])
def test_clasificar(clave, esperado):
    assert ii.clasificar(clave) == esperado


def _objs():
    return [
        {"Key": "imagenes/sub-b/1.jpg", "LastModified": CUANDO, "Size": 100},
        {"Key": "usuarios/sub-a/clips/c.mp4", "LastModified": CUANDO, "Size": 2_000},
        {"Key": "usuarios/sub-a/clips/c.json", "LastModified": CUANDO, "Size": 10},
        {"Key": "usuarios/sub-x/estilos/e.json", "LastModified": CUANDO, "Size": 5},
        {"Key": "videos/otra/cosa.mp4", "LastModified": CUANDO, "Size": 9_999},
    ]


def test_armar_junta_por_persona_y_cuenta_los_sin_correo():
    ind = ii.armar(_objs(), {"sub-a": "ana@x.com", "sub-b": "bea@x.com"},
                   generado=CUANDO, entorno="dev", bucket="b")
    assert [a["clave"] for a in ind["archivos"]] == [
        "usuarios/sub-a/clips/c.mp4", "usuarios/sub-a/clips/c.json",   # ana (clip < clip_datos)
        "imagenes/sub-b/1.jpg",                                         # bea
        "usuarios/sub-x/estilos/e.json"]                                # sin correo, al final
    r = ind["resumen"]
    assert (r["archivos"], r["bytes"], r["miembros"], r["miembros_sin_correo"]) == (4, 2115, 3, 1)
    assert r["por_tipo"]["clip"] == {"archivos": 1, "bytes": 2000}
    assert r["por_tipo"]["pedido"] == {"archivos": 0, "bytes": 0}
    assert ind["archivos"][0] == {"sub": "sub-a", "correo": "ana@x.com", "tipo": "clip",
                                  "clave": "usuarios/sub-a/clips/c.mp4",
                                  "fecha": "2026-12-09T18:30:05+00:00", "bytes": 2000}
    assert ind["archivos"][-1]["correo"] is None


def test_csv_tiene_las_columnas_y_el_sin_correo_vacio():
    ind = ii.armar(_objs(), {"sub-a": "ana@x.com"}, generado=CUANDO, entorno="dev", bucket="b")
    filas = list(csv.DictReader(io.StringIO(ii.a_csv(ind))))
    assert tuple(filas[0]) == ii.COLUMNAS
    assert len(filas) == 4 and filas[-1]["correo"] == ""


def test_la_pantalla_no_muestra_correos_ni_subs():
    ind = ii.armar(_objs(), {"sub-a": "ana@x.com"}, generado=CUANDO, entorno="dev", bucket="b")
    texto = ii.resumen_en_pantalla(ind)
    assert "@" not in texto and "sub-" not in texto
    assert "sin correo encontrado: 2" in texto


def test_indices_esta_cerrado_al_cdn():
    assert not any(ii.PREFIJO_INDICE.startswith(p) for p in media_rutas.SERVIBLES_CDN)
    assert not media_rutas.servible_por_cdn(ii.PREFIJO_INDICE + "2026-12-09T183005Z.json")


# ===========================================================================
# con S3 y Cognito falsos

@pytest.fixture
def aws(monkeypatch):
    moto = pytest.importorskip("moto")
    for var, valor in {"AWS_ACCESS_KEY_ID": "prueba", "AWS_SECRET_ACCESS_KEY": "prueba",
                       "AWS_SESSION_TOKEN": "prueba", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(var, valor)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with moto.mock_aws():
        yield


def test_escribe_json_y_csv_sin_pisar(aws):
    import boto3
    from botocore.exceptions import ClientError
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket="media-prueba")
    for o in _objs():
        s3.put_object(Bucket="media-prueba", Key=o["Key"], Body=b"x" * o["Size"])
    objetos = list(ii._listar(s3, "media-prueba"))
    assert {o["Key"] for o in objetos} == {o["Key"] for o in _objs()} - {"videos/otra/cosa.mp4"}
    ind = ii.armar(objetos, {"sub-a": "ana@x.com"}, generado=CUANDO, entorno="dev",
                   bucket="media-prueba")
    claves = ii.escribir(s3, "media-prueba", ind, CUANDO)
    assert claves == ["indices/imagen/2026-12-09T183005Z.json",
                      "indices/imagen/2026-12-09T183005Z.csv"]
    leido = json.loads(s3.get_object(Bucket="media-prueba", Key=claves[0])["Body"].read())
    assert leido["resumen"]["archivos"] == 4
    with pytest.raises(ClientError):                     # misma fecha: S3 se niega a pisarlo
        ii.escribir(s3, "media-prueba", ind, CUANDO)
    # y lo que había no se tocó
    assert s3.get_object(Bucket="media-prueba", Key="imagenes/sub-b/1.jpg")["ContentLength"] == 100


class _PoolFalso:
    """Lo que `_correos_cognito` usa de cognito-idp: el paginador de list_users (2 páginas)."""

    def get_paginator(self, nombre):
        assert nombre == "list_users"
        return self

    def paginate(self, UserPoolId):
        assert UserPoolId == "us-east-1_PRUEBA"
        yield {"Users": [{"Attributes": [{"Name": "sub", "Value": "sub-a"},
                                         {"Name": "email", "Value": " Ana@X.com "}]},
                         {"Attributes": [{"Name": "sub", "Value": "sub-sin-correo"}]}]}
        yield {"Users": [{"Attributes": [{"Name": "email", "Value": "bea@x.com"},
                                         {"Name": "sub", "Value": "sub-b"}]}]}


def test_correos_de_cognito():
    assert ii._correos_cognito(_PoolFalso(), "us-east-1_PRUEBA") == {"sub-a": "ana@x.com",
                                                                    "sub-b": "bea@x.com"}


def test_el_sub_que_no_esta_en_cognito_sale_de_miembros(os_dynamo):
    from pipeline.dynamo import cuentas
    cuentas.guardar_sub("viejo@x.com", "sub-borrado")
    assert ii._correos_dynamo({"sub-borrado", "sub-nadie"}) == {"sub-borrado": "viejo@x.com"}


def test_prod_no_escribe(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["indice_imagen.py", "--entorno", "prod", "--ejecutar"])
    with pytest.raises(SystemExit) as fin:
        ii.main()
    assert fin.value.code == 2
    assert "solo en dev" in capsys.readouterr().err
