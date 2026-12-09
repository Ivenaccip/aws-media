"""OS·79 — exportar todas las tablas de Aurora a S3 (`tools/aurora_exportar.py`).

Lo que se fija aquí:

  - Con un Postgres de verdad (`COI_PG_SOCK`, como test_coi_postgres.py) y el esquema completo
    de `pipeline/db.py`: sale un archivo por tabla (también las vacías), cada línea es la fila
    entera tal como la da Postgres, y el manifiesto cuadra (filas, bytes, sha256, llave).
  - El límite de 1 MB del Data API: las páginas se achican solas y una fila enorme se lee en
    trozos sin perder un carácter.
  - Si la base cambia mientras se lee, no se escribe nada.
  - En S3: carpeta con fecha, el manifiesto al final, nunca pisa una clave y `respaldos/` está
    cerrado al CDN.
  - En pantalla solo salen conteos. Con prod se niega a escribir (regla del dueño, 9 dic 2026).
  - `--verificar` (OS·79b): cada archivo contra su manifiesto (bytes, sha256, filas, JSON, que
    no falte ni sobre nada) y el respaldo contra Aurora de hoy. Solo lee.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from datetime import datetime, timezone

import pytest

from pipeline import db, media_rutas
from tools import aurora_exportar as ae

CUANDO = datetime(2026, 12, 9, 18, 30, 5, tzinfo=timezone.utc)
CARPETA = "respaldos/aurora/2026-12-09T183005Z/"
_GRANDE = "Error: Database returned more than the allowed response size limit"


# ===========================================================================
# Aurora falsa (para lo que el Postgres de verdad no deja provocar)

class AuroraFalsa:
    """Responde las consultas de la exportación sobre tablas en memoria. `limite` imita el corte
    del Data API (bytes de la respuesta); `al_contar` cambia la base justo después de los conteos de «antes»."""

    def __init__(self, tablas: dict[str, list[dict]], *, limite: int | None = None,
                 al_contar=None):
        self.tablas, self.limite, self.al_contar = tablas, limite, al_contar
        self.contados = 0
        self.paginas: list[int] = []

    def _texto(self, tabla, i):
        return json.dumps(self.tablas[tabla][i], ensure_ascii=False, sort_keys=True)

    def _responder(self, filas):
        if self.limite is not None and len(json.dumps(filas, ensure_ascii=False).encode()) > self.limite:
            raise RuntimeError(_GRANDE)
        return filas

    def ejecutar(self, sql, params=None):
        params = params or {}
        if "information_schema.tables" in sql:
            return [{"table_name": t} for t in sorted(self.tablas)]
        if "information_schema.columns" in sql:
            fila = (self.tablas[params["t"]] or [{"id": 0}])[0]
            return [{"column_name": c, "data_type": "text"} for c in fila]
        if "pg_index" in sql:
            return [{"col": "id"}]
        if "count(*)" in sql:
            tabla = re.search(r'FROM "(\w+)"', sql).group(1)
            self.contados += 1
            n = len(self.tablas[tabla])
            if self.al_contar and self.contados == len(self.tablas):   # tras contar todas
                self.al_contar(self)
            return [{"n": n}]
        tabla = re.search(r'FROM "(\w+)" t', sql).group(1)
        if "substr" in sql:
            texto = self._texto(tabla, params["o"])
            i, k = params["i"], params["k"]
            return self._responder([{"trozo": texto[i - 1:i - 1 + k], "largo": len(texto)}])
        o, n = params["o"], params["n"]
        self.paginas.append(n)
        return self._responder([{"fila": self._texto(tabla, i)}
                                for i in range(o, min(o + n, len(self.tablas[tabla])))])


def _filas(n, relleno=10):
    return [{"id": i, "texto": "x" * relleno} for i in range(n)]


def test_lee_todo_paginando():
    falsa = AuroraFalsa({"a": _filas(1234), "b": [], "c": _filas(3)})
    datos = ae.leer_todo(falsa.ejecutar, aviso=lambda _: None)
    assert [len(datos[t]["filas"]) for t in ("a", "b", "c")] == [1234, 0, 3]
    assert [json.loads(f)["id"] for f in datos["a"]["filas"]] == list(range(1234))
    assert datos["a"]["llave"] == ["id"]


def test_el_limite_del_data_api_achica_la_pagina_y_lee_en_trozos(monkeypatch):
    monkeypatch.setattr(ae, "_TROZO", 1000)
    filas = _filas(40, relleno=300)
    filas[17]["texto"] = "ñ" * 9000          # esta sola no cabe en una respuesta
    falsa = AuroraFalsa({"a": filas}, limite=4000)
    datos = ae.leer_todo(falsa.ejecutar, aviso=lambda _: None)
    assert [json.loads(f) for f in datos["a"]["filas"]] == filas
    assert min(falsa.paginas) == 1 and max(falsa.paginas) == ae._PAGINA


def test_si_la_base_cambia_mientras_se_lee_no_exporta():
    falsa = AuroraFalsa({"a": _filas(5), "b": _filas(2)},
                        al_contar=lambda f: f.tablas["b"].append({"id": 99, "texto": "nueva"}))
    with pytest.raises(ae.ExportacionNoCuadra, match="b: count"):
        ae.leer_todo(falsa.ejecutar, aviso=lambda _: None)


def test_un_error_que_no_es_de_tamano_no_se_traga():
    def ejecutar(sql, params=None):
        if "to_jsonb" in sql:
            raise RuntimeError("permission denied for table a")
        return AuroraFalsa({"a": _filas(1)}).ejecutar(sql, params)
    with pytest.raises(RuntimeError, match="permission"):
        ae.leer_todo(ejecutar, aviso=lambda _: None)


def test_nombre_raro_no_se_interpola():
    falsa = AuroraFalsa({"a": [], 'b"; DROP TABLE a; --': []})
    with pytest.raises(ae.ExportacionNoCuadra, match="nombre raro"):
        ae.leer_todo(falsa.ejecutar, aviso=lambda _: None)


def test_manifiesto_y_pantalla():
    datos = {"usuarios": {"filas": ['{"id": "s1", "email": "ana@x.com"}'], "llave": ["id"],
                          "columnas": [{"nombre": "id", "tipo": "text"}]},
             "vacia": {"filas": [], "llave": [], "columnas": []}}
    archivos, man = ae.armar(datos, generado=CUANDO, entorno="dev", base="media",
                             cluster="cluster-x", esperadas_={"usuarios", "otra"})
    assert [a for a, _ in archivos] == ["usuarios.jsonl", "vacia.jsonl"]
    assert dict(archivos)["vacia.jsonl"] == b""
    assert man["carpeta"] == CARPETA
    assert man["faltan_del_esquema"] == ["otra"] and man["fuera_del_esquema"] == ["vacia"]
    t = man["tablas"][0]
    cuerpo = dict(archivos)["usuarios.jsonl"]
    assert (t["filas"], t["bytes"], t["sha256"]) == (1, len(cuerpo),
                                                     hashlib.sha256(cuerpo).hexdigest())
    pantalla = ae.resumen_en_pantalla(man)
    assert "ana@x.com" not in pantalla and "2 tablas · 1 filas" in pantalla
    assert "26 tablas" in pantalla                       # avisa que no son las del documento


def test_respaldos_esta_cerrado_al_cdn():
    assert not any(ae.PREFIJO.startswith(p) for p in media_rutas.SERVIBLES_CDN)
    assert not media_rutas.servible_por_cdn(CARPETA + "usuarios.jsonl")


def test_prod_no_escribe(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["aurora_exportar.py", "--entorno", "prod", "--ejecutar"])
    with pytest.raises(SystemExit) as fin:
        ae.main()
    assert fin.value.code == 2
    assert "solo en dev" in capsys.readouterr().err


# ===========================================================================
# S3 falso

@pytest.fixture
def s3(monkeypatch):
    moto = pytest.importorskip("moto")
    for var, valor in {"AWS_ACCESS_KEY_ID": "prueba", "AWS_SECRET_ACCESS_KEY": "prueba",
                       "AWS_SESSION_TOKEN": "prueba", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(var, valor)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with moto.mock_aws():
        import boto3
        cliente = boto3.client("s3")
        cliente.create_bucket(Bucket="media-prueba")
        yield cliente


def test_escribe_un_archivo_por_tabla_y_el_manifiesto_al_final(s3):
    from botocore.exceptions import ClientError
    datos = ae.leer_todo(AuroraFalsa({"a": _filas(3), "b": []}).ejecutar, aviso=lambda _: None)
    archivos, man = ae.armar(datos, generado=CUANDO, entorno="dev", base="media",
                             cluster="c", esperadas_={"a", "b"})
    claves = ae.escribir(s3, "media-prueba", CARPETA, archivos, man)
    assert claves == [CARPETA + "a.jsonl", CARPETA + "b.jsonl", CARPETA + "manifiesto.json"]
    leido = json.loads(s3.get_object(Bucket="media-prueba", Key=claves[-1])["Body"].read())
    assert leido["total_filas"] == 3
    cuerpo = s3.get_object(Bucket="media-prueba", Key=claves[0])["Body"].read()
    assert hashlib.sha256(cuerpo).hexdigest() == leido["tablas"][0]["sha256"]
    with pytest.raises(ClientError):                    # misma carpeta: S3 se niega a pisarla
        ae.escribir(s3, "media-prueba", CARPETA, archivos, man)


# ===========================================================================
# --verificar (OS·79b): el respaldo contra su manifiesto y contra Aurora de hoy

def _respaldo(s3, tablas=None, carpeta=CARPETA, cuando=CUANDO):
    tablas = tablas if tablas is not None else {"a": _filas(3), "b": [], "usuarios": [
        {"id": "s1", "email": "ana@x.com"}]}
    datos = ae.leer_todo(AuroraFalsa(tablas).ejecutar, aviso=lambda _: None)
    archivos, man = ae.armar(datos, generado=cuando, entorno="dev", base="media",
                             cluster="c", esperadas_=set(tablas))
    ae.escribir(s3, "media-prueba", carpeta, archivos, man)
    return archivos, man


def _pisar(s3, clave, cuerpo):
    """Cambia un archivo ya escrito, como lo haría un error o alguien a mano."""
    s3.put_object(Bucket="media-prueba", Key=clave, Body=cuerpo)


def test_carpeta_pedida_solo_acepta_fechas_de_respaldo():
    assert ae.carpeta_pedida("2026-12-09T155234Z") == "respaldos/aurora/2026-12-09T155234Z/"
    assert ae.carpeta_pedida("respaldos/aurora/2026-12-09T155234Z/") == \
        "respaldos/aurora/2026-12-09T155234Z/"
    for malo in ("", "2026-12-09", "../usuarios", "2026-12-09T155234Z/../x", "imagenes/"):
        with pytest.raises(ValueError):
            ae.carpeta_pedida(malo)


def test_un_respaldo_sano_cuadra_y_en_pantalla_solo_salen_conteos(s3):
    _respaldo(s3)
    lineas = []
    problemas, man = ae.verificar(s3, "media-prueba", CARPETA, aviso=lineas.append)
    assert problemas == [] and man["total_filas"] == 4
    assert len(lineas) == 3 and all(l.endswith("ok") for l in lineas)
    assert not any("ana@x.com" in l for l in lineas)


def test_un_archivo_cambiado_o_cortado_no_cuadra(s3):
    archivos, _ = _respaldo(s3)
    original = dict(archivos)["a.jsonl"]
    _pisar(s3, CARPETA + "a.jsonl", original.replace(b"x", b"y", 1))
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert problemas == ["a: el sha256 no es el del manifiesto"]

    _pisar(s3, CARPETA + "a.jsonl", original[: original.index(b"\n") + 1])
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert any("1 filas y el manifiesto dice 3" in p for p in problemas)
    assert any("bytes y el manifiesto dice" in p for p in problemas)

    _pisar(s3, CARPETA + "a.jsonl", original[:-5])
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert any("quedó cortado" in p for p in problemas)


def test_una_linea_que_no_es_json_no_cuadra():
    cuerpo = b'{"id": 1}\nno es json\n'
    t = {"bytes": len(cuerpo), "sha256": hashlib.sha256(cuerpo).hexdigest(), "filas": 2}
    assert ae._revisar_archivo(cuerpo, t) == ["la fila 2 no es JSON"]
    cuerpo = b'[1, 2]\n'
    t = {"bytes": len(cuerpo), "sha256": hashlib.sha256(cuerpo).hexdigest(), "filas": 1}
    assert ae._revisar_archivo(cuerpo, t) == ["la fila 1 no es un objeto"]


def test_falta_un_archivo_o_sobra_otro(s3):
    _respaldo(s3)
    s3.delete_object(Bucket="media-prueba", Key=CARPETA + "b.jsonl")
    _pisar(s3, CARPETA + "intruso.jsonl", b"{}\n")
    lineas = []
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lineas.append)
    assert "b: falta el archivo" in problemas
    assert "1 archivos en la carpeta que el manifiesto no nombra" in problemas
    assert any(l.startswith("  b ") and l.endswith("NO CUADRA") for l in lineas)


def test_sin_manifiesto_el_respaldo_quedo_a_medias(s3):
    problemas, man = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert man is None and problemas == [f"no hay ningún respaldo en {CARPETA}"]
    _pisar(s3, CARPETA + "a.jsonl", b"")
    problemas, man = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert man is None and "a medias" in problemas[0]


def test_el_manifiesto_tiene_que_sumar_lo_que_dicen_sus_tablas(s3):
    _, man = _respaldo(s3)
    man["total_filas"] += 1
    _pisar(s3, CARPETA + "manifiesto.json", json.dumps(man).encode())
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert problemas == [f"total_filas dice {man['total_filas']} y las tablas suman 4"]


def test_el_manifiesto_no_puede_mandar_a_leer_fuera_de_la_carpeta(s3):
    _, man = _respaldo(s3)
    man["tablas"][0]["archivo"] = "../../usuarios/x.jsonl"
    _pisar(s3, CARPETA + "manifiesto.json", json.dumps(man).encode())
    problemas, _ = ae.verificar(s3, "media-prueba", CARPETA, aviso=lambda _: None)
    assert any("archivo raro" in p for p in problemas)


def test_sin_fecha_toma_el_respaldo_mas_reciente(s3):
    assert ae.ultima_carpeta(s3, "media-prueba") is None
    _respaldo(s3)
    otra = datetime(2026, 12, 10, 1, 2, 3, tzinfo=timezone.utc)
    _respaldo(s3, carpeta=ae.carpeta_de(otra), cuando=otra)
    _pisar(s3, ae.PREFIJO + "notas/leeme.txt", b"no es un respaldo")
    assert ae.ultima_carpeta(s3, "media-prueba") == "respaldos/aurora/2026-12-10T010203Z/"


def test_contra_aurora_de_hoy():
    tablas = {"a": _filas(3), "b": []}
    datos = ae.leer_todo(AuroraFalsa(tablas).ejecutar, aviso=lambda _: None)
    _, man = ae.armar(datos, generado=CUANDO, entorno="dev", base="media", cluster="c",
                      esperadas_=set(tablas))

    def hoy(t):
        d = ae.leer_todo(AuroraFalsa(t).ejecutar, aviso=lambda _: None)
        return ae.armar(d, generado=CUANDO, entorno="dev", base="media", cluster="c",
                        esperadas_=set(t))[0]

    assert ae.comparar_con_aurora(man, hoy(tablas)) == []
    assert ae.comparar_con_aurora(man, hoy({"a": _filas(4), "b": []})) == \
        ["a: cambió (3 filas en el respaldo, 4 hoy)"]
    assert ae.comparar_con_aurora(man, hoy({"a": _filas(3)})) == \
        ["b: está en el respaldo y ya no en Aurora"]
    assert ae.comparar_con_aurora(man, hoy({**tablas, "c": []})) == \
        ["c: está en Aurora y no en el respaldo"]


@pytest.mark.parametrize("argv, texto", [
    (["--verificar", "--ejecutar"], "solo lee"),
    (["--solo-s3"], "va con --verificar"),
    (["--verificar", "../usuarios"], "no parece la fecha"),
])
def test_verificar_no_se_mezcla_con_escribir(monkeypatch, capsys, argv, texto):
    monkeypatch.setattr(sys, "argv", ["aurora_exportar.py", "--entorno", "dev", *argv])
    with pytest.raises(SystemExit) as fin:
        ae.main()
    assert fin.value.code == 2
    assert texto in capsys.readouterr().err


# ===========================================================================
# con un Postgres de verdad

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = dict_row = None

SOCK = os.environ.get("COI_PG_SOCK", "")
HAY_PG = psycopg is not None and bool(SOCK and os.path.exists(SOCK))
BASE_PG = "exportar_prueba"
_PARAM = re.compile(r"(?<![:\w]):([A-Za-z_][A-Za-z0-9_]*)")


class Shim:
    """`db.ejecutar` sobre Postgres, como el Data API: una sentencia, autocommit, `:nombre`.
    Con `limite`, corta las respuestas grandes como el Data API (1 MB allá)."""

    def __init__(self, limite: int | None = None):
        self._tl = threading.local()
        self.limite = limite

    @property
    def conn(self):
        c = getattr(self._tl, "c", None)
        if c is None or c.closed:
            c = self._tl.c = psycopg.connect(host=SOCK, user="postgres", dbname=BASE_PG,
                                             autocommit=True, row_factory=dict_row)
        return c

    @staticmethod
    def _valor(nombre, valor):
        p = db._param(nombre, valor)["value"]
        return None if p.get("isNull") else next(iter(p.values()))

    def ejecutar(self, sql, params=None):
        params = {k: self._valor(k, v) for k, v in (params or {}).items()}
        cur = self.conn.execute(_PARAM.sub(lambda m: f"%({m.group(1)})s", sql), params)
        if cur.description is None:
            return []
        filas = [{k: (str(v) if hasattr(v, "isoformat") else v) for k, v in f.items()}
                 for f in cur.fetchall()]
        if self.limite is not None and len(json.dumps(filas, default=str, ensure_ascii=False).encode()) > self.limite:
            raise RuntimeError(_GRANDE)
        return filas


@pytest.fixture
def pg():
    if not HAY_PG:
        pytest.skip("sin Postgres: define COI_PG_SOCK con el directorio del socket")
    with psycopg.connect(host=SOCK, user="postgres", dbname="postgres", autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{BASE_PG}" WITH (FORCE)')
        c.execute(f"CREATE DATABASE \"{BASE_PG}\" ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C' "
                  "TEMPLATE template0")
    shim = Shim()
    for sentencia in db.ESQUEMA:
        shim.ejecutar(sentencia)
    yield shim
    with psycopg.connect(host=SOCK, user="postgres", dbname="postgres", autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{BASE_PG}" WITH (FORCE)')


def test_postgres_de_verdad_exporta_las_26_tablas(pg, s3, monkeypatch):
    pg.ejecutar("INSERT INTO usuarios (id, email, creado) VALUES "
                "('sub-1', 'ana@x.com', '2026-10-01 10:00:00.123456+00'), "
                "('sub-2', NULL, '2026-10-02 11:00:00+00')")
    pg.ejecutar("INSERT INTO clases_config (clave, valor) VALUES ('palabras', 'Ñandú, «Aula»')")
    pg.ejecutar("INSERT INTO biblioteca_fijados (usuario, ids) VALUES "
                "('sub-1', '[\"p1\", \"p2\"]'::jsonb)")
    enorme = "é" * 30_000
    pg.ejecutar("INSERT INTO clases_config (clave, valor) VALUES ('enorme', :v)", {"v": enorme})

    pg.limite = 20_000                    # el corte del Data API, a escala
    monkeypatch.setattr(ae, "_TROZO", 4_000)
    lineas = []
    datos = ae.leer_todo(pg.ejecutar, aviso=lineas.append)
    assert len(datos) == 26 and set(datos) == ae.esperadas()
    assert not any("ana@x.com" in l for l in lineas)    # en pantalla, solo conteos

    usuarios = [json.loads(f) for f in datos["usuarios"]["filas"]]
    assert [u["id"] for u in usuarios] == ["sub-1", "sub-2"]       # en orden de la llave
    assert usuarios[0]["creado"].startswith("2026-10-01T10:00:00.123456")
    assert "slots" in usuarios[0]                       # la fila entera, con lo que no se copió
    assert datos["usuarios"]["llave"] == ["id"]
    config = {json.loads(f)["clave"]: json.loads(f)["valor"] for f in datos["clases_config"]["filas"]}
    assert config == {"enorme": enorme, "palabras": "Ñandú, «Aula»"}
    assert json.loads(datos["biblioteca_fijados"]["filas"][0])["ids"] == ["p1", "p2"]

    archivos, man = ae.armar(datos, generado=CUANDO, entorno="dev", base=BASE_PG,
                             cluster="local", esperadas_=ae.esperadas())
    assert man["total_tablas"] == 26 and man["total_filas"] == 5
    assert not man["faltan_del_esquema"] and not man["fuera_del_esquema"]
    claves = ae.escribir(s3, "media-prueba", CARPETA, archivos, man)
    assert len(claves) == 27 and claves[-1].endswith("manifiesto.json")
    cuerpo = s3.get_object(Bucket="media-prueba", Key=CARPETA + "clases_config.jsonl")["Body"].read()
    assert cuerpo.decode("utf-8").count("\n") == 2 and enorme.encode() in cuerpo
