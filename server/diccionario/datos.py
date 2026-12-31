"""De dónde salen las palabras del «Diccionario de la IA».

La fuente es la tabla `sistema` del OS (pipeline/dynamo/diccionario.py), pedido del dueño del
27-dic-2026: cambiar una palabra no pide deploy. `foto()` la lee y la guarda `_CADA_S`: un cambio
en la tabla se ve en las páginas en ese tiempo.

En el repo queda una COPIA (palabras.json y palabras/<id>.md). Sirve para tres cosas: cargar la
tabla la primera vez (tools/diccionario_a_tabla.py), correr sin DynamoDB (en local y en las
pruebas), y que la página pública no se caiga si la tabla está vacía o no responde.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

log = logging.getLogger("diccionario")

AQUI = Path(__file__).resolve().parent
_CADA_S = 300.0
GRUPOS_CON_COLOR = 9            # static/glosario.css pinta del 0 al 8

_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Cómo se reconoce la palabra dentro de un texto. No es una expresión regular: solo letras, números,
# espacios y «?» = «la letra de antes es opcional» («tokens?» vale para token y tokens).
_FORMA = re.compile(r"\w[\w ?]{0,59}")
_LIGA = "https://www.skool.com/"
_FECHA = re.compile(r"\d{4}-\d\d-\d\d")
_TEXTOS = {"nombre": 80, "significado": 600, "ejemplo": 600, "explicacion": 8000}
_LISTAS = ("sigue", "tambien", "formas", "sin_enlazar")


class PalabraInvalida(ValueError):
    pass


def validar(p: dict, grupos: int) -> dict:
    """La palabra solo con sus campos, o PalabraInvalida diciendo qué le falta. La tabla la puede
    editar una persona: un renglón malo no debe romper la página pública ni meter otra liga."""
    def exige(bien: bool, que: str) -> None:
        if not bien:
            raise PalabraInvalida(f"{p.get('id')}: {que}")

    exige(isinstance(p.get("id"), str) and bool(_ID.fullmatch(p["id"])) and p["id"] != "palabras", "id")
    for campo, tope in _TEXTOS.items():
        exige(isinstance(p.get(campo), str) and 0 < len(p[campo].strip()) <= tope, campo)
    for campo in _LISTAS:
        exige(isinstance(p.get(campo), list) and all(isinstance(x, str) and x for x in p[campo]), campo)
    exige(all(_FORMA.fullmatch(f) and "??" not in f for f in p["formas"]), "formas")
    for campo in ("familia", "veces"):
        exige(isinstance(p.get(campo), int) and not isinstance(p[campo], bool) and p[campo] >= 0, campo)
    exige(p["familia"] < grupos, "familia")
    c = p.get("clase")
    exige(isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k] for k in ("nombre", "minuto", "url")), "clase")
    exige(c["url"].startswith(_LIGA), "la liga de la clase no es de Skool")
    # cuándo se escribió en la tabla: para el sitemap. La copia del repo no la tiene.
    dia = _FECHA.match(str(p.get("actualizado") or ""))
    return {"id": p["id"], **{k: p[k] for k in (*_TEXTOS, *_LISTAS, "familia", "veces")},
            "clase": {k: c[k] for k in ("nombre", "minuto", "url")}, **({"dia": dia.group(0)} if dia else {})}


def validar_familias(familias) -> list[str]:
    if not (isinstance(familias, list) and 0 < len(familias) <= GRUPOS_CON_COLOR
            and all(isinstance(f, str) and f.strip() for f in familias)):
        raise PalabraInvalida(f"familias: de 1 a {GRUPOS_CON_COLOR} nombres")
    return familias


def copia() -> tuple[list[str], list[dict]]:
    """(familias, palabras) de los archivos del repo, ya validadas."""
    d = json.loads((AQUI / "palabras.json").read_text(encoding="utf-8"))
    familias = validar_familias(d["familias"])
    return familias, [validar({**p, "explicacion": (AQUI / "palabras" / f"{p['id']}.md").read_text(encoding="utf-8")},
                              len(familias)) for p in d["palabras"]]


def _patron(palabras: list[dict]) -> tuple[re.Pattern, dict[str, str]]:
    grupos, piezas = {}, []
    todas = [(forma, p["id"]) for p in palabras for forma in p["formas"]]
    # la más larga primero: «ventana de contexto» antes que «contexto»
    for i, (forma, id_) in enumerate(sorted(todas, key=lambda x: -len(x[0]))):
        grupos[f"g{i}"] = id_
        # con mayúscula se busca tal cual («Veo» es la herramienta y «veo» no); en minúsculas
        # vale también al empezar una frase
        if forma[0].islower():
            forma = f"[{forma[0]}{forma[0].upper()}]{forma[1:]}"
        piezas.append(f"(?P<g{i}>{forma})")
    # ni a media palabra ni dentro de una dirección como «api.mitienda.com/clientes»
    return re.compile(rf"(?<![\w./@\\-])(?:{'|'.join(piezas) or '(?!)'})(?![\w/@-]|\.\w)"), grupos


class Foto:
    """Las palabras en un momento, con lo que se arma de ellas (`armado`: el HTML de cada página).
    Una página usa UNA foto de principio a fin, aunque la tabla cambie a la mitad."""

    def __init__(self, familias: list[str], palabras: list[dict], origen: str) -> None:
        ids = {p["id"] for p in palabras}
        self.crudo = (familias, palabras)
        self.familias = familias
        # «Sigue con» solo lleva a palabras que existen
        self.palabras = [{**p, "sigue": [x for x in p["sigue"] if x in ids and x != p["id"]]} for p in palabras]
        self.por_id = {p["id"]: p for p in self.palabras}
        self.origen = origen                        # «tabla» o «copia»
        self.patron, self.grupos = _patron(self.palabras)
        self.armado: dict[str, object] = {}

    def una_vez(self, clave: str, armar):
        if clave not in self.armado:
            self.armado[clave] = armar()
        return self.armado[clave]


def _de_la_tabla() -> tuple[list[str], list[dict]] | None:
    """Lo que hay en la tabla, o None si todavía no se carga. Una palabra mal escrita se salta."""
    from pipeline.dynamo import diccionario as tabla
    leido = tabla.leer()
    if leido is None:
        return None
    familias, buenas = validar_familias(leido[0]), []
    for p in leido[1]:
        try:
            buenas.append(validar(p, len(familias)))
        except PalabraInvalida as err:
            log.warning("diccionario: se salta una palabra de la tabla (%s)", err)
    return (familias, buenas) if buenas else None


_cache: dict[str, tuple[float, Foto]] = {}


def olvidar() -> None:
    _cache.clear()


def foto() -> Foto:
    from pipeline import db
    ahora = time.monotonic()
    guardado = _cache.get("foto")
    if guardado and ahora - guardado[0] < _CADA_S:
        return guardado[1]
    vieja, leido = guardado[1] if guardado else None, None
    if db.os_backend() == "dynamo":
        try:
            leido = _de_la_tabla()
        except Exception as err:       # la tabla no responde: se queda lo último bueno
            log.warning("diccionario: no se pudo leer la tabla (%s)", type(err).__name__)
            leido = vieja.crudo if vieja and vieja.origen == "tabla" else None
    origen = "tabla" if leido else "copia"
    leido = leido or copia()
    # si nada cambió se queda la misma foto, con sus páginas ya armadas
    nueva = vieja if vieja and vieja.origen == origen and vieja.crudo == leido else Foto(*leido, origen)
    _cache["foto"] = (ahora, nueva)
    return nueva
