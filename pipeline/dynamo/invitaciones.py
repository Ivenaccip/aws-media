"""El invitador (Fase 2) en DynamoDB: las 18 funciones `invitaciones_*` de `pipeline/db.py`.

Mismos nombres, argumentos, formas de retorno y fechas (texto UTC de `base.texto_utc`).
Quien llama (worker/invitador.py, server/acceso.py, tools/invitaciones.py, tools/usuarios.py)
no se entera de dónde vive el estado.

LLAVES (pk / sk de cada fila)

  miembros   pk=<correo en minúsculas>  sk="MIEMBRO"
             La fila de la persona. Esta sección escribe solo lo del export de Skool
             (nombre, plan, categoria, precio, ingreso, visto_en, creado) y `estado`; lo que
             pongan otras secciones en la misma fila (sub, avance…) no se toca, porque todo va
             con `update_item` de campos sueltos, nunca con `put_item` de la fila entera.
             «Está en un export» = tiene `visto_en`.

  actividad  pk=<correo>  sk="<creado>#INVITACION#<id, 10 cifras>"   tipo="INVITACION"
             Un envío (lo que era una fila de `invitaciones_envios`): id, correo, paso,
             origen, resultado, detalle, creado. `<creado>` es el texto UTC, así que dentro de
             la persona quedan por fecha, y `tipo` los mete al índice `por_tipo`
             (tipo, sk): de ahí salen «todas las invitaciones» y «las de desde el corte».
             El id va en la sk porque dos envíos pueden caer en el mismo instante.

             Candados, en la misma partición de la persona y SIN `tipo` (no entran al índice).
             Cada uno guarda `envio` = el id que lo tiene:
               sk="BOT#<paso>"           un envío vivo del bot por paso (era el índice único
                                         parcial `invitaciones_envios_bot_paso`)
               sk="PAGINA#<AAAA-MM-DD>"  un envío vivo de la página por día UTC
                                         (`invitaciones_envios_pagina_dia`)
               sk="HISTORIAL#0" o "HISTORIAL#<paso>#<huella del detalle>"
                                         el backfill una sola vez (el NOT EXISTS de Postgres)
             El de bot y el de página se sueltan cuando el envío deja de estar vivo
             (`invitaciones_marcar` a «fallo:…»), igual que el índice parcial dejaba de
             verlo. El de historial no se suelta nunca.

  sistema    pk="CONTADOR"  sk="invitaciones_envios" | "invitaciones_interruptor"   n
               Los ids (el IDENTITY de Postgres): `ADD n 1` atómico. Un id que se pide y
               no se usa (la transacción no entró) se pierde, como en una secuencia.
             pk="ENVIO"  sk="<id, 10 cifras>"   correo, sk_envio
               El puntero del id a su fila: `invitaciones_marcar(id_)` no sabe el correo.
             pk="CUPO"  sk="<AAAA-MM-DD del corte>"   n
               Cuántos envíos VIVOS hay en ese día de cupo (el día empieza en el corte de
               las 09:00 UTC, `pipeline/invitaciones.corte_del_dia`). Toda escritura que
               crea un envío vivo o lo cambia de vivo a no vivo (o al revés) mueve el
               contador EN LA MISMA TRANSACCIÓN, así que siempre coincide con las filas.
               El reclamo del bot y el de la página llevan la condición `n < tope`: el
               cupo ya no se pasa ni en un empate (en Postgres sí, por una o dos).
             pk="CARGA"  sk="<visto_en>"   filas
               Cada carga COMPLETA del export. Vigente = `visto_en >= ` la sk mayor.
             pk="INTERRUPTOR#invitaciones"  sk="<id, 10 cifras>"   modo, tope, cada_dias, nota, creado
               El historial del interruptor; la vigente es la última (id mayor).
             pk="IP#<hash>"  sk="<corte>"   n, caduca
               El límite por IP de /acceso: un contador por IP y por corte con `ADD`
               condicionado (`n < tope`), atómico. `caduca` (TTL) = el corte siguiente:
               DynamoDB la borra sola, así que limpiar ya no tiene nada que hacer.

TRANSACCIONES. Crear un envío es UNA `transact_write_items`: la fila, su puntero, su candado
(si lleva) y su contador del día (si queda vivo). Si una condición falla, no entra nada.
botocore pone solo el `ClientRequestToken`, así que un reintento por red no la duplica.

LO QUE CAMBIA RESPECTO A POSTGRES (a propósito o porque DynamoDB no lo hace igual):

  - El cupo se cuenta por DÍA de cupo, no «desde `corte`»: los que llaman siempre pasan
    `corte_del_dia(ahora)`. `invitaciones_gastado_desde` con un corte que no es un corte de
    verdad (no son las 09:00:00 UTC) cuenta las filas por el índice, como Postgres.
  - El cupo y el límite por IP son atómicos (antes se colaban uno o dos en un empate).
  - «A esa persona le salió otro correo desde `desde`» (contacto_reciente) se lee antes de
    la transacción: dos reclamos simultáneos para la MISMA persona no se ven, igual que en
    Postgres. A la página la cubre su candado del día; al bot, el de su paso.
  - Las fechas salen siempre con 6 decimales (Postgres recortaba los ceros).
  - El correo del miembro se guarda en minúsculas (Postgres guardaba el del export tal cual
    y buscaba en minúsculas).
  - `lote` de `invitaciones_guardar_miembros` se acepta por la firma, pero cada miembro es
    un `update_item` (no hay «update» en lote en DynamoDB).

LA COPIA DESDE AURORA (M3) tiene que dejar las mismas filas: `filas_de_copia()` las arma
(envíos con sus candados, punteros y contadores; miembros; cargas; interruptor).
"""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime, timedelta

