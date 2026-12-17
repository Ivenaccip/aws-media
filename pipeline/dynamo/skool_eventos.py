"""Las altas y bajas de Skool que avisa StickyHive, anotadas en la fila del miembro (16 dic 2026).

StickyHive ve la comunidad de Skool y, con una automatización por evento, llama a
`POST /api/skool/eventos` (`server/skool_eventos_api.py`). Aquí solo se ANOTA en la fila de `miembros`
(pk = correo, sk = MIEMBRO) cuándo pasó cada cosa. Nadie se suspende solo: el aviso de privacidad dice
que la revisión es a mano, así que el panel enseña «Bajas por revisar» y el admin decide.

Cada evento tiene su campo, con el instante en que pasó (texto UTC, como `visto_en`):

    member_churned        → skool_se_fue      su acceso terminó (la baja de verdad)
    member_cancelling     → skool_cancela     pidió cancelar; conserva el acceso hasta skool_acceso_termina
    member_renewed        → skool_regreso     volvió a pagar (o cambió de plan)
    member_card_declined  → skool_tarjeta     le rechazaron la tarjeta
    member_joined         → skool_entro       entró a la comunidad (el ALTA: ver `alta`)

**Las altas** (decisión del dueño, 16 dic 2026: Zapier sale y las altas llegan por StickyHive) sí
crean la fila si no existe, con el formato de la carga del CSV: pk = correo en minúsculas, sk = MIEMBRO,
`visto_en` = ahora (así entra al export vigente hasta la siguiente carga), y `estado`, `creado`, `nombre`
e `ingreso` solo si la fila no los tiene: **lo del CSV gana**. StickyHive no trae el plan: la fila entra
sin plan ni categoría y la siguiente carga los llena. Nunca escribe `sub`.

Lo que se cuida:
  - **No pisa lo del export.** Es un `update_item` que solo toca estos campos: la carga del CSV
    (`invitaciones_guardar_miembros`) tampoco los toca, así que conviven.
  - **Repetido o atrasado no cambia nada.** Un campo solo se escribe si su instante es más nuevo que
    el que ya tiene: el mismo aviso dos veces, o uno viejo que llega tarde, deja la fila igual.
  - **Solo el alta crea miembros.** Un aviso de baja de un correo sin fila no la crea: responde
    `sin_miembro` y el CSV lo cubre.
  - **Un alta repetida no cambia nada.** Cuenta como nueva si la fila nunca tuvo `skool_entro`, o si se
    fue (`skool_se_fue`) después de su última entrada y esta llega después de esa salida.

`suspender` y `reactivar` anotan lo que hizo el admin desde el panel (`server/miembros_admin_api.py`,
que primero lo hace en Cognito).
"""
from __future__ import annotations

from datetime import datetime

from pipeline.dynamo import base
from pipeline.dynamo import invitaciones as dyn_inv

# evento de StickyHive → campo de la fila
CAMPOS: dict[str, str] = {
    "member_churned": "skool_se_fue",
    "member_cancelling": "skool_cancela",
    "member_renewed": "skool_regreso",
    "member_card_declined": "skool_tarjeta",
}
ALTA = "member_joined"
EVENTOS = (*CAMPOS, ALTA)
CAMPO_ENTRO = "skool_entro"
CAMPO_ACCESO = "skool_acceso_termina"
CAMPO_ID = "skool_id"
LARGO_ID = 64
LARGO_NOMBRE = 200

ANOTADO, REPETIDO, SIN_MIEMBRO, NUEVO = "anotado", "repetido", "sin_miembro", "nuevo"


def _llave(correo: str) -> dict:
    return {"pk": correo.strip().lower(), "sk": dyn_inv.SK_MIEMBRO}


def anotar(correo: str, evento: str, cuando: datetime, *, acceso_termina: datetime | None = None,
           skool_id: str | None = None) -> str:
    """Anota un evento de Skool en la fila del miembro. Devuelve ANOTADO, REPETIDO (ya tenía uno igual
    o más nuevo) o SIN_MIEMBRO (no hay fila de ese correo)."""
    if evento not in CAMPOS:
        raise ValueError(f"evento desconocido: {evento!r}")
    t = base.texto_utc(cuando)
    nombres = {"#c": CAMPOS[evento], "#pk": "pk"}
    valores = {":t": t}
    sets = ["#c = :t"]
    if evento == "member_cancelling" and acceso_termina is not None:
        nombres["#fin"] = CAMPO_ACCESO
        valores[":fin"] = base.texto_utc(acceso_termina)
        sets.append("#fin = :fin")
    if skool_id:
        nombres["#id"] = CAMPO_ID
        valores[":id"] = skool_id[:LARGO_ID]
        sets.append("#id = :id")
    try:
        base.tabla("miembros").update_item(
            Key=_llave(correo), UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="attribute_exists(#pk) AND (attribute_not_exists(#c) OR #c < :t)",
            ExpressionAttributeNames=nombres, ExpressionAttributeValues=valores)
    except Exception as err:  # noqa: BLE001
        if not base.condicion_fallida(err):
            raise
        fila = base.tabla("miembros").get_item(Key=_llave(correo), ConsistentRead=True).get("Item")
        return REPETIDO if fila else SIN_MIEMBRO
    return ANOTADO


