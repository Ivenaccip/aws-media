"""Catálogo de lecciones del Aula: el contrato de entrada del RAG de clases.

Vive en `media/library/aula/catalogo.json` (una fila por lección) y lo llena el
dueño como pueda: a mano, con una exportación o con su herramienta. El RAG solo
lee este archivo (docs/os-v4/HANDOFF-RAG.md §3.1).

Lo que NO va a Pinecone: la liga, el título para mostrar, el curso y `visible`.
Pinecone guarda solo el texto, la lección y los minutos; lo demás lo pone
nuestro código desde aquí al responder. Así cambiar la liga (Skool → Loom),
renombrar una lección u ocultarla es editar este archivo, sin volver a subir.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

RAIZ = Path(__file__).resolve().parent.parent
RUTA = RAIZ / "media" / "library" / "aula" / "catalogo.json"
EJEMPLO = RAIZ / "media" / "library" / "aula" / "catalogo.ejemplo.json"

VERSION = 1
# El id es el prefijo de las claves en Pinecone (`<id>#v#<n>`): ASCII, corto y
# estable. Cambiarlo es dejar huérfanos sus trozos viejos.
PATRON_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_ID = 40
# Las plataformas donde vive la lección. Hoy Skool; el dueño piensa pasar a Loom.
HOSTS_LIGA = ("https://www.skool.com/", "https://www.loom.com/")
NIVELES = ("cero", "a_veces", "diario", "construye")  # OPC_NIVEL de os/src/lib/ficha.ts
CAMPOS = {"id", "curso", "modulo", "orden", "titulo", "url", "archivo", "texto",
          "duracion_min", "nivel", "herramienta", "visible"}
OBLIGATORIOS = ("id", "curso", "orden", "titulo", "url")
# Opcional, junto a "lecciones": "cursos": ["Curso A", "Curso B", …], en qué orden se
# recorren los cursos (lo decide el dueño). Sirve para mostrar la ruta de una búsqueda
# en el orden del Aula; los cursos que no estén ahí van después, por orden alfabético.
MAX_TITULO = 200   # el curso y el título van dentro de cada trozo embebido


class CatalogoInvalido(ValueError):
    """El catálogo no pasa el validador. `errores` trae uno por línea."""

    def __init__(self, errores: list[str]):
        self.errores = errores
        super().__init__("Catálogo inválido:\n- " + "\n- ".join(errores))


@dataclass(frozen=True)
class Leccion:
    id: str
    curso: str
    orden: int
    titulo: str
    url: str
    modulo: str | None = None
    archivo: str | None = None
    texto: str = ""
    duracion_min: float | None = None
    nivel: str | None = None
    herramienta: str | None = None
    visible: bool = True


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _archivo_ok(valor: str) -> bool:
    """Ruta RELATIVA a la carpeta de videos, sin salirse de ella."""
    for p in (PurePosixPath(valor), PureWindowsPath(valor)):
        if p.is_absolute() or p.anchor or ".." in p.parts:
            return False
    return True


def validar(datos: dict) -> list[Leccion]:
    """Devuelve las lecciones o lanza CatalogoInvalido con TODOS los errores."""
    errores: list[str] = []
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        raise CatalogoInvalido([f"falta \"version\": {VERSION}"])
    filas = datos.get("lecciones")
    if not isinstance(filas, list) or not filas:
        raise CatalogoInvalido(["\"lecciones\" debe ser una lista con al menos una lección"])

    lecciones: list[Leccion] = []
    vistos: set[str] = set()
    for i, f in enumerate(filas):
        donde = f"lecciones[{i}]"
        if not isinstance(f, dict):
            errores.append(f"{donde}: debe ser un objeto")
            continue
        if isinstance(f.get("id"), str):
            donde = f"{donde} ({f['id']})"
        antes = len(errores)
        for campo in sorted(set(f) - CAMPOS):
            errores.append(f"{donde}: campo desconocido «{campo}»")
        for campo in OBLIGATORIOS:
            if campo not in f:
                errores.append(f"{donde}: falta «{campo}»")

        id_ = f.get("id")
        if "id" in f and not (isinstance(id_, str) and PATRON_ID.match(id_) and len(id_) <= MAX_ID):
            errores.append(f"{donde}: id inválido (minúsculas, números y guiones; máx. {MAX_ID})")
        elif isinstance(id_, str):
            if id_ in vistos:
                errores.append(f"{donde}: id repetido")
            vistos.add(id_)
        for campo in ("curso", "titulo"):
            if campo in f and not _texto(f[campo]):
                errores.append(f"{donde}: «{campo}» vacío")
            elif isinstance(f.get(campo), str) and len(f[campo]) > MAX_TITULO:
                errores.append(f"{donde}: «{campo}» pasa de {MAX_TITULO} caracteres")
        orden = f.get("orden")
        if "orden" in f and (isinstance(orden, bool) or not isinstance(orden, int) or orden < 1):
            errores.append(f"{donde}: «orden» debe ser un entero desde 1")
        url = f.get("url")
        if "url" in f and not (isinstance(url, str) and url.startswith(HOSTS_LIGA)):
            errores.append(f"{donde}: «url» debe empezar con {' o '.join(HOSTS_LIGA)}")
        archivo = f.get("archivo")
        if archivo is not None and not (_texto(archivo) and _archivo_ok(archivo)):
            errores.append(f"{donde}: «archivo» debe ser una ruta relativa a la carpeta de videos")
        texto = f.get("texto", "")
        if not isinstance(texto, str):
            errores.append(f"{donde}: «texto» debe ser texto")
        if not _texto(archivo) and not _texto(texto):
            errores.append(f"{donde}: no hay nada que indexar (ni «archivo» ni «texto»)")
        if f.get("nivel") is not None and f["nivel"] not in NIVELES:
            errores.append(f"{donde}: «nivel» debe ser uno de {', '.join(NIVELES)}")
        if f.get("herramienta") is not None and not _texto(f["herramienta"]):
            errores.append(f"{donde}: «herramienta» vacía")
        dur = f.get("duracion_min")
        if dur is not None and (isinstance(dur, bool) or not isinstance(dur, (int, float)) or dur <= 0):
            errores.append(f"{donde}: «duracion_min» debe ser un número positivo")
        if "visible" in f and not isinstance(f["visible"], bool):
            errores.append(f"{donde}: «visible» debe ser true o false")

        if len(errores) == antes:
            lecciones.append(Leccion(
                id=id_, curso=f["curso"].strip(), orden=orden, titulo=f["titulo"].strip(),
                url=url, modulo=f.get("modulo"), archivo=archivo, texto=texto or "",
                duracion_min=dur, nivel=f.get("nivel"), herramienta=f.get("herramienta"),
                visible=f.get("visible", True)))
    errores += _errores_cursos(datos.get("cursos"), filas)
    if errores:
        raise CatalogoInvalido(errores)
    return lecciones


def _errores_cursos(cursos, filas: list) -> list[str]:
    """El campo opcional «cursos»: una lista sin repetidos con nombres de curso que existen.
    Un nombre mal escrito mandaría ese curso al final sin que nadie lo note: es error."""
    if cursos is None:
        return []
    if not isinstance(cursos, list) or not all(_texto(c) for c in cursos):
        return ["«cursos» debe ser una lista de nombres de curso"]
    existentes = {f["curso"].strip() for f in filas if isinstance(f, dict) and _texto(f.get("curso"))}
    errores, vistos = [], set()
    for c in (c.strip() for c in cursos):
        if c in vistos:
            errores.append(f"«cursos»: «{c}» está repetido")
        elif c not in existentes:
            errores.append(f"«cursos»: «{c}» no es el curso de ninguna lección (¿mal escrito?)")
        vistos.add(c)
    return errores


def cargar_con_cursos(ruta: Path = RUTA) -> tuple[list[Leccion], list[str]]:
    """Las lecciones y el orden de los cursos («cursos»; vacío si el catálogo no lo trae)."""
    if not ruta.exists():
        raise CatalogoInvalido([f"no existe {ruta} — cópialo de {EJEMPLO.name} y llénalo"])
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    lecciones = validar(datos)
    return lecciones, [c.strip() for c in datos.get("cursos") or []]


def cargar(ruta: Path = RUTA) -> list[Leccion]:
    return cargar_con_cursos(ruta)[0]


def por_id(lecciones: list[Leccion]) -> dict[str, Leccion]:
    return {l.id: l for l in lecciones}


def ids_buscables(lecciones: list[Leccion], cursos: list[str] | None = None) -> list[str]:
    """Las lecciones que pueden salir en una búsqueda: visibles y, si se pide,
    de esos cursos. Se manda a Pinecone como filtro; ocultar es inmediato."""
    return [l.id for l in lecciones if l.visible and (cursos is None or l.curso in cursos)]


def _alfabetico(texto: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto)
                          if not unicodedata.combining(c))
    return sin_acentos.casefold()


def orden_de_lecciones(lecciones: list[Leccion],
                       cursos: list[str] = ()) -> tuple[dict[str, tuple], list[str]]:
    """La llave con la que se recorre el Aula, por lección: (curso, módulo, orden).

    - Cursos: en el orden de «cursos»; los que no están ahí van después, por orden
      alfabético, y se devuelven aparte para avisar.
    - Módulos de un curso: en el orden en que aparecen en el catálogo (no hay otro dato).
    - Dentro del módulo: «orden».
    """
    lugar = {c: i for i, c in enumerate(cursos)}
    faltan = sorted({l.curso for l in lecciones} - set(lugar), key=_alfabetico)
    for c in faltan:
        lugar[c] = len(lugar)
    modulo: dict[tuple, int] = {}
    for l in lecciones:
        modulo.setdefault((l.curso, l.modulo), len(modulo))
    llaves = {l.id: (lugar[l.curso], modulo[(l.curso, l.modulo)], l.orden) for l in lecciones}
    return llaves, faltan


def anterior(lecciones: list[Leccion], leccion_id: str,
             llaves: dict[str, tuple]) -> Leccion | None:
    """La lección visible que va justo antes en el mismo curso (salta los números que falten);
    None si es la primera. Una sola: nada de cadenas largas."""
    actual = por_id(lecciones).get(leccion_id)
    if actual is None:
        return None
    antes = [l for l in lecciones if l.curso == actual.curso and l.visible
             and llaves[l.id] < llaves[actual.id]]
    return max(antes, key=lambda l: llaves[l.id], default=None)


def minuto(segundos: float) -> str:
    """760.4 → «12:40»; 3725 → «1:02:05». Para escribir «Míralo desde el 12:40»."""
    s = int(segundos)
    h, resto = divmod(s, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
