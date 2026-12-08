"""M2 · invitaciones — el invitador sobre DynamoDB (moto) da lo mismo que sobre Aurora.

Todo se llama por `db.<función>` con OS_BACKEND=dynamo (fixture `os_dynamo`), así que se
prueba también el despacho. Lo que se protege es lo mismo que en tests/test_invitaciones.py
y tests/test_acceso.py, ahora contra las filas de verdad:

  * el bot no manda dos veces el mismo paso (candado BOT#<paso>), y un fallo lo suelta;
  * la página manda una clave por correo al día (candado PAGINA#<día>);
  * el cupo del día no se pasa, ni con hilos a la vez (contador CUPO#<día> condicionado),
    y `gastado_desde` dice lo mismo que las filas;
  * el límite por IP, el export vigente tras una carga completa, el estado que el dueño
    fijó sobrevive a la siguiente carga, y el historial es idempotente;
  * y de punta a punta: worker/invitador.py, POST /api/acceso/nueva-clave y
    tools/invitaciones.py (historial y cargar) corriendo sobre DynamoDB.
"""
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from pipeline import db
from pipeline import invitaciones as inv
from pipeline.dynamo import invitaciones as modulo
# los dobles de Cognito, SNS y los formatos reales de tools/ (y su fixture `bot`)
from tests.test_invitaciones import (POOL, POOL_REAL, _carpeta_real, _error, bot,  # noqa: F401
                                     herramienta, miembro, usuario)

UTC = timezone.utc
AHORA = datetime(2026, 10, 22, 16, 0, tzinfo=UTC)          # el de tests/test_invitaciones.py
CORTE = inv.corte_del_dia(AHORA)                             # 2026-10-22 09:00 UTC
C = CORTE.isoformat()
ANTES = (AHORA - timedelta(hours=1)).isoformat()             # una foto de antes de lo de ahora
DESPUES = (AHORA + timedelta(seconds=1)).isoformat()         # una foto que ya no lo ve reciente
HACE_24 = (AHORA - timedelta(hours=24)).isoformat()          # el «desde» de la página
V1, V2, V3 = ("2026-10-20T10:00:00+00:00", "2026-10-21T10:00:00+00:00",
              "2026-10-22T10:00:00+00:00")


@pytest.fixture
def dyn(os_dynamo):
    os_dynamo.reloj("2026-10-22 16:00:00+00")
    return os_dynamo


def reclamar(correo, paso=0, detalle=None, *, tope=35, desde=ANTES, corte=C):
    return db.invitaciones_reclamar(correo, paso, detalle, corte=corte, tope=tope, desde=desde)


def pagina(correo, paso=0, *, tope=40, desde=HACE_24, corte=C):
    return db.invitaciones_reclamar_pagina(correo, paso, corte=corte, tope=tope, desde=desde)


def todas() -> list[dict]:
    """Todos los envíos, de cualquier resultado, por id."""
    return sorted((modulo._envio(f) for f in modulo._todas_las_invitaciones()),
                  key=lambda f: f["id"])


def _fila(correo, estado="ok", **kw):
    fila = {"correo": correo, "nombre": correo.split("@")[0], "plan": "anual",
            "categoria": "anual", "precio": "$197", "ingreso": "2026-10-01T00:00:00+00:00",
            "estado": estado}
    fila.update(kw)
    return fila


def _contadores_cuadran(dyn):
    """El contador CUPO de cada día == las filas vivas de ese día."""
    from boto3.dynamodb.conditions import Key
    vivas = modulo._todas_las_invitaciones(resultados=inv.VIVOS)
    por_dia = Counter(modulo._dia_cupo(dyn.base.de_texto_utc(f["creado"])) for f in vivas)
    cupos = {f["sk"]: int(f["n"]) for f in dyn.tabla("sistema").query(
        KeyConditionExpression=Key("pk").eq("CUPO"))["Items"] if int(f["n"])}
    assert cupos == dict(por_dia)


