"""M2 — COI sobre DynamoDB (`pipeline/dynamo/coi.py`), con las mismas pruebas de
comportamiento que `tests/test_coi_postgres.py` corre contra un Postgres real.

Todo pasa por `db.coi_*` con OS_BACKEND=dynamo (la fixture `os_dynamo`, moto en memoria).
Lo que allá era `UPDATE coi_estado SET dia = dia - 1` aquí es cambiar el ítem a mano
(`_ajustar`), y los cambios de día de verdad se prueban moviendo el reloj
(`os_dynamo.reloj`).

LAS CARRERAS. `os_dynamo` ya hace atómica cada llamada a moto (como el servicio real), así
que las pruebas de hilos comprueban lo que importa: que la CONDICIÓN de cada escritura sea
la correcta (sin ese candado, moto deja ganar a varios hilos el mismo candado de COI).
La fixture `dyn` solo añade la cuenta: `dyn.escrituras()` son las escrituras de primer
nivel, lo que en Postgres era «UNA sentencia»."""
from __future__ import annotations

import threading
import time
import uuid
from datetime import timedelta

import pytest

from pipeline import coi, db, llm, moderacion
from test_coi_mundo import casa_de_prueba  # noqa: F401 — «De la casa» de prueba para el API

T = 5

_OPERACIONES = ("get_item", "put_item", "update_item", "delete_item", "query", "scan",
                "transact_write_items", "transact_get_items", "batch_get_item", "batch_write_item")
_ESCRITURAS = {"put_item", "update_item", "delete_item", "transact_write_items", "batch_write_item"}


@pytest.fixture
def dyn(os_dynamo, monkeypatch):
    """`os_dynamo` con cada operación de moto contada (las de primer nivel)."""
    from moto.dynamodb.models import DynamoDBBackend

    hilo, llamadas = threading.local(), []

    def contar(nombre, original):
        def contada(self, *args, **kwargs):
            hilo.hondo = getattr(hilo, "hondo", 0) + 1
            try:
                if hilo.hondo == 1:
                    llamadas.append(nombre)
                return original(self, *args, **kwargs)
            finally:
                hilo.hondo -= 1
        return contada

    for nombre in _OPERACIONES:
        monkeypatch.setattr(DynamoDBBackend, nombre, contar(nombre, getattr(DynamoDBBackend, nombre)))
    os_dynamo.llamadas = llamadas
    os_dynamo.escrituras = lambda: sum(1 for n in llamadas if n in _ESCRITURAS)
    return os_dynamo


def nuevo() -> str:
    return "u-" + uuid.uuid4().hex[:10]


# Las carreras de «pestañas» corren HASTA llegar a su meta (3 usos, 20 fallos) y ahí paran
# solas. El reloj es solo la guarda para que una regresión (un candado que nunca se suelta)
# no cuelgue la suite: no es parte de lo que se prueba. Con 2–3 s se quedaba corto en el
# runner de CI (8 hilos peleando pocos núcleos: 10 de 20 fallos en 3 s, 8 dic 2026) y la
# prueba fallaba sin que COI tuviera nada mal. Queda por debajo del join(60) de en_hilos.
_GUARDA_SEGUNDOS = 30


def en_hilos(n, fn):
    """Corre fn(i) en n hilos a la vez (arrancan juntos) y devuelve sus resultados en orden."""
    salida, errores, tope = [None] * n, [], threading.Barrier(n)

    def uno(i):
        try:
            tope.wait(10)
            salida[i] = fn(i)
        except Exception as err:  # noqa: BLE001
            errores.append(err)

    hilos = [threading.Thread(target=uno, args=(i,)) for i in range(n)]
    [h.start() for h in hilos]
    [h.join(60) for h in hilos]
    assert not errores, errores
    return salida


def _fila(dyn, u: str) -> dict:
    return dyn.base.limpio(dyn.tabla("herramientas").get_item(
        Key={"pk": u, "sk": "COI"}, ConsistentRead=True).get("Item") or {})


def _ajustar(dyn, u: str, **valores) -> None:
    """Lo que en las pruebas de Postgres era un UPDATE a mano."""
    nombres = {f"#{k}": k for k in valores}
    dyn.tabla("herramientas").update_item(
        Key={"pk": u, "sk": "COI"},
        UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in valores),
        ExpressionAttributeNames=nombres,
        ExpressionAttributeValues={f":{k}": v for k, v in valores.items()})


