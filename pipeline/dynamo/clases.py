"""Guía de clases · S1 en DynamoDB: el catálogo de clases del Aula (server/clases_admin_api.py).

Las mismas 11 funciones que `pipeline/db.py` (sección «Guía de clases · S1»), con los mismos
argumentos, los mismos diccionarios de vuelta y las mismas excepciones (`db.ClaseNumeroRepetido`,
`db.ClaseIdRepetido`). `db.py` las despacha aquí con OS_BACKEND=dynamo.

LAS FILAS (tabla `clases`, llave `pk` + `sk`)

  pk = «cl-3f9a21bc»     sk = «CLASE»     la clase: las mismas columnas que la tabla de Aurora
                                          (sin `pk`/`sk` hacia afuera). Una columna en NULL no se
                                          guarda: «archivada_en IS NULL» es «no tiene archivada_en».
  pk = «NUMERO#5»        sk = «CANDADO»   el número 5 lo tiene una clase VIVA (`id`). Es el índice
                                          parcial `clases_vivas`: existe mientras su clase está viva.
  pk = «CLAVE#<clave>»   sk = «CANDADO»   la clave de idempotencia del «Crear» ya se usó (`id`). Es el
                                          índice `clases_clave`: no se borra nunca (tampoco al archivar).

Lo que en Aurora era UNA sentencia aquí es UNA escritura:

  - Cada cambio de estado (borrador → subiendo → subido, cancelar, medir) es un `update_item` con
    condición sobre el estado de antes (`estado = 'borrador'`, la misma `video_key`, los mismos bytes
    declarados, el token de la subida): el `UPDATE … WHERE … RETURNING` de db.py. Si la condición no
    se cumple no se toca nada y la función devuelve None (o False), igual que «0 filas».
  - Lo que mueve un número (crear, editar el número, archivar, restaurar) es una transacción que
    escribe la clase y sus filas candado juntas: o entran todas o ninguna. Dos pestañas que crean la
    «Clase 5» a la vez: una transacción gana y la otra se cancela por la condición del candado.

Diferencia con Aurora que se nota: en Postgres, una carrera contra el índice único (otra transacción
tomando el mismo número en el mismo instante) salía como ClaseNumeroRepetido; aquí sale como en el
caso sin carrera (None en editar y restaurar; ClaseNumeroRepetido en crear). El API responde
«numero_repetido» en los dos casos.

Las fechas se guardan con `base.texto_utc` (UTC, 6 decimales: ordenar el texto es ordenar el tiempo)
y salen como las daba db.py: «2026-10-19T20:00:00Z». `grabada_en` es el «AAAA-MM-DD» que validó el API.
"""
from __future__ import annotations

import json
import secrets
import time
from decimal import Decimal

from botocore.exceptions import ClientError

from pipeline import db
from pipeline.dynamo import base

SK_CLASE = "CLASE"
SK_CANDADO = "CANDADO"

# Las columnas que salen hacia el API: las de `_COLS_CLASE` de db.py, en su orden. No salen `clave`,
# `creado_por` ni `transcript_key` (la vista pública del API tampoco lleva `video_key`).
_COLUMNAS = ("id", "numero", "titulo", "resumen", "grabada_en", "origen", "video_key",
             "nombre_original", "liga", "bytes", "duracion_s", "estado", "error", "publicada",
             "indice_version", "indice_modelo", "trozos_n", "indexada_en", "creado", "actualizado",
             "archivada_en", "subida_token")
# Grabaciones (contrato v1, docs/AULA-GRABACIONES.md): la clase con `curso` es una lección del Aula y
# su `numero` es su lugar DENTRO del curso (el «orden» del catálogo). Estas columnas solo salen en
# esas clases: las de S1 siguen saliendo con las mismas columnas que en Aurora.
_COLUMNAS_GRABACION = ("curso", "leccion_id", "loom", "version", "sustituye", "post", "operacion",
                       "seccion", "aula")   # G4: la carpeta elegida del Aula y su página en Skool

_INTENTOS = 6     # transacciones que chocan con otra en curso (TransactionConflict): se reintentan


# ---------------------------------------------------------------------------
# utilidades

def _tabla():
    return base.tabla("clases")


def _ahora() -> str:
    return base.texto_utc(base.ahora())


def _clase(item: dict) -> dict:
    """Una fila de DynamoDB → el mismo dict que `db._clase` armaba de una fila de Aurora."""
    f = base.limpio(item)
    salida = {c: f.get(c) for c in _COLUMNAS}
    salida["numero"] = int(salida["numero"])
    salida["bytes"] = None if salida["bytes"] is None else int(salida["bytes"])
    salida["duracion_s"] = None if salida["duracion_s"] is None else float(salida["duracion_s"])
    salida["publicada"] = bool(salida["publicada"])
    salida["indice_version"] = int(salida["indice_version"] or 0)
    salida["trozos_n"] = None if salida["trozos_n"] is None else int(salida["trozos_n"])
    for campo in ("indexada_en", "creado", "actualizado", "archivada_en"):
        salida[campo] = db._creado_iso(salida[campo]) if salida.get(campo) else None
    if f.get("curso") or f.get("sustituye"):
        salida.update({c: f.get(c) for c in _COLUMNAS_GRABACION})
        if salida["version"] is not None:
            salida["version"] = int(salida["version"])
    return salida


def _leer(id_: str) -> dict | None:
    """La fila cruda de la clase (lectura consistente) o None."""
    r = _tabla().get_item(Key={"pk": id_, "sk": SK_CLASE}, ConsistentRead=True)
    return r.get("Item")


