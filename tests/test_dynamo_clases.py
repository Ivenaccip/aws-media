"""M2 — el catálogo de clases sobre DynamoDB (pipeline/dynamo/clases.py), con las MISMAS pruebas.

Tres capas:

  1. Las pruebas de la API de tests/test_clases_admin.py (todas las que usan `mundo` o `bd`) corren
     aquí otra vez con la base en DynamoDB: este archivo redefine la fixture `bd` y `mundo` la toma
     por nombre. Si una ruta del admin se comporta distinto con OS_BACKEND=dynamo, cae aquí.
  2. Las pruebas de la variante Postgres real de ese archivo (`test_pg_*`), portadas a DynamoDB: cada
     cambio de estado exige su estado de origen, una sola gana, la clave y el número.
  3. Lo propio de DynamoDB: las filas candado (NUMERO#, CLAVE#) se mueven con la clase, y un mismo
     recorrido da lo mismo en Aurora (si hay Postgres local) que en DynamoDB.

El DynamoDB es el falso de moto (fixture `os_dynamo` de conftest.py). moto no serializa las llamadas
entre hilos como el servicio real; `bd` las serializa con un candado (cada llamada a DynamoDB es
atómica, como en AWS), así que las carreras de aquí prueban que la CONDICIÓN de cada escritura es la
correcta.
"""
from __future__ import annotations

import inspect
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

import test_clases_admin as admin
from pipeline import clases, db
from test_clases_admin import TOKEN, base_pg, mundo, pg  # noqa: F401 — fixtures por nombre

pytest.importorskip("moto")


@pytest.fixture
def bd(os_dynamo, monkeypatch):
    """La base de las pruebas de la API: DynamoDB (moto), con cada llamada atómica.

    Los registradores del SDK van en INFO, como en la Lambda (server/app.py fija INFO en la raíz):
    la prueba de «ningún log lleva el texto de nadie» baja la raíz a DEBUG, y en DEBUG botocore
    escribe el cuerpo entero de cada respuesta de DynamoDB. Eso no es un log de la app (con Aurora
    por el Data API pasaba lo mismo con los parámetros del SQL); los de la app se siguen revisando."""
    from moto.core.botocore_stubber import BotocoreStubber
    candado = threading.RLock()
    original = BotocoreStubber.process_request

    def atomica(self, request):
        with candado:
            return original(self, request)
    monkeypatch.setattr(BotocoreStubber, "process_request", atomica)
    antes = {}
    for nombre in ("botocore", "boto3", "urllib3", "moto"):
        registrador = logging.getLogger(nombre)
        antes[nombre] = registrador.level
        registrador.setLevel(max(registrador.level, logging.INFO))
    yield os_dynamo
    for nombre, nivel in antes.items():
        logging.getLogger(nombre).setLevel(nivel)


# 1. las pruebas de la API, otra vez, sobre DynamoDB --------------------------------------------------
_IMPORTADAS = []
for _nombre, _fn in list(vars(admin).items()):
    if _nombre.startswith("test_") and inspect.isfunction(_fn):
        _params = inspect.signature(_fn).parameters
        if "mundo" in _params or "bd" in _params:
            globals()[_nombre] = _fn
            _IMPORTADAS.append(_nombre)


def test_se_importaron_las_pruebas_de_la_api():
    assert len(_IMPORTADAS) >= 75, _IMPORTADAS
    assert "test_la_base_compara_el_token_dentro_de_la_misma_sentencia" in _IMPORTADAS


# --- utilidades ------------------------------------------------------------------------------------

def crear(i, numero, **kw):
    datos = dict(id_=f"cl-{i:08x}", clave=f"clave-de-prueba-{i}", numero=numero, titulo="t", resumen=None,
                 grabada_en=None, origen="archivo", liga=None, creado_por="u")
    datos.update(kw)
    return db.clases_crear(**datos)


def filas(os_dynamo) -> list[dict]:
    return os_dynamo.base.recorrer_todo(os_dynamo.tabla("clases"))


def candado(os_dynamo, pk) -> dict | None:
    return os_dynamo.tabla("clases").get_item(Key={"pk": pk, "sk": "CANDADO"}).get("Item")


