"""Las próximas sesiones en vivo del OS: el calendario REAL de Skool, por el MCP de StickyHive.

Lo pidió el dueño el 18 dic 2026: el aviso «Próxima sesión en vivo» del OS (os/src/components/
Sesiones.tsx) dejaba de servir con el calendario de muestra (decía «Creando Contigo, hoy» un día
que en Skool había otra clase). Ahora sale de `list_events`, la misma herramienta que lee el
calendario de la comunidad.

Cómo se usa (server/os_sesiones_api.py):

  - El API guarda lo que trae en DynamoDB (`pipeline/dynamo/sesiones.py`) y lo vuelve a pedir cada
    VIGENCIA (3 días, decisión del dueño). Un admin puede forzarlo antes con `?actualizar=1`, p. ej.
    después de cancelar las sesiones de las vacaciones en Skool.
  - Si StickyHive falla, se sigue enseñando lo guardado (lo ya pasado se filtra al leer) y no se le
    vuelve a preguntar hasta REINTENTO.

Lo que se vio en una respuesta real (18 dic 2026, lectura con el MCP):

  - `list_events` corre en segundo plano: devuelve `{status: "queued", job_id}` y el resultado sale
    de `get_job` (`{status: "completed", result: {count, events: [...]}}`) en ~1 s.
  - Cada evento trae `id` (el mismo en todas las fechas de una sesión que se repite),
    `occurrenceId`, `startTime`/`endTime` con su desfase («2026-12-21T18:00:00-06:00» o con «Z»),
    `metadata.title` con emoji al principio («🤝 Creando Contigo (Soporte)»), `timezone`,
    `description`, `coverImage` y `location`. No trae la liga pública del evento.
  - Skool solo devuelve los eventos alrededor de `cal_date` (10 en esa prueba, unas dos semanas).
    Si no hay ninguno por venir (vacaciones), se busca más adelante: SALTOS veces, cada SALTO.

Solo se guarda lo que la pantalla usa: id, título limpio, inicio y fin (en UTC). La descripción,
la portada y la llamada no se guardan. Nada de esto es de un miembro.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from pipeline.aula_stickyhive import ClienteMCP, ErrorPost

UTC = timezone.utc

VIGENCIA = timedelta(days=3)          # cada cuánto se vuelve a pedir el calendario (el dueño)
REINTENTO = timedelta(minutes=10)     # tras una falla de StickyHive, no se le pregunta antes
SALTO = timedelta(days=14)            # sin sesiones por venir: se busca dos semanas después…
SALTOS = 3                            # …hasta 3 veces (ahora, +14 y +28 días)
MAX_GUARDADAS = 20
DURACION = timedelta(hours=1)         # si un evento no trae fin
TITULO_MAX = 120
# get_job: cuánto esperar antes de cada pregunta (~9.5 s; el API corta a los 29 s)
ESPERAS_JOB = (0.5, 1.0, 1.0, 2.0, 2.0, 3.0)

_FECHA = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")


class SinEventos(ErrorPost):
    """StickyHive contestó algo que no es una lista de eventos (o no terminó a tiempo)."""


def instante(valor) -> datetime | None:
    """«2026-12-21T18:00:00-06:00», «…Z» o «…+0000» → datetime en UTC. Sin zona = UTC.
    A mano porque la Lambda corre Python 3.10, cuyo fromisoformat no lee la «Z»."""
    if not isinstance(valor, str):
        return None
    m = _FECHA.match(valor.strip())
    if not m:
        return None
    dia, hora, zona = m.groups()
    try:
        base = datetime.strptime(f"{dia} {hora}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if not zona or zona == "Z":
        return base.replace(tzinfo=UTC)
    signo = -1 if zona[0] == "-" else 1
    hh, mm = int(zona[1:3]), int(zona[-2:])
    return (base - signo * timedelta(hours=hh, minutes=mm)).replace(tzinfo=UTC)


def iso(t: datetime) -> str:
    """datetime → «2026-12-22T00:00:00Z»."""
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def titulo_limpio(t) -> str:
    """«🤝 Creando Contigo (Soporte)» → «Creando Contigo (Soporte)»; «Marketing  con IA» →
    «Marketing con IA». Se quita lo que va antes de la primera letra o número (emoji, símbolos)."""
    if not isinstance(t, str):
        return ""
    t = re.sub(r"^[^\w¿¡(«\"']+", "", t.strip())
    t = re.sub(r"\s+", " ", t).strip()
    return t[:TITULO_MAX].rstrip()


def normalizar(evento) -> dict | None:
    """Un evento de `list_events` → {id, titulo, inicio, fin}. None si le falta algo."""
    if not isinstance(evento, dict):
        return None
    meta = evento.get("metadata") if isinstance(evento.get("metadata"), dict) else {}
    titulo = titulo_limpio(meta.get("title") or evento.get("title"))
    inicio = instante(evento.get("startTime"))
    id_ = evento.get("id")
    if not titulo or inicio is None or not isinstance(id_, str) or not id_.strip():
        return None
    fin = instante(evento.get("endTime"))
    if fin is None or fin <= inicio:
        fin = inicio + DURACION
    return {"id": id_.strip()[:64], "titulo": titulo, "inicio": iso(inicio), "fin": iso(fin)}


def _eventos(datos) -> list | None:
    if not isinstance(datos, dict):
        return None
    if isinstance(datos.get("events"), list):
        return datos["events"]
    res = datos.get("result")
    if isinstance(res, dict) and isinstance(res.get("events"), list):
        return res["events"]
    return None


def resolver(mcp: ClienteMCP, datos, *, dormir: Callable[[float], None] | None = None) -> list:
    """La lista de eventos de una respuesta de `list_events`: directa, o la del trabajo en
    segundo plano (pregunta a `get_job` hasta que termine)."""
    dormir = dormir or time.sleep
    job = None
    for espera in (None, *ESPERAS_JOB):
        if espera is not None:
            dormir(espera)
            datos = mcp.herramienta("get_job", {"job_id": job})
        eventos = _eventos(datos)
        if eventos is not None:
            return eventos
        if not isinstance(datos, dict):
            raise SinEventos("list_events: respuesta rara")
        if str(datos.get("status") or "").lower() in ("failed", "error", "cancelled"):
            raise SinEventos("list_events: el trabajo falló")
        job = datos.get("job_id") or job
        if not isinstance(job, str) or not job:
            raise SinEventos("list_events: respuesta sin eventos ni trabajo")
    raise SinEventos("list_events: StickyHive no terminó a tiempo")


def por_venir(sesiones: list[dict], ahora: datetime, n: int | None = None) -> list[dict]:
    """Las que no han terminado (la que está en vivo cuenta), por fecha de inicio."""
    corte = iso(ahora)
    vivas = sorted((s for s in sesiones if s.get("fin", "") > corte),
                   key=lambda s: (s.get("inicio", ""), s.get("titulo", "")))
    return vivas if n is None else vivas[:n]


def traer(mcp: ClienteMCP, ahora: datetime, *,
          dormir: Callable[[float], None] | None = None) -> list[dict]:
    """El calendario por venir, desde `ahora`. Si no hay nada (vacaciones), busca más adelante."""
    vistas: dict[tuple[str, str], dict] = {}
    for i in range(SALTOS):
        fecha = ahora + SALTO * i
        datos = mcp.herramienta("list_events", {"cal_date": int(fecha.timestamp())})
        for evento in resolver(mcp, datos, dormir=dormir):
            s = normalizar(evento)
            if s:
                vistas[(s["id"], s["inicio"])] = s
        if por_venir(list(vistas.values()), ahora, 1):
            break
    return por_venir(list(vistas.values()), ahora, MAX_GUARDADAS)


def toca_traer(guardado: dict | None, ahora: datetime) -> bool:
    """¿Hay que volver a pedirlo? Sí si nunca se trajo o ya pasó la VIGENCIA, salvo que
    StickyHive haya fallado hace menos de REINTENTO."""
    if guardado is None:
        return True
    fallo = guardado.get("fallo_en")
    if fallo is not None and ahora - fallo < REINTENTO:
        return False
    hecho = guardado.get("actualizado_en")
    return hecho is None or ahora - hecho >= VIGENCIA
