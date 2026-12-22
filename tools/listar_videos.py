"""Todos los videos del sistema: las clases de la tabla `clases` (DynamoDB), en SOLO LECTURA.
Lo pidió el dueño el 22 dic 2026. Se corre desde la raíz del repo:

    python tools/listar_videos.py                          # dev: el resumen en pantalla
    python tools/listar_videos.py --entorno prod           # prod: el resumen en pantalla
    python tools/listar_videos.py --entorno prod --csv ~/videos-prod.csv --md ~/videos-prod.md
    python tools/listar_videos.py --entorno prod --en-linea   # solo lo que ve el alumno

QUÉ CUENTA COMO VIDEO

Una fila de la tabla `clases` (docs/AULA-GRABACIONES.md, C-D1: es la fuente única):
  - las lecciones del Aula (con `curso`): las que cargó `tools/aula_a_tabla.py` y las que sube el
    admin en Grabaciones;
  - las clases sueltas de la guía S1 (sin `curso`), si las hay.
Salen TODAS: en línea, ocultas, en proceso, con error y retiradas. Con `--en-linea`, solo las que
encuentra «Pregúntale a la clase» (estado «lista», publicada y sin retirar).

QUÉ SALE

- En pantalla: los conteos y una línea por video (curso, orden, estado, título, minutos y DE DÓNDE es
  su liga: Skool, Loom, «por llenar» o sin liga). Ninguna liga completa en pantalla, igual que
  aula_a_tabla.
- `--csv` (para abrirlo en Sheets) y `--md` (un documento): lo mismo, más la liga que ve el alumno,
  la de Loom y su visibilidad, el estado de su página en el Aula de Skool y el de su post.

Lo que NO sale nunca: quién la creó (`creado_por` puede ser el correo de un admin), el archivo en
S3, el historial ni lo interno del worker. Nada de esto es de un miembro.

La tabla sale de `--entorno` (`aws-media-os-dev-clases` o `aws-media-os-clases`), diga lo que diga
OS_TABLAS. Credenciales: las de AWS de tu máquina. No escribe en la tabla; solo escribe los
archivos que pidas.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pipeline import aula_catalogo  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREFIJO = {"dev": "aws-media-os-dev", "prod": "aws-media-os"}
SK_CLASE = "CLASE"

EN_LINEA, OCULTA, EN_PROCESO, ERROR, RETIRADA = "en línea", "oculta", "en proceso", "error", "retirada"
ESTADOS = (EN_LINEA, OCULTA, EN_PROCESO, ERROR, RETIRADA)
SKOOL, LOOM, POR_LLENAR, SIN_LIGA, OTRA = "skool", "loom", "por llenar", "sin liga", "otra"
LIGAS = (SKOOL, LOOM, POR_LLENAR, SIN_LIGA, OTRA)
SUELTAS, SIN_CURSO = "Clases sueltas (sin curso)", "Sin curso"
SIN_FAMILIA = "Sin familia"

COLUMNAS = ["familia", "curso", "orden", "titulo", "estado", "liga_de", "liga", "loom",
            "loom_visibilidad", "aula_skool", "post", "duracion_min", "grabada_en", "leccion_id",
            "id", "version", "sustituye", "retirada_en"]


def estado_de(f: dict) -> str:
    """El estado como lo vive el alumno: en línea = lo que encuentra «Pregúntale a la clase»."""
    if f.get("archivada_en"):
        return RETIRADA
    estado = f.get("estado")
    if estado == "lista":
        return EN_LINEA if f.get("publicada") else OCULTA
    if estado == "error":
        return ERROR
    return EN_PROCESO            # borrador, subiendo, subido, procesando


def liga_de(url: str | None) -> str:
    """De dónde es la liga que ve el alumno."""
    if not url:
        return SIN_LIGA
    if "POR-LLENAR" in url.upper():
        return POR_LLENAR
    if url.startswith("https://www.skool.com/"):
        return SKOOL
    if url.startswith("https://www.loom.com/"):
        return LOOM
    return OTRA


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def fila_de(f: dict, familia_del_curso: dict[str, str]) -> dict:
    """Una fila cruda de la tabla → las COLUMNAS (y nada más: ni creado_por ni la llave de S3)."""
    curso = f.get("curso") or ""
    loom = _dict(f.get("loom"))
    liga = f.get("liga") or loom.get("url") or ""
    dur = f.get("duracion_s")
    return {
        "familia": (familia_del_curso.get(curso) or f.get("familia") or SIN_FAMILIA) if curso else SUELTAS,
        "curso": curso or SIN_CURSO,
        "orden": f.get("numero") if f.get("numero") is not None else f.get("orden"),
        "titulo": f.get("titulo") or "",
        "estado": estado_de(f),
        "liga_de": liga_de(liga),
        "liga": liga,
        "loom": loom.get("url") or "",
        "loom_visibilidad": loom.get("visibilidad") or "",
        "aula_skool": _dict(f.get("aula")).get("estado") or "",
        "post": _dict(f.get("post")).get("estado") or "",
        "duracion_min": round(float(dur) / 60, 1) if dur else None,
        "grabada_en": f.get("grabada_en") or "",
        "leccion_id": f.get("leccion_id") or "",
        "id": f.get("id") or f.get("pk") or "",
        "version": f.get("version"),
        "sustituye": f.get("sustituye") or "",
        "retirada_en": f.get("archivada_en") or "",
    }


def mapa_familias(familias: list[dict]) -> tuple[dict[str, str], list[str], dict[str, int]]:
    """(curso → familia, familias en orden con la de «primero» al frente, curso → su lugar)."""
    validas = [f for f in familias or [] if isinstance(f, dict) and f.get("nombre")]
    validas.sort(key=lambda f: not f.get("primero", False))          # estable: el resto como viene
    del_curso: dict[str, str] = {}
    lugar: dict[str, int] = {}
    for fam in validas:
        for i, curso in enumerate(fam.get("cursos") or []):
            if isinstance(curso, str) and curso not in del_curso:
                del_curso[curso], lugar[curso] = fam["nombre"], i
    return del_curso, [f["nombre"] for f in validas], lugar


def ordenar(filas: list[dict], orden_familias: list[str], lugar: dict[str, int]) -> list[dict]:
    """Por familia (en su orden), curso (en el de su familia), orden y título. Al final, lo que no
    tiene familia y las clases sueltas."""
    def llave(r):
        suelta = r["curso"] == SIN_CURSO
        fam = orden_familias.index(r["familia"]) if r["familia"] in orden_familias else len(orden_familias)
        orden = r["orden"] if isinstance(r["orden"], (int, float)) else 10 ** 6
        return (suelta, fam, aula_catalogo.alfabetico(r["familia"]), lugar.get(r["curso"], 10 ** 6),
                aula_catalogo.alfabetico(r["curso"]), orden, aula_catalogo.alfabetico(r["titulo"]))
    return sorted(filas, key=llave)


def _cuenta(contador: Counter, nombres: tuple[str, ...]) -> str:
    return " · ".join(f"{contador.get(n, 0)} {n}" for n in nombres)


def resumen(filas: list[dict]) -> list[str]:
    return [f"{len(filas)} videos: " + _cuenta(Counter(r["estado"] for r in filas), ESTADOS),
            "Ligas: " + _cuenta(Counter(r["liga_de"] for r in filas), LIGAS)]


def _grupos(filas: list[dict]):
    """(familia, curso, filas del curso), en el orden en que ya vienen."""
    grupos: list[tuple[str, str, list[dict]]] = []
    for r in filas:
        if not grupos or grupos[-1][:2] != (r["familia"], r["curso"]):
            grupos.append((r["familia"], r["curso"], []))
        grupos[-1][2].append(r)
    return grupos


def _minutos(r: dict) -> str:
    return f"{r['duracion_min']:g} min" if r["duracion_min"] is not None else ""


def pantalla(filas: list[dict], tabla: str) -> list[str]:
    lineas = [f"Tabla: {tabla} (solo lee)", *resumen(filas)]
    familia = None
    for fam, curso, del_curso in _grupos(filas):
        if fam != familia:
            familia = fam
            lineas += ["", fam]
        lineas.append(f"  {curso} · {len(del_curso)}")
        for r in del_curso:
            orden = "" if r["orden"] is None else str(r["orden"])
            extra = " · ".join(x for x in (_minutos(r), r["liga_de"]) if x)
            lineas.append(f"    {orden:>3}  {r['estado']:<10}  {r['titulo']}  ({extra})")
    return lineas


def _celda_csv(v):
    """Un texto que empieza con = + - @ se vuelve fórmula al abrirlo en Sheets: va con «'» delante."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return "" if v is None else v