def _hoy(dyn) -> str:
    return dyn.base.dia_mexico().isoformat()


def _ayer(dyn) -> str:
    return (dyn.base.dia_mexico() - timedelta(days=1)).isoformat()


# ---------------------------------------------------------------------------
# el reloj: el día y la renovación son de México

@pytest.mark.parametrize("instante,hoy,segundos,se_renueva", [
    ("2026-10-17 03:00:00+00", "2026-10-16", 3 * 3600, "2026-10-17T00:00:00-06:00"),   # UTC ya es 17, México aún 16
    ("2026-10-17 05:59:59+00", "2026-10-16", 1, "2026-10-17T00:00:00-06:00"),
    ("2026-10-17 06:00:00+00", "2026-10-17", 86400, "2026-10-18T00:00:00-06:00"),      # pasó la medianoche de México
    ("2026-10-16 00:30:00+00", "2026-10-15", 5 * 3600 + 1800, "2026-10-16T00:00:00-06:00"),
    ("2026-12-31 20:00:00+00", "2026-12-31", 10 * 3600, "2027-01-01T00:00:00-06:00"),   # fin de año
    ("2028-03-01 05:00:00+00", "2028-02-29", 3600, "2028-03-01T00:00:00-06:00"),       # bisiesto
    ("2021-07-01 12:00:00+00", "2021-07-01", 17 * 3600, "2021-07-02T00:00:00-05:00"),  # horario de verano: el desfase se calcula
    ("2026-10-17 05:59:59.200000+00:00", "2026-10-16", 1, "2026-10-17T00:00:00-06:00"),  # 0.8 s se redondea hacia arriba
])
def test_el_dia_y_la_renovacion_son_de_mexico(dyn, instante, hoy, segundos, se_renueva):
    dyn.reloj(instante)
    u = nuevo()
    e = db.coi_estado(u)
    assert (e["renueva_en_s"], e["se_renueva"]) == (segundos, se_renueva)
    assert db.coi_tomar(u, "a", 3, 60)
    assert _fila(dyn, u)["dia"] == hoy                         # la fila se fecha con el día de México
    r = db.coi_sumar(u, "a", 3)
    assert (r["renueva_en_s"], r["se_renueva"]) == (segundos, se_renueva)


def test_estado_vacio_y_su_forma(dyn):
    e = db.coi_estado(nuevo())
    assert set(e) == {"usos", "fallos", "en_curso", "renueva_en_s", "se_renueva"}
    assert (e["usos"], e["fallos"], e["en_curso"]) == (0, 0, False)
    assert 0 < e["renueva_en_s"] <= 86400
    manana = (dyn.base.dia_mexico() + timedelta(days=1)).isoformat()
    assert e["se_renueva"] == f"{manana}T00:00:00-06:00"
    assert isinstance(e["usos"], int) and isinstance(e["renueva_en_s"], int)


# ---------------------------------------------------------------------------
# el candado

def test_tomar_soltar_y_la_en_curso(dyn):
    u = nuevo()
    assert db.coi_tomar(u, "a", 3, 60) is True
    assert db.coi_estado(u)["en_curso"] is True
    assert db.coi_tomar(u, "b", 3, 60) is False                    # una sola en curso
    assert db.coi_soltar(u, "b") is False and db.coi_estado(u)["en_curso"] is True     # otro no lo suelta
    assert db.coi_soltar(u, "a") is True
    assert db.coi_estado(u)["en_curso"] is False and db.coi_estado(u)["usos"] == 0     # soltar NO suma
    assert db.coi_tomar(u, "c", 3, 60) is True


def test_sumar_cuenta_y_suelta_en_una_escritura(dyn):
    u = nuevo()
    assert db.coi_tomar(u, "a", 3, 60)
    antes = dyn.escrituras()
    r = db.coi_sumar(u, "a", 3)
    assert dyn.escrituras() - antes == 1                           # el mismo día: UNA escritura
    assert r["usos"] == 1 and r["renueva_en_s"] > 0 and r["se_renueva"].endswith("-06:00")
    assert set(r) == {"usos", "renueva_en_s", "se_renueva"}
    e = db.coi_estado(u)
    assert (e["usos"], e["en_curso"]) == (1, False)
    assert "candado" not in _fila(dyn, u) and "en_curso_hasta" not in _fila(dyn, u)
    assert db.coi_sumar(u, "a", 3) is None                         # sin candado ya no suma


