"""Comunicación del panel (E4): los mensajes directos y las automatizaciones de StickyHive, en SOLO
LECTURA.

El panel no habla con StickyHive: lo hace el API con la clave de SSM (STICKYHIVE_API_KEY) por el
mismo cliente MCP del post de Grabaciones (`pipeline/aula_stickyhive.ClienteMCP`). Aquí solo se lee
y se traduce a lo que la pantalla enseña:

  - **Mensajes directos** = las secuencias de StickyHive (`list_sequences`, `get_sequence`): una serie
    de mensajes con tiempos que le llega a cada miembro inscrito.
  - **Automatizaciones** = sus workflows (`list_workflows`, `get_workflow`), agrupados por los
    disparadores que eligió el dueño (DISPARADORES). Los de otros disparadores no se enseñan todavía.

Lo que se cuida:
  - Nada se escribe: ni prender, ni apagar, ni editar.
  - Un correo puede traer imágenes en base64 (una sola automatización pesó 2.4 MB): el HTML se
    vuelve texto, cada imagen queda como «[imagen]» y el texto se corta en TEXTO_MAX.
  - El `reply_to` de un correo y el `sender_user_id` no salen: no hacen falta para ver qué se manda.
  - De un paso que avisa a otro sistema (webhook_send, webhook_custom) sale solo su nombre: su
    configuración lleva la URL y el secreto de /api/skool/eventos (bajas de Skool), y no se enseña.
  - Lo que StickyHive devuelva raro no truena la pantalla: un paso desconocido sale como «otro» con
    su nombre técnico.
"""
from __future__ import annotations

import html
import os
import re
from typing import Any

from pipeline.aula_stickyhive import ClienteMCP, FaltaConfig

TEXTO_MAX = 3000

# Los disparadores de automatizaciones que enseña el panel, en este orden (decisión del dueño, 10 dic).
DISPARADORES: list[tuple[str, str]] = [
    ("member_joined", "Un miembro entra"),
    ("member_activated", "Se activa"),
    ("member_inactive", "Se vuelve inactivo"),
    ("member_reactivated", "Regresa"),
    ("member_cancelling", "Va a cancelar"),
    ("member_card_declined", "Le rechazan la tarjeta"),
    ("member_first_post", "Publica su primer post"),
    ("first_post_ignored", "Nadie contestó su primer post"),
]

_UNIDADES = {
    "minutes": ("minuto", "minutos"), "hours": ("hora", "horas"),
    "days": ("día", "días"), "weeks": ("semana", "semanas"),
}

_ACCIONES = {
    "send_dm": "Mensaje directo",
    "send_email": "Correo",
    "smtp_send_email": "Correo",
    "notify_admin_dm": "Aviso al admin",
    "add_tag": "Le pone una etiqueta",
    "tag_member": "Le pone una etiqueta",
    "remove_tag": "Le quita una etiqueta",
    "like_post": "Le da like a su post",
    "like_comment": "Le da like a su comentario",
    "comment_mention_on_post": "Lo menciona en un post",
    "create_comment": "Comenta",
    "reply_to_content": "Contesta su post",
    "ai_reply_to_content": "Contesta su post con IA",
    "add_note": "Agrega una nota",
    "grant_course_access": "Le da acceso a un curso",
    "revoke_course_access": "Le quita el acceso a un curso",
    "webhook": "Avisa a otro sistema",
    "webhook_send": "Avisa a otro sistema",
    "webhook_custom": "Avisa a otro sistema",
    "condition": "Revisa una condición",
    "goal_check": "Revisa si ya cumplió la meta",
    "reply_choice": "Le da opciones para contestar",
    "ab_test": "Prueba A/B",
    "wait": "Espera",
    "delay": "Espera",
    "wait_until": "Espera hasta",
}

_RAMAS = {"true": "Si se cumple", "false": "Si no se cumple", "a": "Versión A", "b": "Versión B"}


class SinClave(FaltaConfig):
    pass


def cliente() -> ClienteMCP:
    clave = os.getenv("STICKYHIVE_API_KEY", "").strip()
    if not clave:
        raise SinClave("Falta STICKYHIVE_API_KEY")
    return ClienteMCP(clave)


# ─────────────────────────────────────────── texto

