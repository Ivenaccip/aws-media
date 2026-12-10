"""La copia de Aurora a DynamoDB (M3, tools/aurora_a_dynamo.py).

Dos niveles:

  - Con una Aurora FALSA (filas como las da el SELECT de la copia) sobre el DynamoDB falso: qué
    filas arma, que el ensayo no escribe, que copiar dos veces deja lo mismo, que borra lo que
    sobra, y que se niega a copiar encima de un entorno que ya usa DynamoDB.
  - Con un Postgres de verdad (`COI_PG_SOCK`, como test_coi_postgres.py): se llena Aurora con las
    funciones de `db.py`, se copia, y lo que la app LEE después de la copia (con OS_BACKEND=dynamo)
    es lo mismo que leía de Aurora. Esa es la prueba que importa: el cambio de M4/M5 no se nota.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
import threading
from pathlib import Path

import pytest

from pipeline import db

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("aurora_a_dynamo", RAIZ / "tools" / "aurora_a_dynamo.py")
aad = importlib.util.module_from_spec(_spec)
sys.modules["aurora_a_dynamo"] = aad
_spec.loader.exec_module(aad)

T0 = "2026-10-19 20:00:00.000000"
T1 = "2026-10-20 08:30:15.250000"


# ---------------------------------------------------------------------------
# Aurora falsa: lo que devuelve cada SELECT de la copia

class AuroraFalsa:
    def __init__(self, **tablas):
        self.tablas = {t: [] for t in list(aad.LECTURAS) + list(aad.NO_SE_COPIAN)}
        self.tablas.update(tablas)
        self.consultas: list[str] = []

    def ejecutar(self, sql, params=None):
        self.consultas.append(sql)
        if "information_schema" in sql:
            return [{"table_name": t} for t in self.tablas]
        tabla = re.search(r"FROM (\w+)", sql).group(1)
        if "count(*)" in sql:
            return [{"n": len(self.tablas[tabla])}]
        o, n = params["o"], params["n"]
        return [dict(f) for f in self.tablas[tabla][o:o + n]]


def clase(id_, numero, *, clave=None, archivada_en=None, **extra):
    fila = {"id": id_, "clave": clave, "numero": numero, "titulo": f"Clase {numero}",
            "resumen": None, "grabada_en": None, "origen": "liga", "video_key": None,
            "nombre_original": None, "liga": "https://ejemplo.com/v", "bytes": None,
            "duracion_s": None, "estado": "borrador", "error": None, "publicada": False,
            "transcript_key": None, "indice_version": 0, "indice_modelo": None, "trozos_n": None,
            "creado_por": "dueno", "subida_token": None, "indexada_en": None, "creado": T0,
            "actualizado": T0, "archivada_en": archivada_en}
    fila.update(extra)
    return fila


def mio(usuario, id_, *, clave=None, creado=T0, etiquetas='["uno", "ñandú"]'):
    return {"usuario": usuario, "id": id_, "clave": clave, "titulo": f"T {id_}", "para_que": "",
            "prompt": f"P {id_}", "categoria": "Escritura", "etiquetas": etiquetas,
            "origen": "coi", "creado": creado}


def aurora_de_ejemplo() -> AuroraFalsa:
    return AuroraFalsa(
        clases=[clase("cl-00000001", 1, clave="k-1"),
                clase("cl-00000002", 2, clave="k-2", archivada_en=T1),
                clase("cl-00000003", 2, origen="archivo", video_key="clases/cl-00000003/video.mp4",
                      bytes=123456789, duracion_s=61.5, estado="subido", publicada=True,
                      grabada_en="2026-10-01")],
        clases_config=[{"clave": "palabras", "valor": "Skool, Claude", "actualizado": T0}],
        biblioteca_mios=[mio("sub-ana", "p1", clave="c1"), mio("sub-ana", "p2", creado=T1),
                         mio("sub-beto", "p9", clave="c9", etiquetas="[]")],
        biblioteca_fijados=[{"usuario": "sub-ana", "ids": '["p2", "p1"]', "actualizado": T1}],
        usuarios=[{"id": "sub-ana", "correo": "ana@ejemplo.com", "creado": T0},
                  {"id": "sub-solo", "correo": "solo@ejemplo.com", "creado": T0}],
        invitaciones_miembros=[{"correo": "Ana@Ejemplo.com", "nombre": "Ana", "plan": "Anual",
                                "categoria": "anual", "precio": "$100", "estado": "ok",
                                "ingreso": T0, "visto_en": T1, "creado": T1}],
        invitaciones_cargas=[{"visto_en": T1, "filas": 1, "creado": T1}],
        coi_estado=[{"usuario": "sub-ana"}],
    )


def copiar(aurora, **kw):
    lineas: list[str] = []
    codigo = aad.copiar(leer=lambda: aad.leer_aurora(aurora.ejecutar), salida=lineas.append, **kw)
    return codigo, "\n".join(lineas)


def todo(os_dynamo) -> dict[str, list[dict]]:
    return aad.leer_dynamo()


# ---------------------------------------------------------------------------
# lo que arma

def test_arma_las_filas_de_cada_seccion_con_el_diseno_de_la_app():
    filas, avisos = aad.armar(aad.leer_aurora(aurora_de_ejemplo().ejecutar))
    assert avisos == []
    clases = filas["clases"]
    assert set(clases) == {("cl-00000001", "CLASE"), ("cl-00000002", "CLASE"),
                           ("cl-00000003", "CLASE"), ("CLAVE#k-1", "CANDADO"),
                           ("CLAVE#k-2", "CANDADO"), ("NUMERO#1", "CANDADO"),
                           ("NUMERO#2", "CANDADO"), ("CONFIG#palabras", "CONFIG")}
    # el número 2 es de la VIVA; la archivada conserva su clave pero no su número
    assert clases[("NUMERO#2", "CANDADO")]["id"] == "cl-00000003"
    archivada = clases[("cl-00000002", "CLASE")]
    assert archivada["archivada_en"] == "2026-10-20 08:30:15.250000"
    assert "resumen" not in archivada and "video_key" not in archivada      # NULL = sin atributo
    viva = clases[("cl-00000003", "CLASE")]
    assert viva["publicada"] is True and viva["bytes"] == 123456789
    assert str(viva["duracion_s"]) == "61.5" and viva["grabada_en"] == "2026-10-01"

    herramientas = filas["herramientas"]
    assert herramientas[("sub-ana", "PROMPT_CLAVE#c1")] == {"pk": "sub-ana", "sk": "PROMPT_CLAVE#c1",
                                                             "id": "p1"}
    assert ("sub-ana", "PROMPT_CLAVE#None") not in herramientas
    assert herramientas[("sub-ana", "PROMPT#p1")]["etiquetas"] == ["uno", "ñandú"]
    # la forma exacta que compara `biblioteca_fijar(antes=…)`
    assert herramientas[("sub-ana", "FIJADOS")]["ids"] == '["p2", "p1"]'

    # el correo del export va en minúsculas y el sub de `usuarios` se le pega
    ana = filas["miembros"][("ana@ejemplo.com", "MIEMBRO")]
    assert ana["sub"] == "sub-ana" and ana["nombre"] == "Ana" and "visto_en" in ana
    # quien tiene cuenta pero no viene en el export: solo correo y sub (no está «en un export»)
    assert filas["miembros"][("solo@ejemplo.com", "MIEMBRO")] == {
        "pk": "solo@ejemplo.com", "sk": "MIEMBRO", "correo": "solo@ejemplo.com", "sub": "sub-solo"}
    assert ("CARGA", "2026-10-20 08:30:15.250000") in filas["sistema"]


def test_dos_cuentas_con_el_mismo_correo_se_queda_la_mas_reciente():
    aurora = AuroraFalsa(usuarios=[
        {"id": "sub-nueva", "correo": "ana@ejemplo.com", "creado": T1},
        {"id": "sub-vieja", "correo": "ana@ejemplo.com", "creado": T0}])
    filas, avisos = aad.armar(aad.leer_aurora(aurora.ejecutar))
    assert filas["miembros"][("ana@ejemplo.com", "MIEMBRO")]["sub"] == "sub-nueva"
    assert len(avisos) == 1 and "sub-nueva" in avisos[0]


def test_dos_clases_vivas_con_el_mismo_numero_no_se_copian():
    aurora = AuroraFalsa(clases=[clase("cl-a", 4), clase("cl-b", 4)])
    with pytest.raises(ValueError, match="número 4"):
        aad.armar(aad.leer_aurora(aurora.ejecutar))


def test_lee_por_paginas_y_una_tabla_que_no_existe_cuenta_vacia(monkeypatch):
    monkeypatch.setattr(aad, "_PAGINA", 2)
    aurora = AuroraFalsa(clases=[clase(f"cl-{i}", i) for i in range(1, 6)])
    del aurora.tablas["clases_config"]
    datos = aad.leer_aurora(aurora.ejecutar)
    assert [f["id"] for f in datos["clases"]] == [f"cl-{i}" for i in range(1, 6)]
    assert sum("FROM clases " in c for c in aurora.consultas) == 3          # 2 + 2 + 1
    assert datos["clases_config"] == []
    assert not any("FROM clases_config" in c for c in aurora.consultas)


def test_espera_a_que_aurora_despierte(monkeypatch):
    """Dev se pausa sola: la primera consulta reintenta mientras Aurora despierta."""
    monkeypatch.setattr(aad, "_PAUSA_S", 0)
    aurora = AuroraFalsa(clases=[clase("cl-1", 1)])
    fallos = {"n": 2}

    def ejecutar(sql, params=None):
        if fallos["n"]:
            fallos["n"] -= 1
            raise db.DespertandoError("la base de datos sigue despertando")
        return aurora.ejecutar(sql, params)

    avisos: list[str] = []
    datos = aad.leer_aurora(ejecutar, aviso=avisos.append)
    assert [f["id"] for f in datos["clases"]] == ["cl-1"]
    assert len(avisos) == 1 and "despertando" in avisos[0]


def test_si_aurora_no_despierta_a_tiempo_se_rinde(monkeypatch):
    monkeypatch.setattr(aad, "_PAUSA_S", 0)
    monkeypatch.setattr(aad, "_ESPERA_DESPERTAR_S", 0)

    def dormida(sql, params=None):
        raise db.DespertandoError("la base de datos sigue despertando")

    with pytest.raises(db.DespertandoError):
        aad.leer_aurora(dormida, aviso=lambda texto: None)


def _columnas_de_aurora(tabla: str) -> set[str]:
    columnas = set()
    for s in db.ESQUEMA:
        m = re.match(rf"\s*CREATE TABLE IF NOT EXISTS {tabla}\s*\((.*)\)\s*$", s, re.S)
        if m:
            for linea in m.group(1).split("\n"):
                palabra = linea.strip().split(" ", 1)[0]
                if re.fullmatch(r"[a-z_]+", palabra) and palabra not in ("primary", "unique"):
                    columnas.add(palabra)
        for t, c in re.findall(r"ALTER TABLE (?:IF EXISTS )?(\w+)\s+ADD COLUMN IF NOT EXISTS (\w+)", s):
            if t == tabla:
                columnas.add(c)
    return columnas


@pytest.mark.parametrize("tabla", list(aad.LECTURAS))
def test_la_copia_lee_todas_las_columnas_de_cada_tabla(tabla):
    """Una columna nueva en Aurora que la copia no lee se perdería en silencio."""
    columnas = _columnas_de_aurora(tabla)
    assert columnas, tabla
    sql = aad.LECTURAS[tabla][0]
    faltan = {c for c in columnas if not re.search(rf"\b{c}\b", sql)}
    faltan -= set(aad.COLUMNAS_QUE_SE_QUEDAN.get(tabla, {}))
    assert not faltan, f"{tabla}: la copia no lee {sorted(faltan)}"


def test_el_entorno_da_el_prefijo_de_las_tablas_y_el_stack_de_aurora():
    assert aad.prefijo_de("dev") == "aws-media-os-dev"
    assert aad.prefijo_de("prod") == "aws-media-os"
    assert 'DbStack(app, "aws-media-db", ' in (RAIZ / "infra" / "app.py").read_text()
    # OS·81: dev ya no declara su base; el nombre se queda para los respaldos de antes
    assert "DbStack(" not in (RAIZ / "infra" / "app_dev.py").read_text().split('"""')[2]
    assert aad.STACK_AURORA == {"prod": "aws-media-db", "dev": "aws-media-db-dev"}


