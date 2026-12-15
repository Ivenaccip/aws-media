"""OS·43.2 — el tope diario de «Pregúntale a la clase» en DynamoDB.

Solo DynamoDB: esta herramienta nace después de la migración y nunca vivió en Aurora, así que no
pasa por `pipeline/db.py` (`@_os`). El API exige `OS_BACKEND=dynamo`.

UNA FILA POR PERSONA, en la tabla `herramientas`:

    pk = <usuario> (el sub de Cognito)     sk = "PREGUNTA"
    dia     «2026-12-09», el día de MÉXICO del último uso
    usos    preguntas con respuesta del día `dia`

No guarda la pregunta ni la respuesta: solo la cuenta.

SIN CANDADO. A diferencia de COI, buscar es barato y no tarda: el API lee el estado, busca y
SOLO si hubo respuesta suma con una escritura condicionada (`usos < tope`). Dos pestañas a la vez
pueden buscar las dos, pero solo cuentan las que caben: la que no, no se entrega (429).
"""
from __future__ import annotations

from botocore.exceptions import ClientError

from pipeline.dynamo import base
from pipeline.dynamo.coi import _renueva

_SK = "PREGUNTA"


def _llave(usuario: str) -> dict:
    return {"pk": usuario, "sk": _SK}


def pregunta_estado(usuario: str) -> dict:
    """Lo que la persona lleva HOY (día de México): {usos, renueva_en_s, se_renueva}. Una fila de
    otro día cuenta como 0. Si DynamoDB no responde la excepción SALE: el API falla cerrado."""
    ahora = base.ahora()
    fila = base.limpio(base.tabla("herramientas").get_item(
        Key=_llave(usuario), ConsistentRead=True).get("Item") or {})
    del_dia = fila.get("dia") == base.dia_mexico(ahora).isoformat()
    return {"usos": int(fila.get("usos") or 0) if del_dia else 0, **_renueva(ahora)}


def _intentar(**kwargs) -> dict | None:
    try:
        r = base.tabla("herramientas").update_item(ReturnValues="ALL_NEW", **kwargs)
    except ClientError as err:
        if base.condicion_fallida(err):
            return None
        raise
    return base.limpio(r.get("Attributes") or {})


def pregunta_sumar(usuario: str, tope: int) -> dict | None:
    """Suma 1 al uso de hoy si no pasa del tope. Devuelve {usos, renueva_en_s, se_renueva}, o
    None si ya no cabe: quien llama NO entrega la respuesta. Como en COI, son dos escrituras
    condicionadas posibles («mismo día» y «otro día»); cada una es correcta por sí sola."""
    ahora = base.ahora()
    hoy = base.dia_mexico(ahora).isoformat()
    nueva = _intentar(
        Key=_llave(usuario),
        UpdateExpression="SET usos = usos + :uno",
        ConditionExpression="dia = :hoy AND usos < :tope",
        ExpressionAttributeValues={":hoy": hoy, ":uno": 1, ":tope": int(tope)})
    if nueva is None:
        if int(tope) < 1:
            return None
        nueva = _intentar(
            Key=_llave(usuario),
            UpdateExpression="SET usos = :uno, dia = :hoy",
            ConditionExpression="attribute_not_exists(pk) OR attribute_not_exists(dia) OR dia <> :hoy",
            ExpressionAttributeValues={":hoy": hoy, ":uno": 1})
    if nueva is None:
        return None
    return {"usos": int(nueva["usos"]), **_renueva(ahora)}
