"""Las preguntas de «Pregúntale a la clase», guardadas SIN NOMBRE para mejorar las clases.

Lo pidió el dueño el 24 dic 2026: quiere clasificarlas, dar recursos extra y mejorar las
respuestas. El aviso de privacidad publicado promete que la pregunta NO se guarda, así que esto
tiene su propio interruptor por entorno (`infra/entornos.py` `guarda_preguntas` → el CDK pone
`AULA_GUARDA_PREGUNTAS=1`): dev sí, prod no hasta que el aviso nuevo esté publicado con el permiso
del dueño. Apagado, no se guarda nada. Solo aplica con la respuesta redactada (`AULA_PREGUNTA_IA=1`).

UNA FILA POR PREGUNTA, en la tabla `sistema` (la única con TTL):

    pk = "PREGUNTA_CLASE"
    sk = "<AAAA-MM-DD>#<16 hex al azar>"   el día de México y un azar: ordena por día y no dice
                                           la hora ni el orden en que llegaron
    texto       la pregunta con correos, teléfonos y ligas tapados (`tapar`)
    dia         el día de México, "AAAA-MM-DD"
    cobertura   "alta" | "parcial" | "ninguna"
    clases      los `leccion_id` citados, en el orden de las fuentes (puede ir vacía)
    caduca      TTL de DynamoDB: la medianoche de México del día `dia` + DIAS (segundos desde 1970)

Lo que NO se guarda: quién la hizo (ni sub, ni correo, ni un hash), la respuesta, ni la hora
exacta (`caduca` sale del DÍA, no del instante, y `sk` lleva un azar, no un reloj). Lo rechazado
por el filtro, lo fuera de tema y lo que falló no se guarda: no se llama a `guardar` (lo decide el
API, `server/os_pregunta_api.py`).

DIAS = 30 (decisión del dueño, 24 dic 2026; lo revisa el 21 ene 2027): cambiarlo es cambiar esta
constante. El TTL de DynamoDB no borra al minuto (puede tardar unos días), así que `listar`
descarta lo que ya pasó de DIAS días aunque siga en la tabla.

`guardar` puede lanzar: quien llama lo envuelve para que guardar nunca tumbe la respuesta.
"""
from __future__ import annotations

import base64
import os
import re
import secrets
from collections import Counter
from datetime import date, datetime, time, timedelta

from boto3.dynamodb.conditions import Key

from pipeline.dynamo import base

PK = "PREGUNTA_CLASE"
DIAS = 30                    # cuánto se guarda una pregunta (decisión del dueño, 24 dic 2026)
POR_PAGINA = 50
COBERTURAS = ("alta", "parcial", "ninguna")

_SK = re.compile(r"^\d{4}-\d{2}-\d{2}#[0-9a-f]{16}$")

# Lo que se tapa antes de guardar. El orden importa: primero correos (traen puntos de dominio),
# luego ligas (con y sin http), luego teléfonos (8 dígitos o más, con espacios, guiones, puntos o
# paréntesis: un año, un precio corto o «3 pasos» no se tocan).
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
_FIN_DE_LIGA = r"(?:\S*[^\s.,;:!?¿¡)\]}»\"'])?"      # sin la puntuación que la sigue
_LIGA = re.compile(
    r"(?:https?://|www\.)" + _FIN_DE_LIGA
    + r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|mx|net|org|io|ai|app|co|es|xyz|dev|me|info|biz|ly|gl|link|"
    r"site|online|store|shop|tv|us|ar|cl|pe|uy|ec|bo|py|ve|gt|hn|sv|ni|cr|pa|do|cu|pr)\b"
    r"(?:/" + _FIN_DE_LIGA + ")?",
    re.IGNORECASE | re.UNICODE)
_TELEFONO = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")
_FECHA = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}")


class CursorInvalido(ValueError):
    """El `desde` del admin no es un cursor que haya dado `listar`."""


def encendido() -> bool:
    """El interruptor del entorno (`AULA_GUARDA_PREGUNTAS`, lo pone el CDK). Apagado = nada."""
    return (os.getenv("AULA_GUARDA_PREGUNTAS") or "").strip() == "1"


def _tapar_telefono(m: re.Match) -> str:
    trozo = m.group(0)
    if _FECHA.fullmatch(trozo.strip()) or sum(ch.isdigit() for ch in trozo) < 8:
        return trozo                       # una fecha, un año, un precio corto: se quedan
    return "[teléfono]"


