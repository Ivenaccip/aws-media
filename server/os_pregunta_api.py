"""OS·43.2 — «Pregúntale a la clase»: buscar en las clases del Aula desde el OS.

    GET  /api/os/pregunta/estado   cuántas lleva hoy y cuántas le quedan
    POST /api/os/pregunta          {"texto": "¿cómo le doy contexto a Claude?"} → la respuesta

Contrato: §5.2 y §5.3 de `docs/os-v4/HANDOFF-RAG.md`, con la ruta de la decisión 8 de
`docs/AULA-RAG.md`; la forma de la respuesta la arma `pipeline/aula_pregunta.py`.

Reglas:

  - **Dos modos, por entorno.** Con `AULA_PREGUNTA_IA=1` (lo pone el CDK desde
    `infra/entornos.py`, `pregunta_ia`: dev y prod) la respuesta la REDACTA el modelo con los
    fragmentos de la búsqueda (`pipeline/aula_respuesta.py`, más abajo). Sin él, como en v1: la
    respuesta sale solo de la búsqueda (Pinecone + rerank) y de los umbrales.
  - **Apagada sin umbrales (v1):** sin `AULA_UMBRALES` (se calibran en R7) o sin
    `PINECONE_API_KEY`, 503 `no_disponible` antes de gastar nada. Con la respuesta redactada solo
    hace falta la clave.
  - **Solo DynamoDB y con usuario:** el tope diario vive en `pipeline/dynamo/pregunta.py`.
  - **Falla cerrado:** si no se puede leer o sumar el consumo, no hay respuesta.
  - **La pregunta no se guarda:** ni en la base ni en los logs ni en Langfuse (la moderación
    va `sin_trazas`). El log lleva solo números. La única excepción es la de abajo: con la
    respuesta redactada y `AULA_GUARDA_PREGUNTAS=1` (dev y prod), la pregunta se guarda SIN
    NOMBRE 30 días para mejorar las clases (`pipeline/dynamo/preguntas_clase.py`).
  - **Cada búsqueda va al contador de costos** (D-M4) como «pregunta», con `usd=None`
    mientras Pinecone no tenga precio en `tools/pricing.json`. Anotar nunca tumba la respuesta.

El orden de `POST /api/os/pregunta` ES el contrato:

    validar → leer el estado (falla cerrado) → 429 si ya usó el tope → moderar sin trazas
    → buscar con plazo → armar la respuesta → SOLO si hubo respuesta: sumar 1 (condicionado
    al tope) → anotar el costo → responder.

Con la respuesta redactada (`AULA_PREGUNTA_IA=1`), que contesta SIEMPRE (con las clases y, si
no alcanzan, con conocimiento general; ver `pipeline/aula_respuesta.py`):

    validar → leer el estado → 429 `tope_diario` o 429 `demasiados_intentos` → moderar → buscar
    SIN rerank (20 fragmentos) → el modelo redacta con plazo → el servidor valida (citas que
    existen, cobertura) → si hubo respuesta (también «ninguna»): sumar 1 → anotar el costo
    (búsqueda sin precio + el modelo en dólares) → responder.

  - Toda respuesta gasta uso, «ninguna» incluida. `fuera_de_tema` y los fallos del modelo
    (falló, tardó, cortada o con una salida que no se puede entregar) NO gastan uso pero sí
    cuentan contra su propio tope diario (`aula_respuesta.MAX_FALLOS_DIARIOS`, como COI). Al
    llegar, 429 `demasiados_intentos` antes de moderar y sin llamar a nadie.
  - Todo cabe en `aula_respuesta.PRESUPUESTO_S` (27 s; la Lambda corta a 29): moderación,
    búsqueda y modelo, y se guarda un margen para sumar y responder. Si el modelo falla o tarda:
    `no_disponible`, y no cuenta.
  - `palabras`: hasta 6 palabras del «Diccionario de la IA» que salen en la respuesta, con su
    significado y su id (la página es /temario/<id>). Sale de un archivo del repo, sin costo.
  - Ni la pregunta ni la respuesta van al log: el log lleva solo números. La respuesta nunca se
    guarda. La pregunta, solo con `AULA_GUARDA_PREGUNTAS=1` (`infra/entornos.py`
    `guarda_preguntas`: dev y prod): sin nombre, sin hora, con correos, teléfonos y ligas
    tapados, con su día, cobertura y clases citadas, por 30 días. Solo las que gastaron uso: no lo
    rechazado por el filtro, ni lo fuera de tema, ni lo que falló. Que no se pueda guardar no
    tumba la respuesta. `GET /estado` y el 200 llevan `guarda: bool` para que la pantalla lo avise.

Errores: `detail` es {"codigo", "texto", …extras}; el `texto` va listo para mostrarse.
Códigos: `texto_invalido`, `tope_diario`, `demasiados_intentos` (solo con la respuesta redactada),
`rechazado`, `no_disponible`, `sin_clases`.
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from pipeline import aula_catalogo, aula_pregunta, aula_respuesta, buscador, coi, db, llm, moderacion
from pipeline.dynamo import costos
from pipeline.dynamo import pregunta as estado_dynamo
from pipeline.dynamo import preguntas_clase as guardadas
from server import diccionario

router = APIRouter(prefix="/api/os/pregunta", tags=["os-pregunta"])
log = logging.getLogger("os_pregunta_api")

TOPE = aula_pregunta.TOPE_DIARIO
HERRAMIENTA = "pregunta"
_SIN_CACHE = {"Cache-Control": "no-store"}
_MAX_CUERPO = 16 * 1024
_PLAZO_MODERACION_S = 8.0
_PLAZO_BUSQUEDA_S = 12.0
_PLAZO_ANOTAR_S = 1.0
_INVALIDO = re.compile("[\x00\ud800-\udfff]")

ERRORES: dict[str, tuple[int, str]] = {
    "texto_invalido": (422, f"Escribe tu pregunta con entre {aula_pregunta.MIN_TEXTO} y "
                            f"{aula_pregunta.MAX_TEXTO} caracteres."),
    "tope_diario": (429, f"Ya hiciste tus {TOPE} preguntas de hoy. Se renuevan a la medianoche, "
                         "hora de México."),
    "demasiados_intentos": (429, "Por hoy llegaste al límite de intentos que no se pudieron "
                                 "contestar. Vuelve mañana; no se gastó ninguna de tus preguntas."),
    "rechazado": (422, "Ajusta tu pregunta para continuar."),
    "no_disponible": (503, "Las preguntas a la clase no están disponibles por ahora. "
                           "Inténtalo en unos minutos."),
    "sin_clases": (503, "Todavía no hay clases para buscar."),
}


def falla(codigo: str, texto: str | None = None, **extras: Any) -> HTTPException:
    status, base = ERRORES[codigo]
    return HTTPException(status, {"codigo": codigo, "texto": texto or base, **extras})


def _usuario() -> str:
    if os.getenv("OS_BACKEND") != "dynamo" or not db.os_en_nube():
        raise falla("no_disponible")
    return db.usuario_actual()


def _vista(usos: int, est: dict) -> dict:
    usos = max(0, min(int(usos), TOPE))
    return {"tope": TOPE, "usos": usos, "quedan": TOPE - usos,
            "renueva_en_s": int(est["renueva_en_s"]), "se_renueva": est["se_renueva"]}


async def _en_hilo(fn, *args):
    return await asyncio.to_thread(fn, *args)


# ---------------------------------------------------------------------------
# el catálogo (tabla `clases`, con un rato de caché) y el motor (uno por Lambda)

_CATALOGO_S = 60.0                 # retirar u ocultar una lección se nota en el próximo minuto
_catalogo_cache: dict[str, tuple[float, tuple[list, list]]] = {}


def _catalogo() -> tuple[list, list]:
    """(lecciones, familias). Desde G2 (docs/AULA-GRABACIONES.md, C-D1) salen de la tabla `clases`;
    si la tabla aún no trae lecciones (o el OS no vive en DynamoDB), del catalogo.json de la imagen."""
    ahora = time.monotonic()
    guardado = _catalogo_cache.get("aula")
    if guardado and ahora - guardado[0] < _CATALOGO_S:
        return guardado[1]
    valor = None
    if db.os_backend() == "dynamo":
        from pipeline.dynamo import clases as clases_dynamo
        filas = clases_dynamo.lecciones_del_aula()
        if filas:
            valor = aula_catalogo.desde_tabla(filas, clases_dynamo.familias_leer())
    if valor is None:
        valor = aula_catalogo.cargar_con_familias()
    _catalogo_cache["aula"] = (ahora, valor)
    return valor


def _olvidar_catalogo() -> None:
    _catalogo_cache.clear()


_motor_cache: dict[str, buscador.Motor] = {}


def _motor() -> buscador.Motor:
    """El motor de Pinecone, uno por Lambda (el cliente reusa su conexión)."""
    if "pinecone" not in _motor_cache:
        _motor_cache["pinecone"] = buscador.obtener("pinecone")
    return _motor_cache["pinecone"]


# ---------------------------------------------------------------------------
# GET /api/os/pregunta/estado

@router.get("/estado")
def estado():
    user = _usuario()
    try:
        est = estado_dynamo.pregunta_estado(user)
    except Exception as err:  # noqa: BLE001
        log.error("pregunta: no se pudo leer el estado (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    cuerpo = {**_vista(est["usos"], est), "encendida": _encendida()}
    if cuerpo["encendida"]:
        _calentar_en_fondo()
    if aula_respuesta.encendida():
        cuerpo["guarda"] = _guarda()
    return JSONResponse(cuerpo, headers=_SIN_CACHE)


def _calentar_en_fondo() -> None:
    """Al abrir la pantalla, el SDK de OpenAI y el prompt de la moderación empiezan a cargarse en un
    hilo, sin esperarlos (24 dic 2026). Nunca tumba /estado."""
    if not os.getenv("OPENAI_API_KEY"):
        return
    try:
        moderacion.calentar_en_fondo()
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: no se pudo precalentar (%s)", type(err).__name__)


def _ms(desde: float) -> int:
    return round((time.monotonic() - desde) * 1000)


async def _moderar(texto: str, inicio: float | None = None):
    """Modera sin dejar rastro del texto (falla cerrado). Antes, el SDK y el prompt se cargan FUERA
    del plazo de la moderación (24 dic 2026: la primera pregunta de dev dio 503 porque esa carga
    caía adentro). Con `inicio` (la respuesta redactada) el plazo sale de lo que queda del
    presupuesto, calculado DESPUÉS de precalentar: el precalentado cuenta en el presupuesto, no en
    el plazo de la moderación. Deja en el log cuánto tardó cada cosa, solo números. Un error o el
    plazo vencido dan `no_disponible`."""
    calentar_ms = await moderacion.calentar()
    plazo = (_PLAZO_MODERACION_S if inicio is None
             else max(1.0, min(_PLAZO_MODERACION_S, _restante(inicio))))
    t_mod = time.monotonic()
    try:
        veredicto = await asyncio.wait_for(
            moderacion.revisar(texto, falla_cerrado=True, sin_trazas=True), timeout=plazo)
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: la moderación no respondió (%s) · calentar_ms=%d · moderacion_ms=%d",
                    type(err).__name__, calentar_ms, _ms(t_mod))
        raise falla("no_disponible") from None
    log.info("pregunta: moderación · calentar_ms=%d · moderacion_ms=%d", calentar_ms, _ms(t_mod))
    return veredicto


def _guarda() -> bool:
    """¿Se guarda la pregunta (sin nombre)? Solo con la respuesta redactada y el interruptor."""
    return aula_respuesta.encendida() and guardadas.encendido()


def _encendida() -> bool:
    if aula_respuesta.encendida():
        return bool(os.getenv("PINECONE_API_KEY"))
    try:
        return aula_pregunta.umbrales() is not None and bool(os.getenv("PINECONE_API_KEY"))
    except aula_pregunta.UmbralesInvalidos:
        return False


# ---------------------------------------------------------------------------
# validar

async def _texto_pedido(request: Request) -> str:
    """El `texto` ya recortado, o `texto_invalido`. Sin modelo de Pydantic: su 422 por omisión
    devuelve el cuerpo recibido (la pregunta) y un `detail` que no es el objeto del contrato."""
    largo = request.headers.get("content-length")
    if largo and largo.isdigit() and int(largo) > _MAX_CUERPO:
        raise falla("texto_invalido")
    crudo = bytearray()
    async for trozo in request.stream():
        crudo += trozo
        if len(crudo) > _MAX_CUERPO:
            raise falla("texto_invalido")
    try:
        cuerpo = json.loads(bytes(crudo))
    except Exception:  # noqa: BLE001
        raise falla("texto_invalido") from None
    texto = cuerpo.get("texto") if isinstance(cuerpo, dict) else None
    if not isinstance(texto, str):
        raise falla("texto_invalido")
    texto = " ".join(texto.split())
    if not aula_pregunta.MIN_TEXTO <= len(texto) <= aula_pregunta.MAX_TEXTO:
        raise falla("texto_invalido", min=aula_pregunta.MIN_TEXTO, max=aula_pregunta.MAX_TEXTO)
    if _INVALIDO.search(texto):
        raise falla("texto_invalido", "Tu pregunta trae un carácter que no se puede procesar "
                                      "(suele venir de pegar desde otro programa). Bórralo e "
                                      "inténtalo de nuevo.")
    return texto


async def _anotar_costo(user: str, usd: float | None = None) -> None:
    try:
        await asyncio.wait_for(asyncio.shield(_en_hilo(costos.sumar, HERRAMIENTA, user, usd)),
                               timeout=_PLAZO_ANOTAR_S)
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: no se anotó el costo (%s)", type(err).__name__)


async def _anotar_fallo(user: str) -> None:
    """Un intento que no contó pero costó (solo con la respuesta redactada). Nunca tumba la
    respuesta: si no se anota, queda un aviso en el log."""
    try:
        await asyncio.wait_for(asyncio.shield(_en_hilo(estado_dynamo.pregunta_fallo, user)),
                               timeout=_PLAZO_ANOTAR_S)
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: no se anotó el intento fallido (%s)", type(err).__name__)


async def _guardar(texto: str, respuesta: dict) -> bool:
    """Guarda la pregunta sin nombre (pipeline/dynamo/preguntas_clase.py). Nunca tumba la
    respuesta: si no se puede, queda un aviso en el log, sin el texto."""
    clases = [f["leccion_id"] for f in respuesta["fuentes"]]
    try:
        await asyncio.wait_for(
            asyncio.shield(_en_hilo(guardadas.guardar, texto, respuesta["cobertura"], clases)),
            timeout=_PLAZO_ANOTAR_S)
        return True
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: no se guardó la pregunta (%s)", type(err).__name__)
        return False


# ---------------------------------------------------------------------------
# POST /api/os/pregunta

@router.post("")
async def preguntar(request: Request):
    inicio = time.monotonic()
    user = _usuario()

    # 1 · validar (y que esté encendida: umbrales, clave y catálogo)
    texto = await _texto_pedido(request)
    if aula_respuesta.encendida():
        return await _preguntar_redactada(user, texto, inicio)
    try:
        umbrales = aula_pregunta.umbrales()
    except aula_pregunta.UmbralesInvalidos as err:
        log.error("pregunta: %s", err)
        raise falla("no_disponible") from None
    if umbrales is None:
        raise falla("no_disponible")
    if not os.getenv("PINECONE_API_KEY"):
        log.error("pregunta: falta PINECONE_API_KEY")
        raise falla("no_disponible")
    try:
        lecciones, familias = await _en_hilo(_catalogo)
    except Exception as err:  # noqa: BLE001
        log.error("pregunta: el catálogo no carga (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    ids = aula_catalogo.ids_buscables(lecciones)
    if not ids:
        raise falla("sin_clases")

    # 2 · leer el estado: falla cerrado
    try:
        est = await _en_hilo(estado_dynamo.pregunta_estado, user)
    except Exception as err:  # noqa: BLE001
        log.error("pregunta: no se pudo leer el consumo (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    # 3 · ya usó el tope
    if est["usos"] >= TOPE:
        raise falla("tope_diario", **_vista(TOPE, est))

    # 4 · moderar sin dejar rastro del texto (falla cerrado)
    veredicto = await _moderar(texto)
    if not veredicto.permitido:
        if veredicto.caido:
            log.warning("pregunta: la moderación está caída; se rechaza (falla cerrado)")
            raise falla("no_disponible")
        # el motivo viene de un modelo: en una línea, con tope y sin repetir la pregunta
        motivo = coi.motivo_corto(veredicto.motivo, entrada=texto) or moderacion.MENSAJE_BASE
        raise falla("rechazado", motivo, motivo=motivo)

    # 5 · buscar con plazo (Pinecone cobra la búsqueda aunque no haya respuesta)
    buscada = False
    try:
        try:
            motor = await _en_hilo(_motor)
            hallazgos = await asyncio.wait_for(
                _en_hilo(functools.partial(buscador.buscar, texto, lecciones=ids,
                                           k=aula_pregunta.K, rerank=aula_pregunta.RERANK,
                                           motor=motor)),
                timeout=_PLAZO_BUSQUEDA_S)
            buscada = True
        except Exception as err:  # noqa: BLE001 — nunca el texto del error: solo su clase
            log.warning("pregunta: la búsqueda falló (%s)", type(err).__name__)
            raise falla("no_disponible") from None

        # 6 · armar la respuesta ANTES de contar
        try:
            respuesta = aula_pregunta.responder(hallazgos, lecciones, familias, umbrales)
            json.dumps(respuesta, ensure_ascii=False).encode("utf-8")
        except Exception as err:  # noqa: BLE001
            log.error("pregunta: no se pudo armar la respuesta (%s)", type(err).__name__)
            raise falla("no_disponible") from None

        # 7 · SOLO si hubo respuesta: sumar 1, condicionado al tope
        usos = est["usos"]
        if respuesta["cobertura"] != "ninguna":
            try:
                suma = await _en_hilo(estado_dynamo.pregunta_sumar, user, TOPE)
            except Exception as err:  # noqa: BLE001
                log.error("pregunta: no se pudo sumar el uso (%s)", type(err).__name__)
                raise falla("no_disponible") from None
            if suma is None:
                raise falla("tope_diario", **_vista(TOPE, est))
            usos, est = suma["usos"], suma
    finally:
        if buscada:
            await _anotar_costo(user)

    # 8 · responder (en el log solo números)
    log.info("pregunta: cobertura=%s · lecciones_en_ruta=%d · ms=%d", respuesta["cobertura"],
             len(respuesta["ruta"]), round((time.monotonic() - inicio) * 1000))
    return JSONResponse({**respuesta, **_vista(usos, est)}, headers=_SIN_CACHE)


# ---------------------------------------------------------------------------
# POST /api/os/pregunta con la respuesta redactada (AULA_PREGUNTA_IA=1)

def _restante(inicio: float) -> float:
    return aula_respuesta.PRESUPUESTO_S - (time.monotonic() - inicio)


async def _preguntar_redactada(user: str, texto: str, inicio: float):
    if not os.getenv("PINECONE_API_KEY"):
        log.error("pregunta: falta PINECONE_API_KEY")
        raise falla("no_disponible")
    try:
        lecciones, familias = await _en_hilo(_catalogo)
    except Exception as err:  # noqa: BLE001
        log.error("pregunta: el catálogo no carga (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    ids = aula_catalogo.ids_buscables(lecciones)
    if not ids:
        raise falla("sin_clases")

    # leer el estado (falla cerrado) y los dos topes, antes de gastar nada
    try:
        est = await _en_hilo(estado_dynamo.pregunta_estado, user)
    except Exception as err:  # noqa: BLE001
        log.error("pregunta: no se pudo leer el consumo (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    if est["usos"] >= TOPE:
        raise falla("tope_diario", **_vista(TOPE, est))
    if est["fallos"] >= aula_respuesta.MAX_FALLOS_DIARIOS:
        raise falla("demasiados_intentos", **_vista(est["usos"], est))

    # moderar sin dejar rastro del texto (falla cerrado)
    veredicto = await _moderar(texto, inicio)
    if not veredicto.permitido:
        if veredicto.caido:
            log.warning("pregunta: la moderación está caída; se rechaza (falla cerrado)")
            raise falla("no_disponible")
        motivo = coi.motivo_corto(veredicto.motivo, entrada=texto) or moderacion.MENSAJE_BASE
        raise falla("rechazado", motivo, motivo=motivo)

    # buscar SIN rerank, con plazo
    try:
        motor = await _en_hilo(_motor)
        hallazgos = await asyncio.wait_for(
            _en_hilo(functools.partial(buscador.buscar, texto, lecciones=ids,
                                       k=aula_respuesta.K, rerank=None, motor=motor)),
            timeout=max(1.0, min(aula_respuesta.PLAZO_BUSQUEDA_S, _restante(inicio))))
    except Exception as err:  # noqa: BLE001 — nunca el texto del error: solo su clase
        log.warning("pregunta: la búsqueda falló (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    frags = aula_respuesta.fragmentos(hallazgos, aula_catalogo.por_id(lecciones))

    fallo = False          # costó y no contó (fuera de tema o falla): va al tope de intentos
    pagada = False         # el modelo respondió: se pagó y va al contador, cuente o no
    costo: float | None = None
    uso: dict = {}
    try:
        # sin fragmentos también se llama al modelo: contesta con conocimiento general
        plazo = min(aula_respuesta.PLAZO_MODELO_S, _restante(inicio) - aula_respuesta.MARGEN_S)
        if plazo < aula_respuesta.MIN_MODELO_S:
            log.warning("pregunta: no quedó tiempo para el modelo")
            raise falla("no_disponible")
        try:
            salida, uso = await asyncio.wait_for(
                aula_respuesta.redactar(texto, frags, plazo=plazo), timeout=plazo)
        except llm.ClaveFaltante:
            log.error("pregunta: falta OPENAI_API_KEY")
            raise falla("no_disponible") from None
        except Exception as err:  # noqa: BLE001 — nunca el texto del error: solo su clase
            fallo = True
            log.warning("pregunta: el modelo falló o tardó (%s, estado %s)",
                        type(err).__name__, getattr(err, "status_code", None))
            raise falla("no_disponible") from None
        uso = uso or {}
        pagada = True
        costo = coi.costo_usd(uso)
        if uso.get("fin") != "stop":
            fallo = True
            log.warning("pregunta: respuesta incompleta (fin=%s)", uso.get("fin"))
            raise falla("no_disponible")
        try:
            redaccion = aula_respuesta.validar(salida, frags)
        except aula_respuesta.SalidaInvalida:
            fallo = True
            log.warning("pregunta: la salida del modelo no se puede entregar")
            raise falla("no_disponible") from None
        respuesta = aula_respuesta.armar(redaccion, lecciones, familias)
        respuesta["palabras"] = ([] if redaccion.fuera_de_tema else
                                 diccionario.en_textos([p["texto"] for p in redaccion.parrafos]))
        json.dumps(respuesta, ensure_ascii=False).encode("utf-8")

        # toda respuesta gasta uso («ninguna» incluida), condicionado al tope; fuera de tema, no
        usos = est["usos"]
        if redaccion.fuera_de_tema:
            fallo = True
        else:
            try:
                suma = await _en_hilo(estado_dynamo.pregunta_sumar, user, TOPE)
            except Exception as err:  # noqa: BLE001
                log.error("pregunta: no se pudo sumar el uso (%s)", type(err).__name__)
                raise falla("no_disponible") from None
            if suma is None:
                fallo = True
                raise falla("tope_diario", **_vista(TOPE, est))
            usos, est = suma["usos"], suma
    except HTTPException:
        raise
    except asyncio.CancelledError:
        raise
    except Exception as err:  # noqa: BLE001 — lo inesperado: 503, sin texto en el log
        log.error("pregunta: error inesperado (%s)", type(err).__name__)
        raise falla("no_disponible") from None
    finally:
        pendientes = [_anotar_costo(user)]                  # la búsqueda: sin precio, como antes
        if pagada:
            pendientes.append(_anotar_costo(user, costo))   # el modelo, en dólares
        if fallo:
            pendientes.append(_anotar_fallo(user))
        await asyncio.gather(*pendientes)

    # guardar la pregunta sin nombre: solo si gastó uso y el entorno lo tiene encendido
    guarda = _guarda()
    guardada = False
    if guarda and not respuesta["fuera_de_tema"]:
        guardada = await _guardar(texto, respuesta)

    # responder (en el log solo números)
    log.info("pregunta: redactada · cobertura=%s · fuera_de_tema=%d · fragmentos=%d · fuentes=%d · "
             "entrada=%s · salida=%s · ms=%d · costo_usd=%s · guardada=%d", respuesta["cobertura"],
             int(respuesta["fuera_de_tema"]), len(frags),
             len(respuesta["fuentes"]), uso.get("entrada"), uso.get("salida"),
             round((time.monotonic() - inicio) * 1000), costo, int(guardada))
    return JSONResponse({**respuesta, **_vista(usos, est), "guarda": guarda}, headers=_SIN_CACHE)
