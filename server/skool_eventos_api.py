"""POST /api/skool/eventos: StickyHive avisa que alguien entró, se fue, va a cancelar, regresó o le rechazaron la tarjeta.

Ruta PÚBLICA (StickyHive no trae el token de Cognito: está en `auth.RUTAS_PUBLICAS`). Su puerta es un
secreto compartido, `SKOOL_EVENTOS_SECRETO`, que vive en SSM (lo sube `tools/ssm_env.py`) y que el
dueño pega en StickyHive. Llega de una de dos formas, según lo que deje configurar StickyHive:

  - en el encabezado `Authorization: Bearer <secreto>`, si su integración de webhook deja ponerlo;
  - o dentro del JSON, en el campo `secreto`, con «Send Custom Webhook».

El cuerpo que se espera es el JSON propio de «Send Custom Webhook» (docs/os-v4/HANDOFF-ADMIN.md, «Bajas de
Skool»):

    {"secreto": "…", "evento": "member_churned", "correo": "{{member.email}}",
     "cuando": "{{member.churned_at}}", "skool_id": "{{member.id}}"}

El alta (`member_joined`) trae además `"nombre": "{{member.name}}"` (o `first_name` y `last_name`, que
se juntan) y crea la fila del miembro si no existe (`skool_eventos.alta`). Un correo con dominio
sospechoso («gmial.com») entra en 'revisar', igual que en la carga del CSV.

No se sabe todavía cómo lo envuelve StickyHive, así que cada campo se busca arriba y hasta dos niveles
adentro (`data`, `member`…). También se aceptan los nombres de StickyHive: `event_name` por `evento`,
`email` por `correo`, `access_ends_at` por `acceso_termina` y la fecha propia de cada evento por
`cuando`. Si `cuando` no se puede leer (p. ej. la variable no se llenó), vale la hora en que llegó.

Donde está encendido el servicio de fotos (SKOOL_FOTOS_COLA_URL), un alta que sí cambió algo le avisa
que traiga la foto de esa persona (`worker/skool_fotos.py`). StickyHive tiene una sola URL de webhook
para toda la cuenta: por eso ese aviso sale de aquí y no de una ruta aparte.

Lo que se cuida:
  - **Solo anota** (`pipeline/dynamo/skool_eventos.py`): nadie se suspende solo, y solo el alta crea la
    fila de un miembro.
  - **Ni correos ni texto en los logs**: el log lleva el evento y el resultado.
  - Errores `{"codigo", "texto"}`. Un aviso repetido o de alguien sin fila responde 200 con su
    resultado: reintentarlo no cambiaría nada.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from pipeline import invitaciones as inv

log = logging.getLogger("skool_eventos")

RUTA = "/api/skool/eventos"
VAR_SECRETO = "SKOOL_EVENTOS_SECRETO"
LARGO_MAXIMO_CUERPO = 16_384
LARGO_MAXIMO_CORREO = 254
# un `cuando` del futuro bloquearía los avisos de verdad que lleguen después: se toma la hora de llegada
TOLERANCIA_FUTURO = timedelta(minutes=5)

ERRORES: dict[str, tuple[int, str]] = {
    "no_disponible": (503, "Los avisos de Skool no están configurados en este entorno."),
    "no_nube": (503, "Los avisos de Skool se anotan en DynamoDB, y este entorno todavía no lo usa."),
    "no_autorizado": (401, "Falta el secreto de los avisos de Skool, o no es el correcto."),
    "cuerpo_invalido": (400, "El aviso tiene que ser un objeto JSON."),
    "evento_invalido": (422, "Ese evento no es uno de los que anota la plataforma."),
    "correo_invalido": (422, "El aviso no trae un correo válido."),
    "no_guardado": (503, "No se pudo anotar el aviso ahora. Inténtalo en unos minutos."),
}

# cómo se llama cada dato en el JSON propio y en el de StickyHive
CLAVES_EVENTO = ("evento", "event_name", "event", "event_type", "trigger")
CLAVES_CORREO = ("correo", "email")
CLAVES_ACCESO = ("acceso_termina", "access_ends_at")
LARGO_MAXIMO_NOMBRE = 200
CLAVES_CUANDO = {
    "member_joined": ("cuando", "joined_at"),
    "member_churned": ("cuando", "churned_at"),
    "member_cancelling": ("cuando",),
    "member_renewed": ("cuando", "reactivated_at"),
    "member_card_declined": ("cuando", "billing_declined_at"),
}

router = APIRouter()


def pedir_foto(correo: str) -> None:
    """Encola la foto de quien acaba de entrar. Si falla no pasa nada: el alta ya quedó, y su foto la
    recoge la siguiente sincronización."""
    if not os.getenv("SKOOL_FOTOS_COLA_URL"):
        return
    try:
        from pipeline import jobs
        jobs.encolar_foto_alta(correo)
    except Exception as err:  # noqa: BLE001 — solo la clase del error va al log
        log.warning("skool: no se pidió la foto (%s)", type(err).__name__)


def _error(codigo: str) -> JSONResponse:
    status, texto = ERRORES[codigo]
    return JSONResponse({"detail": {"codigo": codigo, "texto": texto}}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def _niveles(cuerpo: dict) -> list[dict]:
    """El cuerpo y los objetos que trae adentro, hasta dos niveles, en ese orden."""
    uno = [v for v in cuerpo.values() if isinstance(v, dict)]
    dos = [w for v in uno for w in v.values() if isinstance(w, dict)]
    return [cuerpo, *uno, *dos]


def buscar(cuerpo: dict, claves: tuple[str, ...]) -> str | None:
    """El primer texto no vacío con alguna de esas claves, de arriba hacia adentro."""
    for nivel in _niveles(cuerpo):
        for clave in claves:
            valor = nivel.get(clave)
            if isinstance(valor, str) and valor.strip():
                return valor.strip()
    return None


def evento_de(texto: str | None) -> str | None:
    """«member.churned», «Member_Churned» o «member_churned» → «member_churned» (si es de los nuestros)."""
    from pipeline.dynamo import skool_eventos as sk
    if not texto:
        return None
    slug = texto.strip().lower().replace(".", "_").replace("-", "_")
    return slug if slug in sk.EVENTOS else None


def secreto_valido(request: Request, cuerpo: dict, esperado: str) -> bool:
    cabecera = request.headers.get("authorization", "")
    dado = cabecera[7:].strip() if cabecera.lower().startswith("bearer ") else ""
    dado = dado or buscar(cuerpo, ("secreto",)) or ""
    return bool(dado) and hmac.compare_digest(dado.encode("utf-8"), esperado.encode("utf-8"))


def instante(texto: str | None):
    """La fecha de un aviso en UTC, o None. Acepta la «Z» final de JavaScript, que
    `datetime.fromisoformat` de Python 3.10 (el de la imagen) todavía no lee."""
    if texto and texto[-1] in "Zz":
        texto = texto[:-1] + "+00:00"
    return inv.fecha(texto)


def _correo(texto: str | None) -> tuple[str | None, bool]:
    """(correo normalizado o None si no sirve, ¿el dominio es sospechoso?)."""
    if not texto:
        return None, False
    from tools import usuarios
    correo, rechazo, sospecha = usuarios.revisar(texto)
    if rechazo or len(correo) > LARGO_MAXIMO_CORREO:
        return None, False
    return correo, bool(sospecha)


def _del_miembro(cuerpo: dict, clave: str) -> str | None:
    """Un texto dentro de un objeto `member` (como lo envuelve StickyHive), a cualquier nivel. Un
    `name` suelto puede ser el de la comunidad: por eso solo se busca dentro de `member`."""
    for nivel in _niveles(cuerpo):
        m = nivel.get("member")
        if isinstance(m, dict) and isinstance(m.get(clave), str) and m[clave].strip():
            return m[clave].strip()
    return None


def lleno(valor: str | None) -> str | None:
    """Una variable de StickyHive que no se llenó («{{member.id}}») no es un dato."""
    return None if not valor or "{{" in valor else valor


def nombre_de(cuerpo: dict) -> str | None:
    """El nombre del alta: `nombre` (el JSON propio), o el `name` del miembro, o su `first_name` +
    `last_name` («nombre apellido»)."""
    nombre = buscar(cuerpo, ("nombre",)) or _del_miembro(cuerpo, "name") or " ".join(
        p for p in (_del_miembro(cuerpo, "first_name"), _del_miembro(cuerpo, "last_name")) if p)
    return lleno(" ".join(nombre.split())[:LARGO_MAXIMO_NOMBRE])


@router.post(RUTA, include_in_schema=False)
async def evento_de_skool(request: Request):
    esperado = os.getenv(VAR_SECRETO, "").strip()
    if not esperado:
        return _error("no_disponible")
    if db.os_backend() != "dynamo":
        return _error("no_nube")
    crudo = await request.body()
    if len(crudo) > LARGO_MAXIMO_CUERPO:
        return _error("cuerpo_invalido")
    try:
        cuerpo = json.loads(crudo or b"null")
    except (ValueError, RecursionError):
        return _error("cuerpo_invalido")
    if not isinstance(cuerpo, dict):
        return _error("cuerpo_invalido")
    if not secreto_valido(request, cuerpo, esperado):
        log.warning("skool: aviso sin secreto válido")
        return _error("no_autorizado")

    evento = evento_de(buscar(cuerpo, CLAVES_EVENTO))
    if not evento:
        return _error("evento_invalido")
    correo, sospechoso = _correo(buscar(cuerpo, CLAVES_CORREO))
    if not correo:
        return _error("correo_invalido")

    from pipeline.dynamo import base
    from pipeline.dynamo import skool_eventos as sk
    ahora = base.ahora()
    cuando = instante(buscar(cuerpo, CLAVES_CUANDO[evento]))
    if cuando is None or cuando > ahora + TOLERANCIA_FUTURO:
        cuando = ahora
    skool_id = lleno(buscar(cuerpo, ("skool_id",)) or _del_miembro(cuerpo, "id"))
    try:
        if evento == sk.ALTA:
            resultado = await run_in_threadpool(sk.alta, correo, cuando, nombre=nombre_de(cuerpo),
                                                skool_id=skool_id,
                                                estado="revisar" if sospechoso else "ok")
        else:
            acceso = instante(buscar(cuerpo, CLAVES_ACCESO)) if evento == "member_cancelling" else None
            resultado = await run_in_threadpool(sk.anotar, correo, evento, cuando,
                                                acceso_termina=acceso, skool_id=skool_id)
    except Exception as err:  # noqa: BLE001 — solo la clase del error va al log
        log.warning("skool: %s no se anotó (%s)", evento, type(err).__name__)
        return _error("no_guardado")
    log.info("skool: %s %s", evento, resultado)
    if evento == sk.ALTA and resultado != sk.REPETIDO:
        await run_in_threadpool(pedir_foto, correo)
    return JSONResponse({"resultado": resultado}, headers={"Cache-Control": "no-store"})
