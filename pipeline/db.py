"""C2 — estado en Postgres (Aurora Serverless v2 vía Data API, sin driver ni VPC).

Selección de backend por env `STATE_BACKEND`: "json" (default — dev local sigue
igual que siempre) | "postgres" (el servicio en AWS). Los modelos Pydantic viajan
enteros como JSONB en la columna `doc`; las columnas materializadas (estado,
brief, creado) existen solo para listar/ordenar sin deserializar todo.

La Lambda vive FUERA de la VPC a propósito (HANDOFF §3): habla con Aurora por el
endpoint HTTPS de rds-data, así que no hay NAT Gateway ni driver de Postgres.
boto3 se importa perezoso: en local con backend json este módulo no lo necesita.

`user_id` va en TODA fila desde el primer esquema (regla del plan). Hasta que se
exija el login de Cognito (deuda C1) todo corre como DEFAULT_USER_ID.
"""
from __future__ import annotations

import functools
import hashlib
import importlib
import json
import logging
import os
import time
from contextvars import ContextVar
from functools import lru_cache

# ---------------------------------------------------------------------------
# selección de backend / identidad

def backend() -> str:
    return os.getenv("STATE_BACKEND", "json")


# Migración a DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md, M2). Lo que el OS conserva
# —invitador, COI, biblioteca y clases— puede vivir en DynamoDB mientras la app de
# edición sigue en Aurora: `OS_BACKEND=dynamo` mueve SOLO esas funciones (las que
# llevan `@_os`). Sin la variable, siguen a STATE_BACKEND como siempre. Así el cambio
# de dev y el de prod (M4, M5) no tocan la app de edición, y apagar Aurora (M6) es
# un paso aparte.

def os_backend() -> str:
    """Dónde vive el estado del OS: «dynamo», o lo mismo que STATE_BACKEND."""
    return os.getenv("OS_BACKEND") or backend()


def os_en_nube() -> bool:
    """¿El estado del OS vive en un servicio (Aurora o DynamoDB) y no en JSON local?
    Es la pregunta que antes era `backend() == "postgres"` en COI, la biblioteca,
    las clases y el invitador."""
    return os_backend() in ("postgres", "dynamo")


# nombre de la función → sección de pipeline/dynamo/ que la atiende con OS_BACKEND=dynamo
_OS_FUNCIONES: dict[str, str] = {}


def _os(seccion: str):
    """Marca una función del OS: con OS_BACKEND=dynamo la atiende la función del MISMO
    nombre en `pipeline/dynamo/<seccion>.py` (misma firma; lo fija
    tests/test_dynamo_paridad.py). Se decide en cada llamada, no al importar."""
    def decorar(fn):
        _OS_FUNCIONES[fn.__name__] = seccion

        @functools.wraps(fn)
        def envoltura(*args, **kwargs):
            if os.getenv("OS_BACKEND") == "dynamo":
                modulo = importlib.import_module(f"pipeline.dynamo.{seccion}")
                return getattr(modulo, fn.__name__)(*args, **kwargs)
            return fn(*args, **kwargs)
        return envoltura
    return decorar


# M2 — identidad por-request: el middleware de auth fija aquí el sub del token
# de Cognito; los workers siguen fijando DEFAULT_USER_ID (un proceso = un
# usuario). Sin login exigido todo cae al piloto, como siempre.
_usuario_request: ContextVar[str | None] = ContextVar("usuario_request", default=None)


# RAG·1 — candado de identidad del camino público (/automatiza). Un visitante
# anónimo NO es «nadie»: sin este candado caería en el default de abajo, es
# decir, en el piloto (su S3, su saldo, su reserva de nombres del editor, que
# no se suelta nunca). Por eso el camino público no llama usuario_actual() con
# cuidado: la llamada revienta. Lo marcan el middleware (prefijos públicos de
# server/auth.py) y el worker público con camino_publico().
# Ojo, RAG·31: el 25-oct la ventana pasa a «con cuenta y cobrando» y este
# candado es justo lo que se revierte. Está escrito para quitarse en un solo
# lugar, no esparcido por los endpoints.
_camino_publico: ContextVar[bool] = ContextVar("camino_publico", default=False)


class IdentidadEnCaminoPublico(RuntimeError):
    """usuario_actual() se llamó desde el camino público: es un bug, no un 401."""


def en_camino_publico() -> bool:
    return _camino_publico.get()


class camino_publico:
    """Marca el contexto actual como público mientras dure el bloque:
    `with db.camino_publico(): ...` (middleware y worker público)."""

    def __enter__(self):
        self._marca = _camino_publico.set(True)
        return self

    def __exit__(self, *exc):
        _camino_publico.reset(self._marca)
        return False


def usuario_actual() -> str:
    if _camino_publico.get():
        raise IdentidadEnCaminoPublico(
            "usuario_actual() en el camino público: un anónimo caería en "
            "el piloto. Usa el id de la corrida, no un usuario.")
    return _usuario_request.get() or os.getenv("DEFAULT_USER_ID", "piloto")


def fijar_usuario(user_id: str | None):
    """Fija la identidad del request actual; devuelve el token para reset."""
    return _usuario_request.set(user_id)


# ---------------------------------------------------------------------------
# cliente Data API

@lru_cache(maxsize=1)
def _cliente():
    import boto3  # perezoso: solo existe en la imagen/entorno AWS
    return boto3.client("rds-data")


def _cfg() -> dict:
    return {
        "resourceArn": os.environ["DB_CLUSTER_ARN"],
        "secretArn": os.environ["DB_SECRET_ARN"],
        "database": os.getenv("DB_NAME", "media"),
    }


def _param(nombre: str, valor) -> dict:
    if valor is None:
        return {"name": nombre, "value": {"isNull": True}}
    if isinstance(valor, bool):
        return {"name": nombre, "value": {"booleanValue": valor}}
    if isinstance(valor, int):
        return {"name": nombre, "value": {"longValue": valor}}
    if isinstance(valor, float):
        return {"name": nombre, "value": {"doubleValue": valor}}
    if isinstance(valor, (dict, list)):
        valor = json.dumps(valor, ensure_ascii=False)
    return {"name": nombre, "value": {"stringValue": str(valor)}}


# Tras una auto-pausa la primera llamada despierta el clúster. Producción ya no
# se pausa (suelo de 0.5 ACU desde el 21-sep, infra/stacks/db.py), pero un
# clúster con mínimo 0 —el de dev irá así— sí, y entonces
# rds-data responde DatabaseResumingException o DatabaseUnavailableException
# (esta última con el mensaje VACÍO — filtrar por el nombre de la clase)
# durante ~15 s. Reintentamos dentro del presupuesto del timeout de la
# Lambda (29 s).
_ESPERA_RESUME_S = 24
_DESPERTANDO = ("resum", "unavailable")


class DespertandoError(RuntimeError):
    """La base sigue despertando tras agotar la espera del request. El API la
    convierte en 503 con Retry-After (el frontend reintenta solo); jamás debe
    salir como 500 a la pantalla del usuario."""


def ejecutar(sql: str, params: dict | None = None) -> list[dict]:
    """Corre UNA sentencia (el Data API no acepta varias por llamada) y devuelve
    las filas como lista de dicts. Valores jsonb: selecciónalos como ::text."""
    kwargs = dict(_cfg(), sql=sql, formatRecordsAs="JSON")
    if params:
        kwargs["parameters"] = [_param(k, v) for k, v in params.items()]
    limite = time.monotonic() + _ESPERA_RESUME_S
    while True:
        try:
            r = _cliente().execute_statement(**kwargs)
            break
        except Exception as e:  # noqa: BLE001 — filtramos por mensaje abajo
            texto = f"{type(e).__name__} {e}".lower()
            if not any(m in texto for m in _DESPERTANDO):
                raise
            if time.monotonic() > limite:
                # el despertar puede tardar más que el presupuesto del request
                # (API Gateway corta a los 29 s): señal tipada para el 503
                raise DespertandoError("la base de datos sigue despertando") from e
            time.sleep(2)
    return json.loads(r.get("formattedRecords") or "[]")


# ---------------------------------------------------------------------------
# esquema (idempotente — cada CREATE lleva IF NOT EXISTS)