from pipeline import invitaciones as inv
from pipeline.dynamo import base

TIPO = "INVITACION"
SK_MIEMBRO = "MIEMBRO"
VIVOS = ("enviando", "enviado")
MODOS = ("apagado", "ensayo", "activo")
ESTADOS = ("ok", "revisar", "excluido")
ORIGENES = ("bot", "manual", "historial", "pagina")

PK_CONTADOR = "CONTADOR"
CONTADOR_ENVIOS = "invitaciones_envios"
CONTADOR_INTERRUPTOR = "invitaciones_interruptor"
PK_ENVIO = "ENVIO"
PK_CUPO = "CUPO"
PK_CARGA = "CARGA"
PK_INTERRUPTOR = "INTERRUPTOR#invitaciones"

# reintentos de una escritura que perdió contra otra (marcar un envío que cambió mientras)
_REINTENTOS = 5


# ---------------------------------------------------------------------------
# formatos y llaves

def _correo(correo: str) -> str:
    return correo.strip().lower()           # = db.correo_normal


def _instante(valor) -> datetime:
    """Lo que pasan los que llaman (ISO con zona, texto de Postgres o datetime) → UTC."""
    d = inv.fecha(valor)
    if d is None:
        raise ValueError(f"fecha no válida: {valor!r}")
    return d


def _texto(valor) -> str:
    return base.texto_utc(_instante(valor))


def _num(id_: int) -> str:
    return f"{int(id_):010d}"


def _sk_envio(creado: str, id_: int) -> str:
    return f"{creado}#{TIPO}#{_num(id_)}"


def _dia_cupo(instante: datetime) -> str:
    """El día de cupo al que pertenece un instante: la fecha de su corte de las 09:00 UTC."""
    return inv.corte_del_dia(instante).date().isoformat()


def _huella(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:24]


def _candado_vivo(origen: str, paso: int, creado: str) -> str | None:
    """El candado que toma un envío VIVO: uno por paso del bot, uno por día de la página."""
    if origen == "bot":
        return f"BOT#{int(paso)}"
    if origen == "pagina":
        return f"PAGINA#{creado[:10]}"
    return None


def _candado_historial(paso: int, detalle: str | None) -> str | None:
    """El paso 0 una vez por correo; los reenvíos, una vez por archivo (`detalle`). Sin
    detalle Postgres no encontraba repetido (`detalle = NULL` no es verdad) y escribía."""
    if int(paso) == 0:
        return "HISTORIAL#0"
    return None if detalle is None else f"HISTORIAL#{int(paso)}#{_huella(detalle)}"


def _item_envio(id_: int, correo: str, paso: int, origen: str, resultado: str,
                detalle: str | None, creado: str) -> dict:
    item = {"pk": correo, "sk": _sk_envio(creado, id_), "tipo": TIPO, "id": int(id_),
            "correo": correo, "paso": int(paso), "origen": origen, "resultado": resultado,
            "creado": creado}
    if detalle is not None:
        item["detalle"] = detalle
    return item


def _envio(item: dict, *, con_detalle: bool = True) -> dict:
    f = base.limpio(item)
    fila = {"id": f["id"], "correo": f["correo"], "paso": f["paso"], "origen": f["origen"],
            "resultado": f["resultado"]}
    if con_detalle:
        fila["detalle"] = f.get("detalle")
    fila["creado"] = f["creado"]
    return fila