def _a_la_vez(n, fn):
    """`fn(i)` en n hilos que arrancan juntos. → los resultados, en orden de i."""
    barrera, resultados, errores = threading.Barrier(n), [None] * n, []

    def correr(i):
        barrera.wait()
        try:
            resultados[i] = fn(i)
        except Exception as err:                    # noqa: BLE001 — se reporta abajo
            errores.append(err)
    hilos = [threading.Thread(target=correr, args=(i,)) for i in range(n)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert not errores, errores
    return resultados


# ---------------------------------------------------------------------------
# el interruptor

def test_el_interruptor_nace_apagado_hereda_y_la_ultima_fila_manda(dyn):
    assert db.invitaciones_interruptor() is None
    assert db.invitaciones_ajustar("ensayo") == {
        "modo": "ensayo", "tope": 40, "cada_dias": 1, "nota": None,
        "creado": "2026-10-22 16:00:00.000000"}
    db.invitaciones_ajustar("activo", tope=12, cada_dias=3, nota="prueba")
    # el mismo instante (reloj fijo): manda la fila nueva, como el ORDER BY id DESC
    vigente = db.invitaciones_ajustar("apagado")
    assert (vigente["modo"], vigente["tope"], vigente["cada_dias"], vigente["nota"]) == (
        "apagado", 12, 3, None)
    for malo in ({"modo": "prendido"}, {"modo": "activo", "tope": 51},
                 {"modo": "activo", "tope": -1}, {"modo": "activo", "cada_dias": 0},
                 {"modo": "activo", "cada_dias": 15}):
        with pytest.raises(ValueError):
            db.invitaciones_ajustar(**malo)
    assert db.invitaciones_interruptor() == vigente
    assert db.invitaciones_ajustar("activo", tope=0)["tope"] == 0, "0 es 0, no 40"


# ---------------------------------------------------------------------------
# el export de Skool

def test_sin_carga_completa_no_hay_export(dyn):
    assert db.invitaciones_miembros_vigentes() == []
    assert db.invitaciones_miembros_todos() == []


def test_la_carga_es_el_export_vigente_y_no_pisa_el_estado(dyn):
    assert db.invitaciones_guardar_miembros([_fila("a@x.com"), _fila("b@x.com", "revisar")], V1) == 2
    vig = {f["correo"]: f for f in db.invitaciones_miembros_vigentes()}
    assert vig["a@x.com"] == {
        "correo": "a@x.com", "nombre": "a", "plan": "anual", "categoria": "anual",
        "precio": "$197", "ingreso": "2026-10-01 00:00:00.000000", "estado": "ok",
        "visto_en": "2026-10-20 10:00:00.000000"}
    assert vig["b@x.com"]["estado"] == "revisar"
    assert db.invitaciones_fijar_estado(" B@X.com", "ok") is True
    assert db.invitaciones_fijar_estado("a@x.com", "excluido") is True
    # segunda carga: «a» ya no viene, «b» trae otro plan y «revisar» (no pisa el ok), «c» es nueva
    db.invitaciones_guardar_miembros(
        [_fila("b@x.com", "revisar", plan="mensual"),
         _fila("C@x.com", "revisar", ingreso=None, nombre=None)], V2)
    vig = {f["correo"]: f for f in db.invitaciones_miembros_vigentes()}
    assert set(vig) == {"b@x.com", "c@x.com"}
    assert (vig["b@x.com"]["estado"], vig["b@x.com"]["plan"]) == ("ok", "mensual")
    assert vig["c@x.com"]["estado"] == "revisar"
    assert vig["c@x.com"]["ingreso"] is None and vig["c@x.com"]["nombre"] is None
    todos = {f["correo"]: f for f in db.invitaciones_miembros_todos()}
    assert set(todos) == {"a@x.com", "b@x.com", "c@x.com"}
    assert db.invitaciones_estado_miembro("A@x.com") == "excluido", "en cualquier export"
    assert db.invitaciones_estado_miembro("nadie@x.com") is None
    assert db.invitaciones_fijar_estado("nadie@x.com", "ok") is False
    with pytest.raises(ValueError):
        db.invitaciones_fijar_estado("a@x.com", "borrado")


def test_una_carga_que_truena_a_la_mitad_no_queda_como_vigente(dyn, monkeypatch):
    db.invitaciones_guardar_miembros([_fila("a@x.com"), _fila("b@x.com")], V1)
    original, vistos = modulo._update_miembro, []

    def truena(f, visto, creado):
        vistos.append(f["correo"])
        if len(vistos) == 2:
            raise RuntimeError("se cayó la red")
        return original(f, visto, creado)
    monkeypatch.setattr(modulo, "_update_miembro", truena)
    with pytest.raises(RuntimeError):
        db.invitaciones_guardar_miembros([_fila("a@x.com"), _fila("n@x.com"), _fila("b@x.com")], V2)
    # sigue valiendo la carga 1; lo que la 2 alcanzó a escribir trae su visto_en (mayor)
    assert {f["correo"]: f["visto_en"][:10] for f in db.invitaciones_miembros_vigentes()} == {
        "a@x.com": "2026-10-21", "b@x.com": "2026-10-20"}
    monkeypatch.setattr(modulo, "_update_miembro", original)
    db.invitaciones_guardar_miembros([_fila("a@x.com"), _fila("n@x.com")], V3)
    assert sorted(f["correo"] for f in db.invitaciones_miembros_vigentes()) == ["a@x.com", "n@x.com"]


def test_correr_la_misma_carga_dos_veces_deja_lo_mismo(dyn):
    from boto3.dynamodb.conditions import Key
    filas = [_fila("a@x.com"), _fila("b@x.com", "revisar")]
    db.invitaciones_guardar_miembros(filas, V1)
    antes = sorted(db.invitaciones_miembros_todos(), key=lambda f: f["correo"])
    assert db.invitaciones_guardar_miembros(filas + [_fila("c@x.com")], V1) == 3
    despues = sorted(db.invitaciones_miembros_todos(), key=lambda f: f["correo"])
    assert despues[:2] == antes
    cargas = dyn.tabla("sistema").query(KeyConditionExpression=Key("pk").eq("CARGA"))["Items"]
    assert [int(c["filas"]) for c in cargas] == [2], "ON CONFLICT DO NOTHING: queda la primera"


def test_la_carga_no_toca_lo_que_otras_secciones_guardan_en_la_fila(dyn):
    llave = {"pk": "a@x.com", "sk": "MIEMBRO"}
    dyn.tabla("miembros").put_item(Item={**llave, "sub": "uuid-a"})
    assert db.invitaciones_estado_miembro("a@x.com") is None, "tiene fila, no export"
    assert db.invitaciones_fijar_estado("a@x.com", "ok") is False
    assert db.invitaciones_miembros_todos() == []
    db.invitaciones_guardar_miembros([_fila("a@x.com", "revisar")], V1)
    item = dyn.tabla("miembros").get_item(Key=llave)["Item"]
    assert item["sub"] == "uuid-a" and item["estado"] == "revisar"


# ---------------------------------------------------------------------------
# el bot: un paso una sola vez

def test_el_bot_no_manda_dos_veces_el_mismo_paso(dyn):
    id_, porque = reclamar("N@x.com", 0, "nuevo")
    assert isinstance(id_, int) and porque is None
    assert reclamar("n@x.com", 0, desde=DESPUES) == (None, "ya_mandado"), "enviándose"
    db.invitaciones_marcar(id_, "enviado")
    assert reclamar("n@x.com", 0, desde=DESPUES) == (None, "ya_mandado"), "enviado"
    id2, porque = reclamar("n@x.com", 1, desde=DESPUES)
    assert porque is None and id2 > id_, "el paso siguiente es otro candado"
    assert [(f["paso"], f["resultado"], f["detalle"]) for f in db.invitaciones_envios()] == [
        (0, "enviado", "nuevo"), (1, "enviando", None)]


def test_un_fallo_suelta_el_paso_y_el_cupo(dyn):
    id_, _ = reclamar("n@x.com", 0, "nuevo")
    assert db.invitaciones_gastado_desde(C) == 1
    db.invitaciones_marcar(id_, "fallo:LimitExceededException", "se acabó")
    assert db.invitaciones_gastado_desde(C) == 0
    assert db.invitaciones_envios() == [] and db.invitaciones_envios_de("n@x.com") == []
    (fila,) = db.invitaciones_envios(("fallo:LimitExceededException",))
    assert (fila["id"], fila["detalle"]) == (id_, "se acabó")
    id2, porque = reclamar("n@x.com", 0, desde=DESPUES)
    assert porque is None and id2 != id_
    _contadores_cuadran(dyn)


def test_el_ensayo_no_bloquea_ni_gasta(dyn):
    db.invitaciones_anotar("N@x.com", 0, "bot", "ensayo", "nuevo")
    assert db.invitaciones_gastado_desde(C) == 0
    assert db.invitaciones_envios_de("n@x.com") == []
    assert reclamar("n@x.com", 0)[1] is None
    with pytest.raises(ValueError):            # como el índice único de Postgres
        db.invitaciones_anotar("n@x.com", 0, "bot", "enviado")
    for paso, origen in ((4, "bot"), (-1, "bot"), (0, "robot")):
        with pytest.raises(ValueError):
            db.invitaciones_anotar("n@x.com", paso, origen, "ensayo")


def test_marcar_conserva_el_detalle_e_ignora_un_id_que_no_existe(dyn):
    id_, _ = reclamar("n@x.com", 0, "nuevo · anual")
    db.invitaciones_marcar(id_, "enviado")
    assert db.invitaciones_envios()[0]["detalle"] == "nuevo · anual", "COALESCE"
    db.invitaciones_marcar(999_999, "enviado")
    assert [f["id"] for f in todas()] == [id_]
    # de fallo otra vez a vivo: retoma su candado y su lugar en el cupo
    db.invitaciones_marcar(id_, "fallo:X")
    db.invitaciones_marcar(id_, "enviado", "a mano")
    assert db.invitaciones_gastado_desde(C) == 1
    assert reclamar("n@x.com", 0, desde=DESPUES) == (None, "ya_mandado")
    _contadores_cuadran(dyn)


# ---------------------------------------------------------------------------
# el cupo del día

def test_el_cupo_del_dia_se_respeta_y_dice_por_que(dyn):
    assert reclamar("a@x.com", tope=2)[1] is None
    assert reclamar("b@x.com", tope=2)[1] is None
    assert reclamar("c@x.com", tope=2) == (None, "sin_cupo")
    assert reclamar("a@x.com", tope=2, desde=DESPUES) == (None, "sin_cupo"), \
        "lleno y ya mandado: Postgres también decía sin_cupo"
    assert db.invitaciones_gastado_desde(C) == 2
    assert reclamar("c@x.com", tope=3)[1] is None
    assert reclamar("d@x.com", tope=0) == (None, "sin_cupo")
    assert len(db.invitaciones_envios()) == 3
    _contadores_cuadran(dyn)


def test_quien_pidio_clave_despues_de_la_foto_no_recibe_otra_del_bot(dyn):
    id_ = pagina("b@x.com", 0)
    db.invitaciones_marcar(id_, "enviado")
    assert reclamar("b@x.com", 1, desde=ANTES) == (None, "contacto_reciente")
    assert [f["origen"] for f in db.invitaciones_envios_de("b@x.com")] == ["pagina"]
    # un fallo no es contacto
    db.invitaciones_anotar("f@x.com", 0, "pagina", "fallo:X")
    assert reclamar("f@x.com", 1, desde=ANTES)[1] is None


def test_lo_gastado_cuenta_todo_lo_vivo_desde_el_corte(dyn):
    dyn.reloj("2026-10-22 08:59:00+00")                    # el día anterior de Cognito
    db.invitaciones_anotar_manual("ayer@x.com", False)
    dyn.reloj("2026-10-22 16:00:00+00")
    db.invitaciones_anotar_manual("m@x.com", False)          # manual
    pagina("p@x.com")                                        # 'enviando' también cuenta
    db.invitaciones_anotar("e@x.com", 0, "bot", "ensayo")     # no cuenta
    id_f, _ = reclamar("f@x.com")
    db.invitaciones_marcar(id_f, "fallo:X")                  # no cuenta
    assert db.invitaciones_anotar_historial("h@x.com", 0, "2026-09-01T00:00:00+00:00", "tanda1")
    assert db.invitaciones_gastado_desde(C) == 2
    ayer = inv.corte_del_dia(AHORA - timedelta(days=1)).isoformat()
    assert db.invitaciones_gastado_desde(ayer) == 3
    # un instante que no es un corte de Cognito: cuenta las filas, como Postgres
    assert db.invitaciones_gastado_desde("2026-10-22T08:00:00+00:00") == 3
    assert db.invitaciones_gastado_desde((AHORA - timedelta(minutes=1)).isoformat()) == 2
    assert db.invitaciones_gastado_desde(DESPUES) == 0
    _contadores_cuadran(dyn)


# ---------------------------------------------------------------------------
# la página: una clave por correo al día

def test_la_pagina_manda_una_vez_al_dia_por_correo(dyn):
    id_ = pagina("a@x.com", 2)
    assert isinstance(id_, int)
    assert pagina("a@x.com", 2) is None, "reciente"
    assert pagina("a@x.com", 2, desde=DESPUES) is None, "aunque no lo vea reciente: el candado del día"
    db.invitaciones_marcar(id_, "fallo:CodeDeliveryFailureException")
    id2 = pagina("A@x.com ", 2, desde=DESPUES)
    assert id2 is not None, "el fallo soltó el día"
    db.invitaciones_marcar(id2, "enviado")
    dyn.reloj("2026-10-23 16:00:00+00")                     # otro día UTC
    manana = inv.corte_del_dia(AHORA + timedelta(days=1)).isoformat()
    assert pagina("a@x.com", 2, corte=manana,
                  desde=(AHORA + timedelta(hours=23)).isoformat()) is not None
    assert [f["origen"] for f in db.invitaciones_envios_de("a@x.com")] == ["pagina", "pagina"]


def test_la_pagina_y_el_bot_no_chocan_y_la_pagina_respeta_el_tope(dyn):
    assert reclamar("b@x.com", 0)[1] is None
    assert pagina("b@x.com", 0, desde=DESPUES) is not None, "candados distintos"
    assert pagina("c@x.com", tope=2) is None, "el tope es el del día entero"
    assert pagina("c@x.com", tope=0) is None
    assert pagina("c@x.com", tope=3) is not None
    assert db.invitaciones_gastado_desde(C) == 3


# ---------------------------------------------------------------------------
# carreras: hilos de verdad (la fixture hace atómica cada llamada a moto, como AWS)

def test_dos_corridas_a_la_vez_no_mandan_el_mismo_paso(dyn):
    # con una foto «de después», lo reciente no los frena: solo el candado del paso
    resultados = _a_la_vez(8, lambda i: reclamar("n@x.com", 0, desde=DESPUES))
    ganadores = [r for r in resultados if r[0] is not None]
    assert len(ganadores) == 1
    assert {r[1] for r in resultados if r[0] is None} == {"ya_mandado"}
    assert len(db.invitaciones_envios_de("n@x.com")) == 1
    _contadores_cuadran(dyn)


def test_el_cupo_no_se_pasa_ni_en_un_empate(dyn):
    resultados = _a_la_vez(10, lambda i: reclamar(f"p{i}@x.com", tope=3))
    assert sum(r[0] is not None for r in resultados) == 3
    assert {r[1] for r in resultados if r[0] is None} == {"sin_cupo"}
    assert db.invitaciones_gastado_desde(C) == 3 and len(db.invitaciones_envios()) == 3
    _contadores_cuadran(dyn)


def test_dos_clics_a_la_vez_en_la_pagina_mandan_una_clave(dyn):
    resultados = _a_la_vez(6, lambda i: pagina("a@x.com", 1))
    assert sum(r is not None for r in resultados) == 1
    assert len(db.invitaciones_envios_de("a@x.com")) == 1


# ---------------------------------------------------------------------------
# límite por IP

def test_el_limite_por_ip(dyn):
    from boto3.dynamodb.conditions import Key
    assert [db.invitaciones_contar_solicitud("h1", C, 5) for _ in range(7)] == [0, 1, 2, 3, 4, 5, 5]
    assert db.invitaciones_contar_solicitud("h2", C, 5) == 0, "cada IP lo suyo"
    manana = inv.corte_del_dia(AHORA + timedelta(days=1)).isoformat()
    assert db.invitaciones_contar_solicitud("h1", manana, 5) == 0, "el corte siguiente empieza en 0"
    item = dyn.tabla("sistema").get_item(
        Key={"pk": "IP#h1", "sk": dyn.base.texto_utc(CORTE)})["Item"]
    assert int(item["caduca"]) == int((CORTE + timedelta(days=1)).timestamp()), "TTL: el corte siguiente"
    assert db.invitaciones_limpiar_solicitudes(manana) is None, "la borra DynamoDB solo"
    assert db.invitaciones_contar_solicitud("h3", C, 0) == 0
    assert not dyn.tabla("sistema").query(KeyConditionExpression=Key("pk").eq("IP#h3"))["Items"]


def test_el_limite_por_ip_no_se_pasa_con_solicitudes_a_la_vez(dyn):
    vistos = _a_la_vez(9, lambda i: db.invitaciones_contar_solicitud("h", C, 5))
    assert sorted(vistos) == [0, 1, 2, 3, 4, 5, 5, 5, 5]


# ---------------------------------------------------------------------------
# lo manual y el historial

def test_el_reenvio_manual_sigue_al_paso_mas_alto_sin_pasar_de_3(dyn):
    assert db.invitaciones_anotar_manual("A@x.com", False) == 0
    assert db.invitaciones_anotar_manual("a@x.com", True, "a mano") == 1
    db.invitaciones_anotar("a@x.com", 3, "bot", "fallo:X")    # un fallo no sube el paso
    assert db.invitaciones_anotar_manual("a@x.com", True) == 2
    assert db.invitaciones_anotar_manual("sin@x.com", True) == 1, "sin filas cuenta como 0"
    assert [db.invitaciones_anotar_manual("a@x.com", True) for _ in range(3)] == [3, 3, 3]
    filas = db.invitaciones_envios_de("a@x.com")
    assert {(f["origen"], f["resultado"]) for f in filas} == {("manual", "enviado")}
    assert db.invitaciones_gastado_desde(C) == 7


def test_el_historial_es_idempotente(dyn):
    assert db.invitaciones_anotar_historial("Uno@x.com", 0, "2026-09-27T03:21:47+00:00",
                                            "tanda1.txt.altas.tsv")
    assert not db.invitaciones_anotar_historial("uno@x.com", 0, "2026-09-28T00:00:00+00:00", "otra")
    assert db.invitaciones_anotar_historial("uno@x.com", 1, "2026-10-14 20:00:00+00", "reenvio1.txt")
    assert not db.invitaciones_anotar_historial("uno@x.com", 1, "2026-10-14 20:00:00+00", "reenvio1.txt")
    assert db.invitaciones_anotar_historial("uno@x.com", 1, "2026-10-15T20:00:00+00:00", "reenvio2.txt")
    assert [(f["paso"], f["origen"], f["creado"]) for f in db.invitaciones_envios_de("uno@x.com")] == [
        (0, "historial", "2026-09-27 03:21:47.000000"),
        (1, "historial", "2026-10-14 20:00:00.000000"),
        (1, "historial", "2026-10-15 20:00:00.000000")]
    assert db.invitaciones_gastado_desde(C) == 0, "el historial viejo no gasta el cupo de hoy"
    _contadores_cuadran(dyn)


def test_los_envios_salen_por_id_con_las_columnas_de_postgres(dyn):
    db.invitaciones_anotar_manual("b@x.com", False, "alta")
    reclamar("a@x.com", 0, "nuevo")
    db.invitaciones_anotar("c@x.com", 0, "bot", "ensayo")
    filas = db.invitaciones_envios()
    assert [f["correo"] for f in filas] == ["b@x.com", "a@x.com"]
    assert [f["id"] for f in filas] == sorted(f["id"] for f in filas)
    assert set(filas[0]) == {"id", "correo", "paso", "origen", "resultado", "detalle", "creado"}
    assert set(db.invitaciones_envios_de("a@x.com")[0]) == {
        "id", "correo", "paso", "origen", "resultado", "creado"}
    assert [f["correo"] for f in db.invitaciones_envios(("ensayo",))] == ["c@x.com"]
    assert db.invitaciones_envios(()) == []
    assert inv.fecha(filas[0]["creado"]) == AHORA


# ---------------------------------------------------------------------------
# la copia desde Aurora (M3) deja filas que las funciones entienden

def test_la_copia_de_aurora_deja_lo_mismo_que_las_funciones(dyn):
    envios = [
        {"id": 7, "correo": "A@x.com", "paso": 0, "origen": "bot", "resultado": "enviado",
         "detalle": "nuevo", "creado": "2026-10-22 10:00:00.5+00"},
        {"id": 8, "correo": "b@x.com", "paso": 1, "origen": "pagina", "resultado": "enviando",
         "detalle": None, "creado": "2026-10-22 11:00:00+00"},
        {"id": 9, "correo": "c@x.com", "paso": 0, "origen": "historial", "resultado": "enviado",
         "detalle": "tanda1", "creado": "2026-09-01 00:00:00+00"},
        {"id": 10, "correo": "d@x.com", "paso": 0, "origen": "bot", "resultado": "fallo:X",
         "detalle": None, "creado": "2026-10-22 12:00:00+00"},
    ]
    filas = modulo.filas_de_copia(
        miembros=[{"correo": "a@x.com", "nombre": "A", "plan": "anual", "categoria": "fai",
                   "precio": "0", "ingreso": None, "estado": "excluido",
                   "visto_en": "2026-10-20 10:00:00+00", "creado": "2026-10-01 00:00:00+00"}],
        envios=envios, cargas=[{"visto_en": "2026-10-20 10:00:00+00", "filas": 1}],
        interruptor=[{"id": 3, "modo": "activo", "tope": 30, "cada_dias": 2, "nota": None,
                      "creado": "2026-10-01 00:00:00+00"}])
    for _ in range(2):                                       # correrla dos veces da lo mismo
        for tabla, items in filas.items():
            with dyn.tabla(tabla).batch_writer() as escritor:
                for item in items:
                    escritor.put_item(Item=item)
    assert [f["id"] for f in db.invitaciones_envios()] == [7, 8, 9]
    assert db.invitaciones_envios()[0]["creado"] == "2026-10-22 10:00:00.500000"
    assert db.invitaciones_gastado_desde(C) == 2
    assert reclamar("a@x.com", 0, desde=DESPUES) == (None, "ya_mandado")
    assert pagina("b@x.com", 1, desde=DESPUES) is None, "su candado del día vino en la copia"
    assert not db.invitaciones_anotar_historial("c@x.com", 0, "2026-09-02 00:00:00+00", "otra")
    db.invitaciones_marcar(8, "fallo:X")                     # el id de Aurora sigue sirviendo
    assert db.invitaciones_gastado_desde(C) == 1
    assert pagina("b@x.com", 1, desde=DESPUES) is not None
    assert all(f["id"] > 10 for f in todas() if f["correo"] == "b@x.com" and f["id"] != 8)
    assert db.invitaciones_interruptor()["tope"] == 30
    assert db.invitaciones_ajustar("ensayo")["tope"] == 30, "la nueva fila va después de la 3"
    (m,) = db.invitaciones_miembros_vigentes()
    assert (m["correo"], m["estado"], m["ingreso"]) == ("a@x.com", "excluido", None)
    _contadores_cuadran(dyn)


# ---------------------------------------------------------------------------
# de punta a punta: worker/invitador.py sobre DynamoDB

class BaseDynamo:
    """Lo que en tests/test_invitaciones.py es `BaseFalsa`, aquí son filas de verdad:
    el interruptor y el export se escriben con las funciones de db. `instalar` solo
    falsea la cortesía (es del monedero, no de esta sección)."""

    def __init__(self, modo="activo", tope=40, miembros=()):
        if modo:
            db.invitaciones_ajustar(modo, tope=tope)
        if miembros:
            db.invitaciones_guardar_miembros(
                [{"correo": m.correo, "nombre": m.nombre, "plan": m.plan,
                  "categoria": m.categoria, "precio": m.precio,
                  "ingreso": m.ingreso.isoformat() if m.ingreso else None, "estado": m.estado}
                 for m in miembros], (AHORA - timedelta(days=1)).isoformat())

    def instalar(self, monkeypatch):
        monkeypatch.setattr(db, "invitaciones_cortesia_abonada", lambda user_id, plan: False)


def test_el_bot_de_punta_a_punta_reclama_antes_de_llamar_y_deja_enviado(dyn, bot):
    arma, cap = bot
    invitador = arma(BaseDynamo(miembros=[miembro("n@x.com", "mensual"), miembro("r@x.com")]),
                     [usuario("r@x.com", 4)])
    from tools import usuarios as usuarios_mod
    alta_falsa, reenviar_falso = usuarios_mod.alta, usuarios_mod.reenviar_provisional
    al_llamar = []

    def alta(pool, correo, plan, reenviar=False):
        al_llamar.append([f["resultado"] for f in todas() if f["correo"] == correo])
        return alta_falsa(pool, correo, plan, reenviar)

    def reenviar(pool, correo):
        al_llamar.append([f["resultado"] for f in todas() if f["correo"] == correo])
        return reenviar_falso(pool, correo)
    usuarios_mod.alta, usuarios_mod.reenviar_provisional = alta, reenviar  # el fixture lo deshace
    r = invitador.correr(AHORA)
    assert cap["altas"] == [("n@x.com", "mensual", False), ("r@x.com", None, True)]
    assert al_llamar == [["enviando"], ["enviando"]], "se reclama ANTES de llamar a Cognito"
    assert [(f["correo"], f["paso"], f["origen"], f["resultado"]) for f in db.invitaciones_envios()] == [
        ("n@x.com", 0, "bot", "enviado"), ("r@x.com", 1, "bot", "enviado")]
    assert r["enviados"] == 2 and db.invitaciones_gastado_desde(C) == 2
    # otra corrida el mismo día: la foto ya los ve y no se repite nada
    cap["altas"].clear()
    assert invitador.correr(AHORA + timedelta(minutes=5))["enviados"] == 0
    assert cap["altas"] == []
    _contadores_cuadran(dyn)


def test_el_ensayo_de_punta_a_punta_no_bloquea_el_dia_siguiente(dyn, bot):
    arma, cap = bot
    invitador = arma(BaseDynamo(modo="ensayo", miembros=[miembro("n@x.com"), miembro("r@x.com")]),
                     [usuario("r@x.com", 4)])
    r = invitador.correr(AHORA)
    assert cap["altas"] == [] and r["ensayo"] == 2
    assert [(f["correo"], f["paso"]) for f in db.invitaciones_envios(("ensayo",))] == [
        ("n@x.com", 0), ("r@x.com", 1)]
    assert db.invitaciones_gastado_desde(C) == 0
    assert reclamar("n@x.com", 0)[0] is not None


def test_el_tope_de_cognito_de_punta_a_punta_deja_el_fallo_y_suelta_el_paso(dyn, bot):
    arma, cap = bot
    base = BaseDynamo(miembros=[miembro(f"n{i}@x.com", ingreso=f"2026-10-{20 - i:02d}")
                                for i in range(4)])
    r = arma(base, errores={"n1@x.com": _error("LimitExceededException")}).correr(AHORA)
    assert [c for c, _, _ in cap["altas"]] == ["n0@x.com", "n1@x.com"]
    assert r["abortado"] and "LimitExceededException" in r["abortado"]
    assert [(f["correo"], f["resultado"]) for f in todas()] == [
        ("n0@x.com", "enviado"), ("n1@x.com", "fallo:LimitExceededException")]
    assert db.invitaciones_gastado_desde(C) == 1
    assert reclamar("n1@x.com", 0, desde=DESPUES)[1] is None, "mañana se puede volver a intentar"


def test_el_tope_de_punta_a_punta_corta_y_lo_demas_espera(dyn, bot):
    arma, cap = bot
    for i in range(33):                                      # ya salieron 33 hoy, a mano
        db.invitaciones_anotar_manual(f"hoy{i}@x.com", False)
    base = BaseDynamo(tope=40, miembros=[miembro(f"n{i}@x.com", ingreso=f"2026-10-{20 - i:02d}")
                                         for i in range(4)])
    arma(base).correr(AHORA)
    assert [c for c, _, _ in cap["altas"]] == ["n0@x.com", "n1@x.com"]
    assert "Esperan cupo para otro día: 2 invitación" in cap["publicado"][0][1]
    assert db.invitaciones_gastado_desde(C) == 35


def test_la_pagina_gasta_mientras_corre_el_bot_y_el_total_no_pasa_del_tope(dyn, bot, monkeypatch):
    """La foto dice 35; con una solicitud de la página antes de cada reclamo del bot, el
    bot para en tope - reserva y la página llega al tope (como con Aurora)."""
    arma, cap = bot
    invitador = arma(BaseDynamo(tope=40, miembros=[miembro(f"n{i:02d}@x.com") for i in range(60)]))
    original, de_la_pagina = db.invitaciones_reclamar, []

    def reclamar_con_la_pagina_en_medio(correo, paso, detalle=None, **kw):
        id_ = pagina(f"p{len(de_la_pagina)}@x.com", corte=kw["corte"])
        if id_ is not None:
            db.invitaciones_marcar(id_, "enviado")
            de_la_pagina.append(id_)
        return original(correo, paso, detalle, **kw)
    monkeypatch.setattr(db, "invitaciones_reclamar", reclamar_con_la_pagina_en_medio)
    r = invitador.correr(AHORA)
    assert len(cap["altas"]) == 17 and r["enviados"] == 17
    assert r["cupo_agotado"] == 18 and r["abortado"] is None
    assert len(de_la_pagina) == 18 and db.invitaciones_gastado_desde(C) == 35
    assert len(db.invitaciones_envios()) <= 40
    _contadores_cuadran(dyn)


def test_quien_pidio_clave_despues_de_la_foto_de_punta_a_punta(dyn, bot):
    arma, cap = bot
    base = BaseDynamo(miembros=[miembro("a@x.com"), miembro("b@x.com"), miembro("c@x.com")])
    invitador = arma(base, [usuario(c, 4) for c in ("a@x.com", "b@x.com", "c@x.com")])
    foto = invitador.tomar_foto(POOL, ahora=AHORA)
    assert len(foto.elegidos) == 3
    dyn.reloj("2026-10-22 16:00:05+00")                     # pide clave 5 s después de la foto
    db.invitaciones_marcar(pagina("b@x.com", 0), "enviado")
    r = invitador.mandar(foto, POOL, prod=True, pausa=0)
    assert sorted(c for c, _, _ in cap["altas"]) == ["a@x.com", "c@x.com"]
    assert [(e.correo, c) for e, c in r.saltados] == [("b@x.com", "acaba de recibir otro correo")]
    assert [f["origen"] for f in db.invitaciones_envios_de("b@x.com")] == ["pagina"]


def test_cada_corrida_limpia_sin_tronar(dyn, bot):
    arma, _ = bot
    assert arma(BaseDynamo(miembros=[miembro("n@x.com")])).correr(AHORA)["enviados"] == 1


# ---------------------------------------------------------------------------
# de punta a punta: tools/invitaciones.py (historial y cargar) sobre DynamoDB

def test_el_historial_de_tools_es_idempotente_sobre_dynamo(dyn, herramienta, tmp_path, monkeypatch):
    import worker.invitador as invitador
    carpeta = _carpeta_real(tmp_path)
    monkeypatch.setattr(invitador, "leer_pool", lambda pool: [dict(u) for u in POOL_REAL])
    assert herramienta.historial(POOL, carpeta, ejecutar=True) == 6
    assert herramienta.historial(POOL, carpeta, ejecutar=True) == 0, "la segunda no duplica"
    filas = {(f["correo"], f["paso"]): (f["creado"], f["detalle"]) for f in db.invitaciones_envios()}
    assert len(filas) == 6
    assert filas[("uno@gmail.com", 0)] == ("2026-09-27 03:21:47.000000", "tanda1.txt.altas.tsv")
    assert filas[("dos@gmail.com", 1)] == ("2026-10-14 18:00:00.000000", "reenvio1.txt")


def test_cargar_de_tools_deja_el_export_vigente_en_dynamo(dyn, herramienta, tmp_path, monkeypatch):
    import worker.invitador as invitador
    carpeta = _carpeta_real(tmp_path)
    # sin los ARNs de Aurora: con OS_BACKEND=dynamo y OS_TABLAS basta
    monkeypatch.delenv("DB_CLUSTER_ARN", raising=False)
    monkeypatch.delenv("DB_SECRET_ARN", raising=False)
    monkeypatch.setattr(invitador, "leer_pool", lambda pool: [dict(u) for u in POOL_REAL])
    csv_ = tmp_path / "export.csv"
    csv_.write_bytes(b"\xef\xbb\xbf" + (
        "FirstName,LastName,Email,Invited By,JoinedDate,Price,Recurring Interval,Tier,LTV\n"
        "Guillermo,López,guille.otro@gmail.com,,2026-10-21 10:00:00,$197,year,premium,197\n"
        "Dedo,Gordo,dedo@gmial.com,,2026-10-21 10:00:00,$25,month,standard,25\n"
        "Nueva,Persona,nueva@gmail.com,,2026-10-21 10:00:00,0,,standard,0\n"
        "Uno,YaTiene,uno@gmail.com,,2026-09-20 10:00:00,$197,year,premium,197\n").encode("utf-8"))
    assert herramienta.cargar(POOL, csv_, carpeta) == 0
    assert db.invitaciones_miembros_vigentes() == [], "sin --ejecutar no escribe"
    herramienta.cargar(POOL, csv_, carpeta, ejecutar=True)
    vig = {f["correo"]: f for f in db.invitaciones_miembros_vigentes()}
    assert {c: f["estado"] for c, f in vig.items()} == {
        "guille.otro@gmail.com": "revisar", "dedo@gmial.com": "revisar",
        "nueva@gmail.com": "ok", "uno@gmail.com": "ok"}
    assert vig["nueva@gmail.com"]["plan"] == "anual"
    # el dueño aprueba al del dedazo y la siguiente carga no se lo regresa a «revisar»
    assert db.invitaciones_fijar_estado("dedo@gmial.com", "ok")
    herramienta.cargar(POOL, csv_, carpeta, ejecutar=True)
    assert db.invitaciones_estado_miembro("dedo@gmial.com") == "ok"


# ---------------------------------------------------------------------------
# de punta a punta: POST /api/acceso/nueva-clave sobre DynamoDB

AHORA_ACCESO = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)    # el de tests/test_acceso.py
C_ACCESO = inv.corte_del_dia(AHORA_ACCESO).isoformat()


