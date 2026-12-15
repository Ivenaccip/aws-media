"""«Tiene cuenta» sin Aurora (OS·78): el login anota el sub de Cognito en la fila del miembro.

Hasta M5 el `sub` solo llegaba a `miembros` con la copia desde Aurora (`tools/aurora_a_dynamo.py`,
tabla `usuarios`). Sin Aurora, una cuenta nueva saldría «Sin conectar» en el panel para siempre.
Desde aquí, la primera vez que una persona entra con su id_token, `guardar_sub` deja su sub en la
fila de su correo: el índice `por_sub` la encuentra desde el login y el panel la cuenta con cuenta.

LLAVES: las de `invitaciones` (pk = correo en minúsculas, sk = "MIEMBRO").

  - Solo escribe `sub` (y `correo` si la fila es nueva), con `update_item` de campos sueltos:
    lo del export de Skool, el estado y el avance no se tocan.
  - Si el correo aún no tiene fila (una cortesía o el dueño, que no vienen en el export), la
    crea con solo eso, igual que la copia de Aurora. No tiene `visto_en`, así que no cuenta
    como «está en el export».
  - Si la fila ya tiene ESE sub, no escribe nada (la condición falla y se devuelve False).
  - Si tiene otro sub, gana el del login: es la cuenta que sí puede entrar (la misma regla que la
    copia, que se queda con la más reciente).
  - Un sub vive en una sola fila: si otra fila lo tenía (la persona cambió de correo en Cognito),
    se le quita, con la condición de que siga siendo ese sub.

Lo llaman `server/auth.py` (el login de hoy) y el login nuevo del OS (OS·40). La firma
`guardar_sub(correo, sub) -> bool` es el contrato entre las dos sesiones: no la cambies sin avisar.
"""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

from pipeline.dynamo import base
from pipeline.dynamo.invitaciones import SK_MIEMBRO


def _correo(correo: str) -> str:
    return (correo or "").strip().lower()            # = invitaciones._correo


def guardar_sub(correo: str, sub: str) -> bool:
    """Anota `sub` en la fila del miembro de `correo`. True si escribió; False si ya estaba.

    Lanza ValueError si falta el correo o el sub, y deja pasar los errores de DynamoDB que no
    son «ya estaba» (quien llama decide si el login sigue: el de hoy sigue)."""
    correo, sub = _correo(correo), (sub or "").strip()
    if not correo or "@" not in correo or not sub:
        raise ValueError("guardar_sub necesita un correo y un sub")
    miembros = base.tabla("miembros")
    try:
        miembros.update_item(
            Key={"pk": correo, "sk": SK_MIEMBRO},
            UpdateExpression="SET #sub = :s, #correo = if_not_exists(#correo, :c)",
            ConditionExpression="attribute_not_exists(#sub) OR #sub <> :s",
            ExpressionAttributeNames={"#sub": "sub", "#correo": "correo"},
            ExpressionAttributeValues={":s": sub, ":c": correo})
    except Exception as err:  # noqa: BLE001 — solo «ya tenía ese sub» se traga
        if base.condicion_fallida(err):
            return False
        raise
    _soltar_de_otras_filas(miembros, sub, correo)
    return True


def _soltar_de_otras_filas(miembros, sub: str, correo: str) -> None:
    """Quita `sub` de las filas de OTROS correos (por el índice `por_sub`)."""
    otras = base.consultar_todo(miembros, IndexName="por_sub",
                                KeyConditionExpression=Key("sub").eq(sub))
    for f in otras:
        if f["pk"] == correo:
            continue
        try:
            miembros.update_item(
                Key={"pk": f["pk"], "sk": f["sk"]},
                UpdateExpression="REMOVE #sub",
                ConditionExpression="#sub = :s",
                ExpressionAttributeNames={"#sub": "sub"},
                ExpressionAttributeValues={":s": sub})
        except Exception as err:  # noqa: BLE001
            if not base.condicion_fallida(err):   # otro login ya la movió: nada que hacer
                raise


def sub_de(correo: str) -> str | None:
    """El sub anotado en la fila de `correo` (None si no hay fila o no tiene cuenta)."""
    item = base.tabla("miembros").get_item(
        Key={"pk": _correo(correo), "sk": SK_MIEMBRO}, ConsistentRead=True).get("Item")
    return (item or {}).get("sub")