ESQUEMA: list[str] = [
    # identidad: id = sub de Cognito cuando el login se exija; hoy, el piloto
    """CREATE TABLE IF NOT EXISTS usuarios (
        id     text PRIMARY KEY,
        email  text,
        creado timestamptz NOT NULL DEFAULT now()
    )""",
    # proyectos del generador (rama crear): doc = Proyecto pydantic completo
    """CREATE TABLE IF NOT EXISTS proyectos_gen (
        user_id     text NOT NULL REFERENCES usuarios(id),
        id          text NOT NULL,
        creado      timestamptz NOT NULL,
        estado      text NOT NULL,
        brief       text NOT NULL,
        doc         jsonb NOT NULL,
        actualizado timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, id)
    )""",
    # proyectos del editor (rama e1, videos/video-N) — se cablea en C3 con S3
    """CREATE TABLE IF NOT EXISTS proyectos_editor (
        user_id text NOT NULL REFERENCES usuarios(id),
        nombre  text NOT NULL,
        creado  timestamptz NOT NULL DEFAULT now(),
        doc     jsonb NOT NULL DEFAULT '{}'::jsonb,
        PRIMARY KEY (user_id, nombre)
    )""",
    # versiones de clips generados — regla dura: NUNCA se borran (el undo cuesta $)
    """CREATE TABLE IF NOT EXISTS clip_versiones (
        user_id     text NOT NULL,
        proyecto_id text NOT NULL,
        escena_id   text NOT NULL,
        version     int  NOT NULL,
        media_key   text,
        meta        jsonb NOT NULL DEFAULT '{}'::jsonb,
        creado      timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, proyecto_id, escena_id, version)
    )""",
    # libro de costes — base de la facturación por usuario (C5/C6)
    """CREATE TABLE IF NOT EXISTS costes (
        id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id     text NOT NULL,
        proyecto_id text,
        concepto    text NOT NULL,
        proveedor   text,
        costo_usd   numeric(10, 4) NOT NULL,
        traza       text,
        creado      timestamptz NOT NULL DEFAULT now()
    )""",
    # C5 — monedero: saldo materializado + libro mayor de movimientos.
    # El gate duro es el UPDATE condicionado de cobrar_creditos (atómico).
    """CREATE TABLE IF NOT EXISTS monedero (
        user_id     text PRIMARY KEY REFERENCES usuarios(id),
        saldo       int  NOT NULL DEFAULT 0 CHECK (saldo >= 0),
        actualizado timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS monedero_movimientos (
        id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id    text NOT NULL,
        creditos   int  NOT NULL,
        tipo       text NOT NULL,
        referencia text,
        creado     timestamptz NOT NULL DEFAULT now()
    )""",
    # M4 — idempotencia de compras: Stripe reintenta webhooks, así que una
    # misma referencia de compra solo puede entrar UNA vez al libro mayor.
    """CREATE UNIQUE INDEX IF NOT EXISTS monedero_mov_compra_ref
       ON monedero_movimientos (referencia) WHERE tipo = 'compra'""",
    # M7 — cuts.json versionado por proyecto del editor. Las versiones jamás se
    # borran (misma regla que clip_versiones); el PRIMARY KEY es el candado de
    # concurrencia: dos saves sobre la misma base chocan y el segundo recibe 409.
    """CREATE TABLE IF NOT EXISTS cortes_versiones (
        user_id  text NOT NULL,
        proyecto text NOT NULL,
        version  int  NOT NULL,
        doc      jsonb NOT NULL,
        creado   timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, proyecto, version)
    )""",
    # M12 — tope de proyectos ACTIVOS por usuario (los archivados no cuentan).
    # NULL = ilimitado (plan anual). Es columna, no constante: la palanca de
    # slots por plan queda abierta sin migrar de nuevo.
    "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS slots int DEFAULT 6",
    # Los proyectos del editor viven en S3 bajo videos/<nombre>/, SIN el
    # usuario: el nombre tiene que ser único entre todas las cuentas. El
    # PRIMARY KEY es el candado (dos reservas simultáneas: gana una sola).
    # Aparte de proyectos_editor para que pedir la subida reserve el nombre
    # sin crear un proyecto vacío en la lista del usuario.
    """CREATE TABLE IF NOT EXISTS nombres_editor (
        nombre  text PRIMARY KEY,
        user_id text NOT NULL,
        creado  timestamptz NOT NULL DEFAULT now()
    )""",
    # M23 · D (MIX) — publicidad automática: una imagen al día en una sola
    # cuenta, sin que el dueño del negocio la revise. La imagen que sube es la
    # BASE de todas (decisión del dueño, 18-sep): cada día Grok parte de ella,
    # así que siempre sale su producto y no una foto genérica inventada.
    #
    # UNA campaña viva por usuario, y eso lo impone el índice parcial de abajo
    # y no el código: un endpoint se puede saltar, un índice no. Es parcial
    # para que las campañas terminadas se conserven — las versiones de este
    # repo no se borran nunca, y aquí además son el recibo de lo que se cobró.
    """CREATE TABLE IF NOT EXISTS mix_campanas (
        user_id            text NOT NULL REFERENCES usuarios(id),
        id                 text NOT NULL,
        motivo             text NOT NULL,
        tono               text NOT NULL DEFAULT 'vender',
        imagen_key         text NOT NULL,
        canal_id           text NOT NULL,
        canal_red          text NOT NULL,
        canal_nombre       text,
        hora               text NOT NULL,
        zona               text NOT NULL,
        empieza            date NOT NULL,
        termina            date NOT NULL,
        estado             text NOT NULL DEFAULT 'borrador',
        nota               text,
        creditos_cobrados  int  NOT NULL DEFAULT 0,
        creditos_devueltos int  NOT NULL DEFAULT 0,
        creado             timestamptz NOT NULL DEFAULT now(),
        actualizado        timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, id)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS mix_campana_viva
       ON mix_campanas (user_id)
       WHERE estado IN ('borrador', 'activa', 'pausada')""",
    # por si la tabla ya existe en alguna base: el CREATE de arriba no la toca
    "ALTER TABLE mix_campanas ADD COLUMN IF NOT EXISTS nota text",
    # Una fila por DÍA de campaña, y el PRIMARY KEY es el candado que la hace
    # posible: el reloj mira cada hora, así que sin él una campaña publicaría
    # veinticuatro veces al día. El día se RECLAMA con un INSERT ... ON
    # CONFLICT DO NOTHING RETURNING: gana exactamente uno, igual que
    # nombres_editor reserva un nombre. Aquí también es dinero — cada fila son
    # 5 créditos ya cobrados por adelantado.
    """CREATE TABLE IF NOT EXISTS mix_corridas (
        user_id     text NOT NULL,
        campana_id  text NOT NULL,
        dia         date NOT NULL,
        estado      text NOT NULL DEFAULT 'corriendo',
        tema        text,
        texto       text,
        media_key   text,
        post_id     text,
        error       text,
        creado      timestamptz NOT NULL DEFAULT now(),
        actualizado timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, campana_id, dia)
    )""",
    # RAG·3 — /automatiza, la ventana pública del 10 al 25-oct. Lo IRREVERSIBLE
    # del proyecto: su razón de ser es saber qué automatizaciones pide la gente,
    # y un campo que no se guardó esos quince días ya no existe. Por eso se
    # guarda de más.
    #
    # SIN user_id y sin FK a usuarios: el visitante es anónimo (RAG·1). La
    # llave es un índice autoincremental; hacia afuera (la liga /c/<id> y el
    # sondeo) viaja `publico_id`, aleatorio, para que nadie recorra las
    # corridas de los demás sumando 1. Estilo `costes`: el texto crudo tal
    # cual, jsonb con la salida completa y columnas sueltas solo para listar
    # y agrupar.
    """CREATE TABLE IF NOT EXISTS automatiza_corridas (
        id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        publico_id      text NOT NULL UNIQUE,
        texto           text NOT NULL,
        idioma          text,
        estado          text NOT NULL DEFAULT 'recibida',
        motivo          text,
        en_fila_desde   timestamptz,
        empezo          timestamptz,
        termino         timestamptz,
        cache_acerto    boolean,
        validador_ok    boolean,
        validador_motivo text,
        reintentos      int NOT NULL DEFAULT 0,
        nodos           text[],
        resultado       jsonb,
        resultado_key   text,
        guia_key        text,
        modelo          text,
        costo_usd       numeric(10, 4),
        traza           text,
        correo_enviado  timestamptz,
        envio_id        text,
        envio_error     text,
        descargo_json   timestamptz,
        descargo_guia   timestamptz,
        descargas       int NOT NULL DEFAULT 0,
        reportado       timestamptz,
        reporte         text,
        ip_hash         text,
        referrer        text,
        utm_source      text,
        utm_medium      text,
        utm_campaign    text,
        utm_content     text,
        creado          timestamptz NOT NULL DEFAULT now(),
        actualizado     timestamptz NOT NULL DEFAULT now()
    )""",
    # la fila (RAG·12, «vas en el lugar N») y el tope diario (RAG·5) cuentan por aquí
    """CREATE INDEX IF NOT EXISTS automatiza_corridas_fila
       ON automatiza_corridas (en_fila_desde) WHERE estado = 'en_fila'""",
    """CREATE INDEX IF NOT EXISTS automatiza_corridas_creado
       ON automatiza_corridas (creado)""",
    # El correo va APARTE de la corrida: es dato personal con su propio plazo
    # de borrado (RAG·0) y su propia lista de opt-in (RAG·35), y así se borra
    # sin tocar lo que se pidió. Solo se AGREGAN filas, nunca se editan: cada
    # vez que alguien deja o cambia su correo queda qué casilla vio, con qué
    # texto y con qué versión del aviso de privacidad. Esa es la prueba del
    # consentimiento. Vale la última fila de cada corrida.
    """CREATE TABLE IF NOT EXISTS automatiza_contactos (
        id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        corrida_id        bigint NOT NULL REFERENCES automatiza_corridas(id),
        correo            text NOT NULL,
        origen            text NOT NULL,
        recontacto        boolean NOT NULL DEFAULT false,
        recontacto_texto  text,
        aviso_version     text,
        creado            timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE INDEX IF NOT EXISTS automatiza_contactos_corrida
       ON automatiza_contactos (corrida_id, id)""",
    # RAG·5 — el interruptor y el tope diario de /automatiza. Es una FILA y no
    # una variable de entorno a propósito: apagar en una emergencia (o cerrar
    # el 25-oct) no puede exigir un deploy del API, que redespliega todo.
    # Solo se agregan filas, igual que los contactos: vale la última, y las
    # anteriores dicen quién apagó, cuándo y por qué. Sin ninguna fila la
    # sección está APAGADA: se enciende a propósito, nunca por omisión.
    """CREATE TABLE IF NOT EXISTS automatiza_interruptor (
        id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        encendido     boolean NOT NULL,
        tope_corridas int,
        tope_usd      numeric(10, 2),
        nota          text,
        creado        timestamptz NOT NULL DEFAULT now()
    )""",
    # RAG·6 — tope por IP (hasheada). Columna aparte y no en el CREATE: la
    # tabla ya existe en dev. NULL = el provisional de pipeline/publico.py.
    "ALTER TABLE automatiza_interruptor ADD COLUMN IF NOT EXISTS tope_por_ip int",
    """CREATE INDEX IF NOT EXISTS automatiza_corridas_ip
       ON automatiza_corridas (ip_hash, creado)""",
    # RAG·11 — en qué paso del armado va (entender → buscar → armar →
    # revisar), para que la espera avance a la vista. Columna aparte y no en
    # el CREATE: la tabla ya existe en dev. Sin CHECK a propósito: es
    # cosmético, la lista blanca vive en automatiza_paso() y un paso nuevo no
    # debe exigir otra migración.
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS paso text",
    # RAG·12 — cuántas veces se dejó o cambió el correo de la corrida. Es el
    # tope de POST …/correo y vive en la corrida y no en un count(*) de
    # automatiza_contactos: contar y luego insertar son dos sentencias, y con
    # peticiones simultáneas todas leen la misma cuenta y todas pasan. Sumar
    # aquí toma el candado de la fila (ver automatiza_guardar_correo).
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS correos int NOT NULL DEFAULT 0",
    # RAG·13 — qué versión del aviso de privacidad aceptó en el pop-up antes
    # de mandar la descripción (la de cada correo vive en automatiza_contactos).
    # Columna aparte y no en el CREATE: la tabla ya existe en dev. Si el API
    # nuevo llega antes que db_migrate, automatiza_crear guarda sin ella.
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS aviso_version text",
    # RAG·20 — con qué se buscó, y lo que necesita el caché de RAG·32 para
    # reciclar corridas pasadas sin volver a pagar embeddings. Columnas aparte
    # y no en el CREATE: la tabla ya existe en dev.
    #   peticion_vector   el embedding de la PETICIÓN ORIGINAL (task_type de
    #                     consulta), sea cual sea el camino: así las corridas
    #                     se comparan entre sí. Es derivado del texto: se borra
    #                     con él, al mismo plazo (RAG·0).
    #   peticion_modelo   «gemini-embedding-001/1024»: un vector de otro modelo
    #                     o dimensión no se puede comparar con estos.
    #   catalogo_version  «n8n 2.41.4 · prototipo»: si cambia, lo que está en
    #                     caché ya no vale.
    #   busqueda_camino   directo · reescrita (RAG·20); para medir cuál gana.
    #   busqueda          el detalle: consulta usada, nodos sugeridos y, si
    #                     la reescritura falló, por qué se cayó a directo.
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS peticion_vector real[]",
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS peticion_modelo text",
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS catalogo_version text",
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS busqueda_camino text",
    "ALTER TABLE automatiza_corridas ADD COLUMN IF NOT EXISTS busqueda jsonb",
    # RAG·35 — la lista de novedades. Entra solo quien marcó la casilla aparte
    # (automatiza_contactos.recontacto); de aquí salen las bajas y lo ya
    # mandado. Las dos solo AGREGAN filas: una baja no se borra ni se
    # «deshace», es la prueba de que se respetó.
    #   automatiza_bajas   el correo NORMALIZADO (minúsculas y sin espacios en
    #                      las orillas), de dónde vino (el enlace del correo,
    #                      el botón de un clic del cliente de correo, una
    #                      petición a mano, un rebote o una queja de SES) y,
    #                      si vino del enlace, de qué contacto.
    #   automatiza_envios  una fila por campaña y correo: volver a correr la
    #                      misma campaña no le manda dos veces a nadie.
    """CREATE TABLE IF NOT EXISTS automatiza_bajas (
        id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        correo       text NOT NULL,
        origen       text NOT NULL,
        contacto_id  bigint,
        nota         text,
        creado       timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE INDEX IF NOT EXISTS automatiza_bajas_correo
       ON automatiza_bajas (correo)""",
    """CREATE TABLE IF NOT EXISTS automatiza_envios (
        campana      text NOT NULL,
        correo       text NOT NULL,
        contacto_id  bigint,
        mensaje_id   text,
        creado       timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (campana, correo)
    )""",
    # E2 — «una sola tarea de edición a la vez por persona», y eso lo impone el
    # índice parcial de abajo y no el código: dos pestañas pueden mandar su
    # «Iniciar» al mismo tiempo, las dos leen «nada corriendo» y las dos
    # cobrarían. Es parcial para que las copias terminadas (listo o error) se
    # conserven sin estorbar: solo cuenta la que está corriendo. `editar.copia`
    # lo escribe únicamente el API de E2 (server/edicion_api.py), así que las
    # corridas viejas de /api/editar/<p>/sugerir quedan fuera. Sin este índice
    # el API funciona igual con la lectura de `ediciones_corriendo`; solo queda
    # una ventana de carrera de unos 100 ms entre dos pestañas, y nunca se
    # pierde dinero (cada cobro tiene su copia y su devolución).
    """CREATE UNIQUE INDEX IF NOT EXISTS proyectos_editor_copia_en_curso
       ON proyectos_editor (user_id)
       WHERE doc #>> '{editar,estado}' = 'corriendo' AND doc #>> '{editar,copia}' = 'true'""",
    # Ajustes 3 — COI y la Biblioteca de prompts (server/coi_api.py, server/biblioteca_api.py).
    #
    #   coi_estado         UNA fila por persona: los usos que lleva en el día de MÉXICO (`dia`), los
    #                      intentos que NO contaron ese mismo día (`fallos`: el modelo falló, se pasó
    #                      del plazo, la respuesta vino cortada o la moderación rechazó; tienen tope
    #                      propio porque cada uno costó una llamada), y
    #                      el candado de «una sola respuesta en curso» (`en_curso_hasta` caduca solo,
    #                      por si la Lambda muere; `candado` es la contraseña de quien lo tomó, para
    #                      que otro no lo suelte ni lo cuente por él). El día se calcula SIEMPRE en la
    #                      base (una sola fuente de tiempo). NO guarda texto: ni lo que la persona
    #                      escribe ni lo que responde el modelo.
    #   biblioteca_mios    los prompts que la persona guardó desde COI. Privados: toda consulta lleva
    #                      `usuario`. `clave` (opcional) hace idempotente el guardado: el índice único
    #                      parcial cierra el doble clic aunque lleguen dos peticiones a la vez.
    #   biblioteca_fijados el top 3 que quiere recordar, EN ORDEN (la lista de ids es el orden).
    #
    # Tablas nuevas: `tools/db_migrate.py` en CADA entorno antes de desplegar (docs/OPERACION.md).
    """CREATE TABLE IF NOT EXISTS coi_estado (
        usuario         text PRIMARY KEY,
        dia             date,
        usos            int NOT NULL DEFAULT 0,
        fallos          int NOT NULL DEFAULT 0,
        en_curso_hasta  timestamptz,
        candado         text
    )""",
    # entornos donde la tabla ya existía sin la columna (IF EXISTS: nunca falla por una tabla ausente)
    "ALTER TABLE IF EXISTS coi_estado ADD COLUMN IF NOT EXISTS fallos int NOT NULL DEFAULT 0",
    """CREATE TABLE IF NOT EXISTS biblioteca_mios (
        usuario    text NOT NULL,
        id         text NOT NULL,
        clave      text,
        titulo     text NOT NULL,
        para_que   text NOT NULL DEFAULT '',
        prompt     text NOT NULL,
        categoria  text NOT NULL,
        etiquetas  jsonb NOT NULL DEFAULT '[]',
        origen     text NOT NULL DEFAULT 'coi',
        creado     timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (usuario, id)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS biblioteca_mios_clave
       ON biblioteca_mios (usuario, clave) WHERE clave IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS biblioteca_fijados (
        usuario      text PRIMARY KEY,
        ids          jsonb NOT NULL DEFAULT '[]',
        actualizado  timestamptz NOT NULL DEFAULT now()
    )""",
    # Fase 2 — el invitador (worker/invitador.py, tools/invitaciones.py).
    #
    #   invitaciones_miembros     el export de Skool, una fila por correo. Cada carga
    #                             le pone el MISMO `visto_en` a todas sus filas, así
    #                             que «el export vigente» son las filas con el
    #                             max(visto_en): quien no venía en el último ya no
    #                             está (baja) y no se le escribe. `estado` lo pone la
    #                             carga ('revisar' si parece un dedazo o la misma
    #                             persona con otro correo) y lo cambia el dueño; una
    #                             carga nueva NO lo pisa. `categoria` (anual, mensual,
    #                             fai) es el orden de prioridad, que el plan solo no da.
    #   invitaciones_envios       una fila por correo mandado o intentado. paso 0 =
    #                             invitación, 1..3 = recordatorios. `origen`: el bot,
    #                             el dueño a mano (tools/usuarios.py), el historial
    #                             de antes del bot o la página /acceso, que lo pide la
    #                             propia persona (su `paso` es el más alto que ya
    #                             tenía: no avanza la serie, pero cuenta como último
    #                             contacto y en el cupo). Solo se AGREGAN filas (se
    #                             cambia 'enviando' → 'enviado'/'fallo:<código>').
    #   invitaciones_interruptor  apagado / ensayo / activo, el tope del día y cada
    #                             cuántos días corre el bot. Mismo patrón que
    #                             automatiza_interruptor: vale la última fila y sin
    #                             filas está APAGADO.
    #   invitaciones_cargas       una fila por carga del export que TERMINÓ. La carga
    #                             va en lotes sin transacción; si un lote truena, las
    #                             filas que alcanzaron a entrar ya traen el visto_en
    #                             nuevo. «Vigente» es lo visto desde la última carga
    #                             COMPLETA, así que una carga a medias no deja un
    #                             export recortado (ni declara baja a medio Skool).
    #   invitaciones_solicitudes  el límite por IP de la página /acceso: una fila por
    #                             solicitud, con el HASH de la IP (la IP nunca). Lo de
    #                             antes del corte de las 09:00 UTC lo borra la siguiente
    #                             solicitud o la corrida diaria del invitador, lo que
    #                             llegue primero (en dev no hay corrida programada).
    #
    # El índice único parcial es lo que impide mandar dos veces el mismo paso a la
    # misma persona: el bot reclama el paso con un INSERT ... ON CONFLICT DO NOTHING
    # ANTES de llamar a Cognito, y si no gana, no manda. Solo cubre al bot: lo manual,
    # el historial y la página pueden repetir paso (el dueño reenvió dos veces), y un
    # 'ensayo' o un 'fallo' no bloquean nada. La página tiene el suyo, por correo y día
    # UTC: dos clics a la vez no se ven entre sí en READ COMMITTED, y sin índice las dos
    # mandarían clave (la segunda invalida la primera). Nunca frena a alguien legítimo:
    # la regla de 24 horas ya no deja pedir dos veces el mismo día.
    #
    # Tablas nuevas: `tools/db_migrate.py` en CADA entorno antes de desplegar.
    """CREATE TABLE IF NOT EXISTS invitaciones_miembros (
        correo     text PRIMARY KEY,
        nombre     text,
        plan       text,
        categoria  text,
        precio     text,
        ingreso    timestamptz,
        estado     text NOT NULL DEFAULT 'ok' CHECK (estado IN ('ok', 'revisar', 'excluido')),
        visto_en   timestamptz NOT NULL,
        creado     timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE INDEX IF NOT EXISTS invitaciones_miembros_visto
       ON invitaciones_miembros (visto_en)""",
    """CREATE TABLE IF NOT EXISTS invitaciones_envios (
        id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        correo     text NOT NULL,
        paso       smallint NOT NULL CHECK (paso BETWEEN 0 AND 3),
        origen     text NOT NULL CHECK (origen IN ('bot', 'manual', 'historial', 'pagina')),
        resultado  text NOT NULL,
        detalle    text,
        creado     timestamptz NOT NULL DEFAULT now()
    )""",
    # Por si la tabla ya existía con el CHECK de tres orígenes: CREATE IF NOT EXISTS
    # no lo toca, y sin 'pagina' cada solicitud de /acceso reventaría al anotarse.
    "ALTER TABLE invitaciones_envios DROP CONSTRAINT IF EXISTS invitaciones_envios_origen_check",
    """ALTER TABLE invitaciones_envios ADD CONSTRAINT invitaciones_envios_origen_check
       CHECK (origen IN ('bot', 'manual', 'historial', 'pagina'))""",
    """CREATE UNIQUE INDEX IF NOT EXISTS invitaciones_envios_bot_paso
       ON invitaciones_envios (correo, paso)
       WHERE origen = 'bot' AND resultado IN ('enviando', 'enviado')""",
    """CREATE UNIQUE INDEX IF NOT EXISTS invitaciones_envios_pagina_dia
       ON invitaciones_envios (correo, (CAST(creado AT TIME ZONE 'UTC' AS date)))
       WHERE origen = 'pagina' AND resultado IN ('enviando', 'enviado')""",
    """CREATE INDEX IF NOT EXISTS invitaciones_envios_correo
       ON invitaciones_envios (correo, paso)""",
    # gastado de hoy y último contacto: la página los pregunta en cada solicitud
    """CREATE INDEX IF NOT EXISTS invitaciones_envios_creado
       ON invitaciones_envios (creado)""",
    """CREATE TABLE IF NOT EXISTS invitaciones_solicitudes (
        id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        ip_hash  text NOT NULL,
        creado   timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE INDEX IF NOT EXISTS invitaciones_solicitudes_ip
       ON invitaciones_solicitudes (ip_hash, creado)""",
    """CREATE TABLE IF NOT EXISTS invitaciones_interruptor (
        id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        modo       text NOT NULL CHECK (modo IN ('apagado', 'ensayo', 'activo')),
        tope       int NOT NULL DEFAULT 40 CHECK (tope BETWEEN 0 AND 50),
        cada_dias  int NOT NULL DEFAULT 1 CHECK (cada_dias BETWEEN 1 AND 14),
        nota       text,
        creado     timestamptz NOT NULL DEFAULT now()
    )""",
    # Por si la tabla ya existía sin la frecuencia: CREATE IF NOT EXISTS no la toca,
    # y las filas de antes valen a diario, que es lo que hacían. El CHECK va aparte:
    # dentro del ADD COLUMN IF NOT EXISTS, Postgres agrega uno nuevo en CADA migración
    # aunque la columna ya exista (comprobado en un Postgres 12: _check, _check1…).
    """ALTER TABLE invitaciones_interruptor
       ADD COLUMN IF NOT EXISTS cada_dias int NOT NULL DEFAULT 1""",
    "ALTER TABLE invitaciones_interruptor DROP CONSTRAINT IF EXISTS invitaciones_interruptor_cada_dias_check",
    """ALTER TABLE invitaciones_interruptor ADD CONSTRAINT invitaciones_interruptor_cada_dias_check
       CHECK (cada_dias BETWEEN 1 AND 14)""",
    """CREATE TABLE IF NOT EXISTS invitaciones_cargas (
        visto_en  timestamptz PRIMARY KEY,
        filas     int NOT NULL,
        creado    timestamptz NOT NULL DEFAULT now()
    )""",
    # Guía de clases · S1 — el catálogo de clases que sube el dueño (server/clases_admin_api.py).
    #
    #   clases         una fila por clase. `id` («cl-» + 8 hex) y `video_key`
    #                  («clases/<id>/video.<ext>») los fabrica SIEMPRE el servidor; el navegador solo
    #                  manda la `clave` (idempotencia del «Crear»: el doble clic no duplica). El
    #                  `numero` («Clase N» del alumno) es único entre las clases VIVAS (sin
    #                  `archivada_en`): lo impone el índice parcial clases_vivas y no el código, para
    #                  que dos pestañas que crean la Clase 5 a la vez no puedan las dos. Archivar es
    #                  borrado suave (`archivada_en`): no toca S3 y no cambia `estado`. `bytes` guarda
    #                  lo que el navegador DECLARÓ mientras la clase está en `subiendo` y lo que midió
    #                  el HEAD de S3 desde `subido`. Las columnas de `publicada` a `indexada_en` las
    #                  escribe la ingesta (S4); en S1 quedan en su valor de fábrica. Sin llaves
    #                  foráneas (igual que coi_estado y biblioteca_mios). NUNCA guarda el transcript.
    #                  `subida_token` (32 hex) identifica UNA subida: lo fija `clases_a_subiendo` en la
    #                  misma sentencia que pasa borrador→subiendo y se limpia al cancelar y al
    #                  confirmar; `confirmar` y `cancelar` lo comparan si la web lo manda, y así la
    #                  subida huérfana de otra pestaña no toca la nueva.
    #   clases_config  una fila por clave (S4 guarda ahí las palabras clave de la transcripción).
    #
    # Los cambios de `estado` son comparar-y-cambiar en UNA sentencia (`UPDATE … WHERE estado = …
    # RETURNING`), el molde de coi_tomar: dos pestañas no se pisan. Tablas nuevas:
    # `tools/db_migrate.py` en CADA entorno antes de desplegar (docs/OPERACION.md).
    """CREATE TABLE IF NOT EXISTS clases (
        id               text PRIMARY KEY,
        clave            text,
        numero           int NOT NULL CHECK (numero BETWEEN 1 AND 999),
        titulo           text NOT NULL,
        resumen          text,
        grabada_en       date,
        origen           text NOT NULL CHECK (origen IN ('archivo', 'liga')),
        video_key        text,
        nombre_original  text,
        liga             text,
        bytes            bigint,
        duracion_s       double precision,
        estado           text NOT NULL DEFAULT 'borrador',
        error            text,
        publicada        boolean NOT NULL DEFAULT false,
        transcript_key   text,
        indice_version   int NOT NULL DEFAULT 0,
        indice_modelo    text,
        trozos_n         int,
        indexada_en      timestamptz,
        creado_por       text NOT NULL,
        creado           timestamptz NOT NULL DEFAULT now(),
        actualizado      timestamptz NOT NULL DEFAULT now(),
        archivada_en     timestamptz,
        subida_token     text
    )""",
    # Un entorno que ya creó `clases` antes del token no la vuelve a crear (IF NOT EXISTS): esta
    # sentencia le agrega la columna cuando `tools/db_migrate.py` vuelve a correr (como `fallos` de COI).
    "ALTER TABLE IF EXISTS clases ADD COLUMN IF NOT EXISTS subida_token text",
    """CREATE UNIQUE INDEX IF NOT EXISTS clases_clave
       ON clases (clave) WHERE clave IS NOT NULL""",
    """CREATE UNIQUE INDEX IF NOT EXISTS clases_vivas
       ON clases (numero) WHERE archivada_en IS NULL""",
    """CREATE TABLE IF NOT EXISTS clases_config (
        clave        text PRIMARY KEY,
        valor        text NOT NULL,
        actualizado  timestamptz NOT NULL DEFAULT now()
    )""",
]


def migrar() -> None:
    for sentencia in ESQUEMA:
        ejecutar(sentencia)
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": usuario_actual()})


# ---------------------------------------------------------------------------
# repositorio de proyectos del generador

def guardar_proyecto(user_id: str, id_: str, creado: str, estado: str,
                     brief: str, doc: str) -> None:
    """Upsert del documento completo. `doc` llega ya serializado (model_dump_json)."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    ejecutar(
        """INSERT INTO proyectos_gen (user_id, id, creado, estado, brief, doc)
           VALUES (:u, :i, :creado::timestamptz, :estado, :brief, :doc::jsonb)
           ON CONFLICT (user_id, id) DO UPDATE
             SET estado = EXCLUDED.estado, brief = EXCLUDED.brief,
                 doc = EXCLUDED.doc, actualizado = now()""",
        {"u": user_id, "i": id_, "creado": creado, "estado": estado,
         "brief": brief, "doc": doc},
    )


class NombreAjeno(Exception):
    """El nombre de proyecto del editor ya es de otra cuenta. El texto va
    tal cual a la pantalla (el API lo convierte en 409)."""

    def __init__(self, nombre: str):
        self.nombre = nombre
        super().__init__(
            f"El nombre «{nombre}» ya lo usa otra cuenta. Elige otro nombre para "
            "tu proyecto (por ejemplo, agrégale tu nombre o un número).")


def nombre_editor_ajeno(user_id: str, nombre: str) -> bool:
    """¿Otra cuenta tiene ya este nombre? Solo mira, no reserva.

    Mira también proyectos_editor: los proyectos de antes de la reserva no
    tienen fila en nombres_editor y siguen siendo de quien los creó."""
    return bool(ejecutar(
        """SELECT 1 AS ajeno FROM nombres_editor WHERE nombre = :n AND user_id <> :u
           UNION ALL
           SELECT 1 FROM proyectos_editor WHERE nombre = :n AND user_id <> :u
           LIMIT 1""", {"u": user_id, "n": nombre}))


def reservar_nombre_editor(user_id: str, nombre: str) -> bool:
    """Reserva el nombre para el usuario. True si ya es suyo o estaba libre.

    Atómico: el PRIMARY KEY de nombres_editor decide quién gana, y el
    perdedor cae en DO NOTHING. El NOT EXISTS impide reservar un nombre que
    otra cuenta ya usaba antes de que existiera la tabla. La comprobación va
    en otra sentencia (otra transacción del Data API) para ver la fila que
    haya escrito una reserva simultánea.
    Una reserva no se suelta: el nombre queda del usuario aunque abandone la
    subida, y el mismo nombre le vuelve a servir."""
    ejecutar(
        """INSERT INTO nombres_editor (nombre, user_id)
           SELECT :n, :u
           WHERE NOT EXISTS (SELECT 1 FROM proyectos_editor
                             WHERE nombre = :n AND user_id <> :u)
           ON CONFLICT (nombre) DO NOTHING""", {"u": user_id, "n": nombre})
    return not nombre_editor_ajeno(user_id, nombre)


def sufijo_estable(user_id: str, base: str, intento: int) -> str:
    """4 hex que dependen solo de (usuario, base, intento). El mismo usuario
    cae siempre en el mismo nombre, y otro usuario en otro."""
    return hashlib.sha256(f"{user_id}:{base}:{intento}".encode()).hexdigest()[:4]


def reservar_nombre_derivado(user_id: str, base: str, *, con_base: bool = True,
                             reservar: bool = True, intentos: int = 8) -> str | None:
    """Nombre libre para un proyecto que nombra el sistema (yt-<id>, gen-<id>).

    Prueba `base` (si `con_base`) y luego base-<sufijo_estable>, y se queda
    con el primero que sea del usuario o esté libre. Como los sufijos son
    estables, repetir la llamada da el mismo nombre: un reintento no abre un
    proyecto nuevo. Con `reservar=False` solo calcula (la cotización no debe
    apartar nombres). None si todos los candidatos son de otras cuentas."""
    candidatos = [base] if con_base else []
    candidatos += [f"{base}-{sufijo_estable(user_id, base, i)}" for i in range(intentos)]
    for nombre in candidatos:
        libre = (reservar_nombre_editor(user_id, nombre) if reservar
                 else not nombre_editor_ajeno(user_id, nombre))
        if libre:
            return nombre
    return None


def guardar_proyecto_editor(user_id: str, nombre: str, doc: str) -> None:
    """Upsert del proyecto del editor (C3: registra las subidas a S3).

    Reserva el nombre antes de escribir: si es de otra cuenta lanza
    NombreAjeno y no toca nada. Así ningún camino que cree proyectos
    (subida, YouTube, puente del generador) puede compartir el prefijo
    videos/<nombre>/ con otro usuario."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    if not reservar_nombre_editor(user_id, nombre):
        raise NombreAjeno(nombre)
    ejecutar(
        """INSERT INTO proyectos_editor (user_id, nombre, doc)
           VALUES (:u, :n, :doc::jsonb)
           ON CONFLICT (user_id, nombre) DO UPDATE SET doc = EXCLUDED.doc""",
        {"u": user_id, "n": nombre, "doc": doc},
    )