# ---------------------------------------------------------------------------
# sobre el DynamoDB falso

def test_el_ensayo_no_escribe_nada(os_dynamo):
    codigo, texto = copiar(aurora_de_ejemplo(), ejecutar=False)
    assert codigo == 0 and "ENSAYO" in texto
    assert all(not filas for filas in todo(os_dynamo).values())
    assert "coi_estado" in texto and "no se copia" in texto


def test_copiar_deja_lo_que_la_app_lee_y_sus_candados_funcionan(os_dynamo):
    codigo, texto = copiar(aurora_de_ejemplo(), ejecutar=True)
    assert codigo == 0, texto
    assert "Comprobado" in texto

    # clases: lo que lee el API
    assert [c["id"] for c in db.clases_listar()] == ["cl-00000001", "cl-00000003"]
    assert [c["id"] for c in db.clases_listar(archivadas=True)] == ["cl-00000002"]
    viva = db.clases_obtener("cl-00000003")
    assert viva["duracion_s"] == 61.5 and viva["bytes"] == 123456789 and viva["publicada"] is True
    assert viva["creado"] == "2026-10-19T20:00:00Z"
    # el doble clic de una clase copiada devuelve la que ya estaba
    fila, creada = db.clases_crear(id_="cl-nueva", clave="k-1", numero=9, titulo="x", resumen=None,
                                   grabada_en=None, origen="liga", liga="https://l", creado_por="d")
    assert (fila["id"], creada) == ("cl-00000001", False)
    # el número de una viva está tomado; el de la archivada no
    with pytest.raises(db.ClaseNumeroRepetido):
        db.clases_crear(id_="cl-otra", clave="k-x", numero=1, titulo="x", resumen=None,
                        grabada_en=None, origen="liga", liga="https://l", creado_por="d")
    assert db.clases_restaurar("cl-00000002") is None          # su 2 lo tiene la cl-00000003

    # biblioteca
    assert [m["id"] for m in db.biblioteca_mios("sub-ana")] == ["p2", "p1"]
    assert db.biblioteca_mios("sub-beto")[0]["etiquetas"] == []
    assert db.biblioteca_fijados("sub-ana") == ["p2", "p1"]
    assert db.biblioteca_fijar("sub-ana", ["p1"], antes=["p2", "p1"]) is True     # el texto cuadra
    previo, creado = db.biblioteca_crear_mio("sub-ana", id_="p-nuevo", clave="c1", titulo="t",
                                             para_que="", prompt="p", categoria="c",
                                             etiquetas=[], origen="coi", tope=30)
    assert (previo["id"], creado) == ("p1", False)

    # el sub se encuentra por el índice del login
    from boto3.dynamodb.conditions import Key
    r = os_dynamo.tabla("miembros").query(IndexName="por_sub",
                                          KeyConditionExpression=Key("sub").eq("sub-ana"))
    assert [i["pk"] for i in r["Items"]] == ["ana@ejemplo.com"]


