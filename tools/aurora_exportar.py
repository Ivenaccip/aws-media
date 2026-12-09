"""Exporta TODAS las tablas de Aurora a S3 antes de apagarla (OS·79, paso M6 de
docs/os-v4/MIGRACION-DYNAMO.md).

Una carpeta con fecha en el bucket de media y un archivo por tabla, para tenerlas guardadas:
también lo que no se copió a DynamoDB (créditos, `/automatiza`, `costes`, `monedero`,
`usuarios` con `slots`, `coi_estado`, `invitaciones_solicitudes` y la app de edición).

    venv/Scripts/python tools/aurora_exportar.py --entorno dev               # ensayo
    venv/Scripts/python tools/aurora_exportar.py --entorno dev --ejecutar    # escribe en S3

Corre desde la máquina del dueño, desde la raíz del repo. Los ARNs de Aurora salen de los
outputs del stack de la base del entorno y el bucket, del stack de media. Dev se auto-pausa: la
primera consulta puede tardar 1–2 min en despertar.

CÓMO LEE. Solo SELECT: no escribe, no borra y no cambia el esquema de Aurora. Cada fila sale
como `to_jsonb(fila)::text`, el JSON que arma el propio Postgres (fechas con su zona, jsonb
tal cual, números sin redondear), así el archivo no depende de cómo se habló con la base. Las
páginas van en el orden de la llave primaria. Una fila que no cabe en una respuesta del Data
API (1 MB) se lee en trozos.

CÓMO ESCRIBE. Primero lee TODO y cuenta cada tabla antes y después: si algo cambió mientras se
leía, o una tabla no da las filas que dijo su `count(*)`, no escribe nada. En S3 nada se borra,
así que una carpeta a medias se quedaría para siempre. Si todo cuadra, sube un `.jsonl` por
tabla (una fila por línea, también las vacías) y al final `manifiesto.json`: filas, bytes,
sha256, llave y columnas de cada tabla. Una carpeta sin manifiesto no está completa. Cada
archivo va con `IfNoneMatch="*"`: S3 se niega a pisar una clave que ya existe.

    respaldos/aurora/<AAAA-MM-DDTHHMMSSZ>/<tabla>.jsonl
    respaldos/aurora/<AAAA-MM-DDTHHMMSSZ>/manifiesto.json

`respaldos/` no lo sirve el CDN (`pipeline/media_rutas.py`). En pantalla solo salen conteos:
ni filas, ni correos, ni ARNs.

PROD. Con `--entorno prod` solo se ensaya (lee y cuenta): la regla del dueño es desplegar y
escribir solo en dev. La exportación de prod va con M6, cuando el dueño lo pida.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import pipeline.config  # noqa: E402,F401 — carga el .env (credenciales y región)

PREFIJO = "respaldos/aurora/"
MANIFIESTO = "manifiesto.json"
_NOMBRE = re.compile(r"^[a-z_][a-z0-9_]*$")   # tablas y columnas van interpoladas en el SQL
_PAGINA = 500        # filas por consulta, de inicio
_TROZO = 200_000     # caracteres por trozo de una fila enorme (≤ 800 KB aun con 4 bytes c/u)


class ExportacionNoCuadra(RuntimeError):
    """Lo leído no coincide con lo que la base dice tener: no se escribe nada."""


# ---------------------------------------------------------------------------
# leer Aurora

def _respuesta_grande(err: Exception) -> bool:
    """El Data API corta las respuestas de más de 1 MB con este error."""
    texto = f"{type(err).__name__} {err}".lower()
    return "response size" in texto or "too large" in texto


def _ident(nombre: str) -> str:
    if not _NOMBRE.match(nombre):
        raise ValueError(f"nombre raro en el esquema, no se interpola: {nombre!r}")
    return f'"{nombre}"'


def tablas_de(ejecutar) -> list[str]:
    return [f["table_name"] for f in ejecutar(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name")]


def columnas_de(ejecutar, tabla: str) -> list[dict]:
    return [{"nombre": f["column_name"], "tipo": f["data_type"]} for f in ejecutar(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t ORDER BY ordinal_position",
        {"t": tabla})]


def llave_de(ejecutar, tabla: str) -> list[str]:
    """Las columnas de la llave primaria, en su orden. Vacío si la tabla no tiene."""
    return [f["col"] for f in ejecutar(
        "SELECT a.attname AS col FROM pg_index i "
        "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = (:t)::regclass AND i.indisprimary "
        "ORDER BY array_position(i.indkey::int2[], a.attnum)", {"t": tabla})]


def contar(ejecutar, tabla: str) -> int:
    return int(ejecutar(f"SELECT count(*) AS n FROM {_ident(tabla)}")[0]["n"])


def _fila_en_trozos(ejecutar, desde: str, orden: str, offset: int) -> str:
    sql = (f"SELECT substr(x.f, :i, :k) AS trozo, length(x.f) AS largo FROM "
           f"(SELECT to_jsonb(t)::text AS f {desde} ORDER BY {orden} LIMIT 1 OFFSET :o) x")
    partes, i = [], 1
    while True:
        r = ejecutar(sql, {"i": i, "k": _TROZO, "o": offset})
        if not r:
            raise ExportacionNoCuadra("una fila desapareció mientras se leía en trozos")
        partes.append(r[0]["trozo"] or "")
        i += _TROZO
        if i > int(r[0]["largo"]):
            return "".join(partes)


def leer_tabla(ejecutar, tabla: str, llave: list[str]) -> list[str]:
    """Cada fila como el texto JSON que da Postgres, en el orden de la llave. Sin llave, en el
    orden del propio texto: igual de estable, porque dos filas idénticas dan lo mismo."""
    desde = f"FROM {_ident(tabla)} t"
    orden = ", ".join(f"t.{_ident(c)}" for c in llave) if llave else "to_jsonb(t)::text"
    sql = f"SELECT to_jsonb(t)::text AS fila {desde} ORDER BY {orden} LIMIT :n OFFSET :o"
    filas: list[str] = []
    n = _PAGINA
    while True:
        try:
            pagina = ejecutar(sql, {"n": n, "o": len(filas)})
        except Exception as err:  # noqa: BLE001 — solo se atrapa el «respuesta muy grande»
            if not _respuesta_grande(err):
                raise
            if n > 1:
                n //= 2
                continue
            filas.append(_fila_en_trozos(ejecutar, desde, orden, len(filas)))
            continue
        filas.extend(f["fila"] for f in pagina)
        if len(pagina) < n:
            return filas
        n = min(_PAGINA, n * 2)


def esperadas() -> set[str]:
    """Las tablas que crea `pipeline/db.py` (las 26 del documento)."""
    from pipeline import db
    return {m.group(1) for s in db.ESQUEMA
            if (m := re.match(r"\s*CREATE TABLE IF NOT EXISTS (\w+)", s))}


def leer_todo(ejecutar, aviso=print) -> dict:
    """Lee todas las tablas y comprueba que cuadren. Devuelve {tabla: {...}} o lanza
    `ExportacionNoCuadra`."""
    tablas = tablas_de(ejecutar)
    raras = [t for t in tablas if not _NOMBRE.match(t)]
    if raras:
        raise ExportacionNoCuadra(f"{len(raras)} tablas con nombre raro: no se exporta a medias")
    antes = {t: contar(ejecutar, t) for t in tablas}
    datos: dict[str, dict] = {}
    for t in tablas:
        llave = llave_de(ejecutar, t)
        filas = leer_tabla(ejecutar, t, llave)
        for linea in filas:
            json.loads(linea)        # si una fila llegó cortada, aquí truena
        datos[t] = {"filas": filas, "llave": llave, "columnas": columnas_de(ejecutar, t)}
        aviso(f"  {t:<28} {len(filas):>8}")
    despues = {t: contar(ejecutar, t) for t in tablas_de(ejecutar)}
    problemas = []
    if set(despues) != set(antes):
        problemas.append("la lista de tablas cambió mientras se leía")
    for t in tablas:
        leidas = len(datos[t]["filas"])
        if not (antes[t] == leidas == despues.get(t)):
            problemas.append(f"{t}: count(*) {antes[t]} antes y {despues.get(t)} después, "
                             f"se leyeron {leidas}")
    if problemas:
        raise ExportacionNoCuadra("; ".join(problemas))
    return datos


# ---------------------------------------------------------------------------
# armar los archivos

def carpeta_de(generado: datetime) -> str:
    return PREFIJO + generado.astimezone(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ") + "/"


def armar(datos: dict, *, generado: datetime, entorno: str, base: str, cluster: str,
          esperadas_: set[str]) -> tuple[list[tuple[str, bytes]], dict]:
    """→ ([(nombre de archivo, contenido)], manifiesto). Los archivos de tabla en orden
    alfabético; el manifiesto aparte, porque se sube al final."""
    archivos, resumen = [], []
    for t in sorted(datos):
        d = datos[t]
        cuerpo = "".join(linea + "\n" for linea in d["filas"]).encode("utf-8")
        nombre = f"{t}.jsonl"
        archivos.append((nombre, cuerpo))
        resumen.append({"tabla": t, "archivo": nombre, "filas": len(d["filas"]),
                        "bytes": len(cuerpo), "sha256": hashlib.sha256(cuerpo).hexdigest(),
                        "llave": d["llave"], "columnas": d["columnas"]})
    manifiesto = {
        "que": "Exportación de Aurora antes de apagarla (OS·79, M6 de MIGRACION-DYNAMO.md)",
        "entorno": entorno,
        "base": base,
        "cluster": cluster,
        "generado": generado.astimezone(timezone.utc).isoformat(),
        "carpeta": carpeta_de(generado),
        "formato": ("JSON Lines: una fila por línea, el to_jsonb(fila) de Postgres tal cual, "
                    "en el orden de la llave primaria"),
        "total_tablas": len(resumen),
        "total_filas": sum(r["filas"] for r in resumen),
        "total_bytes": sum(r["bytes"] for r in resumen),
        "faltan_del_esquema": sorted(esperadas_ - set(datos)),
        "fuera_del_esquema": sorted(set(datos) - esperadas_),
        "tablas": resumen,
    }
    return archivos, manifiesto


def escribir(s3, bucket: str, carpeta: str, archivos, manifiesto: dict) -> list[str]:
    """Sube cada tabla y al final el manifiesto, todos con `IfNoneMatch="*"`."""
    claves = []
    for nombre, cuerpo in archivos:
        clave = carpeta + nombre
        s3.put_object(Bucket=bucket, Key=clave, Body=cuerpo, IfNoneMatch="*",
                      ContentType="application/x-ndjson; charset=utf-8")
        claves.append(clave)
    clave = carpeta + MANIFIESTO
    s3.put_object(Bucket=bucket, Key=clave, IfNoneMatch="*",
                  Body=json.dumps(manifiesto, ensure_ascii=False, indent=1).encode("utf-8"),
                  ContentType="application/json; charset=utf-8")
    claves.append(clave)
    return claves


def resumen_en_pantalla(manifiesto: dict) -> str:
    m = manifiesto
    lineas = [f"\n{m['total_tablas']} tablas · {m['total_filas']} filas · "
              f"{m['total_bytes'] / 1e6:.1f} MB"]
    if m["total_tablas"] != 26:
        lineas.append(f"Ojo: el documento habla de 26 tablas y esta base tiene {m['total_tablas']}.")
    if m["faltan_del_esquema"]:
        lineas.append("En pipeline/db.py pero no en esta base: " + ", ".join(m["faltan_del_esquema"]))
    if m["fuera_del_esquema"]:
        lineas.append("En esta base pero no en pipeline/db.py (se exportan igual): "
                      + ", ".join(m["fuera_del_esquema"]))
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# AWS (solo en `main`; las pruebas usan las funciones de arriba)

def main() -> None:
    import boto3

    from infra import entornos
    from tools.aurora_a_dynamo import STACK_AURORA, _despertar, _arns_de_stack
    from tools.env_local import outputs, stacks_de

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entorno", required=True, choices=("dev", "prod"))
    ap.add_argument("--ejecutar", action="store_true",
                    help="escribe la exportación en S3 (sin esto, solo lee y cuenta)")
    ap.add_argument("--database", default=os.getenv("DB_NAME", "media"))
    args = ap.parse_args()
    if args.ejecutar and args.entorno == "prod":
        ap.error("con prod solo se ensaya: la regla es desplegar y escribir solo en dev. "
                 "La exportación de prod va con M6, cuando el dueño lo pida.")

    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    entorno = {"dev": entornos.DEV, "prod": entornos.PROD}[args.entorno]
    cluster_arn, secret_arn = _arns_de_stack(STACK_AURORA[args.entorno])
    os.environ["DB_CLUSTER_ARN"] = cluster_arn
    os.environ["DB_SECRET_ARN"] = secret_arn
    os.environ["DB_NAME"] = args.database
    bucket = outputs(boto3.client("cloudformation"), stacks_de(entorno)["media"])["BucketName"]

    from pipeline import db

    cluster = cluster_arn.rsplit(":", 1)[-1]
    print(f"Exportar Aurora · {args.entorno} · base {args.database} (solo lee) → bucket de media "
          f"· {'ESCRIBE' if args.ejecutar else 'ensayo'}\n", flush=True)
    _despertar(db.ejecutar, "SELECT 1 AS uno", lambda t: print(t, flush=True))
    generado = datetime.now(timezone.utc)
    print(f"  {'tabla':<28} {'filas':>8}")
    try:
        datos = leer_todo(db.ejecutar, aviso=lambda t: print(t, flush=True))
    except ExportacionNoCuadra as err:
        print(f"\nNO SE EXPORTÓ: {err}.\nAlgo escribió en Aurora mientras se leía, o una lectura "
              "quedó corta. Vuelve a correrlo cuando nada la esté usando.")
        sys.exit(1)

    archivos, manifiesto = armar(datos, generado=generado, entorno=args.entorno,
                                 base=args.database, cluster=cluster, esperadas_=esperadas())
    print(resumen_en_pantalla(manifiesto))
    carpeta = carpeta_de(generado)
    if not args.ejecutar:
        print(f"\nEnsayo: se leyó todo y cuadra, pero no se escribió nada. Con --ejecutar se "
              f"guarda en {carpeta}")
        return
    claves = escribir(boto3.client("s3"), bucket, carpeta, archivos, manifiesto)
    print(f"\nEscrito en el bucket de media: {len(claves)} archivos en {carpeta} "
          f"(el último, {MANIFIESTO}).")


if __name__ == "__main__":
    main()
