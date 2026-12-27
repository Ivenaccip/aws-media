"""Los 4 roadmaps del OS (opción A, aprobada por el dueño el 23 dic 2026).

Un roadmap revisado por camino, el mismo para todos los de ese camino: no usa Claude por persona ni
busca en Pinecone en vivo. Los datos viven en `media/library/aula/roadmaps.json`; la revisión y las
decisiones están en `docs/os-v4/BORRADOR-ROADMAPS-A.md`. Lo sirve `GET /api/os/roadmap/{camino}`
(`server/os_roadmap_api.py`).

    {"version": 1, "nota": "…", "caminos": {"<id de caminos.json>": [16 pasos]}}

    paso = {"s": 1-4, "t": "≤60, en segunda persona", "m": minutos,
            "leccion"?: "<id del catálogo>", "h"?: "<HERR.t>", "ent"?: true, "premio"?: true,
            "obra"?: {"tipo": <TipoObra>, "t": "…"}}

Reglas (`validar`):
  - Los 4 caminos de `caminos.json`, ni uno más ni uno menos; 16 pasos cada uno, 4 por semana, en orden.
  - Un paso es una clase (`leccion`), una tarea sin clase (`h`) o la entrega (`ent`).
  - La entrega es opcional: como máximo una por semana y siempre al final («un ejercicio como máximo»,
    nota del dueño del 22 dic). No lleva clase.
  - `leccion` está en el catálogo y es de un curso del camino; no se repite en el camino.
  - `h` es un `t` de HERR y `obra.tipo` es de TipoObra (`os/src/data/contenido.ts`): el front depende de
    los dos. `HERRAMIENTAS` y `TIPOS_OBRA` son su copia; `tests/test_aula_roadmaps.py` las compara.
  - **Nunca** liga ni título de clase en el archivo: los pone `armar` desde la tabla de clases.

Un roadmap publicado solo se corrige en textos y clases, sin cambiar el número de pasos (decisión del
dueño del 23 dic): el avance (`hechos`, OS·44) es un contador de 0 a 16.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from pipeline import aula_catalogo
from pipeline.aula_catalogo import Leccion

RAIZ = Path(__file__).resolve().parent.parent
RUTA = RAIZ / "media" / "library" / "aula" / "roadmaps.json"
CAMINOS = RAIZ / "media" / "library" / "aula" / "caminos.json"

PASOS = 16
SEMANAS = 4
POR_SEMANA = PASOS // SEMANAS
MAX_TITULO = 60
MAX_MINUTOS = 240
PATRON_CAMINO = re.compile(r"[a-z0-9-]{1,40}")

# Copias de os/src/data/contenido.ts (HERR[].t y TipoObra): el front pinta con estos valores.
HERRAMIENTAS = ("COI", "Biblioteca de prompts", "Pregúntale a la clase", "Diccionario de la IA",
                "Agenda tus publicaciones",
                "Investiga tu competencia", "Ver mis métricas", "Publicaciones automáticas",
                "Constructor", "Asistente")
TIPOS_OBRA = ("COI", "Texto", "Proyecto", "Imagen", "Entrega", "Cotización", "Automatización")

CLAVES = {"s", "t", "m", "leccion", "h", "ent", "premio", "obra"}


class RoadmapsInvalidos(ValueError):
    pass


def caminos_de(ruta: Path = CAMINOS) -> dict[str, dict]:
    """{id: camino} de caminos.json, en su orden."""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return {c["id"]: c for c in datos["caminos"]}


def _texto_limpio(valor, largo: int) -> bool:
    return (isinstance(valor, str) and valor == valor.strip() and 0 < len(valor) <= largo
            and not any(unicodedata.category(c) in ("Cc", "Cf") for c in valor))


def _paso(cid: str, i: int, p, camino: dict, curso_de: dict[str, str], vistas: set) -> list[str]:
    donde = f"{cid} paso {i + 1}"
    if not isinstance(p, dict):
        return [f"{donde}: no es un objeto"]
    errores = []
    sobran = set(p) - CLAVES
    if sobran:
        errores.append(f"{donde}: campos que no van {sorted(sobran)} (la liga y el título los pone el servidor)")
    if p.get("s") != i // POR_SEMANA + 1 or isinstance(p.get("s"), bool):
        errores.append(f"{donde}: «s» debe ser {i // POR_SEMANA + 1}")
    if not _texto_limpio(p.get("t"), MAX_TITULO):
        errores.append(f"{donde}: «t» debe ser texto de 1 a {MAX_TITULO} caracteres, sin espacios a los lados")
    m = p.get("m")
    if isinstance(m, bool) or not isinstance(m, int) or not 0 < m <= MAX_MINUTOS:
        errores.append(f"{donde}: «m» debe ser un entero de 1 a {MAX_MINUTOS}")
    for bandera in ("ent", "premio"):
        if bandera in p and p[bandera] is not True:
            errores.append(f"{donde}: «{bandera}» solo puede ser true")
    leccion = p.get("leccion")
    if "leccion" in p:
        if not isinstance(leccion, str) or leccion not in curso_de:
            errores.append(f"{donde}: la lección {leccion!r} no está en el catálogo")
        elif curso_de[leccion] not in camino["cursos"]:
            errores.append(f"{donde}: {leccion} es de «{curso_de[leccion]}», que no es curso del camino")
        elif leccion in vistas:
            errores.append(f"{donde}: {leccion} se repite en el camino")
        else:
            vistas.add(leccion)
    if "h" in p and p["h"] not in HERRAMIENTAS:
        errores.append(f"{donde}: la herramienta {p['h']!r} no está en HERR")
    if p.get("ent"):
        if i % POR_SEMANA != POR_SEMANA - 1:
            errores.append(f"{donde}: la entrega va al final de su semana")
        if "leccion" in p:
            errores.append(f"{donde}: la entrega no lleva clase")
    if not ("leccion" in p or "h" in p or p.get("ent")):
        errores.append(f"{donde}: un paso es una clase, una tarea con herramienta o la entrega")
    if "obra" in p:
        o = p["obra"]
        if not isinstance(o, dict) or set(o) != {"tipo", "t"} or o.get("tipo") not in TIPOS_OBRA \
                or not _texto_limpio(o.get("t"), MAX_TITULO):
            errores.append(f"{donde}: «obra» debe ser {{tipo ∈ TipoObra, t de 1 a {MAX_TITULO}}}")
    return errores


def validar(datos, caminos: dict[str, dict], lecciones: list[Leccion]) -> list[str]:
    """Los errores del archivo (lista vacía si está bien). `lecciones` es el catálogo de la imagen."""
    if not isinstance(datos, dict) or set(datos) - {"version", "nota", "caminos"}:
        return ["el archivo debe ser {version, nota, caminos}"]
    errores = []
    v = datos.get("version")
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        errores.append("«version» debe ser un entero desde 1")
    rm = datos.get("caminos")
    if not isinstance(rm, dict):
        return errores + ["«caminos» debe ser un objeto {id: pasos}"]
    if list(rm) != list(caminos):
        errores.append(f"los caminos deben ser los de caminos.json, en su orden: {list(caminos)}")
    curso_de = {l.id: l.curso for l in lecciones}
    for cid, pasos in rm.items():
        if cid not in caminos:
            continue
        if not isinstance(pasos, list) or len(pasos) != PASOS:
            errores.append(f"{cid}: debe tener {PASOS} pasos")
            continue
        vistas: set = set()
        for i, p in enumerate(pasos):
            errores += _paso(cid, i, p, caminos[cid], curso_de, vistas)
    return errores


def cargar(ruta: Path = RUTA, *, caminos: dict[str, dict] | None = None,
           lecciones: list[Leccion] | None = None) -> dict:
    """El archivo ya validado. Lanza RoadmapsInvalidos con todos los errores juntos."""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    caminos = caminos_de() if caminos is None else caminos
    lecciones = aula_catalogo.cargar_con_familias()[0] if lecciones is None else lecciones
    errores = validar(datos, caminos, lecciones)
    if errores:
        raise RoadmapsInvalidos("; ".join(errores))
    return datos


def _clase(leccion_id: str, catalogo: dict[str, Leccion]) -> dict | None:
    """Lo que el front enseña de la clase, desde la tabla (no desde el archivo). None si la lección ya
    no está viva en la tabla: el paso se queda sin «Ver clase». `url` es null si la lección no está en
    línea o su liga no es real (`aula_catalogo.liga_publica`). `inicio_s` va null: es la lección entera."""
    l = catalogo.get(leccion_id)
    if l is None:
        return None
    return {"leccion_id": l.id, "titulo": l.titulo, "curso": l.curso,
            "url": aula_catalogo.liga_publica(l.url) if l.visible else None, "inicio_s": None}


def armar(camino: str, datos: dict, lecciones: list[Leccion]) -> dict | None:
    """La respuesta de la ruta para un camino; None si el camino no existe."""
    pasos = datos["caminos"].get(camino)
    if pasos is None:
        return None
    catalogo = aula_catalogo.por_id(lecciones)
    return {"camino": camino, "version": datos["version"],
            "pasos": [{**p, "clase": _clase(p["leccion"], catalogo) if p.get("leccion") else None}
                      for p in pasos]}