_CAMPOS_MIEMBRO = ("nombre", "plan", "categoria", "precio", "ingreso")


def _miembro(item: dict) -> dict:
    f = base.limpio(item)
    return {"correo": f.get("correo") or f["pk"], "nombre": f.get("nombre"),
            "plan": f.get("plan"), "categoria": f.get("categoria"), "precio": f.get("precio"),
            "ingreso": f.get("ingreso"), "estado": f.get("estado"),
            "visto_en": f.get("visto_en")}


# ---------------------------------------------------------------------------
# DynamoDB de bajo nivel: transacciones y contadores

def _op(clase: str, tabla: str, **kw) -> dict:
    """Una operación de `transact_write_items` («Put», «Update», «Delete», «ConditionCheck»).
    Los valores van en Python, no en el formato {"S": …}: `base.cliente()` es el cliente del
    recurso, que los convierte solo (igual que `Table`)."""
    op = {"TableName": base.nombre_tabla(tabla)}
    op.update({k: v for k, v in kw.items() if v is not None})
    return {clase: op}


def _transaccion(ops: list[dict]) -> bool:
    """True si entró; False si alguna condición no se cumplió (y entonces no entró nada)."""
    try:
        base.cliente().transact_write_items(TransactItems=ops)
    except Exception as err:  # noqa: BLE001 — botocore se importa perezoso
        if base.condicion_fallida(err):
            return False
        raise
    return True


def _siguiente(contador: str) -> int:
    r = base.tabla("sistema").update_item(
        Key={"pk": PK_CONTADOR, "sk": contador}, UpdateExpression="ADD n :uno",
        ExpressionAttributeValues={":uno": 1}, ReturnValues="UPDATED_NEW")
    return int(r["Attributes"]["n"])


def _op_cupo(instante: datetime, delta: int, tope: int | None = None) -> dict:
    """Suma `delta` al contador del día de cupo de `instante`. Con `tope`, solo si el
    contador está por debajo (sin fila = 0)."""
    valores = {":d": int(delta)}
    condicion = None
    if tope is not None:
        condicion = "attribute_not_exists(n) OR n < :tope"
        valores[":tope"] = int(tope)
    return _op("Update", "sistema", Key={"pk": PK_CUPO, "sk": _dia_cupo(instante)},
               UpdateExpression="ADD n :d", ConditionExpression=condicion,
               ExpressionAttributeValues=valores)


def _vivas_del_dia(instante: datetime) -> int:
    item = base.tabla("sistema").get_item(
        Key={"pk": PK_CUPO, "sk": _dia_cupo(instante)}, ConsistentRead=True).get("Item")
    return max(0, int((item or {}).get("n", 0)))


def _invitaciones_de(correo: str) -> list[dict]:
    """Los envíos de una persona, de cualquier resultado (lectura fuerte: por su llave)."""
    from boto3.dynamodb.conditions import Attr, Key
    return base.consultar_todo(
        base.tabla("actividad"), KeyConditionExpression=Key("pk").eq(correo),
        FilterExpression=Attr("tipo").eq(TIPO), ConsistentRead=True)


def _insertar(correo: str, paso: int, origen: str, resultado: str, detalle: str | None = None,
              *, creado: datetime | None = None, tope: int | None = None,
              candado_extra: str | None = None) -> int | None:
    """Crea un envío con todo lo que lo acompaña en UNA transacción. → su id, o None si una
    condición no se cumplió: un candado ya tomado o, con `tope`, el cupo del día lleno."""
    paso = int(paso)
    if not 0 <= paso <= 3:
        raise ValueError(f"paso {paso} fuera de 0..3")
    if origen not in ORIGENES:
        raise ValueError(f"origen desconocido: {origen!r}")
    instante = creado or base.ahora()
    texto = base.texto_utc(instante)
    id_ = _siguiente(CONTADOR_ENVIOS)
    item = _item_envio(id_, correo, paso, origen, resultado, detalle, texto)
    ops = [_op("Put", "actividad", Item=item, ConditionExpression="attribute_not_exists(pk)"),
           _op("Put", "sistema", Item={"pk": PK_ENVIO, "sk": _num(id_), "correo": correo,
                                       "sk_envio": item["sk"]})]
    vivo = resultado in VIVOS
    candados = [candado_extra, _candado_vivo(origen, paso, texto) if vivo else None]
    for sk in filter(None, candados):
        ops.append(_op("Put", "actividad",
                       Item={"pk": correo, "sk": sk, "envio": id_, "creado": texto},
                       ConditionExpression="attribute_not_exists(pk)"))
    if vivo:
        ops.append(_op_cupo(instante, +1, tope))
    return id_ if _transaccion(ops) else None


