"""El contador de costos de IA del OS en DynamoDB (D-M4): dólares y llamadas por mes,
herramienta y miembro. Reemplaza a la tabla `costes` de Aurora para lo que el OS conserva.

UNA FILA POR MES, HERRAMIENTA Y MIEMBRO, en la tabla `sistema`:

    pk = "COSTO#2026-12"       el mes en UTC, como factura el proveedor
    sk = "coi#<sub>"           la herramienta y el miembro (el sub de Cognito)
    herramienta, usuario       los mismos dos, sueltos, para leerlos sin partir `sk`
    usd                        dólares sumados con la tarifa de `tools/pricing.json`
    llamadas                   llamadas al proveedor que respondieron (todas: también las
                               que no contaron como uso, porque igual se pagaron)
    sin_precio                 de esas llamadas, cuántas no tenían tarifa: sus dólares NO
                               están en `usd`. Si es mayor que 0, `usd` se queda corto

No hay texto de la persona ni de la respuesta: solo números, igual que el log de COI.

`sumar` le SUMA a la fila con `ADD`, que es atómico: dos llamadas a la vez no se pisan, y no
hay que leer antes de escribir. La fila nace con la primera llamada del mes. El total de una
herramienta no tiene fila propia: `del_mes` lo suma al leer (una consulta por mes, unas
cuantas filas por miembro activo), así cada llamada es UNA escritura y no hay dos números
que se puedan desfasar.

Anotar NUNCA tumba la llamada que se está contando: si DynamoDB falla, se deja un aviso en el
log y la persona recibe su respuesta igual. Por eso `sumar` no lanza.

Solo anota con `OS_BACKEND=dynamo` (dev desde M4, prod desde M5). Antes, en Aurora, el costo
lo sigue llevando la corrida diaria de Langfuse a `costes`.
"""
from __future__ import annotations

import logging
import math
import os
import re
from decimal import Decimal

from pipeline.dynamo import base

log = logging.getLogger("costos_os")

PK = "COSTO#"
_MES = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_HERRAMIENTA = re.compile(r"[a-z][a-z0-9_]{0,31}")
SIN_USUARIO = "-"


def mes_de(instante=None) -> str:
    """«2026-12»: el mes en UTC de un instante (por defecto, ahora)."""
    return (instante or base.ahora()).astimezone(base.UTC).strftime("%Y-%m")


def _dolares(usd) -> Decimal | None:
    """El costo listo para DynamoDB, o None si no es un número de dólares válido."""
    if isinstance(usd, bool) or not isinstance(usd, (int, float, Decimal)):
        return None
    if isinstance(usd, float) and not math.isfinite(usd):
        return None
    if usd < 0:
        return None
    return Decimal(str(round(float(usd), 6)))


def sumar(herramienta: str, usuario: str | None, usd: float | None) -> bool:
    """Le suma UNA llamada (y sus dólares, si se conocen) a la fila del mes de este miembro en
    esta herramienta. Devuelve True si quedó anotada. Nunca lanza.

    `usd` None (o que no sea un número válido) cuenta la llamada en `sin_precio` y no suma
    dólares: jamás se inventa el costo de un modelo que no está en la tarifa."""
    if os.getenv("OS_BACKEND") != "dynamo":
        return False
    if not isinstance(herramienta, str) or not _HERRAMIENTA.fullmatch(herramienta):
        log.warning("costos: herramienta no válida, no se anota")
        return False
    usuario = usuario if isinstance(usuario, str) and usuario else SIN_USUARIO
    dolares = _dolares(usd)
    valores: dict = {":uno": 1, ":h": herramienta, ":u": usuario}
    if dolares is None:
        suma = "llamadas :uno, sin_precio :uno"
    else:
        suma = "llamadas :uno, usd :usd"
        valores[":usd"] = dolares
    try:
        base.tabla("sistema").update_item(
            Key={"pk": PK + mes_de(), "sk": f"{herramienta}#{usuario}"},
            UpdateExpression=f"SET herramienta = :h, usuario = :u ADD {suma}",
            ExpressionAttributeValues=valores)
    except Exception as err:  # noqa: BLE001 — anotar jamás tumba la llamada que se cuenta
        log.warning("costos: no se pudo anotar una llamada de %s (%s)", herramienta,
                    type(err).__name__)
        return False
    return True


def del_mes(mes: str | None = None) -> dict:
    """Lo que se gastó en un mes («2026-12»; por defecto, el actual):

        {"mes", "total": {usd, llamadas, sin_precio, miembros},
         "herramientas": {"coi": {usd, llamadas, sin_precio, miembros}, …},
         "por_miembro": [{herramienta, usuario, usd, llamadas, sin_precio}, …]}

    `por_miembro` va del que más gastó al que menos. Si DynamoDB no responde, la excepción
    SALE: quien lee un reporte tiene que saber que no se pudo, no ver ceros."""
    mes = mes or mes_de()
    if not isinstance(mes, str) or not _MES.fullmatch(mes):
        raise ValueError(f"mes no válido: {mes!r} (se espera «AAAA-MM»)")
    filas = base.limpio(base.consultar_todo(
        base.tabla("sistema"), KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": PK + mes}, ConsistentRead=True))
    herramientas: dict[str, dict] = {}
    por_miembro = []
    for f in filas:
        herramienta, _, usuario = str(f["sk"]).partition("#")
        m = {"herramienta": herramienta, "usuario": usuario,
             "usd": round(float(f.get("usd", 0)), 6), "llamadas": int(f.get("llamadas", 0)),
             "sin_precio": int(f.get("sin_precio", 0))}
        por_miembro.append(m)
        h = herramientas.setdefault(herramienta, {"usd": 0.0, "llamadas": 0, "sin_precio": 0,
                                                  "miembros": 0})
        h["usd"] += m["usd"]
        h["llamadas"] += m["llamadas"]
        h["sin_precio"] += m["sin_precio"]
        h["miembros"] += 1
    for h in herramientas.values():
        h["usd"] = round(h["usd"], 6)
    total = {"usd": round(sum(h["usd"] for h in herramientas.values()), 6),
             "llamadas": sum(h["llamadas"] for h in herramientas.values()),
             "sin_precio": sum(h["sin_precio"] for h in herramientas.values()),
             "miembros": len({m["usuario"] for m in por_miembro})}
    por_miembro.sort(key=lambda m: (-m["usd"], -m["llamadas"], m["herramienta"], m["usuario"]))
    return {"mes": mes, "total": total, "herramientas": dict(sorted(herramientas.items())),
            "por_miembro": por_miembro}