def test_sumar_con_candado_ajeno_no_suma_ni_toca(dyn):
    u = nuevo()
    db.coi_tomar(u, "a", 3, 60)
    assert db.coi_sumar(u, "otro", 3) is None
    e = db.coi_estado(u)
    assert (e["usos"], e["en_curso"]) == (0, True)
    assert db.coi_sumar(nuevo(), "a", 3) is None                   # sin fila tampoco (y no la crea)


def test_el_tope_esta_en_el_candado_y_en_la_suma(dyn):
    u = nuevo()
    for n in (1, 2, 3):
        assert db.coi_tomar(u, f"c{n}", 3, 60)
        assert db.coi_sumar(u, f"c{n}", 3)["usos"] == n
    assert db.coi_tomar(u, "c4", 3, 60) is False                   # ya no hay cupo hoy
    assert db.coi_estado(u)["usos"] == 3
    # y aunque alguien se saltara el candado, la suma no pasa del tope
    _ajustar(dyn, u, candado="robado")
    assert db.coi_sumar(u, "robado", 3) is None
    assert db.coi_estado(u)["usos"] == 3


def test_el_candado_caducado_deja_pasar_y_el_viejo_ya_no_cuenta(dyn):
    u = nuevo()
    assert db.coi_tomar(u, "viejo", 3, 60)
    assert db.coi_tomar(u, "nuevo", 3, 60) is False
    _ajustar(dyn, u, en_curso_hasta=dyn.base.texto_utc(dyn.base.ahora() - timedelta(seconds=1)))
    assert db.coi_estado(u)["en_curso"] is False
    assert db.coi_tomar(u, "nuevo", 3, 60) is True
    assert db.coi_sumar(u, "viejo", 3) is None                     # el viejo no cuenta ni suelta lo del nuevo
    assert db.coi_soltar(u, "viejo") is False and db.coi_estado(u)["en_curso"] is True
    assert db.coi_sumar(u, "nuevo", 3)["usos"] == 1


def test_el_candado_vence_justo_a_su_hora_con_el_reloj(dyn):
    u = nuevo()
    dyn.reloj("2026-10-16 18:00:00+00")
    assert db.coi_tomar(u, "viejo", 3, 60)
    dyn.reloj("2026-10-16 18:00:59.999999+00:00")
    assert db.coi_estado(u)["en_curso"] is True and db.coi_tomar(u, "nuevo", 3, 60) is False
    dyn.reloj("2026-10-16 18:01:00+00")                            # `<=`: a la hora exacta ya venció
    assert db.coi_estado(u)["en_curso"] is False
    assert db.coi_tomar(u, "nuevo", 3, 60) is True
    assert db.coi_sumar(u, "viejo", 3) is None


def test_la_caducidad_es_la_pedida(dyn):
    u = nuevo()
    db.coi_tomar(u, "a", 3, 60)
    hasta = dyn.base.de_texto_utc(_fila(dyn, u)["en_curso_hasta"])
    assert 55 <= (hasta - dyn.base.ahora()).total_seconds() <= 60
    fijo = dyn.reloj("2026-10-16 18:20:00.123456+00:00")
    v = nuevo()
    db.coi_tomar(v, "a", 3, 45)
    assert _fila(dyn, v)["en_curso_hasta"] == "2026-10-16 18:20:45.123456"
    assert dyn.base.de_texto_utc(_fila(dyn, v)["en_curso_hasta"]) == fijo + timedelta(seconds=45)


def test_cambio_de_dia_una_fila_de_ayer_reinicia_en_1(dyn):
    u = nuevo()
    for n in (1, 2, 3):
        db.coi_tomar(u, f"c{n}", 3, 60)
        db.coi_sumar(u, f"c{n}", 3)
    assert db.coi_estado(u)["usos"] == 3 and db.coi_tomar(u, "x", 3, 60) is False
    _ajustar(dyn, u, dia=_ayer(dyn))                                         # «ayer»
    assert db.coi_estado(u)["usos"] == 0                                     # hoy lleva 0
    assert db.coi_tomar(u, "hoy", 3, 60) is True
    assert _fila(dyn, u)["dia"] == _ayer(dyn)                                # tomar no toca el día
    r = db.coi_sumar(u, "hoy", 3)
    assert r["usos"] == 1                                                    # arranca en 1, no en 4
    assert _fila(dyn, u)["dia"] == _hoy(dyn)