def alta(correo: str, cuando: datetime, *, nombre: str | None = None, skool_id: str | None = None,
         estado: str = "ok") -> str:
    """Entró a la comunidad: crea la fila o la completa. Devuelve NUEVO (no había fila), ANOTADO (ya
    había fila: un miembro del CSV o alguien que se fue y volvió) o REPETIDO (no cambió nada).

    `estado` solo vale si la fila no tiene uno ('revisar' para un dominio sospechoso, como la carga
    del CSV): lo que el dueño aprobó o excluyó no se toca."""
    if estado not in dyn_inv.ESTADOS:
        raise ValueError(f"estado desconocido: {estado!r}")
    ahora = base.texto_utc(base.ahora())
    t = base.texto_utc(cuando)
    nombres = {"#correo": "correo", "#visto": "visto_en", "#estado": "estado",
               "#creado": "creado", "#ingreso": "ingreso", "#entro": CAMPO_ENTRO,
               "#fue": CAMPOS["member_churned"]}
    valores = {":correo": correo.strip().lower(), ":ahora": ahora, ":estado": estado, ":t": t}
    sets = ["#correo = :correo", "#visto = :ahora", "#estado = if_not_exists(#estado, :estado)",
            "#creado = if_not_exists(#creado, :ahora)", "#ingreso = if_not_exists(#ingreso, :t)",
            "#entro = :t"]
    nombre = " ".join((nombre or "").split())[:LARGO_NOMBRE]
    if nombre:
        nombres["#nombre"] = "nombre"
        valores[":nombre"] = nombre
        sets.append("#nombre = if_not_exists(#nombre, :nombre)")
    if skool_id:
        nombres["#id"] = CAMPO_ID
        valores[":id"] = skool_id[:LARGO_ID]
        sets.append("#id = :id")
    try:
        r = base.tabla("miembros").update_item(
            Key=_llave(correo), UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="attribute_not_exists(#entro) OR (#fue > #entro AND #fue < :t)",
            ExpressionAttributeNames=nombres, ExpressionAttributeValues=valores,
            ReturnValues="ALL_OLD")       # vacío si la fila no existía
    except Exception as err:  # noqa: BLE001
        if not base.condicion_fallida(err):
            raise
        return REPETIDO
    return ANOTADO if r.get("Attributes") else NUEVO


def suspender(correo: str) -> bool:
    """Anota que el admin la suspendió. False si no hay fila de ese correo."""
    try:
        base.tabla("miembros").update_item(
            Key=_llave(correo), UpdateExpression="SET #s = :t",
            ConditionExpression="attribute_exists(#pk)",
            ExpressionAttributeNames={"#s": "suspendido_en", "#pk": "pk"},
            ExpressionAttributeValues={":t": base.texto_utc(base.ahora())})
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return False
        raise
    return True


def reactivar(correo: str) -> bool:
    """Quita la marca de suspendida y anota cuándo se reactivó. False si no hay fila."""
    try:
        base.tabla("miembros").update_item(
            Key=_llave(correo), UpdateExpression="SET #r = :t REMOVE #s",
            ConditionExpression="attribute_exists(#pk)",
            ExpressionAttributeNames={"#s": "suspendido_en", "#r": "reactivado_en", "#pk": "pk"},
            ExpressionAttributeValues={":t": base.texto_utc(base.ahora())})
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return False
        raise
    return True


def es_baja(fila: dict, vigente: str | None, en_export: bool) -> bool:
    """¿Va en «Bajas por revisar»? Tiene cuenta, no está suspendida y salió de Skool (StickyHive avisó
    que se fue, o ya no está en el export vigente) sin haber regresado después (volvió a pagar o
    volvió a entrar)."""
    if not fila.get("sub") or fila.get("suspendido_en"):
        return False
    salidas = [fila.get("skool_se_fue")]
    if vigente and not en_export and fila.get("visto_en"):
        salidas.append(vigente)       # el export vigente ya no la trae: salió antes de esa carga
    salida = max((s for s in salidas if s), default=None)
    if not salida:
        return False
    regreso = max((r for r in (fila.get("skool_regreso"), fila.get(CAMPO_ENTRO)) if r), default=None)
    return not (regreso and regreso > salida)
