"""Migración a DynamoDB (M1) — las 5 tablas del OS (docs/os-v4/MIGRACION-DYNAMO.md §2).

Un stack aparte por entorno (`aws-media-os` en prod, `aws-media-os-dev` en dev) y SIN
referencias entre stacks: las Lambdas del API reciben el prefijo (`OS_TABLAS`) y sus
permisos por NOMBRE de tabla (`arns_de_tablas`). Así este stack se despliega, se cambia o se
tira sin arrastrar al API, y el API no exporta ni importa nada que luego impida borrarlo.

Las llaves y los índices salen de `pipeline/dynamo/tablas.py`, el mismo archivo con el que
las pruebas crean las tablas en el DynamoDB falso: si no coinciden, la app escribe en una
llave que la tabla real no tiene. Se carga por su ruta (no como paquete) para que el CDK no
dependa de nada más del repo.

Las cinco van igual, y las cuatro decisiones salen de `entorno.es_prod` y nada más:

  - **Bajo demanda** (PAY_PER_REQUEST): se paga por lectura y escritura, sin piso. Con
    ~1,200 miembros son centavos al mes; el modo aprovisionado vuelve a ser un piso.
  - **Clase Standard**, no Standard-IA: IA abarata el GB y encarece cada lectura, y aquí
    los datos son pocos MB que se leen mucho.
  - **Respaldo continuo (PITR)** en las dos: se puede volver a cualquier segundo de los
    últimos 35 días. Con pocos MB cuesta casi nada (precio en tools/pricing.json →
    aws_infra.dynamodb.respaldo).
  - **Prod**: protección contra borrado y RETAIN (si el stack se borra, las tablas se
    quedan). **Dev**: sin protección y DESTROY, como su Aurora: un entorno de pruebas se
    tiene que poder tirar.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Stack, aws_dynamodb as dynamodb
from constructs import Construct

from entornos import PROD, Entorno

_TABLAS_PY = Path(__file__).resolve().parents[2] / "pipeline" / "dynamo" / "tablas.py"


def _cargar_tablas():
    spec = importlib.util.spec_from_file_location("tablas_os", _TABLAS_PY)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


tablas = _cargar_tablas()
TABLAS_OS: dict[str, dict] = tablas.TABLAS

# Lo que la app hace con las tablas: leer, escribir con condición, transacciones (que se
# autorizan por cada acción que llevan dentro) y lotes. Nada de borrar ni crear tablas.
ACCIONES_OS = [
    "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:Scan",
    "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
    "dynamodb:BatchWriteItem", "dynamodb:ConditionCheckItem",
]


def arns_de_tablas(region: str, cuenta: str, prefijo: str) -> list[str]:
    """Las 5 tablas de UN entorno y sus índices, nombre por nombre. Sin comodín en el
    prefijo a propósito: «aws-media-os-*» (prod) también alcanzaría «aws-media-os-dev-…»."""
    arns = []
    for nombre in TABLAS_OS:
        base = f"arn:aws:dynamodb:{region}:{cuenta}:table/{tablas.nombre_fisico(prefijo, nombre)}"
        arns += [base, f"{base}/index/*"]
    return arns


class EstadoOsStack(Stack):
    def __init__(self, scope: Construct, id_: str, *,
                 entorno: Entorno = PROD, **kwargs) -> None:
        super().__init__(scope, id_, **kwargs)
        e = entorno
        if not e.tablas_os:
            raise ValueError(f"el entorno {e.nombre} no tiene tablas_os (infra/entornos.py)")

        self.tablas: dict[str, dynamodb.Table] = {}
        for nombre, definicion in TABLAS_OS.items():
            t = dynamodb.Table(
                self, nombre.capitalize(),
                table_name=tablas.nombre_fisico(e.tablas_os, nombre),
                partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
                sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
                billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
                table_class=dynamodb.TableClass.STANDARD,
                point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                    point_in_time_recovery_enabled=True),
                deletion_protection=e.es_prod,
                removal_policy=(cdk.RemovalPolicy.RETAIN if e.es_prod
                                else cdk.RemovalPolicy.DESTROY),
                time_to_live_attribute=definicion["ttl"],
            )
            for indice, (hash_, rango) in definicion["indices"].items():
                t.add_global_secondary_index(
                    index_name=indice,
                    partition_key=dynamodb.Attribute(name=hash_, type=dynamodb.AttributeType.STRING),
                    sort_key=(dynamodb.Attribute(name=rango, type=dynamodb.AttributeType.STRING)
                              if rango else None),
                    projection_type=dynamodb.ProjectionType.ALL,
                )
            self.tablas[nombre] = t
            cdk.CfnOutput(self, f"Tabla{nombre.capitalize()}", value=t.table_name)

        cdk.CfnOutput(self, "Prefijo", value=e.tablas_os)
