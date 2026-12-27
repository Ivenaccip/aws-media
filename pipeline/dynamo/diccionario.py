"""El «Diccionario de la IA» en DynamoDB (dueño, 27-dic-2026): las palabras de /temario.

Viven en la tabla `sistema` (lo que no es de una persona), todas bajo una misma llave, así que
leerlas es UNA consulta (~116 KB con 76 palabras):

    pk = "DICCIONARIO"   sk = "PALABRA#<id>"   orden (número: de 10 en 10, para meter una en
                                               medio), y los campos de `server/diccionario/datos.py`:
                                               nombre, familia, significado, ejemplo, explicacion,
                                               sigue, tambien, formas, sin_enlazar, veces, clase
                         sk = "FAMILIAS"       {nombres: [...]}: el grupo de una palabra es su
                                               lugar en esta lista

`FAMILIAS` se escribe al final de la primera carga: sin ella, `leer` dice que la tabla todavía no
está lista y la página usa la copia del repo. Nada de aquí es de una persona ni caduca.
"""
from __future__ import annotations

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from pipeline.dynamo import base

PK = "DICCIONARIO"
SK_FAMILIAS = "FAMILIAS"
SK_PALABRA = "PALABRA#"


def _tabla():
    return base.tabla("sistema")


def _filas() -> list[dict]:
    return base.limpio(base.consultar_todo(_tabla(), KeyConditionExpression=Key("pk").eq(PK)))


def leer_filas() -> dict[str, dict]:
    """Las palabras de la tabla por su id, estén o no completas (para la carga)."""
    return {f["sk"].removeprefix(SK_PALABRA): f for f in _filas() if f["sk"].startswith(SK_PALABRA)}


def leer() -> tuple[list[str], list[dict]] | None:
    """(familias, palabras en su orden), o None si la tabla no trae el diccionario."""
    filas = _filas()
    familias = next((f.get("nombres") for f in filas if f["sk"] == SK_FAMILIAS), None)
    if familias is None:
        return None
    palabras = [f for f in filas if f["sk"].startswith(SK_PALABRA)]
    palabras.sort(key=lambda f: (f.get("orden", 0), f["sk"]))
    return familias, [{**f, "id": f["sk"].removeprefix(SK_PALABRA)} for f in palabras]


def guardar(palabra: dict, orden: int, *, pisar: bool = False) -> bool:
    """Escribe una palabra. Sin `pisar`, solo si no existe (False si ya estaba)."""
    campos = {k: v for k, v in palabra.items() if k != "id"}
    condicion = {} if pisar else {"ConditionExpression": Attr("pk").not_exists()}
    try:
        _tabla().put_item(Item={"pk": PK, "sk": SK_PALABRA + palabra["id"], "orden": orden, **campos,
                                "actualizado": base.texto_utc(base.ahora())}, **condicion)
    except ClientError as err:
        if base.condicion_fallida(err):
            return False
        raise
    return True


def guardar_familias(nombres: list[str]) -> None:
    _tabla().put_item(Item={"pk": PK, "sk": SK_FAMILIAS, "nombres": nombres,
                            "actualizado": base.texto_utc(base.ahora())})
