"""El estado del OS en DynamoDB (docs/os-v4/MIGRACION-DYNAMO.md, paso M2).

Un módulo por sección, con las mismas funciones que `pipeline/db.py`:

  invitaciones  el invitador: export de Skool, envíos, interruptor, página /acceso
  coi           usos de COI por día de México y la «una sola en curso»
  biblioteca    los prompts de cada persona y sus fijados
  clases        el catálogo de clases del Aula
  cuentas       el sub de Cognito en la fila del miembro, desde el login (OS·78)

`db.py` los despacha con `OS_BACKEND=dynamo` (ver `db._os`). Lo común está en `base.py` y
las llaves de las tablas en `tablas.py`.
"""
