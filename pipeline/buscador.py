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
from typing import Protocol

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
