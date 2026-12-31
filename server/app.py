"""FastAPI del producto fusionado: f1/e1 + rama generador + cut-editor.

Arranque (desde la raíz del repo): uvicorn server.app:app --port 8011
Un solo worker (estado en memoria + JSON — PLAN-FUSION.md F4)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import re
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse, RedirectResponse,
                               Response)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pipeline import character, flow, media
from pipeline.models import Scene
from pipeline.project import (DURACION_MAX_S, EscenaGuion, OpcionPersonaje, Proyecto, Referencia,
                              cargar_proyecto, listar_proyectos, nuevo_proyecto)
from pipeline.run import resumen_imagenes
from pipeline.scenes import asignar_rutas
from pipeline.pricing import estimar_produccion
from pipeline.styles import ESTILOS, NINGUNO, Estilo, resolver_estilo
from pipeline.voices import VOCES, VOZ_DEFAULT, STABILITY_DEFAULT
from pipeline import fal
from pipeline.config import settings
from pipeline.storage import media_root, videos_root
from pipeline import creditos, db, jobs, media_sync
from pipeline import publico as freno
from server import app_vieja, auth, aviso, diccionario, imagen_cola, migracion, publico_api, web
from server.admin_api import router as admin_router
from server.agenda_api import router as agenda_router
from server.metricas_api import router as metricas_router
from server.blotato_api import router as blotato_router
from server.broll_api import router as broll_router
from server.edicion_api import copia_de_doc, liberar_huerfanas, router as edicion_router
from server.editar_api import editar_publico, router as editar_router
from server.editor import router as editor_router
from server.importar_api import router as importar_router
from server.media_api import router as media_router
from server.overlays_api import router as overlays_router
from server.pagos_api import router as pagos_router
from server import pagos_api
from server.publicar_api import router as publicar_router
from server.publico_api import router as publico_router
from server.acceso import router as acceso_router
from server.estilos_api import router as estilos_router
from server.competencia_api import router as competencia_router
from server.mix_api import router as mix_router
from server.trabajos_api import router as trabajos_router
from server.clip_api import router as clip_router
from server.imagen_cola import router as imagen_cola_router
from server.shorts_api import router as shorts_router
from server.coi_api import router as coi_router
from server.automatiza_api import router as automatiza_router
from server.biblioteca_api import router as biblioteca_router
from server.clases_admin_api import router as clases_admin_router
from server.panel_admin_api import router as panel_admin_router
from server.miembros_admin_api import router as miembros_admin_router
from server.skool_eventos_api import router as skool_eventos_router
from server.os_pregunta_api import router as os_pregunta_router
from server.os_avance_api import router as os_avance_router
from server.os_roadmap_api import router as os_roadmap_router
from server.os_llama_api import admin_router as llama_admin_router
from server.preguntas_admin_api import router as preguntas_admin_router
from server.os_llama_api import router as os_llama_router
from server.os_sesiones_api import router as os_sesiones_router
from server.os_entrar_api import router as os_entrar_router
from server import os_web


def _configurar_logging() -> None:
    """Deja el root en INFO — también dentro de Lambda, que es donde no estaba.

    `basicConfig()` es no-op si el root logger ya tiene handlers, y el runtime
    de Lambda instala el suyo antes de importar este módulo: el `level=INFO`
    nunca se aplicaba, el root se quedaba en WARNING y cada `log.info()` de los
    routers se tiraba en silencio. Siete días de CloudWatch sin una sola línea
    de la aplicación, y en local todo bien — por eso nadie lo notó.

    El `setLevel()` aparte sí surte efecto en los dos sitios, y conserva el
    handler de Lambda, que es el que asocia cada línea con su requestId.
    """
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger().setLevel(logging.INFO)


_configurar_logging()
log = logging.getLogger("peticiones")

# API Gateway corta a los 30 s y la Lambda a los 29: a los 10 s una petición ya
# va camino de morir. WARNING y no INFO para que siga viéndose aunque el root
# vuelva a quedarse en su nivel por defecto.
LENTA_MS = 10_000

app = FastAPI(title="edicion_y_generacion")
app.middleware("http")(auth.middleware)   # M2: exige el JWT en /api/* y /editor/*
# OS·75/76: con APP_VIEJA=apagada, 410 en la app vieja antes de auth y de Aurora
app.middleware("http")(app_vieja.middleware)


@app.exception_handler(jobs.SinCapacidad)
async def _sin_capacidad(request, exc: jobs.SinCapacidad):
    """M23 · D (prerrequisito) — Fargate está lleno.

    Va aquí y no en cada endpoint porque son SEIS los que lanzan a la máquina
    de estados, en cinco archivos. Todos ya envuelven su lanzamiento en un
    try/except que devuelve los créditos y relanza, así que basta con traducir
    lo que sale: 503 con el motivo en claro. Un 500 diría «se rompió algo» de
    una situación en la que no se rompió nada — solo hay que volver luego."""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.middleware("http")
async def _registrar_peticion(request, call_next):
    """Una línea por petición: sin esto «tarda mucho» no tiene ruta ni número.

    Va registrado después de auth para quedar por fuera de él —Starlette apila
    al revés del orden de registro—, así el tiempo medido es el que espera el
    usuario, validación del token incluida. La ruta se registra sin query
    string a propósito: por ahí viajan tokens.
    """
    arranque = time.perf_counter()
    estado = "ERROR"
    try:
        respuesta = await call_next(request)
        estado = respuesta.status_code
        return respuesta
    finally:
        ms = (time.perf_counter() - arranque) * 1000
        log.log(logging.WARNING if ms >= LENTA_MS else logging.INFO,
                "peticion %s %s -> %s en %.0f ms",
                request.method, request.url.path, estado, ms)


app.include_router(editor_router)
app.include_router(importar_router)
app.include_router(overlays_router)
app.include_router(publicar_router)
app.include_router(publico_router)   # RAG·2: /api/publico/*, sin token
app.include_router(acceso_router)    # Fase 2: POST /api/acceso/nueva-clave, sin token
app.include_router(skool_eventos_router)   # bajas: POST /api/skool/eventos, con secreto, sin token
app.include_router(blotato_router)
# antes del mount de static/ de más abajo: si no, /api/agenda cae en StaticFiles
# y devuelve su 404 en HTML
app.include_router(agenda_router)
app.include_router(metricas_router)
app.include_router(broll_router)
app.include_router(media_router)
app.include_router(pagos_router)
app.include_router(admin_router)
app.include_router(shorts_router)
app.include_router(estilos_router)
app.include_router(competencia_router)
app.include_router(clip_router)
# antes de /api/imagenes/{nombre} y /{nombre}/archivo (más abajo): el estado de un pedido
# en segundo plano vive en /api/imagenes/pedidos/{id}
app.include_router(imagen_cola_router)
app.include_router(editar_router)
# E2: /api/edicion/{elegibles,cotizar,iniciar,<n>/reintentar}. La ruta fija
# /api/edicion/proyectos (más abajo) no choca: este router no tiene GET /{nombre}
app.include_router(edicion_router)
app.include_router(mix_router)
app.include_router(trabajos_router)
# Ajustes 3: COI (gratis, sin límite con cuenta y 3 al día sin ella, sin trazas del texto) y la Biblioteca de prompts
app.include_router(coi_router)
# Asistente de Automatizaciones (Fase A, modo «prueba», gasto 0): /api/automatiza/*, con sesión
app.include_router(automatiza_router)
app.include_router(biblioteca_router)
# Guía de clases · S1: /api/admin/clases (solo admin, por el router). Antes del mount de static/ de
# más abajo: si no, cae en StaticFiles y devuelve su 404 en HTML
app.include_router(clases_admin_router)
# El panel de administrador del OS (HANDOFF-ADMIN R1–R3): /api/admin/panel/*, solo admin y solo
# lectura, sobre DynamoDB. También antes del mount de static/
app.include_router(panel_admin_router)
# Bajas de Skool: suspender y reactivar desde el panel (/api/admin/miembros/*), solo admin. Escribe en
# Cognito, por eso no cuelga del panel, que solo lee. También antes de static/
app.include_router(miembros_admin_router)
# OS·43.2 «Pregúntale a la clase»: /api/os/pregunta (con sesión), Pinecone + DynamoDB. Antes de static/
app.include_router(os_pregunta_router)
# OS·44 la ficha y el avance del roadmap: /api/os/avance (con sesión), DynamoDB. Antes de static/
app.include_router(os_avance_router)
# Roadmaps A (23 dic 2026): el roadmap revisado de cada camino, GET /api/os/roadmap/{camino}. Antes de static/
app.include_router(os_roadmap_router)
# La votación del nombre de la llama (24 dic 2026): /api/os/llama (con sesión) y /api/admin/llama
# (solo admin), DynamoDB. Antes de static/
app.include_router(os_llama_router)
app.include_router(llama_admin_router)
# Las preguntas de «Pregúntale a la clase» guardadas sin nombre (24 dic 2026): /api/admin/preguntas
# (solo admin), DynamoDB. Solo hay filas con AULA_GUARDA_PREGUNTAS=1 (dev). Antes de static/
app.include_router(preguntas_admin_router)
# Las próximas sesiones en vivo: /api/os/sesiones (con sesión), el calendario de Skool por StickyHive,
# guardado 3 días en DynamoDB. Antes de static/
app.include_router(os_sesiones_router)
# OS·40 entrar al OS: /api/os/entrar/* (PÚBLICAS: buscar, código por Resend, contraseña). Antes de static/
app.include_router(os_entrar_router)


# Aurora dormida (mín 0 ACU) puede tardar más en despertar que el presupuesto
# del request: 503 con Retry-After en vez de un 500 pelado — el monedero y las
# páginas ya reintentan solos.
@app.exception_handler(db.DespertandoError)
async def _despertando(request, exc):
    return JSONResponse({"detail": "El servicio está despertando — reintenta en unos segundos."},
                        status_code=503, headers={"Retry-After": "10"})


# Red de seguridad: los endpoints ya reservan el nombre antes de crear nada,
# pero cualquier guardar_proyecto_editor sobre un nombre de otra cuenta sale
# como 409 con el mensaje para elegir otro, no como 500.
@app.exception_handler(db.NombreAjeno)
async def _nombre_ajeno(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


ROOT = Path(__file__).resolve().parent.parent  # raíz del repo
MAX_REFS = 4
_tareas: dict[str, asyncio.Task] = {}


@app.get("/api/edicion/proyectos")
def proyectos_edicion():
    """Proyectos videos/video-N para la pestaña e1: estado según qué artefactos existen.
    Con backend postgres (C2/C3) se suman los proyectos registrados por subidas a S3."""
    out = []
    for d in sorted(videos_root().glob("*/")):
        if not (d / "work").is_dir():
            continue
        cuts = (d / "work" / "analysis" / "cuts.json").is_file()
        proxy = (d / "work" / "editor" / "proxy.mp4").is_file()
        canonico = any((d / "work" / "transcripts").glob("*.canonical.json"))
        generado = (d / "pelicula.mp4").is_file()
        out.append({"nombre": d.name, "generado": generado, "canonico": canonico,
                    "cuts": cuts, "editor_listo": cuts and proxy, "subidas": []})
    if db.backend() == "postgres":
        en_fs = {p["nombre"] for p in out}
        user = db.usuario_actual()
        filas = db.listar_proyectos_editor(user)
        # D-15: al abrir la app se sueltan (y se devuelven) las copias huérfanas y se saldan las
        # devoluciones que el API dejó debiendo. Antes solo pasaba cuando la persona volvía a pulsar
        # Iniciar o Reintentar. Es una ayuda: si falla, la lista sale igual.
        try:
            for nombre in liberar_huerfanas(user, filas):
                doc = db.cargar_proyecto_editor(user, nombre)
                for fila in filas:
                    if fila["nombre"] == nombre and isinstance(doc, dict):
                        fila["doc"] = doc
        except Exception:  # noqa: BLE001
            logging.getLogger("edicion").exception("no se pudieron liberar las copias huérfanas")
        for fila in filas:
            if fila["nombre"] in en_fs:
                continue
            if (fila["doc"].get("editar") or {}).get("no_lanzada") is True:
                continue          # una copia que nunca llegó a correr (falló al lanzar) no es una «creación»
            flags = fila["doc"].get("flags", {})   # los pone el puente (C4)
            meta = fila["doc"].get("meta") if isinstance(fila["doc"].get("meta"), dict) else {}
            copia_de = copia_de_doc(fila["doc"])
            out.append({"nombre": fila["nombre"],
                        "generado": flags.get("generado", False),
                        "canonico": flags.get("canonico", False),
                        "cuts": flags.get("cuts", False),
                        # M7: con cuts.json en S3 el editor en nube ya abre (el
                        # puente genera proxy+manifest junto con los cortes)
                        "editor_listo": flags.get("cuts", False),
                        # M14: estado de la corrida de sugerencias (poll de e1)
                        "editar": editar_publico(fila["doc"].get("editar")),
                        "subidas": fila["doc"].get("subidas", []),
                        # UI·26: «Mis videos» del inicio enseña los shorts
                        "creado": fila.get("creado"),
                        "shorts": resumen_shorts(fila["doc"]),
                        # E2: la tarjeta de una copia dice «Copia de …» con el título,
                        # no con el nombre técnico (ed-9f1c0a7b). Los campos de antes
                        # no cambian; estos son aditivos.
                        "titulo": fila["doc"].get("titulo"),
                        "copia_de": copia_de,
                        "n_videos": len(copia_de) if isinstance(fila["doc"].get("copia"), dict) else None,
                        "duracion_s": meta.get("duracion_s"),
                        "formato": meta.get("formato") or _formato_de_meta(meta)})
    return out


def _formato_de_meta(meta: dict) -> str | None:
    """El formato de una medición guardada antes de que `doc.meta` lo trajera."""
    ancho, alto = meta.get("ancho"), meta.get("alto")
    if isinstance(ancho, int) and isinstance(alto, int) and ancho > 0 and alto > 0:
        return "vertical" if alto > ancho else "horizontal"
    return None


def resumen_shorts(doc: dict) -> dict | None:
    """UI·26 — lo que «Mis videos» necesita de los shorts de un proyecto del
    editor, no el doc entero (candidatos, logs, URLs que caducan). None si el
    proyecto nunca pasó por shorts: ni se importó de YouTube ni se analizó.

    estado: `corriendo` (descarga, análisis o render en curso), `listo` (ya
    hay shorts), `error`, o `espera` (te toca: analizar o elegir)."""
    imp = doc.get("importar") or {}
    st = doc.get("shorts") or {}
    if not imp and not st:
        return None
    ren = st.get("render") or {}
    estados = (imp.get("estado"), st.get("estado"), ren.get("estado"))
    if (imp.get("estado") == "descargando" or st.get("estado") == "analizando"
            or ren.get("estado") == "corriendo"):
        estado = "corriendo"
    elif ren.get("estado") == "listo":
        estado = "listo"
    elif "error" in estados:
        estado = "error"
    else:
        estado = "espera"
    inicios = [x for x in (imp.get("inicio"), st.get("inicio")) if isinstance(x, str)]
    return {"estado": estado, "titulo": imp.get("titulo") or "",
            "inicio": min(inicios) if inicios else None,
            "cuantos": len(ren.get("salidas") or []) if estado == "listo" else 0}


def _proyecto(id_: str) -> Proyecto:
    p = cargar_proyecto(id_)
    if p is None:
        raise HTTPException(404, "Proyecto no encontrado")
    return p


def _lanzar(p: Proyecto, coro) -> None:
    t = _tareas.get(p.id)
    if t and not t.done():
        coro.close()
        raise HTTPException(409, "El proyecto ya tiene una tarea en curso")
    _tareas[p.id] = asyncio.create_task(coro)


@app.get("/api/auth/config")
def auth_config():
    """Público: lo que auth.js necesita para mandar al Hosted UI (PKCE).
    En dev local (sin Cognito) devuelve activo=False y la web no exige login."""
    return {"activo": auth.activo(),
            "dominio": os.getenv("COGNITO_DOMINIO", ""),
            "client_id": os.getenv("COGNITO_CLIENT_ID", "")}


@app.get("/api/estilos")
def estilos():
    return [{"id": e.id, "nombre": e.nombre, "descripcion": e.descripcion} for e in ESTILOS.values()] \
        + [{"id": "custom", "nombre": "Personalizado",
            "descripcion": "Descríbelo tú con tus palabras (en inglés funciona mejor)."}]


# --- M13: guardrail del brief ------------------------------------------------
# La UI modera el texto ANTES de mandar la petición que cobra: si no pasa, un
# popup pide reformular y no se gasta nada. Revisar es gratis para el usuario.

class PedidoModerar(BaseModel):
    texto: str


@app.post("/api/moderar")
async def moderar(body: PedidoModerar):
    from pipeline import moderacion
    v = await moderacion.revisar(body.texto)
    return {"permitido": v.permitido, "motivo": v.motivo,
            "mensaje": moderacion.MENSAJE_BASE}


# --- M12: crear imágenes sueltas (sidebar «Crear imágenes») -----------------
# Mismo selector de estilo que crear + un prompt libre. Cobra la tarifa de
# imagen (la misma del cambio de personaje) y guarda bajo _imagenes/ del
# usuario (S3 en la nube, work_dir local en dev).

def _dir_imagenes() -> Path:
    return Path(settings.work_dir) / "_imagenes"


def _publicar_imagen(destino: Path, nombre: str) -> None:
    """En la nube la imagen vive en S3, bajo el usuario del token, y el archivo
    local se BORRA: /tmp/work/_imagenes lo comparten todos los usuarios que
    atiende el mismo contenedor caliente, y lo que se queda ahí lo sirve
    cualquiera que conozca el nombre (M23). En local no hay S3 y el disco es
    la única copia."""
    if jobs.backend() == "aws":
        media_sync.subir_archivo(destino, f"imagenes/{db.usuario_actual()}/{nombre}")
        destino.unlink(missing_ok=True)


class PedidoImagen(BaseModel):
    prompt: str
    estilo: str = "animated"
    estilo_custom: str = ""
    formato: str = ""
    modelo: str = ""     # R4: vacío = el predeterminado


# M23 — los formatos de la herramienta de imágenes. Tabla PROPIA, y no la
# FORMATOS de pipeline.models: esa alimenta a Veo, que no acepta 1:1, y sus
# tests la fijan. Una imagen suelta sí puede ser cuadrada. Sin formato se
# queda en 1:1, que es lo que ha salido siempre.
ASPECTOS_IMAGEN = {"horizontal": "16:9", "vertical": "9:16", "cuadrado": "1:1"}


def _modelo_imagen(tarea: str, pedido: str) -> tuple[str | None, int]:
    """R4: el modelo pedido y sus créditos, validados en el servidor. Sin
    `modelo` todo sigue como siempre (tarifa de imagen, modelo predeterminado);
    con uno, o está en la tabla y trae tarifa en tarifas.json §modelos, o 422."""
    pedido = (pedido or "").strip()
    if not pedido:
        return None, creditos.costo_imagen()
    from pipeline import modelos_ia
    try:
        m = modelos_ia.resolver(tarea, pedido)
        return m.id, creditos.costo_modelo(tarea, m.id)
    except (modelos_ia.ModeloDesconocido, KeyError):
        raise HTTPException(422, f"Ese modelo no está disponible: {pedido!r}")


def _prompt_de_imagen(prompt: str, estilo: Estilo) -> str:
    """El texto que va a fal: lo que escribió la persona, el estilo y las reglas de siempre.
    Con «ninguno» (la caja del inicio) no hay estilo que pegar, y tampoco queda el hueco «. .».
    Todo lo demás —los cinco estilos y «custom», también el vacío— se arma byte por byte como
    siempre: Imágenes y Crear no cambian."""
    if estilo.id == NINGUNO:
        return f"{prompt}. No text, no watermark."
    return f"{prompt}. {estilo.prompt}. No text, no watermark."


@app.post("/api/imagenes")
async def crear_imagen(body: PedidoImagen):
    from uuid import uuid4
    from pipeline import media_fal
    prompt = body.prompt.strip()[:2000]
    if not prompt:
        raise HTTPException(422, "Escribe qué imagen quieres")
    if body.formato and body.formato not in ASPECTOS_IMAGEN:
        raise HTTPException(422, f"formato desconocido: {body.formato!r}")
    aspecto = ASPECTOS_IMAGEN[body.formato or "cuadrado"]
    # «ninguno» (dueño, 14-oct-2026) es lo que manda la caja del inicio: lo que la persona
    # escribe es lo que se dibuja. No está en ESTILOS (no sale en /api/estilos), por eso se
    # nombra aquí. Un id que no conocemos sigue cayendo a «animated», como siempre.
    estilo = resolver_estilo(body.estilo if body.estilo in ESTILOS or body.estilo in ("custom", NINGUNO)
                             else "animated", body.estilo_custom or None)
    modelo, costo = _modelo_imagen("imagen", body.modelo)
    prompt_fal = _prompt_de_imagen(prompt, estilo)
    # los modelos lentos no caben en los 29 s de la petición: se cobran y se encolan, y la
    # pantalla sondea /api/imagenes/pedidos/{id}. Los rápidos —y todo en local— siguen aquí
    if imagen_cola.en_segundo_plano(modelo):
        return imagen_cola.lanzar(db.usuario_actual(), prompt, prompt_fal, aspecto, modelo,
                                  costo)
    if creditos.activo():
        try:
            creditos.cobrar(costo, "imagen:estudio")
        except creditos.SinSaldo as e:
            raise HTTPException(402, str(e))
    nombre = f"{uuid4().hex[:12]}.jpg"
    destino = _dir_imagenes() / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        await media_fal.imagen_fal(prompt_fal, destino, meta={"imagen_estudio": nombre},
                                   aspecto=aspecto, modelo=modelo)
        _publicar_imagen(destino, nombre)
    except HTTPException:
        raise
    except Exception as err:  # noqa: BLE001
        if creditos.activo():
            creditos.devolver(costo, "imagen:estudio")
        raise HTTPException(502, f"No se pudo generar la imagen: {str(err)[:200]}")
    return {"nombre": nombre, "url": f"/api/imagenes/{nombre}"}


@app.post("/api/imagenes/editar")
async def editar_imagen(prompt: str = Form(...), imagen: UploadFile = File(...),
                        marcada: UploadFile | None = File(None),
                        modo: str = Form("pincel"),
                        estilo: str = Form(""), estilo_custom: str = Form(""),
                        modelo: str = Form("")):
    """M15 — «Editor de imágenes». Misma tarifa de imagen.

    Dos modos, porque el editor solo sabía hacer uno y los testers pedían el
    otro (M22 · C):

    - `pincel`: el usuario pinta la zona a cambiar y el front manda la original
      + una copia con esa zona resaltada en rosa. Todo lo demás queda intacto.
    - `todo`: sin zona pintada — cambiar estilo, época o técnica sobre la imagen
      entera. Subían un boceto, pedían «pásalo a acuarela» y el modo pincel les
      devolvía el mismo boceto, porque su instrucción exige que el resto quede
      pixel-idéntico.
    """
    import tempfile
    from uuid import uuid4
    from pipeline import media_fal
    prompt = prompt.strip()[:2000]
    if not prompt:
        raise HTTPException(422, "Describe qué quieres cambiar")
    if modo not in ("pincel", "todo"):
        raise HTTPException(422, f"modo desconocido: {modo!r}")
    # M23 — el estilo es un destino, no un filtro: solo tiene sentido cuando se
    # transforma la imagen entera. En el pincel la zona nueva tiene que pegar
    # con el resto de SU imagen, así que pedirle otro estilo la delataría.
    if modo == "todo" and estilo:
        e = resolver_estilo(estilo if estilo in ESTILOS or estilo == "custom" else "animated",
                            estilo_custom or None)
        if e.prompt:
            prompt = f"{prompt}. Target look: {e.prompt}"
    datos_img = await imagen.read()
    datos_marca = await marcada.read() if marcada is not None else b""
    if not datos_img:
        raise HTTPException(422, "Sube la imagen que quieres editar")
    if modo == "pincel" and not datos_marca:
        raise HTTPException(422, "Pinta la zona a cambiar, o usa el modo de "
                                 "transformar toda la imagen")
    if len(datos_img) > 15 * 1024 * 1024:
        raise HTTPException(422, "La imagen es muy grande (máximo 15 MB)")
    modelo, costo = _modelo_imagen("editar", modelo)
    if creditos.activo():
        try:
            creditos.cobrar(costo, "imagen:editor")
        except creditos.SinSaldo as e:
            raise HTTPException(402, str(e))
    nombre = f"{uuid4().hex[:12]}.jpg"
    destino = _dir_imagenes() / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory() as td:
            ext = Path(imagen.filename or "").suffix.lower()
            f_img = Path(td) / f"original{ext if ext in ('.png', '.jpg', '.jpeg', '.webp') else '.png'}"
            f_img.write_bytes(datos_img)
            if modo == "pincel":
                f_marca = Path(td) / "marcada.jpg"
                f_marca.write_bytes(datos_marca)
                await media_fal.imagen_pincel(prompt, f_img, f_marca, destino,
                                              meta={"imagen_editor": nombre},
                                              modelo=modelo)
            else:
                await media_fal.imagen_transformar(prompt, f_img, destino,
                                                   meta={"imagen_editor": nombre},
                                                   modelo=modelo)
        _publicar_imagen(destino, nombre)
    except HTTPException:
        raise
    except Exception as err:  # noqa: BLE001
        if creditos.activo():
            creditos.devolver(costo, "imagen:editor")
        raise HTTPException(502, f"No se pudo editar la imagen: {str(err)[:200]}")
    return {"nombre": nombre, "url": f"/api/imagenes/{nombre}"}


# M23 · «Mis imágenes» del inicio: las imágenes sueltas nunca tuvieron dónde
# verse después de cerrar la página. Solo nombres con la forma que ponen
# crear/editar (12 hex + .jpg): lo demás del prefijo no es una de ellas.
_NOMBRE_IMAGEN = re.compile(r"[0-9a-f]{12}\.jpg")

# M23 · D — qué nombre aceptamos SERVIR. Es más ancho que el de arriba: por
# aquí pasan también las de MIX, que no son 12 hex sino `mix-<hex>-base.jpg`
# (la foto que sube el usuario) y `mix-<campaña>-<fecha>.jpg` (la de cada
# día). El guarda anterior pedía `isalnum()`, así que el guion las tumbaba
# TODAS: la pantalla pedía su propia foto y le contestábamos 404 en 4 ms, sin
# llegar a mirar S3. Lo que hay que impedir no son los guiones, es salirse de
# la carpeta del usuario — así que la regla nombra lo permitido en vez de
# adivinar lo prohibido: sin barras, sin `..`, y un solo `.jpg` al final.
_NOMBRE_SERVIBLE = re.compile(r"[0-9a-z]+(-[0-9a-z]+)*\.jpg")


def _servible(nombre: str) -> bool:
    return bool(_NOMBRE_SERVIBLE.fullmatch(nombre))


MAX_IMAGENES = 200


@app.get("/api/imagenes")
def mis_imagenes():
    """Las imágenes del usuario, de la más nueva a la más vieja. En la nube se
    leen de SU carpeta de S3 (el usuario sale del token); en local, del disco."""
    # los pedidos en segundo plano (server/imagen_cola.py) se leen ANTES que las imágenes:
    # una que termina entre las dos lecturas sale en las dos (repetida un instante), y al
    # revés no saldría en ninguna. `[]` si no hay o es local; si falla S3 también es `[]`, pero
    # `pendientes_ok` sale en false: la pantalla no debe tomarlo por «no hay pendientes»
    pendientes, pendientes_ok = imagen_cola.pendientes(db.usuario_actual())
    if jobs.backend() == "aws":
        prefijo = f"imagenes/{db.usuario_actual()}/"
        filas = [(k[len(prefijo):], t) for k, t in media_sync.listar_prefijo_con_fecha(prefijo)]
    else:
        d = _dir_imagenes()
        filas = [(f.name, f.stat().st_mtime) for f in d.glob("*.jpg")] if d.is_dir() else []
    filas = sorted(((n, t) for n, t in filas if _NOMBRE_IMAGEN.fullmatch(n)),
                   key=lambda f: f[1], reverse=True)
    return {"total": len(filas),
            "imagenes": [{"nombre": n, "url": f"/api/imagenes/{n}", "creado": int(t)}
                         for n, t in filas[:MAX_IMAGENES]],
            "pendientes": pendientes, "pendientes_ok": pendientes_ok}


@app.get("/api/imagenes/{nombre}/archivo")
def bytes_imagen(nombre: str):
    """M23 — los bytes de una de tus imágenes, servidos por NOSOTROS.

    `ver_imagen` redirige al CDN, y el CDN no manda cabeceras CORS: una imagen
    traída de ahí ensucia el canvas y `toBlob` revienta. Sin esto, «seguir
    editando» lo que acabas de crear solo funcionaría en local, que es donde
    no hay redirección. También lo usa el botón de descargar: `download` no
    funciona entre orígenes.

    En la nube NUNCA se sirve del disco: la carpeta de imágenes es compartida
    por el contenedor. Cada petición baja SU copia —con la clave del usuario
    del token— a un temporal propio que se borra al responder.
    """
    import tempfile

    from starlette.background import BackgroundTask
    if not _servible(nombre):
        raise HTTPException(404, "Imagen no encontrada")
    if jobs.backend() != "aws":
        f = _dir_imagenes() / nombre
        if not f.is_file():
            raise HTTPException(404, "Imagen no encontrada")
        return FileResponse(f, media_type="image/jpeg")
    fd, ruta = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    tmp = Path(ruta)
    if not media_sync.bajar_archivo(f"imagenes/{db.usuario_actual()}/{nombre}", tmp):
        tmp.unlink(missing_ok=True)
        raise HTTPException(404, "Imagen no encontrada")
    return FileResponse(tmp, media_type="image/jpeg",
                        background=BackgroundTask(tmp.unlink, missing_ok=True))


@app.get("/api/imagenes/{nombre}")
def ver_imagen(nombre: str):
    if not _servible(nombre):
        raise HTTPException(404, "Imagen no encontrada")
    f = _dir_imagenes() / nombre
    # en la nube el disco es compartido entre usuarios: solo el CDN, con la
    # carpeta del usuario del token (M23)
    if jobs.backend() != "aws" and f.is_file():
        return FileResponse(f)
    url = media_sync.url_media(f"imagenes/{db.usuario_actual()}/{nombre}")
    if url:
        return RedirectResponse(url)
    raise HTTPException(404, "Imagen no encontrada")


def _minia_personaje(p) -> str | None:
    ops = p.personaje.opciones
    if not ops:
        return None
    i = p.personaje.elegida if p.personaje.elegida is not None and p.personaje.elegida < len(ops) else 0
    return "/".join(ops[i].path.replace("\\", "/").split("/")[-2:])


def _miniatura(p) -> tuple[str | None, str | None]:
    """(principal, respaldo) — rutas relativas (para /archivo/) de la imagen que
    representa la obra. Película lista → el frame de portada, con el personaje
    elegido de respaldo (las películas anteriores a la portada no tienen el
    frame: la card cae al personaje y solo al final al placeholder); si no está
    lista → el personaje elegido, o la primera opción si aún no eligió."""
    per = _minia_personaje(p)
    if p.estado == "listo":
        return "portada.jpg", per
    return per, None


@app.get("/api/proyectos")
def proyectos():
    def fila(p):
        mini, alt = _miniatura(p)
        return {"id": p.id, "creado": p.creado, "estado": p.estado,
                "brief": p.brief[:80], "archivado": p.archivado,
                # UI·26: el tipo de «Mis videos» (idea/auto = Video largo, investigacion = Cuento)
                "modo": p.modo,
                "miniatura": mini, "miniatura_alt": alt}
    return [fila(p) for p in listar_proyectos()]


# --- M12: slots de proyectos activos --------------------------------------
# El candado vive solo en la nube (postgres), como los demás de M5/M7: el dev
# local con JSON no limita nada. None = ilimitado (plan anual).

def _slots() -> int | None:
    if db.backend() != "postgres":
        return None
    return db.slots_usuario(db.usuario_actual())


def _activos() -> int:
    return sum(1 for p in listar_proyectos() if not p.archivado)


@app.get("/api/slots")
def slots():
    return {"slots": _slots(), "activos": _activos()}


@app.post("/api/proyectos/{id_}/reabrir")
def reabrir(id_: str):
    """El botón «Modificar» del resultado: la película lista vuelve a revisión
    para ajustar guion, voz o personaje. Reabrir es gratis; producir de nuevo
    cobra como siempre (el botón lo avisa antes)."""
    p = _proyecto(id_)
    if p.estado != "listo":
        raise HTTPException(409, "Solo una película lista se puede modificar")
    p.estado = "revision"
    p.guardar()
    return p


@app.post("/api/proyectos/{id_}/archivar")
def archivar(id_: str):
    """Libera el slot sin borrar NADA: el doc queda entero y los binarios se
    enfrían solos con la lifecycle del bucket (Glacier IR a los 10 días)."""
    p = _proyecto(id_)
    if p.estado in ("preparando", "produciendo"):
        raise HTTPException(409, "El proyecto tiene una tarea en curso — espera a que termine para archivarlo")
    if not p.archivado:
        p.archivado = True
        p.guardar()
    return p


@app.post("/api/proyectos/{id_}/desarchivar")
def desarchivar(id_: str):
    p = _proyecto(id_)
    if p.archivado:
        tope = _slots()
        if tope is not None and _activos() >= tope:
            raise HTTPException(409, f"No tienes slots libres ({tope} proyectos activos). "
                                     "Archiva otro proyecto para restaurar este.")
        p.archivado = False
        p.guardar()
    return p


@app.post("/api/proyectos")
async def crear(
    brief: str = Form(...), estilo: str = Form("animated"), estilo_custom: str = Form(""),
    duracion_s: int = Form(45), referencias: list[UploadFile] = File(default=[]),
    modo: str = Form("auto"), rubro: str = Form(""), forzar: bool = Form(False),
    pipeline: str = Form(""), personaje_extra: str = Form(""),
    formato: str = Form("horizontal"),
):
    if not brief.strip():
        raise HTTPException(422, "El brief está vacío")
    # «ninguno» (dueño, 14-oct-2026) es solo de las imágenes sueltas de la caja del inicio: una
    # película sin estilo no es lo que ofrece Crear, y el flujo la dibujaría sin él. Antes de
    # crear nada ni gastar en nada.
    if estilo == NINGUNO:
        raise HTTPException(422, "Elige uno de los estilos de la lista.")
    # M23 · V: cada duración tiene su precio en tarifas.json; una que no está en
    # la tabla no tiene precio que cobrar. Antes de gastar en nada.
    duraciones = creditos.precios_por_duracion()
    if duracion_s not in duraciones:
        raise HTTPException(422, "Elige una duración de la lista: "
                                 + ", ".join(f"{s} s" for s in duraciones) + ".")
    if len(referencias) > MAX_REFS:
        raise HTTPException(422, f"Máximo {MAX_REFS} referencias")
    # M12: tope de proyectos activos ANTES de gastar en nada (ni research).
    tope = _slots()
    if tope is not None and _activos() >= tope:
        raise HTTPException(409, {
            "slots": tope,
            "aviso": f"Ya tienes {tope} proyectos activos — es el máximo de tu plan. "
                     "Archiva alguno desde la página de inicio para liberar un slot "
                     "(no se borra nada: un proyecto archivado se puede restaurar)."})
    # F3.3 balanceador: valida tema vs rubro ANTES de crear (y de gastar en research).
    # "forzar" = el usuario vio el aviso y decidió continuar de todos modos.
    if rubro.strip() and modo != "idea" and not forzar:
        from pipeline import research
        veredicto = await research.balancear(brief, rubro.strip())
        if not veredicto["coincide"]:
            raise HTTPException(409, {"balanceador": veredicto["motivo"],
                                      "aviso": "El brief no parece del rubro declarado. "
                                               "Puedes reenviar con forzar=true."})
    # M11 (default 2026-09-07): la web escribe la narración corrida PRIMERO y
    # las escenas se planean después sobre la voz — el guion deja de nacer en
    # cajitas de 8-16 palabras. Escape: ?pipeline=escenas o PIPELINE_DEFAULT.
    if pipeline not in ("escenas", "narracion"):
        pipeline = os.getenv("PIPELINE_DEFAULT", "narracion")
    p = nuevo_proyecto(brief, estilo, estilo_custom or None, min(duracion_s, DURACION_MAX_S),
                       modo=modo, rubro=rubro, pipeline=pipeline, formato=formato)
    p.personaje_extra = personaje_extra.strip()[:500]
    refs_dir = p.workdir / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(referencias):
        if not f.filename:
            continue
        ext = Path(f.filename).suffix.lower() or ".png"
        destino = refs_dir / f"ref_{i}{ext}"
        destino.write_bytes(await f.read())
        p.referencias.append(Referencia(nombre_archivo=f.filename, path=str(destino)))
    p.guardar()
    # C5 gate duro: sin saldo no se lanza nada que cueste dinero. El cobro es
    # atómico en Postgres; si algo truena DESPUÉS del cobro, se devuelve.
    if creditos.activo():
        try:
            creditos.cobrar(creditos.costo_preparar(), f"preparar:{p.id}")
        except creditos.SinSaldo as e:
            raise HTTPException(402, str(e))
    try:
        if jobs.backend() == "aws":
            # C4: preparar corre en el worker SQS. Las refs viajan por S3 (este /tmp
            # no es el del worker); ambos comparten WORK_DIR, así que el path coincide.
            media_sync.subir_dir(p.workdir, media_sync.prefijo_work(db.usuario_actual(), p.id))
            jobs.encolar_preparar(db.usuario_actual(), p.id)
        else:
            _lanzar(p, flow.preparar(p))
    except Exception:
        if creditos.activo():
            creditos.devolver(creditos.costo_preparar(), f"preparar:{p.id}")
        raise
    return p


@app.get("/api/proyectos/{id_}")
def ver(id_: str):
    return _proyecto(id_)


class GuionIn(BaseModel):
    escenas: list[str] = []
    narracion: str | None = None   # M11: pipeline narración = un solo texto
    voz: str | None = None


@app.put("/api/proyectos/{id_}/guion")
def guardar_guion(id_: str, body: GuionIn):
    p = _proyecto(id_)
    if p.estado != "revision":
        raise HTTPException(409, f"El guion solo se edita en revisión (estado: {p.estado})")
    if p.pipeline == "narracion":
        # M5: un texto vacío jamás pisa lo que hay
        if (body.narracion or "").strip():
            p.narracion = body.narracion.strip()
    else:
        p.guion = [EscenaGuion(id=str(i + 1), narracion=t.strip()) for i, t in enumerate(body.escenas) if t.strip()]
    if body.voz:
        if body.voz not in VOCES:
            raise HTTPException(422, f"Voz desconocida: {body.voz}")
        p.voz = body.voz
    p.guardar()
    return p


@app.get("/api/voces")
def voces():
    return [{"id": v, "caracter": d} for v, d in VOCES.items()]


# M1: muestra de voz con TEXTO FIJO, cacheada GLOBAL por voz — se genera una
# sola vez en la vida (≈ $0.01) y de ahí en adelante escuchar voces es gratis.
TEXTO_MUESTRA_VOZ = "Hola, mi nombre es {nombre} y seré tu locutor."


async def _generar_muestra_voz(destino: Path, voz: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    texto = TEXTO_MUESTRA_VOZ.format(nombre=voz)
    try:
        res = await fal.llamar(settings.fal_tts, {"text": texto, "voice": voz, "stability": STABILITY_DEFAULT,
                                                  "similarity_boost": 0.75, "language_code": "es"},
                               timeout_s=120, nombre="tts", meta={"muestra_voz": voz})
        await fal.descargar(res["audio"]["url"], destino)
    except Exception as err:  # noqa: BLE001
        raise HTTPException(502, f"TTS falló: {str(err)[:200]}")


@app.get("/api/voces/{voz}/muestra")
async def muestra_voz(voz: str):
    """Audio de muestra de una voz. Caché: S3 (`voces/<voz>.mp3`) en AWS, media/voces/ en local."""
    if voz not in VOCES:
        raise HTTPException(404, "Voz desconocida")
    bucket = os.getenv("MEDIA_BUCKET", "")
    if bucket:
        import boto3
        import tempfile
        s3, key = boto3.client("s3"), f"voces/{voz}.mp3"
        try:
            s3.head_object(Bucket=bucket, Key=key)
        except Exception:  # noqa: BLE001 — no existe aún: generar una vez
            tmp = Path(tempfile.gettempdir()) / f"muestra_{voz}.mp3"
            await _generar_muestra_voz(tmp, voz)
            s3.put_object(Bucket=bucket, Key=key, Body=tmp.read_bytes(), ContentType="audio/mpeg")
        # `voces/` sí lo sirve el CDN (son muestras del catálogo, de nadie);
        # url_media resuelve las dos ramas que había aquí a mano.
        return RedirectResponse(media_sync.url_media(key))
    destino = media_root() / "media" / "voces" / f"{voz}.mp3"
    if not destino.exists():
        await _generar_muestra_voz(destino, voz)
    return FileResponse(destino, media_type="audio/mpeg")


class PersonajeIn(BaseModel):
    elegida: int
    nombre: str | None = None


@app.put("/api/proyectos/{id_}/personaje")
def elegir_personaje(id_: str, body: PersonajeIn):
    p = _proyecto(id_)
    if p.estado != "revision":
        raise HTTPException(409, f"Solo en revisión (estado: {p.estado})")
    if not 0 <= body.elegida < len(p.personaje.opciones):
        raise HTTPException(422, "Opción inválida")
    p.personaje.elegida = body.elegida
    if body.nombre:
        p.personaje.nombre = body.nombre.strip()
    p.guardar()
    return p


def _sync_workdir(p: Proyecto) -> None:
    """C4: en AWS los archivos generados por la API viajan a S3 (el /tmp de la
    Lambda es efímero); /archivo/{nombre} los sirve por CDN si ya no están."""
    if jobs.backend() == "aws":
        media_sync.subir_dir(p.workdir, media_sync.prefijo_work(db.usuario_actual(), p.id))


@app.post("/api/proyectos/{id_}/personaje/generar")
async def generar_personaje(id_: str):
    """M1: 2 opciones SIN imagen de referencia, derivadas del guion. Gratis —
    está incluido en los créditos de preparar (repara proyectos varados)."""
    p = _proyecto(id_)
    if p.estado != "revision":
        raise HTTPException(409, f"Solo en revisión (estado: {p.estado})")
    if p.personaje.opciones:
        raise HTTPException(409, "Este proyecto ya tiene opciones de personaje")
    if not p.tiene_guion():
        raise HTTPException(422, "El guion está vacío")
    d = await character.describir_desde_guion(flow.guion_numerado(p))
    per = await character.preparar_personaje_sin_ref(p, resolver_estilo(p.estilo, p.estilo_custom), d)
    if not per.opciones:
        raise HTTPException(502, "No se pudieron generar las opciones — vuelve a intentarlo")
    p.personaje = per
    p.guardar()
    _sync_workdir(p)
    return p


class ModificarPersonajeIn(BaseModel):
    instruccion: str
    opcion: int | None = None  # default: la elegida


@app.post("/api/proyectos/{id_}/personaje/modificar")
async def modificar_personaje(id_: str, body: ModificarPersonajeIn):
    """M1: edita una opción con una instrucción («ponle lentes»). Tarifa de
    imagen estándar; la versión nueva se AGREGA (las versiones no se borran)."""
    p = _proyecto(id_)
    if p.estado != "revision":
        raise HTTPException(409, f"Solo en revisión (estado: {p.estado})")
    idx = body.opcion if body.opcion is not None else p.personaje.elegida
    if idx is None or not 0 <= idx < len(p.personaje.opciones):
        raise HTTPException(422, "Elige primero la opción que quieres modificar")
    instruccion = body.instruccion.strip()
    if not instruccion:
        raise HTTPException(422, "Escribe qué quieres cambiar")
    base = p.personaje.opciones[idx]
    costo_cr = creditos.costo_imagen()
    if creditos.activo():
        try:
            creditos.cobrar(costo_cr, f"imagen:{p.id}")
        except creditos.SinSaldo as e:
            raise HTTPException(402, str(e))
    try:
        prompt = (f"{instruccion}. Keep the same character identity as the reference image. "
                  f"{resolver_estilo(p.estilo, p.estilo_custom).prompt}. Clean neutral background, no text.")
        res = await fal.llamar(settings.fal_imagen_edit,
                               {"prompt": prompt, "image_urls": [base.url], "aspect_ratio": "1:1"},
                               timeout_s=settings.grok_timeout_s, nombre="grok",
                               meta={"personaje_mod": p.id})
        url = ((res.get("images") or [{}])[0]).get("url")
        if not url:
            raise RuntimeError("el modelo no devolvió imagen")
        i = len(p.personaje.opciones)
        destino = p.workdir / "personaje" / f"opcion_{i}.jpg"
        await fal.descargar(url, destino)
        p.personaje.opciones.append(OpcionPersonaje(url=url, path=str(destino)))
        p.personaje.elegida = i
        p.guardar()
        _sync_workdir(p)
    except Exception as err:  # noqa: BLE001 — fallo nuestro = créditos de vuelta
        if creditos.activo():
            creditos.devolver(costo_cr, f"imagen:{p.id}")
        raise HTTPException(502, f"No se pudo modificar la imagen: {str(err)[:200]}")
    return p


class EstimacionIn(BaseModel):
    escenas: list[str]


@app.post("/api/proyectos/{id_}/estimacion")
def estimacion(id_: str, body: EstimacionIn):
    p = _proyecto(id_)
    est = estimar_produccion([t for t in body.escenas if t.strip()])
    if creditos.activo():
        # el cobro real de producir es por duración OBJETIVO (docs/ECONOMIA.md)
        est["creditos"] = creditos.costo_producir(p.duracion_s)
        est["creditos_saldo"] = creditos.saldo()
    return est


@app.get("/api/creditos")
def creditos_estado():
    """Saldo y movimientos del monedero (C5). Sin backend: {"activo": False}."""
    if not creditos.activo():
        return {"activo": False}
    u = db.usuario_actual()
    # M4: cada pack lleva su Payment Link con el user_id incrustado (si el
    # dueño ya configuró los links); sin links la UI cae al modo concierge
    links = pagos_api.links_packs(u)
    packs = [{**p, **({"link": links[p["creditos"]]} if p["creditos"] in links else {})}
             for p in creditos.PACKS]
    return {"activo": True, "saldo": creditos.saldo(u),
            "tarifas": {"preparar": creditos.costo_preparar(),
                        "video_por_segundo": creditos.VIDEO_CR_POR_SEGUNDO,
                        # M23 · V: el total de cada duración elegible (la pantalla
                        # de crear arma su reloj con estas llaves)
                        "video_por_duracion": creditos.precios_por_duracion(),
                        "imagen": creditos.costo_imagen()},
            "packs": packs,  # M1: la UI arma el CTA de recarga con esto
            "movimientos": db.movimientos_creditos(u, 20)}


@app.post("/api/proyectos/{id_}/producir")
async def producir(id_: str, aprobar_imagenes: bool = False):  # async: create_task necesita el loop del servidor
    """`aprobar_imagenes` es el modo manual de M22 · G: la producción se para
    a enseñar la imagen de cada cadena antes de animarla. El cobro no cambia —
    la película se paga entera aquí— y lo que cuesta aparte es pedir otra
    imagen, que sí quema dinero nuevo."""
    p = _proyecto(id_)
    if p.estado not in ("revision", "error"):  # error → reintento con el mismo guion y personaje
        raise HTTPException(409, f"Solo se produce desde revisión (estado: {p.estado})")
    p.error, p.progreso = None, {}
    if not p.tiene_guion():
        raise HTTPException(422, "El guion está vacío")
    if p.personaje.url_elegida is None:
        raise HTTPException(422, "Elige una opción de personaje")
    # M5 (deuda C5-4): claim ATÓMICO del estado antes de cobrar — dos clics
    # ultrarrápidos ya no pueden pasar ambos el check y cobrar dos veces.
    # Solo aplica con estado en Postgres; en dev local (json) no hay carrera
    # que importe (un solo usuario, un solo proceso).
    estado_previo = p.estado
    reclamado = db.backend() == "postgres"
    if reclamado and not db.reclamar_produccion(db.usuario_actual(), p.id):
        raise HTTPException(409, "Esta película ya se está produciendo")
    # C5: se cobra la duración objetivo ANTES de lanzar (estimación hacia
    # arriba); si la producción falla, el worker devuelve los créditos.
    costo_cr = creditos.costo_producir(p.duracion_s)
    if creditos.activo():
        try:
            creditos.cobrar(costo_cr, f"producir:{p.id}")
        except creditos.SinSaldo as e:
            if reclamado:
                db.liberar_produccion(db.usuario_actual(), p.id, estado_previo)
            raise HTTPException(402, str(e))
        p.cobrado_producir = costo_cr   # lo que se devuelve si falla
    fase = "imagenes" if aprobar_imagenes else "todo"
    try:
        if jobs.backend() == "aws":
            # C4 regla dura: producciones SIEMPRE por Step Functions (→ Fargate).
            p.estado, p.etapa = "produciendo", "encolado"
            p.guardar()
            jobs.lanzar_produccion(db.usuario_actual(), p.id, fase)
        else:
            _lanzar(p, flow.producir(p, fase))
    except Exception:
        if creditos.activo():
            creditos.devolver(costo_cr, f"producir:{p.id}")
        if reclamado:
            db.liberar_produccion(db.usuario_actual(), p.id, estado_previo)
        raise
    return p


# --- M22 · G: la pausa para aprobar las imágenes ---------------------------
# La película se cobró entera al pulsar Producir, así que animar no cobra nada:
# lo único que cuesta aquí es pedir OTRA imagen, que es lo que quema dinero
# nuevo ($0.02 dólares contra los $0.24 de animar ocho segundos).

def _estado_produccion(p: Proyecto) -> dict:
    """estado.json de la producción. En la nube lo escribió Fargate y la Lambda
    no tiene ese disco: la fuente de verdad es S3."""
    if jobs.backend() == "aws":
        key = media_sync.prefijo_work(db.usuario_actual(), p.id) + "estado.json"
        txt = media_sync.leer_texto(key)
        if txt is None:
            raise HTTPException(404, "No encuentro las imágenes de esta película")
        return json.loads(txt)
    f = p.workdir / "estado.json"
    if not f.is_file():
        raise HTTPException(404, "No encuentro las imágenes de esta película")
    return json.loads(f.read_text(encoding="utf-8"))


def _guardar_estado_produccion(p: Proyecto, d: dict) -> None:
    p.workdir.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(d, ensure_ascii=False, indent=2)
    (p.workdir / "estado.json").write_text(texto, encoding="utf-8")
    if jobs.backend() == "aws":
        media_sync.escribir_texto(
            media_sync.prefijo_work(db.usuario_actual(), p.id) + "estado.json", texto)


class RegenerarImagenIn(BaseModel):
    prompt: str | None = None
    confirmar: bool = False


@app.post("/api/proyectos/{id_}/imagenes/{escena}/regenerar")
async def regenerar_imagen(id_: str, escena: str, body: RegenerarImagenIn):
    """«Otra distinta»: una imagen nueva para esa cadena, con el mismo prompt o
    con el que escribió el usuario. Gate 428 con el costo antes de cobrar, como
    el popup de imágenes del editor."""
    p = _proyecto(id_)
    if p.estado != "imagenes":
        raise HTTPException(409, f"Esta película no está esperando aprobación (estado: {p.estado})")
    costo_cr = creditos.costo_imagen()
    if not body.confirmar:
        raise HTTPException(428, json.dumps({"creditos": costo_cr, "que": "imagen"}))

    d = _estado_produccion(p)
    escenas = [Scene(**e) for e in d.get("escenas", [])]
    i = next((n for n, e in enumerate(escenas) if e.id == escena and e.imagen_fija), None)
    if i is None:
        raise HTTPException(404, "Esa imagen no es de esta película")
    # la ruta guardada es del disco de Fargate: aquí la imagen se escribe en el
    # workdir de esta máquina y de ahí sube a S3
    e = asignar_rutas(escenas[i].model_copy(update={"audio_path": None}), p.workdir)

    if creditos.activo():
        try:
            creditos.cobrar(costo_cr, f"imagen:{p.id}")
        except creditos.SinSaldo as err:
            raise HTTPException(402, str(err))
    try:
        escenas[i] = await media.regenerar_imagen(e, body.prompt)
    except Exception as err:  # noqa: BLE001 — fallo nuestro = créditos de vuelta
        if creditos.activo():
            creditos.devolver(costo_cr, f"imagen:{p.id}")
        raise HTTPException(502, f"No se pudo generar otra imagen: {str(err)[:200]}")

    d["escenas"] = [x.model_dump(mode="json") for x in escenas]
    _guardar_estado_produccion(p, d)
    p.progreso["imagenes"] = resumen_imagenes(escenas)
    p.guardar()
    _sync_workdir(p)
    return p


@app.post("/api/proyectos/{id_}/animar")
async def animar(id_: str):
    """El botón «Animar»: las imágenes están decididas y arranca la segunda
    mitad. No cobra — la película se pagó entera al pulsar Producir."""
    p = _proyecto(id_)
    if p.estado != "imagenes":
        raise HTTPException(409, f"Esta película no está esperando aprobación (estado: {p.estado})")
    # mismo claim atómico que producir: dos clics seguidos lanzan una sola vez
    reclamado = db.backend() == "postgres"
    if reclamado and not db.reclamar_produccion(db.usuario_actual(), p.id, ("imagenes",)):
        raise HTTPException(409, "Esta película ya se está animando")
    try:
        if jobs.backend() == "aws":
            p.estado, p.etapa = "produciendo", "encolado"
            p.guardar()
            jobs.lanzar_produccion(db.usuario_actual(), p.id, "animar")
        else:
            _lanzar(p, flow.producir(p, "animar"))
    except Exception:
        if reclamado:
            db.liberar_produccion(db.usuario_actual(), p.id, "imagenes")
        raise
    return p


@app.post("/api/proyectos/{id_}/cancelar")
def cancelar(id_: str):
    """«Mejor no»: la película vuelve a revisión y se devuelve lo que NO se
    gastó. Se cobró la producción entera por adelantado; de eso solo se quemó
    una imagen por cadena, así que el resto —los créditos de animar, que son
    casi todos— vuelve al monedero. Nadie paga por una película que no existe."""
    p = _proyecto(id_)
    if p.estado != "imagenes":
        raise HTTPException(409, f"Esta película no está esperando aprobación (estado: {p.estado})")
    n = 0
    if creditos.activo():
        gastado = creditos.costo_imagen() * max(1, len(p.progreso.get("imagenes") or []))
        n = max(0, creditos.producir_cobrado(p) - gastado)
        if n:
            creditos.devolver(n, f"cancelar:{p.id}")
    p.estado, p.etapa = "revision", None
    p.progreso = {}
    p.guardar()
    return {"proyecto": p, "devueltos": n}


@app.get("/api/proyectos/{id_}/archivo/{nombre:path}")
def archivo(id_: str, nombre: str):
    p = _proyecto(id_)
    f = (p.workdir / nombre).resolve()
    if p.workdir.resolve() not in f.parents:
        raise HTTPException(404, "Archivo no encontrado")
    if f.is_file():
        return FileResponse(f)
    # C4: el archivo puede haberlo escrito OTRO ejecutor — está en S3 vía CDN
    prefijo = media_sync.prefijo_work(db.usuario_actual(), p.id)
    url = media_sync.url_media(f"{prefijo}{nombre}")
    if url:
        return RedirectResponse(url)
    raise HTTPException(404, "Archivo no encontrado")


# M19: assets con la VERSIÓN en el nombre — cambiarlos significa publicar otro
# nombre, así que se pueden cachear a lo bruto. Son los dos pesados del orbe (el
# motor y su shader), que viajan por Lambda sin CDN: una semana de caché los
# saca del camino crítico. NO se listan aquí orbe.js ni ningún otro estático:
# esos tienen que revalidar para que un fix de UI llegue con el siguiente deploy.
# UI·10: las fuentes de la carta de diseño también: llevan versión en el
# nombre (.v1.woff2) y pesan 30-40 KB cada una.
INMUTABLES = {"orbe-gpu.v1.js", "orbe.v1.wgsl",
              "geist-latin.v1.woff2", "bricolage-latin.v1.woff2",
              # las del OS, para /temario
              "jakarta-latin.v1.woff2", "jetbrains-mono-latin.v1.woff2"}
# python:3.10-slim no trae /etc/mime.types y la tabla interna de Python no
# conoce .woff2: sin esto la fuente saldría como text/plain.
mimetypes.add_type("font/woff2", ".woff2")


_SIN_CACHE = {"Cache-Control": "no-cache"}
# los 302 hacia el estudio: que ninguna caché los guarde (los de server/web.py y server/migracion.py llevan lo mismo)
_NO_GUARDAR = {"Cache-Control": "no-store"}
_REVALIDA_BORDE = {"Cache-Control": "no-cache",
                   "Cloudflare-CDN-Cache-Control": "max-age=60"}


def _tipo(resp) -> str:
    return str(getattr(resp, "media_type", "") or "").split(";")[0].strip()


def _es_codigo(resp) -> bool:
    return _tipo(resp) in {"application/javascript", "text/javascript", "text/css"}


def _es_html(resp) -> bool:
    return _tipo(resp) == "text/html"


# RAG·10/13 · páginas de static/ que son plantillas (server/aviso.py): solo se
# sirven llenas, por su ruta limpia
PLANTILLAS = {"automatiza.html": "/automatiza", "privacidad.html": "/privacidad",
              "terminos.html": "/terminos", "acceso.html": "/acceso",
              "glosario.html": "/temario", "coi-publica.html": "/coi",
              # RAG·35: las de la baja solo existen con un token; crudas, a /automatiza
              "baja.html": "/automatiza", "baja-hecha.html": "/automatiza"}
# 14-oct-2026 · donde /automatiza no se sirve (pipeline/publico.py `publicado`,
# hoy producción) tampoco salen sus archivos por su dirección (la imagen para
# redes dice «gratis del 10 al 25 de octubre»), sus plantillas crudas no
# redirigen a ella, y robots.txt es el de siempre (server/sin_automatiza/).
SOLO_CON_AUTOMATIZA = {"automatiza.css", "automatiza.js", "sondeo.js", "automatiza-og.png",
                       *(p for p, ruta in PLANTILLAS.items() if ruta == "/automatiza")}


class _StaticCacheado(StaticFiles):
    """Los assets pesados (imágenes de muestra de /estilos/) viajan por Lambda —
    sin Cache-Control el navegador los re-descarga en cada clic de estilo
    (hasta ~370 KB por imagen). Un día de caché basta: solo cambian con deploy
    y el ETag de StaticFiles revalida al vencer.

    UI·3 · HTML, JS y CSS revalidan en cada carga (así un fix de UI llega con
    el siguiente deploy; tarjeta congelada «Cache-Control para auth.js y
    monedero.js»). Antes no llevaban cabecera y Cloudflare les ponía la suya:
    medido el 27-sep, /auth.js, /monedero.js y /carta.css salían con
    `max-age=14400` y HIT — un fix tardaba hasta 4 h en llegar. Ahora:
      · Cache-Control: no-cache — el navegador pregunta siempre. Cloudflare lo
        deja pasar tal cual (medido en «/», que ya lo llevaba).
      · Cloudflare-CDN-Cache-Control: max-age=60 — SOLO para el borde, que no
        lo reenvía. El JS y el CSS siguen saliendo del borde: una carga del
        estudio pide ~8 a la vez y, sin esto, cada una despertaría una Lambda
        del techo de 10 que el API comparte con el worker. Un deploy llega al
        borde en ≤ 60 s sin purgar nada.
    El HTML no se cachea en el borde por defecto (sale DYNAMIC): solo no-cache.

    El filtro de imágenes va por media_type y el de INMUTABLES por NOMBRE: todo
    el JS del repo comparte media_type, así que ahí no se puede distinguir."""

    async def get_response(self, path: str, scope):
        # RAG·10 · las plantillas de /automatiza tienen sus rutas (más abajo),
        # pero «//automatiza.html» o «/%2E/automatiza.html» no casan con ellas
        # y aquí se normalizan al mismo archivo: tampoco salen crudas por ahí.
        if path in SOLO_CON_AUTOMATIZA and not freno.publicado():
            raise HTTPException(status_code=404)
        if path == "robots.txt" and not freno.publicado():
            return FileResponse(aviso.SIN_AUTOMATIZA / "robots.txt", headers=_REVALIDA_BORDE)
        if path in PLANTILLAS:
            return RedirectResponse(PLANTILLAS[path], status_code=302)
        return await super().get_response(path, scope)

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        if str(getattr(resp, "media_type", "")).startswith("image/"):
            resp.headers["Cache-Control"] = "public, max-age=86400"
        elif args and Path(str(args[0])).name in INMUTABLES:
            resp.headers["Cache-Control"] = "public, max-age=604800, immutable"
        elif _es_codigo(resp) or (args and Path(str(args[0])).name == "robots.txt"):
            # robots.txt: sin cabecera, Cloudflare lo guardaba 4 horas (medido el 27-dic-2026)
            resp.headers.update(_REVALIDA_BORDE)
        elif _es_html(resp):
            resp.headers.update(_SIN_CACHE)
        return resp


# M23 · crear y editar imágenes son UNA página. Las dos viejas se quitaron;
# quien las tenga guardadas llega a la nueva (el editor, ya en modo editar).
# 302 y no 301: un 301 se queda en la caché del navegador para siempre.
@app.get("/crear-imagenes.html", include_in_schema=False)
def _crear_imagenes_viejo():
    return RedirectResponse("/imagenes.html", status_code=302)


@app.get("/editor-imagenes.html", include_in_schema=False)
def _editor_imagenes_viejo():
    return RedirectResponse("/imagenes.html?editar=1", status_code=302)


# Tarjetas 37 y 38 · «/» es la portada pública y el estudio vive en /estudio/.
# /estudio/ es la principal (el mapa): la sirve server/web.py (web.montar, abajo).
# Cualquier «/?algo» es un enlace viejo al estudio (?p=, ?blotato=conectar…):
# 302 conservando el query. 302 y no 301, igual que arriba; los dos 302 de aquí
# van con `no-store`, como los de web.py y migracion.py: un 302 guardado en una
# caché no se entera del deploy que cambia a dónde lleva.
# no-cache en las páginas (_SIN_CACHE, arriba): son HTML y un cambio de portada
# tiene que llegar solo.


# OS·48 · Irremplazables OS v4 (os/dist), si está compilado: en /os/ o, donde el entorno lo hace
# la principal (OS_PRINCIPAL=1: dev y prod), en «/» con /os/ y /estudio/ llevando ahí. Va AQUÍ,
# antes de la portada, de /estudio y de web.montar: en Starlette gana la primera ruta que casa.
# Sin os/dist o sin la bandera, la portada y el Estudio siguen como abajo.
os_web.montar(app)


@app.get("/", include_in_schema=False)
def _portada(request: Request):
    if request.url.query:
        return RedirectResponse(f"/estudio/?{request.url.query}", status_code=302, headers=_NO_GUARDAR)
    return FileResponse(ROOT / "static" / "portada.html", headers=_SIN_CACHE)


# HEAD como GET (`curl -I`, los verificadores de enlaces): sin él, HEAD /estudio caía en static/ y daba 404
@app.api_route("/estudio", methods=["GET", "HEAD"], include_in_schema=False)
def _estudio_sin_barra(request: Request):
    q = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/estudio/{q}", status_code=302, headers=_NO_GUARDAR)


# /estudio/ (la principal) la registra server/web.py (web.montar, abajo); con la
# cookie de la clásica, o sin web/dist, lleva al inicio clásico
# (migracion.principal_a_la_clasica). La URL vieja del inicio es /index.html:
# la decide server/migracion.py (en `todos`, 302 a /estudio/; con la cookie
# `ui=clasica`, el index.html de siempre con no-cache).


@app.get("/entrar", include_in_schema=False)
def _entrar():
    return FileResponse(ROOT / "static" / "entrar.html", headers=_SIN_CACHE)


# RAG·10/13 · /automatiza y las dos páginas legales: para gente de fuera y sin
# sesión. Se sirven llenas (server/aviso.py pone los {{huecos}} del dueño) y
# con su CSP: /automatiza es la única superficie anónima con formulario, así
# que nada en línea —ni <script>, ni <style>, ni style=, ni onclick=—.
#
# /privacidad y /terminos son el aviso y los términos de TODO Irremplazables
# (el Estudio y /automatiza): los enlaza también el pie de la portada y de
# /entrar. Hasta el PR #160, main las servía como HTML estático con
# FileResponse; desde ahí las sirve este mecanismo en todos lados y sus rutas
# NO se duplican. Donde /automatiza no se sirve (producción hasta RAG·30) el
# archivo no es la plantilla de static/ sino la copia de server/sin_automatiza/
# (ver `_legal`, más abajo). De las de main se conserva lo que hacían de más:
# contestar HEAD (ver _pagina_publica).
_CSP_PUBLICA = ("default-src 'none'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "manifest-src 'self'")
_CABECERAS_PUBLICAS = {
    "Content-Security-Policy": _CSP_PUBLICA,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    **_SIN_CACHE,
}
# El único host que se indexa. Con el dominio propio (infra/stacks/dominio.py:
# CNAME de Cloudflare → dominio personalizado de API Gateway, sin mapeo de
# ruta) el Host llega tal cual hasta aquí; cualquier otro —el execute-api de
# dev o de prod, localhost— es la MISMA página con otra dirección, y
# duplicada en los buscadores le quitaría peso a la de verdad.
DOMINIO_INDEXABLE = "irremplazables.xyz"
_NO_INDEXAR = {"X-Robots-Tag": "noindex, nofollow"}


def _se_indexa(request: Request) -> bool:
    host = request.headers.get("host", "").strip().lower().rsplit(":", 1)[0]
    return host.rstrip(".") == DOMINIO_INDEXABLE


def _pagina_publica(request: Request, nombre: str, *, indexable: bool = True,
                    status: int = 200, directorio: Path | None = None):
    try:
        cuerpo = aviso.renderizar(nombre, directorio)
    except FileNotFoundError:
        return HTMLResponse("<!doctype html><title>No encontrada</title>"
                            "<p>Esta página no existe.</p>", status_code=404,
                            headers={**_CABECERAS_PUBLICAS, **_NO_INDEXAR})
    return _responder_publica(request, cuerpo, indexable=indexable, status=status)


def _responder_publica(request: Request, cuerpo: str, *, indexable: bool = True,
                       status: int = 200):
    cabeceras = dict(_CABECERAS_PUBLICAS)
    if not (indexable and _se_indexa(request)):
        cabeceras.update(_NO_INDEXAR)
    if status != 200:
        return HTMLResponse(cuerpo, status_code=status, headers=cabeceras)
    # no-cache revalida en cada carga: con el ETag, la revalidación es un 304
    datos = cuerpo.encode()
    etag = '"' + hashlib.sha256(datos).hexdigest()[:32] + '"'
    cabeceras["ETag"] = etag
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=cabeceras)
    if request.method == "HEAD":
        # las mismas cabeceras que el GET (CSP, ETag, tipo y largo) y sin
        # cuerpo: es lo que preguntan `curl -I` y los verificadores de enlaces
        return Response(status_code=200, media_type="text/html",
                        headers={**cabeceras, "Content-Length": str(len(datos))})
    return HTMLResponse(cuerpo, headers=cabeceras)


def _sin_automatiza_es_404() -> None:
    """Decisión del dueño (14-oct-2026): donde /automatiza no se sirve (hoy
    producción, hasta RAG·30; pipeline/publico.py `publicado`) sus rutas dan el
    mismo 404 que una ruta que no existe. Antes salía la página en pausa,
    indexable, prometiendo «gratis del 10 al 25 de octubre»."""
    if not freno.publicado():
        raise HTTPException(status_code=404)


@app.get("/automatiza", include_in_schema=False)
def _automatiza(request: Request):
    _sin_automatiza_es_404()
    return _pagina_publica(request, "automatiza.html")


def _con_query(ruta: str, request: Request) -> str:
    # los utm_* viajan en el query (RAG·10): un redirect no los puede perder
    return f"{ruta}?{request.url.query}" if request.url.query else ruta


@app.get("/automatiza/", include_in_schema=False)
def _automatiza_barra(request: Request):
    _sin_automatiza_es_404()
    return RedirectResponse(_con_query("/automatiza", request), status_code=302)


@app.get("/automatiza/c/{publico_id}", include_in_schema=False)
def _automatiza_corrida(request: Request, publico_id: str):
    """El «enlace para volver»: la MISMA página, que lee el id del path. Nunca
    se indexa (es el resultado de alguien). Si la corrida existe lo dice el
    API cuando la página pregunta.

    Un id con otra forma —un enlace que un chat o un copiar a medias
    cortó— es 404, pero con la MISMA página: el JS ve que la ruta no trae un
    id y enseña «No encontramos esa petición» sobre el formulario, igual que
    con un id que no existe."""
    _sin_automatiza_es_404()
    if not publico_api.ID_PUBLICO.fullmatch(publico_id):
        return _pagina_publica(request, "automatiza.html", indexable=False, status=404)
    return _pagina_publica(request, "automatiza.html", indexable=False)


# RAG·35 · el enlace de baja de la lista de novedades (pipeline/novedades.py).
# GET enseña la pregunta y NO da de baja: los clientes de correo y los
# antivirus abren los enlaces solos. POST da de baja; lo mandan el botón de la
# página y el «Cancelar suscripción» de Gmail/Outlook (List-Unsubscribe-Post,
# RFC 8058), que no espera nada más que un 200. Como el resto de lo público,
# la base se toca dentro del candado de identidad (db.camino_publico).
_BAJA_HECHA = ("Listo, ya no recibirás novedades",
               "Te quitamos de la lista de novedades de Irremplazables. Si te llega "
               "algún correo que ya iba en camino, ese es el último.")
_BAJA_ENLACE_MALO = ("Este enlace no sirve",
                     "Puede que se haya cortado al copiarlo. Usa el enlace completo del "
                     "último correo que te mandamos, o escríbenos y te damos de baja a mano.")
_BAJA_NO_SE_PUDO = ("Ahorita no pudimos darte de baja",
                    "Intenta de nuevo en unos minutos. Si sigue fallando, escríbenos y "
                    "te damos de baja a mano.")


def _pagina_baja(nombre: str, *, status: int = 200, textos: tuple[str, str] | None = None):
    extra = {"baja_titulo": textos[0], "baja_texto": textos[1]} if textos else {}
    cuerpo = aviso.renderizar_con(nombre, extra)
    return HTMLResponse(cuerpo, status_code=status,
                        headers={**_CABECERAS_PUBLICAS, **_NO_INDEXAR})


def _contacto_de_baja(token: str) -> dict | None:
    """El contacto que firma el token; None si el token no sirve. Revienta con
    novedades.SinSal si falta la sal (es 503, no «enlace malo»)."""
    from pipeline import novedades
    contacto_id = novedades.verificar(token)
    if contacto_id is None:
        return None
    with db.camino_publico():
        return db.automatiza_contacto(contacto_id)


@app.get("/automatiza/baja/{token}", include_in_schema=False)
def _baja_pregunta(token: str):
    _sin_automatiza_es_404()
    from pipeline import novedades
    try:
        contacto = _contacto_de_baja(token)
    except novedades.SinSal:
        logging.getLogger("novedades").error("baja: falta la sal, no se puede verificar")
        return _pagina_baja("baja-hecha.html", status=503, textos=_BAJA_NO_SE_PUDO)
    except Exception:  # noqa: BLE001 — la base: se dice, no se cae en 500
        logging.getLogger("novedades").exception("baja: no se pudo leer el contacto")
        return _pagina_baja("baja-hecha.html", status=503, textos=_BAJA_NO_SE_PUDO)
    if contacto is None:
        return _pagina_baja("baja-hecha.html", status=404, textos=_BAJA_ENLACE_MALO)
    return _pagina_baja("baja.html")


@app.post("/automatiza/baja/{token}", include_in_schema=False)
def _baja_hecha(token: str):
    _sin_automatiza_es_404()
    from pipeline import novedades
    try:
        contacto = _contacto_de_baja(token)
        if contacto is None:
            return _pagina_baja("baja-hecha.html", status=404, textos=_BAJA_ENLACE_MALO)
        with db.camino_publico():
            db.automatiza_dar_baja(contacto["correo"], origen="enlace",
                                   contacto_id=int(contacto["id"]))
    except Exception:  # noqa: BLE001 — sin sal o sin base: 503, nunca un «listo» falso
        logging.getLogger("novedades").exception("baja: no se pudo anotar")
        return _pagina_baja("baja-hecha.html", status=503, textos=_BAJA_NO_SE_PUDO)
    return _pagina_baja("baja-hecha.html", textos=_BAJA_HECHA)


# Las dos legales contestan también HEAD (así llegaron de main, PR #174): con
# solo GET, un `curl -I` o un verificador de enlaces caía en el montaje de
# abajo y recibía un 404 de una página que sí existe.
# Donde /automatiza no se sirve (hoy producción) salen las de
# server/sin_automatiza/: el texto que producción ya publicaba, sin la
# sección 14 (decisión del dueño, 14-oct-2026; ver server/aviso.py).
def _legal(request: Request, nombre: str):
    directorio = None if freno.publicado() else aviso.SIN_AUTOMATIZA
    return _pagina_publica(request, nombre, directorio=directorio)


@app.api_route("/privacidad", methods=["GET", "HEAD"], include_in_schema=False)
def _privacidad(request: Request):
    return _legal(request, "privacidad.html")


@app.api_route("/terminos", methods=["GET", "HEAD"], include_in_schema=False)
def _terminos(request: Request):
    return _legal(request, "terminos.html")


# Fase 2 · «¿No puedes entrar?» (server/acceso.py): también donde /automatiza no
# se sirve, y por eso lleva su propio acceso.css y no automatiza.css (ahí es 404).
@app.api_route("/acceso", methods=["GET", "HEAD"], include_in_schema=False)
def _acceso(request: Request):
    return _pagina_publica(request, "acceso.html")


# El «Diccionario de la IA» (pedido del dueño, 22-dic-2026): las palabras técnicas de las clases,
# sin sesión. Las palabras salen de la tabla `sistema` del OS, con una copia en el repo por si
# falla (server/diccionario/datos.py). No depende de /automatiza ni de la app vieja. Vive en
# /temario desde el 27-dic-2026 (dueño): el mapa en /temario (?termino=token abre una palabra;
# lo lee static/glosario.js), la lista en /temario/palabras y una página por palabra. Las
# dos últimas las arma server/diccionario.
@app.api_route("/temario", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_mapa(request: Request):
    return _pagina_publica(request, "glosario.html")


@app.api_route("/temario/palabras", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_lista(request: Request):
    return _responder_publica(request, diccionario.lista())


# Lo mismo en texto, para los asistentes de IA (dueño, 27-dic-2026): el índice y todo junto en la
# raíz, donde los buscan, y cada palabra en su dirección con .md. Van antes que
# /temario/{palabra}, que si no se queda con «token.md».
def _para_asistentes(request: Request, cuerpo: str, tipo: str = "text/plain", canonica: str = ""):
    etag = '"' + hashlib.sha256(cuerpo.encode()).hexdigest()[:32] + '"'
    cabeceras = {**_REVALIDA_BORDE, "ETag": etag, "X-Content-Type-Options": "nosniff"}
    if canonica:      # para el buscador, la original es la página
        cabeceras["Link"] = f'<{diccionario.SITIO}{canonica}>; rel="canonical"'
    if not _se_indexa(request):
        cabeceras.update(_NO_INDEXAR)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=cabeceras)
    return Response(cuerpo, media_type=tipo, headers=cabeceras)


@app.api_route("/llms.txt", methods=["GET", "HEAD"], include_in_schema=False)
def _llms(request: Request):
    return _para_asistentes(request, diccionario.llms())


@app.api_route("/llms-full.txt", methods=["GET", "HEAD"], include_in_schema=False)
def _llms_completo(request: Request):
    return _para_asistentes(request, diccionario.llms_completo())


@app.api_route("/temario/{palabra}.md", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_texto(request: Request, palabra: str):
    cuerpo = diccionario.llms() if palabra == "palabras" else diccionario.texto(palabra)
    if cuerpo is None:
        return _responder_publica(request, diccionario.no_esta(), indexable=False, status=404)
    return _para_asistentes(request, cuerpo, "text/markdown", f"{diccionario.RUTA}/{palabra}")


@app.api_route("/temario/{palabra}", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_palabra(request: Request, palabra: str):
    cuerpo = diccionario.pagina(palabra)
    if cuerpo is None:
        return _responder_publica(request, diccionario.no_esta(), indexable=False, status=404)
    return _responder_publica(request, cuerpo)


# COI para cualquiera (dueño, 31-dic-2026): 3 al día sin cuenta, sin límite con cuenta. Quien trae
# sesión puede tener que renovarla, y eso es una petición a Cognito: solo esta página la permite.
@app.api_route("/coi", methods=["GET", "HEAD"], include_in_schema=False)
def _coi_publico(request: Request):
    resp = _pagina_publica(request, "coi-publica.html")
    if dominio := os.getenv("COGNITO_DOMINIO"):
        resp.headers["Content-Security-Policy"] = _CSP_PUBLICA.replace(
            "connect-src 'self'", f"connect-src 'self' https://{dominio}")
    return resp


@app.api_route("/coi/", methods=["GET", "HEAD"], include_in_schema=False)
def _coi_publico_barra(request: Request):
    return RedirectResponse(_con_query("/coi", request), status_code=301, headers=_NO_GUARDAR)


# Las direcciones de antes (/glosario salió en producción el 24-dic-2026) y las que traen barra
# al final. 301 y no 302, como en las demás, para que el buscador pase a la dirección nueva lo
# que ya sabía de la vieja. El no-store evita que un navegador se lo guarde para siempre.
@app.api_route("/temario/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/glosario", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/glosario/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/glosario.html", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_otras(request: Request):
    return RedirectResponse(_con_query(diccionario.RUTA, request), status_code=301, headers=_NO_GUARDAR)


@app.api_route("/temario/{palabra}/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/glosario/{palabra}", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/glosario/{palabra}/", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_palabra_otras(request: Request, palabra: str):
    if palabra != "palabras" and not diccionario.existe(palabra):
        return _responder_publica(request, diccionario.no_esta(), indexable=False, status=404)
    return RedirectResponse(f"{diccionario.RUTA}/{palabra}", status_code=301, headers=_NO_GUARDAR)


# Las palabras para el mapa. Salen de la tabla (server/diccionario/datos.py), con las mismas
# reglas de caché que el resto del JS. X-Diccionario dice si salieron de la tabla o de la copia.
@app.api_route("/glosario-datos.js", methods=["GET", "HEAD"], include_in_schema=False)
def _diccionario_datos(request: Request):
    cuerpo, origen = diccionario.js()
    etag = '"' + hashlib.sha256(cuerpo.encode()).hexdigest()[:32] + '"'
    cabeceras = {**_REVALIDA_BORDE, "ETag": etag, "X-Diccionario": origen}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=cabeceras)
    return Response(cuerpo, media_type="text/javascript", headers=cabeceras)


@app.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
def _sitemap(request: Request):
    return Response(diccionario.sitemap(), media_type="application/xml",
                    headers={**_REVALIDA_BORDE, **({} if _se_indexa(request) else _NO_INDEXAR)})


# El montaje «/» de abajo sirve cualquier archivo de static/, y estas tres son
# PLANTILLAS: servidas por ahí saldrían con los {{huecos}} a la vista y sin su
# CSP. Se desvían a su ruta limpia. 302, igual que arriba.
@app.get("/automatiza.html", include_in_schema=False)
@app.get("/privacidad.html", include_in_schema=False)
@app.get("/terminos.html", include_in_schema=False)
@app.get("/baja.html", include_in_schema=False)
@app.get("/baja-hecha.html", include_in_schema=False)
def _plantilla_cruda(request: Request):
    destino = PLANTILLAS[request.url.path.lstrip("/")]
    if destino == "/automatiza":
        _sin_automatiza_es_404()   # no redirigir a una ruta que ahí no existe
    return RedirectResponse(_con_query(destino, request), status_code=302)


# UI·6 · la UI nueva (web/dist), si está compilada. Antes que «/»: ese montaje
# se queda con todo lo que venga detrás.
# UI·7 · y las URLs viejas de las pantallas que se migran: server/migracion.py
# decide si sirven la vieja o redirigen a la nueva.
migracion.montar(app, web.montar(app), ROOT / "static")

app.mount("/", _StaticCacheado(directory=ROOT / "static", html=True), name="static")