def _columnas_de_aurora() -> list[str]:
    return re.findall(r"AS (\w+)", db._COLS_CLASE)


# 2. las de Postgres real, portadas -----------------------------------------------------------------

def test_la_clase_sale_con_las_mismas_columnas_y_tipos_que_en_aurora(bd):
    c, creada = crear(1, 4, titulo="Cómo hablarle a la IA · ñandú 日本語 🙂", resumen="Para qué sirve",
                      grabada_en="2026-03-12", origen="liga", liga="https://vimeo.com/1", creado_por="sub-u")
    assert creada is True
    assert list(c) == _columnas_de_aurora()
    assert c["titulo"] == "Cómo hablarle a la IA · ñandú 日本語 🙂" and c["grabada_en"] == "2026-03-12"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", c["creado"]) and c["archivada_en"] is None
    assert (c["estado"], c["publicada"], c["indice_version"], c["bytes"], c["duracion_s"]) == \
           ("borrador", False, 0, None, None)
    assert db.clases_obtener(c["id"]) == c
    crudo = bd.tabla("clases").get_item(Key={"pk": c["id"], "sk": "CLASE"})["Item"]
    assert (crudo["creado_por"], crudo["publicada"], crudo["indice_version"]) == ("sub-u", False, 0)
    for privada in ("clave", "creado_por", "transcript_key"):
        assert privada not in c


def test_una_sola_gana_por_cada_comparar_y_cambiar_de_estado(bd):
    """El molde de coi_tomar: 16 hilos piden la subida a la vez y gana UNO."""
    crear(10, 1)
    tope = threading.Barrier(16)

    def pedir(i):
        tope.wait(10)
        return db.clases_a_subiendo("cl-0000000a", "clases/cl-0000000a/video.mp4", f"n{i}.mp4", 100 + i,
                                    clases.token_nuevo())
    with ThreadPoolExecutor(16) as pool:
        resultados = list(pool.map(pedir, range(16)))
    assert len([r for r in resultados if r is not None]) == 1
    ganadora = next(r for r in resultados if r is not None)
    final = db.clases_obtener("cl-0000000a")
    assert final["bytes"] == ganadora["bytes"] and final["estado"] == "subiendo"
    assert final["subida_token"] == ganadora["subida_token"]


def test_cada_transicion_exige_su_estado_de_origen(bd):
    a = crear(1, 1)[0]["id"]
    k = f"clases/{a}/video.mp4"
    # nada sale de `borrador` salvo la subida
    assert db.clases_cancelar(a) is None
    assert db.clases_confirmar(a, k, 10, 10, None) is None
    assert db.clases_medida(a, k, 5.0) is None and db.clases_medida_fallo(a, k, "x") is False
    assert db.clases_a_subiendo(a, k, "n.mp4", 10, TOKEN)["estado"] == "subiendo"
    # nada sale de `subiendo` salvo confirmar y cancelar
    assert db.clases_a_subiendo(a, k, "n.mp4", 10, TOKEN) is None
    assert db.clases_medida(a, k, 5.0) is None
    assert db.clases_confirmar(a, "clases/otra/video.mp4", 10, 10, None) is None
    assert db.clases_confirmar(a, k, 11, 10, None) is None, "bytes declarados distintos"
    hecha = db.clases_confirmar(a, k, 10, 12, None)
    assert (hecha["estado"], hecha["bytes"], hecha["nombre_original"]) == ("subido", 12, "n.mp4")
    # nada sale de `subido` salvo medir y archivar
    assert db.clases_cancelar(a) is None and db.clases_a_subiendo(a, k, "n.mp4", 10, TOKEN) is None
    assert db.clases_confirmar(a, k, 12, 12, None) is None
    assert db.clases_medida(a, "otra-clave", 5.0) is None
    assert db.clases_medida(a, k, 5.0)["duracion_s"] == 5.0
    assert isinstance(db.clases_obtener(a)["duracion_s"], float)
    assert db.clases_medida_fallo(a, k, "no se pudo medir") is True
    assert db.clases_obtener(a)["error"] == "no se pudo medir"
    assert db.clases_medida(a, k, 3720.4)["error"] is None, "medir bien borra el aviso"
    assert db.clases_obtener(a)["duracion_s"] == 3720.4
    # y archivada no se toca nada, salvo restaurar
    assert db.clases_archivar(a) is True
    assert db.clases_medida(a, k, 9.0) is None and db.clases_editar(a, {"titulo": "x"}) is None
    assert db.clases_medida_fallo(a, k, "x") is False
    assert db.clases_obtener(a)["estado"] == "subido"
    assert db.clases_restaurar(a)["archivada_en"] is None