def test_el_cambio_de_dia_con_el_reloj_y_un_candado_que_cruza_la_medianoche(dyn):
    u = nuevo()
    dyn.reloj("2026-10-17 05:50:00+00")                                      # 23:50 del 16 en México
    for n in (1, 2, 3):
        assert db.coi_tomar(u, f"c{n}", 3, 60)
        assert db.coi_sumar(u, f"c{n}", 3)["usos"] == n
    db.coi_tomar(u, "f", 3, 60, 20)
    db.coi_soltar(u, "f", fallo=True)
    assert db.coi_tomar(u, "x", 3, 60) is False
    dyn.reloj("2026-10-17 05:59:59+00")
    assert db.coi_tomar(u, "x", 3, 60) is False                              # todavía es el 16
    dyn.reloj("2026-10-17 06:00:00+00")                                      # medianoche de México
    e = db.coi_estado(u)
    assert (e["usos"], e["fallos"], e["renueva_en_s"]) == (0, 0, 86400)
    assert db.coi_tomar(u, "cruza", 3, 60) is True
    dyn.reloj("2026-10-17 06:00:30+00")
    assert db.coi_sumar(u, "cruza", 3)["usos"] == 1
    f = _fila(dyn, u)
    assert (f["dia"], f["usos"], f["fallos"]) == ("2026-10-17", 1, 0)
    # un candado tomado ANTES de la medianoche y sumado después cuenta en el día nuevo
    v = nuevo()
    dyn.reloj("2026-10-17 05:59:50+00")
    assert db.coi_tomar(v, "antes", 3, 60)
    dyn.reloj("2026-10-17 06:00:10+00")
    assert db.coi_sumar(v, "antes", 3)["usos"] == 1 and _fila(dyn, v)["dia"] == "2026-10-17"


def test_el_dia_de_la_fila_es_el_de_mexico_no_el_de_utc(dyn):
    dyn.reloj("2026-10-17 03:00:00+00")
    u = nuevo()
    db.coi_tomar(u, "a", 3, 60)
    assert _fila(dyn, u)["dia"] == "2026-10-16"


def test_16_hilos_toman_el_candado_y_gana_exactamente_uno_25_veces(dyn):
    for ronda in range(25):
        u = nuevo()
        ganadores = en_hilos(16, lambda i: db.coi_tomar(u, f"h{i}", 3, 60))
        assert sum(ganadores) == 1, f"ronda {ronda}: ganaron {sum(ganadores)}"


def test_hilos_que_repiten_el_ciclo_completo_nunca_pasan_de_3_contadas(dyn):
    """8 «pestañas» que intentan una y otra vez estado → candado → (modelo) → suma, sin pausa."""
    u = nuevo()
    contadas, lock = [], threading.Lock()
    fin = time.monotonic() + _GUARDA_SEGUNDOS

    def pestana(i):
        n = 0
        while time.monotonic() < fin:
            if db.coi_estado(u)["usos"] >= 3:
                break
            c = f"p{i}-{n}"
            n += 1
            if db.coi_tomar(u, c, 3, 60):
                time.sleep(0.01)                                   # el modelo
                r = db.coi_sumar(u, c, 3)
                if r:
                    with lock:
                        contadas.append(r["usos"])
        return None

    en_hilos(8, pestana)
    assert sorted(contadas) == [1, 2, 3]
    assert db.coi_estado(u)["usos"] == 3 and db.coi_estado(u)["en_curso"] is False


def test_las_condiciones_resuelven_cada_carrera_en_su_orden(dyn):
    """La carrera sin hilos: cada paso de una «pestaña» intercalado a mano con la otra."""
    u = nuevo()
    assert db.coi_tomar(u, "a", 3, 1)                              # A toma con 1 s de vida
    dyn.reloj(dyn.base.texto_utc(dyn.base.ahora() + timedelta(seconds=2)) + "+00:00")
    assert db.coi_tomar(u, "b", 3, 60)                             # venció: B toma
    assert db.coi_tomar(u, "a", 3, 60) is False                    # A ya no puede retomar
    assert db.coi_sumar(u, "a", 3) is None                         # ni sumar con el suyo
    assert db.coi_soltar(u, "a", fallo=True) is False              # ni anotar un fallo
    assert db.coi_sumar(u, "b", 3)["usos"] == 1                    # B termina normal
    assert db.coi_sumar(u, "b", 3) is None                         # una sola vez


