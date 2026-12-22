"""Leer la lista de miembros de la comunidad de Skool, con la sesión de una cuenta que la administra.

Skool no tiene API de miembros. Su página `/<comunidad>/-/members?p=N` ya trae la lista en JSON, en el
`<script id="__NEXT_DATA__">`: 30 personas por página, con su id, su nombre, su foto y cuándo entró.
Aquí se lee esa página tal cual, una por una y con pausa, y se queda SOLO con lo que hace falta para
ponerle su foto a cada quien (`pipeline/skool_fotos.py`). Ni nivel, ni bio, ni respuestas.

Hay dos caminos, y los dos terminan en la misma `Lectura`:

  - `leer`: la pide este servidor con la cookie `auth_token` de la cuenta secundaria.
  - `de_archivo`: el archivo que baja `tools/skool_lector.js` desde el navegador de esa cuenta.

LO QUE NO HACE: disfrazarse. Dice quién es en su User-Agent. Si Skool contesta que no (403, 429, un
reto), se detiene y devuelve `bloqueado`: no reintenta, no cambia de IP ni imita un navegador. Las
reglas de Skool piden no automatizar solicitudes (docs/os-v4/SKOOL-FOTOS.md): por eso es una lectura
corta, con pausa, y solo cuando alguien entra o cuando el dueño la pide.

La cookie abre la cuenta entera: solo viaja a www.skool.com, sin seguir redirecciones, y nunca se
imprime. Los errores llevan solo su código.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape

from pipeline import invitaciones as inv

WEB = "https://www.skool.com"
GRUPO = "irremplazables"
AGENTE = "irremplazables-os/1 (+https://irremplazables.xyz)"
PAUSA_S = 1.5
TIMEOUT_S = 20
PAGINAS_MAXIMO = 60                  # 1,800 personas: de sobra para la comunidad, y un freno
CUERPO_MAXIMO = 8 * 1024 * 1024

SESION_VENCIDA, BLOQUEADO, SIN_ACCESO, FORMATO, FALLA = (
    "sesion_vencida", "bloqueado", "sin_acceso", "formato", "falla")
# con estos no tiene caso volver a tocar Skool hasta que el dueño haga algo
DETIENEN = frozenset({SESION_VENCIDA, BLOQUEADO, SIN_ACCESO, FORMATO})

_GRUPO_OK = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


class LecturaError(Exception):
    """No se pudo leer una página. `codigo` es uno de los de arriba; sin más detalle a propósito."""

    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.codigo = codigo


@dataclass(frozen=True)
class Persona:
    uid: str                         # el id de la persona en Skool (32 hex): el que se guarda
    nombre: str = ""
    membresia: str | None = None     # el id de su lugar en ESTA comunidad
    foto: str | None = None
    entro: datetime | None = None
    correo: str | None = None        # Skool casi siempre lo manda vacío


@dataclass
class Lectura:
    personas: list[Persona] = field(default_factory=list)
    total: int | None = None         # las que Skool dice que hay
    paginas: int = 0                 # las que se leyeron
    error: str | None = None         # por qué se detuvo, si se detuvo

    @property
    def completa(self) -> bool:
        return self.error is None and self.total is not None and len(self.personas) >= self.total


# ---------------------------------------------------------------------------
# de JSON a personas

def _texto(valor) -> str:
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def _dict(valor) -> dict:
    return valor if isinstance(valor, dict) else {}


def _entero(valor) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else None


def fecha(valor) -> datetime | None:
    """«2026-10-01T18:21:00.123456789Z» → UTC. None si no se entiende."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    t = re.sub(r"[zZ]$", "+00:00", valor.strip())
    t = re.sub(r"(\.\d{6})\d+", r"\1", t)
    try:
        return inv.fecha(t)
    except ValueError:
        return None


def persona(usuario) -> Persona | None:
    """Un elemento de `pageProps.users` → Persona, o None si no trae id."""
    u = _dict(usuario)
    uid = _texto(u.get("id"))
    if not uid:
        return None
    meta, miembro = _dict(u.get("metadata")), _dict(u.get("member"))
    nombre = _texto(f"{_texto(u.get('firstName'))} {_texto(u.get('lastName'))}")
    correo = inv.normalizar_correo(_texto(u.get("email")))
    return Persona(
        uid=uid, nombre=nombre, membresia=_texto(miembro.get("id")) or None,
        foto=_texto(meta.get("pictureProfile")) or _texto(meta.get("pictureBubble")) or None,
        entro=fecha(miembro.get("approvedAt")) or fecha(miembro.get("createdAt")),
        correo=correo if "@" in correo else None)


