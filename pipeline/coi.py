"""COI (Contexto · Objetivo · Instrucciones) — la lógica PURA, sin red ni base.

Una persona escribe una vez, el modelo responde una vez con tres bloques. Este
módulo es todo lo que no necesita I/O: separar la respuesta en sus bloques,
adivinar el idioma, calcular lo que costó con la tarifa de `tools/pricing.json`
y leer la configuración. La orquestación (candado, moderación, modelo) vive en
`server/coi_api.py`; el SQL, en `pipeline/db.py` (`coi_*`).

Lo que NO hace, a propósito: guardar ni loguear el texto de la persona ni el de
la respuesta. Aquí no hay ningún `log` que reciba texto.
"""
from __future__ import annotations

import os
import re

# ---------------------------------------------------------------------------
# constantes del contrato (un solo lugar; la web lee `tope` del API, no de aquí)

# COI es público desde el 31-dic-2026 (dueño): con cuenta, sin tope; sin cuenta, 3 al día por dispositivo.
TOPE_DIARIO: int | None = None   # con cuenta: respuestas terminadas por persona y día de México. None = sin tope
TOPE_VISITA = 3              # sin cuenta: respuestas terminadas por dispositivo (una cookie) y día de México
# La cookie se puede borrar, así que el gasto lo cuidan estos dos. Cuentan INTENTOS, terminen o no: cada uno cuesta
TOPE_CONEXION = 30           # sin cuenta: por conexión a internet (la IP, en hash) y día de México
TOPE_VISITAS = 500           # sin cuenta: entre todos los visitantes, por día de México
VISITAS_A_LA_VEZ = 4         # la cuenta de AWS corre 10 Lambdas a la vez: el resto es de los miembros
MAX_TEXTO = 2000             # caracteres de lo que escribe la persona
CADUCA_CANDADO_S = 60        # la «una en curso» caduca sola por si la Lambda muere
PLAZO_MODELO_S = 24          # la Lambda corta a 29 s y la puerta a 30 s
PLAZO_MODERACION_S = 8       # tope propio de la moderación (una llamada corta)
PRESUPUESTO_S = 27           # moderación + modelo caben aquí; lo que sobre le toca al modelo
MIN_MODELO_S = 4             # con menos que esto no vale la pena llamar al modelo
MARGEN_SUMAR_S = 3           # lo que se le guarda al final: sumar el uso y responder antes de los 29 s
# Lo que contesta el modelo se limita a 3500 tokens (≈ 15 000 caracteres en español): cabe en lo que la
# Biblioteca deja guardar (`MAX_PROMPT` de server/biblioteca_api.py, 16 000). Un COI normal mide una
# décima parte de eso.
MAX_SALIDA_TOKENS = 3500
# Intentos que NO cuentan (el modelo falló, se pasó de plazo, la respuesta vino cortada o la moderación
# rechazó) y que sí costaron una llamada: por persona y día de México. Sin este tope, repetirlos no
# gasta ninguno de los usos del día y el dueño paga cada vuelta (ver `coi_soltar(fallo=True)` en pipeline/db.py).
MAX_FALLOS_DIARIOS = 20

# «low»: gpt-6-luna (el modelo de siempre desde el 2026-12-22) rechaza «minimal» con un 400; el
# reintento sin el parámetro razona de más y la moderación pasaba de sus 8 s (504 en prod, 23-dic).
# Medido en la máquina del dueño: low 1.2 s, sin parámetro 1.6 s.
RAZONAMIENTO_DEFECTO = "low"
SIN_RAZONAMIENTO = ("", "ninguno", "no", "off", "none")


def modelo() -> str:
    """`COI_MODELO`, o el modelo de siempre del producto."""
    from pipeline.config import settings
    return (os.getenv("COI_MODELO") or "").strip() or settings.openai_model


def razonamiento() -> str | None:
    """`COI_RAZONAMIENTO` (por defecto «low», el más bajo que acepta
    gpt-6-luna y el más rápido medido). «ninguno» o vacío = no se manda el parámetro."""
    v = os.getenv("COI_RAZONAMIENTO")
    v = RAZONAMIENTO_DEFECTO if v is None else v.strip().lower()
    return None if v in SIN_RAZONAMIENTO else v


def instrucciones() -> str:
    """Las instrucciones del dueño (`prompts/coi_system.md`, o su versión en
    Langfuse con `LANGFUSE_PROMPTS=1`). Viven SOLO en el servidor: ninguna
    respuesta del API las devuelve."""
    from pipeline.config import load_prompt
    return str(load_prompt("coi_system"))


# ---------------------------------------------------------------------------
# separar la respuesta en sus tres bloques

# Las palabras que valen como encabezado, en minúsculas ASCII. Se comparan con la palabra tal como
# se lee (solo letras ASCII, pasadas a minúsculas ASCII): ni `.lower()` ni `.casefold()` sobre texto
# libre, que con «ſ» o «İ» producen letras que ninguna clave contiene.
_NOMBRE = {"contexto": "contexto", "context": "contexto",
           "objetivo": "objetivo", "objective": "objetivo",
           "instrucciones": "instrucciones", "instructions": "instrucciones"}