def test_copiar_dos_veces_deja_lo_mismo(os_dynamo):
    aurora = aurora_de_ejemplo()
    assert copiar(aurora, ejecutar=True)[0] == 0
    antes = todo(os_dynamo)
    codigo, texto = copiar(aurora, ejecutar=True)
    assert codigo == 0 and "no hay nada que copiar" in texto
    assert todo(os_dynamo) == antes


def test_lo_que_cambio_en_aurora_se_actualiza_y_lo_que_sobra_se_borra(os_dynamo):
    aurora = aurora_de_ejemplo()
    assert copiar(aurora, ejecutar=True)[0] == 0
    # entre dos copias: se archivó la Clase 1 y se borró un prompt con clave
    aurora.tablas["clases"][0]["archivada_en"] = T1
    aurora.tablas["biblioteca_mios"] = [m for m in aurora.tablas["biblioteca_mios"] if m["id"] != "p1"]
    aurora.tablas["biblioteca_fijados"][0]["ids"] = '["p2"]'
    codigo, texto = copiar(aurora, ejecutar=False)
    assert codigo == 0 and "ENSAYO" in texto
    codigo, texto = copiar(aurora, ejecutar=True)
    assert codigo == 0, texto
    llaves = {(f["pk"], f["sk"]) for f in todo(os_dynamo)["clases"]}
    assert ("NUMERO#1", "CANDADO") not in llaves and ("CLAVE#k-1", "CANDADO") in llaves
    herramientas = {(f["pk"], f["sk"]) for f in todo(os_dynamo)["herramientas"]}
    assert ("sub-ana", "PROMPT#p1") not in herramientas
    assert ("sub-ana", "PROMPT_CLAVE#c1") not in herramientas
    assert db.biblioteca_fijados("sub-ana") == ["p2"]
    # el 1 quedó libre de verdad
    fila, creada = db.clases_crear(id_="cl-uno", clave="k-uno", numero=1, titulo="x", resumen=None,
                                   grabada_en=None, origen="liga", liga="https://l", creado_por="d")
    assert creada


