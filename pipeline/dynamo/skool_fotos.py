"""La foto de Skool en la fila del miembro, y cómo va el servicio que las trae.

En `miembros` (pk = correo, sk = MIEMBRO), solo estos campos; ni la carga del CSV ni los avisos de
StickyHive los tocan:

    skool_uid     el id de la persona en Skool, ya ligado (`skool_id` es el que manda StickyHive)
    foto_key      dónde está en S3: `miembros/<al azar>.jpg`. Se anota antes de subirla y ya no se quita:
                  es la única forma de encontrar el archivo para borrarlo
    foto_fuente   huella de la liga de la que salió: si no cambia, no se vuelve a bajar. Sin ella, la
                  foto no se enseña
    foto_en       cuándo se copió (texto UTC)
    foto_oculta   pidió que no se use: no se enseña y no se vuelve a traer

En `sistema`, pk="SKOOL_FOTOS", sk="ESTADO": la última corrida (sin nombres ni correos) y `pausa`, el
motivo por el que ya no se toca Skool (sesión vencida, bloqueado) hasta que el dueño lo revise.
"""
from __future__ import annotations

from pipeline.dynamo import base
from pipeline.dynamo.invitaciones import SK_MIEMBRO

PK, SK = "SKOOL_FOTOS", "ESTADO"
CAMPOS = ("pk", "correo", "nombre", "ingreso", "skool_entro", "skool_id", "skool_uid",
          "foto_key", "foto_fuente", "foto_oculta")


def _llave(correo: str) -> dict:
    return {"pk": correo.strip().lower(), "sk": SK_MIEMBRO}


def filas() -> list[dict]:
    """Todos los miembros, con lo que hace falta para ligarlos."""
    from boto3.dynamodb.conditions import Attr
    nombres = {f"#c{i}": c for i, c in enumerate(CAMPOS)}
    items = base.recorrer_todo(
        base.tabla("miembros"), FilterExpression=Attr("sk").eq(SK_MIEMBRO), ConsistentRead=True,
        ProjectionExpression=", ".join(nombres), ExpressionAttributeNames=nombres)
    return [base.limpio(f) for f in items]


def _actualizar(correo: str, expresion: str, valores: dict | None, condicion: str) -> bool:
    extra = {"ExpressionAttributeValues": valores} if valores else {}
    try:
        base.tabla("miembros").update_item(Key=_llave(correo), UpdateExpression=expresion,
                                           ConditionExpression=condicion, **extra)
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return False
        raise
    return True


def ligar(correo: str, uid: str, *, a_mano: bool = False) -> bool:
    """Anota su id de Skool. Una liga que ya existe solo la cambia el dueño (`a_mano`), y entonces la
    foto que tenía deja de salir: era de otra persona."""
    if a_mano:
        return _actualizar(correo, "SET skool_uid = :u REMOVE foto_fuente, foto_en",
                           {":u": uid}, "attribute_exists(pk)")
    return _actualizar(correo, "SET skool_uid = :u", {":u": uid},
                       "attribute_exists(pk) AND (attribute_not_exists(skool_uid) OR skool_uid = :u)")


def soltar(correo: str) -> bool:
    """Le quita su id de Skool, y con él la foto."""
    return _actualizar(correo, "REMOVE skool_uid, foto_fuente, foto_en", None, "attribute_exists(pk)")


_SIGUE_SIENDO = "attribute_exists(pk) AND attribute_not_exists(foto_oculta) AND skool_uid = :u"


def reservar_key(correo: str, uid: str, nueva: str) -> str | None:
    """La key donde va su foto: la que ya tenía, o `nueva`. None si pidió no salir o cambió de id."""
    try:
        r = base.tabla("miembros").update_item(
            Key=_llave(correo), UpdateExpression="SET foto_key = if_not_exists(foto_key, :k)",
            ConditionExpression=_SIGUE_SIENDO, ExpressionAttributeValues={":k": nueva, ":u": uid},
            ReturnValues="ALL_NEW")
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return None
        raise
    return r["Attributes"]["foto_key"]


def guardar_foto(correo: str, uid: str, fuente: str) -> bool:
    """Ya está arriba: que se enseñe. False si en el camino pidió no salir o cambió de id."""
    return _actualizar(correo, "SET foto_fuente = :f, foto_en = :t",
                       {":f": fuente, ":t": base.texto_utc(base.ahora()), ":u": uid}, _SIGUE_SIENDO)


def soltar_foto(correo: str) -> bool:
    """Ya no tiene foto en Skool: deja de salir."""
    return _actualizar(correo, "REMOVE foto_fuente, foto_en", None, "attribute_exists(pk)")


def key_de(correo: str) -> str | None:
    item = base.tabla("miembros").get_item(Key=_llave(correo), ConsistentRead=True).get("Item")
    return (item or {}).get("foto_key")


def ocultar(correo: str) -> bool:
    """La deja sin foto y marcada para no volver a traerla. La key se queda para borrar el archivo."""
    return _actualizar(correo, "SET foto_oculta = :s REMOVE foto_fuente, foto_en",
                       {":s": True}, "attribute_exists(pk)")


def mostrar(correo: str) -> bool:
    """Se arrepintió: la siguiente corrida le vuelve a traer su foto."""
    return _actualizar(correo, "REMOVE foto_oculta", None, "attribute_exists(pk)")


def estado() -> dict:
    item = base.tabla("sistema").get_item(Key={"pk": PK, "sk": SK}, ConsistentRead=True).get("Item")
    return base.limpio(item) if item else {}


def guardar_estado(accion: str, resultado: dict, *, pausa: str | None) -> None:
    """Escribe la fila entera: una corrida que salió bien (`pausa=None`) quita la pausa."""
    fila = {"pk": PK, "sk": SK, "accion": accion, "en": base.texto_utc(base.ahora()),
            "resultado": {k: v for k, v in resultado.items() if v is not None}}
    if pausa:
        fila["pausa"] = pausa
    base.tabla("sistema").put_item(Item=fila)
