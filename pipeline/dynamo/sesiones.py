"""El calendario de sesiones en vivo guardado en DynamoDB (lo trae `pipeline/sesiones.py`).

UNA SOLA FILA en `sistema` (no es de nadie):

  pk="SESIONES"  sk="CALENDARIO"
      sesiones        JSON en texto: [{id, titulo, inicio, fin}] (inicio/fin «…Z», UTC)
      actualizado_en  texto_utc de cuando se trajo de StickyHive
      fallo_en        texto_utc de la última vez que StickyHive falló (opcional)

`guardar` reemplaza la fila entera (así se borra un `fallo_en` viejo). `anotar_fallo` solo toca
`fallo_en`: lo guardado se sigue enseñando.
"""
from __future__ import annotations

import json
from datetime import datetime

from pipeline.dynamo import base

PK, SK = "SESIONES", "CALENDARIO"


def _fecha(valor) -> datetime | None:
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        return base.de_texto_utc(valor)
    except ValueError:
        return None


def leer() -> dict | None:
    """{sesiones, actualizado_en, fallo_en} o None si nunca se ha guardado nada."""
    item = base.tabla("sistema").get_item(Key={"pk": PK, "sk": SK}).get("Item")
    if not item:
        return None
    try:
        sesiones = json.loads(item.get("sesiones") or "[]")
    except (TypeError, ValueError):
        sesiones = []
    if not isinstance(sesiones, list):
        sesiones = []
    return {"sesiones": [s for s in sesiones if isinstance(s, dict)],
            "actualizado_en": _fecha(item.get("actualizado_en")),
            "fallo_en": _fecha(item.get("fallo_en"))}


def guardar(sesiones: list[dict], instante: datetime) -> None:
    base.tabla("sistema").put_item(Item={
        "pk": PK, "sk": SK,
        "sesiones": json.dumps(sesiones, ensure_ascii=False, separators=(",", ":")),
        "actualizado_en": base.texto_utc(instante),
    })


def anotar_fallo(instante: datetime) -> None:
    base.tabla("sistema").update_item(
        Key={"pk": PK, "sk": SK}, UpdateExpression="SET fallo_en = :f",
        ExpressionAttributeValues={":f": base.texto_utc(instante)})
