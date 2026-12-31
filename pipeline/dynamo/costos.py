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
    d07_usd, d07_llamadas,     lo mismo, solo del día 07 (UTC) del mes: una terna por día con
    d07_sin_precio             llamadas. Es la gráfica día a día del panel de administrador
    ultima                     cuándo fue la última llamada (texto UTC, `base.texto_utc`): el
                               panel ordena a los miembros del uso más reciente al más viejo

Las filas anotadas antes de que existiera el desglose por día (dev, desde M4) no traen los
`dNN_*`: `del_mes` las cuenta en el total y en `sin_dia`, nunca en un día inventado.

No hay texto de la persona ni de la respuesta: solo números, igual que el log de COI.

`sumar` le SUMA a la fila con `ADD`, que es atómico: dos llamadas a la vez no se pisan, y no
hay que leer antes de escribir. La fila nace con la primera llamada del mes. El total de una
herramienta no tiene fila propia: `del_mes` lo suma al leer (una consulta por mes, unas
cuantas filas por miembro activo), así cada llamada es UNA escritura y no hay dos números
que se puedan desfasar. El día va en la MISMA escritura (otros atributos de la misma fila):
el total del mes y la suma de sus días no pueden quedar distintos. `ultima` se pisa con `SET`:
si dos llamadas del mismo miembro llegan a la vez puede quedar la de milisegundos antes, y
para ordenar por uso reciente da igual.

Anotar NUNCA tumba la llamada que se está contando: si DynamoDB falla, se deja un aviso en el
log y la persona recibe su respuesta igual. Por eso `sumar` no lanza.