def cargar_proyecto_editor(user_id: str, nombre: str) -> dict | None:
    filas = ejecutar(
        "SELECT doc::text AS doc FROM proyectos_editor "
        "WHERE user_id = :u AND nombre = :n", {"u": user_id, "n": nombre})
    return json.loads(filas[0]["doc"]) if filas else None


def listar_proyectos_editor(user_id: str) -> list[dict]:
    filas = ejecutar(
        "SELECT nombre, creado, doc::text AS doc FROM proyectos_editor "
        "WHERE user_id = :u ORDER BY creado DESC", {"u": user_id})
    # UI·26: la fecha viaja para ordenar «Mis videos» junto con películas y clips
    return [{"nombre": f["nombre"], "creado": _iso(f.get("creado")),
             "doc": json.loads(f["doc"])} for f in filas]


def _iso(valor) -> str | None:
    """El Data API entrega un timestamptz como «2026-09-28 17:29:13.123» (en
    UTC y sin zona): sin la T ni la Z, Safari no lo entiende y Chrome lo lee
    como hora local."""
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    if not isinstance(valor, str) or not valor:
        return None
    iso = valor.replace(" ", "T", 1)
    return iso if iso.endswith("Z") or "+" in iso[10:] else iso + "Z"


def corridas_editor(user_id: str) -> list[dict]:
    """El cuadro de «tus trabajos» sondea mientras algo corre: solo trae las tres
    corridas que enseña, no el doc entero (cortes, chat, subtítulos…)."""
    # E2: `titulo` viaja también: la ficha de una copia dice «La IA edita {titulo}»
    # y el nombre técnico (ed-9f1c0a7b) no lo lee nadie.
    filas = ejecutar(
        "SELECT nombre, jsonb_build_object('editar', doc->'editar', 'importar', doc->'importar', "
        "'shorts', doc->'shorts', 'titulo', doc->'titulo')::text AS doc FROM proyectos_editor "
        "WHERE user_id = :u ORDER BY creado DESC", {"u": user_id})
    return [{"nombre": f["nombre"], "doc": json.loads(f["doc"])} for f in filas]


# Campos del doc que los jobs actualizan con jsonb_set (lista cerrada: la ruta
# va interpolada en el SQL, así que jamás sale de aquí)
_CAMPOS_EDITOR = {"render": "{render}", "shorts": "{shorts}",
                  "editar": "{editar}", "flags": "{flags}",
                  "subtitulos": "{subtitulos}", "overlay_job": "{overlay_job}",
                  "chat": "{chat}", "importar": "{importar}",
                  # E2: caché de la medición (duración, ancho, alto, audio) del
                  # video de origen; la escribe server/edicion_api.py
                  "meta": "{meta}",
                  # Ajustes 2 (D-02): /api/media/confirmar agrega una subida sin reescribir
                  # el doc ENTERO (un upsert viejo pisaba el `listo` de una copia)
                  "subidas": "{subidas}"}


def fijar_campo_editor(user_id: str, nombre: str, campo: str, valor: str) -> None:
    """M7/M8: estado de un job dentro del doc del proyecto del editor
    (jsonb_set: no pisa las subidas/flags que registró el puente)."""
    ejecutar(
        f"""UPDATE proyectos_editor
            SET doc = jsonb_set(doc, '{_CAMPOS_EDITOR[campo]}', :v::jsonb)
            WHERE user_id = :u AND nombre = :n""",
        {"u": user_id, "n": nombre, "v": valor},
    )


def fijar_meta_editor(user_id: str, nombre: str, meta: str) -> None:
    """E2: guarda la medición del video de origen (doc.meta, §4.4 del contrato).
    Solo toca esa llave: no pisa las subidas, los flags ni la corrida."""
    fijar_campo_editor(user_id, nombre, "meta", meta)


# ---------------------------------------------------------------------------
# E2 — copias editables: el candado, el reintento y el borrado seguro

def crear_copia_editor(user_id: str, nombre: str, doc: str) -> bool:
    """Crea el proyecto de la copia SIN pisar nada. True si se insertó.

    NO es `guardar_proyecto_editor`: aquel es un upsert y pisaría el doc entero
    de una copia que otra llamada ya creó y cobró. Este es un INSERT que, si
    algo lo impide, simplemente no inserta:

      - ya existía ese `nombre` para esta persona (otra llamada con el mismo
        `pedido` ganó la carrera), o
      - el índice parcial `proyectos_editor_copia_en_curso` vio otra copia
        corriendo de la misma persona.

    `ON CONFLICT DO NOTHING` sin objetivo cubre las dos. Quien llama NO sabe
    cuál fue: relee el nombre (si existe con su `pedido`, es el mismo pedido; si
    no, es el candado) y responde sin haber cobrado nada.

    El nombre ya debe estar reservado (`reservar_nombre_derivado`): esta
    función no lo reserva."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    filas = ejecutar(
        """INSERT INTO proyectos_editor (user_id, nombre, doc)
           VALUES (:u, :n, :doc::jsonb)
           ON CONFLICT DO NOTHING
           RETURNING nombre""",
        {"u": user_id, "n": nombre, "doc": doc})
    return bool(filas)


def ediciones_corriendo(user_id: str) -> list[dict]:
    """Los proyectos de la persona con una corrida de edición `corriendo`,
    copias y corridas viejas por igual: [{"nombre", "editar"}].

    La caducidad NO se filtra aquí sino en Python (`inicio` ausente o ilegible =
    caducado): un cast de fecha roto dentro del SQL tumbaría la consulta entera
    y con ella el botón «Iniciar» de todos."""
    filas = ejecutar(
        """SELECT nombre, (doc #> '{editar}')::text AS editar FROM proyectos_editor
           WHERE user_id = :u AND doc #>> '{editar,estado}' = 'corriendo'""",
        {"u": user_id})
    return [{"nombre": f["nombre"], "editar": json.loads(f["editar"])} for f in filas]


def reclamar_reintento_editor(user_id: str, nombre: str, editar: str) -> bool:
    """El claim del reintento: una copia en 'error' vuelve a 'corriendo' con el
    `editar` nuevo (`editar` llega ya serializado). Solo gana UNA llamada: el
    UPDATE está condicionado a `estado = 'error'`, así que un doble clic o dos
    pestañas no cobran dos veces. False si ya no estaba en 'error'.

    Si el índice parcial rechaza el UPDATE (la persona ya tiene otra copia
    corriendo) el Data API levanta un error cuyo texto dice «duplicate key»: se
    atrapa y también es False. Quien llama relee para distinguir un caso del
    otro."""
    try:
        filas = ejecutar(
            """UPDATE proyectos_editor
               SET doc = jsonb_set(doc, '{editar}', :v::jsonb)
               WHERE user_id = :u AND nombre = :n
                 AND doc #>> '{editar,estado}' = 'error'
                 AND doc #>> '{editar,copia}' = 'true'
               RETURNING nombre""",
            {"u": user_id, "n": nombre, "v": editar})
    except Exception as err:  # noqa: BLE001 — el Data API no tipa el error de unicidad
        if "duplicate key" in f"{err}".lower():
            return False
        raise
    return bool(filas)


def borrar_copia_sin_cobrar(user_id: str, nombre: str) -> None:
    """Suelta el candado de una copia a la que NO se le cobró (402 por saldo).
    Jamás borra una copia ya cobrada, ni un proyecto que no sea copia: el filtro
    va en el SQL y no en quien llama. El nombre sigue reservado para la persona,
    así que volver a pedir da el mismo."""
    ejecutar(
        """DELETE FROM proyectos_editor
           WHERE user_id = :u AND nombre = :n
             AND doc #>> '{editar,copia}' = 'true'
             AND doc #>> '{editar,cobrado}' = 'false'""",
        {"u": user_id, "n": nombre})


def cerrar_editor_si_error(user_id: str, nombre: str, inicio: str | None, editar: str) -> bool:
    """El CIERRE de una corrida que ya se reclamó: escribe `editar` solo si la copia SIGUE en
    `error` y con el mismo `inicio` que tenía al reclamarla. True si escribió.

    `reclamar_fallo_editor` deja el doc en `error` (visible y reintentable) ANTES de que el que
    reclamó devuelva los créditos, y devolver puede tardar segundos si el monedero titubea. Si en
    ese lapso la persona pulsa Reintentar, la copia ya es otra corrida (`corriendo`, otro `inicio`):
    un `fijar_campo_editor` incondicional la pisaba con el `error` + `devueltos` de la corrida
    VIEJA y el segundo cobro se quedaba sin devolver. Con la condición, el cierre viejo no escribe.

    Una reapertura para que el barredor devuelva (`estado: corriendo` + `devolucion_pendiente`) se
    escribe con el doc aún en `error` y el mismo `inicio`: la condición la deja pasar."""
    filas = ejecutar(
        """UPDATE proyectos_editor
           SET doc = jsonb_set(doc, '{editar}', :v::jsonb)
           WHERE user_id = :u AND nombre = :n
             AND doc #>> '{editar,estado}' = 'error'
             AND COALESCE(doc #>> '{editar,inicio}', '') = :i
           RETURNING nombre""",
        {"u": user_id, "n": nombre, "v": editar, "i": "" if inicio is None else str(inicio)})
    return bool(filas)


def fijar_editar_si_corriendo(user_id: str, nombre: str, editar: str) -> bool:
    """Escribe `doc.editar` SOLO si la corrida sigue `corriendo`. True si escribió.

    El worker de la copia leía (`vivo()`) y luego escribía con un UPDATE incondicional: si entre
    las dos el API, la caducidad o el barredor cerraban y devolvían, su escritura volvía a poner
    `corriendo` (la copia reaparecía, terminaba `listo` y la persona tenía la edición Y el
    reembolso). Con la condición en el mismo UPDATE no hay ventana: si no escribió, la corrida ya
    estaba cerrada y quien llama debe soltarla sin devolver nada."""
    filas = ejecutar(
        """UPDATE proyectos_editor
           SET doc = jsonb_set(doc, '{editar}', :v::jsonb)
           WHERE user_id = :u AND nombre = :n
             AND doc #>> '{editar,estado}' = 'corriendo'
           RETURNING nombre""",
        {"u": user_id, "n": nombre, "v": editar})
    return bool(filas)


PASOS_EDITOR = ("entender", "editar", "vista")


def fijar_paso_editor(user_id: str, nombre: str, paso: str) -> bool:
    """Cambia SOLO `editar.paso` y solo si la corrida sigue `corriendo`: lo que la bandeja
    «Tus trabajos» enseña al empezar cada fase. True si escribió. Los tres pasos son de verdad
    (lista cerrada); cualquier otro valor levanta ValueError antes de tocar la base."""
    if paso not in PASOS_EDITOR:
        raise ValueError(f"paso inválido: {paso!r}")
    filas = ejecutar(
        """UPDATE proyectos_editor
           SET doc = jsonb_set(doc, '{editar,paso}', :v::jsonb)
           WHERE user_id = :u AND nombre = :n
             AND doc #>> '{editar,estado}' = 'corriendo'
           RETURNING nombre""",
        {"u": user_id, "n": nombre, "v": json.dumps(paso)})
    return bool(filas)


def devoluciones_pendientes(user_id: str) -> list[dict]:
    """[{"nombre", "editar"}] de las copias a las que el API cobró, falló y NO pudo devolver los
    créditos (`editar.devolucion_api`): el abono se reintenta en la siguiente llamada de la
    persona. No incluye las que dejó el worker para el barredor (`devolucion_pendiente` sin
    `devolucion_api`): esas las cierra el evento de la máquina de estados."""
    filas = ejecutar(
        """SELECT nombre, (doc #> '{editar}')::text AS editar FROM proyectos_editor
           WHERE user_id = :u AND doc #>> '{editar,devolucion_api}' = 'true'""",
        {"u": user_id})
    return [{"nombre": f["nombre"], "editar": json.loads(f["editar"])} for f in filas]


# M23 · D (prerrequisito) — dónde vive el estado de cada trabajo de Fargate
# dentro del doc del editor, para el claim del barredor. Whitelist por la misma
# razón que _CAMPOS_EDITOR: va interpolada en el SQL y jamás sale de aquí.
# `render` y `subtitulos` no están porque no cobran créditos: no hay nada que
# reclamar. El de shorts va dos niveles adentro (doc.shorts.render), que es lo
# que impide reescribir el campo entero — al lado viven los candidatos.
_TRABAJOS_FARGATE = {
    "shorts":     ("{shorts,render}", "{shorts,render,estado}", "{shorts,render,error}"),
    "editar":     ("{editar}", "{editar,estado}", "{editar,error}"),
    "overlay_job": ("{overlay_job}", "{overlay_job,estado}", "{overlay_job,error}"),
}


def reclamar_fallo_editor(user_id: str, nombre: str, campo: str,
                          mensaje: str) -> dict | None:
    """El claim del barredor para los trabajos del editor (`worker/barredor.py`).

    Mismo trato que `reclamar_fallo_produccion`, sobre otra tabla: gana solo si
    el trabajo SIGUE 'corriendo', que es el caso en el que la tarea murió sin
    que su código llegara a correr. Devuelve el trabajo (con sus `creditos`, que
    quedaron escritos al cobrar) o None si ya lo cerró alguien.

    Estado y motivo se escriben en la MISMA sentencia: un trabajo en 'error' sin
    decir por qué manda al usuario a adivinar."""
    base, estado, error = _TRABAJOS_FARGATE[campo]
    filas = ejecutar(
        f"""UPDATE proyectos_editor
            SET doc = jsonb_set(jsonb_set(doc, '{estado}', '"error"'::jsonb),
                                '{error}', :m::jsonb)
            WHERE user_id = :u AND nombre = :n
              AND doc #>> '{estado}' = 'corriendo'
            RETURNING (doc #> '{base}')::text AS trabajo""",
        {"u": user_id, "n": nombre, "m": json.dumps(mensaje)})
    return json.loads(filas[0]["trabajo"]) if filas else None


def fijar_render_editor(user_id: str, nombre: str, render: str) -> None:
    fijar_campo_editor(user_id, nombre, "render", render)


def fijar_subtitulos_editor(user_id: str, nombre: str, estado: str) -> None:
    """M16.1: estado del quemado de subtítulos en nube (doc.subtitulos)."""
    fijar_campo_editor(user_id, nombre, "subtitulos", estado)


def fijar_overlay_job_editor(user_id: str, nombre: str, estado: str) -> None:
    """M16.3: job de regeneración/activación de un overlay (doc.overlay_job)."""
    fijar_campo_editor(user_id, nombre, "overlay_job", estado)


def fijar_chat_editor(user_id: str, nombre: str, chat: str) -> None:
    """M16.4: historial del chat editorial en nube (doc.chat.mensajes)."""
    fijar_campo_editor(user_id, nombre, "chat", chat)


# ---------------------------------------------------------------------------
# M7 — cuts.json versionado (editor de cortes en la nube)

def cortes_ultima(user_id: str, proyecto: str) -> dict | None:
    """Última versión del corte: {"version": n, "doc": {...}} o None si nunca
    se ha guardado (el primer /api/data siembra la v1 desde S3)."""
    filas = ejecutar(
        """SELECT version, doc::text AS doc FROM cortes_versiones
           WHERE user_id = :u AND proyecto = :p
           ORDER BY version DESC LIMIT 1""", {"u": user_id, "p": proyecto})
    if not filas:
        return None
    return {"version": int(filas[0]["version"]), "doc": json.loads(filas[0]["doc"])}


def guardar_cortes(user_id: str, proyecto: str, base: int, doc: str) -> int | None:
    """Guarda la versión base+1 SOLO si `base` sigue siendo la última (control
    de concurrencia: otra pestaña/dispositivo guardó → None y el caller da 409).
    El WHERE valida contra la última versión y el PRIMARY KEY corta la carrera
    de dos saves simultáneos sobre la misma base."""
    filas = ejecutar(
        """INSERT INTO cortes_versiones (user_id, proyecto, version, doc)
           SELECT :u, :p, :v, :doc::jsonb
           WHERE (SELECT COALESCE(MAX(version), 0) FROM cortes_versiones
                  WHERE user_id = :u AND proyecto = :p) = :base
           ON CONFLICT (user_id, proyecto, version) DO NOTHING
           RETURNING version""",
        {"u": user_id, "p": proyecto, "v": int(base) + 1, "base": int(base), "doc": doc})
    return int(filas[0]["version"]) if filas else None


# ---------------------------------------------------------------------------
# monedero de créditos (C5 — lo consume pipeline/creditos.py)

def saldo_creditos(user_id: str) -> int:
    filas = ejecutar("SELECT saldo FROM monedero WHERE user_id = :u", {"u": user_id})
    return int(filas[0]["saldo"]) if filas else 0


def abonar_creditos(user_id: str, creditos: int, tipo: str,
                    referencia: str | None = None) -> int:
    """Suma créditos (cortesía, compra, devolución o ajuste admin — puede ser
    negativo en ajustes). Devuelve el saldo resultante.

    El saldo y el movimiento del libro mayor entran en UNA sola sentencia (un CTE): o entran los
    dos o ninguno. Eran tres sentencias sueltas del Data API, y si fallaba la última el saldo ya
    había sumado: quien reintentaba (`worker/editar_copia._devolver` repite hasta 3 veces ante
    CUALQUIER excepción) abonaba dos veces y el libro solo lo sabía una."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    # GREATEST: el CHECK (saldo >= 0) se evalúa sobre la fila PROPUESTA antes
    # de resolver ON CONFLICT — un abono negativo (ajuste admin) tronaría aunque
    # la fila exista. Sin monedero previo, un ajuste negativo deja saldo 0.
    filas = ejecutar(
        """WITH sal AS (
               INSERT INTO monedero (user_id, saldo) VALUES (:u, GREATEST(:n, 0))
               ON CONFLICT (user_id) DO UPDATE
                 SET saldo = monedero.saldo + :n, actualizado = now()
               RETURNING saldo),
           mov AS (
               INSERT INTO monedero_movimientos (user_id, creditos, tipo, referencia)
               SELECT :u, :n, :t, :r FROM sal
               RETURNING id)
           SELECT saldo FROM sal""",
        {"u": user_id, "n": creditos, "t": tipo, "r": referencia})
    return int(filas[0]["saldo"])


def abonar_compra(user_id: str, creditos: int, referencia: str) -> int | None:
    """Abono de COMPRA idempotente (M4 — el webhook de Stripe reintenta).

    El libro mayor manda: primero se intenta el movimiento contra el índice
    único de compras; si la referencia ya existe no se toca el saldo y se
    devuelve None. Solo cuando el movimiento entró se materializa el saldo —
    así ni dos reintentos concurrentes pueden abonar doble."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    filas = ejecutar(
        """INSERT INTO monedero_movimientos (user_id, creditos, tipo, referencia)
           VALUES (:u, :n, 'compra', :r)
           ON CONFLICT (referencia) WHERE tipo = 'compra' DO NOTHING
           RETURNING id""",
        {"u": user_id, "n": creditos, "r": referencia})
    if not filas:
        return None          # referencia ya abonada: reintento de Stripe
    filas = ejecutar(
        """INSERT INTO monedero (user_id, saldo) VALUES (:u, GREATEST(:n, 0))
           ON CONFLICT (user_id) DO UPDATE
             SET saldo = monedero.saldo + :n, actualizado = now()
           RETURNING saldo""",
        {"u": user_id, "n": creditos})
    return int(filas[0]["saldo"])


