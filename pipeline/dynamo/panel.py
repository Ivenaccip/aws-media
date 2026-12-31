"""Lo que lee el panel de administrador del OS (docs/os-v4/HANDOFF-ADMIN.md, R1 a R3).

SOLO LEE. Nada de aquí escribe una fila: el panel es un monitor (D-H3). Las vistas se calculan
al abrir el panel (D-H5), sin tareas programadas: con ~1,200 miembros es leer tablas chicas.

    costos(mes, herramienta)
                      R1 · el contador de costos de IA del mes (`costos.del_mes`, con su
                      desglose por día), de todas las herramientas o de una, con el correo y el
                      nombre de cada miembro (índice `por_sub` de `miembros`), `por_persona`: lo
                      de cada miembro sumando sus herramientas, del que usó IA más recientemente
                      al más viejo, y `opciones`: las herramientas del selector
    miembros()        R2 · las filas de `miembros` (el export de Skool y quién tiene cuenta) con
                      la última invitación de cada quien (`actividad`, índice `por_tipo`)
    invitador(ahora)  R3 · el interruptor y su historial, las cargas del CSV, el cupo de hoy,
                      los envíos de hoy por origen, los recientes, los atorados, los que
                      esperan aprobación y las altas recientes

No hay gemelo en `pipeline/db.py`: Aurora se va (M6) y estas vistas solo existen sobre DynamoDB.
El router (`server/panel_admin_api.py`) responde 503 `no_nube` cuando `OS_BACKEND` no es
`dynamo`.

Lo que NO está aquí, a propósito:

  - **Lo que haría el bot hoy** (`tools/invitaciones.py hoy`). Necesita la lista de cuentas de
    Cognito (`ListUsers`) para saber quién ya entró, y el rol del API no la tiene: solo
    `AdminGetUser` y `AdminCreateUser` (lo fija `tests/test_entornos.py`). Darle `ListUsers` es
    una decisión del dueño, no de este módulo. Por la misma razón, `envios_hoy` cuenta los
    envíos con fila del OS; el «ya salieron hoy» del bot además mira las cuentas del pool.
  - **El avance del miembro** (pasos, ficha, medallas, estados de la Fase 3). Nadie escribe
    esas filas todavía (HANDOFF-ADMIN §2.2): no se inventan.

Los errores de DynamoDB SALEN (como en `costos.del_mes`): quien abre el panel tiene que saber
que no se pudo, no ver ceros. El router los vuelve un 503 sin el mensaje.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline import invitaciones as inv
from pipeline.dynamo import base, costos as costos_
from pipeline.dynamo import invitaciones as dyn_inv
from pipeline.dynamo import skool_eventos as skool

DIAS_ALTAS = 14          # «altas recientes»: los que entraron al export en estos días
RECIENTES = 50           # cuántos envíos recientes enseña el invitador
HISTORIAL_INTERRUPTOR = 10
CARGAS = 10


# ---------------------------------------------------------------------------
# R1 · costos de IA

def correos_de(subs) -> dict[str, dict]:
    """sub de Cognito → {"correo", "nombre"}, por el índice `por_sub` de `miembros`. El que no
    aparezca no sale en el resultado (el panel lo enseña por su sub)."""
    tabla, encontrados = base.tabla("miembros"), {}
    for sub in sorted({s for s in subs if s and s not in (costos_.SIN_USUARIO, costos_.VISITANTES)}):
        filas = base.consultar_todo(tabla, IndexName="por_sub",
                                    KeyConditionExpression="#s = :s",
                                    ExpressionAttributeNames={"#s": "sub"},
                                    ExpressionAttributeValues={":s": sub})
        if filas:
            f = base.limpio(filas[0])
            encontrados[sub] = {"correo": f.get("correo") or f["pk"], "nombre": f.get("nombre")}
    return encontrados


def costos(mes: str | None = None, herramienta: str | None = None) -> dict:
    """`costos.del_mes(mes, herramienta)` con `correo` y `nombre` en cada fila de `por_miembro`
    (None si el sub no tiene fila en `miembros`, o si la llamada no traía usuario), más
    `por_persona` y `opciones`: las herramientas del selector, primero `costos.CONOCIDAS` en su
    orden y después, en orden alfabético, las que tengan llamadas ese mes sin estar ahí. Un mes o
    una herramienta con otro formato es ValueError."""
    datos = costos_.del_mes(mes, herramienta)
    datos["opciones"] = list(costos_.CONOCIDAS) + sorted(
        set(datos["presentes"]) - set(costos_.CONOCIDAS))
    nombres = correos_de(m["usuario"] for m in datos["por_miembro"])
    for m in datos["por_miembro"]:
        quien = nombres.get(m["usuario"]) or {}
        m["correo"] = quien.get("correo")
        m["nombre"] = "Visitantes sin cuenta" if m["usuario"] == costos_.VISITANTES else quien.get("nombre")
        m["sin_usuario"] = m["usuario"] == costos_.SIN_USUARIO
    datos["por_persona"] = _por_persona(datos["por_miembro"])
    return datos


def _por_persona(por_miembro: list[dict]) -> list[dict]:
    """Una fila por miembro con lo de todas sus herramientas: {usuario, correo, nombre,
    sin_usuario, usd, llamadas, sin_precio, ultima}. Va del uso más reciente al más viejo; las
    filas sin `ultima` (anotadas antes del desglose por día) al final, de la que más gastó a la
    que menos."""
    gente: dict[str, dict] = {}
    for m in por_miembro:
        p = gente.setdefault(m["usuario"], {
            "usuario": m["usuario"], "correo": m["correo"], "nombre": m["nombre"],
            "sin_usuario": m["sin_usuario"], "usd": 0.0, "llamadas": 0, "sin_precio": 0,
            "ultima": None})
        p["usd"] += m["usd"]
        p["llamadas"] += m["llamadas"]
        p["sin_precio"] += m["sin_precio"]
        if m["ultima"] and (p["ultima"] is None or m["ultima"] > p["ultima"]):
            p["ultima"] = m["ultima"]
    lista = sorted(gente.values(), key=lambda p: (-round(p["usd"], 6), p["usuario"]))
    for p in lista:
        p["usd"] = round(p["usd"], 6)
    # estable: entre los que no tienen `ultima` queda el orden por gasto
    return sorted(lista, key=lambda p: p["ultima"] or "", reverse=True)


# ---------------------------------------------------------------------------
# lecturas comunes

def _invitaciones() -> list[dict]:
    """Todas las filas de envío (cualquier resultado), por el índice `por_tipo`, ordenadas por
    su sk («<creado>#INVITACION#<id>»): ordenar el texto es ordenar el tiempo."""
    filas = base.consultar_todo(base.tabla("actividad"), IndexName="por_tipo",
                                KeyConditionExpression="tipo = :t",
                                ExpressionAttributeValues={":t": dyn_inv.TIPO})
    return [dict(dyn_inv._envio(f), sk=f["sk"]) for f in sorted(filas, key=lambda f: f["sk"])]


def _filas_miembros() -> list[dict]:
    from boto3.dynamodb.conditions import Attr
    return base.limpio(base.recorrer_todo(base.tabla("miembros"),
                                          FilterExpression=Attr("sk").eq(dyn_inv.SK_MIEMBRO),
                                          ConsistentRead=True))


def _ultima_carga() -> dict | None:
    from boto3.dynamodb.conditions import Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(dyn_inv.PK_CARGA),
                                    ScanIndexForward=False, Limit=1, ConsistentRead=True)
    items = r.get("Items") or []
    return base.limpio(items[0]) if items else None