# ---------------------------------------------------------------------------
# el interruptor

def invitaciones_interruptor() -> dict | None:
    """La fila vigente (la última), o None si nunca se puso: APAGADO."""
    from boto3.dynamodb.conditions import Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(PK_INTERRUPTOR),
                                    ScanIndexForward=False, Limit=1, ConsistentRead=True)
    if not r.get("Items"):
        return None
    f = base.limpio(r["Items"][0])
    return {"modo": f["modo"], "tope": f["tope"], "cada_dias": f.get("cada_dias", 1),
            "nota": f.get("nota"), "creado": f["creado"]}


def invitaciones_ajustar(modo: str, *, tope: int | None = None, cada_dias: int | None = None,
                         nota: str | None = None) -> dict:
    """Agrega una fila: el tope y la frecuencia que no se pasan se heredan de la
    vigente (40 y a diario sin fila previa). Más de 50 no es un tope: es el límite
    de Cognito, y pasarlo crea usuarios que no reciben su clave."""
    if modo not in MODOS:
        raise ValueError(f"modo desconocido: {modo!r}")
    vigente = invitaciones_interruptor() or {"tope": 40, "cada_dias": 1}
    tope = int(vigente["tope"] if tope is None else tope)
    if not 0 <= tope <= 50:
        raise ValueError(f"tope {tope} fuera de 0..50 (Cognito manda 50 al día por cuenta)")
    cada_dias = int((vigente.get("cada_dias") or 1) if cada_dias is None else cada_dias)
    if not 1 <= cada_dias <= 14:
        raise ValueError(f"cada_dias {cada_dias} fuera de 1..14")
    id_ = _siguiente(CONTADOR_INTERRUPTOR)
    item = {"pk": PK_INTERRUPTOR, "sk": _num(id_), "id": id_, "modo": modo, "tope": tope,
            "cada_dias": cada_dias, "creado": base.texto_utc(base.ahora())}
    if nota is not None:
        item["nota"] = nota
    base.tabla("sistema").put_item(Item=item)
    return invitaciones_interruptor()


# ---------------------------------------------------------------------------
# el export de Skool

def _miembros_en_export(filtro=None) -> list[dict]:
    from boto3.dynamodb.conditions import Attr
    condicion = Attr("sk").eq(SK_MIEMBRO) & Attr("visto_en").exists()
    if filtro is not None:
        condicion = condicion & filtro
    return [_miembro(f) for f in base.recorrer_todo(
        base.tabla("miembros"), FilterExpression=condicion, ConsistentRead=True)]


def invitaciones_miembros_vigentes() -> list[dict]:
    """El export vigente: lo visto desde la última carga COMPLETA (`>=`, no `=`: lo que
    alcanzó a escribir una carga posterior que se quedó a medias sigue siendo del export
    bueno). Sin ninguna carga terminada, no hay export."""
    from boto3.dynamodb.conditions import Attr, Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(PK_CARGA),
                                    ScanIndexForward=False, Limit=1, ConsistentRead=True)
    if not r.get("Items"):
        return []
    return _miembros_en_export(Attr("visto_en").gte(r["Items"][0]["sk"]))


def invitaciones_miembros_todos() -> list[dict]:
    return _miembros_en_export()


def _update_miembro(f: dict, visto: str, creado: str) -> dict:
    """Los argumentos de `update_item` de un miembro del export: SET de lo que trae,
    REMOVE de lo que viene vacío (Postgres lo ponía en NULL) y el estado solo si es nuevo."""
    estado = f.get("estado") or "ok"
    if estado not in ESTADOS:
        raise ValueError(f"estado desconocido: {estado!r}")
    valores = {"nombre": f.get("nombre"), "plan": f.get("plan"),
               "categoria": f.get("categoria"),
               "precio": None if f.get("precio") is None else str(f.get("precio")),
               "ingreso": None if not f.get("ingreso") else _texto(f.get("ingreso"))}
    nombres = {"#correo": "correo", "#visto": "visto_en", "#estado": "estado",
               "#creado": "creado"}
    vals = {":correo": _correo(f["correo"]), ":visto": visto, ":estado": estado,
            ":creado": creado}
    sets = ["#correo = :correo", "#visto = :visto", "#estado = if_not_exists(#estado, :estado)",
            "#creado = if_not_exists(#creado, :creado)"]
    quitar = []
    for i, campo in enumerate(_CAMPOS_MIEMBRO):
        nombres[f"#c{i}"] = campo
        if valores[campo] is None:
            quitar.append(f"#c{i}")
        else:
            sets.append(f"#c{i} = :c{i}")
            vals[f":c{i}"] = valores[campo]
    expresion = "SET " + ", ".join(sets) + (" REMOVE " + ", ".join(quitar) if quitar else "")
    return {"Key": {"pk": _correo(f["correo"]), "sk": SK_MIEMBRO},
            "UpdateExpression": expresion, "ExpressionAttributeNames": nombres,
            "ExpressionAttributeValues": vals}