def abonar_devolucion(user_id: str, creditos: int, referencia: str) -> int | None:
    """Abono de DEVOLUCIÓN idempotente por referencia: el que puede reintentar un worker.

    `abonar_creditos` son tres sentencias sueltas del Data API, sin transacción: si falla a
    medias (el saldo ya sumó y el libro no) y la cola reentrega, repetirlo abona dos veces. Aquí
    el movimiento y el saldo van en UNA sola sentencia (un CTE), así que entran los dos o
    ninguno; y si a ese usuario ya se le devolvió con esa referencia no se toca nada y se devuelve
    None. Devuelve el saldo resultante.

    Solo para referencias ÚNICAS por hecho (`imagen:<id>`). Las que se repiten —«imagen:estudio»,
    «imagen:editor»— siguen en `abonar_creditos`: aquí la segunda devolución no se abonaría.

    NO hay índice único detrás (uno global sobre `tipo = 'devolucion'` rompería esas referencias
    repetidas), así que dos sentencias EXACTAMENTE simultáneas con la misma referencia podrían
    abonar las dos. Quien llama lo evita serializando las entregas (el reclamo en S3 del worker
    de imágenes); docs/OPERACION.md explica el índice parcial que lo cerraría del todo."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    filas = ejecutar(
        """WITH mov AS (
               INSERT INTO monedero_movimientos (user_id, creditos, tipo, referencia)
               SELECT :u, :n, 'devolucion', :r
               WHERE NOT EXISTS (SELECT 1 FROM monedero_movimientos
                                 WHERE user_id = :u AND referencia = :r
                                   AND tipo = 'devolucion')
               RETURNING id)
           INSERT INTO monedero (user_id, saldo)
           SELECT :u, GREATEST(:n, 0) FROM mov
           ON CONFLICT (user_id) DO UPDATE
             SET saldo = monedero.saldo + :n, actualizado = now()
           RETURNING saldo""",
        {"u": user_id, "n": int(creditos), "r": referencia})
    return int(filas[0]["saldo"]) if filas else None     # sin filas: esa referencia ya se devolvió


def abonar_devolucion_de_cargo(user_id: str, creditos: int, referencia: str) -> int | None:
    """Devuelve un cobro UNA sola vez aunque se reintente, con la referencia de siempre.

    `abonar_devolucion` bloquea la segunda devolución con la MISMA referencia, y la de una copia de E2
    (`editar-sugerir:<copia>`) se repite legítimamente en cada reintento: cobrar → devolver → Reintentar
    → cobrar → devolver. Aquí la regla es la del libro mayor: se abona solo si el ÚLTIMO movimiento de
    esa referencia es un cargo (hay algo cobrado sin devolver). Un reintento del MISMO abono —un intento
    que sí entró pero cuya respuesta se perdió— ve que lo último ya es una devolución y no toca nada;
    la devolución de un cobro posterior, en cambio, vuelve a ver un cargo y sí entra.

    UNA sentencia (el movimiento y el saldo entran los dos o ninguno) y devuelve el saldo, o None si ya
    estaba devuelto (o si nunca se cobró). Sin índice único detrás: dos sentencias EXACTAMENTE simultáneas
    podrían abonar las dos; quien llama las serializa con el reclamo del doc (`reclamar_fallo_editor`)."""
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    filas = ejecutar(
        """WITH mov AS (
               INSERT INTO monedero_movimientos (user_id, creditos, tipo, referencia)
               SELECT :u, :n, 'devolucion', :r
               WHERE (SELECT tipo FROM monedero_movimientos
                      WHERE user_id = :u AND referencia = :r
                      ORDER BY id DESC LIMIT 1) = 'cargo'
               RETURNING id)
           INSERT INTO monedero (user_id, saldo)
           SELECT :u, GREATEST(:n, 0) FROM mov
           ON CONFLICT (user_id) DO UPDATE
             SET saldo = monedero.saldo + :n, actualizado = now()
           RETURNING saldo""",
        {"u": user_id, "n": int(creditos), "r": referencia})
    return int(filas[0]["saldo"]) if filas else None     # sin filas: lo último ya era una devolución


def cobrar_creditos(user_id: str, creditos: int,
                    referencia: str | None = None) -> int | None:
    """EL gate duro: UPDATE condicionado — si el saldo no alcanza (o no hay
    monedero) no toca nada y devuelve None. Atómico aunque haya concurrencia.

    El débito y el cargo del libro mayor van en UNA sentencia (un CTE). En dos sueltas, si fallaba
    la segunda el saldo ya había bajado y el libro no tenía el cargo; `server/edicion_api._soltar`
    decide cuánto devolver leyendo el libro y concluía «nada que devolver»."""
    filas = ejecutar(
        """WITH deb AS (
               UPDATE monedero SET saldo = saldo - :n, actualizado = now()
               WHERE user_id = :u AND saldo >= :n
               RETURNING saldo),
           mov AS (
               INSERT INTO monedero_movimientos (user_id, creditos, tipo, referencia)
               SELECT :u, :neg, 'cargo', :r FROM deb
               RETURNING id)
           SELECT saldo FROM deb""",
        {"u": user_id, "n": creditos, "neg": -creditos, "r": referencia})
    if not filas:
        return None
    return int(filas[0]["saldo"])


def movimientos_creditos(user_id: str, limite: int = 20) -> list[dict]:
    return ejecutar(
        "SELECT creditos, tipo, referencia, creado FROM monedero_movimientos "
        "WHERE user_id = :u ORDER BY id DESC LIMIT :l",
        {"u": user_id, "l": limite})


def invitaciones_cortesia_abonada(user_id: str, plan: str) -> bool:
    """¿Ya entró la cortesía de `alta()` para este usuario? (el movimiento que
    escribe `abonar_creditos(sub, …, "cortesia", f"alta-{plan}")`). Para el alta
    a medias del invitador: decir «abónala» sin mirar aquí la abonaría dos veces.
    Vive aquí, con el monedero, y no con el resto de `invitaciones_*`: del bloque
    RAG·3 en adelante no puede aparecer `user_id` (test_rag_corridas)."""
    filas = ejecutar("SELECT 1 AS si FROM monedero_movimientos WHERE user_id = :u "
                     "AND tipo = 'cortesia' AND referencia = :r LIMIT 1",
                     {"u": user_id, "r": f"alta-{plan}"})
    return bool(filas)


def reclamar_produccion(user_id: str, id_: str,
                        desde: tuple[str, ...] = ("revision", "error")) -> bool:
    """M5 (deuda C5-4) — cierra la ventana de doble cobro en producir: UPDATE
    condicionado sobre la COLUMNA estado (atómico en Postgres). Solo un clic
    gana el claim; el perdedor recibe False y el endpoint responde 409 sin
    cobrar. El doc jsonb se sincroniza después con p.guardar().

    `desde` son los estados desde los que se puede reclamar. M22 · G añade
    'imagenes' para el botón de animar: es otro lanzamiento, y dos clics
    seguidos tienen que poder lanzar una sola vez igual que en producir."""
    marcas = ", ".join(f":e{i}" for i in range(len(desde)))
    filas = ejecutar(
        f"""UPDATE proyectos_gen SET estado = 'produciendo', actualizado = now()
            WHERE user_id = :u AND id = :i AND estado IN ({marcas})
            RETURNING id""",
        {"u": user_id, "i": id_, **{f"e{i}": e for i, e in enumerate(desde)}})
    return bool(filas)


def liberar_produccion(user_id: str, id_: str, estado: str) -> None:
    """Revierte el claim (402 al cobrar, o el lanzamiento tronó antes de
    guardar): la columna vuelve al estado previo para permitir otro intento."""
    ejecutar(
        """UPDATE proyectos_gen SET estado = :e, actualizado = now()
           WHERE user_id = :u AND id = :i AND estado = 'produciendo'""",
        {"u": user_id, "i": id_, "e": estado})


def reclamar_fallo_produccion(user_id: str, id_: str) -> bool:
    """M23 · D (prerrequisito) — el claim del BARREDOR (`worker/barredor.py`).

    Gana solo si el proyecto SIGUE en 'produciendo', que es justo el caso en el
    que la tarea de Fargate murió sin que su código llegara a correr. Si el
    contenedor sí arrancó, él ya movió el proyecto a 'error' (devolviendo),
    'listo' o 'imagenes', y aquí no se devuelve nada. Ese UPDATE condicionado
    es toda la idempotencia del barredor: sin él, un fallo que el contenedor SÍ
    alcanzó a manejar devolvería los créditos dos veces."""
    filas = ejecutar(
        """UPDATE proyectos_gen SET estado = 'error', actualizado = now()
           WHERE user_id = :u AND id = :i AND estado = 'produciendo'
           RETURNING id""",
        {"u": user_id, "i": id_})
    return bool(filas)


def cargar_proyecto(user_id: str, id_: str) -> dict | None:
    filas = ejecutar(
        "SELECT doc::text AS doc FROM proyectos_gen WHERE user_id = :u AND id = :i",
        {"u": user_id, "i": id_})
    return json.loads(filas[0]["doc"]) if filas else None


def listar_proyectos(user_id: str) -> list[dict]:
    filas = ejecutar(
        "SELECT doc::text AS doc FROM proyectos_gen WHERE user_id = :u "
        "ORDER BY creado DESC", {"u": user_id})
    return [json.loads(f["doc"]) for f in filas]


def proyectos_recientes(user_id: str, horas: float) -> list[tuple[dict, float]]:
    """El cuadro de «tus trabajos»: las películas que siguen en marcha y las que
    cambiaron de estado en las últimas `horas`, con la hora del cambio (epoch)."""
    filas = ejecutar(
        "SELECT doc::text AS doc, extract(epoch FROM actualizado)::float8 AS t FROM proyectos_gen "
        "WHERE user_id = :u AND (estado IN ('preparando', 'produciendo') "
        # make_interval solo existe con int4 y _param manda los int como bigint
        "OR actualizado > now() - make_interval(mins => :m::int)) ORDER BY actualizado DESC",
        {"u": user_id, "m": int(horas * 60)})
    return [(json.loads(f["doc"]), float(f["t"])) for f in filas]


# ---------------------------------------------------------------------------
# M12 — slots de proyectos activos

def slots_usuario(user_id: str) -> int | None:
    """Tope de proyectos activos del usuario; None = ilimitado (plan anual).
    Usuario sin fila aún = el default de la columna (6)."""
    filas = ejecutar("SELECT slots FROM usuarios WHERE id = :u", {"u": user_id})
    return filas[0]["slots"] if filas else 6


def fijar_slots(user_id: str, slots: int | None) -> None:
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    ejecutar("UPDATE usuarios SET slots = :s WHERE id = :u",
             {"u": user_id, "s": slots})


# ---------------------------------------------------------------------------
# M23 · D — MIX: la campaña de publicidad automática y sus corridas por día

CAMPOS_CAMPANA = ("motivo", "tono", "imagen_key", "canal_id", "canal_red",
                  "canal_nombre", "hora", "zona", "empieza", "termina")
# De esas diez, dos son `date` en la tabla. El Data API manda TODOS los
# parámetros como texto (`_param`) y Postgres no convierte text→date solo
# dentro de un INSERT: sin el cast la petición muere con «column "empieza" is
# of type date but expression is of type text» y la pantalla recibe un 500
# (visto en producción el 19-sep-2026, al guardar el primer borrador). El
# resto de las consultas de MIX escriben `:d::date` a mano; aquí los
# marcadores salen de un bucle, así que el cast tiene que ir en el molde.
FECHAS_CAMPANA = ("empieza", "termina")
_VIVA = "('borrador', 'activa', 'pausada')"

# Los dos estados en los que la fila del día 1 todavía NO es una publicación:
# nadie ha pagado por ella y el reloj no la ha tocado.
#
#   'preparando' — el trabajo está en la cola o corriendo. Si además tiene
#                  `error`, ese intento murió y se puede pedir otro.
#   'ejemplo'    — el resultado, que el usuario ya vio y aprobó.
#
# Solo estas dos se pueden pisar. Cualquier otro estado ya es un día de verdad
# —publicado, corriendo o cerrado— y una fila así no se toca nunca más: pisarla
# la devolvería a la cola del reloj y publicaría dos veces en la cuenta de un
# cliente, que es lo único que MIX no puede deshacer.
ESTADOS_EJEMPLO = ("ejemplo", "preparando")
EJEMPLO_VIVO = "('" + "', '".join(ESTADOS_EJEMPLO) + "')"


def _marcador(campo: str) -> str:
    """El `:campo` que va en el SQL, con el cast puesto si la columna es fecha."""
    return f":{campo}::date" if campo in FECHAS_CAMPANA else f":{campo}"


def mix_campana(user_id: str) -> dict | None:
    """La campaña viva del usuario (borrador, activa o pausada). Como mucho hay
    una: lo garantiza el índice parcial mix_campana_viva."""
    filas = ejecutar(
        f"SELECT * FROM mix_campanas WHERE user_id = :u AND estado IN {_VIVA}",
        {"u": user_id})
    return filas[0] if filas else None


def mix_guardar_borrador(user_id: str, id_: str, **campos) -> str:
    """Crea o actualiza EL borrador del usuario y devuelve su id.

    Se reutiliza el id del borrador que ya hubiera en vez de crear otro: la
    corrida del día 1 —el ejemplo que se le enseña antes de cobrar— cuelga de
    ese id, y cambiarlo dejaría el ejemplo huérfano.

    Si la campaña viva ya está encendida no se toca nada y se devuelve su id:
    quien decide qué contestar es el endpoint, que tiene con qué explicarlo.
    """
    ejecutar("INSERT INTO usuarios (id) VALUES (:u) ON CONFLICT (id) DO NOTHING",
             {"u": user_id})
    viva = mix_campana(user_id)
    if viva and viva["estado"] != "borrador":
        return str(viva["id"])
    datos = {k: campos.get(k) for k in CAMPOS_CAMPANA}
    if viva:
        sets = ", ".join(f"{k} = {_marcador(k)}" for k in CAMPOS_CAMPANA)
        ejecutar(f"UPDATE mix_campanas SET {sets}, actualizado = now() "
                 "WHERE user_id = :u AND id = :i AND estado = 'borrador'",
                 {**datos, "u": user_id, "i": viva["id"]})
        # Si mueve las fechas, el ejemplo que vio para el arranque anterior
        # queda huérfano DENTRO del rango nuevo, y ahí deja de ser inofensivo:
        # el reloj lo reclamaría como si fuera el día 1 y publicaría el mensaje
        # de un rango que el usuario descartó. Se borran porque un ejemplo es
        # borrador —nadie lo pagó, no es recibo de nada— y porque dejarlo en
        # otro estado tampoco vale: una fila cualquiera en ese día lo bloquea
        # para siempre.
        ejecutar("DELETE FROM mix_corridas WHERE user_id = :u "
                 f"AND campana_id = :i AND estado IN {EJEMPLO_VIVO} "
                 "AND dia <> :d::date",
                 {"u": user_id, "i": viva["id"], "d": datos["empieza"]})
        return str(viva["id"])
    columnas = ", ".join(CAMPOS_CAMPANA)
    valores = ", ".join(_marcador(k) for k in CAMPOS_CAMPANA)
    ejecutar(f"INSERT INTO mix_campanas (user_id, id, {columnas}) "
             f"VALUES (:u, :i, {valores})",
             {**datos, "u": user_id, "i": id_})
    return id_


def mix_encender(user_id: str, id_: str, creditos: int) -> bool:
    """borrador → activa, con lo que se cobró por adelantado anotado encima.

    UPDATE condicionado, como todos los claims de este repo: dos clics en el
    botón de encender y solo uno gana, así que solo uno cobra."""
    filas = ejecutar(
        """UPDATE mix_campanas
              SET estado = 'activa', creditos_cobrados = :c, actualizado = now()
            WHERE user_id = :u AND id = :i AND estado = 'borrador'
        RETURNING id""",
        {"u": user_id, "i": id_, "c": creditos})
    return bool(filas)


def mix_apagar(user_id: str, id_: str, estado: str = "cancelada") -> dict | None:
    """Gana el derecho a apagar Y a devolver, en una sola operación.

    Devuelve la campaña con lo cobrado y los días que ya salieron, que es
    justo lo que hace falta para calcular la devolución. Si alguien ya la
    apagó, devuelve None y quien llama no devuelve nada: esa es toda la
    protección contra devolver dos veces, porque el libro mayor solo tiene
    índice único para las compras."""
    filas = ejecutar(
        """UPDATE mix_campanas SET estado = :e, actualizado = now()
            WHERE user_id = :u AND id = :i AND estado IN ('activa', 'pausada')
        RETURNING id, creditos_cobrados, creditos_devueltos, empieza, termina""",
        {"u": user_id, "i": id_, "e": estado})
    return filas[0] if filas else None


def mix_reclamar_dia(user_id: str, campana_id: str, dia: str) -> bool:
    """EL candado de MIX. El reloj mira cada hora; sin esto, una campaña
    publicaría veinticuatro veces al día y cobraría veinticuatro veces.

    Gana exactamente quien consigue insertar la fila del día. Los demás
    reciben False y se van sin hacer nada ni cobrar."""
    filas = ejecutar(
        """INSERT INTO mix_corridas (user_id, campana_id, dia)
           VALUES (:u, :c, :d::date)
           ON CONFLICT (user_id, campana_id, dia) DO NOTHING
           RETURNING dia""",
        {"u": user_id, "c": campana_id, "d": dia})
    return bool(filas)


def mix_cerrar_dia(user_id: str, campana_id: str, dia: str, estado: str,
                   **campos) -> bool:
    """Cierra la corrida del día con lo que salió (o con el error), y dice si
    fue ESTA llamada la que la cerró.

    Condicionado a 'corriendo' —el estado que deja el candado— por la misma
    razón que todo lo demás aquí: cerrar el día es lo que da derecho a devolver
    sus créditos, y el libro mayor no sabe frenar una devolución repetida (su
    índice único solo cubre las compras). Quien no gane el cierre, no devuelve.
    """
    permitidos = ("tema", "texto", "media_key", "post_id", "error")
    extra = {k: campos.get(k) for k in permitidos if k in campos}
    sets = "".join(f", {k} = :{k}" for k in extra)
    filas = ejecutar(
        f"UPDATE mix_corridas SET estado = :e{sets}, actualizado = now() "
        "WHERE user_id = :u AND campana_id = :c AND dia = :d::date "
        "AND estado = 'corriendo' RETURNING dia",
        {**extra, "u": user_id, "c": campana_id, "d": dia, "e": estado})
    return bool(filas)


def mix_corridas(user_id: str, campana_id: str) -> list[dict]:
    return ejecutar(
        "SELECT dia, estado, tema, texto, media_key, post_id, error "
        "FROM mix_corridas WHERE user_id = :u AND campana_id = :c "
        "ORDER BY dia", {"u": user_id, "c": campana_id})


# Días que ya no deben devolución: los que salieron y los que PUEDE que
# salieran. Un 5xx o un timeout de Blotato después de mandar el post no
# significa que no se publicara —el precedente del worker de video lo llama
# 'incierto' y tampoco devuelve—, así que devolverlos sería regalar la
# publicación y el dinero. Es la otra cara de la regla del barredor: devolver
# de más es tan malo como no devolver.
LIQUIDADOS = ("publicada", "incierta")


def mix_dias_liquidados(user_id: str, campana_id: str) -> int:
    """Días que ya están saldados. Es la base de la devolución: la campaña se
    paga por adelantado, así que lo que no salió se regresa — y lo que sí
    salió, o pudo salir, no."""
    filas = ejecutar(
        "SELECT count(*) AS n FROM mix_corridas WHERE user_id = :u "
        "AND campana_id = :c AND estado IN ('publicada', 'incierta')",
        {"u": user_id, "c": campana_id})
    return int(filas[0]["n"]) if filas else 0


def mix_reclamar_ejemplo(user_id: str, campana_id: str, dia: str) -> dict | None:
    """El día 1 ya tiene imagen: la del ejemplo que se le enseñó antes de cobrar.

    Cuando el reloj llega a ese día, `mix_reclamar_dia` pierde (la fila ya
    existe) y en vez de generar otra imagen —y cobrar otra vez— se reclama la
    que hay. UPDATE condicionado: gana uno solo.

    Reclama TAMBIÉN una fila en 'preparando', y eso no es laxitud: es lo que
    impide que el día 1 se quede sin publicar. Entre que la pantalla aparta la
    fila para pedir otro ejemplo y el worker la termina, el usuario puede
    encender la campaña; si el reloj solo mirara 'ejemplo', esa fila lo
    bloquearía para siempre —el día no saldría y nadie devolvería sus
    créditos—. Reclamada, pasa lo que tiene que pasar: si trae media_key se
    reusa esa imagen (es la que el usuario aprobó al encender), y si no trae
    nada `worker/mix_dia.py` genera la del día como cualquier otro. El ejemplo
    que siguiera corriendo ya no puede pisarla: el upsert de
    `mix_guardar_ejemplo` solo toca filas que aún son un ejemplo."""
    filas = ejecutar(
        f"""UPDATE mix_corridas SET estado = 'corriendo', actualizado = now()
            WHERE user_id = :u AND campana_id = :c AND dia = :d::date
              AND estado IN {EJEMPLO_VIVO}
        RETURNING tema, texto, media_key""",
        {"u": user_id, "c": campana_id, "d": dia})
    return filas[0] if filas else None


# Cuánto puede tardar un ejemplo antes de darlo por muerto. El trabajo corre en
# el worker (900 s de tope) y la parte lenta son el LLM y Grok: dos minutos de
# los malos. Diez es holgura, no una promesa — pasado ese rato se deja pedir
# otro, porque una pantalla que dice «preparando» para siempre es peor que un
# segundo intento que quizá cueste una imagen de más.
MINUTOS_EJEMPLO = 10


def mix_pedir_ejemplo(user_id: str, campana_id: str, dia: str) -> bool:
    """Aparta la fila del día 1 para preparar un ejemplo, y dice si se pudo.

    Es el candado del ejemplo, hermano del de `mix_reclamar_dia`: el trabajo se
    encola DESPUÉS de ganar esta fila, así que dos clics seguidos —o dos
    pestañas— no pueden poner dos trabajos a generar la misma imagen. El
    ejemplo es gratis para el usuario, pero la imagen la pagamos nosotros.

    Se puede pisar una fila que sea un ejemplo (pedir otro es legítimo: cambió
    el motivo o el tono) o un intento que ya murió —con `error` puesto— o que
    lleva demasiado rato sin dar señales. Lo que no se puede pisar es un día de
    verdad, y de eso se encarga el WHERE.

    El tema, el texto y la imagen del intento anterior se CONSERVAN a
    propósito: mientras el nuevo se cocina, la pantalla sigue enseñando el que
    el usuario ya había visto en vez de quedarse en blanco."""
    filas = ejecutar(
        """INSERT INTO mix_corridas (user_id, campana_id, dia, estado)
           VALUES (:u, :c, :d::date, 'preparando')
           ON CONFLICT (user_id, campana_id, dia) DO UPDATE
             SET estado = 'preparando', error = NULL, actualizado = now()
           WHERE mix_corridas.estado = 'ejemplo'
              OR (mix_corridas.estado = 'preparando'
                  AND (mix_corridas.error IS NOT NULL
                       OR mix_corridas.actualizado < now() - :viejo::interval))
        RETURNING dia""",
        {"u": user_id, "c": campana_id, "d": dia,
         "viejo": f"{MINUTOS_EJEMPLO} minutes"})
    return bool(filas)


def mix_fallar_ejemplo(user_id: str, campana_id: str, dia: str,
                       error: str) -> None:
    """Deja escrito por qué no salió el ejemplo, sin sacar la fila de
    'preparando'.

    El estado no cambia porque no hay ningún otro que sirva: 'error' es el de
    un día de campaña que no se publicó —cuenta para la devolución y lo lee la
    lista de días—, y un ejemplo no es un día que falló, es un intento que
    murió. Con el `error` puesto, la pantalla sabe que puede ofrecer otro y
    `mix_pedir_ejemplo` sabe que puede pisarlo."""
    ejecutar(
        "UPDATE mix_corridas SET error = :err, actualizado = now() "
        "WHERE user_id = :u AND campana_id = :c AND dia = :d::date "
        "AND estado = 'preparando'",
        {"u": user_id, "c": campana_id, "d": dia, "err": (error or "")[:400]})


def mix_guardar_ejemplo(user_id: str, campana_id: str, dia: str, *, tema: str,
                        texto: str, media_key: str) -> None:
    """Guarda (o reemplaza) el ejemplo del primer día. Se reemplaza porque el
    usuario puede cambiar el motivo o el tono y volver a pedirlo: lo que se
    enseña y lo que se publicaría tienen que ser lo mismo."""
    # El WHERE del DO UPDATE es lo que impide RESUCITAR un día.
    #
    # Sin él, este era el único write de MIX sin condición, y pisaba la fila
    # del día fuera cual fuera su estado. El camino: el usuario pide otro
    # ejemplo (Grok tarda hasta dos minutos), enciende la campaña mientras se
    # genera, el reloj publica el día 1 de verdad… y al terminar, el ejemplo
    # devolvía esa fila a 'ejemplo' borrando el post_id. El reloj la volvía a
    # ver libre y PUBLICABA OTRA VEZ en la cuenta del cliente. Una fila que ya
    # no es un ejemplo no se toca nunca más.
    #
    # Desde que el ejemplo se prepara en la cola, la fila que este UPDATE pisa
    # casi siempre es la 'preparando' que apartó `mix_pedir_ejemplo` — pero el
    # INSERT sigue haciendo falta: si el usuario movió las fechas mientras se
    # generaba, aquella fila se borró y esta es la primera del día nuevo.
    ejecutar(
        f"""INSERT INTO mix_corridas (user_id, campana_id, dia, estado, tema,
                                      texto, media_key)
           VALUES (:u, :c, :d::date, 'ejemplo', :tema, :texto, :media)
           ON CONFLICT (user_id, campana_id, dia) DO UPDATE
             SET estado = 'ejemplo', tema = :tema, texto = :texto,
                 media_key = :media, error = NULL, actualizado = now()
           WHERE mix_corridas.estado IN {EJEMPLO_VIVO}""",
        {"u": user_id, "c": campana_id, "d": dia, "tema": tema,
         "texto": texto, "media": media_key})


def mix_anotar_devolucion(user_id: str, id_: str, creditos: int) -> None:
    """Deja escrito en la campaña lo que se devolvió. No es el libro mayor —ese
    es monedero_movimientos— pero es lo que la pantalla puede enseñar sin
    cruzar dos tablas, y el recibo que queda cuando alguien pregunta por qué le
    cobraron 70 y le volvieron 50."""
    ejecutar("UPDATE mix_campanas SET creditos_devueltos = creditos_devueltos + :n, "
             "actualizado = now() WHERE user_id = :u AND id = :i",
             {"u": user_id, "i": id_, "n": int(creditos)})


def mix_campana_de(user_id: str, id_: str) -> dict | None:
    """La campaña por id, viva o no. El reloj la necesita así: entre que
    despacha el día y lo corre, el usuario pudo apagarla."""
    filas = ejecutar(
        "SELECT * FROM mix_campanas WHERE user_id = :u AND id = :i",
        {"u": user_id, "i": id_})
    return filas[0] if filas else None


def mix_encendidas() -> list[dict]:
    """TODAS las campañas encendidas, de todos los usuarios.

    Es la única consulta de MIX sin user_id, y tiene que serlo: el reloj no
    atiende un request, así que no hay «usuario actual» — `usuario_actual()`
    caería al piloto y publicaría una sola campaña, la equivocada, sin que
    nadie viera un error. Van las pausadas también: no publican, pero cuando
    se les pasa la fecha hay que cerrarlas igual para que el usuario pueda
    crear otra."""
    return ejecutar(
        "SELECT user_id, id, hora, zona, empieza, termina, estado, "
        "creditos_cobrados, creditos_devueltos FROM mix_campanas "
        "WHERE estado IN ('activa', 'pausada') ORDER BY user_id, id")


def mix_dias_tomados(desde: str) -> list[dict]:
    """Los días ya reclamados desde una fecha, de todos los usuarios.

    Con esto el reloj sabe de una sola consulta qué campañas ya publicaron hoy.
    No es lo que impide publicar dos veces —eso es el PRIMARY KEY— sino lo que
    evita despachar cada hora un trabajo que solo va a perder el candado: con
    182 campañas serían más de cuatro mil arranques al día para nada."""
    return ejecutar(
        "SELECT user_id, campana_id, dia, estado FROM mix_corridas "
        "WHERE dia >= :d::date", {"d": desde})


def mix_corridas_colgadas(minutos: int = 60) -> list[dict]:
    """Corridas reclamadas que nunca se cerraron.

    La Lambda que corre un día muere a los quince minutos como mucho, así que
    una corrida que lleva una hora 'corriendo' no va lenta: está muerta. Nadie
    la va a reintentar —el candado del día ya está puesto— y ese día se cobró
    por adelantado, así que sin esto el usuario paga una publicación que no
    existe y no hay nadie mirando."""
    # `:m::int` no es adorno. El Data API tipa los parámetros y manda todo int
    # de Python como bigint (`_param`), y make_interval solo existe con int4:
    # la resolución de funciones de Postgres únicamente usa casts implícitos, y
    # bigint→int4 es de asignación. Sin el cast, esta consulta responde
    # «function make_interval(mins => bigint) does not exist» — y como es lo
    # PRIMERO que hace el reloj, se caería entero cada hora, con las campañas
    # ya cobradas y sin publicar una sola vez.
    return ejecutar(
        "SELECT user_id, campana_id, dia FROM mix_corridas "
        "WHERE estado = 'corriendo' "
        "AND actualizado < now() - make_interval(mins => :m::int)",
        {"m": int(minutos)})


def mix_pausar(user_id: str, id_: str, nota: str) -> bool:
    """activa → pausada, con el motivo escrito para que la pantalla lo diga.

    Pausar no es cosmético: si la cuenta de Blotato se desconectó, cada día
    siguiente gastaría una imagen de verdad (dinero nuestro) para fallar al
    final. Mejor parar y decirlo."""
    filas = ejecutar(
        """UPDATE mix_campanas SET estado = 'pausada', nota = :n,
                  actualizado = now()
            WHERE user_id = :u AND id = :i AND estado = 'activa'
        RETURNING id""",
        {"u": user_id, "i": id_, "n": nota[:500]})
    return bool(filas)


def mix_reanudar(user_id: str, id_: str) -> bool:
    """pausada → activa. Sin esto, una campaña que MIX pausó sola no tiene
    salida: el usuario arregla lo que la paró y sigue sin publicar."""
    filas = ejecutar(
        """UPDATE mix_campanas SET estado = 'activa', nota = NULL,
                  actualizado = now()
            WHERE user_id = :u AND id = :i AND estado = 'pausada'
        RETURNING id""",
        {"u": user_id, "i": id_})
    return bool(filas)


def mix_ultima(user_id: str) -> dict | None:
    """La última campaña que YA no está viva (terminada o cancelada).

    Cuando el reloj cierra una campaña vencida, `mix_campana` deja de verla y
    la pantalla vuelve al formulario en blanco: el dueño abre MIX y no queda ni
    rastro de lo que pagó. Con esto se le puede decir cómo acabó."""
    filas = ejecutar(
        f"SELECT id, empieza, termina, estado, creditos_cobrados, "
        f"creditos_devueltos FROM mix_campanas WHERE user_id = :u "
        f"AND estado NOT IN {_VIVA} ORDER BY actualizado DESC LIMIT 1",
        {"u": user_id})
    return filas[0] if filas else None


# ---------------------------------------------------------------------------
# RAG·3 — corridas públicas de /automatiza. Aquí no hay user_id en ninguna
# parte: estas funciones son las ÚNICAS que el camino público toca en la base,
# y ninguna llama usuario_actual() (el candado de RAG·1 reventaría).

# recibida → en_fila → armando → listo | sin_cobertura | no_salio;
# rechazada sale directo de recibida (moderación, largo, tope)
ESTADOS_AUTOMATIZA = ("recibida", "en_fila", "armando", "listo",
                      "sin_cobertura", "no_salio", "rechazada")
TERMINALES_AUTOMATIZA = ("listo", "sin_cobertura", "no_salio", "rechazada")
ORIGEN_AUTOMATIZA = ("referrer", "utm_source", "utm_medium", "utm_campaign",
                     "utm_content")
# lo que el worker puede anotar; es lista blanca porque el nombre de la
# columna va pegado al SQL
ANOTABLES_AUTOMATIZA = ("idioma", "motivo", "cache_acerto", "validador_ok",
                        "validador_motivo", "reintentos", "resultado_key",
                        "guia_key", "modelo", "costo_usd", "traza",
                        "correo_enviado", "envio_id", "envio_error")
# el Data API manda los textos como varchar y Postgres no los asigna solo a
# una fecha o a numeric: esas columnas llevan su cast en el SQL
_CAST_AUTOMATIZA = {"correo_enviado": "::timestamptz", "costo_usd": "::numeric"}
_TOPE_ORIGEN = 500          # un referrer o un utm no necesitan más
# RAG·11 — los pasos que ve el visitante mientras se arma, en orden. También
# es lista blanca: el valor va a una columna que la página pinta tal cual.
PASOS_AUTOMATIZA = ("entender", "buscar", "armar", "revisar")


def automatiza_crear(texto: str, *, ip_hash: str | None = None,
                     origen: dict | None = None,
                     aviso_version: str | None = None) -> dict:
    """Guarda lo que pidió el visitante TAL CUAL y devuelve {id, publico_id}.

    El texto no se recorta ni se limpia aquí: los topes de largo son de
    RAG·7 y van antes; lo que llegue hasta aquí se guarda entero.

    `aviso_version`: el aviso de privacidad que aceptó antes de mandarlo
    (RAG·13). Si el API nuevo llega antes que db_migrate y la columna todavía
    no existe, se guarda sin ella (y se avisa en el log) en vez de tumbar
    «Armar mi flujo»: la versión vigente queda también en el código del deploy."""
    import secrets
    origen = origen or {}
    datos = {k: (str(origen[k])[:_TOPE_ORIGEN] if origen.get(k) else None)
             for k in ORIGEN_AUTOMATIZA}
    datos.update(p=secrets.token_urlsafe(12), t=texto, ip=ip_hash)
    columnas = ", ".join(ORIGEN_AUTOMATIZA)
    valores = ", ".join(f":{k}" for k in ORIGEN_AUTOMATIZA)
    if aviso_version is not None:
        try:
            filas = ejecutar(
                f"INSERT INTO automatiza_corridas (publico_id, texto, ip_hash, {columnas}, "
                f"aviso_version) VALUES (:p, :t, :ip, {valores}, :v) RETURNING id, publico_id",
                {**datos, "v": aviso_version})
            return filas[0]
        except Exception as e:  # noqa: BLE001 — solo se perdona la columna que falta
            if not _falta_columna(e, "aviso_version"):
                raise
            logging.getLogger(__name__).warning(
                "automatiza_corridas.aviso_version no existe: corre tools/db_migrate.py")
    filas = ejecutar(
        f"INSERT INTO automatiza_corridas (publico_id, texto, ip_hash, {columnas}) "
        f"VALUES (:p, :t, :ip, {valores}) RETURNING id, publico_id", datos)
    return filas[0]


def automatiza_corrida(publico_id: str) -> dict | None:
    """La corrida por su id público (lo único que el visitante conoce).

    Trae también lo que la espera necesita en UNA sola vuelta a la base (la
    página la sondea): el paso (RAG·11), cuántos segundos lleva desde que se
    creó —medidos con el reloj de la base, no con el de la Lambda— y el
    correo vigente (RAG·12), que el API enmascara antes de enseñarlo.

    El paso se lee con to_jsonb(c) y no como c.paso: si el API nuevo llega
    antes que db_migrate, la columna todavía no existe y esto devuelve NULL
    (la página lo pinta como «entender») en vez de un 500 en cada sondeo."""
    filas = ejecutar(
        "SELECT c.id, c.publico_id, c.estado, c.motivo, to_jsonb(c)->>'paso' AS paso, "
        "c.en_fila_desde, "
        "c.empezo, c.termino, array_to_json(c.nodos)::text AS nodos, "
        "c.resultado::text AS resultado, c.resultado_key, c.guia_key, c.creado, "
        "GREATEST(0, floor(extract(epoch FROM now() - c.creado)))::bigint AS lleva_seg, "
        "(SELECT k.correo FROM automatiza_contactos k WHERE k.corrida_id = c.id "
        " ORDER BY k.id DESC LIMIT 1) AS correo "
        "FROM automatiza_corridas c WHERE c.publico_id = :p",
        {"p": publico_id})
    if not filas:
        return None
    fila = filas[0]
    # jsonb y text[] se piden como texto: el Data API no los devuelve solos
    for k in ("resultado", "nodos"):
        fila[k] = json.loads(fila[k]) if fila.get(k) else None
    return fila


def automatiza_a_fila(id_: int) -> bool:
    """recibida → en_fila. La hora de entrada es la que ordena el «lugar N»."""
    filas = ejecutar(
        """UPDATE automatiza_corridas
              SET estado = 'en_fila', en_fila_desde = now(), actualizado = now()
            WHERE id = :i AND estado = 'recibida'
        RETURNING id""", {"i": id_})
    return bool(filas)


# El worker público corta a los 5 min y su cola no reentrega antes de 6
# (infra/stacks/jobs.py): una corrida en «armando» con más de esto es de un
# worker que murió a medias, no de uno que sigue trabajando.
RETOMAR_AUTOMATIZA_MIN = 6


def automatiza_tomar(id_: int) -> bool:
    """en_fila → armando. UPDATE condicionado: si SQS entrega el mensaje dos
    veces, solo un worker gana la corrida.

    También retoma una que se quedó en «armando» más de RETOMAR_AUTOMATIZA_MIN:
    sin eso, un worker que muere a la mitad (timeout, la base despertando)
    deja la corrida colgada para siempre y el reintento de SQS no la puede
    tomar.

    El paso NO se toca aquí: lo reinicia el primer _paso("entender") del
    worker, que corre justo después, así que quien retoma no hereda el
    «revisar» del que murió. Y esta sentencia no depende de la columna: si el
    worker nuevo llega antes que db_migrate, tomar no revienta y las corridas
    no se quedan en la fila para siempre (anotar el paso sí falla, pero es
    cosmético y el worker sigue)."""
    filas = ejecutar(
        f"""UPDATE automatiza_corridas
              SET estado = 'armando', empezo = now(), actualizado = now(),
                  reintentos = reintentos + CASE WHEN estado = 'armando' THEN 1 ELSE 0 END
            WHERE id = :i AND (estado = 'en_fila'
               OR (estado = 'armando'
                   AND empezo < now() - interval '{RETOMAR_AUTOMATIZA_MIN} minutes'))
        RETURNING id""", {"i": id_})
    return bool(filas)


def automatiza_paso(id_: int, paso: str) -> bool:
    """Anota en qué paso del armado va (RAG·11). Solo si sigue en «armando»:
    un worker lento no puede pintarle «armar» a una corrida que ya cerró."""
    if paso not in PASOS_AUTOMATIZA:
        raise ValueError(f"paso desconocido: {paso}")
    filas = ejecutar(
        """UPDATE automatiza_corridas SET paso = :p, actualizado = now()
            WHERE id = :i AND estado = 'armando'
        RETURNING id""", {"i": id_, "p": paso})
    return bool(filas)


def automatiza_cerrar(id_: int, estado: str, *, resultado: dict | None = None,
                      nodos: list[str] | None = None, motivo: str | None = None) -> bool:
    """Deja la corrida en un estado final. Una corrida cerrada no se reabre:
    lo que se guardó es lo que vio el visitante."""
    if estado not in TERMINALES_AUTOMATIZA:
        raise ValueError(f"estado final inválido: {estado}")
    filas = ejecutar(
        """UPDATE automatiza_corridas
              SET estado = :e, termino = now(), actualizado = now(),
                  motivo = COALESCE(:m, motivo),
                  resultado = COALESCE(:r::jsonb, resultado),
                  nodos = CASE WHEN :n::jsonb IS NULL THEN nodos
                          ELSE ARRAY(SELECT jsonb_array_elements_text(:n::jsonb)) END
            WHERE id = :i AND estado NOT IN ('listo', 'sin_cobertura', 'no_salio', 'rechazada')
        RETURNING id""",
        {"i": id_, "e": estado, "m": motivo, "r": resultado,
         "n": nodos})
    return bool(filas)


def automatiza_anotar(id_: int, **campos) -> None:
    """Anota métricas sueltas de la corrida (caché, validador, coste, envío…)."""
    malos = set(campos) - set(ANOTABLES_AUTOMATIZA)
    if malos:
        raise ValueError(f"campos no anotables: {sorted(malos)}")
    if not campos:
        return
    sets = ", ".join(f"{k} = :{k}{_CAST_AUTOMATIZA.get(k, '')}" for k in campos)
    ejecutar(f"UPDATE automatiza_corridas SET {sets}, actualizado = now() "
             "WHERE id = :i", {**campos, "i": id_})


def automatiza_texto(id_: int) -> str | None:
    """Lo que pidió el visitante, por id interno (lo usa el worker)."""
    filas = ejecutar("SELECT texto FROM automatiza_corridas WHERE id = :i", {"i": id_})
    return filas[0]["texto"] if filas else None


def automatiza_busqueda(id_: int, *, vector: list[float] | None, modelo: str | None,
                        catalogo: str, camino: str, detalle: dict) -> None:
    """Anota con qué se buscó (RAG·20). El vector viaja como JSON y se vuelve
    real[] en el SQL: el Data API no manda arreglos de números."""
    ejecutar(
        """UPDATE automatiza_corridas
              SET peticion_vector = CASE WHEN :v::jsonb IS NULL THEN NULL ELSE
                      ARRAY(SELECT x::real FROM jsonb_array_elements_text(:v::jsonb) x) END,
                  peticion_modelo = :m, catalogo_version = :c,
                  busqueda_camino = :k, busqueda = :d::jsonb, actualizado = now()
            WHERE id = :i""",
        {"i": id_, "v": vector, "m": modelo, "c": catalogo, "k": camino, "d": detalle})


def automatiza_lugar(id_: int) -> int | None:
    """Su lugar en la fila (1 = la siguiente), o None si ya no está en fila."""
    filas = ejecutar(
        """SELECT count(*) AS lugar FROM automatiza_corridas f,
                  automatiza_corridas yo
            WHERE yo.id = :i AND yo.estado = 'en_fila'
              AND f.estado = 'en_fila' AND f.en_fila_desde <= yo.en_fila_desde""",
        {"i": id_})
    lugar = int(filas[0]["lugar"]) if filas else 0
    return lugar or None


def automatiza_descargo(publico_id: str, que: str) -> None:
    """Cuenta una descarga; la hora que se guarda es la de la PRIMERA."""
    columna = {"json": "descargo_json", "guia": "descargo_guia"}.get(que)
    if not columna:
        raise ValueError(f"descarga desconocida: {que}")
    ejecutar(f"UPDATE automatiza_corridas SET {columna} = COALESCE({columna}, now()), "
             "descargas = descargas + 1, actualizado = now() WHERE publico_id = :p",
             {"p": publico_id})


def automatiza_reportar(publico_id: str, reporte: str) -> None:
    """El botón «no me sirvió» (RAG·25). Se queda el primero."""
    ejecutar("UPDATE automatiza_corridas SET reportado = COALESCE(reportado, now()), "
             "reporte = COALESCE(reporte, :r), actualizado = now() "
             "WHERE publico_id = :p", {"p": publico_id, "r": reporte[:2000]})


def automatiza_guardar_correo(id_: int, correo: str, *, origen: str,
                              recontacto: bool = False,
                              recontacto_texto: str | None = None,
                              aviso_version: str | None = None,
                              tope: int | None = None) -> bool:
    """Agrega (nunca edita) el correo de la corrida con la prueba del
    consentimiento: si marcó la casilla aparte, qué decía y qué aviso regía.

    Con `tope`, solo si la corrida lleva menos de `tope` correos; devuelve si
    lo guardó. La cuenta y el INSERT van en UNA sentencia: el UPDATE toma el
    candado de la fila de la corrida, así que las peticiones simultáneas pasan
    de una en una y Postgres vuelve a mirar `correos < :tope` con el valor
    que dejó la anterior. (Un INSERT…SELECT con count(*) NO bastaría: con READ
    COMMITTED el count(*) no ve lo que las otras insertaron.)"""
    valores = {"i": id_, "c": correo.strip(), "o": origen, "r": bool(recontacto),
               "t": recontacto_texto if recontacto else None, "v": aviso_version}
    columnas = "corrida_id, correo, origen, recontacto, recontacto_texto, aviso_version"
    if tope is not None:
        try:
            filas = ejecutar(
                f"""WITH turno AS (
                        UPDATE automatiza_corridas SET correos = correos + 1
                         WHERE id = :i AND correos < :tope RETURNING id)
                    INSERT INTO automatiza_contactos ({columnas})
                    SELECT id, :c, :o, :r, :t, :v FROM turno RETURNING id""",
                {**valores, "tope": tope})
            return bool(filas)
        except Exception as e:  # noqa: BLE001 — solo se perdona la columna que falta
            if not _falta_columna(e, "correos"):
                raise
            # el API nuevo llegó antes que db_migrate: el tope de antes (contar
            # y luego guardar), blando pero sin tumbar «Mandármelo y descargar»
            logging.getLogger(__name__).warning(
                "automatiza_corridas.correos no existe: corre tools/db_migrate.py")
            if automatiza_correos_de(id_) >= tope:
                return False
    ejecutar(f"INSERT INTO automatiza_contactos ({columnas}) "
             "VALUES (:i, :c, :o, :r, :t, :v)", valores)
    return True


def _falta_columna(e: Exception, columna: str) -> bool:
    """¿El error es que `columna` todavía no existe? (el Data API lo manda como
    BadRequestException con el mensaje de Postgres; psycopg, como UndefinedColumn)."""
    texto = f"{type(e).__name__} {e}".lower()
    return f'"{columna}"' in texto and ("does not exist" in texto or "undefinedcolumn" in texto)


def automatiza_correo(id_: int) -> dict | None:
    """El correo vigente de la corrida: la última fila que dejó."""
    filas = ejecutar(
        "SELECT correo, origen, recontacto, creado FROM automatiza_contactos "
        "WHERE corrida_id = :i ORDER BY id DESC LIMIT 1", {"i": id_})
    return filas[0] if filas else None


def automatiza_correos_de(id_: int) -> int:
    """Cuántas veces se dejó o cambió el correo de la corrida: el tope contra
    abuso de POST /api/publico/corridas/{id}/correo (RAG·12)."""
    filas = ejecutar("SELECT count(*) AS n FROM automatiza_contactos "
                     "WHERE corrida_id = :i", {"i": id_})
    return int(filas[0]["n"]) if filas else 0


# ---------------------------------------------------------------------------
# RAG·35 — la lista de novedades: quién entra, las bajas y lo ya mandado

def correo_normal(correo: str) -> str:
    """La forma con que se compara un correo en la lista y en las bajas."""
    return correo.strip().lower()


def automatiza_contacto(contacto_id: int) -> dict | None:
    """Un renglón de automatiza_contactos por su id (el que firma el enlace de baja)."""
    filas = ejecutar("SELECT id, corrida_id, correo FROM automatiza_contactos "
                     "WHERE id = :i", {"i": contacto_id})
    return filas[0] if filas else None


def automatiza_de_baja(correo: str) -> bool:
    filas = ejecutar("SELECT 1 AS si FROM automatiza_bajas WHERE correo = :c LIMIT 1",
                     {"c": correo_normal(correo)})
    return bool(filas)


def automatiza_dar_baja(correo: str, *, origen: str, contacto_id: int | None = None,
                        nota: str | None = None) -> bool:
    """Anota la baja. Devuelve True si es nueva y False si ya estaba: volver a
    darse de baja no agrega otra fila (el enlace se puede pulsar dos veces,
    y el botón de un clic de Gmail también llega solo)."""
    if automatiza_de_baja(correo):
        return False
    ejecutar("INSERT INTO automatiza_bajas (correo, origen, contacto_id, nota) "
             "VALUES (:c, :o, :i, :n)",
             {"c": correo_normal(correo), "o": origen, "i": contacto_id,
              "n": (nota or None) and nota[:500]})
    return True


def automatiza_lista_novedades() -> list[dict]:
    """La lista de novedades lista para mandar: un renglón por correo.

    Entra un correo si su renglón VIGENTE en alguna corrida (el último que se
    dejó ahí) marcó la casilla aparte. Si alguien cambió el correo de una
    corrida, el anterior deja de contar: casi siempre se cambia porque estaba
    mal escrito. No entra quien está en automatiza_bajas, aunque después haya
    vuelto a marcar la casilla en otra petición: la baja es para siempre.

    Por correo queda el PRIMER consentimiento (fecha, texto, versión del aviso
    y el contacto con que se firma su enlace de baja) y de dónde llegó."""
    filas = ejecutar(
        """SELECT c.id AS contacto_id, c.correo, c.creado, c.origen,
                  c.recontacto_texto, c.aviso_version,
                  r.utm_source, r.utm_medium, r.utm_campaign
             FROM automatiza_contactos c
             JOIN automatiza_corridas r ON r.id = c.corrida_id
            WHERE c.recontacto
              AND NOT EXISTS (SELECT 1 FROM automatiza_contactos d
                               WHERE d.corrida_id = c.corrida_id AND d.id > c.id)
              AND NOT EXISTS (SELECT 1 FROM automatiza_bajas b
                               WHERE b.correo = lower(trim(c.correo)))
            ORDER BY c.id""")
    vistos: dict[str, dict] = {}
    for f in filas:
        correo = correo_normal(f["correo"])
        if correo not in vistos:
            vistos[correo] = {**f, "correo": correo}
    return list(vistos.values())


def automatiza_usos_con_correo(desde: str) -> list[dict]:
    """RAG·29 (temporal) — las corridas que cuentan como «uso» de un tester:
    terminadas (listo o no_salio: las dos son información) desde `desde`
    (AAAA-MM-DD, hora de México), con su correo VIGENTE. Un renglón por
    corrida; el día va en hora de México, como el tope diario."""
    return ejecutar(
        f"""SELECT r.publico_id, r.estado, c.correo,
                   to_char(r.creado AT TIME ZONE '{ZONA_AUTOMATIZA}', 'YYYY-MM-DD') AS dia
              FROM automatiza_corridas r
              JOIN automatiza_contactos c ON c.corrida_id = r.id
             WHERE r.estado IN ('listo', 'no_salio')
               AND (r.creado AT TIME ZONE '{ZONA_AUTOMATIZA}')::date >= CAST(:d AS date)
               AND NOT EXISTS (SELECT 1 FROM automatiza_contactos d
                                WHERE d.corrida_id = c.corrida_id AND d.id > c.id)
             ORDER BY r.id""", {"d": desde})


def movimiento_con_referencia(referencia: str) -> bool:
    """¿Ya hay un movimiento del monedero con esta referencia? (abonos que no
    se pueden repetir, como los de los testers del RAG)."""
    filas = ejecutar("SELECT 1 AS si FROM monedero_movimientos WHERE referencia = :r LIMIT 1",
                     {"r": referencia})
    return bool(filas)


def automatiza_ya_enviado(campana: str, correo: str) -> bool:
    filas = ejecutar("SELECT 1 AS si FROM automatiza_envios "
                     "WHERE campana = :k AND correo = :c", {"k": campana, "c": correo_normal(correo)})
    return bool(filas)


def automatiza_anotar_envio(campana: str, correo: str, *, contacto_id: int | None,
                            mensaje_id: str | None) -> None:
    ejecutar("INSERT INTO automatiza_envios (campana, correo, contacto_id, mensaje_id) "
             "VALUES (:k, :c, :i, :m) ON CONFLICT (campana, correo) DO NOTHING",
             {"k": campana, "c": correo_normal(correo), "i": contacto_id, "m": mensaje_id})



# ---------------------------------------------------------------------------
# RAG·5 — interruptor y consumo del día de /automatiza

# El día de la ventana es el de México, no el de UTC: con UTC el cupo se
# reiniciaría a las 6 de la tarde, en plena hora de uso.
ZONA_AUTOMATIZA = "America/Mexico_City"


def automatiza_interruptor() -> dict | None:
    """La fila vigente del interruptor (la última), o None si nunca se puso."""
    filas = ejecutar(
        "SELECT encendido, tope_corridas, tope_usd::text AS tope_usd, tope_por_ip, "
        "nota, creado "
        "FROM automatiza_interruptor ORDER BY id DESC LIMIT 1")
    if not filas:
        return None
    fila = filas[0]
    fila["tope_usd"] = float(fila["tope_usd"]) if fila.get("tope_usd") else None
    return fila


def automatiza_ajustar(*, encendido: bool | None = None,
                       tope_corridas: int | None = None,
                       tope_usd: float | None = None,
                       sin_tope_usd: bool = False,
                       tope_por_ip: int | None = None,
                       nota: str | None = None) -> dict:
    """Agrega una fila nueva: lo que no se pasa se hereda de la vigente.
    Sin fila previa, lo no dicho queda apagado y sin tope."""
    vigente = automatiza_interruptor() or {"encendido": False, "tope_corridas": None,
                                            "tope_usd": None, "tope_por_ip": None}
    nueva = {
        "e": vigente["encendido"] if encendido is None else bool(encendido),
        "c": vigente["tope_corridas"] if tope_corridas is None else int(tope_corridas),
        "u": None if sin_tope_usd else (vigente["tope_usd"] if tope_usd is None else float(tope_usd)),
        "i": vigente.get("tope_por_ip") if tope_por_ip is None else int(tope_por_ip),
        "n": nota,
    }
    ejecutar("INSERT INTO automatiza_interruptor "
             "(encendido, tope_corridas, tope_usd, tope_por_ip, nota) "
             "VALUES (:e, :c, :u::numeric, :i, :n)", nueva)
    return automatiza_interruptor()


def automatiza_consumo_hoy() -> dict:
    """Corridas aceptadas hoy (hora de México) y su gasto REAL anotado.

    Las rechazadas no cuentan: no se armaron. (Su moderación sí costó; esa
    la frena el tope por IP, que sí las cuenta.)
    El gasto es solo el que ya se anotó (costo_usd, RAG·24): aquí no se
    inventa ningún precio."""
    filas = ejecutar(
        f"""SELECT count(*) AS corridas, COALESCE(sum(costo_usd), 0)::text AS usd
              FROM automatiza_corridas
             WHERE estado <> 'rechazada'
               AND creado >= date_trunc('day', now() AT TIME ZONE '{ZONA_AUTOMATIZA}')
                             AT TIME ZONE '{ZONA_AUTOMATIZA}'""")
    fila = filas[0] if filas else {"corridas": 0, "usd": "0"}
    return {"corridas": int(fila["corridas"]), "usd": float(fila["usd"] or 0)}


def automatiza_corridas_recientes(dias: int = 1) -> list[dict]:
    """RAG·24 — las corridas armadas de los últimos `dias` (sin las
    rechazadas) con lo que hace falta para medir costo y tiempo: el uso
    guardado (`resultado.uso`), intentos, modelo y cuánto tardó el worker.
    Para tools/automatiza.py; nunca devuelve el texto ni el flujo."""
    return ejecutar(
        f"""SELECT id, estado, modelo, resultado->>'intentos' AS intentos,
                   (resultado->'uso')::text AS uso,
                   EXTRACT(EPOCH FROM (termino - empezo))::text AS seg,
                   to_char(creado AT TIME ZONE '{ZONA_AUTOMATIZA}', 'MM-DD HH24:MI') AS creado
              FROM automatiza_corridas
             WHERE estado <> 'rechazada'
               -- ::int: make_interval solo existe con int4 y _param manda bigint
               AND creado >= now() - make_interval(days => :d::int)
             ORDER BY id""", {"d": int(dias)})


def automatiza_corridas_de_ip_hoy(ip_hash: str) -> int:
    """Corridas de hoy (hora de México) desde la misma IP hasheada, CON las
    rechazadas: desde RAG·7 una rechazada ya costó una llamada de moderación,
    y sin contarlas un bot podría repetir textos rechazados sin tope. (El
    tope global sí las excluye: ese mide lo que se armó.)"""
    filas = ejecutar(
        f"""SELECT count(*) AS n FROM automatiza_corridas
             WHERE ip_hash = :h
               AND creado >= date_trunc('day', now() AT TIME ZONE '{ZONA_AUTOMATIZA}')
                             AT TIME ZONE '{ZONA_AUTOMATIZA}'""", {"h": ip_hash})
    return int(filas[0]["n"]) if filas else 0


# ---------------------------------------------------------------------------
# Ajustes 3 — COI: usos por día de México y la «una sola en curso»
#
# El orden del contrato lo lleva server/coi_api.py; aquí viven las cuatro
# sentencias, cada una ATÓMICA (el Data API es autocommit: una sentencia = una
# transacción). Todas las fechas salen de now() de la base: ni el navegador ni la
# Lambda aportan reloj.

# Un renglón con el día de hoy y la próxima medianoche de México, en el mismo
# instante que usa el resto de la sentencia (now() es el de la transacción):
#   hoy        el día de México (date)
#   sig_local  la próxima medianoche, hora de pared de México (timestamp)
#   sig_utc    esa misma medianoche como instante (timestamptz)
#   desfase    segundos de México respecto a UTC en esa medianoche (-21600)
_RELOJ_COI = f"""
    reloj AS (
        SELECT (now() AT TIME ZONE '{ZONA_AUTOMATIZA}')::date AS hoy,
               date_trunc('day', now() AT TIME ZONE '{ZONA_AUTOMATIZA}') + interval '1 day' AS sig_local
    ), r AS (
        SELECT hoy, sig_local, sig_local AT TIME ZONE '{ZONA_AUTOMATIZA}' AS sig_utc,
               EXTRACT(EPOCH FROM (sig_local - (sig_local AT TIME ZONE '{ZONA_AUTOMATIZA}'
                                                AT TIME ZONE 'UTC')))::int AS desfase
          FROM reloj
    )"""

# renueva_en_s, y con qué armar se_renueva («2026-10-17T00:00:00-06:00») a partir de `r`. La base solo
# devuelve números y el `::text` del servidor; el formato se arma en Python (`_renueva`). Nada de
# `to_char(… 'HH24:MI:SS')` en estas sentencias: un literal con «:» seguido de letra se parece a un
# parámetro nombrado, y el analizador del Data API de Aurora no se pudo probar contra eso.
_RENUEVA_COI = """
    ceil(EXTRACT(EPOCH FROM (r.sig_utc - now())))::bigint AS renueva_en_s,
    r.sig_local::text AS sig_local,
    r.desfase AS desfase"""

_HOY_COI = f"(now() AT TIME ZONE '{ZONA_AUTOMATIZA}')::date"


def _se_renueva(sig_local: str, desfase: int) -> str:
    """`sig_local` («2026-10-17 00:00:00», la medianoche en hora de pared de México) y `desfase` (los
    segundos de México respecto a UTC en ese instante: -21600) → «2026-10-17T00:00:00-06:00»."""
    signo = "-" if int(desfase) < 0 else "+"
    d = abs(int(desfase))
    return f"{sig_local[:10]}T{sig_local[11:19]}{signo}{d // 3600:02d}:{d % 3600 // 60:02d}"


def _renueva(fila: dict) -> dict:
    return {"renueva_en_s": int(fila["renueva_en_s"]),
            "se_renueva": _se_renueva(fila["sig_local"], fila["desfase"])}


@_os("coi")
def coi_estado(usuario: str) -> dict:
    """Lo que la persona lleva HOY (día de México): {usos, fallos, en_curso, renueva_en_s,
    se_renueva}. Una fila de un día anterior cuenta como 0 usos y 0 fallos. Sin fila, 0.
    Si la base no responde la excepción SALE: COI falla cerrado."""
    filas = ejecutar(
        f"""WITH {_RELOJ_COI}
            SELECT CASE WHEN e.dia = r.hoy THEN e.usos ELSE 0 END AS usos,
                   CASE WHEN e.dia = r.hoy THEN e.fallos ELSE 0 END AS fallos,
                   COALESCE(e.en_curso_hasta > now(), false) AS en_curso,
                   {_RENUEVA_COI}
              FROM r LEFT JOIN coi_estado e ON e.usuario = :u""", {"u": usuario})
    f = filas[0]
    return {"usos": int(f["usos"]), "fallos": int(f["fallos"]), "en_curso": bool(f["en_curso"]),
            **_renueva(f)}


_SIN_TOPE = 2**31 - 1


@_os("coi")
def coi_tomar(usuario: str, candado: str, tope: int, caduca_s: int,
              tope_fallos: int | None = None) -> bool:
    """Toma el candado de «una sola respuesta en curso». True si es tuyo.

    UN solo INSERT … ON CONFLICT DO UPDATE … WHERE: gana únicamente si no hay un
    candado vigente (`en_curso_hasta` nulo o ya vencido) Y a la persona todavía le
    quedan usos hoy Y no ha llegado hoy al tope de intentos que no cuentan
    (`tope_fallos`; None = sin tope). Dos peticiones simultáneas se serializan en el índice de la
    llave primaria: la segunda, al reevaluar el WHERE con la fila que dejó la
    primera, no actualiza nada y no devuelve fila. Meter el tope aquí cierra el
    hueco entre «leí 2 usos» y «tomé el candado» (otra respuesta pudo terminar en
    medio); lo mismo con el tope de intentos que no cuentan. No toca `usos`, `fallos`
    ni `dia`: eso lo hacen `coi_sumar` y `coi_soltar` al terminar."""
    filas = ejecutar(
        f"""INSERT INTO coi_estado AS e (usuario, dia, usos, en_curso_hasta, candado)
            VALUES (:u, {_HOY_COI}, 0, now() + (:s::int * interval '1 second'), :c)
            ON CONFLICT (usuario) DO UPDATE
               SET en_curso_hasta = now() + (:s::int * interval '1 second'), candado = :c
             WHERE (e.en_curso_hasta IS NULL OR e.en_curso_hasta <= now())
               AND (e.dia IS DISTINCT FROM {_HOY_COI} OR (e.usos < :tope AND e.fallos < :tope_f))
            RETURNING usuario""",
        {"u": usuario, "c": candado, "s": int(caduca_s), "tope": int(tope),
         "tope_f": _SIN_TOPE if tope_fallos is None else int(tope_fallos)})
    return bool(filas)


@_os("coi")
def coi_sumar(usuario: str, candado: str, tope: int) -> dict | None:
    """La respuesta TERMINÓ: suma 1 al uso del día y suelta el candado, en UNA
    sentencia. Si el día de México cambió desde el último uso, el contador
    arranca en 1 (y los intentos que no contaron, en 0; el mismo día se conservan).
    Devuelve {usos, renueva_en_s, se_renueva}, o None si no pudo
    (el candado ya no es tuyo —caducó y lo tomó otra respuesta— o sumar pasaría
    del tope): quien llama NO entrega la respuesta. Solo afecta la fila cuyo
    `candado` es el tuyo."""
    filas = ejecutar(
        f"""WITH {_RELOJ_COI},
            u AS (
                UPDATE coi_estado
                   SET usos = CASE WHEN dia = {_HOY_COI} THEN usos + 1 ELSE 1 END,
                       fallos = CASE WHEN dia = {_HOY_COI} THEN fallos ELSE 0 END,
                       dia = {_HOY_COI}, en_curso_hasta = NULL, candado = NULL
                 WHERE usuario = :u AND candado = :c
                   AND (dia IS DISTINCT FROM {_HOY_COI} OR usos < :tope)
                RETURNING usos
            )
            SELECT u.usos, {_RENUEVA_COI} FROM u, r""",
        {"u": usuario, "c": candado, "tope": int(tope)})
    if not filas:
        return None
    f = filas[0]
    return {"usos": int(f["usos"]), **_renueva(f)}


@_os("coi")
def coi_soltar(usuario: str, candado: str, fallo: bool = False) -> bool:
    """Suelta el candado SIN sumar un uso (la respuesta falló, tardó o la moderación la
    rechazó). Solo si sigue siendo el tuyo. Con `fallo=True` el intento queda anotado en
    `fallos` del día de México (si el día cambió, el contador arranca en 1 y `usos` en 0): ese
    intento costó una llamada y no contó, y `coi_tomar` lo cuenta contra su tope diario."""
    if not fallo:
        filas = ejecutar(
            """UPDATE coi_estado SET en_curso_hasta = NULL, candado = NULL
                WHERE usuario = :u AND candado = :c RETURNING usuario""",
            {"u": usuario, "c": candado})
        return bool(filas)
    filas = ejecutar(
        f"""UPDATE coi_estado
               SET fallos = CASE WHEN dia = {_HOY_COI} THEN fallos ELSE 0 END + 1,
                   usos = CASE WHEN dia = {_HOY_COI} THEN usos ELSE 0 END,
                   dia = {_HOY_COI}, en_curso_hasta = NULL, candado = NULL
             WHERE usuario = :u AND candado = :c RETURNING usuario""",
        {"u": usuario, "c": candado})
    return bool(filas)


# ---------------------------------------------------------------------------
# Ajustes 3 — Biblioteca de prompts: los «Míos» y los fijados

# `creado` sale como el `::text` del servidor (en UTC, con microsegundos: «2026-10-16 18:20:00.123456»)
# y se formatea en Python. Nada de `to_char(… 'HH24:MI:SS')`: ver la nota de `_RENUEVA_COI`.
_COLS_MIO = """id, titulo, para_que, prompt, categoria, etiquetas::text AS etiquetas, origen,
               (creado AT TIME ZONE 'UTC')::text AS creado"""


def _creado_iso(texto: str) -> str:
    """«2026-10-16 18:20:00.123456» (UTC) → «2026-10-16T18:20:00Z», como lo ha dado siempre la API."""
    return f"{texto[:10]}T{texto[11:19]}Z"


def _mio(fila: dict) -> dict:
    fila = dict(fila)
    fila["etiquetas"] = json.loads(fila.get("etiquetas") or "[]")
    fila["creado"] = _creado_iso(fila["creado"])
    return fila


PAGINA_MIOS = 8      # filas por consulta: ver biblioteca_mios


@_os("biblioteca")
def biblioteca_mios(usuario: str) -> list[dict]:
    """Los prompts guardados de ESTA persona, el más nuevo primero.

    Se lee de PAGINA_MIOS en PAGINA_MIOS: el Data API de Aurora corta una respuesta a 1 MiB, y 100
    «míos» de hasta 16 000 caracteres (con el JSON escapado) pasarían de ahí. Con una sola consulta,
    quien llenara su lista se quedaría sin poder abrir la Biblioteca. Ocho filas de ese tamaño caben
    con margen, y lo normal (un COI mide 2-5 KB) es una consulta o dos.

    La página siguiente se pide POR CLAVE —«lo que viene después de (creado, id) de la última fila
    leída»—, no por posición: cada página es una sentencia aparte y, si otra pestaña de la misma
    persona guarda o borra entre dos, un OFFSET corre las filas y alguna sale dos veces, otra se
    salta o un borrado sigue apareciendo. Con la clave, lo que ya se leyó no se mueve."""
    salida: list[dict] = []
    ultima: dict | None = None
    while True:
        params: dict = {"u": usuario, "n": PAGINA_MIOS}
        despues = ""
        if ultima is not None:
            # `creado` viaja como texto completo (microsegundos incluidos) y vuelve a timestamp
            params.update(c=ultima["creado"], i=ultima["id"])
            despues = ("AND (biblioteca_mios.creado < (:c::timestamp AT TIME ZONE 'UTC') "
                       "OR (biblioteca_mios.creado = (:c::timestamp AT TIME ZONE 'UTC') "
                       "AND biblioteca_mios.id > :i)) ")
        filas = ejecutar(
            # ORDER BY con la columna CALIFICADA: sin el nombre de la tabla, `creado` se resolvería contra la
            # columna de salida (el texto del `::text`) y el orden saldría por el texto, no por la fecha.
            # Lo cazó el Postgres real, no los dobles.
            f"SELECT {_COLS_MIO} FROM biblioteca_mios WHERE usuario = :u {despues}"
            "ORDER BY biblioteca_mios.creado DESC, biblioteca_mios.id LIMIT :n", params)
        if filas:
            ultima = filas[-1]
        salida += [_mio(f) for f in filas]
        if len(filas) < PAGINA_MIOS:
            return salida


@_os("biblioteca")
def biblioteca_contar_mios(usuario: str) -> int:
    filas = ejecutar("SELECT count(*) AS n FROM biblioteca_mios WHERE usuario = :u", {"u": usuario})
    return int(filas[0]["n"]) if filas else 0


@_os("biblioteca")
def biblioteca_crear_mio(usuario: str, *, id_: str, clave: str | None, titulo: str,
                         para_que: str, prompt: str, categoria: str, etiquetas: list[str],
                         origen: str, tope: int) -> tuple[dict, bool] | None:
    """Guarda un «mío». Devuelve (registro, creado) o None.

    - Un INSERT que no inserta si la persona ya tiene `tope` (`ON CONFLICT DO
      NOTHING` cubre también el id repetido y la clave repetida). El tope se mide
      al empezar la sentencia: dos guardados simultáneos justo en el límite pueden
      pasarse por uno; no es dinero ni seguridad, y borrar siempre se puede.
    - `clave` repetida (doble clic): devuelve el registro que ya existía con
      `creado=False`. Es de ESTA persona: el índice es (usuario, clave).
    - None = lleno, o el id al azar chocó: quien llama distingue contando."""
    filas = ejecutar(
        f"""INSERT INTO biblioteca_mios (usuario, id, clave, titulo, para_que, prompt,
                                         categoria, etiquetas, origen)
            SELECT :u::text, :id::text, :clave::text, :t::text, :pq::text, :p::text,
                   :cat::text, :et::jsonb, :o::text
             WHERE (SELECT count(*) FROM biblioteca_mios WHERE usuario = :u) < :tope
            ON CONFLICT DO NOTHING
            RETURNING {_COLS_MIO}""",
        {"u": usuario, "id": id_, "clave": clave, "t": titulo, "pq": para_que, "p": prompt,
         "cat": categoria, "et": etiquetas, "o": origen, "tope": int(tope)})
    if filas:
        return _mio(filas[0]), True
    if clave:
        previo = ejecutar(
            f"SELECT {_COLS_MIO} FROM biblioteca_mios WHERE usuario = :u AND clave = :c",
            {"u": usuario, "c": clave})
        if previo:
            return _mio(previo[0]), False
    return None


@_os("biblioteca")
def biblioteca_borrar_mio(usuario: str, id_: str) -> bool:
    """Borra un «mío» de ESTA persona y lo saca de sus fijados, en UNA sentencia.
    False si no existe o es de otra persona (no se distingue)."""
    filas = ejecutar(
        """WITH borrado AS (
               DELETE FROM biblioteca_mios WHERE usuario = :u AND id = :id RETURNING id
           ), limpio AS (
               UPDATE biblioteca_fijados
                  SET ids = COALESCE((SELECT jsonb_agg(e.v ORDER BY e.ord)
                                        FROM jsonb_array_elements(ids) WITH ORDINALITY AS e(v, ord)
                                       WHERE e.v #>> '{}' <> :id), '[]'::jsonb),
                      actualizado = now()
                WHERE usuario = :u AND EXISTS (SELECT 1 FROM borrado)
               RETURNING usuario
           )
           SELECT id FROM borrado""",
        {"u": usuario, "id": id_})
    return bool(filas)


@_os("biblioteca")
def biblioteca_ids_mios(usuario: str, ids: list[str]) -> set[str]:
    """Cuáles de estos ids son «míos» de ESTA persona (jamás los de otra)."""
    if not ids:
        return set()
    filas = ejecutar(
        """SELECT id FROM biblioteca_mios
            WHERE usuario = :u AND id IN (SELECT jsonb_array_elements_text(:ids::jsonb))""",
        {"u": usuario, "ids": list(ids)})
    return {f["id"] for f in filas}


@_os("biblioteca")
def biblioteca_fijados(usuario: str) -> list[str]:
    """Los ids fijados, en el orden del top 3 (puede traer huérfanos: quien lee
    los cruza con lo que existe)."""
    filas = ejecutar("SELECT ids::text AS ids FROM biblioteca_fijados WHERE usuario = :u",
                     {"u": usuario})
    return list(json.loads(filas[0]["ids"])) if filas else []


@_os("biblioteca")
def biblioteca_fijar(usuario: str, ids: list[str], antes: list[str] | None = None) -> bool:
    """REEMPLAZA la lista de fijados (el orden importa).

    Sin `antes`, escribe siempre (y devuelve True). Con `antes` —la lista tal como se guardó cuando
    quien escribe la leyó— solo escribe si NADIE la cambió desde entonces: compara y escribe en UNA
    sentencia (compare-and-set), y devuelve False si ya no coincide. Así una pantalla vieja no pisa
    en silencio lo que se fijó desde otro aparato. Sin fila todavía, `antes` es la lista vacía."""
    if antes is None:
        ejecutar(
            """INSERT INTO biblioteca_fijados (usuario, ids, actualizado) VALUES (:u, :ids::jsonb, now())
               ON CONFLICT (usuario) DO UPDATE SET ids = EXCLUDED.ids, actualizado = now()""",
            {"u": usuario, "ids": list(ids)})
        return True
    filas = ejecutar(
        """INSERT INTO biblioteca_fijados AS f (usuario, ids, actualizado)
           SELECT :u::text, :ids::jsonb, now()
            WHERE :antes::jsonb = '[]'::jsonb
               OR EXISTS (SELECT 1 FROM biblioteca_fijados WHERE usuario = :u)
           ON CONFLICT (usuario) DO UPDATE SET ids = EXCLUDED.ids, actualizado = now()
            WHERE f.ids = :antes::jsonb
           RETURNING f.usuario""",
        {"u": usuario, "ids": list(ids), "antes": list(antes)})
    return bool(filas)


# ---------------------------------------------------------------------------
# Fase 2 — el invitador: export de Skool, envíos y el interruptor
#
# Las fechas salen como `(… AT TIME ZONE 'UTC')::text` y se leen en Python
# (pipeline/invitaciones.py `fecha`): ver la nota de `_RENUEVA_COI` sobre los
# literales con «:» en el Data API.

_VIVOS_INV = "('enviando', 'enviado')"


@_os("invitaciones")
def invitaciones_interruptor() -> dict | None:
    """La fila vigente (la última), o None si nunca se puso: APAGADO."""
    filas = ejecutar(
        "SELECT modo, tope, cada_dias, nota, (creado AT TIME ZONE 'UTC')::text AS creado "
        "FROM invitaciones_interruptor ORDER BY id DESC LIMIT 1")
    return filas[0] if filas else None


@_os("invitaciones")
def invitaciones_ajustar(modo: str, *, tope: int | None = None, cada_dias: int | None = None,
                         nota: str | None = None) -> dict:
    """Agrega una fila: el tope y la frecuencia que no se pasan se heredan de la
    vigente (40 y a diario sin fila previa). Más de 50 no es un tope: es el límite
    de Cognito, y pasarlo crea usuarios que no reciben su clave."""
    if modo not in ("apagado", "ensayo", "activo"):
        raise ValueError(f"modo desconocido: {modo!r}")
    vigente = invitaciones_interruptor() or {"tope": 40, "cada_dias": 1}
    tope = int(vigente["tope"] if tope is None else tope)
    if not 0 <= tope <= 50:
        raise ValueError(f"tope {tope} fuera de 0..50 (Cognito manda 50 al día por cuenta)")
    cada_dias = int((vigente.get("cada_dias") or 1) if cada_dias is None else cada_dias)
    if not 1 <= cada_dias <= 14:
        raise ValueError(f"cada_dias {cada_dias} fuera de 1..14")
    ejecutar("INSERT INTO invitaciones_interruptor (modo, tope, cada_dias, nota) "
             "VALUES (:m, :t, :k, :n)", {"m": modo, "t": tope, "k": cada_dias, "n": nota})
    return invitaciones_interruptor()


_COLS_MIEMBRO = """correo, nombre, plan, categoria, precio,
                   (ingreso AT TIME ZONE 'UTC')::text AS ingreso, estado,
                   (visto_en AT TIME ZONE 'UTC')::text AS visto_en"""


@_os("invitaciones")
def invitaciones_miembros_vigentes() -> list[dict]:
    """El export vigente: lo visto desde la última carga COMPLETA.

    `>=` y no `=`: si una carga posterior se quedó a medias, las filas que
    alcanzó a escribir ya traen su visto_en (mayor) y siguen siendo del export
    bueno; las que no alcanzó conservan el de la carga completa. Sin ninguna
    carga terminada, no hay export (max de nada es NULL y no sale nada)."""
    return ejecutar(
        f"""SELECT {_COLS_MIEMBRO} FROM invitaciones_miembros
             WHERE visto_en >= (SELECT max(visto_en) FROM invitaciones_cargas)""")


@_os("invitaciones")
def invitaciones_miembros_todos() -> list[dict]:
    return ejecutar(f"SELECT {_COLS_MIEMBRO} FROM invitaciones_miembros")


@_os("invitaciones")
def invitaciones_guardar_miembros(filas: list[dict], visto_en: str, *, lote: int = 25) -> int:
    """Upsert del export entero con UN mismo `visto_en`. El `estado` de las filas
    nuevas es el que trae la carga; el de las que ya existían NO se toca (lo que
    el dueño aprobó o excluyó sobrevive a la siguiente carga). Va en lotes de
    `lote` filas por sentencia: el Data API corre una sentencia por llamada, y
    trescientas llamadas son medio minuto. La carga solo vale (pasa a ser el
    export vigente) cuando entró el último lote y quedó su fila en
    invitaciones_cargas: si algo truena antes, sigue valiendo la anterior."""
    n = 0
    for i in range(0, len(filas), lote):
        parte = filas[i:i + lote]
        valores, params = [], {"v": visto_en}
        for j, f in enumerate(parte):
            valores.append(f"(:c{j}, :n{j}, :p{j}, :k{j}, :r{j}, CAST(:i{j} AS timestamptz), "
                           f":e{j}, CAST(:v AS timestamptz))")
            params.update({f"c{j}": f["correo"], f"n{j}": f.get("nombre"),
                           f"p{j}": f.get("plan"), f"k{j}": f.get("categoria"),
                           f"r{j}": f.get("precio"), f"i{j}": f.get("ingreso"),
                           f"e{j}": f.get("estado") or "ok"})
        ejecutar(
            f"""INSERT INTO invitaciones_miembros
                       (correo, nombre, plan, categoria, precio, ingreso, estado, visto_en)
                VALUES {", ".join(valores)}
                ON CONFLICT (correo) DO UPDATE
                   SET nombre = EXCLUDED.nombre, plan = EXCLUDED.plan,
                       categoria = EXCLUDED.categoria, precio = EXCLUDED.precio,
                       ingreso = EXCLUDED.ingreso, visto_en = EXCLUDED.visto_en""",
            params)
        n += len(parte)
    ejecutar("INSERT INTO invitaciones_cargas (visto_en, filas) "
             "VALUES (CAST(:v AS timestamptz), :n) ON CONFLICT (visto_en) DO NOTHING",
             {"v": visto_en, "n": n})
    return n


@_os("invitaciones")
def invitaciones_fijar_estado(correo: str, estado: str) -> bool:
    """aprobar / excluir. False si ese correo no está en ningún export."""
    if estado not in ("ok", "revisar", "excluido"):
        raise ValueError(f"estado desconocido: {estado!r}")
    filas = ejecutar("UPDATE invitaciones_miembros SET estado = :e WHERE correo = :c "
                     "RETURNING correo", {"e": estado, "c": correo_normal(correo)})
    return bool(filas)


@_os("invitaciones")
def invitaciones_envios(resultados: tuple[str, ...] = ("enviando", "enviado")) -> list[dict]:
    """Las filas con esos resultados (por defecto, lo que cuenta como mandado)."""
    marcas = ", ".join(f":r{i}" for i in range(len(resultados)))
    return ejecutar(
        f"""SELECT id, correo, paso, origen, resultado, detalle,
                   (creado AT TIME ZONE 'UTC')::text AS creado
              FROM invitaciones_envios WHERE resultado IN ({marcas}) ORDER BY id""",
        {f"r{i}": r for i, r in enumerate(resultados)})


@_os("invitaciones")
def invitaciones_reclamar(correo: str, paso: int, detalle: str | None = None, *, corte: str,
                          tope: int, desde: str) -> tuple[int | None, str | None]:
    """El bot reclama un paso ANTES de llamar a Cognito. → (id de la fila, None), o
    (None, por qué no) y en ese caso NO se manda:

      'contacto_reciente'  a esa persona le salió otro correo desde `desde` (la foto
                           de la corrida): pidió clave en /acceso mientras el bot
                           corría, y otro RESEND invalidaría la que acaba de recibir;
      'sin_cupo'           ya hay `tope` filas vivas desde `corte`: la página gastó
                           mientras el bot corría, y la foto ya no vale;
      'ya_mandado'         ese paso ya está enviado o enviándose (índice único parcial
                           `invitaciones_envios_bot_paso`).

    Una sola sentencia, como en la página. Dos sentencias que se solapen no se ven
    entre sí, así que el cupo se puede pasar por una o dos en un empate exacto; lo
    acota el límite de API Gateway de la página."""
    filas = ejecutar(
        f"""WITH estado AS (
                SELECT (SELECT count(*) FROM invitaciones_envios
                         WHERE resultado IN {_VIVOS_INV}
                           AND creado >= CAST(:corte AS timestamptz)) AS vivas,
                       EXISTS (SELECT 1 FROM invitaciones_envios
                                WHERE correo = :c AND resultado IN {_VIVOS_INV}
                                  AND creado >= CAST(:desde AS timestamptz)) AS reciente),
            nueva AS (
                INSERT INTO invitaciones_envios (correo, paso, origen, resultado, detalle)
                SELECT :c, CAST(:p AS smallint), 'bot', 'enviando', CAST(:d AS text) FROM estado
                 WHERE vivas < :t AND NOT reciente
                ON CONFLICT DO NOTHING RETURNING id)
            SELECT (SELECT id FROM nueva) AS id, vivas, reciente FROM estado""",
        {"c": correo_normal(correo), "p": int(paso), "d": detalle, "corte": corte,
         "desde": desde, "t": int(tope)})
    fila = filas[0]
    if fila.get("id") is not None:
        return int(fila["id"]), None
    if fila.get("reciente"):
        return None, "contacto_reciente"
    return None, "sin_cupo" if int(fila["vivas"]) >= int(tope) else "ya_mandado"


@_os("invitaciones")
def invitaciones_marcar(id_: int, resultado: str, detalle: str | None = None) -> None:
    """'enviando' → 'enviado' o 'fallo:<código>'. Sin detalle conserva el que había."""
    ejecutar("UPDATE invitaciones_envios SET resultado = :r, detalle = COALESCE(:d, detalle) "
             "WHERE id = :i", {"r": resultado, "d": detalle, "i": int(id_)})


@_os("invitaciones")
def invitaciones_anotar(correo: str, paso: int, origen: str, resultado: str,
                        detalle: str | None = None) -> None:
    """Una fila suelta (el ensayo del bot, por ejemplo)."""
    ejecutar("INSERT INTO invitaciones_envios (correo, paso, origen, resultado, detalle) "
             "VALUES (:c, :p, :o, :r, :d)",
             {"c": correo_normal(correo), "p": int(paso), "o": origen, "r": resultado,
              "d": detalle})


@_os("invitaciones")
def invitaciones_anotar_manual(correo: str, reenviar: bool, detalle: str | None = None) -> int:
    """Lo que el dueño mandó con tools/usuarios.py. → el paso anotado.

    Alta nueva = paso 0. Reenvío = el siguiente al más alto ya mandado, sin pasar
    de 3 (una cuenta sin filas cuenta como paso 0, así que el primer reenvío es
    R1). Una sola sentencia: el agregado sin GROUP BY devuelve una fila aunque no
    haya ninguna."""
    filas = ejecutar(
        f"""INSERT INTO invitaciones_envios (correo, paso, origen, resultado, detalle)
            SELECT :c, CASE WHEN :r THEN LEAST(3, COALESCE(max(paso), 0) + 1) ELSE 0 END,
                   'manual', 'enviado', :d
              FROM invitaciones_envios
             WHERE correo = :c AND resultado IN {_VIVOS_INV}
            RETURNING paso""",
        {"c": correo_normal(correo), "r": bool(reenviar), "d": detalle})
    return int(filas[0]["paso"]) if filas else 0


@_os("invitaciones")
def invitaciones_anotar_historial(correo: str, paso: int, creado: str, detalle: str) -> bool:
    """El backfill de antes del bot. Idempotente: el paso 0 una sola vez por
    correo; los reenvíos, una vez por archivo (`detalle`), así que correr el
    historial dos veces no duplica nada. → True si escribió."""
    filas = ejecutar(
        """INSERT INTO invitaciones_envios (correo, paso, origen, resultado, detalle, creado)
           SELECT :c, :p, 'historial', 'enviado', :d, CAST(:t AS timestamptz)
            WHERE NOT EXISTS (
                SELECT 1 FROM invitaciones_envios
                 WHERE correo = :c AND paso = :p AND origen = 'historial'
                   AND (:p = 0 OR detalle = :d))
           RETURNING id""",
        {"c": correo_normal(correo), "p": int(paso), "d": detalle, "t": creado})
    return bool(filas)


# La página /acceso (server/acceso.py): la pide la propia persona, sin sesión.

@_os("invitaciones")
def invitaciones_contar_solicitud(ip_hash: str, corte: str, tope: int) -> int:
    """Cuántas solicitudes llevaba esta IP hoy ANTES de esta, y anota esta si aún
    cabe. Pasado el tope ya no se anota nada, y lo de antes del corte se borra de
    paso: de esta tabla no se usa más que lo de hoy. Dos sentencias que se solapen
    ven el mismo conteo, así que en un empate se cuela alguna de más: se acepta,
    porque el límite de API Gateway (1 por segundo, ráfaga 3) lo acota."""
    filas = ejecutar(
        """WITH previas AS (
               SELECT count(*) AS n FROM invitaciones_solicitudes
                WHERE ip_hash = :h AND creado >= CAST(:corte AS timestamptz)),
           viejas AS (
               DELETE FROM invitaciones_solicitudes WHERE creado < CAST(:corte AS timestamptz)),
           nueva AS (
               INSERT INTO invitaciones_solicitudes (ip_hash)
               SELECT :h FROM previas WHERE n < :t)
           SELECT n FROM previas""",
        {"h": ip_hash, "corte": corte, "t": int(tope)})
    return int(filas[0]["n"])


@_os("invitaciones")
def invitaciones_limpiar_solicitudes(corte: str) -> None:
    """Los hashes de IP de antes del corte, aunque nadie vuelva a pedir nada: sin
    esto, la última solicitud de una racha se quedaría guardada semanas."""
    ejecutar("DELETE FROM invitaciones_solicitudes WHERE creado < CAST(:corte AS timestamptz)",
             {"corte": corte})


@_os("invitaciones")
def invitaciones_gastado_desde(corte: str) -> int:
    """Lo que salió desde el corte, de cualquier origen (lo mismo que cuenta la
    tabla en `gastado_hoy`; la página no lee los pools: es una por visitante)."""
    filas = ejecutar(
        f"""SELECT count(*) AS n FROM invitaciones_envios
             WHERE resultado IN {_VIVOS_INV} AND creado >= CAST(:corte AS timestamptz)""",
        {"corte": corte})
    return int(filas[0]["n"])


@_os("invitaciones")
def invitaciones_envios_de(correo: str) -> list[dict]:
    """Las filas vivas de una persona, de cualquier origen."""
    return ejecutar(
        f"""SELECT id, correo, paso, origen, resultado,
                   (creado AT TIME ZONE 'UTC')::text AS creado
              FROM invitaciones_envios
             WHERE correo = :c AND resultado IN {_VIVOS_INV} ORDER BY id""",
        {"c": correo_normal(correo)})


@_os("invitaciones")
def invitaciones_estado_miembro(correo: str) -> str | None:
    """Su estado en cualquier export, no solo en el vigente. None si no aparece."""
    filas = ejecutar("SELECT estado FROM invitaciones_miembros WHERE correo = :c",
                     {"c": correo_normal(correo)})
    return filas[0]["estado"] if filas else None


@_os("invitaciones")
def invitaciones_reclamar_pagina(correo: str, paso: int, *, corte: str, tope: int,
                                 desde: str) -> int | None:
    """Anota 'enviando' ANTES de llamar a Cognito. → id de la fila, o None si en lo
    que se decidía se acabó el cupo o ya salió otro correo a esa persona. Las dos
    cosas se vuelven a mirar aquí, pero dos sentencias que se solapen no se ven
    entre sí: lo que impide de verdad que dos clics a la vez manden dos claves es el
    índice único `invitaciones_envios_pagina_dia`. El cupo sí se puede pasar por una
    o dos en un empate exacto. El índice del bot no estorba: solo mira origen = 'bot'."""
    filas = ejecutar(
        f"""INSERT INTO invitaciones_envios (correo, paso, origen, resultado)
            SELECT :c, CAST(:p AS smallint), 'pagina', 'enviando'
             WHERE (SELECT count(*) FROM invitaciones_envios
                     WHERE resultado IN {_VIVOS_INV}
                       AND creado >= CAST(:corte AS timestamptz)) < :t
               AND NOT EXISTS (
                   SELECT 1 FROM invitaciones_envios
                    WHERE correo = :c AND resultado IN {_VIVOS_INV}
                      AND creado >= CAST(:desde AS timestamptz))
            ON CONFLICT DO NOTHING RETURNING id""",
        {"c": correo_normal(correo), "p": int(paso), "corte": corte, "t": int(tope),
         "desde": desde})
    return int(filas[0]["id"]) if filas else None


# ---------------------------------------------------------------------------
# Guía de clases · S1 — el catálogo de clases (server/clases_admin_api.py)
#
# Cada cambio de `estado` es comparar-y-cambiar en UNA sentencia (`UPDATE … WHERE estado = … RETURNING`),
# el molde de coi_tomar: dos pestañas (o dos clics) no se pisan y el que llega segundo no recibe fila.
# Quien llama distingue «no existe» de «estado que no lo permite» con `clases_obtener`. Nada aquí toca
# S3, ni lee ni guarda el texto de ninguna transcripción. `video_key` viaja SOLO hacia el servidor: la
# vista pública de la clase (`_publica` del API) no la lleva.

class ClaseNumeroRepetido(Exception):
    """Ya hay otra clase VIVA con ese número (lo impone el índice parcial clases_vivas)."""


class ClaseIdRepetido(Exception):
    """El id al azar chocó con otro (1 en 4 000 millones): quien llama genera otro y reintenta."""


LIMITE_CLASES = 400      # filas por lista: la respuesta del Data API corta a 1 MiB (una fila pesa ~1 KB)

# Las fechas salen como el `::text` del servidor (UTC) y se formatean en Python (ver `_creado_iso`).
# ORDER BY siempre con la columna CALIFICADA (`clases.creado`): sin el nombre de la tabla se resolvería
# contra la columna de salida (el texto) y ordenaría por el texto.
_COLS_CLASE = """clases.id AS id, clases.numero AS numero, clases.titulo AS titulo,
    clases.resumen AS resumen, clases.grabada_en::text AS grabada_en, clases.origen AS origen,
    clases.video_key AS video_key, clases.nombre_original AS nombre_original, clases.liga AS liga,
    clases.bytes AS bytes, clases.duracion_s AS duracion_s, clases.estado AS estado,
    clases.error AS error, clases.publicada AS publicada, clases.indice_version AS indice_version,
    clases.indice_modelo AS indice_modelo, clases.trozos_n AS trozos_n,
    (clases.indexada_en AT TIME ZONE 'UTC')::text AS indexada_en,
    (clases.creado AT TIME ZONE 'UTC')::text AS creado,
    (clases.actualizado AT TIME ZONE 'UTC')::text AS actualizado,
    (clases.archivada_en AT TIME ZONE 'UTC')::text AS archivada_en, clases.subida_token AS subida_token"""


def _es_duplicado(err: Exception) -> bool:
    """¿Un índice único rechazó la sentencia? El Data API lo avisa en el texto del error y psycopg
    con su clase; en los dos casos aparece una de estas dos marcas."""
    texto = f"{type(err).__name__} {err}".lower()
    return "duplicate key" in texto or "uniqueviolation" in texto


def _clase(fila: dict) -> dict:
    f = dict(fila)
    f["numero"] = int(f["numero"])
    f["bytes"] = None if f.get("bytes") is None else int(f["bytes"])
    f["duracion_s"] = None if f.get("duracion_s") is None else float(f["duracion_s"])
    f["publicada"] = bool(f.get("publicada"))
    f["indice_version"] = int(f.get("indice_version") or 0)
    f["trozos_n"] = None if f.get("trozos_n") is None else int(f["trozos_n"])
    for campo in ("indexada_en", "creado", "actualizado", "archivada_en"):
        f[campo] = _creado_iso(f[campo]) if f.get(campo) else None
    return f


def _una_clase(filas: list[dict]) -> dict | None:
    return _clase(filas[0]) if filas else None


@_os("clases")
def clases_listar(archivadas: bool = False) -> list[dict]:
    """Las clases vivas por número, o —con `archivadas`— las archivadas, la más reciente primero.
    Hasta LIMITE_CLASES filas. Sin transcript ni texto de nadie."""
    if archivadas:
        donde, orden = "clases.archivada_en IS NOT NULL", "clases.archivada_en DESC, clases.numero, clases.id"
    else:
        donde, orden = "clases.archivada_en IS NULL", "clases.numero, clases.creado, clases.id"
    filas = ejecutar(f"SELECT {_COLS_CLASE} FROM clases WHERE {donde} ORDER BY {orden} LIMIT :n",
                     {"n": LIMITE_CLASES})
    return [_clase(f) for f in filas]


@_os("clases")
def clases_obtener(id_: str) -> dict | None:
    """Una clase (viva o archivada) o None."""
    return _una_clase(ejecutar(f"SELECT {_COLS_CLASE} FROM clases WHERE clases.id = :i", {"i": id_}))


@_os("clases")
def clases_crear(*, id_: str, clave: str, numero: int, titulo: str, resumen: str | None,
                 grabada_en: str | None, origen: str, liga: str | None,
                 creado_por: str) -> tuple[dict, bool]:
    """Crea una clase en `borrador`. Devuelve (clase, creada).

    UN INSERT … ON CONFLICT DO NOTHING (sin objetivo: cubre el id, la `clave` y el número entre vivas):
    - `clave` repetida (doble clic): devuelve la clase que ya existía con `creada=False`, aunque el
      segundo clic trajera otro título o número;
    - número de otra clase VIVA: ClaseNumeroRepetido;
    - el id al azar chocó: ClaseIdRepetido."""
    filas = ejecutar(
        f"""INSERT INTO clases (id, clave, numero, titulo, resumen, grabada_en, origen, liga, creado_por)
            VALUES (:id, :clave, :numero, :titulo, :resumen, :grabada::date, :origen, :liga, :por)
            ON CONFLICT DO NOTHING
            RETURNING {_COLS_CLASE}""",
        {"id": id_, "clave": clave, "numero": int(numero), "titulo": titulo, "resumen": resumen,
         "grabada": grabada_en, "origen": origen, "liga": liga, "por": creado_por})
    if filas:
        return _clase(filas[0]), True
    previo = ejecutar(f"SELECT {_COLS_CLASE} FROM clases WHERE clases.clave = :c", {"c": clave})
    if previo:
        return _clase(previo[0]), False
    if ejecutar("SELECT 1 AS x FROM clases WHERE numero = :n AND archivada_en IS NULL", {"n": int(numero)}):
        raise ClaseNumeroRepetido()
    raise ClaseIdRepetido()


_CAMPOS_EDITABLES = ("numero", "titulo", "resumen", "grabada_en", "liga")


@_os("clases")
def clases_editar(id_: str, cambios: dict) -> dict | None:
    """Cambia SOLO los campos que vienen en `cambios` (un valor None sí cuenta: borra el campo). Los
    valores llegan ya validados. None = no existe, está archivada o —si cambia el número— lo tiene otra
    clase viva (quien llama lo distingue con `clases_obtener`). ClaseNumeroRepetido si dos pestañas
    carreraron y el índice parcial rechazó a la segunda."""
    params: dict = {"id": id_}
    for campo in _CAMPOS_EDITABLES:
        params["s_" + campo] = campo in cambios
        params[campo] = cambios.get(campo)
    try:
        filas = ejecutar(
            f"""UPDATE clases SET
                    numero = CASE WHEN :s_numero THEN :numero::int ELSE numero END,
                    titulo = CASE WHEN :s_titulo THEN :titulo::text ELSE titulo END,
                    resumen = CASE WHEN :s_resumen THEN :resumen::text ELSE resumen END,
                    grabada_en = CASE WHEN :s_grabada_en THEN :grabada_en::date ELSE grabada_en END,
                    liga = CASE WHEN :s_liga THEN :liga::text ELSE liga END,
                    actualizado = now()
                 WHERE id = :id AND archivada_en IS NULL
                   AND (NOT :s_numero OR NOT EXISTS (
                        SELECT 1 FROM clases o
                         WHERE o.numero = :numero::int AND o.archivada_en IS NULL AND o.id <> :id))
                RETURNING {_COLS_CLASE}""", params)
    except Exception as err:  # noqa: BLE001 — solo el índice único es de la casa; lo demás sube
        if _es_duplicado(err):
            raise ClaseNumeroRepetido() from None
        raise
    return _una_clase(filas)


@_os("clases")
def clases_a_subiendo(id_: str, video_key: str, nombre_original: str | None,
                      bytes_declarados: int, token: str) -> dict | None:
    """borrador → subiendo, al darse la URL de subida. Solo una clase VIVA, de origen `archivo` y en
    `borrador`: de dos subidas a la vez gana una y la otra recibe None. Guarda la clave que decidió el
    servidor, los bytes que el navegador declaró (`confirmar` los compara con el HEAD de S3) y el
    `token` que identifica ESTA subida (lo fija la misma sentencia que cambia el estado)."""
    return _una_clase(ejecutar(
        f"""UPDATE clases
               SET estado = 'subiendo', video_key = :k, nombre_original = :n, bytes = :b,
                   subida_token = :t, duracion_s = NULL, error = NULL, actualizado = now()
             WHERE id = :id AND archivada_en IS NULL AND origen = 'archivo' AND estado = 'borrador'
            RETURNING {_COLS_CLASE}""",
        {"id": id_, "k": video_key, "n": nombre_original, "b": int(bytes_declarados), "t": token}))


@_os("clases")
def clases_cancelar(id_: str, token: str | None = None) -> dict | None:
    """subiendo → borrador. Olvida la clave, los bytes declarados, el nombre y el token; NO toca S3 (un
    PUT sin terminar no deja objeto, y uno terminado no se borra: el rol no puede). Con `token`, solo
    cancela si es el de la subida vigente (comparar-y-cambiar en la misma sentencia: la subida nueva
    de otra pestaña no se cancela desde la vieja); sin él, cancela cualquiera."""
    return _una_clase(ejecutar(
        f"""UPDATE clases
               SET estado = 'borrador', video_key = NULL, nombre_original = NULL, bytes = NULL,
                   subida_token = NULL, duracion_s = NULL, error = NULL, actualizado = now()
             WHERE id = :id AND archivada_en IS NULL AND estado = 'subiendo'
               AND (:t::text IS NULL OR subida_token = :t::text)
            RETURNING {_COLS_CLASE}""", {"id": id_, "t": token}))


@_os("clases")
def clases_confirmar(id_: str, video_key: str, bytes_declarados: int, bytes_reales: int,
                     nombre_original: str | None, token: str | None = None) -> dict | None:
    """subiendo → subido, tras el HEAD. Solo si la clase sigue en `subiendo` con la MISMA clave y los
    mismos bytes declarados que se compararon (si alguien canceló y volvió a pedir una subida en el
    medio, no hay fila) y —si viene `token`— con el de la subida vigente. `bytes` pasa a ser el real
    de S3 y el token se olvida."""
    return _una_clase(ejecutar(
        f"""UPDATE clases
               SET estado = 'subido', bytes = :real, nombre_original = COALESCE(:n, nombre_original),
                   subida_token = NULL, error = NULL, actualizado = now()
             WHERE id = :id AND archivada_en IS NULL AND origen = 'archivo' AND estado = 'subiendo'
               AND video_key = :k AND bytes = :declarados
               AND (:t::text IS NULL OR subida_token = :t::text)
            RETURNING {_COLS_CLASE}""",
        {"id": id_, "k": video_key, "declarados": int(bytes_declarados), "real": int(bytes_reales),
         "n": nombre_original, "t": token}))


@_os("clases")
def clases_medida(id_: str, video_key: str, duracion_s: float) -> dict | None:
    """Guarda la duración que midió ffprobe. Solo en `subido` y con la clave que se midió."""
    return _una_clase(ejecutar(
        f"""UPDATE clases SET duracion_s = :d, error = NULL, actualizado = now()
             WHERE id = :id AND archivada_en IS NULL AND estado = 'subido' AND video_key = :k
            RETURNING {_COLS_CLASE}""",
        {"id": id_, "k": video_key, "d": float(duracion_s)}))


@_os("clases")
def clases_medida_fallo(id_: str, video_key: str, texto: str) -> bool:
    """ffprobe no pudo: la clase sigue en `subido` con un aviso corto (`texto` lo pone el API; nunca
    una URL firmada ni el mensaje de un error)."""
    return bool(ejecutar(
        """UPDATE clases SET error = :e, actualizado = now()
            WHERE id = :id AND archivada_en IS NULL AND estado = 'subido' AND video_key = :k
            RETURNING id""", {"id": id_, "k": video_key, "e": texto}))


@_os("clases")
def clases_archivar(id_: str) -> bool:
    """Borrado SUAVE: pone `archivada_en` y nada más (no cambia `estado`, no toca S3). Idempotente:
    archivar una archivada conserva su fecha. False si la clase no existe."""
    return bool(ejecutar(
        """UPDATE clases SET archivada_en = COALESCE(archivada_en, now()), actualizado = now()
            WHERE id = :id RETURNING id""", {"id": id_}))


@_os("clases")
def clases_restaurar(id_: str) -> dict | None:
    """Limpia `archivada_en`; la clase vuelve con el estado que tenía. None si no existe, si no
    estaba archivada o si otra clase viva ya tomó su número (quien llama lo distingue)."""
    try:
        return _una_clase(ejecutar(
            f"""UPDATE clases SET archivada_en = NULL, actualizado = now()
                 WHERE id = :id AND archivada_en IS NOT NULL
                   AND NOT EXISTS (SELECT 1 FROM clases o
                                    WHERE o.numero = clases.numero AND o.archivada_en IS NULL)
                RETURNING {_COLS_CLASE}""", {"id": id_}))
    except Exception as err:  # noqa: BLE001
        if _es_duplicado(err):
            raise ClaseNumeroRepetido() from None
        raise