def tapar(texto: str) -> str:
    """La pregunta con correos, ligas y teléfonos cambiados por [correo], [liga] y [teléfono]."""
    texto = _CORREO.sub("[correo]", texto)
    texto = _LIGA.sub("[liga]", texto)
    texto = _TELEFONO.sub(_tapar_telefono, texto)
    return " ".join(texto.split())


def primer_dia(hoy: date) -> date:
    """El día más viejo que todavía se muestra: hoy y los DIAS − 1 anteriores."""
    return hoy - timedelta(days=DIAS - 1)


def caduca(dia: date) -> int:
    """La medianoche de México de `dia` + DIAS: ahí deja de mostrarse y DynamoDB la puede borrar."""
    return base.epoca(datetime.combine(dia + timedelta(days=DIAS), time(0), tzinfo=base.ZONA))


def guardar(texto: str, cobertura: str, clases: list[str]) -> None:
    """Una fila nueva, sin nadie y sin hora. Lanza si DynamoDB falla."""
    if cobertura not in COBERTURAS:
        raise ValueError(f"cobertura desconocida: {cobertura!r}")
    dia = base.dia_mexico()
    base.tabla("sistema").put_item(Item={
        "pk": PK, "sk": f"{dia.isoformat()}#{secrets.token_hex(8)}",
        "texto": tapar(texto), "dia": dia.isoformat(), "cobertura": cobertura,
        "clases": list(dict.fromkeys(str(c) for c in clases)), "caduca": caduca(dia),
    })


def _cursor(sk: str) -> str:
    return base64.urlsafe_b64encode(sk.encode()).decode().rstrip("=")


def _de_cursor(cursor: str) -> str:
    try:
        sk = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except Exception:  # noqa: BLE001
        raise CursorInvalido("cursor ilegible") from None
    if not _SK.match(sk):
        raise CursorInvalido("cursor con otra forma")
    return sk


def listar(cobertura: str | None = None, desde: str | None = None,
           por_pagina: int | None = None) -> dict:
    """Lo de los últimos DIAS días, de lo más nuevo a lo más viejo:

        {"total", "por_cobertura": {"alta", "parcial", "ninguna"},
         "por_clase": [(leccion_id, veces)], "preguntas": [{"texto", "dia", "cobertura", "clases"}],
         "siguiente": cursor | None}

    `por_cobertura` es de TODO (sin el filtro, para las pestañas); `total`, `por_clase` y las
    preguntas respetan `cobertura`. `desde` es el `siguiente` de la página anterior."""
    if cobertura is not None and cobertura not in COBERTURAS:
        raise ValueError(f"cobertura desconocida: {cobertura!r}")
    por_pagina = por_pagina or POR_PAGINA
    hasta_sk = _de_cursor(desde) if desde else None
    primero = primer_dia(base.dia_mexico()).isoformat()
    filas = base.consultar_todo(
        base.tabla("sistema"),
        KeyConditionExpression=Key("pk").eq(PK) & Key("sk").gte(primero),
        ScanIndexForward=False)
    # el TTL puede tardar días: lo vencido se descarta aquí aunque siga en la tabla
    vigentes = [f for f in filas if str(f.get("dia", "")) >= primero
                and f.get("cobertura") in COBERTURAS]
    vigentes.sort(key=lambda f: f["sk"], reverse=True)

    por_cobertura = {c: 0 for c in COBERTURAS}
    for f in vigentes:
        por_cobertura[f["cobertura"]] += 1
    elegidas = [f for f in vigentes if cobertura is None or f["cobertura"] == cobertura]
    veces = Counter(c for f in elegidas for c in dict.fromkeys(f.get("clases") or []))

    pendientes = [f for f in elegidas if hasta_sk is None or f["sk"] < hasta_sk]
    pagina = pendientes[:por_pagina]
    siguiente = _cursor(pagina[-1]["sk"]) if len(pendientes) > por_pagina else None
    return {
        "total": len(elegidas),
        "por_cobertura": por_cobertura,
        "por_clase": sorted(veces.items(), key=lambda kv: (-kv[1], kv[0])),
        "preguntas": [{"texto": str(f.get("texto", "")), "dia": str(f["dia"]),
                       "cobertura": f["cobertura"], "clases": [str(c) for c in f.get("clases") or []]}
                      for f in pagina],
        "siguiente": siguiente,
    }
