"""Lo común del estado del OS en DynamoDB: a qué tabla se habla, el reloj y los formatos.

Cada sección (`invitaciones`, `coi`, `biblioteca`, `clases`) vive en su propio módulo con
las MISMAS funciones, nombres y argumentos que `pipeline/db.py`. `db.py` las despacha aquí
cuando `OS_BACKEND=dynamo` (ver `db._os`), así que los endpoints no cambian.

Reglas que comparten todas las secciones:

  - **El reloj es `ahora()`**, nunca `datetime.now()` suelto: las pruebas lo fijan. En
    Postgres el reloj era `now()` de la base; aquí es el de la Lambda (UTC, con zona).
  - **Las fechas salen como las daba Postgres**: `texto_utc()` da «2026-10-16 18:20:00.123456»,
    que es lo que devolvía `(… AT TIME ZONE 'UTC')::text`, siempre con 6 decimales para que
    ordenar el texto sea ordenar el tiempo.
  - **Atómico = una escritura condicionada o una transacción.** Lo que en Postgres era
    `INSERT … ON CONFLICT DO NOTHING` o `UPDATE … WHERE`, aquí es `ConditionExpression`; si
    la condición no se cumple, `condicion_fallida(err)` lo reconoce.
  - **Números**: DynamoDB los devuelve como `Decimal`; `limpio()` los regresa a int/float.

boto3 se importa perezoso, como en `db.py`: en local con `json` nadie lo necesita.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from zoneinfo import ZoneInfo

from pipeline.dynamo.tablas import nombre_fisico

# El día de las cuotas (COI, el cupo del invitador) es el de México, igual que en db.py.
ZONA = ZoneInfo("America/Mexico_City")
UTC = timezone.utc


# ---------------------------------------------------------------------------
# a qué tabla se habla

def prefijo() -> str:
    """El prefijo de las tablas de este entorno («aws-media-os» en prod, «aws-media-os-dev»
    en dev). Lo pone el CDK en la Lambda; sin él no hay a dónde escribir."""
    p = os.getenv("OS_TABLAS", "")
    if not p:
        raise RuntimeError("OS_BACKEND=dynamo sin OS_TABLAS: falta el prefijo de las tablas")
    return p


@lru_cache(maxsize=1)
def _recurso():
    import boto3  # perezoso
    return boto3.resource("dynamodb", region_name=os.getenv("AWS_REGION")
                          or os.getenv("AWS_DEFAULT_REGION") or "us-east-1")


def tabla(nombre: str):
    """La tabla de boto3 (`Table`) por su nombre corto: «miembros», «actividad»…"""
    return _recurso().Table(nombre_fisico(prefijo(), nombre))


def nombre_tabla(nombre: str) -> str:
    """El nombre físico, para `transact_write_items` del cliente."""
    return nombre_fisico(prefijo(), nombre)


def cliente():
    """El cliente de bajo nivel (transacciones). Comparte la sesión del recurso."""
    return _recurso().meta.client


def olvidar_conexion() -> None:
    """Las pruebas cambian de DynamoDB falso entre una y otra: que la siguiente llamada
    arme el recurso de nuevo."""
    _recurso.cache_clear()


# ---------------------------------------------------------------------------
# el reloj

def ahora() -> datetime:
    """El instante actual, en UTC y con zona. Las pruebas lo reemplazan."""
    return datetime.now(UTC)


def texto_utc(instante: datetime) -> str:
    """Un instante → «2026-10-16 18:20:00.123456» (UTC, 6 decimales siempre)."""
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=UTC)
    return instante.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")


def de_texto_utc(texto: str) -> datetime:
    """La vuelta de `texto_utc`: «2026-10-16 18:20:00.123456» (o sin decimales, o con
    menos de 6, como los recortaba Postgres) → datetime con zona UTC."""
    t = texto.strip().replace("T", " ")
    segundos, _, fraccion = t[:19], t[19:20], t[20:].rstrip("Z")
    micro = int(fraccion[:6].ljust(6, "0")) if fraccion else 0
    return datetime.strptime(segundos, "%Y-%m-%d %H:%M:%S").replace(
        microsecond=micro, tzinfo=UTC)


def texto_de(valor) -> str | None:
    """Una fecha de Aurora como venga (datetime, el `::text` de Postgres «…35.12+00», ISO con
    «T»/«Z», o el texto UTC de la copia) → `texto_utc`. Vacío o None → None. Es lo que usan
    los armadores de filas de la copia (M3, `tools/aurora_a_dynamo.py`)."""
    from pipeline.invitaciones import fecha  # perezoso: la sección del invitador no hace falta aquí
    if valor is None or valor == "":
        return None
    instante = fecha(valor)
    if instante is None:
        raise ValueError(f"fecha no válida: {valor!r}")
    return texto_utc(instante)


def dia_mexico(instante: datetime | None = None) -> date:
    """El día de México de un instante (por defecto, ahora)."""
    return (instante or ahora()).astimezone(ZONA).date()


def siguiente_medianoche_mexico(instante: datetime | None = None) -> datetime:
    """La próxima medianoche de México, como instante con su zona (respeta cambios de
    horario: la medianoche se arma en hora de pared y se localiza)."""
    local = (instante or ahora()).astimezone(ZONA)
    manana = local.date() + timedelta(days=1)
    return datetime(manana.year, manana.month, manana.day, tzinfo=ZONA)


def epoca(instante: datetime) -> int:
    """Segundos desde 1970: lo que pide el TTL de DynamoDB (`caduca`)."""
    return int(instante.timestamp())


# ---------------------------------------------------------------------------
# errores y números

def condicion_fallida(err: Exception) -> bool:
    """¿El error es «la condición no se cumplió»? (en una escritura suelta o en una
    transacción cancelada solo por condiciones)."""
    respuesta = getattr(err, "response", None) or {}
    codigo = respuesta.get("Error", {}).get("Code", "")
    if codigo == "ConditionalCheckFailedException":
        return True
    if codigo == "TransactionCanceledException":
        razones = respuesta.get("CancellationReasons") or []
        codigos = {r.get("Code") for r in razones if r.get("Code") not in (None, "None")}
        return bool(codigos) and codigos <= {"ConditionalCheckFailed"}
    return False


def limpio(valor):
    """Decimal → int (si es entero) o float, recorriendo dicts, listas y sets."""
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    if isinstance(valor, dict):
        return {k: limpio(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [limpio(v) for v in valor]
    if isinstance(valor, set):
        return {limpio(v) for v in valor}
    return valor


def consultar_todo(tabla_, **kwargs) -> list[dict]:
    """`query` siguiendo la paginación (LastEvaluatedKey) hasta el final."""
    filas: list[dict] = []
    while True:
        r = tabla_.query(**kwargs)
        filas.extend(r.get("Items", []))
        if "LastEvaluatedKey" not in r:
            return filas
        kwargs["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def recorrer_todo(tabla_, **kwargs) -> list[dict]:
    """`scan` siguiendo la paginación hasta el final. Solo para tablas chicas (clases, el
    export de ~1,200 miembros): el resto se busca por llave."""
    filas: list[dict] = []
    while True:
        r = tabla_.scan(**kwargs)
        filas.extend(r.get("Items", []))
        if "LastEvaluatedKey" not in r:
            return filas
        kwargs["ExclusiveStartKey"] = r["LastEvaluatedKey"]
