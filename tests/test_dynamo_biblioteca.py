"""M2 — la Biblioteca sobre DynamoDB (`pipeline/dynamo/biblioteca.py`), con las mismas pruebas
de comportamiento que `tests/test_coi_postgres.py` corre contra un Postgres real.

Todo pasa por `db.biblioteca_*` con OS_BACKEND=dynamo (moto en memoria, cada llamada atómica
como en el servicio real). La fixture `dyn` (de `test_dynamo_coi`) cuenta las operaciones. Lo que allá era «una sentencia» aquí es «una escritura» (o una transacción)."""
from __future__ import annotations

import json
import re
import time
import uuid

import pytest

from pipeline import db
from pipeline.dynamo import base
from pipeline.dynamo import biblioteca as bib
from test_coi_mundo import casa_de_prueba  # noqa: F401
from test_dynamo_coi import api, dyn, en_hilos, nuevo  # noqa: F401 — fixtures y ayudas compartidas


def mio(u, n=0, **kw):
    campos = dict(id_=f"mio-{uuid.uuid4().hex[:12]}", clave=None, titulo=f"T{n}", para_que="", prompt=f"P{n}",
                  categoria="guion", etiquetas=["a", "b"], origen="coi", tope=100)
    campos.update(kw)
    return db.biblioteca_crear_mio(u, **campos), campos["id_"]


def _item(dyn, u, sk):
    return dyn.tabla("herramientas").get_item(Key={"pk": u, "sk": sk}, ConsistentRead=True).get("Item")


def _fechar(dyn, u, id_, creado: str):
    """Lo que en Postgres era `UPDATE biblioteca_mios SET creado = …`."""
    dyn.tabla("herramientas").update_item(Key={"pk": u, "sk": "PROMPT#" + id_},
                                          UpdateExpression="SET creado = :c",
                                          ExpressionAttributeValues={":c": creado})


# ---------------------------------------------------------------------------
# guardar y listar