def escribir_csv(filas: list[dict], ruta: Path) -> None:
    with ruta.open("w", newline="", encoding="utf-8-sig") as fh:     # con BOM: Excel lee los acentos
        w = csv.DictWriter(fh, fieldnames=COLUMNAS)
        w.writeheader()
        for r in filas:
            w.writerow({c: _celda_csv(r[c]) for c in COLUMNAS})


def _md(texto) -> str:
    """Texto seguro dentro de una tabla de Markdown."""
    t = "" if texto is None else str(texto)
    for c in ("\\", "|", "[", "]", "*", "_", "`", "<", ">"):
        t = t.replace(c, "\\" + c)
    return " ".join(t.split())


def _enlace(nombre: str, url: str) -> str:
    if not url or liga_de(url) == POR_LLENAR:
        return "por llenar" if url else "—"
    return f"[{nombre}](<{url}>)"


def markdown(filas: list[dict], *, tabla: str, entorno: str, cuando: datetime) -> str:
    partes = [f"# Videos del sistema — {entorno}", "",
              f"Generado el {cuando.strftime('%Y-%m-%d %H:%M')} UTC desde la tabla `{tabla}` con "
              "`tools/listar_videos.py` (solo lee). «En línea» = lo que encuentra «Pregúntale a la clase».",
              "", *(f"- {l}" for l in resumen(filas))]
    familia = None
    for fam, curso, del_curso in _grupos(filas):
        if fam != familia:
            familia = fam
            partes += ["", f"## {_md(fam)}"]
        partes += ["", f"### {_md(curso)} · {len(del_curso)}", "",
                   "| # | Título | Estado | Liga del alumno | Loom | Aula de Skool | Post | Min |",
                   "|---|---|---|---|---|---|---|---|"]
        for r in del_curso:
            nombre = {SKOOL: "Skool", LOOM: "Loom"}.get(r["liga_de"], "liga")
            loom = _enlace("Loom", r["loom"]) if r["loom"] else "—"
            if r["loom"] and r["loom_visibilidad"]:
                loom += f" ({_md(r['loom_visibilidad'])})"
            partes.append("| " + " | ".join([
                _md(r["orden"]), _md(r["titulo"]), r["estado"], _enlace(nombre, r["liga"]), loom,
                _md(r["aula_skool"]) or "—", _md(r["post"]) or "—",
                f"{r['duracion_min']:g}" if r["duracion_min"] is not None else "—"]) + " |")
    return "\n".join(partes) + "\n"