def _envio_publico(e: dict) -> dict:
    """Un envío como lo enseña el panel. El `detalle` (nombre de archivo del backfill, código
    de un fallo) se queda: es del sistema, no texto de la persona."""
    return {"id": e["id"], "correo": e["correo"], "paso": e["paso"],
            "nombre_paso": inv.NOMBRE_PASO.get(e["paso"], str(e["paso"])),
            "origen": e["origen"], "resultado": e["resultado"], "detalle": e.get("detalle"),
            "creado": e["creado"]}


# ---------------------------------------------------------------------------
# R2 · miembros

def miembros() -> dict:
    """Cada fila de `miembros`: lo del export de Skool, si ya tiene cuenta en el OS (`sub`) y su
    última invitación. `en_export` = está en el export VIGENTE (lo visto desde la última carga
    completa, igual que `invitaciones_miembros_vigentes`).

        {"vigente_desde", "resumen": {total, en_export, con_cuenta, sin_cuenta, revisar,
                                       excluidos, nunca_invitados},
         "miembros": [{correo, nombre, plan, categoria, precio, ingreso, estado, en_export,
                       tiene_cuenta, creado, enviados, ultima, skool, suspendido_en, baja}, …]}

    `skool` trae lo que avisó StickyHive (entro, se_fue, cancela, acceso_termina, regreso, tarjeta;
    cada uno su instante o None) y `baja` dice si va en «Bajas por revisar» (`skool_eventos.es_baja`):
    tiene cuenta, no está suspendida y salió de Skool sin regresar. `bajas` en el resumen las cuenta
    a todas, estén o no en el export vigente.

    `ultima` es el último envío de cualquier resultado (o None); `enviados`, cuántos salieron de
    verdad (enviado o enviando). `sin_cuenta`, `revisar`, `excluidos` y `nunca_invitados` cuentan
    solo a los del export vigente; `nunca_invitados` = sin cuenta, sin ningún correo que haya
    salido y no excluidos (los que esperan su invitación). Ordenados por correo."""
    carga = _ultima_carga()
    vigente = carga["sk"] if carga else None
    envios = _invitaciones()
    ultima: dict[str, dict] = {}
    enviados: dict[str, int] = {}
    for e in envios:                       # ya vienen en orden: el último gana
        ultima[e["correo"]] = e
        if e["resultado"] in inv.VIVOS:
            enviados[e["correo"]] = enviados.get(e["correo"], 0) + 1
    lista = []
    for f in _filas_miembros():
        correo = f.get("correo") or f["pk"]
        en_export = bool(vigente and f.get("visto_en") and f["visto_en"] >= vigente)
        u = ultima.get(correo)
        lista.append({
            "correo": correo, "nombre": f.get("nombre"), "plan": f.get("plan"),
            "categoria": f.get("categoria"),
            "precio": None if f.get("precio") is None else str(f["precio"]),
            "ingreso": f.get("ingreso"), "estado": f.get("estado"), "en_export": en_export,
            "tiene_cuenta": bool(f.get("sub")), "creado": f.get("creado"),
            "enviados": enviados.get(correo, 0),
            "ultima": _envio_publico(u) if u else None,
            # bajas de Skool (pipeline/dynamo/skool_eventos.py): lo que avisó StickyHive y lo que
            # hizo el admin
            "skool": {"entro": f.get(skool.CAMPO_ENTRO),
                      "se_fue": f.get("skool_se_fue"), "cancela": f.get("skool_cancela"),
                      "acceso_termina": f.get("skool_acceso_termina"),
                      "regreso": f.get("skool_regreso"), "tarjeta": f.get("skool_tarjeta")},
            "suspendido_en": f.get("suspendido_en"),
            "baja": skool.es_baja(f, vigente, en_export),
        })
    lista.sort(key=lambda m: m["correo"])
    del_export = [m for m in lista if m["en_export"]]
    resumen = {
        "total": len(lista),
        "en_export": len(del_export),
        "con_cuenta": sum(1 for m in lista if m["tiene_cuenta"]),
        "sin_cuenta": sum(1 for m in del_export if not m["tiene_cuenta"]),
        "revisar": sum(1 for m in del_export if m["estado"] == "revisar"),
        "excluidos": sum(1 for m in del_export if m["estado"] == "excluido"),
        "nunca_invitados": sum(1 for m in del_export
                               if not m["tiene_cuenta"] and not m["enviados"]
                               and m["estado"] != "excluido"),
        "bajas": sum(1 for m in lista if m["baja"]),
    }
    return {"vigente_desde": vigente, "resumen": resumen, "miembros": lista}


