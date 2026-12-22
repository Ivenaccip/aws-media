"""C1 — API viva: la app completa (f1/e1/APIs) servida por Lambda contenedor
detrás de API Gateway HTTP. M2: el login se EXIGE — la app (server/auth.py)
valida el id_token del pool en /api/* y /editor/* usando las envs COGNITO_*
que se cablean aquí. La exigencia vive en la app y no en un authorizer del
gateway a propósito: los <img>/<audio> piden /api/.../archivo/... sin header
Authorization (viajan con cookie) y el authorizer solo lee headers."""
import aws_cdk as cdk
from aws_cdk import (
    Duration, Stack,
    aws_apigatewayv2 as apigwv2,
    aws_apigatewayv2_integrations as apigw_int,
    aws_cognito as cognito,
    aws_ecr as ecr,
    aws_events as events,
    aws_events_targets as targets,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_lambda_destinations as destinos,
    aws_logs as logs,
    aws_s3 as s3,
    aws_sns as sns,
    aws_sqs as sqs,
    aws_stepfunctions as sfn,
)
from constructs import Construct

from entornos import PROD, Entorno
from stacks.aurora import Aurora, dar_acceso, exigir_coherencia, variables
from stacks.estado_os import ACCIONES_OS, arns_de_tablas

# El nombre público del producto. Vive en una constante y no cableado en tres
# f-strings porque aparece en tres sitios que TIENEN que decir lo mismo: los
# callbacks de Cognito, los logout y la liga del correo de invitación. Si uno se
# queda atrás, el síntoma es un `redirect_mismatch` del Hosted UI que no apunta
# a ningún lado.
#
# El dominio personalizado de API Gateway que sirve este nombre NO se declara
# aquí: vive en el stack aislado `aws-media-dominio` (stacks/dominio.py), porque
# cada synth de infra/app.py re-fija el ImageUri de las Lambdas al digest de
# `:latest` y un `cdk deploy aws-media-api` arrastra además a aws-media-db,
# aws-media-media y aws-media-jobs.
#
# El valor vive en infra/entornos.py (PROD.dominio_publico); dev no tiene.
DOMINIO_PUBLICO = PROD.dominio_publico

# El tópico de las alarmas (stacks/alertas.py, `topic_name`). Es de la cuenta,
# no de un entorno: el resumen del invitador de dev llega al mismo buzón con
# «[dev]» en el asunto.
TOPICO_ALERTAS = "aws-media-alertas"