_EN_ESPANOL = frozenset({"contexto", "objetivo", "instrucciones"})
ORDEN = ("contexto", "objetivo", "instrucciones")

_REGLA = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")      # ---, ***, ___
_CERCA = re.compile(r"^\s*```")


def _saltar_adornos(linea: str, i: int) -> int:
    """Salta espacios, hasta tres marcas de negrita (`*` o `_`) y más espacios: el relleno que puede
    rodear a un encabezado. Un solo recorrido, sin retroceso."""
    n = len(linea)
    while i < n and linea[i].isspace():
        i += 1
    marcas = 0
    while marcas < 3 and i < n and linea[i] in "*_":
        i += 1
        marcas += 1
    while i < n and linea[i].isspace():
        i += 1
    return i


def encabezado(linea: str) -> tuple[str, str] | None:
    """Si la línea es el encabezado de un bloque, `(palabra, resto)`: la palabra en minúsculas
    («contexto», «context»…) y lo que sigue a «:» en la misma línea (ya es cuerpo). Si no, None.

    Reconoce «#CONTEXTO», «# Contexto», «**#CONTEXTO**», «#**CONTEXTO**», «## OBJECTIVE:»,
    «**#INSTRUCCIONES:**» y «#CONTEXTO: Eres…». Tras el nombre solo cabe cerrar negritas, «:» o el fin
    de la línea: «# Contexto histórico» NO es un encabezado.

    Es un recorrido de izquierda a derecha, de tiempo lineal: una expresión regular con varios
    `\\s*` seguidos retrocede de forma cuadrática (o peor) con una línea de miles de espacios, y esto
    corre en el servidor con la respuesta de un modelo."""
    n = len(linea)
    i = _saltar_adornos(linea, 0)
    almohadillas = 0
    while i < n and linea[i] == "#":
        i += 1
        almohadillas += 1
    if not 1 <= almohadillas <= 4:
        return None
    i = _saltar_adornos(linea, i)
    j = i
    while j < n and linea[j].isascii() and linea[j].isalpha():
        j += 1
    palabra = linea[i:j].lower()          # solo letras ASCII: el `.lower()` no puede inventar otras
    if palabra not in _NOMBRE:
        return None
    i = _saltar_adornos(linea, j)
    if i >= n:
        return palabra, ""
    if linea[i] != ":":
        return None
    return palabra, linea[_saltar_adornos(linea, i + 1):]


def _recortar_lineas(lineas: list[str]) -> str:
    """Quita líneas vacías y reglas horizontales de los extremos, y la cerca de
    código que cierra una cerca que nadie abrió dentro del bloque."""
    lineas = list(lineas)
    while lineas and (not lineas[-1].strip() or _REGLA.match(lineas[-1])):
        lineas.pop()
    while lineas and (not lineas[0].strip() or _REGLA.match(lineas[0])):
        lineas.pop(0)
    if lineas and _CERCA.match(lineas[-1]) and sum(bool(_CERCA.match(x)) for x in lineas) % 2 == 1:
        lineas.pop()
        while lineas and not lineas[-1].strip():
            lineas.pop()
    return "\n".join(lineas).strip()


def _lineas(texto: str) -> list[str]:
    return texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def separar_bloques(texto: str) -> dict:
    """Lo que el API devuelve en `coi`: {contexto, objetivo, instrucciones,
    completo, estructura_ok}. Cada bloque va SIN su encabezado. `completo` es lo
    que respondió el modelo, entero y sin tocar. Si faltan encabezados, vienen
    desordenados o algún bloque queda vacío: `estructura_ok=False` y los tres
    bloques en `None` (la web muestra `completo` en una sola tarjeta)."""
    completo = texto if isinstance(texto, str) else ""
    malo = {"contexto": None, "objetivo": None, "instrucciones": None,
            "completo": completo, "estructura_ok": False}
    lineas = _lineas(completo)

    # la respuesta entera envuelta en una cerca de código: se desenvuelve
    vivas = [i for i, x in enumerate(lineas) if x.strip()]
    if len(vivas) >= 2 and _CERCA.match(lineas[vivas[0]]) and lineas[vivas[-1]].strip() == "```":
        del lineas[vivas[-1]]
        del lineas[vivas[0]]

    # primera aparición de cada encabezado, EN ORDEN (los repetidos después son cuerpo)
    marcas: list[tuple[str, int, str]] = []   # (bloque, línea, resto de la línea del encabezado)
    quiero = 0
    for i, linea in enumerate(lineas):
        if quiero >= len(ORDEN):
            break
        hallado = encabezado(linea)
        if hallado and _NOMBRE[hallado[0]] == ORDEN[quiero]:
            marcas.append((ORDEN[quiero], i, hallado[1].strip()))
            quiero += 1
    if quiero < len(ORDEN):
        return malo

    cuerpos: dict[str, str] = {}
    for k, (nombre, i, resto) in enumerate(marcas):
        fin = marcas[k + 1][1] if k + 1 < len(marcas) else len(lineas)
        cuerpo = _recortar_lineas(([resto] if resto else []) + lineas[i + 1:fin])
        if not cuerpo:
            return malo
        cuerpos[nombre] = cuerpo
    return {**cuerpos, "completo": completo, "estructura_ok": True}