def test_el_aislamiento_entre_personas_en_el_candado_y_los_usos(dyn):
    a, b = nuevo(), nuevo()
    for n in (1, 2, 3):
        db.coi_tomar(a, f"c{n}", 3, 60)
        db.coi_sumar(a, f"c{n}", 3)
    assert db.coi_tomar(a, "x", 3, 60) is False
    assert db.coi_tomar(b, "y", 3, 60) is True and db.coi_estado(b)["usos"] == 0
    assert db.coi_sumar(a, "y", 3) is None                          # el candado de b no vale para a


def test_la_fila_no_guarda_texto(dyn):
    """El ítem solo tiene llave, día, contadores, vencimiento y candado: no hay dónde guardar texto."""
    u = nuevo()
    db.coi_tomar(u, "a" * 32, 3, 60)
    assert set(_fila(dyn, u)) == {"pk", "sk", "dia", "usos", "fallos", "en_curso_hasta", "candado"}
    db.coi_soltar(u, "a" * 32, fallo=True)
    f = _fila(dyn, u)
    assert set(f) == {"pk", "sk", "dia", "usos", "fallos"}
    assert all(isinstance(f[k], int) for k in ("usos", "fallos"))


def test_una_fila_copiada_sin_contadores_sigue_funcionando(dyn):
    """Si el copiado (M3) dejara una fila sin `usos` o `fallos`, cuentan como 0."""
    u = nuevo()
    dyn.tabla("herramientas").put_item(Item={"pk": u, "sk": "COI", "dia": _hoy(dyn)})
    assert db.coi_estado(u)["usos"] == 0
    assert db.coi_tomar(u, "a", 3, 60, 20)
    assert db.coi_sumar(u, "a", 3)["usos"] == 1
    v = nuevo()
    dyn.tabla("herramientas").put_item(Item={"pk": v, "sk": "COI", "dia": _hoy(dyn)})
    assert db.coi_tomar(v, "a", 3, 60, 20) and db.coi_soltar(v, "a", fallo=True)
    assert (db.coi_estado(v)["fallos"], db.coi_estado(v)["usos"]) == (1, 0)


def test_si_dynamodb_falla_coi_falla_cerrado(dyn, monkeypatch):
    """Un error que no es «la condición no se cumplió» SALE: nunca se lee como «sin usos»."""
    monkeypatch.setenv("OS_TABLAS", "no-existe")
    for llamada in (lambda: db.coi_estado("u"), lambda: db.coi_tomar("u", "a", 3, 60),
                    lambda: db.coi_sumar("u", "a", 3), lambda: db.coi_soltar("u", "a", fallo=True)):
        with pytest.raises(Exception) as err:
            llamada()
        assert "ResourceNotFound" in repr(err.value) or "Requested resource not found" in str(err.value)


# ---------------------------------------------------------------------------
# los intentos que NO cuentan tienen su propio tope diario

def test_soltar_con_fallo_anota_el_intento_sin_sumar_un_uso_y_en_una_escritura(dyn):
    u = nuevo()
    for n in (1, 2, 3):
        assert db.coi_tomar(u, f"c{n}", 3, 60, 20)
        antes = dyn.escrituras()
        assert db.coi_soltar(u, f"c{n}", fallo=True) is True
        assert dyn.escrituras() - antes == 1                        # el mismo día: UNA escritura
        e = db.coi_estado(u)
        assert (e["usos"], e["fallos"], e["en_curso"]) == (0, n, False)
    assert db.coi_tomar(u, "sin-fallo", 3, 60, 20) and db.coi_soltar(u, "sin-fallo") is True
    assert db.coi_estado(u)["fallos"] == 3                          # soltar a secas no anota nada
    assert db.coi_tomar(u, "mio", 3, 60, 20)
    assert db.coi_soltar(u, "ajeno", fallo=True) is False           # un candado ajeno no anota ni suelta
    e = db.coi_estado(u)
    assert (e["fallos"], e["en_curso"]) == (3, True)