class ApiStack(Stack):
    def __init__(self, scope: Construct, id_: str, *,
                 cluster: Aurora | None, media_bucket: s3.Bucket,
                 cdn_domain: str, jobs_queue: sqs.Queue,
                 producir_sm: sfn.StateMachine, image_ref: str = "latest",
                 entorno: Entorno = PROD, cola_publica: sqs.IQueue | None = None,
                 cola_grabaciones: sqs.IQueue | None = None,
                 cola_skool_fotos: sqs.IQueue | None = None,
                 **kwargs) -> None:
        super().__init__(scope, id_, **kwargs)
        # Todos los nombres físicos salen de `entorno`. El default es PROD y
        # reproduce los nombres de hoy; pasar DEV a ESTE stack (el vivo) no
        # lo convierte en dev: le cambia el pool por uno vacío. Ver
        # infra/entornos.py y tests/test_entornos.py.
        e = entorno

        # OS·77: `cluster` es el clúster (prod) o sus dos ARN como texto (stacks/aurora.py),
        # para que este stack no importe nada de la base. OS·81: `None` donde el entorno ya
        # no tiene Aurora (`aurora=False`): ninguna Lambda recibe la base ni su permiso.
        exigir_coherencia(cluster, not e.aurora, "ApiStack")
        repo = ecr.Repository.from_repository_name(self, "Repo", "aws-media")
        fn = lambda_.DockerImageFunction(
            self, "Api",
            # image_ref = digest resuelto en app.py (nunca el tag "latest":
            # CloudFormation no ve cambios en esa cadena y no actualiza el código)
            code=lambda_.DockerImageCode.from_ecr(
                repo, tag_or_digest=image_ref,
                entrypoint=["/usr/local/bin/python", "-m", "awslambdaric"],
                cmd=["server.lambda_handler.handler"],
            ),
            memory_size=1536,
            timeout=Duration.seconds(29),   # API Gateway corta a los 30 s
            # C6: retención corta — el log group auto-creado vive para siempre
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "MEDIA_ROOT": "/data",       # horneado vacío en la imagen (C3 lo lleva a S3)
                "PYTHONIOENCODING": "utf-8",
                "HOME": "/tmp",              # único directorio escribible en Lambda
                # C2: la verdad de los proyectos vive en Aurora vía Data API
                # (STATE_BACKEND, DB_*; nada sin Aurora, OS·81); el workdir cae en
                # /tmp (artefactos efímeros hasta C3/S3).
                **variables(cluster),
                "WORK_DIR": "/tmp/work",
                # C3: subidas prefirmadas a S3, servidas por CloudFront
                "MEDIA_BUCKET": media_bucket.bucket_name,
                "CDN_BASE": f"https://{cdn_domain}",
                # C4: preparar → SQS, producir → Step Functions; claves en SSM
                "JOBS_BACKEND": "aws",
                "JOBS_QUEUE_URL": jobs_queue.queue_url,
                "PRODUCIR_SM_ARN": producir_sm.state_machine_arn,
                "SSM_ENV_PREFIX": e.ssm_env,   # "aws*" reservado en SSM
                # C5: monedero de créditos (gates 402 en crear/producir)
                "CREDITOS_BACKEND": "postgres",
                "SSM_USUARIOS_PREFIX": e.ssm_usuarios,
                # M10: los prompts se sirven desde Langfuse (label production)
                # con fallback a los .md de la imagen; sin este flag (dev
                # local, tests) siempre se leen los .md del repo.
                "LANGFUSE_PROMPTS": "1",
            },
            # La regla single-worker se protege aquí cuando la cuota de la
            # cuenta lo permita (las cuentas nuevas traen 10 concurrentes y
            # reservar 1 rompe el mínimo no-reservado; aumento ya solicitado).
            # En C1 no hay estado que proteger: FS de solo lectura y sin datos.
        )

        dar_acceso(cluster, fn)   # rds-data + leer el secreto del clúster
        self._estado_os(fn, e)              # las 5 tablas del OS en DynamoDB
        # presign PUT + head_object; SIN delete a propósito (las versiones no se borran)
        media_bucket.grant_put(fn)
        media_bucket.grant_read(fn)
        jobs_queue.grant_send_messages(fn)
        # El índice de Pinecone del entorno («Pregúntale a la clase» busca ahí).
        fn.add_environment("PINECONE_INDICE", e.pinecone_indice)
        # G3 · Grabaciones: con la cola, «procesar», «aprobar» y «retirar» le avisan al worker. Sin
        # ella, procesar responde 503 procesar_apagado. Solo enviar.
        if cola_grabaciones is not None:
            fn.add_environment("GRABACIONES_COLA_URL", cola_grabaciones.queue_url)
            cola_grabaciones.grant_send_messages(fn)
        # Fotos de Skool: con la cola, un alta pide la foto de quien entró y el buscador de Entrar la
        # enseña (FOTOS_BUSCADOR). Solo enviar; la sesión de Skool no la lee el API.
        if cola_skool_fotos is not None:
            fn.add_environment("SKOOL_FOTOS_COLA_URL", cola_skool_fotos.queue_url)
            fn.add_environment("FOTOS_BUSCADOR", "1")
            cola_skool_fotos.grant_send_messages(fn)
        # RAG·4: /api/publico/* encola en SU cola, nunca en la de pago. Solo
        # enviar: quien consume es el worker público.
        if cola_publica is not None:
            fn.add_environment("PUBLICO_QUEUE_URL", cola_publica.queue_url)
            cola_publica.grant_send_messages(fn)
            # RAG·21 + capa 1: con el armado real, /api/publico/corridas modera
            # cada petición, y lo paga la clave de OpenAI de /publico/, no la
            # de plataforma de /env. Solo ESE parámetro, solo leerlo.
            if e.armado_real:
                param = f"{e.ssm_publico}/OPENAI_API_KEY"
                fn.add_environment("ARMADO_REAL", "1")
                fn.add_environment("SSM_OPENAI_PUBLICO", param)
                fn.add_to_role_policy(iam.PolicyStatement(
                    actions=["ssm:GetParameter"],
                    resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{param}"]))
        producir_sm.grant_start_execution(fn)
        # M23 · D (prerrequisito): el freno de capacidad cuenta las ejecuciones
        # vivas antes de arrancar otra (pipeline/jobs.py `_hay_sitio`). Sin este
        # permiso el conteo revienta y el freno falla ABIERTO — que es lo que
        # debe hacer, pero entonces no frena nada y solo se ve en los logs.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["states:ListExecutions"],
            resources=[producir_sm.state_machine_arn]))
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
            resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{e.ssm_env}*",
                       f"arn:aws:ssm:{self.region}:{self.account}:parameter{e.ssm_usuarios}*"]))
        # M23 C: el usuario conecta y quita SU clave de Blotato desde la web
        # (server/blotato_api.py). Solo ese nombre: la API no puede escribir
        # la CLAUDE_API_KEY de nadie ni las claves de plataforma. El cifrado
        # usa la llave administrada aws/ssm, que ya permite a la cuenta usarla
        # a través de SSM (igual que el GetParameter de arriba).
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:PutParameter", "ssm:DeleteParameter"],
            resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter"
                       f"{e.ssm_usuarios}/*/BLOTATO_API_KEY"]))
        # dashboard admin: horas-ACU reales de Aurora del mes (las métricas de
        # CloudWatch no soportan permisos por recurso — solo lectura)
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["cloudwatch:GetMetricStatistics"], resources=["*"]))

        integracion = apigw_int.HttpLambdaIntegration("Fn", fn)
        http_api = apigwv2.HttpApi(
            self, "HttpApi", api_name=e.api,
            default_integration=integracion,
        )
        self._throttling(http_api, integracion, e)

        # Sin dominio propio (dev), la liga de la invitación y los callbacks
        # van al execute-api de ESTE stack: nunca a los de producción.
        entrada = e.dominio_publico or http_api.api_endpoint
        pool = cognito.UserPool(
            self, "Users", user_pool_name=e.pool,
            # Protección de borrado SOLO en producción, y en el template a
            # propósito: puesta a mano desde la consola no viaja en él, así que
            # no había forma de saber si sobrevivía al siguiente update del
            # stack. Aquí la gobierna CloudFormation y la respuesta es sí.
            # Dev la lleva apagada porque un entorno de pruebas tiene que poder
            # tirarse: con ACTIVE, `cdk destroy` del stack de dev falla y hay
            # que ir a apagarla a mano antes de poder borrar nada.
            deletion_protection=e.es_prod,
            self_sign_up_enabled=False,      # alta manual mientras es piloto
            sign_in_aliases=cognito.SignInAliases(email=True),
            # El correo del código de «¿Olvidaste tu contraseña?»: Cognito usa para
            # el reseteo la plantilla de código de verificación. Sin esto sale la
            # de fábrica, en inglés: «The verification code to your new account».
            user_verification=cognito.UserVerificationConfig(
                email_style=cognito.VerificationEmailStyle.CODE,
                email_subject=("" if e.es_prod else f"[{e.nombre}] ")
                + "Tu código de Irremplazables",
                email_body=(
                    "<p>Hola:</p>"
                    "<p>Tu código es: <b>{####}</b></p>"
                    "<p>Escríbelo en la pantalla donde lo pediste para crear tu "
                    "contraseña nueva. Si no lo pediste, ignora este correo: tu "
                    "contraseña sigue igual.</p>"
                ),
            ),
            # M2: el email que dispara tools/usuarios.py alta — {username} y
            # {####} los rellena Cognito (correo y contraseña provisional).
            # Fase 2: este MISMO texto es la invitación y cada recordatorio del
            # invitador (un recordatorio es un RESEND con clave nueva). Con
            # COGNITO_DEFAULT el trigger «Custom message» no puede cambiar el
            # texto —Cognito rechaza el AdminCreateUser entero—, así que tiene
            # que servir para las dos cosas: por eso dice que la clave dura 7
            # días y que, si ya le habíamos escrito, la de este correo
            # reemplaza a la anterior. Textos por paso esperan a SES producción.
            user_invitation=cognito.UserInvitationConfig(
                email_subject=("" if e.es_prod else f"[{e.nombre}] ")
                + "Tu acceso a Irremplazables",
                email_body=(
                    "<p>Hola:</p>"
                    "<p>Este es tu acceso a Irremplazables. Entra aquí:<br>"
                    # La invitación manda al nombre propio, no al execute-api.
                    # ORDEN OBLIGATORIO: este texto solo cambia con un deploy, y
                    # ese deploy va DESPUÉS de que irremplazables.xyz resuelva y
                    # conteste 200 — si no, el correo invita a un dominio que no
                    # existe. Las invitaciones ya enviadas siguen apuntando al
                    # execute-api, que sigue vivo y sirviendo.
                    f'<a href="{entrada}">{entrada}</a></p>'
                    "<p>Correo: <b>{username}</b><br>"
                    "Contraseña provisional: <b>{####}</b></p>"
                    "<p>Al entrar te pedirá cambiar la contraseña por una "
                    "tuya. La contraseña provisional dura 7 días. Si ya te "
                    "habíamos escrito antes, usa la de este correo: reemplaza "
                    "a la anterior.</p>"
                    # la página de server/acceso.py: Cognito no deja usar «¿Olvidaste
                    # tu contraseña?» a quien nunca entró
                    f'<p>Si se te vence, pide otra aquí: <a href="{entrada}/acceso">'
                    f'{entrada}/acceso</a></p>'
                    "<p>Un aviso: la primera carga puede tardar un poco "
                    "(alrededor de un minuto) mientras despierta el servidor "
                    "— si algo no aparece, espera unos segundos y recarga la "
                    "página.</p>"
                ),
            ),
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        # Remitente propio SIN cambiar de servicio de envío. `UserPoolEmail`
        # del CDK solo ofrece dos caminos: with_cognito (no deja poner el
        # remitente) y with_ses (EmailSendingAccount=DEVELOPER, que con SES en
        # el sandbox solo entrega a direcciones verificadas: dejaría de llegar
        # la invitación a todo el mundo). El punto medio existe en Cognito pero
        # no en el construct de alto nivel, así que va por el recurso L1:
        # COGNITO_DEFAULT + la identidad de SES como remitente. Cognito necesita
        # permiso sobre esa identidad (infra/ses-politica-remitente.json, fuera
        # del CDK): sin él este update falla y CloudFormation lo deshace.
        # Dos cosas medidas el 7-oct contra la API, que la guía no deja claras:
        # con COGNITO_DEFAULT el campo From se rechaza («Cannot configure From
        # email address for default email configuration»), y el SourceArn tiene
        # que ser el de la DIRECCIÓN: con el del dominio responde «Invalid FROM
        # email address ARN». El remitente es la dirección de ese ARN.
        if e.remitente_correo:
            pool.node.default_child.email_configuration = (
                cognito.CfnUserPool.EmailConfigurationProperty(
                    email_sending_account="COGNITO_DEFAULT",
                    source_arn=(f"arn:aws:ses:{self.region}:{self.account}"
                                f":identity/{e.remitente_correo}"),
                ))
        origenes = ([e.dominio_publico] if e.dominio_publico else []) + [
            http_api.api_endpoint, "http://localhost:8011"]
        client = pool.add_client(
            "web",
            # OS·40: el OS entra con la contraseña desde su propia pantalla (server/os_entrar_api.py,
            # AdminInitiateAuth). Los otros tres son los de fábrica de Cognito cuando no se fija
            # ninguno: se dicen aquí para no quitarle nada al Hosted UI. Cambiar los flujos no
            # reemplaza el cliente (su id sigue igual).
            auth_flows=cognito.AuthFlow(admin_user_password=True, user_srp=True, custom=True),
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(authorization_code_grant=True),
                scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL],
                # M2: el Hosted UI vuelve a callback.html (PKCE, sin secret);
                # localhost habilita probar el flujo con el server de dev
                #
                # Las TRES conviven a propósito. static/auth.js:37 y
                # static/callback.html:27 arman el redirect_uri con
                # location.origin + "/callback.html", así que esta lista tiene
                # que cubrir CADA origen desde el que alguien pueda entrar: el
                # nombre propio, el execute-api (donde están los usuarios que ya
                # tienen su liga) y localhost:8011. Quitar el execute-api de
                # aquí es exactamente lo que los deja fuera.
                callback_urls=[f"{o}/callback.html" for o in origenes],
                logout_urls=[f"{o}/" for o in origenes],
            ),
        )
        # ojo: los prefijos de dominio Cognito no admiten la palabra reservada "aws"
        # Managed Login (v2): el branding con la paleta del producto vive FUERA
        # de CloudFormation (create-managed-login-branding / editor de la
        # consola) — aquí solo se fija la versión para que un deploy no
        # regrese el dominio al Hosted UI clásico.
        pool.add_domain("Domain", cognito_domain=cognito.CognitoDomainOptions(
            domain_prefix=e.dominio_cognito),
            managed_login_version=cognito.ManagedLoginVersion.NEWER_MANAGED_LOGIN)

        # M6: el dashboard admin exige pertenecer a este grupo (el id_token lo
        # trae en cognito:groups); miembros por CLI: tools/usuarios.py admin
        cognito.CfnUserPoolGroup(
            self, "AdminGroup", user_pool_id=pool.user_pool_id,
            group_name="admin",
            description="Acceso al dashboard de costes (/admin.html)")

        # M2: con estas envs presentes, server/auth.py exige el JWT
        fn.add_environment("COGNITO_POOL_ID", pool.user_pool_id)
        fn.add_environment("COGNITO_CLIENT_ID", client.user_pool_client_id)
        # Fase 2: la página /acceso reenvía la clave provisional (server/acceso.py).
        # Solo ESTE pool. AdminCreateUser es lo que hay para el RESEND; quien se
        # asegura de que /acceso nunca cree una cuenta es el código y tests/test_acceso.py.
        # OS·40 sí crea cuentas con él (server/os_entrar_api.py, después del código).
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["cognito-idp:AdminGetUser", "cognito-idp:AdminCreateUser"],
            resources=[pool.user_pool_arn]))
        # OS·40: entrar al OS sin el Hosted UI (server/os_entrar_api.py). Crea la cuenta que falte
        # con el AdminCreateUser de arriba (SUPPRESS: sin el correo de Cognito), le pone la
        # contraseña que la persona escribió tras su código y entra con ella. Solo ESTE pool.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["cognito-idp:AdminInitiateAuth", "cognito-idp:AdminSetUserPassword"],
            resources=[pool.user_pool_arn]))
        # A quién le puede llegar el código: en prod a todos; fuera de prod solo a la lista blanca
        # del invitador. Sin ninguna de las dos, a nadie (pipeline/entrar.py `a_quien`).
        if e.es_prod:
            fn.add_environment("ENTRAR_A_TODOS", "1")
        else:
            fn.add_environment("ENTRAR_PERMITIDOS", ",".join(e.invitador_permitidos))
        # Bajas de Skool: «Suspender» y «Reactivar» del panel (server/miembros_admin_api.py, solo
        # admin). Lo mismo que `tools/usuarios.py suspender|reactivar`, en ESTE pool.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["cognito-idp:AdminDisableUser", "cognito-idp:AdminEnableUser",
                     "cognito-idp:AdminUserGlobalSignOut"],
            resources=[pool.user_pool_arn]))
        # Cadena armada y no el recurso del dominio (así era antes y así se
        # queda: cambiarlo movería el template de prod). Sale del MISMO campo
        # que el domain_prefix de arriba: si solo se parametrizara aquel, dev
        # mandaría a su gente al Hosted UI de producción y «funcionaría».
        fn.add_environment(
            "COGNITO_DOMINIO",
            f"{e.dominio_cognito}.auth.{self.region}.amazoncognito.com")

        # UI·18 (dev): las URLs viejas mandan a las pantallas nuevas en dev,
        # sin tocar las etapas de server/migracion.py (esas llegan a main con
        # el código). Solo fuera de prod: el template de prod no cambia.
        if not e.es_prod:
            fn.add_environment("UI_ETAPA_MINIMA", "todos")
        # OS·75/76: la app vieja apagada en este entorno (server/app_vieja.py).
        if not e.app_vieja:
            fn.add_environment("APP_VIEJA", "apagada")
        # OS·48: el OS es la página principal en este entorno (server/os_web.py).
        if e.os_principal:
            fn.add_environment("OS_PRINCIPAL", "1")
        # OS·45: el monedero apagado (server/app_vieja.py, rutas de créditos en 410).
        if not e.creditos:
            fn.add_environment("CREDITOS_BACKEND", "off")
            fn.add_environment("CREDITOS", "apagados")

        invitador = self._invitador(repo, image_ref, cluster, pool, e)

        cdk.CfnOutput(self, "ApiUrl", value=http_api.api_endpoint)
        # en dev no hay reloj: se dispara a mano con este nombre (docs/OPERACION.md)
        cdk.CfnOutput(self, "InvitadorNombre", value=invitador.function_name)
        # El nombre propio al lado del técnico, para que el output del deploy
        # diga las dos verdades: por dónde entra la gente y por dónde sigue
        # entrando quien tenga la liga vieja.
        if e.dominio_publico:
            cdk.CfnOutput(self, "DominioPublico", value=e.dominio_publico)
        cdk.CfnOutput(self, "UserPoolId", value=pool.user_pool_id)
        cdk.CfnOutput(self, "UserPoolClientId", value=client.user_pool_client_id)

    def _estado_os(self, fn: lambda_.Function, e: Entorno) -> None:
        """Migración a DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md): el prefijo de las 5
        tablas del OS y permiso sobre ESAS, por nombre (stacks/estado_os.py no exporta
        nada, así que este stack no depende de aquel). OS_BACKEND=dynamo solo cuando el
        entorno ya hizo el cambio (`os_dynamo`, M4/M5); mientras, las tablas existen y la
        app sigue en Aurora."""
        if not e.tablas_os:
            return
        fn.add_environment("OS_TABLAS", e.tablas_os)
        if e.os_dynamo:
            fn.add_environment("OS_BACKEND", "dynamo")
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=ACCIONES_OS,
            resources=arns_de_tablas(self.region, self.account, e.tablas_os)))

    def _invitador(self, repo, image_ref: str, cluster: Aurora | None,
                   pool: cognito.UserPool, e: Entorno) -> lambda_.DockerImageFunction:
        """Fase 2 — el bot de invitaciones y recordatorios (worker/invitador.py).

        Vive en ESTE stack y no en JobsStack porque aquí está el pool, y ApiStack
        ya depende de Jobs: al revés sería un ciclo. Misma imagen y mismo patrón
        que las demás Lambdas, con los permisos más cortos posibles: la base por
        Data API (alta() escribe `usuarios` y abona la cortesía), crear y leer
        usuarios de SU pool, y publicar el resumen en el tópico de alertas.

        Nada reintenta. Un reintento de la Lambda o de EventBridge a media
        corrida volvería a recorrer la lista: el índice único de
        invitaciones_envios lo frenaría, pero el índice es la red, no el plan."""
        fn = lambda_.DockerImageFunction(
            self, "Invitador",
            code=lambda_.DockerImageCode.from_ecr(
                repo, tag_or_digest=image_ref,
                entrypoint=["/usr/local/bin/python", "-m", "awslambdaric"],
                cmd=["worker.invitador.handler"],
            ),
            memory_size=1024,
            # 40 correos con medio segundo entre uno y otro son ~1 min; 5 de holgura
            timeout=Duration.minutes(5),
            # una corrida a la vez: dos en paralelo leerían el mismo cupo libre
            reserved_concurrent_executions=1,
            retry_attempts=0,                # invocación asíncrona: sin reintentos
            # Si la corrida truena (la base, un timeout, un import), el evento va
            # al tópico de alertas: sin esto, un día sin resumen no se distingue
            # de un día en «apagado». Mismo EventInvokeConfig que el retry 0.
            on_failure=destinos.SnsDestination(sns.Topic.from_topic_arn(
                self, "AlertasInvitador", self._topico_alertas())),
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                **variables(cluster),        # nada sin Aurora (OS·81)
                "HOME": "/tmp",
                "PYTHONIOENCODING": "utf-8",
                "COGNITO_POOL_ID": pool.user_pool_id,
                "INVITADOR_ES_PROD": "1" if e.es_prod else "0",
                "INVITADOR_TOPICO": self._topico_alertas(),
                # fuera de prod, la ÚNICA gente a la que el modo activo escribe
                "INVITADOR_PERMITIDOS": "" if e.es_prod else ",".join(e.invitador_permitidos),
            },
        )
        dar_acceso(cluster, fn)
        self._estado_os(fn, e)
        # OS·45: el alta ya no abona cortesía ni escribe `usuarios` (tools/usuarios.py).
        if not e.creditos:
            fn.add_environment("CREDITOS", "apagados")
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["cognito-idp:AdminCreateUser", "cognito-idp:AdminGetUser",
                     "cognito-idp:ListUsers"],
            resources=[pool.user_pool_arn]))
        if e.pool_cuota_compartida:
            # el otro pool comparte el tope de correo de la cuenta: solo contarlo
            fn.add_environment("INVITADOR_POOL_HERMANO", e.pool_cuota_compartida)
            fn.add_to_role_policy(iam.PolicyStatement(
                actions=["cognito-idp:ListUsers"],
                resources=[f"arn:aws:cognito-idp:{self.region}:{self.account}"
                           f":userpool/{e.pool_cuota_compartida}"]))
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["sns:Publish"], resources=[self._topico_alertas()]))

        # 16:00 UTC = 10:00 hora centro: el cupo de Cognito se reinició a las
        # 09:00 UTC y el dueño ya está despierto para leer el resumen. Solo en
        # prod, como los relojes de JobsStack: en dev se dispara a mano.
        if e.es_prod:
            events.Rule(
                self, "InvitadorReloj",
                schedule=events.Schedule.cron(minute="0", hour="16"),
                targets=[targets.LambdaFunction(
                    fn, event=events.RuleTargetInput.from_object({"tipo": "invitador"}),
                    retry_attempts=0)],
            )
        return fn

    def _topico_alertas(self) -> str:
        """El tópico de stacks/alertas.py, como ARN literal: importarlo
        arrastraría ese stack aislado a cada deploy del API."""
        return f"arn:aws:sns:{self.region}:{self.account}:{TOPICO_ALERTAS}"

    @staticmethod
    def _throttling(http_api: apigwv2.HttpApi, integracion, e: Entorno) -> None:
        """RAG·7 — throttling de etapa. El HttpApi manda todo a la Lambda por
        `$default`; para frenar SOLO lo público hace falta una ruta propia
        (`/api/publico/{proxy+}`, misma Lambda) y ponerle su límite en la
        etapa. Lo que pase del límite recibe 429 de API Gateway sin tocar la
        Lambda ni la base; la página lo muestra como «Ahorita no está
        disponible» (RAG·9). Fase 2: lo mismo para POST /api/acceso/{proxy+}, que
        existe también en prod aunque ahí no haya nada público."""
        rutas = []
        if e.publico and e.throttle_publico is not None:
            rutas.append(("/api/publico/{proxy+}", apigwv2.HttpMethod.ANY, "ANY", e.throttle_publico))
        if e.throttle_acceso is not None:
            rutas.append(("/api/acceso/{proxy+}", apigwv2.HttpMethod.POST, "POST", e.throttle_acceso))
        if e.throttle_etapa is None and not rutas:
            return
        etapa = http_api.default_stage.node.default_child
        if e.throttle_etapa is not None:
            tasa, rafaga = e.throttle_etapa
            etapa.default_route_settings = apigwv2.CfnStage.RouteSettingsProperty(
                throttling_rate_limit=tasa, throttling_burst_limit=rafaga)
        ajustes = {}
        for camino, metodo, nombre_metodo, (tasa, rafaga) in rutas:
            ruta, = http_api.add_routes(path=camino, methods=[metodo], integration=integracion)
            ajustes[f"{nombre_metodo} {camino}"] = {
                "ThrottlingRateLimit": tasa, "ThrottlingBurstLimit": rafaga}
            # La etapa nombra la ruta por su clave: si CloudFormation la
            # actualiza antes de crear la ruta, falla con «Unable to find Route».
            etapa.add_dependency(ruta.node.default_child)
        if ajustes:
            etapa.route_settings = ajustes
