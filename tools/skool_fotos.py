#!/usr/bin/env python3
"""Las fotos de Skool de cada miembro (docs/os-v4/SKOOL-FOTOS.md). Lo corre el dueño.

    python tools/skool_fotos.py sesion                 # sube la sesión de la cuenta secundaria
    python tools/skool_fotos.py probar                 # ¿Skool nos deja leer? No guarda fotos
    python tools/skool_fotos.py sincronizar            # la carga completa (5 a 10 min)
    python tools/skool_fotos.py estado                 # cómo quedó la última corrida
    python tools/skool_fotos.py importar ARCHIVO       # con el archivo de tools/skool_lector.js
    python tools/skool_fotos.py unir CORREO ID         # liga a mano a quien quedó dudoso
    python tools/skool_fotos.py soltar CORREO          # le quita su id (para deshacer un cruce)
    python tools/skool_fotos.py quitar CORREO          # borra su foto y no se vuelve a traer
    python tools/skool_fotos.py mostrar CORREO         # deshace «quitar»

Todo va a dev; `--entorno prod` pide teclear PROD. `importar` ensaya: no escribe sin `--confirmar`.
La sesión se escribe a ciegas (no se ve ni queda en el historial) y va directo a Parameter Store.
Imprime cuentas; solo `importar --ver-dudosas` enseña nombres, en tu pantalla.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "infra"))

import entornos  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):      # Git Bash en Windows: sin esto truena con los acentos
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STACKS = {"dev": "aws-media-jobs-dev", "prod": "aws-media-jobs"}
STACKS_MEDIA = {"dev": "aws-media-media-dev", "prod": "aws-media-media"}
MOTIVOS = {
    "sesion_vencida": "la sesión venció o no está: entra a Skool con la cuenta secundaria y corre `sesion`",
    "bloqueado": "Skool no deja leer desde nuestro servidor: usa tools/skool_lector.js e `importar`",
    "sin_acceso": "esa cuenta no ve la lista de miembros: revisa que administre la comunidad",
    "formato": "Skool cambió su página: hay que ajustar pipeline/skool_lista.py",
    "falla": "Skool no contestó bien: inténtalo más tarde",
}


def entorno_de(nombre: str) -> entornos.Entorno:
    return entornos.PROD if nombre == "prod" else entornos.DEV


def funcion(nombre: str) -> str:
    """El nombre de la Lambda, de la salida `SkoolFotosFuncion` de su stack."""
    import boto3
    stack = boto3.client("cloudformation").describe_stacks(StackName=STACKS[nombre])["Stacks"][0]
    for salida in stack.get("Outputs", []):
        if salida["OutputKey"] == "SkoolFotosFuncion":
            return salida["OutputValue"]
    raise SystemExit(f"{STACKS[nombre]} no tiene el servicio de fotos: falta desplegarlo "
                     "(y `skool_fotos=True` en infra/entornos.py).")


def bucket_de(nombre: str) -> str:
    """Del stack de media, no del servicio: `quitar` tiene que servir también con el servicio apagado."""
    import boto3
    stack = boto3.client("cloudformation").describe_stacks(StackName=STACKS_MEDIA[nombre])["Stacks"][0]
    return next(x["OutputValue"] for x in stack["Outputs"] if x["OutputKey"] == "BucketName")


def invocar(nombre: str, accion: str) -> dict:
    import boto3
    from botocore.config import Config
    cliente = boto3.client("lambda", config=Config(read_timeout=910, retries={"total_max_attempts": 1}))
    r = cliente.invoke(FunctionName=funcion(nombre), Payload=json.dumps({"accion": accion}).encode())
    cuerpo = json.loads(r["Payload"].read() or b"{}")
    if r.get("FunctionError"):
        raise SystemExit(f"El servicio falló ({cuerpo.get('errorType', 'sin detalle')}). "
                         "El detalle está en los logs del worker.")
    return cuerpo


def decir(r: dict) -> int:
    for k, v in r.items():
        if k != "error" and v is not None:
            print(f"  {k}: {v}")
    if r.get("pendientes"):
        print("Se acabó el tiempo: vuelve a correrlo y sigue donde iba.")
    if r.get("detenida"):
        print("Se detuvo: varias fotos seguidas no se pudieron bajar.")
    if r.get("error"):
        print(f"Se detuvo: {MOTIVOS.get(r['error'], r['error'])}.")
        return 1
    if r.get("completa") is False:
        print("Ojo: Skool dio menos personas de las que dice tener. A las que faltan no se les quita nada."
              if r.get("total") is not None else "Skool no dijo cuántas personas hay: puede faltar gente.")
    return 0


def subir_sesion(nombre: str) -> int:
    e = entorno_de(nombre)
    print("La cookie `auth_token` de la cuenta SECUNDARIA: Chrome → F12 → Application → Cookies → "
          "https://www.skool.com → auth_token → Value.")
    valor = getpass.getpass("Pégala aquí (no se va a ver): ").strip()
    if len(valor) < 20 or re.search(r"[\s;,]", valor):
        print("Eso no parece la cookie: no se subió nada.")
        return 1
    import boto3
    boto3.client("ssm").put_parameter(Name=f"{e.ssm_skool}/auth_token", Value=valor,
                                      Type="SecureString", Overwrite=True)
    print("Sesión guardada. Sigue: python tools/skool_fotos.py probar"
          + (" --entorno prod" if e.es_prod else ""))
    return 0


def importar(nombre: str, archivo: Path, confirmar: bool, ver_dudosas: bool) -> int:
    from pipeline import skool_fotos as sf
    from pipeline import skool_lista as sl
    from pipeline.dynamo import skool_fotos as dyn
    try:
        lectura = sl.de_archivo(json.loads(archivo.read_text(encoding="utf-8")))
    except (OSError, ValueError, sl.LecturaError):
        print("No se pudo leer: ¿es el skool-miembros.json que bajó tools/skool_lector.js?")
        return 2
    enlace = sf.enlazar(dyn.filas(), lectura.personas)
    print(f"En el archivo: {len(lectura.personas)} personas"
          + (f" de {lectura.total}" if lectura.total is not None else ""))
    print(f"  ligadas: {len(enlace.pares)} "
          + " · ".join(f"{k}: {v}" for k, v in sorted(Counter(c for _, _, c in enlace.pares).items())))
    print(f"  dudosas (se quedan con iniciales): {len(enlace.dudosos)}")
    print(f"  nuestras que no salieron en Skool: {enlace.sin_persona}")
    print(f"  de Skool que no tenemos: {enlace.sin_fila}")
    if ver_dudosas:
        for fila, personas in enlace.dudosos:
            print(f"\n{fila.get('nombre') or '(sin nombre)'} · {fila['pk']} · "
                  f"entró {str(fila.get('ingreso') or fila.get('skool_entro') or '¿?')[:10]}")
            for p in personas:
                print(f"    {p.uid} · {p.nombre} · entró {p.entro.date() if p.entro else '¿?'}")
    if not confirmar:
        print("\nEs un ensayo: no se escribió nada. Para escribir, agrega --confirmar.")
        return 0
    import boto3
    hecho = sf.aplicar(enlace, s3=boto3.client("s3"), bucket=bucket_de(nombre))
    r = {"leidas": len(lectura.personas), "total": lectura.total, "completa": lectura.completa,
         "ligadas": len(enlace.pares), "dudosas": len(enlace.dudosos), **hecho}
    # importar no toca la lista de Skool: si el servicio estaba en pausa, sigue en pausa
    dyn.guardar_estado("importar", r, pausa=dyn.estado().get("pausa"))
    print()
    return decir(r)


def borrar_del_bucket(bucket: str, key: str) -> int:
    """El bucket guarda versiones: se borran todas las de ESA key."""
    import boto3
    s3, n = boto3.client("s3"), 0
    for pagina in s3.get_paginator("list_object_versions").paginate(Bucket=bucket, Prefix=key):
        for v in pagina.get("Versions", []) + pagina.get("DeleteMarkers", []):
            if v["Key"] == key:
                s3.delete_object(Bucket=bucket, Key=key, VersionId=v["VersionId"])
                n += 1
    return n


def quitar(nombre: str, correo: str) -> int:
    from pipeline.dynamo import skool_fotos as dyn
    if not dyn.ocultar(correo):
        print("No hay nadie con ese correo.")
        return 1
    if key := dyn.key_de(correo):
        borrar_del_bucket(bucket_de(nombre), key)
    print("Listo: ya no tiene foto y no se vuelve a traer. En unos 30 segundos deja de salir. "
          "Si había una sincronización o una importación en marcha, repite esta orden cuando termine.")
    return 0


def sin_foto(nombre: str, correo: str) -> bool:
    """Deja de enseñar la foto que tenía y borra el archivo. Va antes de cambiar su id: si el borrado
    falla, repetir la orden lo vuelve a intentar. False si no hay nadie con ese correo."""
    from pipeline.dynamo import skool_fotos as dyn
    if not dyn.soltar_foto(correo):
        return False
    if key := dyn.key_de(correo):
        borrar_del_bucket(bucket_de(nombre), key)
    return True


def unir(nombre: str, correo: str, uid: str) -> int:
    from pipeline import skool_fotos as sf
    from pipeline.dynamo import skool_fotos as dyn
    correo, uid = correo.strip().lower(), uid.strip()
    if not re.fullmatch(r"[0-9a-zA-Z-]{8,64}", uid):
        print("Ese id no parece de Skool.")
        return 1
    for f in dyn.filas():
        if sf._id(f.get("skool_uid")) != sf._id(uid):
            continue
        if f["pk"] == correo:
            print("Ya estaba unido a ese id: no se cambió nada.")
            return 0
        print(f"Ese id ya es de {f['pk']}: no se cambió nada. Si está mal, primero corre "
              "`soltar` con ese correo.")
        return 1
    if not sin_foto(nombre, correo):         # la que tenía era de otra persona
        print("No hay nadie con ese correo.")
        return 1
    dyn.ligar(correo, uid, a_mano=True)
    print("Unido. Su foto llega en la siguiente corrida de `sincronizar` o `importar`.")
    return 0


def soltar(nombre: str, correo: str) -> int:
    from pipeline.dynamo import skool_fotos as dyn
    if not sin_foto(nombre, correo):
        print("No hay nadie con ese correo.")
        return 1
    dyn.soltar(correo)
    print("Suelto: ya no tiene id ni foto. Únelo al bueno con `unir` antes de la siguiente corrida; "
          "si no, se vuelve a ligar solo.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--entorno", default="dev", choices=["dev", "prod"])
    sub = ap.add_subparsers(dest="orden", required=True)
    for orden in ("sesion", "probar", "sincronizar", "estado"):
        sub.add_parser(orden, parents=[comun])
    p = sub.add_parser("importar", parents=[comun])
    p.add_argument("archivo", type=Path)
    p.add_argument("--confirmar", action="store_true")
    p.add_argument("--ver-dudosas", action="store_true")
    p = sub.add_parser("unir", parents=[comun])
    p.add_argument("correo")
    p.add_argument("id")
    for orden in ("quitar", "mostrar", "soltar"):
        sub.add_parser(orden, parents=[comun]).add_argument("correo")
    args = ap.parse_args(argv)

    # La tabla del entorno que se pidió, pase lo que pase en las variables.
    os.environ["OS_BACKEND"] = "dynamo"
    os.environ["OS_TABLAS"] = entorno_de(args.entorno).tablas_os
    escribe = args.orden not in ("estado", "importar") or getattr(args, "confirmar", False)
    if args.entorno == "prod" and escribe and input(
            "Teclea PROD para hacerlo en producción: ").strip() != "PROD":
        print("Cancelado: no se hizo nada.")
        return 1

    if args.orden == "sesion":
        return subir_sesion(args.entorno)
    if args.orden in ("probar", "sincronizar"):
        return decir(invocar(args.entorno, args.orden))
    if args.orden == "importar":
        return importar(args.entorno, args.archivo, args.confirmar, args.ver_dudosas)
    if args.orden == "quitar":
        return quitar(args.entorno, args.correo)
    if args.orden == "unir":
        return unir(args.entorno, args.correo, args.id)
    if args.orden == "soltar":
        return soltar(args.entorno, args.correo)
    from pipeline.dynamo import skool_fotos as dyn
    if args.orden == "mostrar":
        ok = dyn.mostrar(args.correo)
        print("Listo: su foto vuelve en la siguiente corrida." if ok else "No hay nadie con ese correo.")
        return 0 if ok else 1
    e = dyn.estado()
    if not e:
        print("Todavía no corre nunca.")
        return 0
    print(f"Última corrida: {e['accion']} · {e['en']}")
    decir(e.get("resultado", {}))
    if e.get("pausa"):
        print(f"EN PAUSA ({e['pausa']}): las altas nuevas no traen foto hasta que `probar` salga bien.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
