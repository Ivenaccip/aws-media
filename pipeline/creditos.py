"""C5 — monedero de créditos: el gate duro de gasto por usuario.

Pieza de PLATAFORMA (docs/ECONOMIA.md): toda herramienta que queme dinero pasa
por aquí — estimar → saldo → ejecutar → liquidar. La tarifa en créditos vive en
tools/tarifas.json (tarifa de negocio; los dólares de vendors siguen SOLO en
tools/pricing.json).

Selección por env `CREDITOS_BACKEND`: "off" (default — dev local sigue igual
que siempre, sin monedero ni gates) | "postgres" (el servicio en AWS). Reglas
de la spec: se cobra la estimación redondeada hacia arriba ANTES de lanzar; un
fallo nuestro devuelve los créditos; lo que no quema dinero no gasta créditos.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from . import db
from .modelos_ia import DURACION_PREDETERMINADA_S, PREDETERMINADO
from .project import DURACION_MAX_S, DURACION_MIN_S

_TARIFAS_JSON = Path(__file__).resolve().parent.parent / "tools" / "tarifas.json"

# Fallback si el JSON no existe (p. ej. tests aislados del paquete)
PREPARAR_CR = 10
VIDEO_CR_POR_SEGUNDO = 3
VIDEO_PREMIUM_CR_POR_SEGUNDO = 4
IMAGEN_CR = 2

# M23 · V: precio TOTAL (guion + producción) de cada duración que se puede
# elegir. Vacío = la tabla sale de la fórmula (preparar + por_segundo × s).
PRECIO_POR_DURACION: dict[int, int] = {}

PACKS: list[dict] = []  # M1: la UI enseña los packs en el CTA de recarga
PISO_VENTA_USD = 0.015  # M6: valor de venta por crédito — base del margen

# M8 — shorts en la web (fallbacks espejo de tarifas.json §shorts)
SHORTS_TRANSCRIPCION_CR_5MIN = 2
SHORTS_ANALISIS_CR = 2
SHORTS_RENDER_CR = 2

# M17 — importar de YouTube (fallback espejo de tarifas.json §shorts)
SHORTS_IMPORTAR_CR_MIN = 2

# M14 — editar en la web (fallback espejo de tarifas.json §editar)
EDITAR_SUGERENCIAS_CR = 2

# M16.3 — b-roll del editor en la web (fallback espejo de tarifas.json §editar)
BROLL_SUGERENCIAS_CR = 2

# M18 — copiadora de estilos (fallback espejo de tarifas.json §estilos)
ESTILO_ANALIZAR_CR = 3

# M23 C5 — competencia (fallback espejo de tarifas.json §competencia)
COMPETENCIA_POR_CUENTA_CR = 3

# M25 A/F — clip de 8 s (fallback espejo de tarifas.json §clip)
CLIP_CR = 30
CLIP_COMPONER_CR = 2

# M23 · D — MIX, publicidad automática (fallback espejo de tarifas.json §mix)
MIX_POR_PUBLICACION_CR = 5

# R4 — créditos por modelo elegido (tarifas.json §modelos). Sin fallback a
# propósito: un modelo sin número aquí NO se puede pedir. Imagen y editar traen
# un entero por modelo; el clip, uno por duración: {"veo-lite": {4: 18, 6: 28, 8: 36}}
# (en el JSON las llaves son los segundos como texto; aquí ya son enteros).
MODELOS_CR: dict[str, dict[str, int | dict[int, int]]] = {}

def _tabla_de(crudo: dict) -> dict[int, int]:
    """§video.por_duracion → {segundos: total}. Se queda solo con lo que el
    pipeline sabe producir: una llave fuera del rango se cobraría con su precio y
    se produciría recortada, y una mal escrita no puede tumbar la API."""
    tabla = {}
    for k, v in (crudo or {}).items():
        try:
            s, n = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if DURACION_MIN_S <= s <= DURACION_MAX_S:
            tabla[s] = n
    return tabla


def _creditos_de(valor) -> int | None:
    """Un número de créditos válido (entero y positivo) o None. Un cero o un
    negativo en la tarifa regalaría el servicio o abonaría saldo al cobrar."""
    if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0:
        return valor
    return None


def _modelos_de(crudo: dict) -> dict[str, dict[str, int | dict[int, int]]]:
    """§modelos → {tarea: {modelo: créditos | {segundos: créditos}}}. Lo que no
    es un número válido se descarta: un modelo (o una duración) sin tarifa NO se
    ofrece, y una llave mal escrita no puede tumbar la API."""
    tablas = {}
    for tarea, tabla in (crudo or {}).items():
        if not isinstance(tabla, dict):
            continue
        modelos = {}
        for modelo, valor in tabla.items():
            if isinstance(valor, dict):          # clip: un número por duración
                por_duracion = {}
                for seg, cr in valor.items():
                    if (isinstance(seg, str) and seg.isascii() and seg.isdecimal()
                            and int(seg) > 0 and _creditos_de(cr)):
                        por_duracion[int(seg)] = cr
                if por_duracion:
                    modelos[modelo] = dict(sorted(por_duracion.items()))
            elif _creditos_de(valor):
                modelos[modelo] = valor
        tablas[tarea] = modelos
    return tablas


try:
    _t = json.loads(_TARIFAS_JSON.read_text(encoding="utf-8"))
    _v = _t["video"]
    PREPARAR_CR = _v["preparar"]
    VIDEO_CR_POR_SEGUNDO = _v["por_segundo"]
    VIDEO_PREMIUM_CR_POR_SEGUNDO = _v["por_segundo_premium"]
    IMAGEN_CR = _v["imagen"]
    PRECIO_POR_DURACION = _tabla_de(_v.get("por_duracion", {}))
    PACKS = _t.get("packs_usd", [])
    PISO_VENTA_USD = _t.get("economia", {}).get("piso_venta_usd_por_credito", PISO_VENTA_USD)
    _s = _t.get("shorts", {})
    SHORTS_TRANSCRIPCION_CR_5MIN = _s.get("transcripcion_por_5min", SHORTS_TRANSCRIPCION_CR_5MIN)
    SHORTS_ANALISIS_CR = _s.get("analisis", SHORTS_ANALISIS_CR)
    SHORTS_RENDER_CR = _s.get("render_por_short", SHORTS_RENDER_CR)
    SHORTS_IMPORTAR_CR_MIN = _s.get("importar_por_min", SHORTS_IMPORTAR_CR_MIN)
    EDITAR_SUGERENCIAS_CR = _t.get("editar", {}).get("sugerencias", EDITAR_SUGERENCIAS_CR)
    BROLL_SUGERENCIAS_CR = _t.get("editar", {}).get("broll_sugerencias", BROLL_SUGERENCIAS_CR)
    ESTILO_ANALIZAR_CR = _t.get("estilos", {}).get("analizar", ESTILO_ANALIZAR_CR)
    COMPETENCIA_POR_CUENTA_CR = _t.get("competencia", {}).get(
        "por_cuenta", COMPETENCIA_POR_CUENTA_CR)
    _c = _t.get("clip", {})
    CLIP_CR = _c.get("video_8s", CLIP_CR)
    CLIP_COMPONER_CR = _c.get("componer_imagenes", CLIP_COMPONER_CR)
    MIX_POR_PUBLICACION_CR = _t.get("mix", {}).get(
        "por_publicacion", MIX_POR_PUBLICACION_CR)
    MODELOS_CR = _modelos_de(_t.get("modelos"))
except (FileNotFoundError, KeyError, ValueError, TypeError):
    pass  # fallback: tarifa de arriba (2026-09-02); una llave mal escrita no tumba la API


class SinSaldo(Exception):
    """El cobro no procede: saldo insuficiente (o monedero inexistente)."""

    def __init__(self, costo: int, saldo: int):
        self.costo, self.saldo = costo, saldo
        super().__init__(
            # sin instrucción a propósito: la salida la añade la interfaz
            # (monedero.js .cta), que sabe si la recarga está abierta o no.
            # Decirlo aquí también duplicaba la frase en imágenes y crear.
            f"Créditos insuficientes: esta acción cuesta {costo} créditos "
            f"y tu saldo es {saldo}.")


def backend() -> str:
    return os.getenv("CREDITOS_BACKEND", "off")


def activo() -> bool:
    return backend() == "postgres"


def apagados() -> bool:
    """OS·45: ¿el entorno retiró los créditos? (`creditos=False` en infra/entornos.py pone
    CREDITOS=apagados). Distinto de `activo()`: «off» es también el dev local de siempre, y ahí
    `tools/usuarios.py` sigue abonando la cortesía en la base que apunte el .env."""
    return os.getenv("CREDITOS", "").strip().lower() == "apagados"


# ---------------------------------------------------------------------------
# tarifa (créditos por acción)

def costo_preparar() -> int:
    return PREPARAR_CR


def precios_por_duracion() -> dict[int, int]:
    """M23 · V: lo que cuesta la película entera (guion + producción) para cada
    duración elegible. Sus llaves son las únicas duraciones que acepta crear."""
    if PRECIO_POR_DURACION:
        return dict(sorted(PRECIO_POR_DURACION.items()))
    return {s: PREPARAR_CR + math.ceil(VIDEO_CR_POR_SEGUNDO * s)
            for s in range(DURACION_MIN_S, DURACION_MAX_S + 1, 5)}


def costo_producir(duracion_s: int | float) -> int:
    """Producir se cobra por duración OBJETIVO. Una duración de la tabla cobra su
    precio menos el guion, que ya se pagó al empezar; una que no está (proyectos
    de antes de la tabla) sigue con la estimación por segundo hacia arriba."""
    s = float(duracion_s)
    tabla = precios_por_duracion()
    if s.is_integer() and int(s) in tabla:
        return max(0, tabla[int(s)] - PREPARAR_CR)
    return math.ceil(VIDEO_CR_POR_SEGUNDO * s)


def producir_cobrado(p) -> int:
    """Lo que se le cobró a este proyecto al producir. Las devoluciones usan este
    número y no la tabla del momento: entre el cobro y un fallo pueden desplegarse
    precios nuevos (y la API y Fargate se despliegan por separado). Las
    producciones cobradas antes de guardarlo caen a la tarifa de hoy."""
    n = getattr(p, "cobrado_producir", None)
    return costo_producir(p.duracion_s) if n is None else int(n)


def costo_imagen() -> int:
    """Imagen estándar (M1: modificar la opción de personaje)."""
    return IMAGEN_CR


def costo_modelo(tarea: str, modelo_id: str, segundos: int | None = None) -> int:
    """R4: lo que cuesta la tarea con el modelo elegido (tarifas.json §modelos).

    Imagen y editar traen un número por modelo. El clip trae uno por duración:
    sin `segundos` vale la del producto (8 s). Levanta KeyError si no hay
    número —modelo sin tarifa, duración sin tarifa, o una duración pedida a una
    tarea que no la tiene—: no se inventa una tarifa, ni se cobra la de otra
    duración."""
    cr = MODELOS_CR[tarea][modelo_id]
    if not isinstance(cr, dict):
        if segundos is not None:
            raise KeyError(f"{tarea}/{modelo_id} no tiene tarifa por duración")
        return cr
    s = DURACION_PREDETERMINADA_S if segundos is None else segundos
    if type(s) is not int:                 # True o 8.0 caerían en la llave 1 u 8
        raise KeyError(f"{tarea}/{modelo_id}: duración inválida {s!r}")
    return cr[s]


def costo_shorts_analizar(duracion_s: float, con_transcript: bool) -> int:
    """M8: análisis de candidatos (LLM) + transcripción si el proyecto no trae
    canónico — 2 cr por cada 5 min empezados (cubre AssemblyAI de pricing.json)."""
    costo = SHORTS_ANALISIS_CR
    if not con_transcript:
        costo += SHORTS_TRANSCRIPCION_CR_5MIN * math.ceil(float(duracion_s) / 300)
    return costo


def costo_editar(duraciones_a_transcribir_s: list[float]) -> int:
    """E2: lo que cuesta editar (o unir y editar) uno o varios videos. LA única
    fuente del cálculo: la cotización, el cobro de `iniciar` y el reintento
    salen de aquí, jamás de una cifra que venga del navegador.

    La edición (el LLM propone qué quitar) se cobra UNA vez por corrida, no por
    video. La transcripción se cobra por la SUMA de los minutos de lo que no
    trae canónico, en bloques de 5 min empezados: 100 s + 100 s son un solo
    bloque (2 cr), no dos. La lista trae solo las duraciones de lo que SÍ se va
    a transcribir; vacía = nada que transcribir = solo la edición. Con un solo
    video es exactamente la fórmula de `costo_editar_sugerencias`."""
    costo = EDITAR_SUGERENCIAS_CR
    if duraciones_a_transcribir_s:
        # `round(…, 6)`: las duraciones medidas traen 3 decimales y su suma binaria puede quedar 1e-13
        # por encima de un múltiplo exacto de 300 s; sin redondear, `ceil` cobraba un bloque (✦ 2) de más
        costo += SHORTS_TRANSCRIPCION_CR_5MIN * math.ceil(
            round(sum(float(d) for d in duraciones_a_transcribir_s), 6) / 300)
    return costo


def costo_editar_sugerencias(duracion_s: float, con_transcript: bool) -> int:
    """M14: corrida de sugerencias de corte (LLM) + transcripción si el metraje
    no trae canónico — misma tarifa de transcripción que shorts (mismo vendor).
    Un solo video: envoltorio de `costo_editar` (lo importan el barredor, el
    worker y las rutas viejas de /api/editar)."""
    return costo_editar([] if con_transcript else [duracion_s])


def costo_broll_sugerencias() -> int:
    """M16.3: propuestas de recursos visuales (LLM, no genera nada)."""
    return BROLL_SUGERENCIAS_CR


def costo_regen_imagenes(n: int) -> int:
    """M16.3: candidatos de imagen del popup g2 — tarifa de imagen × candidato."""
    return IMAGEN_CR * int(n)


def costo_regen_video(veo_segundos: int | float) -> int:
    """M16.3: animar una ventana con Veo — la regla de tarifas.json §video:
    're-generar una escena = por_segundo × segundos' (del clip de Veo 4/6/8)."""
    return math.ceil(VIDEO_CR_POR_SEGUNDO * float(veo_segundos))


def costo_shorts_importar(duracion_s: float) -> int:
    """M17: traer un video de YouTube al proyecto (descarga vía Apify, que
    cobra por MB ≈ por minuto) — tarifa por minuto EMPEZADO del video fuente."""
    return SHORTS_IMPORTAR_CR_MIN * max(1, math.ceil(float(duracion_s) / 60))


def costo_estilo_analizar() -> int:
    """M18: perfil de estilo de un reel/TikTok — tarifa fija (Apify + visión
    gpt-5-mini cuestan centavos de dólar juntos; los reels son cortos)."""
    return ESTILO_ANALIZAR_CR


def costo_competencia(n_cuentas: int) -> int:
    """M23 C5: revisar la competencia — tarifa POR CUENTA vigilada que entra en
    la corrida. Igual en las tres redes (Instagram cuesta nueve veces más que
    TikTok, pero un botón que cambia de precio según a quién vigilas no se
    puede explicar). Volver a ver un informe ya hecho no cuesta."""
    return COMPETENCIA_POR_CUENTA_CR * max(0, int(n_cuentas))


def costo_clip(n_imagenes: int = 0, modelo: str | None = None,
               segundos: int | None = None, audio: bool = True) -> int:
    """M25 A/F: el clip con audio — una sola llamada al modelo de clip.

    El extra de componer solo aparece con DOS o TRES imágenes, que es cuando hay
    que juntarlas con Grok antes de animar: con cero es text-to-video y con una
    se anima directo, y en ninguno de esos casos se paga Grok. El usuario paga
    lo que usa. Es fijo: no crece ni baja con la duración.

    Sin `modelo` ni `segundos` (la ruta heredada /clip.html) es la tarifa plana
    de 8 s de siempre, §clip.video_8s. R4: con cualquiera de los dos la base sale
    de §modelos.clip, que trae un número por duración (4, 6, 8 s) y vale lo mismo
    que la plana a 8 s. Una duración sin número levanta KeyError: ni cero ni la
    de otra duración.

    `audio=False` (el interruptor de la caja del inicio) cobra el número de
    §modelos.clip_sin_audio, que solo traen los modelos que dejan apagar el sonido
    (Veo Lite y Fast). Sin número ahí levanta KeyError, igual que una duración sin
    tarifa: ni el precio con sonido ni uno inventado; y sin número CON sonido también
    (la compuerta de siempre vale para los dos). El extra de componer no cambia."""
    if not modelo and segundos is None and audio:
        base = CLIP_CR
    else:
        id_ = modelo or PREDETERMINADO["clip"]
        # sin número CON sonido el modelo no se vende, ni mudo: quitar su número de §modelos.clip lo apaga por completo
        base = costo_modelo("clip", id_, segundos)
        if not audio:
            base = costo_modelo("clip_sin_audio", id_, segundos)
    return base + (CLIP_COMPONER_CR if int(n_imagenes) >= 2 else 0)


def costo_shorts_render(n_shorts: int) -> int:
    """M8: Remotion + export en Fargate, por short aprobado."""
    return SHORTS_RENDER_CR * int(n_shorts)


def costo_mix(dias: int) -> int:
    """M23 · D: la campaña de publicidad automática, COMPLETA y por adelantado.

    Días × tarifa, porque sale UNA publicación al día. Se cobra entera al
    encender (decisión del dueño, 18-sep) y se devuelve por DÍA lo que no
    salga: un día que falla devuelve sus créditos, y apagar a mitad devuelve
    los días que no se publicaron. El ejemplo del primer día NO entra en esta
    cuenta: se enseña antes de cobrar y es gratis."""
    return MIX_POR_PUBLICACION_CR * max(0, int(dias))


# ---------------------------------------------------------------------------
# operaciones del monedero (backend postgres; user = DEFAULT_USER_ID hoy)

def saldo(user_id: str | None = None) -> int:
    return db.saldo_creditos(user_id or db.usuario_actual())


def cobrar(creditos: int, referencia: str, user_id: str | None = None) -> int:
    """Debita ANTES de lanzar. Atómico (UPDATE condicionado en Postgres): si el
    saldo no alcanza, levanta SinSaldo y no pasa nada. Devuelve el saldo nuevo."""
    u = user_id or db.usuario_actual()
    nuevo = db.cobrar_creditos(u, int(creditos), referencia)
    if nuevo is None:
        raise SinSaldo(int(creditos), db.saldo_creditos(u))
    return nuevo


def abonar(creditos: int, tipo: str, referencia: str | None = None,
           user_id: str | None = None) -> int:
    return db.abonar_creditos(user_id or db.usuario_actual(), int(creditos),
                              tipo, referencia)


def devolver(creditos: int, referencia: str, user_id: str | None = None) -> int:
    """Fallo nuestro = créditos de vuelta (regla 3 de la spec)."""
    return abonar(int(creditos), "devolucion", referencia, user_id)


def devolver_unica(creditos: int, referencia: str, user_id: str | None = None) -> int | None:
    """Como `devolver`, pero UNA sola vez por referencia: repetirla (el reintento de un
    worker tras un fallo a medias) no abona de nuevo y devuelve None; si se abonó, el saldo
    nuevo. Solo para referencias únicas por hecho (`imagen:<id>`): las que se repiten, como
    «imagen:estudio», siguen en `devolver`.

    Rechaza cantidades de cero o menos: una devolución nunca resta, y un `n` negativo en un doc
    manipulado restaría saldo (solo lo frenaba el CHECK saldo >= 0)."""
    if int(creditos) <= 0:
        raise ValueError(f"una devolución debe ser de al menos 1 crédito, no {creditos!r}")
    return db.abonar_devolucion(user_id or db.usuario_actual(), int(creditos), referencia)


def devolver_cargo(creditos: int, referencia: str, user_id: str | None = None) -> int | None:
    """Devuelve lo cobrado con `referencia` UNA vez por cobro: repetirlo (el reintento de un abono que sí
    entró pero cuya respuesta se perdió) no abona de nuevo y devuelve None, y la devolución de un cobro
    POSTERIOR con la misma referencia (la de un «Reintentar» de E2) sí entra. Para las referencias que
    se repiten legítimamente, donde `devolver_unica` bloquearía la segunda devolución.

    Rechaza cantidades de cero o menos, igual que `devolver_unica`."""
    if int(creditos) <= 0:
        raise ValueError(f"una devolución debe ser de al menos 1 crédito, no {creditos!r}")
    return db.abonar_devolucion_de_cargo(user_id or db.usuario_actual(), int(creditos), referencia)
