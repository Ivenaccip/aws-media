"""COI en DynamoDB: usos por día de México y la «una sola respuesta en curso».

Las mismas cuatro funciones que `pipeline/db.py` (`coi_estado`, `coi_tomar`, `coi_sumar`,
`coi_soltar`), con los mismos argumentos y lo mismo de vuelta. El orden del contrato lo
lleva `server/coi_api.py`; aquí solo vive el estado.

UNA FILA POR PERSONA, en la tabla `herramientas`:

    pk = <usuario> (el sub de Cognito)     sk = "COI"
    dia             «2026-10-16», el día de MÉXICO del último uso o intento anotado
    usos            usos del día `dia` (las respuestas que sí contaron)
    fallos          intentos del día `dia` que no contaron (fallo, tardó, cortada)
    en_curso_hasta  hasta cuándo vale el candado, en texto UTC (`base.texto_utc`).
                    Sin el atributo = no hay respuesta en curso
    candado         el uuid de la respuesta en curso (sin el atributo = nadie)

No hay texto de la persona en la fila, igual que en `coi_estado` de Aurora.

EL RELOJ es `base.ahora()` (el de la Lambda), no el de la base: en Postgres era `now()`.
Una fila de un día anterior cuenta como 0 usos y 0 fallos, y el día lo decide México.

ATOMICIDAD. Cada cambio es UNA escritura condicionada (`update_item` con
`ConditionExpression`): la condición es la del `WHERE` de Postgres, así que dos
peticiones a la vez no pueden tomar el mismo candado ni pasar del tope. Lo que en SQL era
un `CASE WHEN dia = hoy` (sumar o reiniciar según el día) aquí son DOS escrituras
condicionadas posibles —«mismo día» y «otro día»—, que se prueban una tras otra: cada una
lleva su condición completa, así que la que gana es correcta por sí sola, y como solo
quien tiene el candado puede cambiar `dia` entre las dos, no hay hueco.

SIN CUENTA (31-dic-2026). Un dispositivo usa las mismas cuatro funciones: su «usuario» es
`usuario_visita(id de la cookie)`, y su fila vive en la tabla `sistema`, la que borra sola lo
viejo (`caduca`). Ahí mismo van los otros tres frenos de los visitantes, sin la IP en claro:

    pk = "COI_VISITA#<huella del id>"      sk = "COI"            la fila de arriba, más `caduca`
    pk = "COI_VISITA_IP#<hash de la IP>"   sk = <día de México>  n, caduca: intentos por conexión
    pk = "COI_VISITA_TODAS"                sk = <día de México>  n, caduca: intentos de todos
    pk = "COI_VISITA_LUGAR"                sk = "0", "1"…        candado, hasta, caduca: los que
                                                                 se arman a la vez

Para el copiado desde Aurora (M3): una fila de `coi_estado` es este ítem tal cual (`dia`
como texto, `en_curso_hasta` con `base.texto_utc` o sin el atributo si es NULL). No hace
falta copiarla: se reinicia cada día.
"""
from __future__ import annotations

import hashlib
import math
import random
from datetime import datetime, timedelta

from botocore.exceptions import ClientError

from pipeline import db
from pipeline.dynamo import base, entrar

_SK = "COI"
VISITA = "COI_VISITA#"
PK_IP = "COI_VISITA_IP#"
PK_TODAS = "COI_VISITA_TODAS"
PK_LUGAR = "COI_VISITA_LUGAR"


def usuario_visita(id_: str) -> str:
    """El «usuario» de un dispositivo sin cuenta. El id de su cookie no se guarda, solo su huella."""
    return VISITA + hashlib.sha256(id_.encode()).hexdigest()[:32]


def _tabla(usuario: str) -> str:
    return "sistema" if usuario.startswith("COI_VISITA") else "herramientas"


def _llave(usuario: str) -> dict:
    return {"pk": usuario, "sk": _SK}


def _renueva(instante: datetime) -> dict:
    """{renueva_en_s, se_renueva} desde un instante, como los daba `_RENUEVA_COI` de db.py:
    segundos (redondeados hacia arriba) hasta la próxima medianoche de México, y esa
    medianoche como «2026-10-17T00:00:00-06:00» (el desfase se calcula, no se escribe)."""
    sig = base.siguiente_medianoche_mexico(instante)
    desfase = int(sig.utcoffset().total_seconds())
    return {"renueva_en_s": int(math.ceil((sig - instante).total_seconds())),
            "se_renueva": db._se_renueva(sig.strftime("%Y-%m-%d %H:%M:%S"), desfase)}