def texto_de_html(h: str) -> str:
    """El HTML de un correo como texto: imágenes → «[imagen]», párrafos y <br> → saltos."""
    t = re.sub(r"<img\b[^>]*>", "[imagen]", h or "", flags=re.I)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(p|div|li|h[1-6])\s*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def corto(t: Any) -> str | None:
    if not isinstance(t, str) or not t.strip():
        return None
    t = t.strip()
    return t if len(t) <= TEXTO_MAX else t[:TEXTO_MAX].rstrip() + "…"


def tiempo(valor: Any, unidad: Any) -> str | None:
    """«4 días», «1 hora». None si es cero o no se entiende."""
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    uno, varios = _UNIDADES.get(str(unidad), (str(unidad), str(unidad)))
    return f"{n} {uno if n == 1 else varios}"


def entrada(trigger: Any) -> str:
    """Cómo entra un miembro a una secuencia, o qué dispara una automatización, en español."""
    if not isinstance(trigger, dict) or not trigger.get("type"):
        return "Solo a mano: alguien lo inscribe desde StickyHive."
    tipo, cfg = trigger["type"], trigger.get("config") or {}
    nombres = dict(DISPARADORES)
    if tipo == "tag_added":
        return f"Cuando recibe la etiqueta «{cfg.get('tag', '?')}»."
    if tipo == "member_checkin":
        dias = tiempo(cfg.get("days"), "days")
        return f"{dias} después de entrar a la comunidad." if dias else "Al revisar a un miembro nuevo."
    if tipo == "member_inactive":
        dias = tiempo(cfg.get("inactive_days"), "days")
        return f"Se vuelve inactivo ({dias} sin actividad)." if dias else "Se vuelve inactivo."
    if tipo in nombres:
        return nombres[tipo] + "."
    return f"Disparador «{tipo}»."


def condicion(c: Any) -> str:
    if not isinstance(c, dict):
        return "Una condición (mírala en StickyHive)."
    tipo = c.get("type")
    if tipo == "member_replied":
        return "Sale si contesta."
    if tipo == "joined_days_ago":
        dias = tiempo(c.get("days"), "days")
        return f"Solo si entró hace {dias}." if dias else "Según cuándo entró."
    if tipo == "member_posted":
        return "¿Publicó algo desde que empezó?" if c.get("since_enrollment") else "¿Ya publicó algo?"
    return f"Condición «{tipo}»."


# ─────────────────────────────────────────── pasos

def paso(accion: str | None, cfg: Any, *, espera: str | None = None, prendido: bool = True,
         ramas: dict | None = None, convertir=None) -> dict:
    cfg = cfg if isinstance(cfg, dict) else {}
    accion = accion or "?"
    p: dict[str, Any] = {"tipo": "otro", "nombre": _ACCIONES.get(accion, accion), "espera": espera,
                         "texto": None, "asunto": None, "prendido": bool(prendido), "ramas": []}
    if accion in ("send_dm", "notify_admin_dm"):
        p["tipo"] = "mensaje"
        p["texto"] = corto(cfg.get("message_template") or cfg.get("message") or cfg.get("text"))
    elif accion in ("send_email", "smtp_send_email"):
        p["tipo"] = "correo"
        p["asunto"] = corto(cfg.get("subject"))
        cuerpo = cfg.get("body_html") or cfg.get("body") or ""
        p["texto"] = corto(texto_de_html(cuerpo) if "<" in cuerpo else cuerpo)
    elif accion in ("delay", "wait"):
        p["tipo"] = "espera"
        p["texto"] = tiempo(cfg.get("delay_value"), cfg.get("delay_unit"))
    elif accion in ("add_tag", "tag_member", "remove_tag"):
        p["tipo"] = "etiqueta"
        p["texto"] = corto(cfg.get("tag_name") or cfg.get("tag"))
    elif accion in ("condition", "goal_check"):
        p["tipo"] = "condicion"
        reglas = cfg.get("rules") or []
        p["texto"] = " ".join(condicion(r) for r in reglas) or None
    elif accion in ("reply_to_content", "create_comment", "comment_mention_on_post"):
        p["texto"] = corto(cfg.get("message_template") or cfg.get("text") or cfg.get("comment"))
    if ramas and convertir:
        p["ramas"] = [{"nombre": _RAMAS.get(str(k).lower(), str(k)), "pasos": [convertir(x) for x in v or []]}
                      for k, v in ramas.items()]
    return p


def paso_de_secuencia(s: Any) -> dict:
    s = s if isinstance(s, dict) else {}
    return paso(s.get("action_type"), s.get("action_config"),
                espera=tiempo(s.get("delay_value"), s.get("delay_unit")),
                prendido=s.get("is_enabled", True), ramas=s.get("branches"), convertir=paso_de_secuencia)