def test_una_clase_de_liga_no_se_sube(bd):
    a = crear(1, 1, origen="liga", liga="https://vimeo.com/1")[0]["id"]
    assert db.clases_a_subiendo(a, f"clases/{a}/video.mp4", "n.mp4", 10, TOKEN) is None
    assert db.clases_obtener(a)["estado"] == "borrador"


def test_cancelar_olvida_la_subida_y_confirmar_conserva_el_nombre_si_no_llega_otro(bd):
    a = crear(1, 1)[0]["id"]
    k = f"clases/{a}/video.mp4"
    db.clases_a_subiendo(a, k, "primero.mp4", 10, TOKEN)
    vuelta = db.clases_cancelar(a, TOKEN)
    assert (vuelta["estado"], vuelta["video_key"], vuelta["nombre_original"], vuelta["bytes"],
            vuelta["subida_token"], vuelta["duracion_s"], vuelta["error"]) == \
           ("borrador", None, None, None, None, None, None)
    db.clases_a_subiendo(a, k, "segundo.mp4", 10, TOKEN)
    assert db.clases_confirmar(a, k, 10, 10, "renombrado.mp4")["nombre_original"] == "renombrado.mp4"


def test_la_clave_repetida_en_paralelo_deja_una_fila_y_los_ocho_ven_la_misma(bd):
    tope = threading.Barrier(8)

    def crear_uno(i):
        tope.wait(10)
        return db.clases_crear(id_=clases.id_nuevo(), clave="la-misma-clave-1", numero=3, titulo=f"t{i}",
                               resumen=None, grabada_en=None, origen="archivo", liga=None, creado_por="u")
    with ThreadPoolExecutor(8) as pool:
        rs = list(pool.map(crear_uno, range(8)))
    assert sum(1 for _, creada in rs if creada) == 1
    assert len({c["id"] for c, _ in rs}) == 1
    assert len([f for f in filas(bd) if f["sk"] == "CLASE"]) == 1


def test_la_misma_clave_devuelve_la_que_existia_aunque_traiga_otro_numero_o_titulo(bd):
    primera, creada = crear(1, 5, titulo="original")
    otra = crear(2, 6, titulo="otro")[0]
    assert creada is True
    segunda, creada2 = crear(3, otra["numero"], clave="clave-de-prueba-1", titulo="cambiado")
    assert creada2 is False and segunda == primera


def test_numero_repetido_solo_entre_vivas(bd):
    a = crear(1, 50)[0]
    with pytest.raises(db.ClaseNumeroRepetido):
        crear(2, 50)
    assert len([f for f in filas(bd) if f["sk"] == "CLASE"]) == 1
    db.clases_archivar(a["id"])
    b, creada = crear(3, 50)
    assert creada is True and b["numero"] == 50, "el número de una archivada se puede volver a usar"
    assert db.clases_restaurar(a["id"]) is None, "restaurar no le quita el número a la viva"
    assert db.clases_obtener(a["id"])["archivada_en"] is not None


def test_el_id_repetido_es_clase_id_repetido(bd):
    crear(1, 1)
    with pytest.raises(db.ClaseIdRepetido):
        db.clases_crear(id_="cl-00000001", clave="otra-clave", numero=2, titulo="t", resumen=None,
                        grabada_en=None, origen="archivo", liga=None, creado_por="u")
    assert candado(bd, "NUMERO#2") is None and candado(bd, "CLAVE#otra-clave") is None, \
        "la transacción no dejó candados a medias"


