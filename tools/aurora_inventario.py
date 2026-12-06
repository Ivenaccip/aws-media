"""Inventario de Aurora antes de migrar a DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md).

SOLO LEE: cuenta las filas de cada tabla, su tamaño y el rango de fechas de
`creado`. No escribe, no borra y no cambia el esquema. Sirve para decidir qué
tablas tienen datos que haya que copiar y cuáles se apagan vacías.

Corre desde la máquina del dueño, con las mismas credenciales que
`tools/db_migrate.py`:

    venv/Scripts/python tools/aurora_inventario.py                       # el .env (prod)
    venv/Scripts/python tools/aurora_inventario.py --stack aws-media-db-dev

Con `--stack`, los ARNs salen de los outputs del stack (ClusterArn y
SecretArn). Sin él, de DB_CLUSTER_ARN / DB_SECRET_ARN del .env o de los flags.
Dev se auto-pausa: la primera consulta puede tardar 1–2 min en despertar
(docs/OPERACION.md, «Deploy del entorno dev»); si truena, vuelve a correrlo.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pipeline.config  # noqa: E402,F401 — carga el .env (DB_CLUSTER_ARN/DB_SECRET_ARN)

_NOMBRE = re.compile(r"^[a-z_][a-z0-9_]*$")


def _arns_de_stack(stack: str) -> tuple[str, str]:
    import boto3
    pila = boto3.client("cloudformation").describe_stacks(StackName=stack)["Stacks"][0]
    salidas = {o["OutputKey"]: o["OutputValue"] for o in pila.get("Outputs", [])}
    try:
        return salidas["ClusterArn"], salidas["SecretArn"]
    except KeyError:
        sys.exit(f"El stack {stack} no tiene los outputs ClusterArn y SecretArn: {sorted(salidas)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stack", help="lee los ARNs de los outputs de este stack (p. ej. aws-media-db-dev)")
    ap.add_argument("--cluster-arn", default=os.getenv("DB_CLUSTER_ARN"))
    ap.add_argument("--secret-arn", default=os.getenv("DB_SECRET_ARN"))
    ap.add_argument("--database", default=os.getenv("DB_NAME", "media"))
    args = ap.parse_args()
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    if args.stack:
        args.cluster_arn, args.secret_arn = _arns_de_stack(args.stack)
    if not args.cluster_arn or not args.secret_arn:
        ap.error("faltan --stack, o --cluster-arn/--secret-arn (o DB_CLUSTER_ARN/DB_SECRET_ARN)")

    os.environ["DB_CLUSTER_ARN"] = args.cluster_arn
    os.environ["DB_SECRET_ARN"] = args.secret_arn
    os.environ["DB_NAME"] = args.database

    from pipeline import db

    cluster = args.cluster_arn.rsplit(":", 1)[-1]
    print(f"Clúster {cluster} · base {args.database} (solo lectura)\n", flush=True)

    tablas = [t["table_name"] for t in db.ejecutar(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name")]
    con_creado = {c["table_name"] for c in db.ejecutar(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'creado'")}
    esperadas = {m.group(1) for s in db.ESQUEMA
                 if (m := re.match(r"\s*CREATE TABLE IF NOT EXISTS (\w+)", s))}

    print(f"{'tabla':<26} {'filas':>8} {'tamaño':>10}  creado (primera → última)")
    total_filas = 0
    for t in tablas:
        if not _NOMBRE.match(t):  # el nombre va interpolado: solo identificadores simples
            print(f"{t:<26} (nombre raro, se salta)")
            continue
        fila = db.ejecutar(
            f"SELECT count(*) AS n, pg_size_pretty(pg_total_relation_size('{t}')) AS tam FROM {t}")[0]
        rango = ""
        if t in con_creado and fila["n"]:
            r = db.ejecutar(f"SELECT min(creado)::date::text AS a, max(creado)::date::text AS b FROM {t}")[0]
            rango = f"{r['a']} → {r['b']}"
        marca = "" if t in esperadas else "   ← no está en pipeline/db.py"
        print(f"{t:<26} {fila['n']:>8} {fila['tam']:>10}  {rango}{marca}", flush=True)
        total_filas += fila["n"]

    faltan = sorted(esperadas - set(tablas))
    print(f"\n{len(tablas)} tablas, {total_filas} filas en total.")
    if faltan:
        print("En pipeline/db.py pero no en esta base:", ", ".join(faltan))
    if "invitaciones_miembros" in tablas:
        vig = db.ejecutar(
            "SELECT count(*) AS n FROM invitaciones_miembros "
            "WHERE visto_en >= (SELECT max(visto_en) FROM invitaciones_cargas)")[0]["n"]
        print(f"Miembros en el último export completo de Skool: {vig}")
    if "usuarios" in tablas:
        con_correo = db.ejecutar("SELECT count(*) AS n FROM usuarios WHERE email IS NOT NULL")[0]["n"]
        print(f"Usuarios con correo guardado: {con_correo}")


if __name__ == "__main__":
    main()
