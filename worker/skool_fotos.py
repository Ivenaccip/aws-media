"""El servicio de las fotos de Skool (docs/os-v4/SKOOL-FOTOS.md; infra/stacks/jobs.py `_skool_fotos`).

Se despierta de dos formas:

  - **Alguien entró** (su cola): StickyHive avisa a `POST /api/skool/eventos`, el alta queda anotada y
    el API encola `{"tipo": "foto_alta", "correo", "intento"}`. Aquí se leen las primeras páginas de la
    lista (Skool pone primero a los más nuevos), se liga a esa persona y se copia su foto. Si todavía
    no sale en la lista, se vuelve a intentar a los 15 minutos, tres veces.
  - **El dueño lo pide** (`tools/skool_fotos.py`): `{"accion": "probar"}` lee dos páginas y no guarda
    ninguna foto; `{"accion": "sincronizar"}` recorre la lista entera.

Si Skool dice que no (sesión vencida, bloqueado), queda en `pausa`: las altas siguientes ya no lo tocan
hasta que una prueba o una sincronización salga bien. Quien entró mientras tanto se queda con sus
iniciales y lo recoge la siguiente sincronización.

La sesión es la de la cuenta secundaria, en SU parámetro de SSM (SSM_SKOOL_SESION): ni el API ni los
demás workers la pueden leer. Se lee en cada corrida, para que una sesión nueva sirva de inmediato.
"""
from __future__ import annotations

import json
import logging
import os

logging.basicConfig(level=logging.INFO, force=True)
log = logging.getLogger("worker.skool_fotos")

PAGINAS_ALTA = 2
INTENTOS_ALTA = 3
ESPERA_ALTA_S = 900                  # el tope de SQS
RESERVA_MS = 60_000                  # se detiene con un minuto de sobra


def sesion() -> str:
    """La cookie `auth_token`, o «» si el dueño todavía no la sube. Nunca se imprime."""
    import boto3
    try:
        return boto3.client("ssm").get_parameter(
            Name=os.environ["SSM_SKOOL_SESION"], WithDecryption=True)["Parameter"]["Value"].strip()
    except Exception as err:  # noqa: BLE001
        codigo = (getattr(err, "response", None) or {}).get("Error", {}).get("Code")
        if codigo == "ParameterNotFound":
            return ""
        raise


def _s3():
    import boto3
    return boto3.client("s3")


def _bucket() -> str:
    return os.environ["MEDIA_BUCKET"]


def _pausa(lectura) -> str | None:
    """El motivo para no volver a tocar Skool. Si solo falló la red, se queda como estaba: eso no
    prueba que Skool ya nos deje entrar."""
    from pipeline import skool_lista as sl
    from pipeline.dynamo import skool_fotos as dyn
    if lectura.error is None:
        return None
    return lectura.error if lectura.error in sl.DETIENEN else dyn.estado().get("pausa")


def probar(cookie: str) -> dict:
    """¿Skool nos deja leer desde aquí? Dos páginas y una foto, que se baja y se tira."""
    from pipeline import skool_fotos as sf
    from pipeline import skool_lista as sl
    from pipeline.dynamo import skool_fotos as dyn
    lectura = sl.leer(cookie, paginas_maximo=2)
    con_foto = [p for p in lectura.personas if sf.liga_valida(p.foto)]
    r = {"error": lectura.error, "paginas": lectura.paginas, "leidas": len(lectura.personas),
         "total": lectura.total, "con_foto": len(con_foto)}
    if con_foto:
        try:
            sf.achicar(sf.bajar(con_foto[0].foto))
            r["foto"] = "ok"
        except sf.FotoError as err:
            r["foto"] = str(err)
    dyn.guardar_estado("probar", r, pausa=_pausa(lectura))
    return r


def sincronizar(cookie: str, sigue=None) -> dict:
    """La lista entera. Si Skool corta a la mitad, se usa lo que sí llegó."""
    from pipeline import skool_fotos as sf
    from pipeline import skool_lista as sl
    from pipeline.dynamo import skool_fotos as dyn
    lectura = sl.leer(cookie)
    enlace = sf.enlazar(dyn.filas(), lectura.personas)
    hecho = sf.aplicar(enlace, s3=_s3(), bucket=_bucket(), sigue=sigue)
    r = {"error": lectura.error, "paginas": lectura.paginas, "leidas": len(lectura.personas),
         "total": lectura.total, "completa": lectura.completa, "ligadas": len(enlace.pares),
         "dudosas": len(enlace.dudosos), "sin_fila": enlace.sin_fila, **hecho}
    dyn.guardar_estado("sincronizar", r, pausa=_pausa(lectura))
    return r


def alta(correo: str, intento: int, cookie: str, encolar=None) -> str:
    """La foto de quien acaba de entrar."""
    from pipeline import jobs
    from pipeline import skool_fotos as sf
    from pipeline import skool_lista as sl
    from pipeline.dynamo import skool_fotos as dyn
    pausa = dyn.estado().get("pausa")
    if pausa:
        return f"en pausa ({pausa})"
    correo = correo.strip().lower()
    filas = dyn.filas()
    if not any(f["pk"] == correo for f in filas):
        return "sin fila"

    def suyo(personas) -> sf.Enlace:
        """Se liga contra TODAS las filas, para no quitarle su persona a otra, y se queda con la suya."""
        e = sf.enlazar(filas, personas, margen=sf.MARGEN_ALTA)
        return sf.Enlace(pares=[x for x in e.pares if x[0]["pk"] == correo],
                         dudosos=[x for x in e.dudosos if x[0]["pk"] == correo])

    lectura = sl.leer(cookie, paginas_maximo=PAGINAS_ALTA, basta=lambda ps: bool(suyo(ps).pares))
    enlace = suyo(lectura.personas)
    if enlace.pares:
        hecho = sf.aplicar(enlace, s3=_s3(), bucket=_bucket())
        return next((k for k in ("nuevas", "iguales", "sin_foto", "ocultas") if hecho[k]), "con_error")
    if pausa := _pausa(lectura):
        dyn.guardar_estado("alta", {"error": lectura.error}, pausa=pausa)
        return f"se detiene ({pausa})"
    # Dudosa también se reintenta: la que salió puede ser una homónima, y la suya aún no aparece.
    if intento < INTENTOS_ALTA:
        (encolar or jobs.encolar_foto_alta)(correo, intento + 1, ESPERA_ALTA_S)
        return "se reintenta"
    return "dudosa" if enlace.dudosos else "no salió en la lista"


def handler(event, context=None):
    accion = event.get("accion")
    if accion in ("probar", "sincronizar"):
        def sigue() -> bool:
            return context is None or context.get_remaining_time_in_millis() > RESERVA_MS
        cookie = sesion()
        r = probar(cookie) if accion == "probar" else sincronizar(cookie, sigue)
        log.info("skool_fotos: %s %s", accion, json.dumps(r))
        return r
    for record in event.get("Records", []):
        cuerpo = json.loads(record["body"])
        correo, intento = cuerpo.get("correo"), cuerpo.get("intento", 1)
        if cuerpo.get("tipo") != "foto_alta" or not isinstance(correo, str) or not isinstance(intento, int):
            log.warning("skool_fotos: mensaje que no es de fotos: se descarta")
            continue
        log.info("skool_fotos: alta, %s", alta(correo, intento, sesion()))
    return {"ok": True}
