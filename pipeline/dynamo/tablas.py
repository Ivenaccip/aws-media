"""Las 5 tablas de DynamoDB del OS, en un solo lugar (docs/os-v4/MIGRACION-DYNAMO.md §2).

Python puro, sin boto3 ni el CDK: lo leen las dos puntas que tienen que coincidir.

  - `infra/stacks/estado_os.py` crea las tablas reales con estas llaves e índices.
  - Las pruebas crean las mismas tablas en el DynamoDB falso (moto) con `crear_todas()`.

Si una llave o un índice cambia aquí, cambia en los dos lados a la vez. Cambiar la llave
de una tabla que ya tiene datos NO se hace en sitio: CloudFormation la reemplaza (tabla
nueva, vacía). Por eso `tests/test_estado_os_infra.py` fija estos valores.

Todas las tablas usan los mismos nombres de atributo para su llave: `pk` (de quién es la
fila) y `sk` (qué fila es, ordenada dentro de `pk`). Cada sección elige qué pone en ellos
(ver el encabezado de su módulo en `pipeline/dynamo/`). Los índices sí llevan nombres de
atributo propios, porque solo entran las filas que los tienen («índices dispersos»).
"""
from __future__ import annotations

# nombre corto → definición. El nombre físico es f"{prefijo}-{nombre}" (ver `nombre_fisico`).
TABLAS: dict[str, dict] = {
    # Una fila por persona, por correo en minúsculas. `sub` (de Cognito) entra cuando la
    # persona tiene cuenta: el índice encuentra la fila desde el login.
    "miembros": {
        "indices": {"por_sub": ("sub", None)},
        "ttl": None,
    },
    # Lo que le pasa a cada persona, ordenado por fecha dentro de su correo: invitaciones,
    # recordatorios, pasos del OS, mensajes. `tipo` agrupa a todas las personas (p. ej. todas
    # las invitaciones vivas); `por_aprobar` es la cola de mensajes del panel (Fase 3).
    "actividad": {
        "indices": {"por_tipo": ("tipo", "sk"), "por_aprobar": ("por_aprobar", "sk")},
        "ttl": None,
    },
    # Lo de cada persona en las herramientas, por su sub: COI, sus prompts, sus fijados.
    "herramientas": {
        "indices": {},
        "ttl": None,
    },
    # El catálogo de clases del Aula y sus filas candado (número vivo, clave).
    "clases": {
        "indices": {},
        "ttl": None,
    },
    # Lo que no es de una persona: interruptores, cargas del export, contadores del día y
    # límites por IP. Las filas con `caduca` (segundos desde 1970) las borra DynamoDB solo.
    "sistema": {
        "indices": {},
        "ttl": "caduca",
    },
}


def nombre_fisico(prefijo: str, nombre: str) -> str:
    """«aws-media-os-dev» + «miembros» → «aws-media-os-dev-miembros»."""
    if nombre not in TABLAS:
        raise KeyError(f"no hay tabla «{nombre}» en el OS: {sorted(TABLAS)}")
    return f"{prefijo}-{nombre}"


def definicion_create_table(prefijo: str, nombre: str) -> dict:
    """Los argumentos de `create_table` (boto3) para una tabla: los usan las pruebas con
    moto. El CDK arma lo mismo con sus propias clases (infra/stacks/estado_os.py)."""
    t = TABLAS[nombre]
    atributos = {"pk", "sk"}
    gsis = []
    for indice, (hash_, rango) in t["indices"].items():
        atributos.add(hash_)
        llave = [{"AttributeName": hash_, "KeyType": "HASH"}]
        if rango:
            atributos.add(rango)
            llave.append({"AttributeName": rango, "KeyType": "RANGE"})
        gsis.append({"IndexName": indice, "KeySchema": llave,
                     "Projection": {"ProjectionType": "ALL"}})
    args = {
        "TableName": nombre_fisico(prefijo, nombre),
        "KeySchema": [{"AttributeName": "pk", "KeyType": "HASH"},
                      {"AttributeName": "sk", "KeyType": "RANGE"}],
        "AttributeDefinitions": [{"AttributeName": a, "AttributeType": "S"}
                                 for a in sorted(atributos)],
        "BillingMode": "PAY_PER_REQUEST",
    }
    if gsis:
        args["GlobalSecondaryIndexes"] = gsis
    return args


def crear_todas(cliente, prefijo: str) -> None:
    """Crea las 5 tablas (y su TTL) con un cliente de boto3. Solo para pruebas y para el
    DynamoDB local: en AWS las crea el CDK."""
    for nombre, t in TABLAS.items():
        cliente.create_table(**definicion_create_table(prefijo, nombre))
        if t["ttl"]:
            cliente.update_time_to_live(
                TableName=nombre_fisico(prefijo, nombre),
                TimeToLiveSpecification={"Enabled": True, "AttributeName": t["ttl"]})
