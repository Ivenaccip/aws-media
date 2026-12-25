"""Los nombres físicos de cada entorno, en un solo lugar.

Decisión del 2026-09-24: dos entornos, `prod` y `dev`, y dev con su PROPIO
pool de Cognito. Este módulo es Python puro —no importa el CDK— para que los
tests que lo vigilan corran en cualquier parte, también en el primer paso del
CI, donde no está instalado `aws_cdk`.

LO QUE HAY QUE SABER ANTES DE TOCAR `PROD`

Cada valor de `PROD` es el nombre de algo que ya existe en la cuenta con datos
dentro. Cambiar uno no renombra nada: CloudFormation crea otro recurso y deja
el viejo atrás. Los que duelen:

  pool / dominio_cognito
      El pool lleva RETAIN: sobrevive huérfano con los usuarios dentro, pero el
      stack pasa a hablar con uno nuevo y vacío, el client_id cambia y las filas
      de `usuarios` y `monedero` quedan indexadas contra un pool al que la app
      ya no habla. Cambiar el prefijo del dominio REEMPLAZA el dominio (se lleva
      el Hosted UI y el branding de Managed Login, que vive fuera de
      CloudFormation). No hay rollback: hay una recuperación manual fea.
  ssm_env / ssm_usuarios
      No es un reemplazo, es una caída: la Lambda busca sus claves donde no
      están.
  maquina_producir
      Reemplaza la máquina de estados; las ejecuciones en curso se pierden.

Por eso `tests/test_entornos.py` fija estos valores literales: un cambio aquí
tiene que romper un test antes de llegar a un deploy.

LO QUE DEV NO COMPARTE CON PROD

Ningún nombre que sea único por cuenta y región (pool, dominio del Hosted UI,
máquina de estados) ni ningún prefijo de SSM: si dev compartiera los de prod,
los permisos de IAM de sus Lambdas alcanzarían las claves de producción. El
test lo comprueba campo por campo.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Entorno:
    nombre: str
    # Cognito
    pool: str
    dominio_cognito: str          # prefijo de <prefijo>.auth.<región>.amazoncognito.com
    # Parameter Store ("aws*" es prefijo reservado en SSM)
    ssm_env: str
    ssm_usuarios: str
    # Step Functions (el nombre es único por cuenta y región)
    maquina_producir: str
    # API Gateway (no es único, pero en la consola se distingue por él)
    api: str
    # Quién firma los correos del pool (invitación, recuperar contraseña).
    # None = el remitente de fábrica de Cognito, no-reply@verificationemail.com.
    # La DIRECCIÓN tiene que estar verificada en SES por separado (no basta con
    # el dominio: SES no admite envío delegado con una dirección que solo hereda
    # la verificación) y llevar la política de infra/ses-politica-remitente.json.
    # Las dos cosas viven fuera del CDK (las pone el dueño): sin ellas el deploy
    # del pool falla.
    # El pool sigue mandando con el correo integrado de Cognito: conserva el
    # tope de 50 correos al día (que es de la CUENTA: lo comparten prod y dev).
    # Dev usa la MISMA dirección porque es la única dirección verificada en SES
    # (la identidad del dominio no sirve como SourceArn): es un remitente, no
    # una liga, y el asunto de dev ya lleva «[dev] » delante.
    remitente_correo: str | None
    # El nombre público del producto: callbacks, logout y la liga del correo de
    # invitación. None = el entorno no tiene nombre propio y se entra por el
    # host execute-api.
    dominio_publico: str | None
    # RAG·4 — la tubería pública de /automatiza (cola y worker propios). Va
    # apagada en prod a propósito: aunque el código llegue a main, producción
    # no crea nada público hasta el encendido de RAG·30, que es cambiar este
    # False por True en PROD con su PR y su deploy, no un efecto secundario.
    # Tampoco SIRVE nada público (14-oct-2026): sin la cola, la Lambda del API
    # no recibe PUBLICO_QUEUE_URL, y pipeline/publico.py `publicado` lee eso
    # para dar 404 en /automatiza y /api/publico/* y servir las legales sin la
    # sección 14 (server/sin_automatiza/).
    publico: bool = False
    # RAG·7 — throttling de API Gateway, (peticiones por segundo sostenidas,
    # ráfaga). Es la red de último recurso: aguanta mientras los contadores de
    # la base (RAG·5/6) se enteran. None = sin throttling propio, que es como
    # sigue prod hasta RAG·30 (su template no cambia con esta tarjeta).
    # `throttle_etapa` cubre TODAS las rutas del entorno; `throttle_publico`
    # solo /api/publico/*, mucho más estrecho porque ahí entra internet abierto.
    # `throttle_acceso` solo POST /api/acceso/*: la página de «¿No puedes
    # entrar?» (server/acceso.py) es anónima y manda correo, y a diferencia de
    # lo público SÍ vive en prod desde ya. Es por entorno, no por visitante.
    throttle_etapa: tuple[int, int] | None = None
    throttle_publico: tuple[int, int] | None = None
    throttle_acceso: tuple[int, int] | None = None
    # RAG·17 — el almacén vectorial del RAG en S3 Vectors. El bucket y el
    # índice NO los crea el CDK (aws-cdk-lib 2.221 no trae el módulo): los
    # crea el dueño con `tools/vectores.py crear`, y así el índice sobrevive a
    # un `cdk destroy` y al cierre del 25-oct. El CDK solo le da al worker
    # público permiso de LEER este índice. None = el entorno no tiene RAG, que
    # es como sigue prod hasta RAG·30. El nombre del bucket es único por
    # cuenta y región, así que dev y prod nunca comparten uno.
    vectores_bucket: str | None = None
    vectores_indice: str | None = None
    # Capa 1 (decisión del 29-sep): el prefijo de SSM que carga el worker
    # PÚBLICO, aparte del de plataforma. Ahí van SOLO sus claves (la de Gemini
    # para /automatiza, con su propio tope de cuota), cada una nueva y nunca
    # reutilizada de /env. Las pone el dueño desde la consola de Parameter
    # Store, no tools/ssm_env.py (que sube el .env en bloque a /env). Tiene que
    # existir donde `publico` sea True: el CDK se niega a armar el worker sin él.
    ssm_publico: str | None = None
    # Con qué modelo se embebe el índice de arriba: «gemini» (el plan) o
    # «titan» (respaldo temporal por Bedrock, 30-sep) u «openai» (segundo
    # respaldo, 1-oct: Bedrock bloqueado en la cuenta). Va amarrado al índice:
    # cambiarlo es cambiar también `vectores_indice` (pipeline/vectores.py).
    embeddings: str | None = None
    # RAG·21 (encendido el 1-oct en dev): el armado real en vez del flujo de
    # mentira. Pone ARMADO_REAL=1 en la Lambda del API (modera con la clave
    # pública de OpenAI) y en el worker (arma con Claude). GASTA en cada
    # corrida: el freno es el tope de corridas (tools/automatiza.py tope).
    armado_real: bool = False
    # El modelo que arma (RAG_MODELO en el worker). Explícito para no heredar
    # en silencio el default de pipeline/claude_rag.py.
    rag_modelo: str | None = None
    # Fase 2 — el invitador (worker/invitador.py). El tope de 50 correos al día
    # es de la CUENTA, así que el invitador cuenta también lo que salió hoy del
    # OTRO pool: este es su id (el que Cognito le puso al crearlo; no se elige).
    # Solo prod lo lleva: el bot de prod corre solo cada mañana y una prueba en
    # dev le come cupo. Al revés no: dev no tiene por qué leer la lista de
    # usuarios de producción, y sus pruebas van a mano y a una lista blanca.
    # Si dev se tira y se recrea, su pool nace con otro id y hay que cambiarlo
    # aquí; mientras tanto el bot avisa en su resumen que no pudo leerlo.
    pool_cuota_compartida: str | None = None
    # Fuera de prod, el modo activo del invitador SOLO manda a estas direcciones
    # (exactas) o prefijos («ivenaccip+» cubre los alias del dueño). Lo demás se
    # anota como ensayo. En prod no aplica y va vacía.
    invitador_permitidos: tuple[str, ...] = ()
    # Migración a DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md). El prefijo de las 5
    # tablas del OS: «<prefijo>-miembros», «<prefijo>-actividad»… Lo crea el stack
    # `estado_os` y lo leen las Lambdas en OS_TABLAS. Es un nombre con datos dentro,
    # igual que el pool: cambiarlo crea tablas nuevas y vacías.
    tablas_os: str = ""
    # El interruptor del cambio (M4 en dev, M5 en prod): con True las Lambdas llevan
    # OS_BACKEND=dynamo y el invitador, COI, la biblioteca y las clases leen y escriben
    # en DynamoDB. Va en False hasta que la copia de Aurora (tools/aurora_a_dynamo.py)
    # esté hecha y comparada: encenderlo antes deja a todos con el estado vacío.
    os_dynamo: bool = False
    # OS·75/76: la app vieja (edición, MIX, pagos, el admin viejo y /automatiza),
    # que sigue en Aurora. Con False el CDK pone APP_VIEJA=apagada en la Lambda del
    # API y en los workers: sus rutas dan 410 sin tocar Aurora y los workers
    # descartan sus trabajos (server/app_vieja.py). No borra código ni recursos.
    # Prod la conserva encendida (regla del 9 dic: solo se despliega en dev).
    app_vieja: bool = True
    # OS·45: el monedero de créditos (Imagen, la Copiadora, competencia y clip cobran de él, y
    # el alta abona la cortesía). Con False el CDK pone CREDITOS_BACKEND=off y CREDITOS=apagados
    # en el API, los workers y el invitador: esas rutas dan 410 sin tocar Aurora, los workers
    # descartan sus trabajos y `tools/usuarios.py alta` deja el sub en `miembros` (DynamoDB) sin
    # abonar nada (server/app_vieja.py). Va después del índice de Imagen en S3 (OS·74). Prod lo
    # conserva (regla del 9 dic: solo se despliega en dev).
    creditos: bool = True
    # G3 · Grabaciones (docs/AULA-GRABACIONES.md): cola y worker propios que transcriben una clase,
    # la suben al RAG y a Loom y redactan su post. Con False no se crea nada y el API no recibe
    # GRABACIONES_COLA_URL: «procesar» responde 503 `procesar_apagado`. Necesita el OS en DynamoDB
    # (`tablas_os` y `os_dynamo`). Prod lo prendió el 21 dic 2026 (pidió el dueño: «el
    # procesamiento de grabaciones nuevas va en main»).
    grabaciones: bool = False
    # El índice de Pinecone del Aula (pipeline/buscador_pinecone.py). Dev y prod usan la MISMA clave
    # (el 21 dic 2026 el dueño copió la de dev a prod), así que el índice es lo que los separa: una
    # prueba en dev no sale en las respuestas de prod y «retirar» en dev no borra de prod. Prod se
    # queda con `aula-v1`, el que ya tiene las clases subidas con `tools/ingesta_aula.py`.
    pinecone_indice: str = "aula-v1"
    # «Pregúntale a la clase» redacta la respuesta (pedido del dueño, 24 dic 2026): la búsqueda trae
    # 20 fragmentos SIN rerank y el modelo de COI los lee y contesta con citas
    # (pipeline/aula_respuesta.py). Con True el CDK pone AULA_PREGUNTA_IA=1 en la Lambda del API, y
    # ya no hacen falta los umbrales de AULA_UMBRALES. Con False no pone nada y la pregunta sigue
    # como en v1. Se enciende por entorno con un PR, sin tocar SSM.
    pregunta_ia: bool = False
    # Guardar las preguntas de «Pregúntale a la clase» SIN NOMBRE 30 días, para mejorar las clases
    # (pedido del dueño, 24 dic 2026; pipeline/dynamo/preguntas_clase.py). Con True el CDK pone
    # AULA_GUARDA_PREGUNTAS=1 en la Lambda del API. El aviso de privacidad lo dice desde la
    # versión 2026-12-24: con un aviso anterior no se enciende. Solo vale con `pregunta_ia` (lo fija
    # `__post_init__`).
    guarda_preguntas: bool = False
    # OS·81 (M6): ¿el entorno todavía tiene Aurora? Con False el API, los jobs y el invitador no
    # reciben la base: sin DB_CLUSTER_ARN/DB_SECRET_ARN, sin STATE_BACKEND=postgres y sin permiso de
    # Data API, y la app de entorno no crea el stack de la base. Solo vale con la app vieja y los
    # créditos apagados y el OS en DynamoDB, que es todo lo que leía Aurora (lo fija `__post_init__`).
    # Prod la conserva (regla del 9 dic: solo se despliega en dev).
    aurora: bool = True
    # OS·48 (pedido del dueño, 11 dic 2026): el OS (os/dist) es la página principal. Con True el
    # CDK pone OS_PRINCIPAL=1 en la Lambda del API: «/» sirve el OS, y /os/ y /estudio/ llevan ahí
    # (server/os_web.py). La portada y las pantallas de adentro del Estudio no se borran. Dev la
    # prendió el 11 dic; prod, el 18 dic 2026, ya con OS·72, OS·40 y el aviso de privacidad.
    os_principal: bool = False

    def __post_init__(self) -> None:
        if self.guarda_preguntas and not self.pregunta_ia:
            raise ValueError(f"{self.nombre}: guarda_preguntas solo vale con pregunta_ia=True")
        if not self.aurora and (self.app_vieja or self.creditos or not self.os_dynamo):
            raise ValueError(
                f"{self.nombre}: sin Aurora (aurora=False) hace falta app_vieja=False, "
                "creditos=False y os_dynamo=True; si no, algo vivo seguiría leyendo la base")

    @property
    def es_prod(self) -> bool:
        return self.nombre == "prod"


PROD = Entorno(
    nombre="prod",
    pool="aws-media-users",
    dominio_cognito="media-ivenaccip",
    ssm_env="/media-ivenaccip/env",
    ssm_usuarios="/media-ivenaccip/usuarios",
    maquina_producir="aws-media-producir",
    api="aws-media",
    remitente_correo="hola@irremplazables.xyz",
    dominio_publico="https://irremplazables.xyz",
    pool_cuota_compartida="us-east-1_XChDzHHjw",   # el pool de dev
    throttle_acceso=(1, 3),
    tablas_os="aws-media-os",
    # M5 (OS·72, lo pidió el dueño el 16 dic 2026). Mueve SOLO lo del OS (invitador, COI,
    # biblioteca y clases): el editor, los créditos y MIX siguen en Aurora, que sigue prendida.
    # Este cambio solo toca aws-media-api (OS_BACKEND=dynamo en el API y el invitador). Se
    # despliega en la ventana, DESPUÉS de `tools/invitaciones.py modo apagado --tope 0` y de
    # `tools/aurora_a_dynamo.py --entorno prod --ejecutar` con su «Comprobado»: desplegarlo
    # antes deja a todos con el estado vacío. Fusionarlo no cambia prod; el deploy sí.
    os_dynamo=True,
    # OS·48 en prod (lo pidió el dueño el 18 dic 2026, después del deploy de OS·40 y del aviso
    # 2026-12-17): «/» sirve el OS, y /os/ y /estudio/ llevan ahí. Solo pone OS_PRINCIPAL=1 en la
    # Lambda del API (aws-media-api); las pantallas de adentro del Estudio siguen igual.
    # Fusionarlo no cambia prod; el deploy sí.
    os_principal=True,
    # Grabaciones en prod (lo pidió el dueño el 21 dic 2026). Crea la cola y el worker en
    # aws-media-jobs y le pasa la cola al API. Las claves de Loom y Pinecone ya están en
    # /media-ivenaccip/env (las copió el dueño de dev ese día).
    grabaciones=True,
    # «Pregúntale a la clase» en prod (lo pidió el dueño el 24 dic 2026, después de probarla en dev):
    # contesta con los fragmentos de aula-v1 y guarda las preguntas sin nombre 30 días. Va junto con
    # el aviso de privacidad 2026-12-24, que se anuncia en la comunidad ANTES del deploy (sección 12).
    # Fusionarlo no cambia prod; el deploy sí.
    pregunta_ia=True,
    guarda_preguntas=True,
)

# Sin dominio público a propósito: con el de prod, el correo de invitación de
# dev mandaría a la gente a irremplazables.xyz y sus callbacks de Cognito
# apuntarían a producción. Dev se usa por su execute-api y por localhost.
DEV = Entorno(
    nombre="dev",
    pool="aws-media-users-dev",
    dominio_cognito="media-ivenaccip-dev",
    ssm_env="/media-ivenaccip-dev/env",
    ssm_usuarios="/media-ivenaccip-dev/usuarios",
    maquina_producir="aws-media-producir-dev",
    api="aws-media-dev",
    remitente_correo="hola@irremplazables.xyz",
    dominio_publico=None,
    publico=True,
    # Holgado para el estudio (una pantalla pide decenas de archivos de golpe)
    # y estrecho para lo público: provisionales hasta que RAG·28 diga cuánta
    # gente viene.
    throttle_etapa=(50, 100),
    throttle_publico=(5, 10),
    throttle_acceso=(1, 3),
    # «aws*» está reservado en S3 Vectors (como en SSM): el 29-sep
    # `aws-media-vectores-dev` devolvió «The requested bucket name is reserved».
    vectores_bucket="media-ivenaccip-vectores-dev",
    # el sufijo es la versión del corpus: reindexar con otro modelo de
    # embeddings o con otro troceado es un índice NUEVO, nunca pisar este.
    # RESPALDO TEMPORAL (30-sep): Google no acepta aún la tarjeta, así que dev
    # usa Titan V2 por Bedrock en su propio índice. Al volver a Gemini:
    # vectores_indice="n8n-docs-v1" y embeddings="gemini" (ese índice sigue ahí).
    # SEGUNDO RESPALDO (1-oct): Bedrock dio «Error 002» (bloqueo de la cuenta,
    # caso con AWS Support), así que dev pasa a OpenAI. Si Bedrock se libera
    # antes que Google: vectores_indice="n8n-docs-titan-v1" y embeddings="titan".
    vectores_indice="n8n-docs-openai-v1",
    embeddings="openai",
    ssm_publico="/media-ivenaccip-dev/publico",
    # Tope acordado con el dueño: 20 corridas al día en dev.
    armado_real=True,
    # PROVISIONAL hasta el eval de 50 corridas (RAG·26): Opus 5.5 es el default
    # de pipeline/claude_rag.py; se fija aquí para que cambiarlo sea una línea.
    rag_modelo="claude-opus-5-5",
    # las pruebas del invitador en dev: solo el dueño y sus alias
    invitador_permitidos=("ivenaccip@gmail.com", "ivenaccip+"),
    tablas_os="aws-media-os-dev",
    # M4 (7 dic 2026): el ensayo de la copia en dev cuadró (26 filas). Se enciende con el
    # deploy de aws-media-api-dev, DESPUÉS de `tools/aurora_a_dynamo.py --entorno dev
    # --ejecutar` y con una imagen que ya traiga pipeline/dynamo/.
    os_dynamo=True,
    app_vieja=False,
    # OS·45 (9 dic 2026): el índice de Imagen en S3 (OS·74) ya se corrió en dev.
    creditos=False,
    grabaciones=True,
    # Su propio índice de Pinecone desde el 21 dic 2026 (prod se quedó con `aula-v1`). Hay que
    # crearlo y llenarlo una vez: `PINECONE_INDICE=aula-dev python tools/ingesta_aula.py
    # crear-indice --confirmar` y luego `subir --confirmar`.
    pinecone_indice="aula-dev",
    # La respuesta redactada, para que el dueño la pruebe en dev (24 dic 2026). Prod sigue en v1.
    pregunta_ia=True,
    # Las preguntas se guardan sin nombre 30 días (24 dic 2026). Prod no: falta el aviso nuevo.
    guarda_preguntas=True,
    # OS·48 (11 dic 2026): el OS es la principal en dev; «/» deja de ser la portada del Estudio.
    os_principal=True,
    # OS·81 (E3b, 10 dic 2026): respaldo de las 26 tablas en S3 VERIFICADO el 9 dic. En dev no hay
    # espera (OS·80 va solo con prod: el dueño es el único usuario de dev).
    aurora=False,
)
