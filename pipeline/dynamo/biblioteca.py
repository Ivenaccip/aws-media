"""La Biblioteca de prompts en DynamoDB: los «Míos» de cada persona y sus fijados.

Las mismas siete funciones que `pipeline/db.py` (`biblioteca_mios`, `biblioteca_contar_mios`,
`biblioteca_crear_mio`, `biblioteca_borrar_mio`, `biblioteca_ids_mios`, `biblioteca_fijados`,
`biblioteca_fijar`), con los mismos argumentos y lo mismo de vuelta.

TODO VIVE BAJO LA PERSONA, en la tabla `herramientas` (pk = su usuario, el sub de Cognito):

    sk = "PROMPT#<id>"         un «mío»: id, clave (si vino), titulo, para_que, prompt,
                               categoria, etiquetas (lista), origen, creado (texto UTC,
                               `base.texto_utc`)
    sk = "PROMPT_CLAVE#<clave>"  la fila candado de la clave: {id}. Es lo que en Aurora era el
                               índice único (usuario, clave): hace idempotente el doble clic
    sk = "FIJADOS"             {ids, actualizado}: `ids` es la lista del top 3 como TEXTO JSON
                               (`_lista_json`), para poder compararla en una condición

Lo de otra persona no se alcanza nunca: toda lectura y escritura lleva `pk = usuario`.

LOS CANDADOS (docs/os-v4/MIGRACION-DYNAMO.md §3):

  - Guardar: UNA transacción escribe el prompt y su fila de clave, cada uno «solo si no
    existe». Si la clave ya está, gana el registro que ya existía (`creado=False`). El tope
    se cuenta antes (como en Aurora, «se mide al empezar»: dos guardados simultáneos justo en
    el límite pueden pasarse por uno; no es dinero ni seguridad).
  - Borrar: UNA transacción borra el prompt, su fila de clave y lo saca de los fijados
    (comparando la lista que se leyó: si otra pestaña la cambió en medio, se vuelve a leer).
  - Fijar con `antes`: comparar-y-cambiar en UNA escritura condicionada sobre el texto JSON.

ORDEN DE «MÍOS». DynamoDB entrega los prompts en el orden de su sk (el id), no por fecha:
se leen TODOS (paginando por llave: lo ya leído no se mueve aunque otra pestaña escriba
entre páginas, y DynamoDB corta cada página a 1 MB por su cuenta) y se ordenan aquí, el
más nuevo primero y los empates por id, igual que el `ORDER BY creado DESC, id` de Aurora.

Para el copiado desde Aurora (M3): cada fila de `biblioteca_mios` → un `PROMPT#<id>` (y su
`PROMPT_CLAVE#<clave>` si trae clave); `biblioteca_fijados` → `FIJADOS` con `ids` escrito
con `_lista_json` (no con el `::text` de Postgres) para que la comparación de `antes` cuadre.
"""
from __future__ import annotations

import json

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from pipeline import db
from pipeline.dynamo import base

_PROMPT = "PROMPT#"
_CLAVE = "PROMPT_CLAVE#"
_FIJADOS = "FIJADOS"
_CAMPOS_MIO = ("id", "titulo", "para_que", "prompt", "categoria", "etiquetas", "origen", "creado")
_MAX_LLAVE = 1024          # bytes de una llave de ordenamiento en DynamoDB
_REINTENTOS_BORRAR = 5

# Límite de filas por página al leer los «míos». None = lo que quepa en 1 MB (lo normal).
# Las pruebas lo bajan para forzar varias páginas.
_PAGINA: int | None = None


def _tabla():
    return base.tabla("herramientas")


def _lista_json(ids) -> str:
    """La lista de fijados como texto, SIEMPRE con la misma forma: así comparar el texto es
    comparar la lista (orden y contenido)."""
    return json.dumps(list(ids), ensure_ascii=False)


def _cabe(sk: str) -> bool:
    return len(sk.encode("utf-8")) <= _MAX_LLAVE


def _mio(item: dict) -> dict:
    """El ítem → la forma de siempre: exactamente los 8 campos, `creado` «…T18:20:00Z»."""
    item = base.limpio(item)
    fila = {c: item.get(c) for c in _CAMPOS_MIO}
    fila["etiquetas"] = list(item.get("etiquetas") or [])
    fila["creado"] = db._creado_iso(item["creado"])
    return fila