def test_los_checks_de_la_tabla_se_respetan(bd):
    for numero, origen in ((0, "archivo"), (1000, "archivo"), (5, "youtube")):
        with pytest.raises(ValueError):
            crear(1, numero, origen=origen)
    assert filas(bd) == []


def test_editar_cambia_solo_lo_enviado_y_none_borra(bd):
    a = crear(1, 1, resumen="r", grabada_en="2026-01-02")[0]
    nueva = db.clases_editar(a["id"], {"titulo": "nuevo", "resumen": None})
    assert (nueva["titulo"], nueva["resumen"], nueva["grabada_en"], nueva["numero"]) == \
           ("nuevo", None, "2026-01-02", 1)
    assert db.clases_editar(a["id"], {"grabada_en": "2025-12-31"})["grabada_en"] == "2025-12-31"
    assert db.clases_editar("cl-ffffffff", {"titulo": "x"}) is None


def test_editar_el_numero_mueve_su_candado_y_a_uno_ajeno_no(bd):
    a = crear(1, 7)[0]
    b = crear(2, 8)[0]
    assert db.clases_editar(a["id"], {"numero": 8}) is None, "el 8 es de otra viva"
    assert db.clases_obtener(a["id"])["numero"] == 7
    assert db.clases_editar(a["id"], {"numero": 7, "titulo": "mismo número"})["titulo"] == "mismo número"
    movida = db.clases_editar(a["id"], {"numero": 9})
    assert movida["numero"] == 9
    assert candado(bd, "NUMERO#7") is None and candado(bd, "NUMERO#9")["id"] == a["id"]
    assert candado(bd, "NUMERO#8")["id"] == b["id"]
    c, creada = crear(3, 7)
    assert creada is True, "el 7 quedó libre"


def test_editar_el_numero_en_paralelo_gana_una_sola(bd):
    ids = [crear(i, i)[0]["id"] for i in range(1, 9)]
    tope = threading.Barrier(8)

    def mover(i):
        tope.wait(10)
        return db.clases_editar(ids[i], {"numero": 99})
    with ThreadPoolExecutor(8) as pool:
        rs = list(pool.map(mover, range(8)))
    assert len([r for r in rs if r is not None]) == 1
    assert sorted(c["numero"] for c in db.clases_listar()).count(99) == 1


def test_archivar_suelta_el_numero_conserva_la_clave_y_su_fecha(bd):
    bd.reloj("2026-10-19 20:00:00+00")
    a = crear(1, 4)[0]
    bd.reloj("2026-10-19 21:00:00+00")
    assert db.clases_archivar(a["id"]) is True
    assert candado(bd, "NUMERO#4") is None and candado(bd, "CLAVE#clave-de-prueba-1")["id"] == a["id"]
    primera = db.clases_obtener(a["id"])
    assert primera["archivada_en"] == "2026-10-19T21:00:00Z"
    bd.reloj("2026-10-19 22:00:00+00")
    assert db.clases_archivar(a["id"]) is True
    otra = db.clases_obtener(a["id"])
    assert otra["archivada_en"] == "2026-10-19T21:00:00Z", "archivar otra vez conserva la fecha"
    assert otra["actualizado"] == "2026-10-19T22:00:00Z"
    assert otra["estado"] == primera["estado"]
    assert db.clases_archivar("cl-ffffffff") is False


def test_restaurar_vuelve_a_tomar_el_numero(bd):
    a = crear(1, 4)[0]
    db.clases_archivar(a["id"])
    assert db.clases_restaurar(a["id"])["archivada_en"] is None
    assert candado(bd, "NUMERO#4")["id"] == a["id"]
    assert db.clases_restaurar(a["id"]) is None, "ya estaba viva"
    assert db.clases_restaurar("cl-ffffffff") is None
    with pytest.raises(db.ClaseNumeroRepetido):
        crear(2, 4)


def test_un_candado_que_ya_era_de_la_misma_clase_no_la_bloquea(bd):
    """Un candado viejo de la propia clase (p. ej. de una copia desde Aurora) no la deja sin restaurar."""
    a = crear(1, 4)[0]
    db.clases_archivar(a["id"])
    bd.tabla("clases").put_item(Item={"pk": "NUMERO#4", "sk": "CANDADO", "id": a["id"]})
    assert db.clases_restaurar(a["id"])["archivada_en"] is None


