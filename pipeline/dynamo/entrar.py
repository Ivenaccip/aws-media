"""OS·40 en DynamoDB: los miembros para buscar, el código vivo de cada persona y los contadores.

Lo que se lee (`miembros`, pk = correo, sk = MIEMBRO): solo los campos que deciden quién aparece y qué
se enseña (`CAMPOS`). Nunca se escribe en la fila del miembro desde aquí: el `sub` lo anota
`cuentas.guardar_sub` (OS·78) cuando se crea la cuenta o en el primer login.

LLAVES en `sistema` (sin el correo en claro: `huella` = HMAC del correo, `pipeline/entrar.huella_de`):

  pk="ENTRAR_CODIGO#<huella>"       sk="VIVO"
      El código vivo de la persona: `hash` (HMAC del código, nunca el código), `intentos`, `creado`,
      `vence` (texto UTC) y `caduca` (TTL: un día después de `vence`, para que DynamoDB la borre
      sola; quien manda es `vence`, porque el TTL puede tardar horas). Pedir otro código reemplaza
      al anterior.
  pk="ENTRAR_DIA#<huella>"          sk="<AAAA-MM-DD UTC>"   n, caduca
      Cuántos códigos se le mandaron ese día.
  pk="ENTRAR_CODIGOS"               sk="<AAAA-MM-DD UTC>"   n, caduca
      Cuántos códigos salieron ese día en total (el tope del plan de Resend).
  pk="ENTRAR_IP#<accion>#<hash IP>" sk="<AAAA-MM-DD UTC>"   n, caduca
      El límite por IP de cada ruta (buscar, codigo, clave, nueva-clave).

Todos los contadores son un `ADD` condicionado (`n < tope`): atómicos, ni en un empate se cuela uno
de más.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from pipeline.dynamo import base
from pipeline.dynamo.invitaciones import PK_CARGA, SK_MIEMBRO

SK_VIVO = "VIVO"
PK_TOTAL = "ENTRAR_CODIGOS"

# lo que hace falta de la fila del miembro para buscar y decidir
CAMPOS = ("pk", "correo", "nombre", "estado", "visto_en", "ingreso", "sub", "suspendido_en",
          "skool_se_fue", "skool_regreso", "skool_entro")

# La lista de miembros para buscar se guarda unos segundos en el proceso: una búsqueda letra por
# letra no recorre la tabla en cada tecla. Lo que decide (pedir código, crear cuenta) relee la
# fila de la persona con lectura consistente.
SEGUNDOS_CACHE = 30
_cache: dict = {"hasta": 0.0, "filas": None, "vigente": None}


def olvidar_cache() -> None:
    _cache.update(hasta=0.0, filas=None, vigente=None)


def _dia(instante: datetime) -> str:
    return base.texto_utc(instante)[:10]


def _caduca_manana(instante: datetime) -> int:
    return base.epoca(instante + timedelta(days=2))


# ---------------------------------------------------------------------------
# miembros

def vigente_desde() -> str | None:
    """El `visto_en` de la última carga COMPLETA del export (`invitaciones_miembros_vigentes`)."""
    from boto3.dynamodb.conditions import Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(PK_CARGA),
                                    ScanIndexForward=False, Limit=1, ConsistentRead=True)
    items = r.get("Items") or []
    return items[0]["sk"] if items else None


def _leer_miembros() -> list[dict]:
    from boto3.dynamodb.conditions import Attr
    nombres = {f"#c{i}": c for i, c in enumerate(CAMPOS)}
    filas = base.recorrer_todo(
        base.tabla("miembros"), FilterExpression=Attr("sk").eq(SK_MIEMBRO),
        ProjectionExpression=", ".join(nombres), ExpressionAttributeNames=nombres)
    return [base.limpio(f) for f in filas]


def miembros_y_vigente() -> tuple[list[dict], str | None]:
    """(filas de `miembros` con `CAMPOS`, vigente_desde), de la caché si es reciente."""
    if _cache["filas"] is not None and time.monotonic() < _cache["hasta"]:
        return _cache["filas"], _cache["vigente"]
    filas, vigente = _leer_miembros(), vigente_desde()
    _cache.update(hasta=time.monotonic() + SEGUNDOS_CACHE, filas=filas, vigente=vigente)
    return filas, vigente


def fila_de(correo: str) -> dict | None:
    """La fila del miembro, leída fresca (lectura consistente)."""
    item = base.tabla("miembros").get_item(
        Key={"pk": correo.strip().lower(), "sk": SK_MIEMBRO}, ConsistentRead=True).get("Item")
    return base.limpio(item) if item else None


# ---------------------------------------------------------------------------
# contadores

def sumar(pk: str, tope: int, ahora: datetime | None = None, dia: str | None = None) -> bool:
    """Suma uno al contador de hoy de `pk` si aún no llega a `tope`. True si cupo. El día es el de
    UTC, salvo que quien llama traiga el suyo en `dia` (COI cuenta por día de México)."""
    ahora = ahora or base.ahora()
    if tope <= 0:
        return False
    try:
        base.tabla("sistema").update_item(
            Key={"pk": pk, "sk": dia or _dia(ahora)},
            UpdateExpression="ADD n :uno SET caduca = :caduca",
            ConditionExpression="attribute_not_exists(n) OR n < :tope",
            ExpressionAttributeValues={":uno": 1, ":tope": tope, ":caduca": _caduca_manana(ahora)})
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return False
        raise
    return True


def devolver(pk: str, ahora: datetime | None = None, dia: str | None = None) -> None:
    """Resta uno al contador de hoy (un envío que Resend no aceptó no cuenta para el tope)."""
    ahora = ahora or base.ahora()
    try:
        base.tabla("sistema").update_item(
            Key={"pk": pk, "sk": dia or _dia(ahora)}, UpdateExpression="ADD n :menos",
            ConditionExpression="n > :cero",
            ExpressionAttributeValues={":menos": -1, ":cero": 0})
    except Exception as err:  # noqa: BLE001
        if not base.condicion_fallida(err):
            raise


def pk_ip(accion: str, ip_hash: str) -> str:
    return f"ENTRAR_IP#{accion}#{ip_hash}"


def pk_persona(huella: str) -> str:
    return f"ENTRAR_DIA#{huella}"


# ---------------------------------------------------------------------------
# el código vivo

def _llave_codigo(huella: str) -> dict:
    return {"pk": f"ENTRAR_CODIGO#{huella}", "sk": SK_VIVO}


def codigo_vivo(huella: str) -> dict | None:
    item = base.tabla("sistema").get_item(Key=_llave_codigo(huella), ConsistentRead=True).get("Item")
    return base.limpio(item) if item else None


def guardar_codigo(huella: str, hash_: str, ahora: datetime, vence: datetime) -> None:
    """El código nuevo reemplaza al anterior (y a sus intentos)."""
    base.tabla("sistema").put_item(Item={
        **_llave_codigo(huella), "hash": hash_, "intentos": 0,
        "creado": base.texto_utc(ahora), "vence": base.texto_utc(vence),
        "caduca": base.epoca(vence + timedelta(days=1))})


def gastar_intento(huella: str, hash_: str, maximo: int) -> int | None:
    """Anota un intento contra ESE código. → cuántos lleva ya contando este; None si el código ya
    no es ese (lo reemplazaron o lo borraron) o si ya no le quedan intentos."""
    try:
        r = base.tabla("sistema").update_item(
            Key=_llave_codigo(huella), UpdateExpression="ADD intentos :uno",
            ConditionExpression="#h = :h AND intentos < :max",
            ExpressionAttributeNames={"#h": "hash"},
            ExpressionAttributeValues={":uno": 1, ":h": hash_, ":max": maximo},
            ReturnValues="UPDATED_NEW")
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return None
        raise
    return int(r["Attributes"]["intentos"])


def borrar_codigo(huella: str, hash_: str) -> None:
    """Borra ESE código (si ya lo reemplazó otro, el otro se queda)."""
    try:
        base.tabla("sistema").delete_item(
            Key=_llave_codigo(huella), ConditionExpression="#h = :h",
            ExpressionAttributeNames={"#h": "hash"}, ExpressionAttributeValues={":h": hash_})
    except Exception as err:  # noqa: BLE001
        if not base.condicion_fallida(err):
            raise