def renueva() -> dict:
    """Lo mismo, desde ahora: cuánto debe durar la cookie de un visitante."""
    return _renueva(base.ahora())


def _caduca(instante: datetime) -> int:
    return base.epoca(instante + timedelta(days=2))


def _intentar(**kwargs) -> dict | None:
    """Un `update_item` condicionado. Devuelve los atributos nuevos, o None si la condición
    no se cumplió. Cualquier otro error SALE: COI falla cerrado."""
    try:
        r = base.tabla(_tabla(kwargs["Key"]["pk"])).update_item(ReturnValues="ALL_NEW", **kwargs)
    except ClientError as err:
        if base.condicion_fallida(err):
            return None
        raise
    return base.limpio(r.get("Attributes") or {})


def coi_estado(usuario: str) -> dict:
    """Lo que la persona lleva HOY (día de México): {usos, fallos, en_curso, renueva_en_s,
    se_renueva}. Una fila de un día anterior cuenta como 0 usos y 0 fallos. Sin fila, 0.
    Si DynamoDB no responde la excepción SALE: COI falla cerrado."""
    ahora = base.ahora()
    hoy = base.dia_mexico(ahora).isoformat()
    fila = base.limpio(base.tabla(_tabla(usuario)).get_item(
        Key=_llave(usuario), ConsistentRead=True).get("Item") or {})
    del_dia = fila.get("dia") == hoy
    hasta = fila.get("en_curso_hasta")
    return {"usos": int(fila.get("usos") or 0) if del_dia else 0,
            "fallos": int(fila.get("fallos") or 0) if del_dia else 0,
            "en_curso": bool(hasta) and hasta > base.texto_utc(ahora),
            **_renueva(ahora)}


def coi_tomar(usuario: str, candado: str, tope: int, caduca_s: int,
              tope_fallos: int | None = None) -> bool:
    """Toma el candado de «una sola respuesta en curso». True si es tuyo.

    UNA escritura condicionada: gana únicamente si no hay fila, o si no hay un candado
    vigente (sin `en_curso_hasta` o ya vencido) Y a la persona todavía le quedan usos hoy Y no
    ha llegado hoy al tope de intentos que no cuentan (`tope_fallos`; None = sin tope). No
    toca `usos`, `fallos` ni `dia` de una fila que ya existe: eso lo hacen `coi_sumar` y
    `coi_soltar` al terminar. Una fila nueva nace con el día de hoy y en cero."""
    ahora = base.ahora()
    valores = {
        ":c": candado,
        ":hasta": base.texto_utc(ahora + timedelta(seconds=int(caduca_s))),
        ":ahora": base.texto_utc(ahora),
        ":hoy": base.dia_mexico(ahora).isoformat(),
        ":cero": 0,
        ":tope": int(tope),
        ":tope_f": db._SIN_TOPE if tope_fallos is None else int(tope_fallos),
    }
    caduca = ""
    if usuario.startswith(VISITA):
        caduca, valores[":caduca"] = ", caduca = :caduca", _caduca(ahora)
    return _intentar(
        Key=_llave(usuario),
        UpdateExpression=("SET en_curso_hasta = :hasta, candado = :c, dia = if_not_exists(dia, :hoy), "
                          "usos = if_not_exists(usos, :cero), fallos = if_not_exists(fallos, :cero)" + caduca),
        ConditionExpression=(
            "attribute_not_exists(pk) OR ("
            "(attribute_not_exists(en_curso_hasta) OR en_curso_hasta <= :ahora) AND "
            "(attribute_not_exists(dia) OR dia <> :hoy OR ("
            "(attribute_not_exists(usos) OR usos < :tope) AND "
            "(attribute_not_exists(fallos) OR fallos < :tope_f))))"),
        ExpressionAttributeValues=valores) is not None