def invitaciones_guardar_miembros(filas: list[dict], visto_en: str, *, lote: int = 25) -> int:
    """Upsert del export entero con UN mismo `visto_en`. El `estado` de las filas nuevas es
    el que trae la carga; el de las que ya existían NO se toca (lo que el dueño aprobó o
    excluyó sobrevive a la siguiente carga). La carga solo vale (pasa a ser el export
    vigente) cuando entró el último miembro y quedó su fila CARGA: si algo truena antes,
    sigue valiendo la anterior. Correrla otra vez con el mismo `visto_en` deja lo mismo.

    `lote` queda por la firma de db.py: aquí cada miembro es un `update_item`."""
    visto = _texto(visto_en)
    creado = base.texto_utc(base.ahora())
    tabla = base.tabla("miembros")
    n = 0
    for f in filas:
        tabla.update_item(**_update_miembro(f, visto, creado))
        n += 1
    try:
        base.tabla("sistema").put_item(
            Item={"pk": PK_CARGA, "sk": visto, "filas": n, "creado": creado},
            ConditionExpression="attribute_not_exists(pk)")
    except Exception as err:  # noqa: BLE001 — ON CONFLICT (visto_en) DO NOTHING
        if not base.condicion_fallida(err):
            raise
    return n


def invitaciones_fijar_estado(correo: str, estado: str) -> bool:
    """aprobar / excluir. False si ese correo no está en ningún export."""
    if estado not in ESTADOS:
        raise ValueError(f"estado desconocido: {estado!r}")
    try:
        base.tabla("miembros").update_item(
            Key={"pk": _correo(correo), "sk": SK_MIEMBRO},
            UpdateExpression="SET #estado = :e", ConditionExpression="attribute_exists(#visto)",
            ExpressionAttributeNames={"#estado": "estado", "#visto": "visto_en"},
            ExpressionAttributeValues={":e": estado})
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return False
        raise
    return True


def invitaciones_estado_miembro(correo: str) -> str | None:
    """Su estado en cualquier export, no solo en el vigente. None si no aparece."""
    item = base.tabla("miembros").get_item(
        Key={"pk": _correo(correo), "sk": SK_MIEMBRO}, ConsistentRead=True).get("Item")
    return item.get("estado") if item and "visto_en" in item else None


# ---------------------------------------------------------------------------
# los envíos

def _todas_las_invitaciones(desde: str | None = None, resultados=None) -> list[dict]:
    """Por el índice `por_tipo` (eventual: lo recién escrito puede tardar milisegundos)."""
    from boto3.dynamodb.conditions import Attr, Key
    llave = Key("tipo").eq(TIPO)
    if desde is not None:
        llave = llave & Key("sk").gte(desde)
    kw = {"IndexName": "por_tipo", "KeyConditionExpression": llave}
    if resultados is not None:
        kw["FilterExpression"] = Attr("resultado").is_in(list(resultados))
    return base.consultar_todo(base.tabla("actividad"), **kw)


def invitaciones_envios(resultados: tuple[str, ...] = ("enviando", "enviado")) -> list[dict]:
    """Las filas con esos resultados (por defecto, lo que cuenta como mandado)."""
    resultados = tuple(resultados)
    if not resultados:
        return []
    filas = [_envio(f) for f in _todas_las_invitaciones(resultados=resultados)]
    return sorted(filas, key=lambda f: f["id"])


def invitaciones_envios_de(correo: str) -> list[dict]:
    """Las filas vivas de una persona, de cualquier origen."""
    filas = [_envio(f, con_detalle=False) for f in _invitaciones_de(_correo(correo))
             if f["resultado"] in VIVOS]
    return sorted(filas, key=lambda f: f["id"])