def test_no_copia_encima_de_un_entorno_que_ya_usa_dynamodb(os_dynamo):
    aurora = aurora_de_ejemplo()
    assert copiar(aurora, ejecutar=True)[0] == 0
    # la app ya corre sobre DynamoDB: alguien usó COI
    os_dynamo.tabla("herramientas").put_item(Item={"pk": "sub-ana", "sk": "COI", "dia": "2026-10-21",
                                                   "usos": 1, "fallos": 0})
    aurora.tablas["clases"][0]["titulo"] = "cambió"
    codigo, texto = copiar(aurora, ejecutar=True)
    assert codigo == 1 and "NO SE COPIÓ" in texto and "COI" in texto
    assert db.clases_obtener("cl-00000001")["titulo"] == "Clase 1"
    # en dev, a propósito
    codigo, texto = copiar(aurora, ejecutar=True, forzar=True)
    assert codigo == 0, texto
    assert db.clases_obtener("cl-00000001")["titulo"] == "cambió"
    coi = os_dynamo.tabla("herramientas").get_item(Key={"pk": "sub-ana", "sk": "COI"})
    assert "Item" in coi, "la copia no toca lo que no escribe"


def test_no_copia_si_el_contador_de_envios_va_adelante(os_dynamo):
    aurora = aurora_de_ejemplo()
    os_dynamo.tabla("sistema").put_item(Item={"pk": "CONTADOR", "sk": "invitaciones_envios", "n": 7})
    codigo, texto = copiar(aurora, ejecutar=True)
    assert codigo == 1 and "invitaciones_envios va en 7" in texto


