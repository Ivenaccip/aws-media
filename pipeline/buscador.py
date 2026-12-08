"""Interfaz de búsqueda del Aula: lo único que el resto del código conoce.

Dos motores detrás de la misma forma:

- `pinecone` (pipeline/buscador_pinecone.py): el real. Es el ÚNICO archivo que
  importa `pinecone`; cambiar de almacén es cambiar ese archivo.
- `falso`: en memoria, palabras en común en vez de vectores. Para las pruebas
  (cero dólares, cero red) y para ensayar el flujo sin clave.

Se elige con `AULA_BUSCADOR`. Si pide `pinecone` y falta la clave, responde
NoDisponible: nunca cae en silencio al falso (HANDOFF-RAG §4).
"""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Protocol

from pipeline.aula_trozos import MARCA_CONTEXTO


class NoDisponible(RuntimeError):
    pass


@dataclass(frozen=True)
class Hallazgo:
    clave: str           # "sjc-03#v#7"
    leccion_id: str
    puntaje: float       # el del reranker si hubo rerank; si no, el de similitud
    inicio_s: float | None
    fin_s: float | None
    texto: str           # el texto embebido (encabezado + [contexto] + cuerpo)

    @property
    def cuerpo(self) -> str:
        """Lo que se dijo o se escribió: sin el encabezado ni la línea de contexto
        generada (eso ayuda a encontrar, pero no es prueba de nada)."""
        resto = self.texto.split("\n", 1)[1] if "\n" in self.texto else self.texto
        if resto.startswith(MARCA_CONTEXTO) and "\n" in resto:
            resto = resto.split("\n", 1)[1]
        return resto

    @property
    def es_resumen(self) -> bool:
        return "#r#" in self.clave


class Motor(Protocol):
    def subir(self, registros: list[dict]) -> int: ...
    def listar_ids(self, prefijo: str) -> list[str]: ...
    def borrar(self, ids: list[str]) -> None: ...
    def buscar(self, consulta: str, *, lecciones: list[str], k: int,
               rerank: int | None) -> list[Hallazgo]: ...


def _palabras(texto: str) -> Counter:
    return Counter(re.findall(r"\w+", texto.lower()))


def _similitud(a: Counter, b: Counter) -> float:
    comun = sum(min(a[x], b[x]) for x in a.keys() & b.keys())
    return comun / math.sqrt(sum(a.values()) * sum(b.values())) if a and b else 0.0


class BuscadorFalso:
    """En memoria. Mismas reglas que el real: las claves reemplazan, el filtro
    por lección se respeta y el rerank recorta a los N mejores."""

    def __init__(self):
        self.registros: dict[str, dict] = {}

    def subir(self, registros: list[dict]) -> int:
        for r in registros:
            self.registros[r["_id"]] = dict(r)
        return len(registros)

    def listar_ids(self, prefijo: str) -> list[str]:
        return sorted(i for i in self.registros if i.startswith(prefijo))

    def borrar(self, ids: list[str]) -> None:
        for i in ids:
            self.registros.pop(i, None)

    def buscar(self, consulta: str, *, lecciones: list[str], k: int = 20,
               rerank: int | None = 8) -> list[Hallazgo]:
        q = _palabras(consulta)
        permitidas = set(lecciones)
        puntuados = sorted(
            ((_similitud(q, _palabras(r["texto"])), r) for r in self.registros.values()
             if r["leccion_id"] in permitidas),
            key=lambda x: (-x[0], x[1]["_id"]))[:k]
        if rerank:
            puntuados = puntuados[:rerank]
        return [Hallazgo(r["_id"], r["leccion_id"], p, r.get("inicio_s"), r.get("fin_s"), r["texto"])
                for p, r in puntuados if p > 0]


def obtener(modo: str | None = None) -> Motor:
    modo = modo if modo is not None else os.getenv("AULA_BUSCADOR", "")
    if modo == "falso":
        return BuscadorFalso()
    if modo == "pinecone":
        clave = os.getenv("PINECONE_API_KEY", "")
        if not clave:
            raise NoDisponible("falta PINECONE_API_KEY")
        from pipeline.buscador_pinecone import BuscadorPinecone
        return BuscadorPinecone(clave)
    raise NoDisponible(f"buscador no configurado (AULA_BUSCADOR={modo!r}; usa pinecone o falso)")


def buscar(consulta: str, *, lecciones: list[str], k: int = 20, rerank: int | None = 8,
           motor: Motor | None = None) -> list[Hallazgo]:
    """`lecciones`: los ids que pueden salir (aula_catalogo.ids_buscables). Vacía = nada."""
    if not lecciones:
        return []
    motor = motor or obtener()
    return motor.buscar(consulta, lecciones=lecciones, k=k, rerank=rerank)


def mejor_por_leccion(hallazgos: list[Hallazgo]) -> list[Hallazgo]:
    """Un video largo puede llenar todos los resultados: se queda el mejor trozo
    de cada lección, del puntaje más alto al más bajo."""
    mejores: dict[str, Hallazgo] = {}
    for h in hallazgos:
        if h.leccion_id not in mejores or h.puntaje > mejores[h.leccion_id].puntaje:
            mejores[h.leccion_id] = h
    return sorted(mejores.values(), key=lambda h: -h.puntaje)


# ------------------------------------------------------------------ la ruta en el curso