def test_el_tope_de_fallos_esta_en_el_candado(dyn):
    u = nuevo()
    for n in range(5):
        assert db.coi_tomar(u, f"c{n}", 3, 60, 5)
        db.coi_soltar(u, f"c{n}", fallo=True)
    assert db.coi_estado(u)["fallos"] == 5
    assert db.coi_tomar(u, "otro", 3, 60, 5) is False               # llegó al tope de intentos
    assert db.coi_tomar(u, "sin-tope", 3, 60) is True               # sin `tope_fallos` no hay tope (compatibilidad)
    assert db.coi_estado(u)["usos"] == 0                            # y nunca tocó los usos


def test_los_fallos_se_renuevan_con_el_dia_de_mexico(dyn):
    u = nuevo()
    for n in range(20):
        db.coi_tomar(u, f"c{n}", 3, 60, 20)
        db.coi_soltar(u, f"c{n}", fallo=True)
    assert db.coi_tomar(u, "x", 3, 60, 20) is False
    _ajustar(dyn, u, dia=_ayer(dyn))                                             # «ayer»
    assert db.coi_estado(u)["fallos"] == 0                                       # hoy lleva 0
    assert db.coi_tomar(u, "hoy", 3, 60, 20) is True
    assert db.coi_soltar(u, "hoy", fallo=True) is True
    assert (db.coi_estado(u)["fallos"], db.coi_estado(u)["usos"]) == (1, 0)      # arranca en 1, no en 21
    assert _fila(dyn, u)["dia"] == _hoy(dyn)


def test_el_cambio_de_dia_deja_en_cero_los_fallos_y_en_1_los_usos_al_sumar_y_al_soltar(dyn):
    u = nuevo()
    for n in range(3):
        db.coi_tomar(u, f"f{n}", 3, 60, 20)
        db.coi_soltar(u, f"f{n}", fallo=True)
    db.coi_tomar(u, "uno", 3, 60, 20)
    db.coi_sumar(u, "uno", 3)
    f = _fila(dyn, u)
    assert (f["usos"], f["fallos"]) == (1, 3)                       # el mismo día se conservan los fallos
    _ajustar(dyn, u, dia=_ayer(dyn))
    db.coi_tomar(u, "dos", 3, 60, 20)
    assert db.coi_sumar(u, "dos", 3)["usos"] == 1                   # arranca en 1
    f = _fila(dyn, u)
    assert (f["usos"], f["fallos"]) == (1, 0)                       # y los fallos de ayer no se arrastran
    # y al soltar con fallo en un día nuevo, `usos` vuelve a 0
    _ajustar(dyn, u, dia=_ayer(dyn))
    db.coi_tomar(u, "tres", 3, 60, 20)
    assert db.coi_soltar(u, "tres", fallo=True)
    f = _fila(dyn, u)
    assert (f["usos"], f["fallos"], f["dia"]) == (0, 1, _hoy(dyn))


def test_hilos_que_fallan_una_y_otra_vez_nunca_pasan_del_tope_de_intentos(dyn):
    """8 «pestañas» que repiten estado → candado → fallo, sin pausa: el tope está EN el candado."""
    u = nuevo()
    anotados, lock = [], threading.Lock()
    fin = time.monotonic() + _GUARDA_SEGUNDOS

    def pestana(i):
        n = 0
        while time.monotonic() < fin:
            if db.coi_estado(u)["fallos"] >= 20:
                break
            c = f"p{i}-{n}"
            n += 1
            if db.coi_tomar(u, c, 3, 60, 20):
                time.sleep(0.005)                                   # la llamada que falla
                if db.coi_soltar(u, c, fallo=True):
                    with lock:
                        anotados.append(c)
        return None

    en_hilos(8, pestana)
    e = db.coi_estado(u)
    assert len(anotados) == 20, f"{len(anotados)} de 20 fallos en {_GUARDA_SEGUNDOS} s"
    assert (e["fallos"], e["usos"], e["en_curso"]) == (20, 0, False)


# ---------------------------------------------------------------------------
# el API completo sobre DynamoDB (modelo y moderación doblados)