def test_no_copia_si_el_contador_de_costos_ya_anoto_y_no_lo_borra(os_dynamo):
    from pipeline.dynamo import costos
    aurora = aurora_de_ejemplo()
    assert copiar(aurora, ejecutar=True)[0] == 0
    assert costos.sumar("coi", "sub-ana", 0.002)          # la app ya corre sobre DynamoDB
    aurora.tablas["clases"][0]["titulo"] = "cambió"
    codigo, texto = copiar(aurora, ejecutar=True)
    assert codigo == 1 and "costos" in texto
    assert copiar(aurora, ejecutar=True, forzar=True)[0] == 0
    assert costos.del_mes()["total"]["llamadas"] == 1, "la copia no toca lo que no escribe"


def test_sin_las_tablas_el_ensayo_cuenta_y_la_copia_no_corre(os_dynamo):
    os_dynamo.cliente.delete_table(TableName="prueba-os-clases")
    codigo, texto = copiar(aurora_de_ejemplo(), ejecutar=False)
    assert codigo == 0 and "no existen todavía" in texto
    codigo, _ = copiar(aurora_de_ejemplo(), ejecutar=True)
    assert codigo == 1


# ---------------------------------------------------------------------------
# de punta a punta con un Postgres de verdad

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = dict_row = None

SOCK = os.environ.get("COI_PG_SOCK", "")
HAY_PG = psycopg is not None and bool(SOCK and os.path.exists(SOCK))
BASE_PG = "copia_prueba"
_PARAM = re.compile(r"(?<![:\w]):([A-Za-z_][A-Za-z0-9_]*)")


class Shim:
    """`db.ejecutar` sobre Postgres, como el Data API: una sentencia, autocommit, `:nombre`."""

    def __init__(self):
        self._tl = threading.local()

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
        return [{k: (str(v) if hasattr(v, "isoformat") else v) for k, v in f.items()}
                for f in cur.fetchall()]