def invitaciones_reclamar(correo: str, paso: int, detalle: str | None = None, *, corte: str,
                          tope: int, desde: str) -> tuple[int | None, str | None]:
    """El bot reclama un paso ANTES de llamar a Cognito. → (id de la fila, None), o
    (None, por qué no) y en ese caso NO se manda:

      'contacto_reciente'  a esa persona le salió otro correo desde `desde` (la foto
                           de la corrida): pidió clave en /acceso mientras el bot corría;
      'sin_cupo'           el día de cupo ya tiene `tope` envíos vivos (condición del
                           contador CUPO: atómica);
      'ya_mandado'         ese paso ya está enviado o enviándose (candado BOT#<paso>).

    `corte` es el del día (`corte_del_dia`): el cupo se cuenta por día de cupo."""
    correo, tope = _correo(correo), int(tope)
    desde_txt = _texto(desde)
    _instante(corte)                        # que venga bien formado, como el CAST de Postgres
    vivas = [f for f in _invitaciones_de(correo) if f["resultado"] in VIVOS]
    if any(f["creado"] >= desde_txt for f in vivas):
        return None, "contacto_reciente"
    # el candado ya cubre esto; leerlo de las filas cubre también una copia sin candados
    ya = any(f["origen"] == "bot" and int(f["paso"]) == int(paso) for f in vivas)
    if not ya and tope > 0:
        id_ = _insertar(correo, paso, "bot", "enviando", detalle, tope=tope)
        if id_ is not None:
            return id_, None
    return None, "sin_cupo" if _vivas_del_dia(base.ahora()) >= tope else "ya_mandado"


def invitaciones_reclamar_pagina(correo: str, paso: int, *, corte: str, tope: int,
                                 desde: str) -> int | None:
    """Anota 'enviando' ANTES de llamar a Cognito. → id de la fila, o None si se acabó el
    cupo del día (condición del contador) o ya salió otro correo a esa persona desde
    `desde`. Dos clics a la vez no mandan dos claves: el candado PAGINA#<día> entra en
    la misma transacción. El del bot no estorba (es otro candado)."""
    correo, tope = _correo(correo), int(tope)
    desde_txt = _texto(desde)
    _instante(corte)
    if tope <= 0:
        return None
    if any(f["resultado"] in VIVOS and f["creado"] >= desde_txt
           for f in _invitaciones_de(correo)):
        return None
    return _insertar(correo, paso, "pagina", "enviando", tope=tope)


def invitaciones_marcar(id_: int, resultado: str, detalle: str | None = None) -> None:
    """'enviando' → 'enviado' o 'fallo:<código>'. Sin detalle conserva el que había.

    Si el envío deja de estar vivo, en la misma transacción baja el contador de su día y
    suelta su candado (el paso o el día quedan libres para otro intento, como cuando el
    índice parcial de Postgres dejaba de ver la fila). Un id que no existe no hace nada."""
    id_ = int(id_)
    sistema, actividad = base.tabla("sistema"), base.tabla("actividad")
    for _ in range(_REINTENTOS):
        puntero = sistema.get_item(Key={"pk": PK_ENVIO, "sk": _num(id_)},
                                   ConsistentRead=True).get("Item")
        if not puntero:
            return
        llave = {"pk": puntero["correo"], "sk": puntero["sk_envio"]}
        fila = actividad.get_item(Key=llave, ConsistentRead=True).get("Item")
        if not fila:
            return
        antes = fila["resultado"]
        sets, valores = ["resultado = :r"], {":r": resultado, ":antes": antes}
        if detalle is not None:
            sets.append("detalle = :d")
            valores[":d"] = detalle
        # la condición sobre el resultado de antes: si otro lo cambió mientras, el
        # contador se movería dos veces; se vuelve a leer y a intentar
        ops = [_op("Update", "actividad", Key=llave, UpdateExpression="SET " + ", ".join(sets),
                   ConditionExpression="resultado = :antes", ExpressionAttributeValues=valores)]
        vivo_antes, vivo_despues = antes in VIVOS, resultado in VIVOS
        if vivo_antes != vivo_despues:
            ops.append(_op_cupo(base.de_texto_utc(fila["creado"]), 1 if vivo_despues else -1))
            sk_candado = _candado_vivo(fila["origen"], int(fila["paso"]), fila["creado"])
            if sk_candado:
                llave_c = {"pk": llave["pk"], "sk": sk_candado}
                if vivo_despues:
                    # vuelve a estar vivo: retoma su candado (si otro lo tiene, Postgres
                    # habría tronado por el índice único; aquí no entra y se avisa)
                    ops.append(_op("Put", "actividad",
                                   Item={**llave_c, "envio": id_, "creado": fila["creado"]},
                                   ConditionExpression="attribute_not_exists(pk) OR envio = :id",
                                   ExpressionAttributeValues={":id": id_}))
                else:
                    candado = actividad.get_item(Key=llave_c, ConsistentRead=True).get("Item")
                    if candado and int(candado.get("envio", -1)) == id_:
                        ops.append(_op("Delete", "actividad", Key=llave_c,
                                       ConditionExpression="envio = :id",
                                       ExpressionAttributeValues={":id": id_}))
        if _transaccion(ops):
            return
    raise RuntimeError(f"no se pudo marcar el envío {id_} como {resultado!r}: otro lo cambió "
                       f"{_REINTENTOS} veces seguidas o su candado lo tiene otro envío vivo")


