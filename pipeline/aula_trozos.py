"""Troceo del corpus del Aula: canónico de transcript (y texto escrito) → registros.

Parámetros de docs/DISENO-GUIA.md §4.7, con el modelo de embedding de Pinecone
`llama-text-embed-v2` en mente:

- La unidad es el segmento del canónico (cierra en puntuación final o en una
  pausa de 0.8 s, tools/normalizers/common.py). Un segmento que solo pase el
  tope se parte por palabras.
- Un trozo junta segmentos hasta llegar a MIN_CARACTERES, sin pasar de
  MAX_CARACTERES, y comparte su último segmento con el siguiente (solape de 1),
  para que una idea partida a la mitad salga en los dos.
- Una cola de menos de COLA_MIN caracteres se funde con el trozo anterior si cabe.
- `inicio_s`/`fin_s` son tiempos reales de las palabras, contra el archivo que
  se transcribió (el mismo que está publicado).
- El texto embebido lleva el curso y el título adelante; el minuto no va en el
  texto, va aparte. Un texto que pase TOPE_EMBEBIDO truena: nunca se corta en silencio.
- Si la lección tiene resumen vigente (pipeline/aula_resumen.py), `con_contexto` mete
  una línea «Contexto: …» entre el encabezado y lo dicho, y agrega el registro del
  resumen (`<id>#r#0`, tipo «resumen», sin minutos).

Un registro trae SOLO los campos de CAMPOS_REGISTRO. Nada de la persona, ni la
liga, ni el título para mostrar: eso lo pone el catálogo al responder.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace

from pipeline.aula_catalogo import Leccion

MIN_CARACTERES = 1200
MAX_CARACTERES = 2000
COLA_MIN = 400
TOPE_EMBEBIDO = 2800        # encabezado (título ≤ 200) + contexto (≤ 400) + cuerpo (≤ 2000)
VERSION_CORPUS = 2          # 2: línea de contexto y registro de resumen
MARCA_CONTEXTO = "Contexto: "
CAMPOS_REGISTRO = frozenset({"_id", "texto", "leccion_id", "tipo", "inicio_s", "fin_s",
                             "version_corpus"})


class CanonicoAjeno(ValueError):
    """El transcript no es de esta lección o no es un canónico que sepamos leer."""


@dataclass(frozen=True)
class Unidad:
    texto: str
    inicio_s: float | None = None
    fin_s: float | None = None


@dataclass(frozen=True)
class Trozo:
    clave: str
    leccion_id: str
    tipo: str            # "video" · "texto" · "resumen"
    texto: str           # lo que se embebe: encabezado + [contexto] + cuerpo
    cuerpo: str          # solo lo hablado o escrito (para el fragmento)
    inicio_s: float | None
    fin_s: float | None

    def registro(self) -> dict:
        r = {"_id": self.clave, "texto": self.texto, "leccion_id": self.leccion_id,
             "tipo": self.tipo, "version_corpus": VERSION_CORPUS}
        if self.inicio_s is not None:
            r["inicio_s"] = round(self.inicio_s, 2)
            r["fin_s"] = round(self.fin_s, 2)
        return r


def encabezado(leccion: Leccion) -> str:
    return f"Curso: {leccion.curso} · Lección {leccion.orden}: {leccion.titulo}"


def prefijo(leccion_id: str) -> str:
    """Todas las claves de una lección empiezan así: sirve para listar y limpiar."""
    return f"{leccion_id}#"


def huella(cuerpo: str) -> str:
    """Amarra un contexto generado al texto exacto del trozo."""
    return hashlib.sha1(cuerpo.encode("utf-8")).hexdigest()[:16]


def _medir(leccion: Leccion, texto: str) -> None:
    if len(texto) > TOPE_EMBEBIDO:
        raise ValueError(f"{leccion.id}: un trozo mide {len(texto)} caracteres "
                         f"(tope {TOPE_EMBEBIDO}); acorta el título o revisa el troceo")


def _partir_palabras(palabras: list[tuple[str, float | None, float | None]]) -> list[Unidad]:
    """Palabras (texto, inicio, fin) → unidades de MAX_CARACTERES o menos."""
    unidades, actual, largo = [], [], 0
    for p in palabras:
        extra = len(p[0]) + (1 if actual else 0)
        if actual and largo + extra > MAX_CARACTERES:
            unidades.append(actual)
            actual, largo = [], 0
            extra = len(p[0])
        actual.append(p)
        largo += extra
    if actual:
        unidades.append(actual)
    return [Unidad(" ".join(x[0] for x in u), u[0][1], u[-1][2]) for u in unidades]


def unidades_video(canonico: dict) -> list[Unidad]:
    palabras = canonico["words"]
    unidades: list[Unidad] = []
    for seg in canonico["segments"]:
        ws = palabras[seg["first_word"]:seg["last_word"] + 1]
        texto = " ".join(w["text"] for w in ws)
        if len(texto) <= MAX_CARACTERES:
            unidades.append(Unidad(texto, ws[0]["start"], ws[-1]["end"]))
        else:
            unidades.extend(_partir_palabras([(w["text"], w["start"], w["end"]) for w in ws]))
    return unidades


def unidades_texto(texto: str) -> list[Unidad]:
    unidades: list[Unidad] = []
    for parrafo in re.split(r"\n\s*\n|\n", texto):
        parrafo = " ".join(parrafo.split())
        if not parrafo:
            continue
        if len(parrafo) <= MAX_CARACTERES:
            unidades.append(Unidad(parrafo))
        else:
            unidades.extend(_partir_palabras([(p, None, None) for p in parrafo.split(" ")]))
    return unidades


def _largo(unidades: list[Unidad], a: int, b: int) -> int:
    return sum(len(u.texto) for u in unidades[a:b]) + (b - a - 1)


def agrupar(unidades: list[Unidad], *, solape: bool) -> list[tuple[int, int]]:
    """Rangos [a, b) de unidades, cada uno un trozo."""
    rangos: list[tuple[int, int]] = []
    i, n = 0, len(unidades)
    while i < n:
        j, largo = i, 0
        while j < n:
            extra = len(unidades[j].texto) + (1 if j > i else 0)
            if j > i and largo + extra > MAX_CARACTERES:
                break
            largo += extra
            j += 1
            if largo >= MIN_CARACTERES:
                break
        rangos.append((i, j))
        if j >= n:
            break
        i = j - 1 if solape and j - 1 > i else j
    if len(rangos) >= 2:
        (a0, b0), (a1, b1) = rangos[-2], rangos[-1]
        if _largo(unidades, a1, b1) < COLA_MIN and _largo(unidades, a0, b1) <= MAX_CARACTERES:
            rangos[-2:] = [(a0, b1)]
    return rangos


def _trozos(leccion: Leccion, unidades: list[Unidad], tipo: str, solape: bool) -> list[Trozo]:
    cabeza = encabezado(leccion)
    letra = "v" if tipo == "video" else "t"
    trozos = []
    for n, (a, b) in enumerate(agrupar(unidades, solape=solape)):
        cuerpo = " ".join(u.texto for u in unidades[a:b])
        texto = f"{cabeza}\n{cuerpo}"
        _medir(leccion, texto)
        trozos.append(Trozo(f"{leccion.id}#{letra}#{n}", leccion.id, tipo, texto, cuerpo,
                            unidades[a].inicio_s, unidades[b - 1].fin_s))
    return trozos


def trocear_leccion(leccion: Leccion, canonico: dict | None = None) -> list[Trozo]:
    """Los trozos de una lección: los del video (si hay canónico) y los del texto escrito."""
    trozos: list[Trozo] = []
    if canonico is not None:
        if canonico.get("schema_version") != "1.0":
            raise CanonicoAjeno(f"{leccion.id}: schema_version {canonico.get('schema_version')!r} "
                                "no soportada (se lee 1.0)")
        if canonico["source"]["id"] != leccion.id:
            raise CanonicoAjeno(f"{leccion.id}: el transcript es de «{canonico['source']['id']}»")
        trozos += _trozos(leccion, unidades_video(canonico), "video", solape=True)
    if leccion.texto.strip():
        trozos += _trozos(leccion, unidades_texto(leccion.texto), "texto", solape=False)
    return trozos


def con_contexto(leccion: Leccion, trozos: list[Trozo], contextos: list[str], *,
                 resumen: str | None = None, temas: list[str] = ()) -> list[Trozo]:
    """Cada trozo con su línea de contexto, y al final el registro del resumen."""
    if len(contextos) != len(trozos):
        raise ValueError(f"{leccion.id}: {len(contextos)} contextos para {len(trozos)} trozos")
    cabeza = encabezado(leccion)
    nuevos = []
    for t, c in zip(trozos, contextos):
        texto = f"{cabeza}\n{MARCA_CONTEXTO}{c}\n{t.cuerpo}"
        _medir(leccion, texto)
        nuevos.append(replace(t, texto=texto))
    if resumen:
        texto = f"{cabeza}\nResumen: {resumen}" + (f"\nTemas: {', '.join(temas)}" if temas else "")
        _medir(leccion, texto)
        nuevos.append(Trozo(f"{leccion.id}#r#0", leccion.id, "resumen", texto, resumen, None, None))
    return nuevos


def contexto_de(trozo: Trozo) -> str | None:
    """La línea de contexto de un trozo, si la tiene (para mostrarla en los reportes)."""
    partes = trozo.texto.split("\n", 2)
    if len(partes) == 3 and partes[1].startswith(MARCA_CONTEXTO):
        return partes[1][len(MARCA_CONTEXTO):]
    return None