@pytest.fixture
def aurora_pg(monkeypatch):
    if not HAY_PG:
        pytest.skip("sin Postgres: define COI_PG_SOCK con el directorio del socket")
    with psycopg.connect(host=SOCK, user="postgres", dbname="postgres", autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{BASE_PG}" WITH (FORCE)')
        c.execute(f"CREATE DATABASE \"{BASE_PG}\" ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C' "
                  "TEMPLATE template0")
    shim = Shim()
    monkeypatch.setattr(db, "ejecutar", shim.ejecutar)
    monkeypatch.setenv("STATE_BACKEND", "postgres")
    for sentencia in db.ESQUEMA:
        shim.ejecutar(sentencia)
    yield shim
    with psycopg.connect(host=SOCK, user="postgres", dbname="postgres", autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{BASE_PG}" WITH (FORCE)')


_FECHA = re.compile(r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d")


def _parejo(valor):
    """Para comparar: las fechas como instante (Postgres recorta los ceros de los microsegundos;
    DynamoDB los guarda siempre) y los sets como listas ordenadas."""
    from pipeline import invitaciones as inv
    if isinstance(valor, str) and _FECHA.match(valor):
        return inv.fecha(valor).isoformat()
    if isinstance(valor, dict):
        return {k: _parejo(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_parejo(v) for v in valor]
    if isinstance(valor, set):
        return sorted(_parejo(v) for v in valor)
    return valor


def _llenar_aurora():
    """Aurora con un poco de todo, escrito por las mismas funciones que usa la app."""
    from pipeline import invitaciones as inv
    # clases: viva con video medido, archivada, viva que reusó el número, y config
    db.clases_crear(id_="cl-00000001", clave="k-1", numero=1, titulo="Uno", resumen="r",
                    grabada_en="2026-10-01", origen="liga", liga="https://l", creado_por="dueno")
    db.clases_crear(id_="cl-00000002", clave="k-2", numero=2, titulo="Dos", resumen=None,
                    grabada_en=None, origen="archivo", liga=None, creado_por="dueno")
    assert db.clases_archivar("cl-00000002")
    db.clases_crear(id_="cl-00000003", clave=None, numero=2, titulo="Dos bis", resumen=None,
                    grabada_en=None, origen="archivo", liga=None, creado_por="dueno")
    key = "clases/cl-00000003/video.mp4"
    assert db.clases_a_subiendo("cl-00000003", key, "video.mp4", 1000, "a" * 32)
    assert db.clases_confirmar("cl-00000003", key, 1000, 1000, "video.mp4", "a" * 32)
    assert db.clases_medida("cl-00000003", key, 61.25)
    db.ejecutar("INSERT INTO clases_config (clave, valor) VALUES ('palabras', 'Skool, Claude')")

    # biblioteca
    for i, clave in enumerate(["c1", None, "c3"]):
        db.biblioteca_crear_mio("sub-ana", id_=f"p{i}", clave=clave, titulo=f"T{i}", para_que="x",
                                prompt=f"P{i}", categoria="Escritura", etiquetas=["a", "ñ"],
                                origen="coi", tope=30)
    db.biblioteca_crear_mio("sub-beto", id_="q1", clave="c1", titulo="B", para_que="",
                            prompt="Q", categoria="Ideas", etiquetas=[], origen="coi", tope=30)
    db.biblioteca_fijar("sub-ana", ["p2", "p0"])

    # usuarios (cuentas de Cognito)
    db.ejecutar("INSERT INTO usuarios (id, email) VALUES ('sub-ana', 'Ana@Ejemplo.com'), "
                "('sub-solo', 'solo@ejemplo.com'), ('local', NULL)")

    # invitador
    db.invitaciones_guardar_miembros(
        [{"correo": "Ana@Ejemplo.com", "nombre": "Ana", "plan": "Anual", "categoria": "anual",
          "precio": "$100", "ingreso": "2026-09-01T10:00:00+00:00"},
         {"correo": "beto@ejemplo.com", "nombre": "Beto", "plan": "Mensual",
          "categoria": "mensual", "precio": "$10", "ingreso": None, "estado": "revisar"}],
        "2026-10-20T09:00:00+00:00")
    db.invitaciones_fijar_estado("beto@ejemplo.com", "excluido")
    db.invitaciones_ajustar("ensayo", tope=30, cada_dias=2, nota="primera")
    db.invitaciones_ajustar("activo", tope=40, cada_dias=1)
    ahora = inv.fecha("2026-10-21T15:00:00+00:00")
    corte = inv.corte_del_dia(ahora).isoformat()
    desde = "2026-10-20T15:00:00+00:00"
    id_bot, _ = db.invitaciones_reclamar("ana@ejemplo.com", 0, corte=corte, tope=40, desde=desde)
    db.invitaciones_marcar(id_bot, "enviado")
    id_fallo, _ = db.invitaciones_reclamar("beto@ejemplo.com", 0, corte=corte, tope=40, desde=desde)
    db.invitaciones_marcar(id_fallo, "fallo:UserNotFound", "no existe")
    db.invitaciones_anotar_manual("ana@ejemplo.com", True, "reenvío a mano")
    db.invitaciones_anotar_historial("viejo@ejemplo.com", 0, "2026-08-01 10:00:00+00", "export-1.csv")
    return corte


def _lo_que_lee_la_app(corte: str) -> dict:
    ids_clases = ["cl-00000001", "cl-00000002", "cl-00000003"]
    return {
        "clases_listar": db.clases_listar(),
        "clases_archivadas": db.clases_listar(archivadas=True),
        "clases_obtener": [db.clases_obtener(i) for i in ids_clases],
        "mios_ana": db.biblioteca_mios("sub-ana"),
        "mios_beto": db.biblioteca_mios("sub-beto"),
        "contar_ana": db.biblioteca_contar_mios("sub-ana"),
        "ids_ana": db.biblioteca_ids_mios("sub-ana", ["p0", "p1", "q1", "nada"]),
        "fijados_ana": db.biblioteca_fijados("sub-ana"),
        "fijados_beto": db.biblioteca_fijados("sub-beto"),
        "interruptor": db.invitaciones_interruptor(),
        "vigentes": sorted(db.invitaciones_miembros_vigentes(), key=lambda m: m["correo"]),
        "todos": sorted(db.invitaciones_miembros_todos(), key=lambda m: m["correo"]),
        "envios": db.invitaciones_envios(),
        "envios_fallo": db.invitaciones_envios(("fallo:UserNotFound",)),
        "envios_de_ana": db.invitaciones_envios_de("ana@ejemplo.com"),
        "estado_beto": db.invitaciones_estado_miembro("beto@ejemplo.com"),
        "estado_solo": db.invitaciones_estado_miembro("solo@ejemplo.com"),
        "gastado": db.invitaciones_gastado_desde(corte),
    }


def test_despues_de_copiar_la_app_lee_lo_mismo_que_en_aurora(aurora_pg, os_dynamo, monkeypatch):
    monkeypatch.delenv("OS_BACKEND")                    # Aurora: las funciones de db.py
    corte = _llenar_aurora()
    en_aurora = _lo_que_lee_la_app(corte)
    # que la comparación no pase en vacío
    assert [len(en_aurora[k]) for k in ("clases_listar", "clases_archivadas", "mios_ana",
                                         "fijados_ana", "vigentes", "envios", "envios_fallo")] \
        == [2, 1, 3, 2, 2, 3, 1]
    assert en_aurora["estado_beto"] == "excluido" and en_aurora["gastado"] == 2

    lineas: list[str] = []
    codigo = aad.copiar(ejecutar=True, leer=lambda: aad.leer_aurora(aurora_pg.ejecutar),
                        salida=lineas.append)
    assert codigo == 0, "\n".join(lineas)

    monkeypatch.setenv("OS_BACKEND", "dynamo")          # el cambio de M4/M5
    en_dynamo = _lo_que_lee_la_app(corte)
    # Diferencia a propósito (pipeline/dynamo/invitaciones.py): el correo del miembro se guarda en
    # minúsculas; Aurora guardaba el del export tal cual (y quien lo lee lo normaliza).
    for lista in ("vigentes", "todos"):
        for m in en_aurora[lista]:
            m["correo"] = m["correo"].lower()
    for clave in en_aurora:
        assert _parejo(en_dynamo[clave]) == _parejo(en_aurora[clave]), clave

    # y lo que sigue funciona encima de lo copiado: el bot no repite un paso ya mandado
    from pipeline import invitaciones as inv
    ahora = inv.fecha("2026-10-21T16:00:00+00:00")
    _, por_que = db.invitaciones_reclamar("ana@ejemplo.com", 0,
                                          corte=inv.corte_del_dia(ahora).isoformat(), tope=40,
                                          desde="2026-10-21T15:30:00+00:00")
    assert por_que is not None
