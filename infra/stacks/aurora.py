"""OS·77 — cómo le llega Aurora al API y a los jobs.

Hasta OS·77 los dos stacks recibían el objeto del clúster (`db.cluster`). El CDK
convierte eso en un export del stack de la base y un `Fn::ImportValue` en el que
lo usa, y CloudFormation NO borra un stack cuyos exports alguien importa: con el
API y los jobs amarrados, `aws-media-db-dev` no se puede borrar (M6, OS·81).

`AuroraPorArn` es la otra forma de pasarla: los dos ARN como texto, leídos de
los outputs del stack de la base al sintetizar (`infra/app_dev.py`). El template
del API y de los jobs lleva el texto y ya no importa nada de la base, así que la
base se puede borrar sin tocarlos. Mientras Aurora viva, la app hace lo mismo
que antes: mismas variables, mismos valores y los mismos permisos.

Producción sigue pasando `db.cluster` (`infra/app.py`): la regla del 9 dic es
desplegar solo en dev, y con el objeto del clúster su template no cambia.
"""
from __future__ import annotations

from dataclasses import dataclass

from aws_cdk import aws_iam as iam, aws_rds as rds

# Lo mismo que da `DatabaseCluster.grant_data_api_access` (aws-cdk-lib 2.221):
# las cinco acciones de rds-data sobre el clúster y leer su secreto.
ACCIONES_DATA_API = (
    "rds-data:BatchExecuteStatement",
    "rds-data:BeginTransaction",
    "rds-data:CommitTransaction",
    "rds-data:ExecuteStatement",
    "rds-data:RollbackTransaction",
)
ACCIONES_SECRETO = ("secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret")


@dataclass(frozen=True)
class AuroraPorArn:
    """Aurora por sus dos ARN, sin referencia al stack de la base."""
    cluster_arn: str
    secret_arn: str

    def __post_init__(self) -> None:
        # Un ARN vacío o de otro servicio dejaría a la app sin base con un deploy
        # en verde. Mejor que el synth se pare aquí.
        if not self.cluster_arn.startswith("arn:aws:rds:") or ":cluster:" not in self.cluster_arn:
            raise ValueError("AuroraPorArn: cluster_arn no es el ARN de un clúster de RDS")
        if not self.secret_arn.startswith("arn:aws:secretsmanager:"):
            raise ValueError("AuroraPorArn: secret_arn no es el ARN de un secreto")


Aurora = rds.DatabaseCluster | AuroraPorArn


def variables(aurora: Aurora | None) -> dict[str, str]:
    """Las variables de la base para una Lambda o tarea. OS·81: sin Aurora (`None`, un entorno
    con `aurora=False`) no va ninguna: ni los ARN ni STATE_BACKEND=postgres. La app queda en
    el default (`json`) para lo que no es del OS, que en ese entorno está apagado, y una
    llamada perdida a la base falla al no encontrar DB_CLUSTER_ARN en vez de despertar nada."""
    if aurora is None:
        return {}
    cluster_arn, secret_arn = arns(aurora)
    return {"STATE_BACKEND": "postgres", "DB_CLUSTER_ARN": cluster_arn,
            "DB_SECRET_ARN": secret_arn, "DB_NAME": "media"}


def exigir_coherencia(aurora: Aurora | None, sin_aurora: bool, stack: str) -> None:
    """La base llega si y solo si el entorno la tiene: un `None` con `aurora=True` dejaría a la
    app sin base con un deploy en verde, y una base con `aurora=False` la volvería a amarrar."""
    if (aurora is None) != sin_aurora:
        raise ValueError(f"{stack}: la base tiene que llegar si y solo si el entorno tiene "
                         "Aurora (Entorno.aurora)")


def arns(aurora: Aurora) -> tuple[str, str]:
    """(DB_CLUSTER_ARN, DB_SECRET_ARN) para las variables de las Lambdas y tareas."""
    if isinstance(aurora, AuroraPorArn):
        return aurora.cluster_arn, aurora.secret_arn
    return aurora.cluster_arn, aurora.secret.secret_arn


def dar_acceso(aurora: Aurora | None, quien: iam.IGrantable) -> None:
    """Data API + leer el secreto del clúster, sea cual sea la forma de `aurora`. Sin Aurora
    (`None`, OS·81) no da nada."""
    if aurora is None:
        return
    if not isinstance(aurora, AuroraPorArn):
        aurora.grant_data_api_access(quien)
        return
    iam.Grant.add_to_principal(grantee=quien, actions=list(ACCIONES_DATA_API),
                               resource_arns=[aurora.cluster_arn])
    iam.Grant.add_to_principal(grantee=quien, actions=list(ACCIONES_SECRETO),
                               resource_arns=[aurora.secret_arn])