# ---------------------------------------------------------------------------
# R3 · el invitador

def _historial_interruptor() -> list[dict]:
    from boto3.dynamodb.conditions import Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(dyn_inv.PK_INTERRUPTOR),
                                    ScanIndexForward=False, Limit=HISTORIAL_INTERRUPTOR,
                                    ConsistentRead=True)
    filas = []
    for f in base.limpio(r.get("Items") or []):
        cada = inv.cada_dias_de(f)
        filas.append({"modo": f["modo"], "tope": f["tope"], "cada_dias": cada,
                      "frecuencia": inv.nombre_frecuencia(cada), "nota": f.get("nota"),
                      "creado": f["creado"]})
    return filas


def _cargas() -> list[dict]:
    from boto3.dynamodb.conditions import Key
    r = base.tabla("sistema").query(KeyConditionExpression=Key("pk").eq(dyn_inv.PK_CARGA),
                                    ScanIndexForward=False, Limit=CARGAS, ConsistentRead=True)
    return [{"visto_en": f["sk"], "filas": f.get("filas"), "creado": f.get("creado")}
            for f in base.limpio(r.get("Items") or [])]


def _cupo_del_dia(instante: datetime) -> int:
    """Los envíos VIVOS del día de cupo (la fila `CUPO` que mueve cada envío en su misma
    transacción, así que coincide con las filas)."""
    item = base.tabla("sistema").get_item(
        Key={"pk": dyn_inv.PK_CUPO, "sk": inv.corte_del_dia(instante).date().isoformat()},
        ConsistentRead=True).get("Item")
    return max(0, int((item or {}).get("n", 0)))


