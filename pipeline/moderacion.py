"""M13 — guardrail del brief: revisa el texto ANTES de cobrar y de lanzar el
pipeline. Los modelos generativos rechazan violencia explícita / contenido
sexual a mitad de la producción; mejor avisarle al usuario de entrada.

Falla ABIERTO: si el LLM no responde, se permite — los guardrails de los
vendors siguen atrás y un filtro caído no debe tumbar el producto.

RAG·7: en el camino público (/automatiza, internet abierto) falla CERRADO —
ahí no hay usuario con cuenta ni monedero detrás, y un filtro caído que deja
pasar todo es justo el agujero. `falla_cerrado=True` lo pide explícito y el
candado de identidad (db.en_camino_publico) lo fuerza aunque se olvide.

24 dic 2026 — `calentar`: la primera moderación sin trazas de un contenedor (COI y «Pregúntale a la
clase») cargaba el SDK de OpenAI y el prompt DENTRO de su plazo de 8 s, y la primera pregunta de dev
dio 503. Quien modera con plazo llama antes `await calentar(...)`: eso corre en un hilo, fuera del
plazo, y la moderación mide solo al modelo."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from concurrent.futures import Future

from langfuse import observe
from pydantic import BaseModel

from . import db, llm
from .config import load_prompt
from .llm import chat_json

log = logging.getLogger("moderacion")

PROMPT = "moderar_system"
# Lo más que una petición espera al precalentado antes de moderar igual (con lo que falte adentro
# del plazo de la moderación). Cuenta en el presupuesto de la petición, no en el de la moderación.
PLAZO_CALENTAR_S = 5.0

_calentado: Future | None = None
_candado_calentar = threading.Lock()

MENSAJE_BASE = ("La IA no permite violencia explícita, sangre, contenido "
                "sexual ni odio. Ajusta tu texto para continuar.")


class Veredicto(BaseModel):
    permitido: bool
    motivo: str = ""
    # RAG·7: True cuando NO se pudo moderar (falla cerrado). Separa «tu texto
    # no pasa» de «ahorita no está disponible»: son mensajes distintos.
    caido: bool = False


async def _veredicto(texto: str, *, prompt: str, falla_cerrado: bool, publico: bool,
                     sin_trazas: bool) -> Veredicto:
    cerrado = falla_cerrado or db.en_camino_publico()
    texto = (texto or "").strip()
    if not texto:
        return Veredicto(permitido=True)
    try:
        # lo público con SU clave (capa 1); lo de plataforma, como siempre
        extra = {"publico": True} if publico else {}
        if sin_trazas:
            # Es una clasificación corta: con el razonamiento por defecto del modelo puede pasar de los
            # 8 s que COI le da a la moderación y dar un 504 que no era. Se pide el mismo esfuerzo bajo
            # que a COI (`COI_RAZONAMIENTO`, «low» por defecto); si el modelo no lo acepta, llm lo
            # reintenta sin él.
            from . import coi
            extra["sin_trazas"] = True
            extra["razonamiento"] = coi.razonamiento()
        r = await chat_json("moderar", load_prompt(prompt), texto[:4000], **extra)
    except Exception as err:  # noqa: BLE001
        # sin trazas el error se nombra por su clase y nada más: su texto podría
        # arrastrar pedazos de lo que la persona escribió
        causa = type(err).__name__ if sin_trazas else err
        if cerrado:
            log.error("moderación no disponible (%s) — se rechaza (falla cerrado)", causa)
            return Veredicto(permitido=False, caido=True)
        log.warning("moderación no disponible (%s) — se permite", causa)
        return Veredicto(permitido=True)
    r = r if isinstance(r, dict) else {}
    if cerrado:
        # Cerrado de verdad: solo un booleano JSON cuenta como veredicto. Sin
        # la llave (ni default a True), un "true" en texto o cualquier otra
        # cosa rara cuenta como no moderado.
        permitido = r.get("permitido")
        if not isinstance(permitido, bool):
            log.error("moderación respondió sin veredicto claro — se rechaza")
            return Veredicto(permitido=False, caido=True)
    else:
        permitido = bool(r.get("permitido", True))
    return Veredicto(permitido=permitido, motivo=str(r.get("motivo") or ""))


# ---------------------------------------------------------------------------
# precalentar (24 dic 2026)

def _calentar(futuro: Future) -> None:
    if not futuro.set_running_or_notify_cancel():
        return
    try:
        llm.calentar_sin_trazas()
        load_prompt(PROMPT)          # con LANGFUSE_PROMPTS=1, la primera vez es una consulta de red
    except BaseException as err:  # noqa: BLE001 — queda en el futuro; quien espera lo nombra
        futuro.set_exception(err)
    else:
        futuro.set_result(None)


def caliente() -> bool:
    f = _calentado
    return f is not None and f.done() and not f.cancelled() and f.exception() is None


def calentar_en_fondo() -> Future:
    """Arranca el precalentado en un hilo y NO lo espera (para GET /estado). Una sola vez por
    contenedor: si ya corre o ya terminó bien, no arranca otro; si falló (p. ej. sin clave), lo
    reintenta. En la Lambda el hilo solo avanza mientras corre alguna petición: lo que asegura que
    esté listo es el `await calentar(...)` de quien modera."""
    global _calentado
    with _candado_calentar:
        f = _calentado
        if f is None or (f.done() and (f.cancelled() or f.exception() is not None)):
            f = _calentado = Future()
            threading.Thread(target=_calentar, args=(f,), name="calentar-moderacion",
                             daemon=True).start()
        return f


async def calentar(plazo: float = PLAZO_CALENTAR_S) -> int:
    """Espera, a lo más `plazo` s, a que el SDK, el cliente y el prompt de la moderación estén
    listos. Nunca truena: si no termina o falla, se modera igual (y la moderación falla cerrado
    como siempre). Devuelve los ms que esperó (0 si ya estaba listo), solo para el log."""
    if caliente():
        return 0
    inicio = time.monotonic()
    espera = asyncio.wrap_future(calentar_en_fondo())
    espera.add_done_callback(lambda f: f.cancelled() or f.exception())   # sin «never retrieved»
    try:
        await asyncio.wait_for(asyncio.shield(espera), timeout=plazo)
    except (asyncio.TimeoutError, TimeoutError):
        log.warning("moderación: el precalentado pasó de %.0f s; se modera igual", plazo)
    except Exception as err:  # noqa: BLE001 — solo la clase: nunca un texto
        log.warning("moderación: no se pudo precalentar (%s)", type(err).__name__)
    return round((time.monotonic() - inicio) * 1000)


@observe(name="moderar")
async def _revisar_con_trazas(texto: str, *, prompt: str, falla_cerrado: bool,
                              publico: bool) -> Veredicto:
    return await _veredicto(texto, prompt=prompt, falla_cerrado=falla_cerrado,
                            publico=publico, sin_trazas=False)


async def revisar(texto: str, *, prompt: str = "moderar_system",
                  falla_cerrado: bool = False, publico: bool = False,
                  sin_trazas: bool = False) -> Veredicto:
    """Modera `texto`. Con `sin_trazas` la revisión NO deja nada en Langfuse:
    ni el span `moderar` (el decorador captura el texto como entrada y el
    veredicto como salida) ni la generation del modelo (va con el SDK pelón,
    ver llm.client_sin_trazas). Es el modo de COI, donde lo que la persona
    escribe no se guarda en ningún lado."""
    if sin_trazas:
        return await _veredicto(texto, prompt=prompt, falla_cerrado=falla_cerrado,
                                publico=publico, sin_trazas=True)
    return await _revisar_con_trazas(texto, prompt=prompt, falla_cerrado=falla_cerrado,
                                     publico=publico)
