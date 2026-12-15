"""Borrador del catálogo del Aula a partir de los NOMBRES de los videos (no los abre).

Recibe la lista de la carpeta de videos (ruta relativa y tamaño) y las filas que ya tiene
`catalogo.json`, y propone una lección por video nuevo: `id`, `curso`, `modulo`, `orden`,
`titulo`, `url` y `archivo`. Es un BORRADOR para que el dueño lo revise; quien lo escribe
(`tools/ingesta_aula.py catalogo-borrador`) nunca lo pone encima de `catalogo.json`.

DE DÓNDE SALE CADA CAMPO

- `curso`: la primera carpeta («Bot WPP/…» → «Bot WPP»). Si el catálogo ya tiene una
  lección de esa carpeta, se usa SU curso («Bot de WhatsApp»): el dueño ya lo corrigió.
- `modulo`: las carpetas de en medio, si hay («Curso/Módulo 2/clase.mp4» → «Módulo 2»).
- `orden` y `titulo`: del nombre. «FIA_WPP_1_Formas de conectar» → 1 y «Formas de conectar»;
  «Clase 01 - Claude 101» → 1 y «Claude 101». Un número con decimales («Veo 3.1») no es un
  orden. Si hay «clase», «lección» o «video» antes de un número, ese número gana.
- `id`: la carpeta en minúsculas y con guiones, más el orden a dos cifras («bot-wpp-04»),
  igual que los del piloto. Nunca repite un id del catálogo: es el prefijo de las claves en
  Pinecone y cambiarlo deja trozos huérfanos.
- `url`: `https://www.skool.com/POR-LLENAR-<id>`. El validador la acepta y `validar` avisa
  que falta (la liga no va a Pinecone, así que no frena la ingesta).

LO QUE NO SE DECIDE POR EL NOMBRE NO ENTRA A `lecciones`

Va a `revisar`, con sus motivos y, si se puede, la fila propuesta lista para copiar:
archivos vacíos (0 bytes), sueltos en la raíz, que dicen «borrar», sin número de lección,
que juntan dos lecciones («11y12»), o que parecen otra versión de una lección que ya está
(mismo curso y número, o mismo título). Así nada se transcribe dos veces ni se paga de más
sin que el dueño lo decida.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from pipeline import aula_catalogo

LIGA_POR_LLENAR = "https://www.skool.com/POR-LLENAR-"

# Un número de lección: no pegado a letras, y sin decimales ni «3.1» (eso es una versión).
# Puede venir como rango: «11y12», «11 y 12», «11-12», «11 & 12».
# «_» cuenta como separador («FIA_WPP_1_…»); una letra o un punto pegados, no («v2», «3.1»).
_NUMERO = re.compile(
    r"(?<![^\W_])(?<!\.)(\d{1,3})(?:\s*(?:y|&|-|al|a)\s*(\d{1,3}))?(?![^\W_])(?!\.\d)",
    re.IGNORECASE)
_FECHA = re.compile(r"(?<!\d)\d{4}[-_.]\d{1,2}[-_.]\d{1,2}(?!\d)")   # 2024-05-01: no es un orden
_PALABRA_LECCION = re.compile(
    r"\b(clase|lecci[oó]n|leccion|video|v[ií]deo|cap[ií]tulo|episodio|parte)\s*$", re.IGNORECASE)
_PALABRAS_SOBRAN = {"clase", "leccion", "lección", "video", "vídeo", "capitulo", "capítulo",
                    "episodio", "parte"}
_CODIGO = re.compile(r"^[A-Z0-9]{2,5}$")           # FIA, WPP, SJC: prefijos de nombre de archivo
_SE_BORRA = re.compile(r"\b(borrar|eliminar|no\s+usar|descartar|descartado)\b", re.IGNORECASE)
_MARCA_COPIA = re.compile(
    r"(?:\s*\(\d+\)|(?:^|[\s_-]+)(?:copia(?:\s*\d+)?|copy(?:\s*\d+)?|final|nuevo|new|v\d+))\s*$",
    re.IGNORECASE)
_SEPARADORES = " _-.:|·"
_RESERVA_CHOQUE = 3                                 # «-2» … «-99» si el id ya existe


@dataclass
class Video:
    archivo: str                 # ruta relativa, con «/»
    tamano: int
    carpeta: str | None          # la primera carpeta (el curso)
    modulo: str | None
    orden: int | None
    hasta: int | None            # «11y12» → orden 11, hasta 12
    titulo: str
    motivos: list[str] = field(default_factory=list)


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def slug(texto: str, maximo: int = aula_catalogo.MAX_ID) -> str:
    """«Bot WPP» → «bot-wpp»; «Marketing v2.0» → «marketing-v2-0». Cabe en un id del catálogo."""
    s = re.sub(r"[^a-z0-9]+", "-", sin_acentos(texto).lower()).strip("-")
    return s[:maximo].strip("-")


def _limpiar_titulo(texto: str) -> str:
    texto = texto.replace("_", " ")
    texto = re.sub(r"\s+", " ", texto).strip(_SEPARADORES + " ")
    return texto[:aula_catalogo.MAX_TITULO].strip()


def _titulo_clave(titulo: str) -> str:
    """Para comparar títulos: sin acentos, sin «copia»/«(1)»/«final» al final, sin separadores."""
    t = sin_acentos(titulo).lower().replace("_", " ")
    anterior = None
    while anterior != t:
        anterior, t = t, _MARCA_COPIA.sub("", t).strip()
    return re.sub(r"[\s\-:|·]+", " ", t).strip()


def leer_nombre(stem: str) -> tuple[int | None, int | None, str]:
    """(orden, hasta, título) a partir del nombre sin extensión."""
    sin_fechas = _FECHA.sub(lambda m: " " * len(m.group()), stem)   # mismas posiciones
    numeros = list(_NUMERO.finditer(sin_fechas))
    if not numeros:
        return None, None, _limpiar_titulo(stem)
    elegido = next((m for m in numeros if _PALABRA_LECCION.search(stem[:m.start()].replace("_", " "))),
                   numeros[0])
    orden = int(elegido.group(1))
    hasta = int(elegido.group(2)) if elegido.group(2) else None
    if hasta is not None and hasta <= orden:
        hasta = None                                    # «3-1» no es un rango
    despues = _limpiar_titulo(stem[elegido.end():])
    if despues:
        return orden or None, hasta, despues
    antes = [t for t in re.split(r"[\s_\-.]+", stem[:elegido.start()])
             if t and not _CODIGO.match(t) and t.lower() not in _PALABRAS_SOBRAN]
    return orden or None, hasta, _limpiar_titulo(" ".join(antes))


def leer_video(archivo: str, tamano: int) -> Video:
    ruta = PurePosixPath(archivo)
    carpetas = ruta.parts[:-1]
    orden, hasta, titulo = leer_nombre(ruta.stem)
    v = Video(archivo=archivo, tamano=tamano, carpeta=carpetas[0] if carpetas else None,
              modulo=" / ".join(carpetas[1:]) or None, orden=orden, hasta=hasta, titulo=titulo)
    if tamano == 0:
        v.motivos.append("pesa 0 bytes: no tiene video")
    if v.carpeta is None:
        v.motivos.append("está suelto en la raíz: no se sabe de qué curso es")
    if _SE_BORRA.search(ruta.stem.replace("_", " ")):
        v.motivos.append("el nombre dice que se borra")
    if orden is None:
        v.motivos.append("el nombre no trae número de lección")
    if hasta is not None:
        v.motivos.append(f"junta las lecciones {orden} a {hasta} en un solo archivo")
    if not titulo:
        v.motivos.append("no se pudo sacar el título del nombre")
    return v


def _ordenes(orden: int | None, hasta: int | None) -> range:
    if orden is None:
        return range(0)
    return range(orden, (hasta or orden) + 1)


def proponer(archivos: list[tuple[str, int]], filas: list[dict]) -> dict:
    """El borrador: {"version", "lecciones", "revisar", "resumen"}.

    `archivos`: (ruta relativa con «/», tamaño en bytes) de cada video de la carpeta.
    `filas`: las lecciones que ya tiene `catalogo.json`, tal cual (ya validadas). Van primero
    y sin cambios en `lecciones`, para que el borrador completo pueda reemplazar al catálogo.
    """
    # Windows no distingue mayúsculas: «bot wpp/…» en el catálogo es el mismo archivo.
    en_catalogo = {_llave(f["archivo"]) for f in filas if f.get("archivo")}
    en_carpeta = {_llave(a) for a, _ in archivos}
    curso_de_carpeta: dict[str, str] = {}
    for f in filas:
        if f.get("archivo"):
            partes = PurePosixPath(str(f["archivo"]).replace("\\", "/")).parts
            if len(partes) > 1:
                curso_de_carpeta.setdefault(partes[0], f["curso"])

    nuevos = [leer_video(a, t) for a, t in sorted(archivos) if _llave(a) not in en_catalogo]
    no_estan = [str(f["archivo"]).replace("\\", "/") for f in filas
                if f.get("archivo") and _llave(f["archivo"]) not in en_carpeta]

    # Versiones de la misma lección: por (carpeta, módulo, número) y por (carpeta, módulo, título).
    # Las filas del catálogo cuentan: un FIA_WPP_1 nuevo choca con la bot-wpp-01 que ya está.
    por_numero: dict[tuple, list[str]] = {}
    por_titulo: dict[tuple, list[str]] = {}
    for f in filas:
        if not f.get("archivo"):
            continue
        a = str(f["archivo"]).replace("\\", "/")
        partes = PurePosixPath(a).parts
        carpeta, modulo = (partes[0] if len(partes) > 1 else None), " / ".join(partes[1:-1]) or None
        por_numero.setdefault((carpeta, modulo, f["orden"]), []).append(a)
        por_titulo.setdefault((carpeta, modulo, _titulo_clave(f["titulo"])), []).append(a)
    for v in nuevos:
        for n in _ordenes(v.orden, v.hasta):
            por_numero.setdefault((v.carpeta, v.modulo, n), []).append(v.archivo)
        if v.titulo:
            por_titulo.setdefault((v.carpeta, v.modulo, _titulo_clave(v.titulo)), []).append(v.archivo)
    for v in nuevos:
        otros_n = sorted({a for n in _ordenes(v.orden, v.hasta)
                          for a in por_numero[(v.carpeta, v.modulo, n)] if a != v.archivo})
        if otros_n:
            v.motivos.append("otro archivo trae el mismo número de lección: "
                             + ", ".join(f"«{a}»" for a in otros_n))
        otros_t = sorted(a for a in por_titulo.get((v.carpeta, v.modulo, _titulo_clave(v.titulo)), [])
                         if a != v.archivo and a not in otros_n) if v.titulo else []
        if otros_t:
            v.motivos.append("parece otra versión de " + ", ".join(f"«{a}»" for a in otros_t))

    usados = {f["id"] for f in filas}
    lecciones, revisar = [], []
    for v in sorted(nuevos, key=lambda v: (v.carpeta or "", v.modulo or "", v.orden or 10**6,
                                          v.archivo)):
        propuesta = None if v.tamano == 0 else _fila(v, curso_de_carpeta, usados)
        if v.motivos:
            revisar.append({"archivo": v.archivo, "motivos": v.motivos, "propuesta": propuesta})
        else:
            lecciones.append(propuesta)

    return {
        "version": aula_catalogo.VERSION,
        "lecciones": [dict(f) for f in filas] + lecciones,
        "revisar": revisar,
        "resumen": {"videos": len(archivos), "ya_en_catalogo": len(archivos) - len(nuevos),
                    "nuevas": len(lecciones), "por_revisar": len(revisar),
                    "del_catalogo_sin_archivo": no_estan},
    }


def _llave(archivo) -> str:
    # NFC: una carpeta que pasó por una Mac trae los acentos separados («o» + acento).
    return unicodedata.normalize("NFC", str(archivo).replace("\\", "/")).casefold()


def _fila(v: Video, curso_de_carpeta: dict[str, str], usados: set[str]) -> dict:
    cola = f"{v.orden:02d}" if v.orden is not None else (slug(v.titulo, 12) or "x")
    espacio = aula_catalogo.MAX_ID - len(cola) - 1 - _RESERVA_CHOQUE
    base = slug(" ".join(p for p in (v.carpeta or "sin-curso", v.modulo) if p), espacio) or "leccion"
    id_ = f"{base}-{cola}"
    candidato, n = id_, 2
    while candidato in usados:
        candidato, n = f"{id_}-{n}", n + 1
    usados.add(candidato)
    fila = {"id": candidato,
            "curso": curso_de_carpeta.get(v.carpeta, v.carpeta) if v.carpeta else "POR-LLENAR",
            "orden": v.orden,
            "titulo": v.titulo or "POR-LLENAR",
            "url": LIGA_POR_LLENAR + candidato,
            "archivo": v.archivo}
    if v.modulo:
        fila["modulo"] = v.modulo
    return fila
