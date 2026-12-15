"""OS·43.2 — «Pregúntale a la clase»: buscar en las clases del Aula desde el OS.

    GET  /api/os/pregunta/estado   cuántas lleva hoy y cuántas le quedan
    POST /api/os/pregunta          {"texto": "¿cómo le doy contexto a Claude?"} → la respuesta

Contrato: §5.2 y §5.3 de `docs/os-v4/HANDOFF-RAG.md`, con la ruta de la decisión 8 de
`docs/AULA-RAG.md`; la forma de la respuesta la arma `pipeline/aula_pregunta.py`.

Reglas:

  - **Sin IA en v1:** la respuesta sale solo de la búsqueda (Pinecone + rerank).
  - **Apagada sin umbrales:** sin `AULA_UMBRALES` (se calibran en R7) o sin
    `PINECONE_API_KEY`, 503 `no_disponible` antes de gastar nada.
  - **Solo DynamoDB y con usuario:** el tope diario vive en `pipeline/dynamo/pregunta.py`.
  - **Falla cerrado:** si no se puede leer o sumar el consumo, no hay respuesta.
  - **La pregunta no se guarda:** ni en la base ni en los logs ni en Langfuse (la moderación
    va `sin_trazas`). El log lleva solo números.
  - **Cada búsqueda va al contador de costos** (D-M4) como «pregunta», con `usd=None`
    mientras Pinecone no tenga precio en `tools/pricing.json`. Anotar nunca tumba la respuesta.

El orden de `POST /api/os/pregunta` ES el contrato:

    validar → leer el estado (falla cerrado) → 429 si ya usó el tope → moderar sin trazas
    → buscar con plazo → armar la respuesta → SOLO si hubo respuesta: sumar 1 (condicionado
    al tope) → anotar el costo → responder.

Errores: `detail` es {"codigo", "texto", …extras}; el `texto` va listo para mostrarse.
Códigos: `texto_invalido`, `tope_diario`, `rechazado`, `no_disponible`, `sin_clases`.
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

from pipeline import aula_catalogo, aula_pregunta, buscador, coi, db, moderacion
from pipeline.dynamo import costos
from pipeline.dynamo import pregunta as estado_dynamo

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
    return JSONResponse({**_vista(est["usos"], est), "encendida": _encendida()},
                        headers=_SIN_CACHE)


def _encendida() -> bool:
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


async def _anotar_costo(user: str) -> None:
    try:
        await asyncio.wait_for(asyncio.shield(_en_hilo(costos.sumar, HERRAMIENTA, user, None)),
                               timeout=_PLAZO_ANOTAR_S)
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: no se anotó el costo (%s)", type(err).__name__)


# ---------------------------------------------------------------------------
# POST /api/os/pregunta

@router.post("")
async def preguntar(request: Request):
    inicio = time.monotonic()
    user = _usuario()

    # 1 · validar (y que esté encendida: umbrales, clave y catálogo)
    texto = await _texto_pedido(request)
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
    try:
        veredicto = await asyncio.wait_for(
            moderacion.revisar(texto, falla_cerrado=True, sin_trazas=True),
            timeout=_PLAZO_MODERACION_S)
    except Exception as err:  # noqa: BLE001
        log.warning("pregunta: la moderación no respondió (%s)", type(err).__name__)
        raise falla("no_disponible") from None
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