class Modelo:
    def __init__(self):
        self.demora, self.error, self.llamadas = 0.0, None, 0
        self.fin = "stop"
        self.veredicto = moderacion.Veredicto(permitido=True)

    async def moderar(self, texto, **kw):
        return self.veredicto

    async def chat(self, system, user, **kw):
        import asyncio
        self.llamadas += 1
        await asyncio.sleep(self.demora)
        if self.error:
            raise self.error
        return ("#CONTEXTO\na\n#OBJETIVO\nb\n#INSTRUCCIONES\nc",
                {"modelo": "m", "entrada": 10, "salida": 5, "cache_leida": 0, "fin": self.fin})


@pytest.fixture
def con_tope(monkeypatch):
    """Con cuenta no hay tope desde el 31-dic-2026: ver la misma fixture en test_coi_api.py."""
    monkeypatch.setattr(coi, "TOPE_DIARIO", T)


@pytest.fixture
def api(dyn, monkeypatch, casa_de_prueba):  # noqa: F811
    from fastapi.testclient import TestClient
    from server.app import app
    persona = {"u": nuevo()}
    modelo = Modelo()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-de-mentira")
    monkeypatch.setattr(db, "usuario_actual", lambda: persona["u"])
    monkeypatch.setattr(moderacion, "revisar", modelo.moderar)
    monkeypatch.setattr(llm, "chat_texto", modelo.chat)
    api = type("Api", (), {})()
    api.persona, api.modelo, api.app, api.TestClient, api.dyn = persona, modelo, app, TestClient, dyn
    api.c = TestClient(app)
    return api


def coi_post(c):
    return c.post("/api/coi", json={"texto": "Quiero un plan para mi canal"})


def test_api_ocho_peticiones_simultaneas_a_lo_mucho_una_en_curso_y_nunca_mas_del_tope(api, con_tope):
    api.modelo.demora = 0.8
    u = api.persona["u"]
    estados = en_hilos(8, lambda i: api.TestClient(api.app).post("/api/coi", json={"texto": "hola"}).status_code)
    assert sorted(estados) == [200] + [409] * 7
    assert api.modelo.llamadas == 1 and db.coi_estado(u)["usos"] == 1
    api.modelo.demora = 0.2
    todos = list(estados)
    for _ in range(T + 3):
        todos += en_hilos(8, lambda i: api.TestClient(api.app).post("/api/coi", json={"texto": "hola"}).status_code)
    assert todos.count(200) == T and set(todos) <= {200, 409, 429}
    assert db.coi_estado(u)["usos"] == T and api.modelo.llamadas == T
    assert _fila(api.dyn, u)["usos"] == T


def test_api_un_fallo_del_modelo_no_suma_y_suelta_el_candado(api):
    api.modelo.error = RuntimeError("boom")
    assert coi_post(api.c).status_code == 502
    e = db.coi_estado(api.persona["u"])
    assert (e["usos"], e["en_curso"]) == (0, False)
    api.modelo.error = None
    assert coi_post(api.c).json()["usos"] == 1


def test_api_una_moderacion_que_rechaza_no_suma(api):
    api.modelo.veredicto = moderacion.Veredicto(permitido=False, motivo="no pasa")
    r = coi_post(api.c)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "moderacion"
    e = db.coi_estado(api.persona["u"])
    assert (e["usos"], e["en_curso"]) == (0, False) and api.modelo.llamadas == 0


def test_api_un_plazo_vencido_no_suma(api, monkeypatch):
    monkeypatch.setattr(coi, "PLAZO_MODELO_S", 0.3)
    monkeypatch.setattr(coi, "MIN_MODELO_S", 0.05)
    api.modelo.demora = 5
    r = coi_post(api.c)
    assert r.status_code == 504 and r.json()["detail"]["codigo"] == "tardo"
    e = db.coi_estado(api.persona["u"])
    assert (e["usos"], e["en_curso"]) == (0, False)


