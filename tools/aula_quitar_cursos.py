"""Quita cursos enteros del RAG del Aula en DEV: del catálogo, de la tabla `clases` y de Pinecone.
Lo corre el dueño en su máquina, desde la raíz del repo:

    python tools/aula_quitar_cursos.py                # ENSAYO: muestra qué quitaría. Solo LEE
    python tools/aula_quitar_cursos.py --confirmar    # lo quita

Por defecto quita «Empieza aquí», «Onboarding» y «Onboarding Pro NEO» (22 lecciones, 11-dic-2026).
Con `--curso` (repetible) se eligen otros.

SOLO DEV, pase lo que pase en el entorno:
- La tabla es `aws-media-os-dev-clases` (fija aquí, como en tools/aula_a_tabla.py).
- La clave de Pinecone se lee de SSM de dev (/media-ivenaccip-dev/env/PINECONE_API_KEY), no del
  .env. El 11-dic la de dev era la misma que la del .env y prod no tenía ninguna.
Credenciales: las de AWS de tu máquina.

QUÉ HACE, EN ESTE ORDEN (cada paso se puede volver a correr):
1. Tabla: ARCHIVA cada clase de esos cursos (`clases_archivar`: borrado suave, suelta su lugar en el
   curso). Archivada deja de salir en «Pregúntale a la clase» al momento. No usa `retirar`, que
   encola al worker y ese toca Loom y Skool.
2. Pinecone: borra todos los trozos de cada lección (prefijo `<leccion_id>#`). Esto NO se deshace;
   para volver a tenerlos: devolver las lecciones al catálogo y `ingesta_aula.py subir --solo …`
   (los transcripts siguen en media/library/aula/transcripts: no se vuelve a transcribir).
3. catalogo.json: quita las lecciones (el archivo está en git: `git diff` lo muestra y
   `git checkout -- media/library/aula/catalogo.json` lo devuelve).

NO TOCA Skool, Loom, loom.json, la lista de Loom, los transcripts ni los resúmenes.

Corrido con --confirmar el 12-dic-2026 en la máquina del dueño: 22 clases archivadas en
aws-media-os-dev-clases, 91 trozos borrados de aula-v1 y el catálogo quedó en 85 lecciones.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pipeline import aula_catalogo, aula_trozos  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREFIJO_DEV = "aws-media-os-dev"
SSM_CLAVE_DEV = "/media-ivenaccip-dev/env/PINECONE_API_KEY"
CURSOS = ("Empieza aquí", "Onboarding", "Onboarding Pro NEO")


def clave_pinecone_dev() -> str:
    import boto3
    r = boto3.client("ssm", region_name="us-east-1").get_parameter(Name=SSM_CLAVE_DEV,
                                                                   WithDecryption=True)
    return r["Parameter"]["Value"].strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--confirmar", action="store_true", help="quita de verdad (sin esto, ensayo)")
    ap.add_argument("--curso", action="append", help="curso a quitar (repetible)")
    ap.add_argument("--catalogo", type=Path, default=aula_catalogo.RUTA)
    args = ap.parse_args(argv)
    cursos = set(args.curso or CURSOS)

    # SOLO dev.
    os.environ["OS_BACKEND"] = "dynamo"
    os.environ["OS_TABLAS"] = PREFIJO_DEV
    from pipeline.dynamo import base
    from pipeline.dynamo import clases as d
    tabla = base.nombre_tabla("clases")
    if not tabla.startswith(PREFIJO_DEV + "-"):
        raise SystemExit(f"La tabla no es la de dev ({tabla}). No se toca nada.")

    # --- catálogo
    datos = json.loads(args.catalogo.read_text(encoding="utf-8"))
    quitar_cat = [l for l in datos["lecciones"] if l.get("curso") in cursos]
    faltan = cursos - {l["curso"] for l in quitar_cat}
    ids = sorted({l["id"] for l in quitar_cat})

    # --- tabla: por curso o por leccion_id (también las que se hayan subido desde el panel)
    filas = [f for f in d.lecciones_del_aula()
             if f.get("curso") in cursos or (f.get("leccion_id") or f["id"]) in ids]
    vivas = [f for f in filas if not f.get("archivada_en")]
    ids_rag = sorted(set(ids) | {f.get("leccion_id") or f["id"] for f in filas})

    # --- Pinecone
    from pipeline.buscador_pinecone import INDICE_DEV, BuscadorPinecone
    motor = BuscadorPinecone(clave_pinecone_dev(), indice=INDICE_DEV)   # herramienta de dev
    host = getattr(motor.describir(), "host", "?")
    trozos = {lid: motor.listar_ids(aula_trozos.prefijo(lid)) for lid in ids_rag}

    modo = "QUITA" if args.confirmar else "ENSAYO: solo lee"
    print(f"Cursos: {', '.join(sorted(cursos))}  ({modo})")
    if faltan:
        print(f"  Aviso: el catálogo no tiene lecciones de: {', '.join(sorted(faltan))}")
    print(f"\n1) catalogo.json ({args.catalogo}): {len(quitar_cat)} de {len(datos['lecciones'])} "
          f"lecciones")
    print(f"2) Tabla {tabla}: {len(vivas)} clases vivas por archivar "
          f"({len(filas) - len(vivas)} ya archivadas)")
    print(f"3) Pinecone índice {motor.nombre} (host {host}), namespace clases: "
          f"{sum(map(len, trozos.values()))} trozos")
    print(f"\n{'lección':<20} {'curso':<20} ord  {'tabla':<22} trozos  título")
    por_lid = {(f.get("leccion_id") or f["id"]): f for f in filas}
    cat = {l["id"]: l for l in quitar_cat}
    for lid in ids_rag:
        l, f = cat.get(lid, {}), por_lid.get(lid)
        estado = "—" if f is None else (f"{f['id']} archivada" if f.get("archivada_en")
                                        else f"{f['id']} viva")
        print(f"{lid:<20} {(l.get('curso') or (f or {}).get('curso') or ''):<20} "
              f"{(l.get('orden') or (f or {}).get('numero') or ''):>3}  {estado:<22} "
              f"{len(trozos[lid]):>6}  {l.get('titulo') or (f or {}).get('titulo') or ''}")
        if lid not in cat:
            print("    (no está en el catálogo: sale de la tabla)")

    if not args.confirmar:
        print("\nEs un ensayo: no se quitó nada. Para quitarlo: "
              "python tools/aula_quitar_cursos.py --confirmar")
        return 0

    errores = 0
    for f in vivas:
        try:
            if not d.clases_archivar(f["id"]):
                print(f"  {f['id']}: ya no existe")
        except Exception as e:  # noqa: BLE001 — se reporta y sigue con las demás
            errores += 1
            print(f"  {f['id']}: no se pudo archivar ({e})")
    print(f"\nTabla: {len(vivas) - errores} archivadas.")

    borrados = 0
    for lid, lista in trozos.items():
        if lista:
            motor.borrar(lista)
            borrados += len(lista)
    restos = sum(len(motor.listar_ids(aula_trozos.prefijo(lid))) for lid in ids_rag)
    print(f"Pinecone: {borrados} trozos borrados; quedan {restos} con esos prefijos "
          f"(el borrado puede tardar unos segundos en verse).")

    datos["lecciones"] = [l for l in datos["lecciones"] if l.get("curso") not in cursos]
    args.catalogo.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    aula_catalogo.cargar_con_familias(args.catalogo)       # que siga siendo válido
    print(f"Catálogo: quedan {len(datos['lecciones'])} lecciones.")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