def invitaciones_anotar(correo: str, paso: int, origen: str, resultado: str,
                        detalle: str | None = None) -> None:
    """Una fila suelta (el ensayo del bot, por ejemplo). Si queda viva y su candado (bot o
    página) ya lo tiene otro envío vivo, truena como tronaba el índice único de Postgres."""
    if _insertar(_correo(correo), paso, origen, resultado, detalle) is None:
        raise ValueError(f"ya hay un envío vivo de origen {origen!r} que ocupa ese lugar "
                         f"(paso {paso}) para {_correo(correo)}")


def invitaciones_anotar_manual(correo: str, reenviar: bool, detalle: str | None = None) -> int:
    """Lo que el dueño mandó con tools/usuarios.py. → el paso anotado.

    Alta nueva = paso 0. Reenvío = el siguiente al más alto ya mandado, sin pasar de 3
    (una cuenta sin filas cuenta como paso 0, así que el primer reenvío es R1)."""
    correo = _correo(correo)
    paso = 0
    if reenviar:
        pasos = [int(f["paso"]) for f in _invitaciones_de(correo) if f["resultado"] in VIVOS]
        paso = min(3, max(pasos, default=0) + 1)
    _insertar(correo, paso, "manual", "enviado", detalle)
    return paso


def invitaciones_anotar_historial(correo: str, paso: int, creado: str, detalle: str) -> bool:
    """El backfill de antes del bot. Idempotente: el paso 0 una sola vez por correo; los
    reenvíos, una vez por archivo (`detalle`), así que correr el historial dos veces no
    duplica nada (candado HISTORIAL#…). → True si escribió."""
    correo, paso = _correo(correo), int(paso)
    for f in _invitaciones_de(correo):        # lo que llegó copiado de Aurora, sin candado
        if (f["origen"] == "historial" and int(f["paso"]) == paso
                and (paso == 0 or (detalle is not None and f.get("detalle") == detalle))):
            return False
    return _insertar(correo, paso, "historial", "enviado", detalle, creado=_instante(creado),
                     candado_extra=_candado_historial(paso, detalle)) is not None


def invitaciones_gastado_desde(corte: str) -> int:
    """Lo que salió desde el corte, de cualquier origen. Con un corte de verdad (las 09:00
    UTC de `corte_del_dia`) suma los contadores CUPO de ese día en adelante (lectura fuerte);
    con cualquier otro instante cuenta las filas vivas por el índice, como Postgres."""
    instante = _instante(corte)
    if instante == inv.corte_del_dia(instante):
        from boto3.dynamodb.conditions import Key
        filas = base.consultar_todo(
            base.tabla("sistema"), ConsistentRead=True,
            KeyConditionExpression=Key("pk").eq(PK_CUPO) & Key("sk").gte(_dia_cupo(instante)))
        return sum(max(0, int(f.get("n", 0))) for f in filas)
    return len(_todas_las_invitaciones(desde=base.texto_utc(instante), resultados=VIVOS))


# ---------------------------------------------------------------------------
# la página /acceso: límite por IP

def _llave_ip(ip_hash: str, corte: datetime) -> dict:
    return {"pk": f"IP#{ip_hash}", "sk": base.texto_utc(corte)}


def invitaciones_contar_solicitud(ip_hash: str, corte: str, tope: int) -> int:
    """Cuántas solicitudes llevaba esta IP desde el corte ANTES de esta, y anota esta si aún
    cabe (pasado el tope ya no se anota nada). Un contador por IP y por corte con `ADD`
    condicionado: atómico, ni en un empate se cuela una de más. La fila caduca (TTL) en el
    corte siguiente."""
    instante, tope = _instante(corte), int(tope)
    tabla, llave = base.tabla("sistema"), _llave_ip(ip_hash, instante)

    def actual() -> int:
        item = tabla.get_item(Key=llave, ConsistentRead=True).get("Item") or {}
        return int(item.get("n", 0))

    if tope <= 0:
        return actual()
    try:
        r = tabla.update_item(
            Key=llave, UpdateExpression="ADD n :uno SET caduca = :caduca",
            ConditionExpression="attribute_not_exists(n) OR n < :tope",
            ExpressionAttributeValues={":uno": 1, ":tope": tope,
                                       ":caduca": base.epoca(instante + timedelta(days=1))},
            ReturnValues="UPDATED_OLD")
    except Exception as err:  # noqa: BLE001
        if base.condicion_fallida(err):
            return actual()
        raise
    return int((r.get("Attributes") or {}).get("n", 0))