def invitador(ahora: datetime | None = None) -> dict:
    """El invitador de un vistazo, en solo lectura (D-H3). Fechas en texto UTC.

        {"ahora", "interruptor": {modo, tope, cada_dias, frecuencia, nota, creado, nunca_puesto},
         "historial": [...], "avisos": [...],
         "reloj": {siguiente_salida, toca, ultima_corrida, proxima_corrida},
         "cupo": {corte, tope, envios_hoy, libre, libre_bot, reserva_pagina},
         "hoy": {"bot": {resultado: n}, "pagina": {...}, "manual": {...}, "historial": {...}},
         "cargas": [...], "revisar": [...], "altas": [...], "recientes": [...],
         "atorados": [...], "bot": {"disponible": False, "motivo"}}
    """
    ahora = inv.fecha(ahora or base.ahora())
    vigente = dyn_inv.invitaciones_interruptor()
    fila = vigente or {}
    modo = fila.get("modo") or "apagado"
    tope = inv.tope_de(fila)
    cada = inv.cada_dias_de(fila)
    interruptor = {"modo": modo, "tope": tope, "cada_dias": cada,
                   "frecuencia": inv.nombre_frecuencia(cada), "nota": fila.get("nota"),
                   "creado": fila.get("creado"), "nunca_puesto": vigente is None}

    envios = _invitaciones()
    vivos = [e for e in envios if e["resultado"] in inv.VIVOS]
    corte = inv.corte_del_dia(ahora)
    texto_corte = base.texto_utc(corte)
    salida = inv.siguiente_salida(ahora)
    ultima = inv.ultima_corrida(vivos)
    reloj = {"siguiente_salida": base.texto_utc(salida),
             # por la frecuencia, como `tomar_foto`: apagado o tope 0 los dice el interruptor
             "toca": inv.toca_correr(cada, vivos, salida),
             "ultima_corrida": base.texto_utc(ultima) if ultima else None,
             "proxima_corrida": base.texto_utc(inv.proxima_corrida(cada, vivos, ahora))}

    gastado = _cupo_del_dia(ahora)
    cupo = {"corte": texto_corte, "tope": tope, "envios_hoy": gastado,
            "libre": inv.cupo(tope, gastado), "libre_bot": inv.cupo_bot(tope, gastado),
            "reserva_pagina": inv.RESERVA_PAGINA}

    hoy: dict[str, dict[str, int]] = {o: {} for o in dyn_inv.ORIGENES}
    for e in envios:
        if e["creado"] >= texto_corte:
            resultado = e["resultado"].split(":", 1)[0]       # «fallo:codigo» → «fallo»
            por = hoy.setdefault(e["origen"], {})
            por[resultado] = por.get(resultado, 0) + 1

    carga = _ultima_carga()
    del_export = []
    if carga:
        del_export = [m for m in _filas_miembros()
                      if m.get("visto_en") and m["visto_en"] >= carga["sk"]]
    revisar = sorted(({"correo": m.get("correo") or m["pk"], "nombre": m.get("nombre"),
                       "plan": m.get("plan"), "ingreso": m.get("ingreso")}
                      for m in del_export if m.get("estado") == "revisar"),
                     key=lambda m: m["correo"])
    desde_altas = base.texto_utc(ahora - timedelta(days=DIAS_ALTAS))
    altas = sorted(({"correo": m.get("correo") or m["pk"], "nombre": m.get("nombre"),
                     "plan": m.get("plan"), "estado": m.get("estado"), "creado": m["creado"],
                     "tiene_cuenta": bool(m.get("sub"))}
                    for m in del_export if (m.get("creado") or "") >= desde_altas),
                   key=lambda m: m["correo"])
    altas.sort(key=lambda m: m["creado"], reverse=True)      # la más nueva primero (estable)

    avisos = []
    if tope == 0 and vigente is not None:
        avisos.append("Tope 0: el bot no manda nada y la página /acceso contesta que ya no hay "
                      "correos hoy, también mañana, hasta que se fije otro tope.")
    if cada > 7:
        avisos.append(f"Cada {cada} días: la clave provisional dura 7 días, así que toda se "
                      "vence antes del siguiente correo.")

    return {
        "ahora": base.texto_utc(ahora),
        "interruptor": interruptor,
        "historial": _historial_interruptor(),
        "avisos": avisos,
        "reloj": reloj,
        "cupo": cupo,
        "hoy": hoy,
        "cargas": _cargas(),
        "revisar": revisar,
        "altas": altas,
        "recientes": [_envio_publico(e) for e in reversed(envios[-RECIENTES:])],
        "atorados": [_envio_publico(e) for e in inv.atorados(vivos, ahora)],
        "bot": {"disponible": False,
                "motivo": "Lo que haría el bot hoy necesita la lista de cuentas de Cognito, y el "
                          "API no tiene ese permiso. Míralo con tools/invitaciones.py hoy."},
    }