def test_api_los_intentos_que_no_cuentan_llegan_a_20_y_el_21_es_429_sin_llamar_a_nadie(api, con_tope):
    api.modelo.fin = "length"
    u = api.persona["u"]
    codigos = [coi_post(api.c) for _ in range(30)]
    assert [r.status_code for r in codigos] == [502] * 20 + [429] * 10
    assert api.modelo.llamadas == 20
    d = codigos[-1].json()["detail"]
    assert d["codigo"] == "demasiados_intentos" and d["texto"].endswith("Vuelve mañana.")
    assert (d["tope"], d["usos"], d["quedan"]) == (T, 0, T) and d["renueva_en_s"] > 0 and d["se_renueva"].endswith("-06:00")
    e = db.coi_estado(u)
    assert (e["usos"], e["fallos"], e["en_curso"]) == (0, 20, False)
    api.modelo.fin = "stop"
    _ajustar(api.dyn, u, dia=_ayer(api.dyn))                        # «mañana»
    r = coi_post(api.c)
    assert r.status_code == 200 and r.json()["usos"] == 1
    assert db.coi_estado(u)["fallos"] == 0


def test_api_los_fallos_no_le_quitan_a_la_persona_sus_usos_buenos(api, con_tope):
    api.modelo.fin = "length"
    for _ in range(19):
        assert coi_post(api.c).status_code == 502
    api.modelo.fin = "stop"
    assert [coi_post(api.c).status_code for _ in range(T + 1)] == [200] * T + [429]
    assert db.coi_estado(api.persona["u"])["usos"] == T


def test_api_con_cuenta_no_hay_tope(api):
    """31-dic-2026 (dueño): con cuenta, COI sin límite. Eran 5 al día."""
    assert [coi_post(api.c).status_code for _ in range(T + 3)] == [200] * (T + 3)
    est = api.c.get("/api/coi/estado").json()
    assert est["ilimitado"] is True and est["usos"] == T + 3 and "quedan" not in est


def test_api_ocho_peticiones_a_la_vez_en_el_ultimo_intento_a_lo_mucho_llegan_20_al_modelo(api):
    api.modelo.error = RuntimeError("boom")
    api.modelo.demora = 0.3
    u = api.persona["u"]
    api.dyn.tabla("herramientas").put_item(Item={"pk": u, "sk": "COI", "dia": _hoy(api.dyn),
                                                 "usos": 0, "fallos": 19})
    estados = en_hilos(8, lambda i: api.TestClient(api.app).post("/api/coi", json={"texto": "hola"}).status_code)
    assert estados.count(502) == 1 and set(estados) <= {409, 429, 502}
    assert api.modelo.llamadas == 1 and db.coi_estado(u)["fallos"] == 20
    assert coi_post(api.c).json()["detail"]["codigo"] == "demasiados_intentos"
    assert api.modelo.llamadas == 1


def test_api_el_cambio_de_dia_reinicia_en_1(api, con_tope):
    u = api.persona["u"]
    for _ in range(T):
        assert coi_post(api.c).status_code == 200
    assert coi_post(api.c).status_code == 429
    _ajustar(api.dyn, u, dia=_ayer(api.dyn))
    est = api.c.get("/api/coi/estado").json()
    assert (est["usos"], est["quedan"]) == (0, T)
    r = coi_post(api.c)
    assert r.status_code == 200 and (r.json()["usos"], r.json()["quedan"]) == (1, T - 1)


def test_api_el_candado_caducado_deja_pasar(api):
    u = api.persona["u"]
    assert db.coi_tomar(u, "de-otra-lambda-que-murio", 3, 60)
    assert coi_post(api.c).status_code == 409
    _ajustar(api.dyn, u, en_curso_hasta=api.dyn.base.texto_utc(api.dyn.base.ahora() - timedelta(seconds=1)))
    assert coi_post(api.c).status_code == 200


def test_api_429_trae_cuando_se_renueva_y_el_estado_coincide(api, con_tope):
    for _ in range(T):
        coi_post(api.c)
    d = coi_post(api.c).json()["detail"]
    est = api.c.get("/api/coi/estado").json()
    assert d["codigo"] == "agotado" and d["quedan"] == 0
    assert abs(d["renueva_en_s"] - est["renueva_en_s"]) <= 2 and d["se_renueva"] == est["se_renueva"]
    assert est["usos"] == T and est["quedan"] == 0


def test_api_aislamiento_entre_dos_personas(api, con_tope):
    a = api.persona["u"]
    for _ in range(T):
        coi_post(api.c)
    assert coi_post(api.c).status_code == 429
    api.persona["u"] = nuevo()
    assert api.c.get("/api/coi/estado").json()["usos"] == 0
    assert coi_post(api.c).status_code == 200
    assert db.coi_estado(a)["usos"] == T