# ---------------------------------------------------------------------------
# idioma (heurística barata y solo informativa)

_PALABRAS_ES = frozenset("""
el la los las un una unos unas del al de que y en con para por como mi mis tu tus su sus
quiero necesito quisiera hacer crear sobre es son lo se más muy pero si este esta estos estas
qué cómo puedes puede ayuda dame escribe genera redacta haz hay también donde cuando
tengo tiene hacia desde entre sin cada todo todos nuestro nuestra mis tengo
""".split())
_PALABRAS_EN = frozenset("""
the and to of an is are for with on in my your i want need write create make about that this
it you please how what can be at from by or do have help give should would could will
""".split())
_ACENTOS = frozenset("áéíóúñ¿¡ü")
_PALABRA = re.compile(r"[a-záéíóúüñ]+")


def idioma(texto: str) -> str:
    """«es» si el texto parece español, si no «en». Cuenta palabras funcionales
    de cada idioma y da peso a los signos propios del español (ñ, acentos, ¿, ¡).
    Sin ninguna señal (o empate) se queda en «es»: es el idioma de quien usa el
    producto. Solo informa; el modelo decide el idioma de su respuesta con sus
    instrucciones."""
    bajo = (texto or "").lower()
    es = sum(1 for p in _PALABRA.findall(bajo) if p in _PALABRAS_ES)
    en = sum(1 for p in _PALABRA.findall(bajo) if p in _PALABRAS_EN)
    es += 2 * sum(1 for c in bajo if c in _ACENTOS)
    return "en" if en > es else "es"


def idioma_respuesta(respuesta: str, entrada: str) -> str:
    """El idioma que va en la respuesta del API: el de los ENCABEZADOS que escribió el modelo
    («#CONTEXTO…» es «es», «#CONTEXT…» es «en»), porque la web los vuelve a pegar al copiar y al
    guardar y deben coincidir con los que el modelo usó. Gana el primero que se reconozca. Si la
    respuesta no trae ninguno, la heurística de lo que escribió la persona (`idioma`)."""
    for linea in _lineas(respuesta if isinstance(respuesta, str) else ""):
        hallado = encabezado(linea)
        if hallado:
            return "es" if hallado[0] in _EN_ESPANOL else "en"
    return idioma(entrada)


# ---------------------------------------------------------------------------
# costo (dólares) con la tarifa de tools/pricing.json — nunca un número inventado

def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def costo_usd(uso: dict | None) -> float | None:
    """Dólares de una respuesta a partir de `uso` ({modelo, entrada, salida,
    cache_leida}), con la fila del modelo en `pricing.json` §rag.modelos
    (dólares por millón de tokens). Los tokens en caché se cobran con su precio y
    no con el de entrada. Devuelve None si falta la fila, un precio o un conteo:
    jamás se inventa el costo de un modelo que no está en la tarifa."""
    from pipeline import costos_rag
    uso = uso or {}
    p = costos_rag.precios().get(uso.get("modelo"))
    entrada, salida = uso.get("entrada"), uso.get("salida")
    if not p or not _numero(p.get("entrada")) or not _numero(p.get("salida")):
        return None
    if not isinstance(entrada, int) or not isinstance(salida, int):
        return None
    en_cache = uso.get("cache_leida") or 0
    if en_cache and not _numero(p.get("cache_leida")):
        return None
    en_cache = min(int(en_cache), entrada)
    total = ((entrada - en_cache) * p["entrada"] + en_cache * (p.get("cache_leida") or 0)
             + salida * p["salida"]) / 1_000_000
    return round(total, 6)


ECO_MIN = 20       # caracteres seguidos que el motivo comparte con lo que escribió la persona


def _normal(texto) -> str:
    return " ".join(str(texto or "").split()).lower()


def _repite_la_entrada(motivo: str, entrada: str) -> bool:
    """¿El motivo trae un pedazo de ECO_MIN caracteres o más tal cual de la entrada? (espacios y
    mayúsculas no cuentan). Una ventana de ECO_MIN caracteres del motivo que aparezca dentro de la
    entrada basta: cualquier pedazo más largo contiene una."""
    m, e = _normal(motivo), _normal(entrada)
    if len(m) < ECO_MIN or len(e) < ECO_MIN:
        return False
    return any(m[i:i + ECO_MIN] in e for i in range(len(m) - ECO_MIN + 1))


def motivo_corto(motivo: str | None, limite: int = 240, entrada: str | None = None) -> str:
    """El motivo de la moderación en una línea y con tope: viene de un modelo,
    así que no se confía en su largo ni en lo que cita. Si se pasa `entrada` (lo que escribió la
    persona) y el motivo la repite (ECO_MIN caracteres o más seguidos), devuelve "": quien llama usa
    entonces el mensaje general, y el texto de la persona nunca vuelve en el 422."""
    t = " ".join(str(motivo or "").split())
    t = t if len(t) <= limite else t[:limite].rstrip() + "…"
    if entrada and _repite_la_entrada(t, entrada):
        return ""
    return t
