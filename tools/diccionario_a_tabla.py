"""Carga el «Diccionario de la IA» del repo a la tabla `sistema` del OS (dueño, 27-dic-2026).
Se corre desde la raíz del repo, con las credenciales de AWS de la máquina (las de cdk):

    python tools/diccionario_a_tabla.py                              # ENSAYO en dev: solo lee
    python tools/diccionario_a_tabla.py --confirmar                  # escribe en dev lo que falte
    python tools/diccionario_a_tabla.py --pisar token --confirmar    # además reescribe esa palabra
    python tools/diccionario_a_tabla.py --entorno prod               # ENSAYO en prod
    python tools/diccionario_a_tabla.py --entorno prod --confirmar   # escribe en prod: pide teclear PROD

La tabla manda: por default solo se crean las palabras que faltan. Una que en la tabla dice otra
cosa se reporta y NO se toca, porque alguien la corrigió ahí; `--pisar` (ids con coma, o «todas»)
la deja como en el repo. Nunca borra. No lee el .env ni usa claves de API.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from server.diccionario import datos  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREFIJOS = {"dev": "aws-media-os-dev", "prod": "aws-media-os"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--confirmar", action="store_true", help="escribe en la tabla (en prod pide teclear PROD)")
    ap.add_argument("--entorno", default="dev", choices=sorted(PREFIJOS))
    ap.add_argument("--pisar", default="", metavar="IDS", help="ids con coma, o «todas»: las deja como en el repo")
    args = ap.parse_args(argv)

    # La tabla del entorno que se pidió, pase lo que pase en las variables.
    prefijo = PREFIJOS[args.entorno]
    os.environ["OS_BACKEND"], os.environ["OS_TABLAS"] = "dynamo", prefijo
    from pipeline.dynamo import base, diccionario as d
    tabla = base.nombre_tabla("sistema")
    if tabla != f"{prefijo}-sistema":
        raise SystemExit(f"La tabla no es la de {args.entorno} ({tabla}). No se toca nada.")

    familias, palabras = datos.copia()
    ids = [p["id"] for p in palabras]
    pisar = set(ids) if args.pisar == "todas" else {x.strip() for x in args.pisar.split(",") if x.strip()}
    if sobran := pisar - set(ids):
        print(f"No están en el repo: {', '.join(sorted(sobran))}. No se toca nada.")
        return 2

    en_tabla = d.leer_filas()
    orden = {id_: (i + 1) * 10 for i, id_ in enumerate(ids)}
    igual = lambda p: all(en_tabla[p["id"]].get(k) == v for k, v in p.items() if k != "id")  # noqa: E731
    faltan = [p for p in palabras if p["id"] not in en_tabla]
    distintas = [p for p in palabras if p["id"] in en_tabla and not igual(p)]
    van = [p for p in distintas if p["id"] in pisar]
    con_familias = d.leer() is not None

    print(f"Tabla: {tabla} ({'ESCRIBE' if args.confirmar else 'ENSAYO: solo lee'})")
    print(f"Palabras en el repo: {len(palabras)} · en la tabla: {len(en_tabla)}")
    print(f"  por crear: {len(faltan)} · por reescribir: {len(van)} · iguales: {len(palabras) - len(faltan) - len(distintas)}")
    if quedan := [p["id"] for p in distintas if p["id"] not in pisar]:
        print(f"  dicen otra cosa en la tabla y no se tocan ({len(quedan)}): {', '.join(quedan)}")
    if solo := sorted(set(en_tabla) - set(ids)):
        print(f"  solo están en la tabla ({len(solo)}): {', '.join(solo)}")
    print("Grupos: ya están en la tabla; no se tocan." if con_familias else f"Grupos: se escriben {len(familias)}.")

    if not args.confirmar:
        print("\nEs un ensayo: no se escribió nada. Para escribir, el mismo comando con --confirmar")
        return 0
    if args.entorno == "prod" and input("Teclea PROD para escribir en la tabla de prod: ").strip() != "PROD":
        print("Cancelado: no se escribió nada.")
        return 1
    creadas = sum(d.guardar(p, orden[p["id"]]) for p in faltan)
    for p in van:
        d.guardar(p, en_tabla[p["id"]].get("orden", orden[p["id"]]), pisar=True)
    if not con_familias:
        d.guardar_familias(familias)          # al final: con esta fila la página empieza a leer la tabla
    print(f"\nListo: creadas {creadas} · reescritas {len(van)}. La página lo enseña en {datos._CADA_S / 60:.0f} minutos o menos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