def paso_de_automatizacion(s: Any) -> dict:
    s = s if isinstance(s, dict) else {}
    accion = s.get("action_type") or s.get("type")
    if s.get("step_type") == "delay" and not s.get("action_type"):
        accion = "delay"
    return paso(accion, s.get("config") or s.get("action_config"), prendido=s.get("is_enabled", True),
                ramas=s.get("branches"), convertir=paso_de_automatizacion)


# ─────────────────────────────────────────── secuencias (mensajes directos)

def _secuencia(s: dict) -> dict:
    return {
        "id": s.get("uid"),
        "nombre": s.get("name") or "Sin nombre",
        "descripcion": corto(s.get("description")),
        "prendida": bool(s.get("is_enabled")),
        "entrada": entrada(s.get("auto_enroll_trigger")),
        "condiciones": [condicion(c) for c in s.get("auto_enroll_conditions") or []],
        "salida": [condicion(c) for c in s.get("exit_conditions") or []],
        "limite_diario": s.get("daily_enrollment_limit"),
        "pasos_total": s.get("step_count"),
        "en_curso": s.get("active_enrollments"),
        "actualizada": s.get("updated_at"),
    }


def secuencias(mcp: ClienteMCP) -> dict:
    datos = mcp.herramienta("list_sequences", {})
    lista = [_secuencia(s) for s in (datos.get("sequences") if isinstance(datos, dict) else None) or []
             if isinstance(s, dict) and s.get("uid")]
    lista.sort(key=lambda s: (not s["prendida"], s["nombre"].casefold()))
    return {"secuencias": lista}


def secuencia(mcp: ClienteMCP, uid: str) -> dict:
    s = mcp.herramienta("get_sequence", {"sequence_uid": uid})
    if not isinstance(s, dict) or not s.get("uid"):
        raise LookupError(uid)
    stats = s.get("enrollment_stats") or {}
    return {
        **_secuencia(s),
        "pasos": [paso_de_secuencia(p) for p in s.get("steps") or []],
        "inscritos": {"en_curso": stats.get("active"), "pausados": stats.get("paused"),
                      "terminaron": stats.get("completed"), "salieron": stats.get("exited"),
                      "cancelados": stats.get("cancelled")},
    }


# ─────────────────────────────────────────── automatizaciones (workflows)

def _automatizacion(w: dict) -> dict:
    return {
        "id": w.get("uid"),
        "nombre": w.get("name") or "Sin nombre",
        "descripcion": corto(w.get("description")),
        "prendida": bool(w.get("is_enabled")),
        "disparador": w.get("trigger_type"),
        "acciones_total": w.get("actions_count"),
        "limite_diario": w.get("daily_limit"),
        "ultima_corrida": w.get("last_run_at"),
    }


def automatizaciones(mcp: ClienteMCP) -> dict:
    datos = mcp.herramienta("list_workflows", {})
    lista = [_automatizacion(w) for w in (datos.get("workflows") if isinstance(datos, dict) else None) or []
             if isinstance(w, dict) and w.get("uid")]
    grupos = []
    for tipo, nombre in DISPARADORES:
        estas = sorted((a for a in lista if a["disparador"] == tipo),
                       key=lambda a: (not a["prendida"], a["nombre"].casefold()))
        grupos.append({"tipo": tipo, "nombre": nombre, "automatizaciones": estas})
    return {"disparadores": grupos}


def automatizacion(mcp: ClienteMCP, uid: str) -> dict:
    w = mcp.herramienta("get_workflow", {"workflow_uid": uid})
    if not isinstance(w, dict) or not w.get("uid"):
        raise LookupError(uid)
    cfg = w.get("config") or {}
    pasos = cfg.get("steps") or cfg.get("actions") or []
    stats = w.get("stats") or {}
    return {
        **_automatizacion(w),
        "cuando": entrada(cfg.get("trigger") or {"type": w.get("trigger_type")}),
        "pausa_por_miembro": tiempo(cfg.get("cooldown_days"), "days"),
        "pasos": [paso_de_automatizacion(p) for p in pasos],
        "corridas": {"total": stats.get("total_runs"), "bien": stats.get("successful_runs"),
                     "fallaron": stats.get("failed_runs"), "pendientes": stats.get("pending_actions")},
    }