@pytest.fixture
def acceso_dynamo(os_dynamo, monkeypatch):
    """→ (cliente HTTP, el Cognito de mentira de tests/test_acceso.py). La base es DynamoDB."""
    from server import acceso
    from tests.test_acceso import Mundo
    from tools import usuarios
    os_dynamo.reloj("2026-10-30 12:00:00+00")
    cognito = Mundo()
    monkeypatch.setenv("COGNITO_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "cliente")
    monkeypatch.setenv("AUTOMATIZA_SAL_IP", "sal-de-prueba")
    monkeypatch.setattr(acceso, "DURACION_MINIMA_S", 0)
    monkeypatch.setattr(usuarios, "_cognito", lambda pool=None: cognito)
    monkeypatch.setattr(usuarios, "alta", lambda *a, **k: pytest.fail("la página llamó a alta()"))
    real = acceso.datetime

    class Reloj(real):
        @classmethod
        def now(cls, tz=None):
            return AHORA_ACCESO
    monkeypatch.setattr(acceso, "datetime", Reloj)
    from server.app import app
    return TestClient(app), cognito


def _pedir(cliente, correo="a@x.com"):
    return cliente.post("/api/acceso/nueva-clave", json={"correo": correo})


def test_la_pagina_de_punta_a_punta_anota_marca_y_no_repite(acceso_dynamo):
    from server import acceso
    from tests.test_acceso import LISTO, _cuenta
    cliente, cognito = acceso_dynamo
    cognito.cuentas["a@x.com"] = _cuenta()
    assert db.invitaciones_anotar_historial("a@x.com", 2, (AHORA_ACCESO - timedelta(days=9)).isoformat(),
                                            "reenvio2.txt")
    r = _pedir(cliente, "  A@X.com ")
    assert (r.status_code, r.content) == (200, JSONResponse(LISTO).body)
    assert cognito.resend == ["a@x.com"]
    ultima = db.invitaciones_envios_de("a@x.com")[-1]
    assert (ultima["origen"], ultima["paso"], ultima["resultado"]) == ("pagina", 2, "enviado")
    assert db.invitaciones_gastado_desde(C_ACCESO) == 1
    # otra vez el mismo día: misma respuesta y ninguna clave más (invalidaría la primera)
    assert _pedir(cliente, "a@x.com").json() == LISTO
    assert cognito.resend == ["a@x.com"] and len(db.invitaciones_envios_de("a@x.com")) == 2
    assert acceso.TOPE_POR_IP == 5


def test_la_sexta_solicitud_de_una_ip_se_frena_en_dynamo(acceso_dynamo):
    from server import acceso
    cliente, cognito = acceso_dynamo
    for i in range(acceso.TOPE_POR_IP):
        assert _pedir(cliente, f"p{i}@x.com").status_code == 200
    assert _pedir(cliente, "p9@x.com").status_code == 429
    assert _pedir(cliente, "p9@x.com").status_code == 429
    assert cognito.resend == []


def test_sin_cupo_en_dynamo_lo_dice_y_no_mira_la_cuenta(acceso_dynamo):
    from tests.test_acceso import SIN_CUPO
    cliente, cognito = acceso_dynamo
    db.invitaciones_ajustar("activo", tope=2)
    db.invitaciones_anotar_manual("x@x.com", False)
    pagina("y@x.com", corte=C_ACCESO, desde=(AHORA_ACCESO - timedelta(hours=24)).isoformat())
    cognito.error_get = AssertionError("con el cupo agotado no se mira la cuenta")
    r = _pedir(cliente)
    assert (r.status_code, r.json()) == (200, SIN_CUPO)
    assert cognito.resend == []


def test_lo_de_antes_del_corte_ya_no_cuenta_en_dynamo(os_dynamo, acceso_dynamo):
    from tests.test_acceso import LISTO, _cuenta
    cliente, cognito = acceso_dynamo
    db.invitaciones_ajustar("activo", tope=1)
    os_dynamo.reloj("2026-10-30 08:59:00+00")               # el día anterior de Cognito
    db.invitaciones_anotar_manual("x@x.com", False)
    os_dynamo.reloj("2026-10-30 12:00:00+00")
    cognito.cuentas["a@x.com"] = _cuenta()
    assert _pedir(cliente).json() == LISTO
    assert cognito.resend == ["a@x.com"]


def test_el_tope_de_cognito_en_la_pagina_deja_el_fallo_y_suelta_el_dia(acceso_dynamo):
    from tests.test_acceso import LISTO, _cuenta
    cliente, cognito = acceso_dynamo
    cognito.cuentas["a@x.com"] = _cuenta()
    cognito.error_resend = _error("LimitExceededException")
    assert _pedir(cliente).json() == LISTO
    (fila,) = db.invitaciones_envios(("fallo:LimitExceededException",))
    assert (fila["origen"], fila["correo"]) == ("pagina", "a@x.com")
    assert db.invitaciones_gastado_desde(C_ACCESO) == 0
    cognito.error_resend = None
    assert _pedir(cliente).json() == LISTO
    assert cognito.resend == ["a@x.com"], "el fallo no gastó su clave del día"


def test_la_herramienta_reconoce_dynamo_como_base(herramienta, monkeypatch):
    """tools/invitaciones.py: con el estado en DynamoDB no pide los ARNs de Aurora, pero sí el
    prefijo de las tablas (sin él no sabría a cuáles escribir)."""
    for var in ("DB_CLUSTER_ARN", "DB_SECRET_ARN", "OS_BACKEND", "OS_TABLAS"):
        monkeypatch.delenv(var, raising=False)
    assert not herramienta._hay_db()
    monkeypatch.setenv("OS_BACKEND", "dynamo")
    assert not herramienta._hay_db()
    monkeypatch.setenv("OS_TABLAS", "aws-media-os-dev")
    assert herramienta._hay_db()
    monkeypatch.delenv("OS_BACKEND")
    assert not herramienta._hay_db(), "sin OS_BACKEND sigue siendo Aurora"
    monkeypatch.setenv("DB_CLUSTER_ARN", "arn:c")
    monkeypatch.setenv("DB_SECRET_ARN", "arn:s")
    assert herramienta._hay_db()