def invitaciones_limpiar_solicitudes(corte: str) -> None:
    """Nada que hacer: cada contador por IP lleva `caduca` (el corte siguiente) y DynamoDB lo
    borra solo. Ya no se lee nada de antes del corte (la llave lleva el corte)."""
    _instante(corte)


# ---------------------------------------------------------------------------
# la copia desde Aurora (M3): las mismas filas que dejarían las funciones de arriba

def filas_de_copia(*, miembros: list[dict] = (), envios: list[dict] = (),
                   cargas: list[dict] = (), interruptor: list[dict] = ()) -> dict[str, list[dict]]:
    """Las filas de DynamoDB, por tabla, de lo que hay en Aurora (las filas tal como salen
    de un SELECT *: fechas en cualquier formato que lea `inv.fecha`; `envios` y
    `interruptor` con su id de Aurora). Escribirlas con `put_item` es idempotente: correrla
    dos veces deja lo mismo. Los contadores (ids y CUPO) se calculan del conjunto entero, así
    que hay que pasar TODOS los envíos y correrla ANTES de encender OS_BACKEND=dynamo (luego
    el contador de ids iría hacia atrás)."""
    actividad: list[dict] = []
    sistema: list[dict] = []
    tablas = {"miembros": [], "actividad": actividad, "sistema": sistema}

    for f in miembros:
        item = {"pk": _correo(f["correo"]), "sk": SK_MIEMBRO, "correo": _correo(f["correo"]),
                "estado": f.get("estado") or "ok", "visto_en": _texto(f["visto_en"])}
        if f.get("creado"):
            item["creado"] = _texto(f["creado"])
        for campo in _CAMPOS_MIEMBRO:
            v = f.get(campo)
            if v is not None and v != "":
                item[campo] = _texto(v) if campo == "ingreso" else str(v)
        tablas["miembros"].append(item)

    cupos: Counter = Counter()
    candados: dict[tuple[str, str], dict] = {}
    for f in sorted(envios, key=lambda e: int(e["id"])):
        id_, correo = int(f["id"]), _correo(f["correo"])
        creado = _texto(f["creado"])
        item = _item_envio(id_, correo, int(f["paso"]), f["origen"], f["resultado"],
                           f.get("detalle"), creado)
        actividad.append(item)
        sistema.append({"pk": PK_ENVIO, "sk": _num(id_), "correo": correo,
                        "sk_envio": item["sk"]})
        vivo = f["resultado"] in VIVOS
        if vivo:
            cupos[_dia_cupo(base.de_texto_utc(creado))] += 1
        for sk in (_candado_vivo(f["origen"], f["paso"], creado) if vivo else None,
                   _candado_historial(f["paso"], f.get("detalle"))
                   if f["origen"] == "historial" else None):
            if sk:
                candados.setdefault((correo, sk), {"pk": correo, "sk": sk, "envio": id_,
                                                   "creado": creado})
    actividad.extend(candados.values())
    sistema.extend({"pk": PK_CUPO, "sk": dia, "n": n} for dia, n in sorted(cupos.items()))
    if envios:
        sistema.append({"pk": PK_CONTADOR, "sk": CONTADOR_ENVIOS,
                        "n": max(int(e["id"]) for e in envios)})

    for f in cargas:
        sistema.append({"pk": PK_CARGA, "sk": _texto(f["visto_en"]), "filas": int(f["filas"])})

    for f in interruptor:
        item = {"pk": PK_INTERRUPTOR, "sk": _num(f["id"]), "id": int(f["id"]),
                "modo": f["modo"], "tope": int(f["tope"]),
                "cada_dias": int(f.get("cada_dias") or 1), "creado": _texto(f["creado"])}
        if f.get("nota") is not None:
            item["nota"] = f["nota"]
        sistema.append(item)
    if interruptor:
        sistema.append({"pk": PK_CONTADOR, "sk": CONTADOR_INTERRUPTOR,
                        "n": max(int(f["id"]) for f in interruptor)})
    return tablas