def _candado(pk: str) -> dict | None:
    r = _tabla().get_item(Key={"pk": pk, "sk": SK_CANDADO}, ConsistentRead=True)
    return r.get("Item")


def _llave_numero(numero, curso: str | None = None) -> str:
    """El candado del lugar: `NUMERO#n` entre las clases sin curso (S1) y `ORDEN#<curso>#n` dentro de
    un curso (una lección del Aula): dos cursos pueden tener cada uno su lección 3."""
    if curso:
        return f"ORDEN#{curso}#{int(numero)}"
    return f"NUMERO#{int(numero)}"


def _con_candado(fila: dict) -> bool:
    """Una clase que SUSTITUYE a otra no tiene lugar propio hasta el paso `cambio`: el lugar es de la
    vieja, que sigue en línea. Ni lo toma al nacer ni lo suelta al archivarse."""
    return not fila.get("sustituye")


def _llave_clave(clave: str) -> str:
    return f"CLAVE#{clave}"


def _valor(v):
    """Lo que DynamoDB acepta: los float van como Decimal (boto3 rechaza float), también dentro de
    los mapas y listas de Grabaciones (la operación, el costo)."""
    if isinstance(v, float):
        return Decimal(str(v))
    if isinstance(v, dict):
        return {k: _valor(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_valor(x) for x in v]
    if hasattr(v, "isoformat") and not isinstance(v, str):
        return v.isoformat()
    return v


def _validar_columnas(numero=None, origen=None) -> None:
    """Los CHECK de la tabla de Aurora (número 1..999, origen archivo|liga). El API ya valida; esto es
    la red, y como en Aurora sale como error de la base (el API lo convierte en 503)."""
    if numero is not None and not (isinstance(numero, int) and 1 <= numero <= 999):
        raise ValueError("clases: el número va de 1 a 999")
    if origen is not None and origen not in ("archivo", "liga"):
        raise ValueError("clases: el origen es «archivo» o «liga»")


def _conflicto(err: Exception) -> bool:
    """¿La transacción se canceló porque chocó con otra en curso? Eso se reintenta."""
    r = getattr(err, "response", None) or {}
    if r.get("Error", {}).get("Code") != "TransactionCanceledException":
        return False
    return any(x.get("Code") == "TransactionConflict" for x in r.get("CancellationReasons") or [])


def _razones(err: Exception) -> list[str]:
    """El código de cada operación de una transacción cancelada, en orden («None» = esa pasó)."""
    r = getattr(err, "response", None) or {}
    return [str(x.get("Code")) for x in r.get("CancellationReasons") or []]


def _esperar(intento: int) -> None:
    time.sleep(min(0.05 * (2 ** intento), 0.5))


class _Expresion:
    """Arma una UpdateExpression / ConditionExpression con TODOS los nombres con alias (`bytes`,
    `error`… pueden ser palabras reservadas de DynamoDB) y los valores numerados."""

    def __init__(self):
        self.nombres: dict[str, str] = {}
        self.valores: dict[str, object] = {}

    def n(self, atributo: str) -> str:
        alias = f"#{atributo}"
        self.nombres[alias] = atributo
        return alias

    def v(self, valor) -> str:
        alias = f":v{len(self.valores)}"
        self.valores[alias] = _valor(valor)
        return alias

    def actualizar(self, poner: dict, quitar=()) -> str:
        partes = []
        if poner:
            partes.append("SET " + ", ".join(f"{self.n(k)} = {self.v(val)}" for k, val in poner.items()))
        if quitar:
            partes.append("REMOVE " + ", ".join(self.n(k) for k in quitar))
        return " ".join(partes)

    def condicion(self, *, viva: bool | None = True, iguales: dict | None = None,
                  extra: tuple[str, ...] = ()) -> str:
        """`attribute_exists(pk)` (la clase existe), viva o archivada, y columnas iguales a un valor."""
        partes = [f"attribute_exists({self.n('pk')})"]
        if viva is True:
            partes.append(f"attribute_not_exists({self.n('archivada_en')})")
        elif viva is False:
            partes.append(f"attribute_exists({self.n('archivada_en')})")
        for k, val in (iguales or {}).items():
            partes.append(f"{self.n(k)} = {self.v(val)}")
        partes.extend(extra)
        return " AND ".join(partes)

    def kwargs(self) -> dict:
        args = {"ExpressionAttributeNames": self.nombres}
        if self.valores:
            args["ExpressionAttributeValues"] = self.valores
        return args


def _partir(cambios: dict) -> tuple[dict, list[str]]:
    """Lo que se pone y lo que se borra (un None borra la columna: «archivada_en IS NULL»)."""
    poner = {k: v for k, v in cambios.items() if v is not None}
    quitar = [k for k, v in cambios.items() if v is None]
    return poner, quitar


def _cambiar(id_: str, *, cambios: dict, viva: bool | None = True, iguales: dict | None = None,
             extra_cond=None) -> dict | None:
    """Un `UPDATE … WHERE … RETURNING`: aplica `cambios` (None = quitar la columna) solo si la clase
    existe, está viva (o archivada, o lo que sea con viva=None) y sus columnas valen lo de `iguales`.
    Devuelve la clase como queda, o None si la condición no se cumplió."""
    e = _Expresion()
    poner, quitar = _partir(dict(cambios, actualizado=_ahora()))
    actualizacion = e.actualizar(poner, quitar)
    extra = tuple(extra_cond(e)) if extra_cond else ()
    condicion = e.condicion(viva=viva, iguales=iguales, extra=extra)
    try:
        r = _tabla().update_item(Key={"pk": id_, "sk": SK_CLASE}, UpdateExpression=actualizacion,
                                 ConditionExpression=condicion, ReturnValues="ALL_NEW", **e.kwargs())
    except ClientError as err:
        if base.condicion_fallida(err):
            return None
        raise
    return _clase(r["Attributes"])


def _token(token: str | None):
    """`(:t IS NULL OR subida_token = :t)`: sin token no hay condición."""
    if token is None:
        return None
    return lambda e: (f"{e.n('subida_token')} = {e.v(token)}",)


def _serializar(item: dict) -> dict:
    """Los valores listos para `transact_write_items`. `base.cliente()` es el cliente del recurso
    (`resource.meta.client`), que ya convierte los tipos de Python a los de DynamoDB: aquí solo
    van los float a Decimal (y las fechas a texto), sin {"S": …} a mano."""
    return {k: _valor(v) for k, v in item.items()}


def _transaccion(operaciones: list[dict]) -> None:
    """`transact_write_items` (el cliente del recurso: valores de Python, ver `_serializar`)."""
    base.cliente().transact_write_items(TransactItems=operaciones)


def _op_update_clase(id_: str, *, cambios: dict, viva: bool | None, iguales: dict) -> dict:
    e = _Expresion()
    poner, quitar = _partir(cambios)
    actualizacion = e.actualizar(poner, quitar)
    condicion = e.condicion(viva=viva, iguales=iguales)
    args = e.kwargs()
    op = {"TableName": base.nombre_tabla("clases"),
          "Key": _serializar({"pk": id_, "sk": SK_CLASE}),
          "UpdateExpression": actualizacion, "ConditionExpression": condicion,
          "ExpressionAttributeNames": args["ExpressionAttributeNames"]}
    if "ExpressionAttributeValues" in args:
        op["ExpressionAttributeValues"] = _serializar(args["ExpressionAttributeValues"])
    return {"Update": op}


def _op_tomar_numero(numero, id_: str, curso: str | None = None) -> dict:
    """Pone el candado del número para `id_`. Pasa si nadie lo tiene, o si ya era de esta clase (un
    candado que quedó de una copia o de un error no bloquea a su propia clase)."""
    return {"Put": {"TableName": base.nombre_tabla("clases"),
                    "Item": _serializar({"pk": _llave_numero(numero, curso), "sk": SK_CANDADO,
                                         "id": id_}),
                    "ConditionExpression": "attribute_not_exists(pk) OR #id = :id",
                    "ExpressionAttributeNames": {"#id": "id"},
                    "ExpressionAttributeValues": _serializar({":id": id_})}}


def _op_soltar_numero(numero, id_: str, curso: str | None = None) -> dict:
    """Quita el candado del número, solo si es de esta clase (o si ya no estaba)."""
    return {"Delete": {"TableName": base.nombre_tabla("clases"),
                       "Key": _serializar({"pk": _llave_numero(numero, curso), "sk": SK_CANDADO}),
                       "ConditionExpression": "attribute_not_exists(pk) OR #id = :id",
                       "ExpressionAttributeNames": {"#id": "id"},
                       "ExpressionAttributeValues": _serializar({":id": id_})}}


def _numero_de_otra(numero, id_: str, curso: str | None = None) -> bool:
    c = _candado(_llave_numero(numero, curso))
    return c is not None and c.get("id") != id_


# ---------------------------------------------------------------------------
# lectura

def clases_listar(archivadas: bool = False) -> list[dict]:
    """Las clases vivas por número, o —con `archivadas`— las archivadas, la más reciente primero.
    Hasta LIMITE_CLASES filas. La tabla es chica (decenas de clases): se recorre entera."""
    from boto3.dynamodb.conditions import Attr
    filas = [base.limpio(i) for i in base.recorrer_todo(_tabla(), FilterExpression=Attr("sk").eq(SK_CLASE),
                                                        ConsistentRead=True)]
    if archivadas:
        filas = [f for f in filas if f.get("archivada_en")]
        filas.sort(key=lambda f: (f["numero"], f["id"]))
        filas.sort(key=lambda f: f["archivada_en"], reverse=True)     # estable: empata por número, id
    else:
        filas = [f for f in filas if not f.get("archivada_en")]
        filas.sort(key=lambda f: (f["numero"], f.get("creado") or "", f["id"]))
    return [_clase(f) for f in filas[:db.LIMITE_CLASES]]


def clases_obtener(id_: str) -> dict | None:
    """Una clase (viva o archivada) o None."""
    item = _leer(id_)
    return _clase(item) if item else None


# ---------------------------------------------------------------------------
# crear y editar

def clases_crear(*, id_: str, clave: str, numero: int, titulo: str, resumen: str | None,
                 grabada_en: str | None, origen: str, liga: str | None,
                 creado_por: str) -> tuple[dict, bool]:
    """La de S1 (misma firma que en db.py). Ver `_crear`."""
    return _crear(id_=id_, clave=clave, numero=numero, titulo=titulo, resumen=resumen,
                  grabada_en=grabada_en, origen=origen, liga=liga, creado_por=creado_por)


def leccion_crear(*, id_: str, clave: str, numero: int, titulo: str, resumen: str | None,
                  grabada_en: str | None, origen: str, liga: str | None, creado_por: str,
                  curso: str, leccion_id: str | None = None, sustituye: str | None = None,
                  extra: dict | None = None) -> tuple[dict, bool]:
    """Grabaciones: una lección del Aula (`curso` obligatorio). Solo DynamoDB. Ver `_crear`."""
    return _crear(id_=id_, clave=clave, numero=numero, titulo=titulo, resumen=resumen,
                  grabada_en=grabada_en, origen=origen, liga=liga, creado_por=creado_por,
                  curso=curso, leccion_id=leccion_id, sustituye=sustituye, extra=extra)


def _crear(*, id_: str, clave: str, numero: int, titulo: str, resumen: str | None,
           grabada_en: str | None, origen: str, liga: str | None,
           creado_por: str, curso: str | None = None, leccion_id: str | None = None,
           sustituye: str | None = None, extra: dict | None = None) -> tuple[dict, bool]:
    """Crea una clase en `borrador`. Devuelve (clase, creada). Una transacción: la clase (si el id no
    existe), el candado de la clave y el del número.
    - `clave` repetida (doble clic): devuelve la clase que ya existía con `creada=False`;
    - número de otra clase VIVA: ClaseNumeroRepetido;
    - el id al azar chocó: ClaseIdRepetido.
    Con `curso` es una lección del Aula: el número es su lugar en el curso (candado `ORDEN#`), y
    `leccion_id` (el prefijo en Pinecone) es el id de la clase si no viene otro. Con `sustituye` no
    toma lugar (ver `_con_candado`). `extra` son columnas de Grabaciones ya armadas (version, post…)."""
    numero = int(numero)
    _validar_columnas(numero=numero, origen=origen)
    ahora = _ahora()
    item = {"pk": id_, "sk": SK_CLASE, "id": id_, "clave": clave, "numero": numero, "titulo": titulo,
            "resumen": resumen, "grabada_en": grabada_en, "origen": origen, "liga": liga,
            "estado": "borrador", "publicada": False, "indice_version": 0, "creado_por": creado_por,
            "creado": ahora, "actualizado": ahora}
    if curso:
        item.update({"curso": curso, "leccion_id": leccion_id or id_, "version": 1,
                     "post": {"estado": "sin_redactar"}})
    if sustituye:
        item["sustituye"] = sustituye
    item.update(extra or {})
    item = {k: v for k, v in item.items() if v is not None}
    nueva = {"Put": {"TableName": base.nombre_tabla("clases"), "Item": _serializar(item),
                     "ConditionExpression": "attribute_not_exists(pk)"}}
    operaciones = [nueva]
    if clave is not None:
        operaciones.append({"Put": {
            "TableName": base.nombre_tabla("clases"),
            "Item": _serializar({"pk": _llave_clave(clave), "sk": SK_CANDADO, "id": id_}),
            "ConditionExpression": "attribute_not_exists(pk)"}})
    if _con_candado(item):
        operaciones.append({"Put": {
            "TableName": base.nombre_tabla("clases"),
            "Item": _serializar({"pk": _llave_numero(numero, curso), "sk": SK_CANDADO, "id": id_}),
            "ConditionExpression": "attribute_not_exists(pk)"}})

    for intento in range(_INTENTOS):
        try:
            _transaccion(operaciones)
            return _clase(item), True
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            conflicto = _conflicto(err)
        # el orden de db.py: primero la clave (el doble clic), luego el número, al final el id
        if clave is not None:
            previa = _candado(_llave_clave(clave))
            if previa is not None:
                existente = _leer(previa["id"])
                if existente is not None:
                    return _clase(existente), False
        if _con_candado(item) and _candado(_llave_numero(numero, curso)) is not None:
            raise db.ClaseNumeroRepetido()
        if not conflicto:
            raise db.ClaseIdRepetido()
        _esperar(intento)
    raise RuntimeError("clases: la transacción de crear chocó demasiadas veces")


_CAMPOS_EDITABLES = ("numero", "titulo", "resumen", "grabada_en", "liga")


def clases_editar(id_: str, cambios: dict) -> dict | None:
    """Cambia SOLO los campos que vienen en `cambios` (un None borra el campo). None = no existe, está
    archivada o —si cambia el número— lo tiene otra clase viva (quien llama lo distingue con
    `clases_obtener`)."""
    cambios = {k: cambios[k] for k in _CAMPOS_EDITABLES if k in cambios}
    for obligatorio in ("numero", "titulo"):          # NOT NULL en la tabla de Aurora
        if obligatorio in cambios and cambios[obligatorio] is None:
            raise ValueError(f"clases: «{obligatorio}» no puede quedar vacío")
    if "numero" in cambios:
        cambios["numero"] = int(cambios["numero"])
        _validar_columnas(numero=cambios["numero"])

    for intento in range(_INTENTOS):
        actual = _leer(id_)
        if actual is None or actual.get("archivada_en"):
            return None
        viejo = int(actual["numero"])
        nuevo = cambios.get("numero", viejo)
        curso = actual.get("curso")
        if nuevo == viejo or not _con_candado(actual):
            # sin mover el número: un update con la condición de que siga viva y con el mismo número
            fila = _cambiar(id_, cambios=cambios, iguales={"numero": viejo})
            if fila is not None:
                return fila
            continue          # la archivaron o le cambiaron el número en el medio: se vuelve a leer
        if _numero_de_otra(nuevo, id_, curso):
            return None
        operaciones = [
            _op_update_clase(id_, cambios=dict(cambios, actualizado=_ahora()), viva=True,
                             iguales={"numero": viejo}),
            _op_soltar_numero(viejo, id_, curso),
            _op_tomar_numero(nuevo, id_, curso),
        ]
        try:
            _transaccion(operaciones)
            return clases_obtener(id_)
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            razones = _razones(err)
            if len(razones) == 3 and razones[2] == "ConditionalCheckFailed":
                return None                       # otra clase viva tomó el número en el medio
            if _conflicto(err):
                _esperar(intento)
    raise RuntimeError("clases: editar chocó demasiadas veces")


# ---------------------------------------------------------------------------
# la subida del video: borrador → subiendo → subido

def clases_a_subiendo(id_: str, video_key: str, nombre_original: str | None,
                      bytes_declarados: int, token: str) -> dict | None:
    """borrador → subiendo, al darse la URL de subida. Solo una clase VIVA, de origen `archivo` y en
    `borrador`: de dos subidas a la vez gana una y la otra recibe None."""
    return _cambiar(id_, cambios={"estado": "subiendo", "video_key": video_key,
                                  "nombre_original": nombre_original, "bytes": int(bytes_declarados),
                                  "subida_token": token, "duracion_s": None, "error": None},
                    iguales={"origen": "archivo", "estado": "borrador"})


def clases_cancelar(id_: str, token: str | None = None) -> dict | None:
    """subiendo → borrador. Olvida la clave, los bytes declarados, el nombre y el token; NO toca S3.
    Con `token`, solo cancela si es el de la subida vigente; sin él, cancela cualquiera."""
    return _cambiar(id_, cambios={"estado": "borrador", "video_key": None, "nombre_original": None,
                                  "bytes": None, "subida_token": None, "duracion_s": None,
                                  "error": None},
                    iguales={"estado": "subiendo"}, extra_cond=_token(token))


def clases_confirmar(id_: str, video_key: str, bytes_declarados: int, bytes_reales: int,
                     nombre_original: str | None, token: str | None = None) -> dict | None:
    """subiendo → subido, tras el HEAD. Solo con la MISMA clave, los mismos bytes declarados y —si
    viene `token`— el de la subida vigente. `bytes` pasa a ser el real de S3 y el token se olvida."""
    cambios = {"estado": "subido", "bytes": int(bytes_reales), "subida_token": None, "error": None}
    if nombre_original is not None:                  # COALESCE(:n, nombre_original)
        cambios["nombre_original"] = nombre_original
    return _cambiar(id_, cambios=cambios,
                    iguales={"origen": "archivo", "estado": "subiendo", "video_key": video_key,
                             "bytes": int(bytes_declarados)},
                    extra_cond=_token(token))


def clases_medida(id_: str, video_key: str, duracion_s: float) -> dict | None:
    """Guarda la duración que midió ffprobe. Solo en `subido` y con la clave que se midió."""
    return _cambiar(id_, cambios={"duracion_s": float(duracion_s), "error": None},
                    iguales={"estado": "subido", "video_key": video_key})


def clases_medida_fallo(id_: str, video_key: str, texto: str) -> bool:
    """ffprobe no pudo: la clase sigue en `subido` con un aviso corto."""
    return _cambiar(id_, cambios={"error": texto},
                    iguales={"estado": "subido", "video_key": video_key}) is not None


# ---------------------------------------------------------------------------
# archivar y restaurar

def clases_archivar(id_: str) -> bool:
    """Borrado SUAVE: pone `archivada_en` y suelta el número (no cambia `estado`, no toca S3).
    Idempotente: archivar una archivada conserva su fecha. False si la clase no existe."""
    for intento in range(_INTENTOS):
        actual = _leer(id_)
        if actual is None:
            return False
        if actual.get("archivada_en"):
            if _cambiar(id_, cambios={}, viva=False) is not None:
                return True
            continue          # la restauraron en el medio: se vuelve a leer
        numero = int(actual["numero"])
        ahora = _ahora()
        operaciones = [_op_update_clase(id_, cambios={"archivada_en": ahora, "actualizado": ahora},
                                        viva=True, iguales={"numero": numero})]
        if _con_candado(actual):
            operaciones.append(_op_soltar_numero(numero, id_, actual.get("curso")))
        try:
            _transaccion(operaciones)
            return True
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            if _conflicto(err):
                _esperar(intento)
    raise RuntimeError("clases: archivar chocó demasiadas veces")


def clases_restaurar(id_: str) -> dict | None:
    """Quita `archivada_en` y vuelve a tomar su número; la clase vuelve con el estado que tenía. None
    si no existe, si no estaba archivada o si otra clase viva ya tomó su número (quien llama lo
    distingue)."""
    for intento in range(_INTENTOS):
        actual = _leer(id_)
        if actual is None or not actual.get("archivada_en"):
            return None
        numero = int(actual["numero"])
        curso = actual.get("curso")
        if _con_candado(actual) and _numero_de_otra(numero, id_, curso):
            return None
        operaciones = [_op_update_clase(id_, cambios={"archivada_en": None, "actualizado": _ahora()},
                                        viva=False, iguales={"numero": numero})]
        if _con_candado(actual):
            operaciones.append(_op_tomar_numero(numero, id_, curso))
        try:
            _transaccion(operaciones)
            return clases_obtener(id_)
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            razones = _razones(err)
            if len(razones) == 2 and razones[1] == "ConditionalCheckFailed":
                return None                       # otra clase viva tomó el número en el medio
            if _conflicto(err):
                _esperar(intento)
    raise RuntimeError("clases: restaurar chocó demasiadas veces")


# ---------------------------------------------------------------------------
# la copia desde Aurora (M3, tools/aurora_a_dynamo.py)

# Todas las columnas de la tabla `clases` de Aurora, también las que no salen hacia el API.
_COLUMNAS_AURORA = ("id", "clave", "numero", "titulo", "resumen", "grabada_en", "origen",
                    "video_key", "nombre_original", "liga", "bytes", "duracion_s", "estado",
                    "error", "publicada", "transcript_key", "indice_version", "indice_modelo",
                    "trozos_n", "indexada_en", "creado_por", "creado", "actualizado",
                    "archivada_en", "subida_token")
_FECHAS = ("indexada_en", "creado", "actualizado", "archivada_en")
_ENTEROS = ("numero", "bytes", "indice_version", "trozos_n")
PK_CONFIG = "CONFIG#"
SK_CONFIG = "CONFIG"


def filas_de_copia(*, clases: list[dict] = (), config: list[dict] = ()) -> dict[str, list[dict]]:
    """Las filas de la tabla `clases` de DynamoDB que dejan lo mismo que hay en Aurora: cada clase
    (`CLASE`, sin las columnas en NULL), el candado `NUMERO#n` de cada clase VIVA, el `CLAVE#` de cada
    clave (también de las archivadas: no se libera nunca) y cada fila de `clases_config` como
    `CONFIG#<clave>`. Las filas llegan como las da un SELECT (fechas en cualquier formato que lea
    `base.texto_de`). Escribirlas con `put_item` es idempotente.

    Dos clases vivas con el mismo número no pueden existir en Aurora (índice `clases_vivas`); si
    aparecen, es un error y no se arma nada."""
    filas: list[dict] = []
    numeros: dict[int, str] = {}
    for f in clases:
        item = {"pk": f["id"], "sk": SK_CLASE}
        for columna in _COLUMNAS_AURORA:
            v = f.get(columna)
            if v is None:
                continue
            if columna in _FECHAS:
                v = base.texto_de(v)
            elif columna == "grabada_en":
                v = str(v)[:10]
            elif columna in _ENTEROS:
                v = int(v)
            elif columna == "duracion_s":
                v = Decimal(str(float(v)))
            elif columna == "publicada":
                v = v if isinstance(v, bool) else str(v).lower() in ("true", "t", "1")
            item[columna] = v
        filas.append(item)
        if f.get("clave") is not None:
            filas.append({"pk": _llave_clave(f["clave"]), "sk": SK_CANDADO, "id": f["id"]})
        if not f.get("archivada_en"):
            numero = int(f["numero"])
            if numero in numeros:
                raise ValueError(f"clases: {numeros[numero]} y {f['id']} están vivas con el "
                                 f"número {numero}")
            numeros[numero] = f["id"]
            filas.append({"pk": _llave_numero(numero), "sk": SK_CANDADO, "id": f["id"]})
    for f in config:
        item = {"pk": PK_CONFIG + f["clave"], "sk": SK_CONFIG, "clave": f["clave"],
                "valor": f["valor"]}
        if f.get("actualizado"):
            item["actualizado"] = base.texto_de(f["actualizado"])
        filas.append(item)
    return {"clases": filas}


# ---------------------------------------------------------------------------
# Grabaciones (contrato v1, docs/AULA-GRABACIONES.md). Solo DynamoDB: Aurora se va y no tiene gemelo.

PK_FAMILIAS = PK_CONFIG + "familias"
SK_HISTORIAL = "OP#"
LIMITE_HISTORIAL = 50


def familias_leer() -> list[dict]:
    """La lista de `familias` del catálogo del Aula (la misma forma que en catalogo.json), o []."""
    r = _tabla().get_item(Key={"pk": PK_FAMILIAS, "sk": SK_CONFIG}, ConsistentRead=True)
    item = r.get("Item")
    if not item:
        return []
    try:
        return json.loads(item["valor"])
    except (KeyError, TypeError, ValueError):
        return []


def familias_guardar(familias: list[dict]) -> None:
    """Escribe la lista entera (la valida `grabaciones.validar_familias` antes)."""
    _tabla().put_item(Item={"pk": PK_FAMILIAS, "sk": SK_CONFIG, "clave": "familias",
                            "valor": json.dumps(familias, ensure_ascii=False),
                            "actualizado": _ahora()})


def familias_cambiar(cambio, *, intentos: int = 5) -> list[dict]:
    """Leer-cambiar-escribir la lista de familias sin pisar a otro admin.

    `cambio(actuales)` devuelve la lista nueva, o None si no hay nada que escribir (y puede lanzar
    sus propios errores, que salen tal cual). La escritura exige que `valor` siga siendo el que se
    leyó (o que el registro siga sin existir); si otro escribió en medio, se vuelve a leer."""
    for intento in range(intentos):
        r = _tabla().get_item(Key={"pk": PK_FAMILIAS, "sk": SK_CONFIG}, ConsistentRead=True)
        antes = (r.get("Item") or {}).get("valor")
        try:
            actuales = json.loads(antes) if antes else []
        except (TypeError, ValueError):
            actuales = []
        nuevas = cambio(actuales)
        if nuevas is None:
            return actuales
        if antes is None:
            condicion = {"ConditionExpression": "attribute_not_exists(pk)"}
        else:
            condicion = {"ConditionExpression": "#v = :antes", "ExpressionAttributeNames": {"#v": "valor"},
                         "ExpressionAttributeValues": {":antes": antes}}
        try:
            _tabla().put_item(Item={"pk": PK_FAMILIAS, "sk": SK_CONFIG, "clave": "familias",
                                    "valor": json.dumps(nuevas, ensure_ascii=False),
                                    "actualizado": _ahora()}, **condicion)
            return nuevas
        except ClientError as err:
            if not base.condicion_fallida(err):
                raise
            _esperar(intento)
    raise RuntimeError("clases: las familias chocaron demasiadas veces")


def _estado_en(*estados: str):
    """`estado IN (…)` como condición extra de `_cambiar`."""
    def cond(e):
        return (f"{e.n('estado')} IN ({', '.join(e.v(x) for x in estados)})",)
    return cond


def clases_a_procesando(id_: str, operacion: dict, desde: tuple[str, ...] = ("subido", "error")
                        ) -> dict | None:
    """subido | error → procesando, con la operación nueva (o la de antes, para reintentar). Solo una
    clase VIVA de archivo, con su video y su duración medida: de dos clics gana uno."""
    def cond(e):
        return (*_estado_en(*desde)(e), f"attribute_exists({e.n('video_key')})",
                f"attribute_exists({e.n('duracion_s')})")
    return _cambiar(id_, cambios={"estado": "procesando", "operacion": operacion, "error": None},
                    iguales={"origen": "archivo"}, extra_cond=cond)


def clases_post(id_: str, post: dict, desde: str) -> dict | None:
    """Cambia el post entero solo si su estado de ahora es `desde` (aprobar u omitir una vez)."""
    def cond(e):
        return (f"{e.n('post')}.{e.n('estado')} = {e.v(desde)}",)
    return _cambiar(id_, cambios={"post": post}, extra_cond=cond)


def clases_retirar(id_: str, operacion: dict) -> dict | None:
    """Retira una clase PUBLICADA: deja de servirse al momento (`publicada` falso y archivada) y queda
    la operación de retiro para el worker (RAG, post y Loom). Suelta su lugar en el curso. None si no
    existe, no está viva o no está publicada (quien llama lo distingue)."""
    for intento in range(_INTENTOS):
        actual = _leer(id_)
        if actual is None or actual.get("archivada_en") or not actual.get("publicada"):
            return None
        numero = int(actual["numero"])
        ahora = _ahora()
        cambios = {"archivada_en": ahora, "actualizado": ahora, "publicada": False,
                   "operacion": operacion}
        operaciones = [_op_update_clase(id_, cambios=cambios, viva=True,
                                        iguales={"numero": numero, "publicada": True})]
        if _con_candado(actual):
            operaciones.append(_op_soltar_numero(numero, id_, actual.get("curso")))
        try:
            _transaccion(operaciones)
            return clases_obtener(id_)
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            if not _conflicto(err):
                continue          # la condición falló: se vuelve a leer para decidir
            _esperar(intento)
    raise RuntimeError("clases: retirar chocó demasiadas veces")


def por_clave(clave: str) -> dict | None:
    """La clase que se creó con esta clave de idempotencia (viva o archivada), o None."""
    c = _candado(_llave_clave(clave))
    if c is None:
        return None
    item = _leer(c["id"])
    return _clase(item) if item else None


def sustituta_de(id_: str) -> dict | None:
    """La clase VIVA que está sustituyendo a `id_` (una a la vez), o None."""
    from boto3.dynamodb.conditions import Attr
    filas = base.recorrer_todo(_tabla(), FilterExpression=Attr("sk").eq(SK_CLASE)
                               & Attr("sustituye").eq(id_) & Attr("archivada_en").not_exists(),
                               ConsistentRead=True)
    return _clase(filas[0]) if filas else None


def historial_anotar(id_: str, entrada: dict) -> None:
    """Una línea del historial de la clase: quién (id del admin), qué y cuándo. Nada de correos ni de
    texto de nadie: el correo se pone al mostrarla."""
    ahora = _ahora()
    _tabla().put_item(Item=_serializar({"pk": id_, "sk": f"{SK_HISTORIAL}{ahora}#{secrets.token_hex(3)}",
                                        "en": ahora, **entrada}))


def historial(id_: str) -> list[dict]:
    """El historial de la clase, lo más nuevo primero (hasta LIMITE_HISTORIAL)."""
    from boto3.dynamodb.conditions import Key
    r = _tabla().query(KeyConditionExpression=Key("pk").eq(id_) & Key("sk").begins_with(SK_HISTORIAL),
                       ScanIndexForward=False, Limit=LIMITE_HISTORIAL, ConsistentRead=True)
    salida = []
    for item in r.get("Items", []):
        f = base.limpio(item)
        f.pop("pk", None)
        f.pop("sk", None)
        f["en"] = db._creado_iso(f["en"]) if f.get("en") else None
        salida.append(f)
    return salida


# ---------------------------------------------------------------------------
# G2: el catálogo del Aula vive en esta tabla (C-D1). Lo lee «Pregúntale a la clase» y lo llena una
# vez `tools/aula_a_tabla.py` desde catalogo.json + loom.json.

def lecciones_del_aula() -> list[dict]:
    """Las filas de TODAS las lecciones del Aula (con `curso`), vivas y archivadas, tal como están en
    la tabla (sin Decimal). No salen hacia el API: aquí van también `archivo`, `modulo`… del import."""
    from boto3.dynamodb.conditions import Attr
    filas = base.recorrer_todo(_tabla(), FilterExpression=Attr("sk").eq(SK_CLASE)
                               & Attr("curso").exists(), ConsistentRead=True)
    return [base.limpio(f) for f in filas]


def leccion_ligar(id_: str, *, liga: str, loom: dict | None, aula: dict | None = None) -> dict | None:
    """Cambia la liga (y el registro de Loom y, si viene, el de su página del Aula de Skool) de una
    lección VIVA importada del catálogo. Un registro que no viene (None) no se toca. None si no existe
    o ya no está viva."""
    cambios: dict = {"liga": liga}
    if loom is not None:
        cambios["loom"] = loom
    if aula is not None:
        cambios["aula"] = aula
    return _cambiar(id_, cambios=cambios)


# ---------------------------------------------------------------------------
# G3: el worker de Grabaciones (pipeline/aula_grabaciones.py). Avanza la operación de UNA clase con
# escrituras condicionadas a la operación que leyó (`operacion.actualizada`): si el admin o otro
# worker la cambiaron en medio, la escritura no entra y el worker se detiene sin pisar nada.
# `trabajo` es lo interno del worker (el id de AssemblyAI, lo que ya se guardó en S3): no sale hacia
# el API ni hacia la web.

def grabacion_leer(id_: str) -> tuple[dict, dict] | None:
    """(la clase como la ve el API, su `trabajo`), viva o archivada (retirar trabaja sobre una
    archivada), o None si no existe."""
    item = _leer(id_)
    if item is None:
        return None
    limpio = base.limpio(item)
    return _clase(item), dict(limpio.get("trabajo") or {})


def grabacion_guardar(id_: str, *, antes: str, operacion: dict, trabajo: dict | None = None,
                      cambios: dict | None = None) -> dict | None:
    """Guarda la operación (y `trabajo` si viene, y lo que el paso cambió en la clase) solo si la
    operación guardada sigue siendo la que se leyó (`operacion.actualizada == antes`). Devuelve la
    clase como queda o None si alguien la cambió en medio."""
    def cond(e):
        return (f"{e.n('operacion')}.{e.n('actualizada')} = {e.v(antes)}",)
    todo = {**(cambios or {}), "operacion": operacion}
    if trabajo is not None:
        todo["trabajo"] = trabajo
    return _cambiar(id_, cambios=todo, viva=None, extra_cond=cond)


def grabacion_loom(id_: str, loom: dict) -> dict | None:
    """Sustituir, paso `retirar_loom`: anota en la clase VIEJA (archivada) que su video de Loom
    quedó privado (y dónde). No toca su operación ni su estado."""
    return _cambiar(id_, cambios={"loom": loom}, viva=None)


def grabacion_post(id_: str, post: dict) -> dict | None:
    """Sustituir, paso `borrar_post`: anota en la clase VIEJA (archivada) que su post se borró."""
    return _cambiar(id_, cambios={"post": post}, viva=None)


def grabacion_ocultar(id_: str) -> dict | None:
    """Sustituir, paso `cambio` (1 de 2): la clase VIEJA deja de servirse (`publicada` falso). Es
    idempotente: ya oculta, la devuelve igual."""
    return _cambiar(id_, cambios={"publicada": False})


def grabacion_cambio(nueva_id: str, vieja_id: str, *, cambios_nueva: dict) -> dict:
    """Sustituir, paso `cambio` (2 de 2), en UNA transacción: la vieja se archiva, el lugar del curso
    pasa a la nueva (el mismo candado, de una clase a la otra) y la nueva queda en línea con
    `cambios_nueva` (estado, liga, loom…), ya sin `sustituye`. Si ya se había hecho, no hace nada.
    Devuelve la nueva como queda."""
    for intento in range(_INTENTOS):
        nueva, vieja = _leer(nueva_id), _leer(vieja_id)
        if nueva is None:
            raise RuntimeError("clases: la clase nueva ya no existe")
        if not nueva.get("sustituye"):
            return _clase(nueva)                         # ya se hizo (un reintento del worker)
        if nueva.get("sustituye") != vieja_id or nueva.get("archivada_en"):
            raise RuntimeError("clases: la clase nueva ya no sustituye a esa")
        ahora = _ahora()
        numero, curso = int(nueva["numero"]), nueva.get("curso")
        operaciones = [_op_update_clase(nueva_id, viva=True, iguales={"sustituye": vieja_id},
                                        cambios={**cambios_nueva, "sustituye": None,
                                                 "publicada": True, "actualizado": ahora})]
        if vieja is not None and not vieja.get("archivada_en"):
            operaciones.append(_op_update_clase(vieja_id, viva=True, iguales={},
                                                cambios={"archivada_en": ahora, "publicada": False,
                                                         "actualizado": ahora}))
        operaciones.append({"Put": {
            "TableName": base.nombre_tabla("clases"),
            "Item": _serializar({"pk": _llave_numero(numero, curso), "sk": SK_CANDADO,
                                 "id": nueva_id}),
            "ConditionExpression": "attribute_not_exists(pk) OR #id IN (:vieja, :nueva)",
            "ExpressionAttributeNames": {"#id": "id"},
            "ExpressionAttributeValues": _serializar({":vieja": vieja_id, ":nueva": nueva_id})}})
        try:
            _transaccion(operaciones)
            return clases_obtener(nueva_id)
        except ClientError as err:
            if (getattr(err, "response", None) or {}).get("Error", {}).get("Code") \
                    != "TransactionCanceledException":
                raise
            if not _conflicto(err):
                raise RuntimeError("clases: el cambio no se pudo hacer (el lugar es de otra clase "
                                   "o alguna de las dos cambió)") from None
            _esperar(intento)
    raise RuntimeError("clases: el cambio chocó demasiadas veces")