def test_crear_listar_y_el_mas_nuevo_primero(dyn):
    u = nuevo()
    (r1, creado1), id1 = mio(u, 1)
    assert creado1 is True and r1["id"] == id1 and r1["etiquetas"] == ["a", "b"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", r1["creado"])
    ids = [id1]
    for n in range(2, 9):                  # ocho guardados DENTRO del mismo segundo: el orden no puede ser azar
        time.sleep(0.005)
        ids.append(mio(u, n)[1])
    assert [m["id"] for m in db.biblioteca_mios(u)] == list(reversed(ids))
    assert set(db.biblioteca_mios(u)[0]) == {"id", "titulo", "para_que", "prompt", "categoria", "etiquetas", "origen", "creado"}


def test_creado_es_el_del_reloj_en_utc_con_z(dyn):
    dyn.reloj("2026-10-16 18:20:00.987654+00:00")
    u = nuevo()
    (r, _), id_ = mio(u, 1)
    assert r["creado"] == "2026-10-16T18:20:00Z" == db.biblioteca_mios(u)[0]["creado"]
    assert _item(dyn, u, "PROMPT#" + id_)["creado"] == "2026-10-16 18:20:00.987654"   # completo en el ítem


@pytest.mark.parametrize("cuantos", [0, 1, 7, 8, 9, 16, 25])
def test_listar_los_mios_en_paginas_completos_y_en_orden(dyn, monkeypatch, cuantos):
    """DynamoDB corta cada respuesta a 1 MB: los «míos» se leen por páginas y salen todos, en orden."""
    monkeypatch.setattr(bib, "_PAGINA", db.PAGINA_MIOS)
    u = nuevo()
    ids = []
    for n in range(cuantos):
        ids.append(mio(u, n)[1])
        time.sleep(0.001)
    antes = len(dyn.llamadas)
    assert [m["id"] for m in db.biblioteca_mios(u)] == list(reversed(ids))
    consultas = dyn.llamadas[antes:]
    assert set(consultas) == {"query"}                              # por llave, nunca un scan
    assert cuantos // db.PAGINA_MIOS + 1 >= len(consultas) >= max(1, -(-cuantos // db.PAGINA_MIOS))


@pytest.mark.parametrize("otra_pestana", ["borra uno aun no leido", "guarda uno nuevo", "borra uno ya leido"])
def test_los_mios_no_se_repiten_ni_se_saltan_si_otra_pestana_escribe_entre_paginas(dyn, monkeypatch, otra_pestana):
    """Cada página es UNA consulta aparte (sin snapshot): la siguiente arranca DESPUÉS de la llave de la
    última leída, así que un borrado o un guardado de otra pestaña en medio no corre nada."""
    monkeypatch.setattr(bib, "_PAGINA", db.PAGINA_MIOS)
    u = nuevo()
    ids = []
    for n in range(db.PAGINA_MIOS + 4):
        ids.append(mio(u, n)[1])
        time.sleep(0.001)
    ordenados = sorted(ids)                                          # el orden en que DynamoDB los pagina
    original, hecho = bib._tabla, []

    class ConLaOtraPestana:
        def __init__(self, tabla):
            self._t = tabla

        def query(self, **kw):
            r = self._t.query(**kw)
            if not hecho and "Select" not in kw:
                hecho.append(1)                                      # justo después de leer la primera página
                if otra_pestana == "guarda uno nuevo":
                    mio(u, 99)
                else:
                    db.biblioteca_borrar_mio(u, ordenados[-1] if otra_pestana == "borra uno aun no leido"
                                             else ordenados[0])
            return r

        def __getattr__(self, nombre):
            return getattr(self._t, nombre)

    monkeypatch.setattr(bib, "_tabla", lambda: ConLaOtraPestana(original()))
    leidos = [m["id"] for m in db.biblioteca_mios(u)]
    assert hecho, "la carrera no se disparó: la prueba no probó nada"
    assert len(leidos) == len(set(leidos)), "una fila salió dos veces"
    borrado = {"borra uno aun no leido": ordenados[-1], "borra uno ya leido": ordenados[0]}.get(otra_pestana)
    assert set(ids) - {borrado} <= set(leidos), "una fila viva se saltó"
    if otra_pestana == "borra uno aun no leido":
        assert borrado not in leidos                                 # su página aún no se leía: ya no sale


def test_los_mios_con_la_misma_fecha_o_con_microsegundos_distintos_salen_en_orden_y_sin_perder_ninguno(dyn, monkeypatch):
    monkeypatch.setattr(bib, "_PAGINA", db.PAGINA_MIOS)
    u = nuevo()
    iguales = sorted(mio(u, n)[1] for n in range(db.PAGINA_MIOS + 4))
    for i in iguales:
        _fechar(dyn, u, i, "2026-10-16 18:20:00.123456")
    cercanos = [mio(u, 100 + n)[1] for n in range(5)]
    for n, i in enumerate(cercanos):                                  # 18:20:01.00000N: el mismo segundo
        _fechar(dyn, u, i, f"2026-10-16 18:20:01.{n + 1:06d}")
    leidos = [m["id"] for m in db.biblioteca_mios(u)]
    assert leidos == list(reversed(cercanos)) + iguales             # más nuevo primero; los empates, por id
    assert len(leidos) == len(set(leidos)) == len(iguales) + len(cercanos)


def test_el_aislamiento_de_los_mios_tambien_paginando(dyn, monkeypatch):
    monkeypatch.setattr(bib, "_PAGINA", 3)
    a, b = nuevo(), nuevo()
    ids_a = []
    for n in range(db.PAGINA_MIOS + 2):
        ids_a.append(mio(a, n)[1])
        time.sleep(0.001)
    [mio(b, n) for n in range(db.PAGINA_MIOS + 2)]
    assert [m["id"] for m in db.biblioteca_mios(a)] == list(reversed(ids_a))
    assert db.biblioteca_contar_mios(a) == db.biblioteca_contar_mios(b) == db.PAGINA_MIOS + 2


def test_cien_mios_del_tamano_maximo_se_leen_completos(dyn):
    """100 «míos» de 16 000 «ñ» pasan de 1 MB: DynamoDB los entrega en varias páginas y salen todos.
    Cada ítem queda muy por debajo del tope de 400 KB por ítem."""
    from server import biblioteca_api
    tam = biblioteca_api.MAX_PROMPT
    u = nuevo()
    for n in range(100):
        assert mio(u, n, prompt="ñ" * tam, titulo="é" * biblioteca_api.MAX_TITULO, tope=100)[0][1] is True
    assert mio(u, 100, prompt="x", tope=100)[0] is None              # el 101 no cabe
    antes = len(dyn.llamadas)
    todos = db.biblioteca_mios(u)
    assert len(todos) == 100 and all(len(m["prompt"]) == tam for m in todos)
    assert len(dyn.llamadas) - antes >= 3                            # 100 × ~32 KB ≈ 3.2 MB: varias páginas
    tamano = len(json.dumps(base.limpio(_item(dyn, u, "PROMPT#" + todos[0]["id"])), ensure_ascii=False).encode())
    assert tamano < 100 * 1024                                       # el tope de DynamoDB es 400 KB por ítem


def test_texto_con_acentos_comillas_y_saltos_se_guarda_tal_cual(dyn):
    u = nuevo()
    texto = "#CONTEXTO\nEres «ñoño», dices 'hola' y \"adiós\"; 100% {llaves} :dos_puntos \\ barra\n\n#OBJETIVO\n✓"
    (r, _), _ = mio(u, prompt=texto, titulo="Tí'tulo \"raro\"", etiquetas=["ñ", "é"])
    assert r["prompt"] == texto and r["titulo"] == "Tí'tulo \"raro\"" and r["etiquetas"] == ["ñ", "é"]
    leido = db.biblioteca_mios(u)[0]
    assert leido == r


def test_etiquetas_vacias_y_para_que_vacio(dyn):
    u = nuevo()
    (r, _), _ = mio(u, etiquetas=[], para_que="")
    assert r["etiquetas"] == [] and r["para_que"] == ""
    assert db.biblioteca_mios(u)[0]["etiquetas"] == [] and db.biblioteca_mios(u)[0]["para_que"] == ""


# ---------------------------------------------------------------------------
# la clave: idempotente por persona

def test_la_clave_hace_idempotente_el_guardado(dyn):
    u, clave = nuevo(), uuid.uuid4().hex
    (a, creado_a), _ = mio(u, clave=clave)
    (b, creado_b), _ = mio(u, clave=clave)
    assert (creado_a, creado_b) == (True, False) and a == b
    assert len(db.biblioteca_mios(u)) == 1
    assert "clave" not in a                                          # la clave no sale


def test_16_hilos_con_la_misma_clave_crean_uno_solo_y_todos_ven_el_mismo(dyn):
    for _ in range(10):
        u, clave = nuevo(), uuid.uuid4().hex
        resultados = en_hilos(16, lambda i: mio(u, i, clave=clave)[0])
        assert sum(1 for _r, creado in resultados if creado) == 1
        assert len({r["id"] for r, _c in resultados}) == 1
        assert len(db.biblioteca_mios(u)) == 1


def test_la_misma_clave_de_otra_persona_es_otro_registro(dyn):
    a, b, clave = nuevo(), nuevo(), uuid.uuid4().hex
    (ra, _), _ = mio(a, clave=clave)
    (rb, creado), _ = mio(b, clave=clave)
    assert creado is True and ra["id"] != rb["id"]


def test_reintentar_con_una_clave_que_otra_persona_tambien_tiene_devuelve_lo_propio(dyn):
    a, b, clave = nuevo(), nuevo(), uuid.uuid4().hex
    (rb, _), _ = mio(b, clave=clave, titulo="PRIVADO DE B", prompt="secreto de B")
    (ra, creado_a), _ = mio(a, clave=clave, titulo="DE A", prompt="secreto de A")
    assert creado_a is True and ra["id"] != rb["id"]
    for _ in range(3):
        (otra_a, creado), _ = mio(a, clave=clave, titulo="DE A", prompt="secreto de A")
        assert creado is False and otra_a["id"] == ra["id"] and otra_a["titulo"] == "DE A"
        (otra_b, creado), _ = mio(b, clave=clave, titulo="PRIVADO DE B", prompt="secreto de B")
        assert creado is False and otra_b["id"] == rb["id"] and otra_b["prompt"] == "secreto de B"
    assert len(db.biblioteca_mios(a)) == len(db.biblioteca_mios(b)) == 1


def test_un_id_que_choca_devuelve_none_y_no_escribe_nada(dyn):
    u = nuevo()
    (r, _), id_ = mio(u, 1)
    clave = uuid.uuid4().hex
    assert mio(u, 2, id_=id_)[0] is None                             # el id al azar chocó
    assert mio(u, 3, id_=id_, clave=clave)[0] is None                # con clave nueva tampoco
    assert _item(dyn, u, "PROMPT_CLAVE#" + clave) is None            # la transacción no dejó la clave suelta
    assert db.biblioteca_mios(u) == [r]
    assert mio(u, 4, clave=clave)[0][1] is True                      # la clave sigue libre


def test_borrar_libera_la_clave(dyn):
    u, clave = nuevo(), uuid.uuid4().hex
    (r, _), id_ = mio(u, 1, clave=clave)
    assert _item(dyn, u, "PROMPT_CLAVE#" + clave)["id"] == id_
    assert db.biblioteca_borrar_mio(u, id_) is True
    assert _item(dyn, u, "PROMPT_CLAVE#" + clave) is None
    (r2, creado), id2 = mio(u, 2, clave=clave)
    assert creado is True and r2["id"] == id2 != id_


def test_el_tope_de_mios_y_borrar_siempre_se_puede(dyn):
    u = nuevo()
    (r, _), _ = mio(u, 0, clave="f" * 32, tope=3)
    for n in (1, 2):
        assert mio(u, n, tope=3)[0][1] is True
    assert mio(u, 9, tope=3)[0] is None                              # lleno
    assert db.biblioteca_contar_mios(u) == 3
    # repetir una clave existente con la lista llena sigue siendo idempotente
    assert mio(u, 0, clave="f" * 32, tope=3)[0] == (r, False)
    borrar = db.biblioteca_mios(u)[0]["id"]
    assert db.biblioteca_borrar_mio(u, borrar) is True
    assert mio(u, 9, tope=3)[0] is not None


def test_las_filas_de_clave_y_de_fijados_no_cuentan_para_el_tope(dyn):
    u = nuevo()
    mio(u, 1, clave=uuid.uuid4().hex, tope=2)
    db.biblioteca_fijar(u, ["casa-a"])
    db.coi_tomar(u, "a", 3, 60)                                      # el COI vive bajo la misma pk
    assert db.biblioteca_contar_mios(u) == 1
    assert mio(u, 2, tope=2)[0][1] is True
    assert len(db.biblioteca_mios(u)) == 2


# ---------------------------------------------------------------------------
# borrar y fijar

def test_borrar_un_mio_lo_saca_de_los_fijados_sin_alterar_el_orden(dyn):
    u = nuevo()
    (_, _), a = mio(u, 1)
    (_, _), b = mio(u, 2)
    db.biblioteca_fijar(u, ["casa-uno", a, b])
    antes = dyn.escrituras()
    assert db.biblioteca_borrar_mio(u, a) is True
    assert dyn.escrituras() - antes == 1                             # UNA transacción
    assert db.biblioteca_fijados(u) == ["casa-uno", b]
    assert db.biblioteca_borrar_mio(u, a) is False                   # ya no existe


def test_borrar_el_ultimo_fijado_deja_la_lista_vacia_y_no_null(dyn):
    u = nuevo()
    (_, _), a = mio(u, 1)
    db.biblioteca_fijar(u, [a])
    db.biblioteca_borrar_mio(u, a)
    assert db.biblioteca_fijados(u) == []
    assert _item(dyn, u, "FIJADOS")["ids"] == "[]"


def test_borrar_sin_fila_de_fijados_funciona(dyn):
    u = nuevo()
    (_, _), a = mio(u, 1)
    assert _item(dyn, u, "FIJADOS") is None
    assert db.biblioteca_borrar_mio(u, a) is True
    assert _item(dyn, u, "FIJADOS") is None


def test_borrar_cuando_otra_pestana_cambia_los_fijados_en_medio_reintenta(dyn, monkeypatch):
    """La transacción compara la lista que se leyó: si otra pestaña fijó algo entre la lectura y la
    escritura, la transacción no pasa, se vuelve a leer y el borrado conserva lo de la otra pestaña."""
    u = nuevo()
    (_, _), a = mio(u, 1)
    (_, _), b = mio(u, 2)
    db.biblioteca_fijar(u, [a, b])
    original, hecho = dyn.base.cliente, []

    class ConLaOtraPestana:
        def __init__(self, cliente):
            self._c = cliente

        def transact_write_items(self, **kw):
            if not hecho:
                hecho.append(1)
                db.biblioteca_fijar(u, ["casa-z", a, b])
            return self._c.transact_write_items(**kw)

    monkeypatch.setattr(dyn.base, "cliente", lambda: ConLaOtraPestana(original()))
    assert db.biblioteca_borrar_mio(u, a) is True
    assert hecho and db.biblioteca_fijados(u) == ["casa-z", b]
    assert db.biblioteca_ids_mios(u, [a, b]) == {b}


def test_dos_borrados_simultaneos_del_mismo_solo_uno_gana(dyn):
    for _ in range(5):
        u = nuevo()
        (_, _), a = mio(u, 1, clave=uuid.uuid4().hex)
        db.biblioteca_fijar(u, ["casa-a", a])
        resultados = en_hilos(8, lambda i: db.biblioteca_borrar_mio(u, a))
        assert sum(resultados) == 1
        assert db.biblioteca_fijados(u) == ["casa-a"] and db.biblioteca_mios(u) == []


def test_fijar_reemplaza_y_el_orden_se_conserva(dyn):
    u = nuevo()
    assert db.biblioteca_fijados(u) == []
    db.biblioteca_fijar(u, ["casa-b", "casa-a", "casa-c"])
    assert db.biblioteca_fijados(u) == ["casa-b", "casa-a", "casa-c"]
    db.biblioteca_fijar(u, ["casa-c"])
    assert db.biblioteca_fijados(u) == ["casa-c"]
    db.biblioteca_fijar(u, [])
    assert db.biblioteca_fijados(u) == []


def test_fijar_con_antes_solo_escribe_si_nadie_lo_cambio(dyn):
    u = nuevo()
    assert db.biblioteca_fijar(u, ["casa-a"], []) is True              # sin fila: lo esperado es la lista vacía
    assert db.biblioteca_fijados(u) == ["casa-a"]
    assert db.biblioteca_fijar(u, ["casa-b"], []) is False             # la pantalla creía [] y ya no lo es
    assert db.biblioteca_fijados(u) == ["casa-a"]                      # y no se escribió nada
    assert db.biblioteca_fijar(u, ["casa-b", "casa-a"], ["casa-a"]) is True
    assert db.biblioteca_fijar(u, ["casa-c"], ["casa-a"]) is False     # el orden y el contenido deben coincidir
    assert db.biblioteca_fijar(u, ["casa-c"], ["casa-a", "casa-b"]) is False
    assert db.biblioteca_fijados(u) == ["casa-b", "casa-a"]
    assert db.biblioteca_fijar(u, [], ["casa-b", "casa-a"]) is True    # vaciar también es una escritura con antes
    assert db.biblioteca_fijar(u, ["casa-x"], ["casa-b"]) is False
    assert db.biblioteca_fijados(u) == []
    assert db.biblioteca_fijar(u, ["casa-y"], []) is True              # con fila vacía, `antes=[]` coincide
    assert db.biblioteca_fijar(u, ["casa-z"]) is True                   # sin `antes` escribe siempre, como antes
    assert db.biblioteca_fijados(u) == ["casa-z"]


def test_fijar_con_antes_y_fila_inexistente_solo_gana_el_que_espera_vacio(dyn):
    u = nuevo()
    assert db.biblioteca_fijar(u, ["casa-a"], ["casa-z"]) is False     # esperaba algo que nunca existió
    assert db.biblioteca_fijados(u) == [] and _item(dyn, u, "FIJADOS") is None


def test_fijar_con_antes_es_una_sola_escritura(dyn):
    u = nuevo()
    db.biblioteca_fijar(u, ["casa-a"])
    antes = len(dyn.llamadas)
    db.biblioteca_fijar(u, ["casa-b"], ["casa-a"])
    assert dyn.llamadas[antes:] == ["put_item"]


def test_fijados_con_acentos_se_comparan_bien(dyn):
    u = nuevo()
    assert db.biblioteca_fijar(u, ["casa-ñ", "mio-é"], []) is True
    assert db.biblioteca_fijados(u) == ["casa-ñ", "mio-é"]
    assert db.biblioteca_fijar(u, ["casa-x"], ["casa-ñ", "mio-é"]) is True


@pytest.mark.parametrize("hay_fila", [False, True])
def test_12_hilos_que_fijan_con_la_misma_lista_vieja_gana_exactamente_uno_y_sus_ids_quedan(dyn, hay_fila):
    for _ in range(10):
        u = nuevo()
        antes = []
        if hay_fila:
            db.biblioteca_fijar(u, ["casa-vieja"])
            antes = ["casa-vieja"]
        resultados = en_hilos(12, lambda i: db.biblioteca_fijar(u, [f"casa-h{i}"], antes))
        assert sum(resultados) == 1, resultados
        ganador = resultados.index(True)
        assert db.biblioteca_fijados(u) == [f"casa-h{ganador}"]


def test_ids_mios_son_solo_los_de_esa_persona(dyn):
    a, b = nuevo(), nuevo()
    (_, _), ida = mio(a, 1)
    (_, _), idb = mio(b, 1)
    assert db.biblioteca_ids_mios(a, [ida, idb, "casa-x"]) == {ida}
    assert db.biblioteca_ids_mios(b, [ida, idb]) == {idb}
    assert db.biblioteca_ids_mios(a, []) == set()
    assert db.biblioteca_ids_mios(a, [ida, ida]) == {ida}
    assert db.biblioteca_ids_mios(a, ["x" * 2000]) == set()          # una llave imposible no rompe nada


def test_ids_mios_con_muchos_ids_consulta_una_vez(dyn):
    u = nuevo()
    mios = [mio(u, n)[1] for n in range(5)]
    pedidos = mios + [f"mio-{n:012x}" for n in range(40)]
    antes = len(dyn.llamadas)
    assert db.biblioteca_ids_mios(u, pedidos) == set(mios)
    assert dyn.llamadas[antes:] == ["query"]


def test_borrar_el_de_otra_persona_no_borra_nada(dyn):
    a, b = nuevo(), nuevo()
    (_, _), ida = mio(a, 1)
    db.biblioteca_fijar(a, [ida])
    assert db.biblioteca_borrar_mio(b, ida) is False
    assert [m["id"] for m in db.biblioteca_mios(a)] == [ida] and db.biblioteca_fijados(a) == [ida]
    assert db.biblioteca_mios(b) == []


# ---------------------------------------------------------------------------
# el API completo sobre DynamoDB

def test_api_la_biblioteca_completa(api):
    c = api.c
    casa = [p["id"] for p in c.get("/api/biblioteca").json()["casa"]]
    g = {"titulo": "Mi plan", "prompt": "#CONTEXTO\nx", "categoria": "guion", "etiquetas": ["a"], "origen": "coi",
         "clave": uuid.uuid4().hex}
    r1, r2 = c.post("/api/biblioteca/mios", json=g), c.post("/api/biblioteca/mios", json=g)
    assert (r1.status_code, r2.status_code) == (201, 200) and r1.json() == r2.json()
    mio_id = r1.json()["prompt"]["id"]
    assert c.put("/api/biblioteca/fijados", json={"ids": [casa[2], mio_id, casa[0]]}).json()["fijados"] == [casa[2], mio_id, casa[0]]
    assert c.put("/api/biblioteca/fijados", json={"ids": casa[:4]}).json()["detail"]["codigo"] == "demasiados"
    assert c.get("/api/biblioteca").json()["fijados"] == [casa[2], mio_id, casa[0]]
    assert c.delete(f"/api/biblioteca/mios/{mio_id}").status_code == 200
    d = c.get("/api/biblioteca").json()
    assert d["mios"] == [] and d["fijados"] == [casa[2], casa[0]]
    assert c.delete(f"/api/biblioteca/mios/{mio_id}").status_code == 404


def test_api_dos_put_con_la_misma_lista_esperada_uno_gana_y_el_otro_recibe_la_vigente(api):
    c = api.c
    casa = [p["id"] for p in c.get("/api/biblioteca").json()["casa"]]
    assert c.put("/api/biblioteca/fijados", json={"ids": [casa[0]], "esperada": []}).status_code == 200
    for _ronda in range(6):
        ahora = c.get("/api/biblioteca").json()["fijados"]
        resultados = en_hilos(2, lambda i: api.TestClient(api.app).put(
            "/api/biblioteca/fijados", json={"ids": [casa[1 + i], casa[0]], "esperada": ahora}))
        assert sorted(r.status_code for r in resultados) == [200, 409], [r.status_code for r in resultados]
        perdedor = next(r for r in resultados if r.status_code == 409).json()["detail"]
        ganador = next(r for r in resultados if r.status_code == 200).json()["fijados"]
        assert perdedor["codigo"] == "cambiaron" and perdedor["fijados"] == ganador
        assert c.get("/api/biblioteca").json()["fijados"] == ganador
        assert c.put("/api/biblioteca/fijados", json={"ids": [casa[0]], "esperada": ganador}).status_code == 200


def test_api_la_biblioteca_no_deja_ver_fijar_ni_borrar_lo_de_otra_persona(api):
    c = api.c
    mio_id = c.post("/api/biblioteca/mios", json={"titulo": "Privado", "prompt": "p"}).json()["prompt"]["id"]
    api.persona["u"] = nuevo()
    d = c.get("/api/biblioteca").json()
    assert d["mios"] == [] and d["fijados"] == []
    r = c.put("/api/biblioteca/fijados", json={"ids": [mio_id]})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "desconocido"
    assert c.delete(f"/api/biblioteca/mios/{mio_id}").status_code == 404


def test_api_la_lista_llena_es_409_y_borrar_libera(api, monkeypatch):
    from server import biblioteca_api
    monkeypatch.setattr(biblioteca_api, "MAX_MIOS", 2)
    c = api.c
    ids = [c.post("/api/biblioteca/mios", json={"titulo": f"T{n}", "prompt": "p"}).json()["prompt"]["id"] for n in range(2)]
    r = c.post("/api/biblioteca/mios", json={"titulo": "T3", "prompt": "p"})
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "lleno"
    assert c.delete(f"/api/biblioteca/mios/{ids[0]}").status_code == 200
    assert c.post("/api/biblioteca/mios", json={"titulo": "T3", "prompt": "p"}).status_code == 201


def test_api_guardar_no_gasta_un_uso_de_coi(api):
    api.c.post("/api/biblioteca/mios", json={"titulo": "T", "prompt": "p"})
    assert db.coi_estado(api.persona["u"])["usos"] == 0 and api.modelo.llamadas == 0