def test_la_lista_va_por_numero_y_las_archivadas_por_fecha(bd):
    ids = {}
    for n in (30, 10, 20):
        c, _ = db.clases_crear(id_=clases.id_nuevo(), clave=f"clave-numero-{n}", numero=n, titulo=f"t{n}",
                               resumen=None, grabada_en=None, origen="archivo", liga=None, creado_por="u")
        ids[n] = c["id"]
    assert [c["numero"] for c in db.clases_listar(False)] == [10, 20, 30]
    bd.reloj("2026-10-19 20:00:00+00")
    db.clases_archivar(ids[30])
    bd.reloj("2026-10-19 20:00:01+00")
    db.clases_archivar(ids[10])
    assert [c["numero"] for c in db.clases_listar(True)] == [10, 30], "la archivada más reciente primero"
    assert [c["numero"] for c in db.clases_listar(False)] == [20]
    assert all(c["id"].startswith("cl-") for c in db.clases_listar(False) + db.clases_listar(True)), \
        "las filas candado no salen en la lista"


def test_la_lista_corta_en_el_limite(bd, monkeypatch):
    monkeypatch.setattr(db, "LIMITE_CLASES", 3)
    for i in range(1, 6):
        crear(i, i)
    assert [c["numero"] for c in db.clases_listar()] == [1, 2, 3]


# 3. el mismo recorrido en Aurora y en DynamoDB ------------------------------------------------------

def _recorrido() -> list:
    """Todas las funciones, en un orden que pasa por cada caso. Las fechas se reducen a «hay o no»."""
    def limpia(x):
        if isinstance(x, dict):
            return {k: (v is not None) if k in ("creado", "actualizado", "archivada_en", "indexada_en")
                    else v for k, v in x.items()}
        if isinstance(x, tuple):
            return tuple(limpia(v) for v in x)
        if isinstance(x, list):
            return [limpia(v) for v in x]
        return x

    salida = []
    anota = lambda x: salida.append(limpia(x))  # noqa: E731
    a = crear(1, 1, resumen="r", grabada_en="2026-03-12")
    anota(a)
    anota(crear(2, 2, origen="liga", liga="https://vimeo.com/1"))
    anota(crear(9, 7, clave="clave-de-prueba-1"))                 # la misma clave: la de antes
    for intento in (lambda: crear(3, 1),):
        try:
            intento()
        except db.ClaseNumeroRepetido:
            anota("numero_repetido")
    a_id, k = "cl-00000001", "clases/cl-00000001/video.mp4"
    anota(db.clases_editar(a_id, {"numero": 2}))
    anota(db.clases_editar(a_id, {"numero": 5, "resumen": None, "titulo": "nuevo"}))
    anota(db.clases_a_subiendo(a_id, k, "n.mp4", 10, TOKEN))
    anota(db.clases_cancelar(a_id, "f" * 32))
    anota(db.clases_confirmar(a_id, k, 10, 11, None, TOKEN))
    anota(db.clases_medida(a_id, k, 12.5))
    anota(db.clases_medida_fallo(a_id, k, "aviso"))
    anota(db.clases_obtener(a_id))
    anota(db.clases_archivar(a_id))
    anota(db.clases_archivar(a_id))
    anota(db.clases_listar(True))
    anota(crear(4, 5))
    anota(db.clases_restaurar(a_id))
    anota(db.clases_archivar("cl-00000004"))
    anota(db.clases_restaurar(a_id))
    anota(db.clases_restaurar(a_id))
    anota(db.clases_listar(False))
    anota(db.clases_obtener("cl-ffffffff"))
    return salida


def test_el_mismo_recorrido_da_lo_mismo_en_aurora_y_en_dynamodb(pg, os_dynamo, monkeypatch):
    monkeypatch.delenv("OS_BACKEND")
    en_aurora = _recorrido()
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    en_dynamo = _recorrido()
    assert en_dynamo == en_aurora
