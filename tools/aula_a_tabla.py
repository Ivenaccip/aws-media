"""G2 — el catálogo del Aula pasa a la tabla `clases` (docs/AULA-GRABACIONES.md, C-D1).
Lo corre el dueño en su máquina, desde la raíz del repo:

    python tools/aula_a_tabla.py                               # ENSAYO en dev. Solo LEE la tabla
    python tools/aula_a_tabla.py --confirmar                   # escribe en dev lo que falte
    python tools/aula_a_tabla.py --entorno prod                # ENSAYO en prod
    python tools/aula_a_tabla.py --entorno prod --confirmar    # escribe en prod: pide teclear PROD

Dev por default. La tabla sale de `--entorno` y está fija aquí (`aws-media-os-dev-clases` o
`aws-media-os-clases`): lo que diga OS_TABLAS (en el .env o en la terminal) no cuenta, y esta
herramienta no lee el .env. Prod la pidió el dueño el 21 dic 2026 («que se vean las clases»).
Credenciales: las de AWS de tu máquina (las mismas con las que corres cdk). Ninguna clave de API.

DE DÓNDE SALE

- media/library/aula/catalogo.json: las lecciones y las familias.
- media/library/aula/loom.json (fuera de git): la liga de Loom de cada video ya subido (por `archivo`).
- media/library/aula/transcripts/<id>.canonical.json (fuera de git, opcional): la duración.

QUÉ ESCRIBE POR LECCIÓN

- Una clase con `curso`, `numero` = «orden», `titulo` y `leccion_id` = el id del catálogo (el prefijo
  de sus trozos en Pinecone: no cambia, así que no hay que volver a subir nada).
- Origen «liga». La liga es la de la lección de Skool si el catálogo ya la trae (OS·43.4: es lo que ve
  el alumno); si no, la de Loom si el video está en loom.json; si no, la del catálogo («POR-LLENAR»).
- Con liga de Skool, la columna `aula` dice qué página es ({pagina, curso_id, url, estado publicada,
  importada}): así retirar la despublica y sustituir le cambia el video a esa MISMA página.
- Estado «lista»: ya está en Pinecone desde `ingesta_aula.py subir`. En línea si es `visible`.
- Post «omitido»: son clases que ya existían; no se anuncian en Skool.
- Id fijo (`cl-` + 8 del sha256 del id) y clave de idempotencia «aula-<id>»: correrla dos veces no
  duplica nada.
- Las familias solo se escriben si la tabla aún no tiene: después las cambia el admin.

VOLVER A CORRER crea lo que falte y, si un video tiene un registro NUEVO en loom.json (otra liga) o
el catálogo le trae otra lección de Skool, actualiza su liga. Nunca borra, renumera ni toca una lección retirada. Si el lugar (curso + orden) ya
lo tiene otra clase en línea, esa lección no se escribe y lo dice.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pipeline import aula_catalogo, aula_loom, aula_skool, clases, db, grabaciones  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREFIJO_DEV = "aws-media-os-dev"
PREFIJO_PROD = "aws-media-os"
AULA = RAIZ / "media" / "library" / "aula"
LOOM = AULA / "loom.json"
TRANSCRIPTS = AULA / "transcripts"
CREADO_POR = "import-catalogo"

CREAR, IGUAL, LIGAR, CHOCA, RETIRADA, INVALIDA = (
    "crear", "igual", "ligar", "choca", "retirada", "invalida")


def id_de(leccion_id: str) -> str:
    """El id de la clase de una lección del catálogo: siempre el mismo (cl- + 8 hex)."""
    return "cl-" + hashlib.sha256(f"aula:{leccion_id}".encode()).hexdigest()[:8]


def clave_de(leccion_id: str) -> str:
    return f"aula-{leccion_id}"


def registro_loom(leccion, estado_loom: dict) -> dict | None:
    """Lo que se guarda de Loom (ari, liga, carpeta, visibilidad) si el video ya se subió."""
    if not leccion.archivo:
        return None
    llave = aula_loom._llave(leccion.archivo)
    for archivo, reg in (estado_loom.get("videos") or {}).items():
        if aula_loom._llave(archivo) == llave and (reg or {}).get("url"):
            return {k: reg[k] for k in ("ari", "url", "carpeta", "visibilidad") if reg.get(k)}
    return None


def registro_aula(leccion) -> dict | None:
    """OS·43.4: la página de Skool de la lección, si su `url` del catálogo ya es la de una lección."""
    info = aula_skool.de_url(leccion.url)
    if info is None:
        return None
    return {"pagina": info["pagina"], "curso_id": info["curso_id"], "url": info["url"],
            "estado": "publicada", "importada": True}


def duracion_de(leccion_id: str, carpeta: Path = TRANSCRIPTS) -> float | None:
    ruta = carpeta / f"{leccion_id}.canonical.json"
    try:
        dur = json.loads(ruta.read_text(encoding="utf-8"))["source"]["duration"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return float(dur) if isinstance(dur, (int, float)) and dur > 0 else None


@dataclass
class Paso:
    leccion: aula_catalogo.Leccion
    accion: str
    liga: str
    loom: dict | None
    fila: dict | None = None      # la que ya está en la tabla (por su clave), o la que choca
    detalle: str = ""
    aula: dict | None = None      # la página de Skool (OS·43.4), si el catálogo ya la trae


def planear(lecciones: list, estado_loom: dict, filas: list[dict]) -> list[Paso]:
    """Qué toca hacer con cada lección, según lo que ya hay en la tabla (`lecciones_del_aula`)."""
    ids = Counter(id_de(l.id) for l in lecciones)
    repetidos = [i for i, n in ids.items() if n > 1]
    if repetidos:
        raise SystemExit(f"Dos lecciones dan el mismo id de clase ({', '.join(repetidos)}). "
                         "Avísale a Claude: hay que cambiar id_de.")
    por_clave = {f.get("clave"): f for f in filas if f.get("clave")}
    lugares = {(f["curso"], int(f["numero"])): f for f in filas
               if not f.get("archivada_en") and not f.get("sustituye")}
    pasos = []
    for l in lecciones:
        loom = registro_loom(l, estado_loom)
        aula = registro_aula(l)
        liga = aula["url"] if aula else loom["url"] if loom else l.url
        try:
            clases.validar_titulo(l.titulo)
        except clases.ValorInvalido:
            pasos.append(Paso(l, INVALIDA, liga, loom, aula=aula,
                              detalle=f"el título pasa de {clases.TITULO_MAX} caracteres"))
            continue
        if not clases.NUMERO_MIN <= l.orden <= clases.NUMERO_MAX:
            pasos.append(Paso(l, INVALIDA, liga, loom, aula=aula, detalle="el orden va de 1 a 999"))
            continue
        fila = por_clave.get(clave_de(l.id))
        if fila is not None:
            pagina = (fila.get("aula") or {}).get("pagina")
            if fila.get("archivada_en"):
                accion = RETIRADA
            elif loom is not None and (fila.get("loom") or None) != loom:
                accion = LIGAR
            elif aula is not None and pagina != aula["pagina"]:
                accion = LIGAR
            else:
                accion = IGUAL
            pasos.append(Paso(l, accion, liga, loom, fila, aula=aula))
            continue
        otra = lugares.get((l.curso, l.orden))
        if otra is not None:
            pasos.append(Paso(l, CHOCA, liga, loom, otra, aula=aula,
                              detalle=f"«{l.curso}» {l.orden} ya es la clase {otra['id']}"))
            continue
        pasos.append(Paso(l, CREAR, liga, loom, aula=aula))
    return pasos


def familias_json(familias: list) -> list[dict]:
    return grabaciones.validar_familias([
        {"nombre": f.nombre, "cursos": list(f.cursos), **({"primero": True} if f.primero else {})}
        for f in familias])


def _crear(p: Paso, d, transcripts: Path) -> tuple[dict, bool]:
    l = p.leccion
    extra = {"estado": clases.LISTA, "publicada": bool(l.visible),
             "post": {"estado": grabaciones.POST_OMITIDO}, "loom": p.loom, "aula": p.aula,
             "archivo": l.archivo, "modulo": l.modulo, "nivel": l.nivel,
             "herramienta": l.herramienta, "duracion_s": duracion_de(l.id, transcripts)}
    return d.leccion_crear(id_=id_de(l.id), clave=clave_de(l.id), numero=l.orden,
                           titulo=clases.validar_titulo(l.titulo), resumen=None, grabada_en=None,
                           origen="liga", liga=p.liga, creado_por=CREADO_POR, curso=l.curso,
                           leccion_id=l.id, extra={k: v for k, v in extra.items() if v is not None})


def aplicar(pasos: list[Paso], familias: list, d, *, transcripts: Path = TRANSCRIPTS) -> Counter:
    """Escribe. `d` es pipeline.dynamo.clases. Devuelve cuántas de cada cosa quedaron."""
    hecho: Counter = Counter()
    if d.familias_leer():
        hecho["familias_ya_estaban"] = 1
    elif familias:
        d.familias_guardar(familias_json(familias))
        hecho["familias_escritas"] = 1
    for p in pasos:
        corto = p.leccion.id
        if p.accion == CREAR:
            try:
                fila, creada = _crear(p, d, transcripts)
            except db.ClaseNumeroRepetido:
                print(f"  {corto}: no se escribió: su lugar lo tomó otra clase mientras corría")
                hecho["choca"] += 1
                continue
            except db.ClaseIdRepetido:
                print(f"  {corto}: no se escribió: el id {id_de(corto)} ya es de otra clase")
                hecho["error"] += 1
                continue
            if creada:
                d.historial_anotar(fila["id"], {"accion": "importar", "desde": "catalogo.json"})
                hecho["creadas"] += 1
            else:
                hecho["igual"] += 1
        elif p.accion == LIGAR:
            if d.leccion_ligar(p.fila["id"], liga=p.liga, loom=p.loom, aula=p.aula) is None:
                print(f"  {corto}: no se cambió la liga: la clase ya no está viva")
                hecho["error"] += 1
                continue
            de_skool = p.aula is not None and (p.fila.get("aula") or {}).get("pagina") != p.aula["pagina"]
            d.historial_anotar(p.fila["id"], {"accion": "ligar_skool" if de_skool else "ligar_loom",
                                              "desde": "catalogo.json" if de_skool else "loom.json"})
            hecho["ligadas"] += 1
        else:
            hecho[p.accion] += 1
    return hecho


def reporte(pasos: list[Paso], *, familias: list, familias_en_tabla: bool) -> None:
    n = Counter(p.accion for p in pasos)
    print(f"Lecciones en catalogo.json: {len(pasos)}")
    print(f"  por crear: {n[CREAR]} · ya están: {n[IGUAL]} · liga nueva (Skool o Loom): {n[LIGAR]}")
    if n[RETIRADA]:
        print(f"  retiradas en la tabla (no se tocan): {n[RETIRADA]}")
    for p in pasos:
        if p.accion in (CHOCA, INVALIDA):
            print(f"  NO va {p.leccion.id}: {p.detalle}")
    van = [p for p in pasos if p.accion in (CREAR, LIGAR)]
    con_loom = [p for p in van if p.loom and not p.aula]      # las que el alumno ve en Loom
    vis = Counter((p.loom.get("visibilidad") or "¿?").lower() for p in con_loom)
    if van:
        con_skool = sum(1 for p in van if p.aula)
        print(f"De las que se escriben: {con_skool} con la liga de su lección de Skool (la que ve el "
              f"alumno), {len(con_loom)} con la de Loom "
              f"({', '.join(f'{k}: {v}' for k, v in sorted(vis.items())) or '—'}) y "
              f"{len(van) - con_skool - len(con_loom)} con la del catálogo.")
        privadas = sum(v for k, v in vis.items() if k != "public")
        if privadas:
            print(f"  Ojo: {privadas} videos de Loom no son públicos; con esa liga un alumno no los ve. "
                  "Se cambian en Loom (o con `ingesta_aula.py subir-loom --visibilidad public`).")
        sin_skool = [p.leccion.id for p in van if not p.aula]
        if sin_skool:
            print(f"  Sin lección de Skool en el catálogo ({len(sin_skool)}): {', '.join(sin_skool)}")
        placeholder = sum(1 for p in van if not p.loom and "POR-LLENAR" in p.liga)
        if placeholder:
            print(f"  Ojo: {placeholder} ligas del catálogo dicen «POR-LLENAR». Se pueden editar "
                  "después en el admin o volver a correr cuando estén en loom.json.")
    cursos = Counter(p.leccion.curso for p in pasos)
    print("Por curso: " + " · ".join(f"{c} {k}" for c, k in sorted(cursos.items())))
    if familias_en_tabla:
        print("Familias: ya están en la tabla; no se tocan.")
    else:
        print(f"Familias: se escriben {len(familias)} ({', '.join(f.nombre for f in familias)}).")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--confirmar", action="store_true", help="escribe en la tabla (en prod pide teclear PROD)")
    ap.add_argument("--entorno", default="dev", choices=["dev", "prod"])
    ap.add_argument("--catalogo", type=Path, default=aula_catalogo.RUTA)
    ap.add_argument("--loom", type=Path, default=LOOM)
    args = ap.parse_args(argv)

    # La tabla del entorno que se pidió, pase lo que pase en las variables.
    prod = args.entorno == "prod"
    prefijo = PREFIJO_PROD if prod else PREFIJO_DEV
    os.environ["OS_BACKEND"] = "dynamo"
    os.environ["OS_TABLAS"] = prefijo
    from pipeline.dynamo import base
    from pipeline.dynamo import clases as d
    tabla = base.nombre_tabla("clases")
    if tabla != f"{prefijo}-clases":
        raise SystemExit(f"La tabla no es la de {args.entorno} ({tabla}). No se toca nada.")

    try:
        lecciones, familias = aula_catalogo.cargar_con_familias(args.catalogo)
    except aula_catalogo.CatalogoInvalido as err:
        print(err)
        return 2
    estado_loom = aula_loom.cargar_estado(args.loom)
    if not args.loom.exists():
        print(f"No hay {args.loom.name}: todas van con la liga del catálogo.")

    print(f"Tabla: {tabla} ({'ESCRIBE' if args.confirmar else 'ENSAYO: solo lee'})")
    filas = d.lecciones_del_aula()
    familias_en_tabla = bool(d.familias_leer())
    pasos = planear(lecciones, estado_loom, filas)
    reporte(pasos, familias=familias, familias_en_tabla=familias_en_tabla)
    if not args.confirmar:
        print("\nEs un ensayo: no se escribió nada. Para escribir: python tools/aula_a_tabla.py "
              + ("--entorno prod " if prod else "") + "--confirmar")
        return 0
    if prod and input("Teclea PROD para escribir en la tabla de prod: ").strip() != "PROD":
        print("Cancelado: no se escribió nada.")
        return 1

    hecho = aplicar(pasos, familias, d)
    print("\nListo: " + " · ".join(f"{k}: {v}" for k, v in sorted(hecho.items())))
    return 1 if hecho["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
