"""Exporta TODAS las tablas de Aurora a S3 antes de apagarla (OS·79, paso M6 de
docs/os-v4/MIGRACION-DYNAMO.md).

Una carpeta con fecha en el bucket de media y un archivo por tabla, para tenerlas guardadas:
también lo que no se copió a DynamoDB (créditos, `/automatiza`, `costes`, `monedero`,
`usuarios` con `slots`, `coi_estado`, `invitaciones_solicitudes` y la app de edición).

    venv/Scripts/python tools/aurora_exportar.py --entorno dev               # ensayo
    venv/Scripts/python tools/aurora_exportar.py --entorno dev --ejecutar    # escribe en S3
    venv/Scripts/python tools/aurora_exportar.py --entorno dev --verificar   # revisa el último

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

CÓMO SE VERIFICA (`--verificar [FECHA]`, OS·79b). Antes de borrar Aurora (OS·81). Solo lee.
Sin fecha toma el respaldo más reciente. Dos pasos:
  1. Contra su manifiesto: baja cada archivo de S3 y revisa bytes, sha256, número de filas y que
     cada línea sea un objeto JSON. También que no falte ni sobre ningún archivo.
  2. Contra Aurora de hoy: la vuelve a leer igual que al exportar y compara el sha256 de cada
     tabla. Si algo cambió desde el respaldo, hay que respaldar otra vez antes de borrarla.
     `--solo-s3` se salta este paso (sirve cuando Aurora ya no existe).
Sale con código 0 solo si todo cuadra.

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
# verificar un respaldo ya escrito (--verificar)

_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z$")
_ARCHIVO = re.compile(r"^[a-z_][a-z0-9_]*\.jsonl$")


def carpeta_pedida(texto: str) -> str:
    """`2026-12-09T155234Z` o `respaldos/aurora/2026-12-09T155234Z/` → la carpeta completa.
    Cualquier otra cosa es ValueError: no se lee una clave que no sea de un respaldo."""
    t = texto.strip().strip("/")
    if t.startswith(PREFIJO):
        t = t[len(PREFIJO):]
    if not _FECHA.match(t):
        raise ValueError(f"no parece la fecha de un respaldo (AAAA-MM-DDTHHMMSSZ): {texto!r}")
    return PREFIJO + t + "/"


def _claves(s3, bucket: str, prefijo: str) -> set[str]:
    claves, token = set(), None
    while True:
        extra = {"ContinuationToken": token} if token else {}
        r = s3.list_objects_v2(Bucket=bucket, Prefix=prefijo, **extra)
        claves.update(o["Key"] for o in r.get("Contents", []))
        if not r.get("IsTruncated"):
            return claves
        token = r["NextContinuationToken"]


def ultima_carpeta(s3, bucket: str) -> str | None:
    """La carpeta de respaldo más reciente (por su fecha), o None si no hay ninguna."""
    carpetas, token = [], None
    while True:
        extra = {"ContinuationToken": token} if token else {}
        r = s3.list_objects_v2(Bucket=bucket, Prefix=PREFIJO, Delimiter="/", **extra)
        carpetas += [p["Prefix"] for p in r.get("CommonPrefixes", [])
                     if _FECHA.match(p["Prefix"][len(PREFIJO):].strip("/"))]
        if not r.get("IsTruncated"):
            return max(carpetas) if carpetas else None
        token = r["NextContinuationToken"]


def _leer(s3, bucket: str, clave: str) -> bytes:
    return s3.get_object(Bucket=bucket, Key=clave)["Body"].read()


def _revisar_archivo(cuerpo: bytes, t: dict) -> list[str]:
    """Lo que no cuadra de un archivo de tabla contra su renglón del manifiesto."""
    mal = []
    if len(cuerpo) != t["bytes"]:
        mal.append(f"{len(cuerpo)} bytes y el manifiesto dice {t['bytes']}")
    if hashlib.sha256(cuerpo).hexdigest() != t["sha256"]:
        mal.append("el sha256 no es el del manifiesto")
    if cuerpo and not cuerpo.endswith(b"\n"):
        mal.append("el archivo no termina en salto de línea (quedó cortado)")
    try:
        lineas = cuerpo.decode("utf-8").split("\n")[:-1] if cuerpo else []
    except UnicodeDecodeError:
        return mal + ["no es UTF-8"]
    if len(lineas) != t["filas"]:
        mal.append(f"{len(lineas)} filas y el manifiesto dice {t['filas']}")
    for i, linea in enumerate(lineas, 1):
        try:
            fila = json.loads(linea)
        except ValueError:
            mal.append(f"la fila {i} no es JSON")
            break
        if not isinstance(fila, dict):
            mal.append(f"la fila {i} no es un objeto")
            break
    return mal


def verificar(s3, bucket: str, carpeta: str, aviso=print) -> tuple[list[str], dict | None]:
    """Baja cada archivo del respaldo y lo compara con el manifiesto: bytes, sha256, número de
    filas y que cada línea sea un objeto JSON. Solo lee. → (problemas, manifiesto)."""
    claves = _claves(s3, bucket, carpeta)
    if carpeta + MANIFIESTO not in claves:
        if not claves:
            return [f"no hay ningún respaldo en {carpeta}"], None
        return [f"{carpeta} no tiene {MANIFIESTO}: el respaldo quedó a medias"], None
    try:
        man = json.loads(_leer(s3, bucket, carpeta + MANIFIESTO).decode("utf-8"))
        tablas = man["tablas"]
    except (ValueError, KeyError, TypeError):
        return [f"{MANIFIESTO} no se puede leer"], None

    problemas = []
    if man.get("carpeta") != carpeta:
        problemas.append(f"el manifiesto dice que es de otra carpeta ({man.get('carpeta')})")
    nombrados = {carpeta + MANIFIESTO}
    for t in tablas:
        archivo = t.get("archivo", "")
        if not _ARCHIVO.match(archivo):
            problemas.append(f"el manifiesto nombra un archivo raro: {archivo!r}")
            continue
        clave = carpeta + archivo
        nombrados.add(clave)
        if clave not in claves:
            mal = ["falta el archivo"]
        else:
            mal = _revisar_archivo(_leer(s3, bucket, clave), t)
        aviso(f"  {t['tabla']:<28} {t['filas']:>8}  {'ok' if not mal else 'NO CUADRA'}")
        problemas += [f"{t['tabla']}: {m}" for m in mal]

    sumas = {"total_tablas": len(tablas),
             "total_filas": sum(t["filas"] for t in tablas),
             "total_bytes": sum(t["bytes"] for t in tablas)}
    for campo, suma in sumas.items():
        if man.get(campo) != suma:
            problemas.append(f"{campo} dice {man.get(campo)} y las tablas suman {suma}")
    sobran = claves - nombrados
    if sobran:
        problemas.append(f"{len(sobran)} archivos en la carpeta que el manifiesto no nombra")
    return problemas, man


def comparar_con_aurora(manifiesto: dict, archivos: list[tuple[str, bytes]]) -> list[str]:
    """Lo que cambió entre el respaldo y una lectura de Aurora de hoy (`armar` sobre
    `leer_todo`). Vacío = Aurora sigue igual, byte por byte, a lo que se guardó."""
    hoy = {nombre: cuerpo for nombre, cuerpo in archivos}
    antes = {t["archivo"]: t for t in manifiesto["tablas"]}
    cambios = []
    for nombre in sorted(set(antes) | set(hoy)):
        tabla = nombre.removesuffix(".jsonl")
        if nombre not in hoy:
            cambios.append(f"{tabla}: está en el respaldo y ya no en Aurora")
        elif nombre not in antes:
            cambios.append(f"{tabla}: está en Aurora y no en el respaldo")
        elif hashlib.sha256(hoy[nombre]).hexdigest() != antes[nombre]["sha256"]:
            filas_hoy = hoy[nombre].count(b"\n")
            cambios.append(f"{tabla}: cambió ({antes[nombre]['filas']} filas en el respaldo, "
                           f"{filas_hoy} hoy)")
    return cambios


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
    ap.add_argument("--verificar", nargs="?", const="ultimo", metavar="FECHA",
                    help="revisa un respaldo ya escrito (por omisión, el más reciente) contra su "
                         "manifiesto y contra Aurora de hoy. Solo lee")
    ap.add_argument("--solo-s3", action="store_true",
                    help="con --verificar: no compara contra Aurora (p. ej. si ya se borró)")
    ap.add_argument("--database", default=os.getenv("DB_NAME", "media"))
    args = ap.parse_args()
    if args.verificar and args.ejecutar:
        ap.error("--verificar solo lee: no va junto con --ejecutar")
    if args.solo_s3 and not args.verificar:
        ap.error("--solo-s3 va con --verificar")
    if args.ejecutar and args.entorno == "prod":
        ap.error("con prod solo se ensaya: la regla es desplegar y escribir solo en dev. "
                 "La exportación de prod va con M6, cuando el dueño lo pida.")
    carpeta_v = None
    if args.verificar and args.verificar != "ultimo":
        try:
            carpeta_v = carpeta_pedida(args.verificar)
        except ValueError as err:
            ap.error(str(err))

    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    entorno = {"dev": entornos.DEV, "prod": entornos.PROD}[args.entorno]
    bucket = outputs(boto3.client("cloudformation"), stacks_de(entorno)["media"])["BucketName"]

    if args.verificar:
        s3 = boto3.client("s3")
        carpeta_v = carpeta_v or ultima_carpeta(s3, bucket)
        if carpeta_v is None:
            print(f"No hay ningún respaldo en {PREFIJO} del bucket de media de {args.entorno}.")
            sys.exit(1)
        print(f"Verificar respaldo · {args.entorno} · {carpeta_v} (solo lee)\n", flush=True)
        print(f"  {'tabla':<28} {'filas':>8}")
        problemas, man = verificar(s3, bucket, carpeta_v, aviso=lambda t: print(t, flush=True))
        if man is not None:
            print(f"\n{man['total_tablas']} tablas · {man['total_filas']} filas · "
                  f"{man['total_bytes'] / 1e6:.1f} MB · generado {man.get('generado', '?')}")
        if problemas:
            print("\nEL RESPALDO NO CUADRA:\n  - " + "\n  - ".join(problemas))
            sys.exit(1)
        print("\nEl respaldo está completo: cada archivo cuadra con su manifiesto.")
        if args.solo_s3:
            return
        cluster_arn, secret_arn = _arns_de_stack(STACK_AURORA[args.entorno])
        os.environ["DB_CLUSTER_ARN"] = cluster_arn
        os.environ["DB_SECRET_ARN"] = secret_arn
        os.environ["DB_NAME"] = args.database
        from pipeline import db
        print("\nContra Aurora de hoy (solo lee):", flush=True)
        _despertar(db.ejecutar, "SELECT 1 AS uno", lambda t: print(t, flush=True))
        try:
            datos = leer_todo(db.ejecutar, aviso=lambda _t: None)
        except ExportacionNoCuadra as err:
            print(f"NO SE PUDO COMPARAR: {err}. Algo está escribiendo en Aurora.")
            sys.exit(1)
        archivos, _ = armar(datos, generado=datetime.now(timezone.utc), entorno=args.entorno,
                            base=args.database, cluster="", esperadas_=set(datos))
        cambios = comparar_con_aurora(man, archivos)
        if cambios:
            print("AURORA CAMBIÓ DESDE EL RESPALDO:\n  - " + "\n  - ".join(cambios)
                  + "\nHaz otro respaldo (--ejecutar) antes de borrarla.")
            sys.exit(1)
        print("VERIFICADO: Aurora de hoy es igual, byte por byte, a lo que guarda el respaldo.")
        return

    cluster_arn, secret_arn = _arns_de_stack(STACK_AURORA[args.entorno])
    os.environ["DB_CLUSTER_ARN"] = cluster_arn
    os.environ["DB_SECRET_ARN"] = secret_arn
    os.environ["DB_NAME"] = args.database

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
