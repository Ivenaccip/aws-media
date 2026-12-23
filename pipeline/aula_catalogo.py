"""Catálogo de lecciones del Aula: el contrato de entrada del RAG de clases.

Vive en `media/library/aula/catalogo.json` (una fila por lección) y lo llena el
dueño como pueda: a mano, con una exportación o con su herramienta. La ingesta
(tools/ingesta_aula.py) lee este archivo (docs/os-v4/HANDOFF-RAG.md §3.1). Desde G2
(docs/AULA-GRABACIONES.md) «Pregúntale a la clase» lee la tabla `clases` (ver
`desde_tabla`), que se llena desde aquí con tools/aula_a_tabla.py.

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
# Opcional, junto a "lecciones": "familias", el orden del Aula (lo decide el dueño):
#   "familias": [{"nombre": "Academia de Fundamentos", "primero": true,
#                 "cursos": ["Prompting", "Flash Básico"]},
#                {"nombre": "Claude", "cursos": ["Claude 101", "Claude Chrome", "Claude Cowork"]}]
# Las familias con "primero" van antes que todo, en el orden en que están escritas. Las
# demás no tienen orden entre ellas: en cada búsqueda va antes la que trae la lección con
# más puntaje. Dentro de una familia, los cursos van en el orden de su lista. Un curso que
# no está en ninguna va al final, por orden alfabético (y `buscar` lo avisa).
CAMPOS_FAMILIA = {"nombre", "cursos", "primero"}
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


@dataclass(frozen=True)
class Familia:
    nombre: str
    cursos: tuple[str, ...]     # en el orden en que se recorren
    primero: bool = False       # va antes que todo; si no, su lugar depende de la búsqueda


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
    if "cursos" in datos:
        errores.append("«cursos» ya no se usa: el orden va en «familias» "
                       "(docs/AULA-RAG.md, decisión 8)")
    errores += _leer_familias(datos.get("familias"), filas)[1]
    if errores:
        raise CatalogoInvalido(errores)
    return lecciones


def _leer_familias(valor, filas: list) -> tuple[list[Familia], list[str]]:
    """El campo opcional «familias». Un curso mal escrito se iría al final sin que nadie lo
    note, y uno en dos familias no tendría un solo lugar: los dos son error."""
    if valor is None:
        return [], []
    if not isinstance(valor, list):
        return [], ["«familias» debe ser una lista de {\"nombre\", \"cursos\"}"]
    existentes = {f["curso"].strip() for f in filas if isinstance(f, dict) and _texto(f.get("curso"))}
    familias, errores = [], []
    nombres: set[str] = set()
    donde_va: dict[str, str] = {}
    for i, f in enumerate(valor):
        donde = f"familias[{i}]"
        if not isinstance(f, dict):
            errores.append(f"{donde}: debe ser un objeto")
            continue
        antes = len(errores)
        for campo in sorted(set(f) - CAMPOS_FAMILIA):
            errores.append(f"{donde}: campo desconocido «{campo}»")
        nombre = f.get("nombre")
        if not _texto(nombre):
            errores.append(f"{donde}: falta «nombre»")
        else:
            nombre = nombre.strip()
            donde = f"{donde} ({nombre})"
            if nombre in nombres:
                errores.append(f"{donde}: la familia está repetida")
            nombres.add(nombre)
        cursos = f.get("cursos")
        if not isinstance(cursos, list) or not cursos or not all(_texto(c) for c in cursos):
            errores.append(f"{donde}: «cursos» debe ser una lista con al menos un nombre de curso")
            cursos = []
        for c in (c.strip() for c in cursos):
            if c in donde_va:
                errores.append(f"{donde}: «{c}» ya está en «{donde_va[c]}»; un curso va en una "
                               "sola familia")
            elif c not in existentes:
                errores.append(f"{donde}: «{c}» no es el curso de ninguna lección (¿mal escrito?)")
            donde_va.setdefault(c, nombre if _texto(nombre) else donde)
        if not isinstance(f.get("primero", False), bool):
            errores.append(f"{donde}: «primero» es true o false")
        if len(errores) == antes:
            familias.append(Familia(nombre, tuple(c.strip() for c in cursos), f.get("primero", False)))
    return familias, errores


def cargar_con_familias(ruta: Path = RUTA) -> tuple[list[Leccion], list[Familia]]:
    """Las lecciones y las familias de cursos («familias»; vacía si el catálogo no la trae)."""
    if not ruta.exists():
        raise CatalogoInvalido([f"no existe {ruta} — cópialo de {EJEMPLO.name} y llénalo"])
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    lecciones = validar(datos)
    return lecciones, _leer_familias(datos.get("familias"), datos["lecciones"])[0]


def cargar(ruta: Path = RUTA) -> list[Leccion]:
    return cargar_con_familias(ruta)[0]


def por_id(lecciones: list[Leccion]) -> dict[str, Leccion]:
    return {l.id: l for l in lecciones}


RELLENO = "POR-LLENAR"     # la liga de relleno del borrador (aula_borrador.LIGA_POR_LLENAR)


def liga_publica(url) -> str | None:
    """La liga que se le puede enseñar al alumno, o None.

    Tiene que ser http(s) con host y no ser el relleno «https://www.skool.com/POR-LLENAR-<id>», que
    tiene forma de liga de Skool pero no lleva a ninguna lección (23 dic 2026: 4 de 85 lecciones)."""
    if not isinstance(url, str) or RELLENO.casefold() in url.casefold():
        return None
    from urllib.parse import urlsplit
    partes = urlsplit(url.strip())
    if partes.scheme not in ("http", "https") or not partes.netloc:
        return None
    return url.strip()


def ids_buscables(lecciones: list[Leccion], cursos: list[str] | None = None) -> list[str]:
    """Las lecciones que pueden salir en una búsqueda: visibles y, si se pide,
    de esos cursos. Se manda a Pinecone como filtro; ocultar es inmediato."""
    return [l.id for l in lecciones if l.visible and (cursos is None or l.curso in cursos)]


def alfabetico(texto: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto)
                          if not unicodedata.combining(c))
    return sin_acentos.casefold()


# El primer elemento de la llave de una lección: en qué bloque del Aula va.
BLOQUE_PRIMERO, BLOQUE_LIBRE, BLOQUE_SIN_FAMILIA = 0, 1, 2


@dataclass(frozen=True)
class OrdenAula:
    llaves: dict[str, tuple]    # por lección: (bloque, familia, curso, módulo, orden)
    libres: dict[str, str]      # lección → su familia, si esa familia no tiene lugar fijo
    familia_de: dict[str, str]  # curso → su familia
    sin_familia: list[str]      # cursos que no están en ninguna, por orden alfabético


def orden_de_lecciones(lecciones: list[Leccion], familias: list[Familia] = ()) -> OrdenAula:
    """Con qué llave se recorre el Aula, por lección: (bloque, familia, curso, módulo, orden).

    - Bloques: primero las familias con «primero», en su orden; luego las demás (en la ruta
      de una búsqueda se ordenan por puntaje: `libres` le dice a buscador.ruta_por_curso
      cuáles son); al final los cursos sin familia, por orden alfabético.
    - Cursos de una familia: en el orden de su lista.
    - Módulos de un curso: en el orden en que aparecen en el catálogo (no hay otro dato).
    - Dentro del módulo: «orden».
    """
    lugar: dict[str, tuple] = {}
    for i, f in enumerate(familias):
        for j, c in enumerate(f.cursos):
            lugar[c] = (BLOQUE_PRIMERO if f.primero else BLOQUE_LIBRE, i, j)
    sin_familia = sorted({l.curso for l in lecciones} - set(lugar), key=alfabetico)
    for j, c in enumerate(sin_familia):
        lugar[c] = (BLOQUE_SIN_FAMILIA, 0, j)
    modulo: dict[tuple, int] = {}
    for l in lecciones:
        modulo.setdefault((l.curso, l.modulo), len(modulo))
    familia_de = {c: f.nombre for f in familias for c in f.cursos}
    return OrdenAula(
        llaves={l.id: (*lugar[l.curso], modulo[(l.curso, l.modulo)], l.orden) for l in lecciones},
        libres={l.id: familia_de[l.curso] for l in lecciones
                if lugar[l.curso][0] == BLOQUE_LIBRE},
        familia_de=familia_de, sin_familia=sin_familia)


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


# ------------------------------------------------------------------ desde la tabla `clases` (G2)
# Desde Grabaciones (docs/AULA-GRABACIONES.md, C-D1) el catálogo vive en la tabla `clases` de
# DynamoDB: una lección es una clase con `curso`; su `numero` es el «orden» y `leccion_id` el id de
# aquí (el prefijo en Pinecone). catalogo.json queda como la copia en la imagen para dev local y
# para un entorno cuya tabla aún no trae lecciones.

def leccion_de_fila(f: dict) -> Leccion:
    """Una fila de la tabla (`pipeline.dynamo.clases.lecciones_del_aula`) → Leccion. Visible = en
    línea (`publicada`)."""
    dur = f.get("duracion_s")
    return Leccion(id=f.get("leccion_id") or f["id"], curso=f["curso"], orden=int(f["numero"]),
                   titulo=f["titulo"], url=f.get("liga") or (f.get("loom") or {}).get("url") or "",
                   modulo=f.get("modulo"), archivo=f.get("archivo"),
                   duracion_min=round(float(dur) / 60, 1) if dur else None,
                   nivel=f.get("nivel"), herramienta=f.get("herramienta"),
                   visible=bool(f.get("publicada")))


def desde_tabla(filas: list[dict], familias: list[dict]) -> tuple[list[Leccion], list[Familia]]:
    """Las lecciones VIVAS de la tabla y las familias guardadas (`familias_leer`).

    Una lección que se está sustituyendo tiene dos filas vivas con el mismo `leccion_id`: la vieja
    (en línea) y la nueva (sin publicar, con `sustituye`). Sale la que está en línea; la nueva no
    existe para el alumno hasta el paso `cambio`."""
    por_leccion: dict[str, dict] = {}
    for f in sorted(filas, key=lambda f: f["id"]):
        if f.get("archivada_en") or not f.get("curso"):
            continue
        clave = f.get("leccion_id") or f["id"]
        previa = por_leccion.get(clave)
        if previa is None or (f.get("publicada") and not previa.get("publicada")) \
                or (previa.get("sustituye") and not f.get("sustituye")):
            por_leccion[clave] = f
    lecciones = [leccion_de_fila(f) for f in por_leccion.values()]
    lecciones.sort(key=lambda l: (alfabetico(l.curso), l.orden, l.id))
    salida = []
    for f in familias or []:
        if not isinstance(f, dict) or not _texto(f.get("nombre")) or not isinstance(f.get("cursos"), list):
            continue
        salida.append(Familia(f["nombre"].strip(), tuple(c.strip() for c in f["cursos"] if _texto(c)),
                              bool(f.get("primero", False))))
    return lecciones, salida
