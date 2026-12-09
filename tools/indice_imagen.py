"""OS·74 — índice en S3 de lo que se creó con Imagen y la Copiadora de estilos (D-M3, D·8).

Imagen y la Copiadora se apagan con los créditos (OS·45). Lo que los miembros hicieron ya vive en
el bucket de media, por su sub de Cognito, y el bucket tiene RETAIN y versionado. Lo que faltaba es
poder encontrar lo de UNA persona sin Aurora: este índice dice, por archivo, de quién es (sub y
correo), qué es, dónde está, de cuándo es y cuánto pesa.

    venv/Scripts/python tools/indice_imagen.py --entorno dev             (ensayo: solo cuenta)
    venv/Scripts/python tools/indice_imagen.py --entorno dev --ejecutar  (escribe el índice)

Qué entra (solo la versión vigente de cada archivo):

    imagenes/<sub>/<archivo>                     imagen       creadas y editadas con Imagen
    usuarios/<sub>/clips/<id>.mp4                clip         clips de video
    usuarios/<sub>/clips/<id>.json               clip_datos   sus datos
    usuarios/<sub>/imagenes-pedidos/<id>.json    pedido       pedidos en segundo plano
    usuarios/<sub>/estilos/<archivo>             estilo       perfiles de la Copiadora

Con `--ejecutar` escribe DOS objetos nuevos, con la fecha en el nombre, y no toca nada más:

    indices/imagen/<AAAA-MM-DDTHHMMSSZ>.json     el índice completo (resumen + archivos)
    indices/imagen/<AAAA-MM-DDTHHMMSSZ>.csv      los archivos, para abrirlo en una hoja

`indices/` está CERRADO al CDN (no está en `media_rutas.SERVIBLES_CDN`): el índice lleva correos y
solo se lee con las credenciales de AWS. Nada se borra ni se sobrescribe.

De dónde sale el correo: del pool de Cognito del entorno (sub → email), y si un sub ya no está en
el pool (cuenta borrada), de la fila del miembro en DynamoDB (índice `por_sub`), si las tablas del
OS existen. Si no aparece en ninguno, va sin correo y se cuenta aparte.

En pantalla salen solo conteos: ni correos ni subs. Regla del dueño (9 dic 2026): solo dev. Con
`--entorno prod` corre en ensayo (solo lee) y se niega a escribir.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

if hasattr(sys.stdout, "reconfigure"):          # consola cp1252 en Windows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREFIJO_INDICE = "indices/imagen/"
COLUMNAS = ("sub", "correo", "tipo", "clave", "fecha", "bytes")
TIPOS = ("imagen", "clip", "clip_datos", "pedido", "estilo")
# Lo que se lista del bucket: nada fuera de estos prefijos se lee.
PREFIJOS = ("imagenes/", "usuarios/")

_IMAGEN = re.compile(r"imagenes/(?P<sub>[^/]+)/[^/]+")
_USUARIO = re.compile(r"usuarios/(?P<sub>[^/]+)/(?P<seccion>clips|imagenes-pedidos|estilos)/.+")


def clasificar(clave: str) -> tuple[str, str] | None:
    """(sub, tipo) de una clave del bucket, o None si no es algo de Imagen o de la Copiadora."""
    if clave.endswith("/"):
        return None                                      # «carpetas» vacías de la consola
    m = _IMAGEN.fullmatch(clave)
    if m:
        return m["sub"], "imagen"
    m = _USUARIO.fullmatch(clave)
    if not m:
        return None
    seccion = m["seccion"]
    if seccion == "clips":
        if clave.endswith(".mp4"):
            return m["sub"], "clip"
        if clave.endswith(".json"):
            return m["sub"], "clip_datos"
        return None
    if seccion == "imagenes-pedidos":
        return (m["sub"], "pedido") if clave.endswith(".json") else None
    return m["sub"], "estilo"


def _fecha(valor) -> str:
    if isinstance(valor, datetime):
        if valor.tzinfo is None:
            valor = valor.replace(tzinfo=timezone.utc)
        return valor.astimezone(timezone.utc).isoformat()
    return str(valor)


def armar(objetos, correos: dict[str, str], *, generado: datetime, entorno: str,
          bucket: str) -> dict:
    """El índice a partir de los objetos del bucket ({Key, LastModified, Size}) y sub → correo.

    Los archivos van ordenados por correo (los sin correo al final), sub, tipo y clave, para que
    lo de una persona quede junto."""
    archivos = []
    for o in objetos:
        quien = clasificar(o["Key"])
        if quien is None:
            continue
        sub, tipo = quien
        archivos.append({"sub": sub, "correo": correos.get(sub), "tipo": tipo, "clave": o["Key"],
                         "fecha": _fecha(o["LastModified"]), "bytes": int(o["Size"])})
    archivos.sort(key=lambda a: (a["correo"] is None, a["correo"] or "", a["sub"], a["tipo"],
                                 a["clave"]))
    por_tipo = {t: {"archivos": 0, "bytes": 0} for t in TIPOS}
    for a in archivos:
        por_tipo[a["tipo"]]["archivos"] += 1
        por_tipo[a["tipo"]]["bytes"] += a["bytes"]
    subs = {a["sub"] for a in archivos}
    sin_correo = {a["sub"] for a in archivos if a["correo"] is None}
    return {
        "generado": generado.astimezone(timezone.utc).isoformat(),
        "entorno": entorno, "bucket": bucket,
        "resumen": {"archivos": len(archivos), "bytes": sum(a["bytes"] for a in archivos),
                    "miembros": len(subs), "miembros_sin_correo": len(sin_correo),
                    "por_tipo": por_tipo},
        "archivos": archivos,
    }


def a_csv(indice: dict) -> str:
    salida = io.StringIO()
    w = csv.DictWriter(salida, fieldnames=COLUMNAS, lineterminator="\n")
    w.writeheader()
    for a in indice["archivos"]:
        w.writerow({**a, "correo": a["correo"] or ""})
    return salida.getvalue()


def nombre_base(generado: datetime) -> str:
    return PREFIJO_INDICE + generado.astimezone(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")


def escribir(s3, bucket: str, indice: dict, generado: datetime) -> list[str]:
    """Sube el .json y el .csv. Cada uno con `IfNoneMatch="*"`: si ya existiera esa clave, S3 se
    niega en vez de pisarla."""
    base = nombre_base(generado)
    cuerpos = ((base + ".json", json.dumps(indice, ensure_ascii=False, indent=1),
                "application/json"),
               (base + ".csv", a_csv(indice), "text/csv"))
    for clave, cuerpo, tipo in cuerpos:
        s3.put_object(Bucket=bucket, Key=clave, Body=cuerpo.encode("utf-8"),
                      ContentType=f"{tipo}; charset=utf-8", IfNoneMatch="*")
    return [c for c, _, _ in cuerpos]


def resumen_en_pantalla(indice: dict) -> str:
    r = indice["resumen"]
    lineas = [f"\n{'Tipo':<12} {'Archivos':>9} {'MB':>10}"]
    for tipo, t in r["por_tipo"].items():
        lineas.append(f"  {tipo:<10} {t['archivos']:>9} {t['bytes'] / 1e6:>10.1f}")
    lineas.append(f"  {'TOTAL':<10} {r['archivos']:>9} {r['bytes'] / 1e6:>10.1f}")
    lineas.append(f"\nMiembros con algo guardado: {r['miembros']} "
                  f"(sin correo encontrado: {r['miembros_sin_correo']})")
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# AWS (solo en `main`; las pruebas usan las funciones de arriba)

def _listar(s3, bucket: str):
    pag = s3.get_paginator("list_objects_v2")
    for prefijo in PREFIJOS:
        for pagina in pag.paginate(Bucket=bucket, Prefix=prefijo):
            yield from pagina.get("Contents", [])


def _correos_cognito(idp, pool_id: str) -> dict[str, str]:
    correos: dict[str, str] = {}
    for pagina in idp.get_paginator("list_users").paginate(UserPoolId=pool_id):
        for u in pagina.get("Users", []):
            attrs = {a["Name"]: a["Value"] for a in u.get("Attributes", [])}
            if attrs.get("sub") and attrs.get("email"):
                correos[attrs["sub"]] = attrs["email"].strip().lower()
    return correos


def _correos_dynamo(subs: set[str]) -> dict[str, str]:
    """Los que faltan, por la fila del miembro. Si las tablas del OS no existen, nada."""
    if not subs:
        return {}
    try:
        from pipeline.dynamo import panel
        return {s: q["correo"] for s, q in panel.correos_de(subs).items()}
    except Exception as err:  # noqa: BLE001 — prod hoy no tiene tablas del OS
        print(f"(sin la tabla de miembros: {type(err).__name__}; esos van sin correo)")
        return {}


def main() -> None:
    import boto3

    from tools.aurora_a_dynamo import prefijo_de
    from tools.env_local import outputs, stacks_de
    from infra import entornos

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entorno", required=True, choices=("dev", "prod"))
    ap.add_argument("--ejecutar", action="store_true",
                    help="escribe el índice en S3 (sin esto, solo cuenta)")
    args = ap.parse_args()
    if args.ejecutar and args.entorno == "prod":
        ap.error("con prod solo se lee: la regla es desplegar y escribir solo en dev. "
                 "Pregúntale al dueño antes de escribir en prod.")

    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    entorno = {"dev": entornos.DEV, "prod": entornos.PROD}[args.entorno]
    cfn = boto3.client("cloudformation")
    stacks = stacks_de(entorno)
    bucket = outputs(cfn, stacks["media"])["BucketName"]
    pool_id = outputs(cfn, stacks["api"])["UserPoolId"]
    idp = boto3.client("cognito-idp", region_name=pool_id.split("_")[0])
    real = idp.describe_user_pool(UserPoolId=pool_id)["UserPool"]["Name"]
    if real != entorno.pool:
        raise SystemExit(f"El stack {stacks['api']} habla con el pool {real!r}, pero "
                         f"infra/entornos.py dice {entorno.pool!r}. No sigo.")

    s3 = boto3.client("s3")
    generado = datetime.now(timezone.utc)
    objetos = list(_listar(s3, bucket))
    correos = _correos_cognito(idp, pool_id)
    faltan = {c[0] for o in objetos if (c := clasificar(o["Key"])) and c[0] not in correos}
    if faltan:
        os.environ["OS_TABLAS"] = prefijo_de(args.entorno)
        correos.update(_correos_dynamo(faltan))

    indice = armar(objetos, correos, generado=generado, entorno=args.entorno, bucket=bucket)
    print(f"Índice de Imagen y la Copiadora · {args.entorno} · bucket de media")
    print(resumen_en_pantalla(indice))
    if not args.ejecutar:
        print("\nEnsayo: no se escribió nada. Con --ejecutar se guarda en "
              f"{nombre_base(generado)}.json y .csv")
        return
    claves = escribir(s3, bucket, indice, generado)
    print("\nEscrito en el bucket de media:\n  " + "\n  ".join(claves))


if __name__ == "__main__":
    main()