def leer(familia_del_curso: dict[str, str]) -> list[dict]:
    """Todas las clases de la tabla (vivas y retiradas). Solo `scan`: no escribe nada."""
    from boto3.dynamodb.conditions import Attr

    from pipeline.dynamo import base
    crudas = base.recorrer_todo(base.tabla("clases"), FilterExpression=Attr("sk").eq(SK_CLASE))
    return [fila_de(base.limpio(f), familia_del_curso) for f in crudas]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lista todos los videos (clases) del sistema. Solo lee.")
    ap.add_argument("--entorno", default="dev", choices=sorted(PREFIJO))
    ap.add_argument("--csv", type=Path, help="también los guarda en este CSV (para Sheets)")
    ap.add_argument("--md", type=Path, help="también los guarda en este documento Markdown")
    ap.add_argument("--en-linea", action="store_true", help="solo las que ve el alumno")
    args = ap.parse_args(argv)

    # La tabla del entorno que se pidió, pase lo que pase en las variables.
    prefijo = PREFIJO[args.entorno]
    os.environ["OS_BACKEND"] = "dynamo"
    os.environ["OS_TABLAS"] = prefijo
    from pipeline.dynamo import base
    from pipeline.dynamo import clases as d
    tabla = base.nombre_tabla("clases")
    if tabla != f"{prefijo}-clases":
        raise SystemExit(f"La tabla no es la de {args.entorno} ({tabla}). No se lee nada.")

    del_curso, orden_familias, lugar = mapa_familias(d.familias_leer())
    filas = ordenar(leer(del_curso), orden_familias, lugar)
    if args.en_linea:
        filas = [r for r in filas if r["estado"] == EN_LINEA]
    print("\n".join(pantalla(filas, tabla)))

    if args.csv:
        ruta = args.csv.expanduser()
        escribir_csv(filas, ruta)
        print(f"\nCSV: {ruta} ({len(filas)} filas)")
    if args.md:
        ruta = args.md.expanduser()
        ruta.write_text(markdown(filas, tabla=tabla, entorno=args.entorno,
                                 cuando=datetime.now(timezone.utc)), encoding="utf-8")
        print(f"Documento: {ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
