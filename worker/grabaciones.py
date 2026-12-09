"""G3 — worker de Grabaciones (docs/AULA-GRABACIONES.md, C5).

Consume SU cola (infra/stacks/jobs.py `_grabaciones`): cada mensaje es el id de una clase con una
operación en curso. La lógica vive en `pipeline/aula_grabaciones.py`; aquí solo se decide qué hacer
con el mensaje según lo que contestó:

  - `esperar`: se vuelve a encolar la clase con ese retraso (AssemblyAI sigue transcribiendo);
  - `seguir`: se vuelve a encolar ya (se acabó el tiempo de esta invocación);
  - lo demás (hecha, esperando al admin, error, detenido, nada): el mensaje se da por bueno.

Un fallo de un PASO no se relanza (queda en la operación, con su texto). Solo se relanza no poder
volver a encolar: entonces SQS reentrega el mensaje y la operación sigue donde iba.

Sin APP_VIEJA: este worker es del OS (DynamoDB) y no toca la app vieja ni Aurora.
"""
from __future__ import annotations

import json
import logging

from worker.env_ssm import cargar_env_ssm

# Las claves de plataforma del entorno (AssemblyAI, OpenAI, Pinecone y, con G3b/G3c, Atlassian y
# StickyHive): SSM_ENV_PREFIX = /<entorno>/env. Nunca se imprimen.
cargar_env_ssm()

logging.basicConfig(level=logging.INFO, force=True)
log = logging.getLogger("worker.grabaciones")


def procesar(clase_id: str, *, servicios=None, encolar=None) -> str:
    from pipeline import aula_grabaciones, jobs
    srv = servicios or aula_grabaciones.servicios_reales()
    encolar = encolar or jobs.encolar_grabacion
    r = aula_grabaciones.avanzar(clase_id, srv)
    if r.estado == "esperar":
        encolar(clase_id, r.esperar_s)
    elif r.estado == "seguir":
        encolar(clase_id, 0)
    log.info("clase %s: %s", clase_id, r.estado)
    return r.estado


def handler(event, context=None):
    for record in event.get("Records", []):
        cuerpo = json.loads(record["body"])
        if cuerpo.get("tipo") != "grabacion" or not isinstance(cuerpo.get("clase_id"), str):
            log.warning("mensaje que no es de Grabaciones: se descarta")
            continue
        procesar(cuerpo["clase_id"])
    return {"ok": True}