def de_pagina(html: str) -> tuple[list[Persona], int | None, int | None]:
    """El HTML de la página de miembros → (personas, total, cuántas páginas hay)."""
    m = _NEXT.search(html or "")
    if not m:
        raise LecturaError(FORMATO)
    crudo = m.group(1)
    try:
        datos = json.loads(crudo)
    except ValueError:
        try:
            datos = json.loads(unescape(crudo))
        except (ValueError, RecursionError):
            raise LecturaError(FORMATO) from None
    except RecursionError:
        raise LecturaError(FORMATO) from None
    props = _dict(_dict(_dict(datos).get("props")).get("pageProps"))
    usuarios = props.get("users")
    if not isinstance(usuarios, list):
        raise LecturaError(FORMATO)
    return ([p for p in map(persona, usuarios) if p],
            _entero(props.get("total")), _entero(props.get("totalPages")))


# ---------------------------------------------------------------------------
# pedirla

def _pedir(http, url: str, cookie: str) -> str:
    """Una página. La cookie va en su encabezado y no se siguen redirecciones: nunca sale de Skool."""
    try:
        r = http.get(url, headers={"User-Agent": AGENTE, "Accept": "text/html",
                                   "Cookie": f"auth_token={cookie}"},
                     timeout=TIMEOUT_S, allow_redirects=False)
    except Exception:  # noqa: BLE001 — red caída o timeout; el texto del error puede traer la URL
        raise LecturaError(FALLA) from None
    estado = r.status_code
    if estado in (301, 302, 303, 307, 308):
        destino = str(r.headers.get("location") or "").lower()
        raise LecturaError(SESION_VENCIDA if "login" in destino else SIN_ACCESO)
    if estado == 401:
        raise LecturaError(SESION_VENCIDA)
    if estado == 404:
        raise LecturaError(SIN_ACCESO)
    if estado in (202, 403, 405, 429):
        raise LecturaError(BLOQUEADO)
    if estado != 200:
        raise LecturaError(FALLA)
    if len(r.content) > CUERPO_MAXIMO:
        raise LecturaError(FORMATO)
    return r.content.decode("utf-8", errors="replace")


def leer(cookie: str, *, grupo: str = GRUPO, http=None, paginas_maximo: int = PAGINAS_MAXIMO,
         basta=None, dormir=time.sleep) -> Lectura:
    """La lista, página por página y sin repetidos. Si algo la detiene, regresa lo leído hasta ahí con
    su `error`. `basta(personas)` permite terminar antes (ya apareció a quien se buscaba)."""
    if not _GRUPO_OK.match(grupo):
        raise ValueError("comunidad no válida")
    cookie = (cookie or "").strip()
    if not cookie or re.search(r"[\s;,]", cookie):
        return Lectura(error=SESION_VENCIDA)
    if http is None:
        import requests
        http = requests
    salida, vistos, hay = Lectura(), {}, None
    for n in range(1, max(1, min(paginas_maximo, PAGINAS_MAXIMO)) + 1):
        if n > 1:
            dormir(PAUSA_S)
        try:
            personas, total, paginas = de_pagina(_pedir(http, f"{WEB}/{grupo}/-/members?p={n}", cookie))
        except LecturaError as err:
            salida.error = err.codigo
            break
        salida.paginas = n
        salida.total = total if total is not None else salida.total
        hay = paginas if paginas is not None else hay
        if n == 1 and not personas:       # la cuenta que lee es miembro: vacía nunca está
            salida.error = SIN_ACCESO
            break
        nuevas = [p for p in personas if p.uid not in vistos]
        for p in nuevas:
            vistos.setdefault(p.uid, p)
        # Skool a veces repite la primera página en todas: seguir pidiendo no trae a nadie más
        if not nuevas or (hay is not None and n >= hay):
            break
        if basta is not None and basta(list(vistos.values())):
            break
    salida.personas = list(vistos.values())
    return salida


# ---------------------------------------------------------------------------
# el archivo del navegador

def de_archivo(datos) -> Lectura:
    """Lo que baja `tools/skool_lector.js`: {version: 1, total, personas: [{uid, nombre, …}]}."""
    d = _dict(datos)
    filas = d.get("personas")
    if d.get("version") != 1 or not isinstance(filas, list):
        raise LecturaError(FORMATO)
    vistos: dict[str, Persona] = {}
    for f in map(_dict, filas):
        uid = _texto(f.get("uid"))
        if not uid:
            continue
        correo = inv.normalizar_correo(_texto(f.get("correo")))
        vistos.setdefault(uid, Persona(
            uid=uid, nombre=_texto(f.get("nombre")), membresia=_texto(f.get("membresia")) or None,
            foto=_texto(f.get("foto")) or None, entro=fecha(f.get("entro")),
            correo=correo if "@" in correo else None))
    return Lectura(personas=list(vistos.values()), total=_entero(d.get("total")),
                   paginas=_entero(d.get("paginas")) or 0)
