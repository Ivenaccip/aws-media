"""Cuánto gastó el OS en IA en un mes: dólares y llamadas por herramienta y por miembro (D-M4).

Lee el contador de DynamoDB (`pipeline/dynamo/costos.py`). Solo lee: no escribe nada.

    venv/Scripts/python tools/costos_os.py --entorno dev
    venv/Scripts/python tools/costos_os.py --entorno dev --mes 2026-12 --todos

Corre desde la máquina del dueño, desde la raíz del repo, con sus credenciales de AWS. Las tablas
salen del prefijo de `infra/entornos.py`, nunca del `.env`. El mes es el de UTC, como factura el
proveedor. Los dólares salen de la tarifa de `tools/pricing.json` al momento de cada llamada; las
llamadas «sin tarifa» no suman dólares, así que si hay alguna el total se queda corto.

El contador empieza a llenarse con `OS_BACKEND=dynamo` (dev desde M4, prod desde M5): antes de
eso, los costos de prod siguen en Langfuse y en la tabla `costes` de Aurora.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

_POR_OMISION = 20


def dolares(usd: float) -> str:
    return f"${usd:,.4f} dólares"


def correos(subs: set[str]) -> dict[str, str]:
    """sub de Cognito → correo, por el índice `por_sub` de miembros. El que no aparezca se
    enseña por su sub."""
    from pipeline.dynamo import base
    tabla, encontrados = base.tabla("miembros"), {}
    for sub in sorted(subs):
        filas = base.consultar_todo(tabla, IndexName="por_sub",
                                    KeyConditionExpression="#s = :s",
                                    ExpressionAttributeNames={"#s": "sub"},
                                    ExpressionAttributeValues={":s": sub})
        if filas:
            encontrados[sub] = filas[0]["pk"]
    return encontrados


def reporte(mes: dict, nombres: dict[str, str], todos: bool) -> str:
    t = mes["total"]
    lineas = [f"\n{'Herramienta':<12} {'Gasto':>22} {'Llamadas':>9} {'Sin tarifa':>11} {'Miembros':>9}"]
    for nombre, h in mes["herramientas"].items():
        lineas.append(f"  {nombre:<10} {dolares(h['usd']):>22} {h['llamadas']:>9} "
                      f"{h['sin_precio']:>11} {h['miembros']:>9}")
    lineas.append(f"  {'TOTAL':<10} {dolares(t['usd']):>22} {t['llamadas']:>9} "
                  f"{t['sin_precio']:>11} {t['miembros']:>9}")
    if not mes["por_miembro"]:
        lineas.append("\nNo hay llamadas anotadas en este mes.")
        return "\n".join(lineas)
    filas = mes["por_miembro"] if todos else mes["por_miembro"][:_POR_OMISION]
    titulo = "Por miembro" if todos else f"Por miembro (los {len(filas)} que más gastan; --todos para ver más)"
    lineas.append(f"\n{titulo}")
    for m in filas:
        quien = nombres.get(m["usuario"], m["usuario"])
        lineas.append(f"  {m['herramienta']:<10} {dolares(m['usd']):>22} {m['llamadas']:>9} "
                      f"{m['sin_precio']:>11}   {quien}")
    if t["sin_precio"]:
        lineas.append(f"\nOjo: {t['sin_precio']} llamadas sin tarifa en tools/pricing.json; "
                      "sus dólares no están en el total.")
    return "\n".join(lineas)


def main() -> None:
    from tools.aurora_a_dynamo import prefijo_de
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entorno", required=True, choices=("dev", "prod"))
    ap.add_argument("--mes", help="AAAA-MM, en UTC (por omisión, el actual)")
    ap.add_argument("--todos", action="store_true", help="todos los miembros, no solo los primeros")
    args = ap.parse_args()

    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    os.environ["OS_TABLAS"] = prefijo_de(args.entorno)
    from pipeline.dynamo import costos
    try:
        mes = costos.del_mes(args.mes)
    except ValueError as err:
        ap.error(str(err))
    print(f"Costos de IA del OS · {args.entorno} ({os.environ['OS_TABLAS']}-sistema) · "
          f"{mes['mes']} (mes en UTC)")
    subs = {m["usuario"] for m in mes["por_miembro"]}
    print(reporte(mes, correos(subs) if subs else {}, args.todos))


if __name__ == "__main__":
    main()