Solo anota con `OS_BACKEND=dynamo` (dev desde M4, prod desde M5). Antes, en Aurora, el costo
lo sigue llevando la corrida diaria de Langfuse a `costes`.
"""
from __future__ import annotations

import calendar
import logging
import math
import os
import re
from decimal import Decimal

from pipeline.dynamo import base

log = logging.getLogger("costos_os")

PK = "COSTO#"
MES = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
HERRAMIENTA = re.compile(r"[a-z][a-z0-9_]{0,31}")
# Las herramientas que el panel ofrece en su selector aunque el mes no tenga llamadas suyas, en
# este orden (las elige el dueño). «coi» anota en cada respuesta. «biblioteca» (la Biblioteca de
# prompts) NO llama a ningún modelo: guardar o copiar un prompt no cuesta IA, así que sale en
# ceros; está porque el dueño la quiere como filtro (7 dic 2026). Una herramienta nueva que cueste
# IA llama a `sumar("<nombre>", …)` y se agrega aquí; si se olvida, igual aparece en el selector
# del mes en que anote (`presentes`), solo no en los meses vacíos. «pregunta» es la búsqueda en
# las clases del Aula (OS·43.2, `server/os_pregunta_api.py`): anota con `usd=None` por ahora.
CONOCIDAS = ("coi", "biblioteca", "pregunta")
SIN_USUARIO = "-"
VISITANTES = "visitantes"        # COI sin cuenta (server/coi_api.py): todos en una fila
_DIA = re.compile(r"d(0[1-9]|[12][0-9]|3[01])_(usd|llamadas|sin_precio)")
_CUENTAS = ("usd", "llamadas", "sin_precio")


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
    if not isinstance(herramienta, str) or not HERRAMIENTA.fullmatch(herramienta):
        log.warning("costos: herramienta no válida, no se anota")
        return False
    usuario = usuario if isinstance(usuario, str) and usuario else SIN_USUARIO
    dolares = _dolares(usd)
    ahora = base.ahora()
    d = "d" + ahora.astimezone(base.UTC).strftime("%d")
    valores: dict = {":uno": 1, ":h": herramienta, ":u": usuario, ":t": base.texto_utc(ahora)}
    if dolares is None:
        suma = f"llamadas :uno, sin_precio :uno, {d}_llamadas :uno, {d}_sin_precio :uno"
    else:
        suma = f"llamadas :uno, usd :usd, {d}_llamadas :uno, {d}_usd :usd"
        valores[":usd"] = dolares
    try:
        base.tabla("sistema").update_item(
            Key={"pk": PK + mes_de(ahora), "sk": f"{herramienta}#{usuario}"},
            UpdateExpression=f"SET herramienta = :h, usuario = :u, ultima = :t ADD {suma}",
            ExpressionAttributeValues=valores)
    except Exception as err:  # noqa: BLE001 — anotar jamás tumba la llamada que se cuenta
        log.warning("costos: no se pudo anotar una llamada de %s (%s)", herramienta,
                    type(err).__name__)
        return False
    return True


def del_mes(mes: str | None = None, herramienta: str | None = None) -> dict:
    """Lo que se gastó en un mes («2026-12»; por defecto, el actual), de todas las herramientas
    o solo de `herramienta` («coi»):

        {"mes", "herramienta": "coi" | None, "presentes": ["coi", …],
         "total": {usd, llamadas, sin_precio, miembros},
         "herramientas": {"coi": {usd, llamadas, sin_precio, miembros}, …},
         "por_miembro": [{herramienta, usuario, usd, llamadas, sin_precio, ultima}, …],
         "dias": [{dia: "2026-12-01", usd, llamadas, sin_precio, miembros}, … todo el mes],
         "sin_dia": {usd, llamadas, sin_precio}}

    `por_miembro` va del que más gastó al que menos; `ultima` es None en una fila anotada antes
    del desglose por día. `dias` trae TODOS los días del mes (en ceros los que no tuvieron
    llamadas o todavía no llegan); `miembros` de un día cuenta usuarios distintos. `sin_dia` es
    lo del total que no tiene día (lo anotado antes del desglose): total = suma de días +
    sin_dia. Con `herramienta`, TODO (total, días, sin_dia, por_miembro) es solo de esa
    herramienta; `presentes` son las herramientas con llamadas en el mes, sin filtrar (para el
    selector). Una herramienta sin filas en el mes da ceros, no error. Si DynamoDB no responde,
    la excepción SALE: quien lee un reporte tiene que saber que no se pudo, no ver ceros."""
    mes = mes or mes_de()
    if not isinstance(mes, str) or not MES.fullmatch(mes):
        raise ValueError(f"mes no válido: {mes!r} (se espera «AAAA-MM»)")
    if herramienta is not None and (not isinstance(herramienta, str)
                                    or not HERRAMIENTA.fullmatch(herramienta)):
        raise ValueError(f"herramienta no válida: {herramienta!r} (minúsculas, como «coi»)")
    # Una sola consulta por mes: el filtro va aquí y no en DynamoDB, así `presentes` sale de las
    # mismas filas (unas cuantas por miembro activo).
    filas = base.limpio(base.consultar_todo(
        base.tabla("sistema"), KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": PK + mes}, ConsistentRead=True))
    presentes = sorted({str(f["sk"]).partition("#")[0] for f in filas})
    if herramienta:
        filas = [f for f in filas if str(f["sk"]).partition("#")[0] == herramienta]
    herramientas: dict[str, dict] = {}
    por_miembro = []
    dias: dict[int, dict] = {}
    for f in filas:
        suya, _, usuario = str(f["sk"]).partition("#")
        m = {"herramienta": suya, "usuario": usuario,
             "usd": round(float(f.get("usd", 0)), 6), "llamadas": int(f.get("llamadas", 0)),
             "sin_precio": int(f.get("sin_precio", 0)), "ultima": f.get("ultima") or None}
        por_miembro.append(m)
        for llave, valor in f.items():
            hay = _DIA.fullmatch(str(llave))
            if hay:
                dia = dias.setdefault(int(hay.group(1)), {"usd": Decimal(0), "llamadas": 0,
                                                          "sin_precio": 0, "quienes": set()})
                dia[hay.group(2)] += Decimal(str(valor))
                if hay.group(2) == "llamadas" and valor:
                    dia["quienes"].add(usuario)
        h = herramientas.setdefault(suya, {"usd": 0.0, "llamadas": 0, "sin_precio": 0,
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
    anio, num = (int(x) for x in mes.split("-"))
    por_dia = []
    for n in range(1, calendar.monthrange(anio, num)[1] + 1):
        dia = dias.get(n) or {"usd": Decimal(0), "llamadas": 0, "sin_precio": 0, "quienes": ()}
        por_dia.append({"dia": f"{mes}-{n:02d}", "usd": round(float(dia["usd"]), 6),
                        "llamadas": int(dia["llamadas"]), "sin_precio": int(dia["sin_precio"]),
                        "miembros": len(dia["quienes"])})
    con_dia = {c: sum((Decimal(str(d[c])) for d in por_dia), Decimal(0)) for c in _CUENTAS}
    sin_dia = {c: Decimal(str(total[c])) - con_dia[c] for c in _CUENTAS}
    return {"mes": mes, "herramienta": herramienta or None, "presentes": presentes,
            "total": total, "herramientas": dict(sorted(herramientas.items())),
            "por_miembro": por_miembro, "dias": por_dia,
            "sin_dia": {"usd": round(float(sin_dia["usd"]), 6),
                        "llamadas": int(sin_dia["llamadas"]),
                        "sin_precio": int(sin_dia["sin_precio"])}}