# Provisional hasta R7 (preguntas reales): en el piloto los aciertos quedaron en ≥ 0.898
# y los controles en ≤ 0.005, y un acierto en segundo lugar sin contexto sacó 0.435.
# Es para el puntaje del rerank; sin rerank el puntaje es de similitud y no se compara igual.
CORTE = 0.3
TOLERANCIA_TRAMO_S = 30     # dos trozos a menos de esto se leen como un solo tramo
MAX_TRAMOS = 3              # por lección


@dataclass(frozen=True)
class Tramo:
    inicio_s: float | None      # None: texto escrito de la lección, sin minuto
    fin_s: float | None
    puntaje: float              # el del mejor trozo del tramo
    mejor: Hallazgo             # de ahí sale el fragmento que se muestra


@dataclass(frozen=True)
class Parada:
    """Una lección de la ruta, con sus momentos en orden de tiempo."""
    leccion_id: str
    puntaje: float              # el mejor de la lección (su resumen incluido)
    por_resumen: bool           # su mejor hallazgo fue el resumen
    tramos: tuple[Tramo, ...]   # vacío si solo salió el resumen y ningún minuto


def _tramos(trozos: list[Hallazgo], tolerancia_s: float, maximo: int) -> tuple[Tramo, ...]:
    grupos: list[list] = []     # [inicio, fin, [trozos]]
    for h in sorted((h for h in trozos if h.inicio_s is not None),
                    key=lambda h: (h.inicio_s, h.fin_s if h.fin_s is not None else h.inicio_s)):
        fin = h.fin_s if h.fin_s is not None else h.inicio_s
        if grupos and h.inicio_s <= grupos[-1][1] + tolerancia_s:
            grupos[-1][1] = max(grupos[-1][1], fin)
            grupos[-1][2].append(h)
        else:
            grupos.append([h.inicio_s, fin, [h]])
    tramos = [Tramo(i, f, max(x.puntaje for x in hs), max(hs, key=lambda x: x.puntaje))
              for i, f, hs in grupos]
    tramos += [Tramo(None, None, h.puntaje, h) for h in trozos if h.inicio_s is None]
    mejores = sorted(tramos, key=lambda t: -t.puntaje)[:maximo]
    return tuple(sorted(mejores, key=lambda t: (t.inicio_s is None,
                                                t.inicio_s if t.inicio_s is not None else 0.0,
                                                -t.puntaje)))


def ruta_por_curso(hallazgos: list[Hallazgo], orden: Mapping[str, tuple], *,
                   libres: Mapping[str, str] | None = None,
                   corte: float = CORTE, tolerancia_s: float = TOLERANCIA_TRAMO_S,
                   max_tramos: int = MAX_TRAMOS) -> list[Parada]:
    """Las lecciones que contestan, en el orden en que se recorre el curso.

    1. Qué sale lo decide el puntaje: solo los hallazgos con puntaje ≥ `corte`. El corte va
       ANTES de reordenar; si no, ordenar por curso subiría basura a la cabeza.
    2. En qué orden: `orden` es la llave de cada lección (aula_catalogo.orden_de_lecciones:
       bloque, familia, curso, módulo, orden). Una lección que no está ahí no sale.
       `libres` (opcional): lección → su grupo sin lugar fijo (una familia que no va
       «primero»). Dentro de su bloque (el primer elemento de la llave), esos grupos van del
       que trae la lección con más puntaje en ESTA ruta al que menos; dentro de cada grupo
       manda la llave.
    3. Dentro de cada lección: sus trozos que pasaron, en orden de tiempo; los contiguos o
       encimados (a menos de `tolerancia_s`) se funden en un tramo; a lo más `max_tramos`
       (los de más puntaje). El resumen nunca es un tramo: si la lección pasó solo por su
       resumen, el minuto sale de su mejor trozo aunque no haya pasado el corte (como
       `_para_mostrar` en la herramienta), y si no salió ninguno, la parada va sin tramos.

    No reemplaza a `mejor_por_leccion`: la respuesta directa sigue siendo la de más puntaje.
    """
    por_leccion: dict[str, list[Hallazgo]] = {}
    for h in hallazgos:
        if h.leccion_id in orden:
            por_leccion.setdefault(h.leccion_id, []).append(h)
    paradas = []
    for leccion_id, hs in por_leccion.items():
        pasaron = [h for h in hs if h.puntaje >= corte]
        if not pasaron:
            continue
        mejor = max(pasaron, key=lambda h: h.puntaje)
        trozos = [h for h in pasaron if not h.es_resumen]
        if not trozos:
            otros = [h for h in hs if not h.es_resumen]
            trozos = [max(otros, key=lambda h: h.puntaje)] if otros else []
        paradas.append(Parada(leccion_id, mejor.puntaje, mejor.es_resumen,
                              _tramos(trozos, tolerancia_s, max_tramos)))
    libres = libres or {}
    mejor_del_grupo: dict[str, float] = {}
    for p in paradas:
        grupo = libres.get(p.leccion_id)
        if grupo is not None:
            mejor_del_grupo[grupo] = max(mejor_del_grupo.get(grupo, 0.0), p.puntaje)

    def llave(p: Parada) -> tuple:
        grupo = libres.get(p.leccion_id)
        return (orden[p.leccion_id][0], -mejor_del_grupo[grupo] if grupo is not None else 0.0,
                orden[p.leccion_id], -p.puntaje)
    return sorted(paradas, key=llave)