def _prompts(usuario: str) -> list[dict]:
    """Todos los ítems `PROMPT#` de la persona, paginando por llave."""
    kwargs = {"KeyConditionExpression": Key("pk").eq(usuario) & Key("sk").begins_with(_PROMPT),
              "ConsistentRead": True}
    if _PAGINA:
        kwargs["Limit"] = _PAGINA
    filas: list[dict] = []
    tabla = _tabla()
    while True:
        r = tabla.query(**kwargs)
        filas.extend(r.get("Items", []))
        if "LastEvaluatedKey" not in r:
            return filas
        kwargs["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def biblioteca_mios(usuario: str) -> list[dict]:
    """Los prompts guardados de ESTA persona, el más nuevo primero (los empates, por id)."""
    items = [base.limpio(i) for i in _prompts(usuario)]
    # `creado` es texto UTC con 6 decimales: ordenar el texto es ordenar el tiempo. Dos
    # pasadas estables = `ORDER BY creado DESC, id`.
    items.sort(key=lambda i: i["id"])
    items.sort(key=lambda i: i["creado"], reverse=True)
    return [_mio(i) for i in items]


def biblioteca_contar_mios(usuario: str) -> int:
    kwargs = {"KeyConditionExpression": Key("pk").eq(usuario) & Key("sk").begins_with(_PROMPT),
              "ConsistentRead": True, "Select": "COUNT"}
    total = 0
    tabla = _tabla()
    while True:
        r = tabla.query(**kwargs)
        total += int(r.get("Count", 0))
        if "LastEvaluatedKey" not in r:
            return total
        kwargs["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def _previo_por_clave(usuario: str, clave: str) -> dict | None:
    if not _cabe(_CLAVE + clave):
        return None
    puntero = _tabla().get_item(Key={"pk": usuario, "sk": _CLAVE + clave},
                                ConsistentRead=True).get("Item")
    if not puntero:
        return None
    previo = _tabla().get_item(Key={"pk": usuario, "sk": _PROMPT + puntero["id"]},
                               ConsistentRead=True).get("Item")
    return _mio(previo) if previo else None


def biblioteca_crear_mio(usuario: str, *, id_: str, clave: str | None, titulo: str,
                         para_que: str, prompt: str, categoria: str, etiquetas: list[str],
                         origen: str, tope: int) -> tuple[dict, bool] | None:
    """Guarda un «mío». Devuelve (registro, creado) o None.

    - No guarda si la persona ya tiene `tope` (contados al empezar).
    - `clave` repetida (doble clic): devuelve el registro que ya existía con `creado=False`.
      Es de ESTA persona: la fila de clave vive bajo su usuario.
    - None = lleno, o el id al azar chocó: quien llama distingue contando."""
    if biblioteca_contar_mios(usuario) < int(tope) and _cabe(_PROMPT + id_) \
            and (not clave or _cabe(_CLAVE + clave)):
        item = {"pk": usuario, "sk": _PROMPT + id_, "id": id_, "titulo": titulo,
                "para_que": para_que, "prompt": prompt, "categoria": categoria,
                "etiquetas": list(etiquetas or []), "origen": origen,
                "creado": base.texto_utc(base.ahora())}
        if clave:
            item["clave"] = clave
        tabla = base.nombre_tabla("herramientas")
        operaciones = [{"Put": {"TableName": tabla, "Item": item,
                                "ConditionExpression": "attribute_not_exists(pk)"}}]
        if clave:
            operaciones.append({"Put": {
                "TableName": tabla,
                "Item": {"pk": usuario, "sk": _CLAVE + clave, "id": id_},
                "ConditionExpression": "attribute_not_exists(pk)"}})
        try:
            base.cliente().transact_write_items(TransactItems=operaciones)
            return _mio(item), True
        except ClientError as err:
            if not base.condicion_fallida(err):
                raise
    if clave:
        previo = _previo_por_clave(usuario, clave)
        if previo:
            return previo, False
    return None


def biblioteca_borrar_mio(usuario: str, id_: str) -> bool:
    """Borra un «mío» de ESTA persona, libera su clave y lo saca de sus fijados, en UNA
    transacción. False si no existe o es de otra persona (no se distingue)."""
    if not _cabe(_PROMPT + id_):
        return False
    tabla = base.nombre_tabla("herramientas")
    for _ in range(_REINTENTOS_BORRAR):
        prompt = _tabla().get_item(Key={"pk": usuario, "sk": _PROMPT + id_},
                                   ConsistentRead=True).get("Item")
        if not prompt:
            return False
        operaciones = [{"Delete": {"TableName": tabla,
                                   "Key": {"pk": usuario, "sk": _PROMPT + id_},
                                   "ConditionExpression": "attribute_exists(pk)"}}]
        if prompt.get("clave"):
            operaciones.append({"Delete": {
                "TableName": tabla,
                "Key": {"pk": usuario, "sk": _CLAVE + prompt["clave"]},
                # solo si apunta a ESTE prompt (o ya no está)
                "ConditionExpression": "attribute_not_exists(pk) OR id = :id",
                "ExpressionAttributeValues": {":id": id_}}})
        fijados = _tabla().get_item(Key={"pk": usuario, "sk": _FIJADOS},
                                    ConsistentRead=True).get("Item")
        if fijados:
            viejos = json.loads(fijados.get("ids") or "[]")
            if id_ in viejos:
                operaciones.append({"Update": {
                    "TableName": tabla,
                    "Key": {"pk": usuario, "sk": _FIJADOS},
                    "UpdateExpression": "SET ids = :nuevo, actualizado = :ahora",
                    "ConditionExpression": "ids = :viejo",
                    "ExpressionAttributeValues": {
                        ":nuevo": _lista_json([i for i in viejos if i != id_]),
                        ":viejo": fijados["ids"],
                        ":ahora": base.texto_utc(base.ahora())}}})
        try:
            base.cliente().transact_write_items(TransactItems=operaciones)
            return True
        except ClientError as err:
            if not base.condicion_fallida(err):
                raise
            # otra pestaña lo borró o cambió los fijados en medio: se vuelve a leer
    raise RuntimeError("biblioteca: no se pudo borrar un «mío» (los fijados cambiaban sin parar)")


def biblioteca_ids_mios(usuario: str, ids: list[str]) -> set[str]:
    """Cuáles de estos ids son «míos» de ESTA persona (jamás los de otra)."""
    pedidos = {i for i in ids if isinstance(i, str) and _cabe(_PROMPT + i)}
    if not pedidos:
        return set()
    if len(pedidos) > 25:
        return {base.limpio(f)["id"] for f in _prompts(usuario)} & pedidos
    tabla = _tabla()
    return {i for i in pedidos
            if tabla.get_item(Key={"pk": usuario, "sk": _PROMPT + i}, ConsistentRead=True,
                              ProjectionExpression="pk").get("Item")}


def biblioteca_fijados(usuario: str) -> list[str]:
    """Los ids fijados, en el orden del top 3 (puede traer huérfanos: quien lee los cruza
    con lo que existe)."""
    item = _tabla().get_item(Key={"pk": usuario, "sk": _FIJADOS}, ConsistentRead=True).get("Item")
    return list(json.loads(item.get("ids") or "[]")) if item else []


def biblioteca_fijar(usuario: str, ids: list[str], antes: list[str] | None = None) -> bool:
    """REEMPLAZA la lista de fijados (el orden importa).

    Sin `antes`, escribe siempre (y devuelve True). Con `antes` —la lista tal como se guardó
    cuando quien escribe la leyó— solo escribe si NADIE la cambió desde entonces: compara y
    escribe en UNA escritura condicionada, y devuelve False si ya no coincide. Sin fila
    todavía, `antes` es la lista vacía."""
    item = {"pk": usuario, "sk": _FIJADOS, "ids": _lista_json(ids),
            "actualizado": base.texto_utc(base.ahora())}
    if antes is None:
        _tabla().put_item(Item=item)
        return True
    condicion = "ids = :antes"
    if not list(antes):
        condicion = "attribute_not_exists(pk) OR " + condicion
    try:
        _tabla().put_item(Item=item, ConditionExpression=condicion,
                          ExpressionAttributeValues={":antes": _lista_json(antes)})
    except ClientError as err:
        if base.condicion_fallida(err):
            return False
        raise
    return True


# ---------------------------------------------------------------------------
# la copia desde Aurora (M3, tools/aurora_a_dynamo.py)

def filas_de_copia(*, mios: list[dict] = (), fijados: list[dict] = ()) -> dict[str, list[dict]]:
    """Las filas de la tabla `herramientas` que dejan lo mismo que hay en Aurora: cada «mío» como
    `PROMPT#<id>` (con su candado `PROMPT_CLAVE#<clave>` si trae clave) y cada lista de fijados como
    `FIJADOS`, con `ids` escrito con `_lista_json` para que la comparación de `antes` cuadre. Las
    filas llegan como las da un SELECT (`etiquetas` e `ids` como texto JSON o ya como lista).
    Escribirlas con `put_item` es idempotente.

    Una llave que no cabe en DynamoDB (más de 1 KB) es un error: no se arma nada, para que la copia
    no deje un prompt a medias."""
    filas: list[dict] = []

    def lista(v) -> list:
        return list(json.loads(v) if isinstance(v, str) else (v or []))

    for f in mios:
        usuario, id_ = f["usuario"], f["id"]
        if not _cabe(_PROMPT + id_) or (f.get("clave") and not _cabe(_CLAVE + f["clave"])):
            raise ValueError(f"biblioteca: el prompt {id_!r} de {usuario!r} no cabe en una llave")
        item = {"pk": usuario, "sk": _PROMPT + id_, "id": id_, "titulo": f["titulo"],
                "para_que": f.get("para_que") or "", "prompt": f["prompt"],
                "categoria": f["categoria"], "etiquetas": lista(f.get("etiquetas")),
                "origen": f.get("origen") or "coi", "creado": base.texto_de(f["creado"])}
        if f.get("clave"):
            item["clave"] = f["clave"]
            filas.append({"pk": usuario, "sk": _CLAVE + f["clave"], "id": id_})
        filas.append(item)
    for f in fijados:
        item = {"pk": f["usuario"], "sk": _FIJADOS, "ids": _lista_json(lista(f.get("ids")))}
        if f.get("actualizado"):
            item["actualizado"] = base.texto_de(f["actualizado"])
        filas.append(item)
    return {"herramientas": filas}