def coi_sumar(usuario: str, candado: str, tope: int) -> dict | None:
    """La respuesta TERMINÓ: suma 1 al uso del día y suelta el candado. Si el día de México
    cambió desde el último uso, el contador arranca en 1 (y los intentos que no contaron, en
    0; el mismo día se conservan). Devuelve {usos, renueva_en_s, se_renueva}, o None si no
    pudo (el candado ya no es tuyo —caducó y lo tomó otra respuesta— o sumar pasaría del
    tope): quien llama NO entrega la respuesta. Solo afecta la fila cuyo `candado` es el tuyo."""
    ahora = base.ahora()
    hoy = base.dia_mexico(ahora).isoformat()
    # el mismo día: suma, si no pasa del tope
    nueva = _intentar(
        Key=_llave(usuario),
        UpdateExpression="SET usos = if_not_exists(usos, :cero) + :uno REMOVE en_curso_hasta, candado",
        ConditionExpression=("candado = :c AND dia = :hoy AND "
                             "(attribute_not_exists(usos) OR usos < :tope)"),
        ExpressionAttributeValues={":c": candado, ":hoy": hoy, ":cero": 0, ":uno": 1,
                                   ":tope": int(tope)})
    if nueva is None:
        # otro día: arranca en 1 y los fallos de ayer no se arrastran (sin tope, como en SQL)
        nueva = _intentar(
            Key=_llave(usuario),
            UpdateExpression="SET usos = :uno, fallos = :cero, dia = :hoy REMOVE en_curso_hasta, candado",
            ConditionExpression="candado = :c AND (attribute_not_exists(dia) OR dia <> :hoy)",
            ExpressionAttributeValues={":c": candado, ":hoy": hoy, ":cero": 0, ":uno": 1})
    if nueva is None:
        return None
    return {"usos": int(nueva["usos"]), **_renueva(ahora)}


def coi_soltar(usuario: str, candado: str, fallo: bool = False) -> bool:
    """Suelta el candado SIN sumar un uso (la respuesta falló, tardó o la moderación la
    rechazó). Solo si sigue siendo el tuyo. Con `fallo=True` el intento queda anotado en
    `fallos` del día de México (si el día cambió, el contador arranca en 1 y `usos` en 0): ese
    intento costó una llamada y no contó, y `coi_tomar` lo cuenta contra su tope diario."""
    if not fallo:
        return _intentar(
            Key=_llave(usuario),
            UpdateExpression="REMOVE en_curso_hasta, candado",
            ConditionExpression="candado = :c",
            ExpressionAttributeValues={":c": candado}) is not None
    hoy = base.dia_mexico(base.ahora()).isoformat()
    nueva = _intentar(
        Key=_llave(usuario),
        UpdateExpression="SET fallos = if_not_exists(fallos, :cero) + :uno REMOVE en_curso_hasta, candado",
        ConditionExpression="candado = :c AND dia = :hoy",
        ExpressionAttributeValues={":c": candado, ":hoy": hoy, ":cero": 0, ":uno": 1})
    if nueva is None:
        nueva = _intentar(
            Key=_llave(usuario),
            UpdateExpression="SET fallos = :uno, usos = :cero, dia = :hoy REMOVE en_curso_hasta, candado",
            ConditionExpression="candado = :c AND (attribute_not_exists(dia) OR dia <> :hoy)",
            ExpressionAttributeValues={":c": candado, ":hoy": hoy, ":cero": 0, ":uno": 1})
    return nueva is not None


# ---------------------------------------------------------------------------
# los otros frenos de quien entra sin cuenta

def visita_apartar(ip_hash: str, tope_conexion: int, tope_todas: int) -> str | None:
    """Anota UN intento de un visitante en los dos contadores del día. None si cupo; si no,
    cuál se llenó («conexion» o «todas»), y ese intento no queda contado en ninguno."""
    ahora = base.ahora()
    dia = base.dia_mexico(ahora).isoformat()
    if not entrar.sumar(PK_IP + ip_hash, tope_conexion, ahora, dia):
        return "conexion"
    if not entrar.sumar(PK_TODAS, tope_todas, ahora, dia):
        entrar.devolver(PK_IP + ip_hash, ahora, dia)
        return "todas"
    return None


def visita_lugar(candado: str, lugares: int, caduca_s: int) -> str | None:
    """Toma uno de los `lugares` para armar a la vez, o None si están todos ocupados. El lugar
    se suelta con `visita_dejar`, y vence solo si la Lambda muere."""
    ahora = base.ahora()
    for n in random.sample(range(lugares), lugares):       # sin orden, para que no todos peleen el primero
        if _intentar(
                Key={"pk": PK_LUGAR, "sk": str(n)},
                UpdateExpression="SET candado = :c, hasta = :hasta, caduca = :caduca",
                ConditionExpression="attribute_not_exists(hasta) OR hasta <= :ahora",
                ExpressionAttributeValues={
                    ":c": candado, ":ahora": base.texto_utc(ahora), ":caduca": _caduca(ahora),
                    ":hasta": base.texto_utc(ahora + timedelta(seconds=int(caduca_s)))}) is not None:
            return str(n)
    return None


def visita_dejar(lugar: str, candado: str) -> None:
    _intentar(Key={"pk": PK_LUGAR, "sk": lugar}, UpdateExpression="REMOVE candado, hasta",
              ConditionExpression="candado = :c", ExpressionAttributeValues={":c": candado})
