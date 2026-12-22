"""El entorno dev — paso 8 del plan, la app que produce la liga de pruebas.

Es una app de CDK SEPARADA de `app.py` a propósito, y esa es la decisión de
fondo de todo el plan: dev y prod no comparten composición. Escribir
`entorno=DEV` dentro de `construir()` de `app.py` no habría creado un dev, le
habría cambiado el pool de Cognito al stack VIVO. Aquí no hay forma de que eso
pase: este archivo no toca ningún nombre de producción y `app.py` no importa
este módulo.

CUATRO STACKS, NO OCHO
  aws-media-os-dev    las 5 tablas del OS en DynamoDB (migración, M1).
                      Se despliega antes que el api, que las usa por nombre.
  aws-media-media-dev bucket y CDN propios, con la misma lista blanca de
                      prefijos que prod (pipeline/media_rutas.py).
  aws-media-jobs-dev  cola, worker, Fargate y su máquina de estados.
  aws-media-api-dev   Lambda + API Gateway + su PROPIO pool de Cognito.

`base`, `alertas` y `dominio` NO se instancian, y no es por ahorrar:

  base    es el rol OIDC que deja a GitHub Actions empujar al ECR. Hay UN ECR
          y ya tiene su rol; un segundo rol para el mismo repositorio no añade
          nada y sí añade permisos.
  alertas tiene los ids físicos de producción cableados (alertas.py:31-37), o
          sea que unas «alertas de dev» vigilarían producción y avisarían de
          cosas de prod con nombre de dev. Peor que no tener alertas.
  dominio es irremplazables.xyz. Dev se entra por su execute-api: `DEV` no
          tiene `dominio_publico` justamente para eso.

De paso, los tres son los otros nombres únicos por cuenta y región, así que no
instanciarlos resuelve sus colisiones sin tocar una línea.

CÓMO SE DESPLIEGA

`cdk.json` dice `python app.py`, que es PRODUCCIÓN. Dev necesita `--app`
SIEMPRE, en cada comando, también en el `diff` y en el `destroy`:

    cd infra
    npx cdk --app "python app_dev.py" diff
    npx cdk --app "python app_dev.py" deploy --all

Olvidarlo NO despliega prod por error. Comprobado con el comando en la mano:
`app.py` no declara ningún stack que acabe en `-dev`, así que

    npx cdk deploy aws-media-api-dev    ->  exit 1
                                            "No stacks match the name(s) ..."

y lo mismo el `diff`. La excepción es `cdk ls`, que ahí no falla: imprime nada
y sale con 0, así que una lista vacía significa «te falta el --app», no «no hay
stacks». La ÚNICA forma de hacer daño con un despiste es un `--all` sin
`--app`: eso sí despliega los cinco de producción.

Y DESPUÉS DEL PRIMER DEPLOY (sin base desde OS·81: el alta es solo Cognito y
`miembros`, con `CREDITOS=apagados` y `OS_BACKEND=dynamo` en la ventana):

    python tools/ssm_env.py --prefijo /media-ivenaccip-dev/env
    python tools/usuarios.py alta <correo> --pool <el de dev>
    python tools/vectores.py crear --confirmar   # RAG·17: el índice del RAG (no es del CDK)

El alta manda un correo de invitación con el asunto `[dev]` y una liga a su
propio execute-api (api.py:140). Dev tiene UN usuario, el dueño, y el grupo
`admin` lo crea el CDK: no hay nada que hacer en la consola.

SIN AURORA (OS·81, M6 en dev)

Dev ya no tiene base: `DEV.aurora` es False (infra/entornos.py). Esta app no
crea `aws-media-db-dev` y el API y los jobs no reciben la base (`None`): ni
DB_CLUSTER_ARN/DB_SECRET_ARN, ni STATE_BACKEND=postgres, ni permiso de Data API.
Lo que leía Aurora en dev está apagado (app vieja y créditos) o vive en DynamoDB
(el OS). Las 26 tablas quedaron en S3 (`tools/aurora_exportar.py`, respaldo
VERIFICADO el 9 dic 2026).

Orden para borrar la base: primero `deploy --all` con esta app (el API y los
jobs sueltan la base), después `tools/aurora_exportar.py --entorno dev
--verificar`, y al final borrar el stack. Como esta app ya no lo declara, el
borrado es con CloudFormation, no con `cdk destroy`:

    aws cloudformation delete-stack --stack-name aws-media-db-dev

Antes (OS·77) el API y los jobs recibían los dos ARN como texto, leídos de los
outputs de la base al sintetizar, justo para que este borrado no se trabara.
"""
import os
import sys

import aws_cdk as cdk

# De `app.py` se reusan el destino y las dos funciones que resuelven y vigilan
# la imagen del ECR. Importarlo no sintetiza nada ni habla con AWS: desde el
# paso 3 todo eso vive bajo su `if __name__ == "__main__"`, y hay un test que
# lo fija (test_entornos.test_app_solo_sintetiza_bajo_main).
from app import ENV, _avisar_si_no_es_la_mas_nueva, _digest_de
from entornos import DEV
from stacks.api import ApiStack
from stacks.estado_os import EstadoOsStack
from stacks.jobs import JobsStack
from stacks.media import MediaStack

# Dev es donde se prueba lo nuevo, así que el default es `latest` — al revés
# que en un rollback de producción. Fijar un sha sigue valiendo igual:
#
#   IMAGE_TAG=<sha> npx cdk --app "python app_dev.py" deploy --all
IMAGE_TAG = os.getenv("IMAGE_TAG", "latest")

def construir(app: cdk.App, image_ref: str) -> None:
    """Los cuatro stacks de dev.

    Todos reciben `entorno=DEV` explícitamente, incluido `MediaStack`: de ahí
    sale el CORS de su bucket, y con el default (PROD) el bucket de dev diría
    que acepta subidas desde irremplazables.xyz. No es hipotético — lo cazó
    `test_nada_de_dev_apunta_a_produccion` la primera vez que `MediaStack`
    recibió el parámetro.

    Sin base (OS·81): el API y los jobs reciben `None` y lo cotejan contra
    `DEV.aurora`, que es False (stacks/aurora.py `exigir_coherencia`)."""
    EstadoOsStack(app, "aws-media-os-dev", env=ENV, entorno=DEV)
    media = MediaStack(app, "aws-media-media-dev", env=ENV, entorno=DEV)
    jobs = JobsStack(app, "aws-media-jobs-dev", env=ENV, cluster_db=None,
                     media_bucket=media.bucket,
                     cdn_domain=media.cdn.distribution_domain_name,
                     image_ref=image_ref, entorno=DEV)
    ApiStack(app, "aws-media-api-dev", env=ENV, cluster=None,
             media_bucket=media.bucket,
             cdn_domain=media.cdn.distribution_domain_name,
             jobs_queue=jobs.queue, producir_sm=jobs.state_machine,
             cola_publica=jobs.cola_publica,
             cola_grabaciones=jobs.cola_grabaciones,
             cola_skool_fotos=jobs.cola_skool_fotos,
             image_ref=image_ref, entorno=DEV)


if __name__ == "__main__":
    app = cdk.App()
    digest = _digest_de(IMAGE_TAG)
    print(f"imagen: {IMAGE_TAG} -> {digest}  [ENTORNO DEV]", file=sys.stderr)
    if IMAGE_TAG != "latest":
        _avisar_si_no_es_la_mas_nueva(IMAGE_TAG, digest)
    print("aurora: ninguna, dev ya no tiene base (OS·81)", file=sys.stderr)
    construir(app, digest)
    app.synth()
