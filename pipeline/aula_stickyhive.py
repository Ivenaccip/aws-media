"""El post de una clase en Skool, por el servidor MCP de StickyHive (docs/AULA-GRABACIONES.md, C-D3).

StickyHive no redacta: el texto lo redactamos nosotros y lo aprueba el admin. Aquí solo se publica y
se borra, con tres herramientas de su MCP (https://stickyhive.ai/mcp/, clave Bearer):

  - `create_scheduled_post` {title, content, space_uid}: sin `scheduled_time` queda en borrador;
  - `publish_post_now` {post_uid}: lo manda a publicar (StickyHive lo hace en segundo plano);
  - `list_scheduled_posts` {space_uid, limit}: su `status` (pending, publishing, published, failed,
    expired);
  - `delete_scheduled_post` {post_uid}.

Por confirmar en la primera corrida real (se probó solo la lectura del workspace, el 9-dic):
  - con qué llave devuelven el uid y la liga del post ya publicado (se busca `uid`/`post_uid` y la
    primera liga de skool.com);
  - si `delete_scheduled_post` quita de Skool un post YA publicado (su descripción dice «scheduled»).

Las claves (STICKYHIVE_API_KEY) y el espacio (STICKYHIVE_ESPACIO, el uid del espacio de Skool
donde van los anuncios) salen del entorno: en la Lambda, del parámetro de SSM. Nunca se imprimen.
"""
from __future__ import annotations

import json
import os
import time

import requests

from pipeline.aula_loom import _leer_sse, _texto_resultado

URL_MCP = "https://stickyhive.ai/mcp/"
PROTOCOLO = "2025-06-18"
REINTENTOS = 4
ESPERA_S = 2.0
TIMEOUT = (15, 60)
TITULO_MAX = 200

# status de list_scheduled_posts
PUBLICADO, FALLIDO = "published", ("failed", "expired")


class ErrorPost(RuntimeError):
    pass


class SinAcceso(ErrorPost):
    pass


class FaltaConfig(ErrorPost):
    pass


class ClienteMCP:
    """Lo mínimo de MCP por HTTP (initialize, notifications/initialized, tools/call) con Bearer."""

    def __init__(self, clave: str, *, url: str = URL_MCP, http=requests, dormir=time.sleep):
        self._url, self._http, self._dormir = url, http, dormir
        self._cabeceras = {"Authorization": f"Bearer {clave}", "Content-Type": "application/json",
                           "Accept": "application/json, text/event-stream"}
        self._id = 0
        self._iniciado = False

    def _mandar(self, cuerpo: dict):
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                r = self._http.request("POST", self._url, headers=self._cabeceras, json=cuerpo,
                                       timeout=TIMEOUT)
            except (requests.ConnectionError, requests.Timeout) as e:
                if ultimo:
                    raise ErrorPost(f"StickyHive no respondió ({type(e).__name__})") from None
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if r.status_code in (401, 403):
                raise SinAcceso(f"StickyHive rechazó la clave ({r.status_code})")
            if (r.status_code == 429 or r.status_code >= 500) and not ultimo:
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if r.status_code >= 400:
                raise ErrorPost(f"StickyHive respondió {r.status_code}: {r.text[:300]}")
            return r
        raise AssertionError("inalcanzable")

    def _pedir(self, metodo: str, params: dict) -> dict:
        self._id += 1
        id_ = self._id
        r = self._mandar({"jsonrpc": "2.0", "id": id_, "method": metodo, "params": params})
        tipo = (r.headers.get("Content-Type") or "").lower()
        msj = _leer_sse(r.text, id_) if "text/event-stream" in tipo else r.json()
        if not isinstance(msj, dict):
            raise ErrorPost(f"Respuesta rara de StickyHive a {metodo}")
        if msj.get("error"):
            e = msj["error"]
            raise ErrorPost(f"{metodo}: {e.get('message')} ({e.get('code')})")
        sesion = r.headers.get("Mcp-Session-Id")
        if sesion:
            self._cabeceras["Mcp-Session-Id"] = sesion
        return msj.get("result") or {}

    def iniciar(self) -> None:
        res = self._pedir("initialize", {"protocolVersion": PROTOCOLO, "capabilities": {},
                                         "clientInfo": {"name": "aula-grabaciones", "version": "1"}})
        self._cabeceras["MCP-Protocol-Version"] = res.get("protocolVersion") or PROTOCOLO
        self._mandar({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._iniciado = True

    def herramienta(self, nombre: str, argumentos: dict):
        if not self._iniciado:
            self.iniciar()
        res = self._pedir("tools/call", {"name": nombre, "arguments": argumentos})
        texto = _texto_resultado(res)
        if res.get("isError"):
            if any(p in texto.casefold() for p in ("unauthorized", "forbidden", "401", "403")):
                raise SinAcceso(f"{nombre}: sin permiso")
            raise ErrorPost(f"{nombre}: {texto[:500]}")
        datos = res.get("structuredContent")
        if datos is None:
            try:
                datos = json.loads(texto) if texto else {}
            except json.JSONDecodeError:
                datos = {"texto": texto}
        return datos


def _uid(datos) -> str | None:
    """El uid del post que se creó: `uid`/`post_uid`, arriba o dentro de `post`."""
    if not isinstance(datos, dict):
        return None
    for d in (datos, datos.get("post") if isinstance(datos.get("post"), dict) else {}):
        for k in ("post_uid", "uid", "id"):
            if isinstance(d.get(k), str) and d[k]:
                return d[k]
    return None


def _liga(datos) -> str | None:
    """La primera liga de Skool que traiga el post (la del post publicado)."""
    if isinstance(datos, dict):
        for k in ("published_url", "post_url", "url", "permalink"):
            v = datos.get(k)
            if _es_de_post(v):
                return v
        datos = list(datos.values())
    if isinstance(datos, list):
        for v in datos:
            if isinstance(v, (dict, list)):
                encontrada = _liga(v)
                if encontrada:
                    return encontrada
            elif _es_de_post(v):
                return v
    return None


def _es_de_post(v) -> bool:
    """Una liga de Skool que no sea la de un espacio (`?c=`) ni la de la comunidad sola."""
    return (isinstance(v, str) and v.startswith("https://www.skool.com/") and "?c=" not in v
            and v.rstrip("/").count("/") >= 4)


def partir(texto: str) -> tuple[str, str]:
    """Título (la primera línea) y cuerpo (lo demás) del texto que aprobó el admin."""
    lineas = texto.strip().splitlines()
    titulo = (lineas[0].strip() if lineas else "")[:TITULO_MAX]
    cuerpo = "\n".join(lineas[1:]).strip()
    return titulo, cuerpo or titulo


class Posts:
    """Las operaciones del post de una clase, en UN espacio de la comunidad."""

    def __init__(self, mcp: ClienteMCP, espacio: str):
        self.mcp, self.espacio = mcp, espacio

    def crear(self, texto: str) -> str:
        titulo, cuerpo = partir(texto)
        datos = self.mcp.herramienta("create_scheduled_post", {
            "title": titulo, "content": cuerpo, "space_uid": self.espacio})
        uid = _uid(datos)
        if not uid:
            raise ErrorPost("create_scheduled_post no devolvió un uid que reconozca")
        return uid

    def publicar(self, uid: str) -> None:
        self.mcp.herramienta("publish_post_now", {"post_uid": uid})

    def estado(self, uid: str) -> tuple[str | None, str | None]:
        """(status, liga) del post, o (None, None) si no sale en la lista."""
        datos = self.mcp.herramienta("list_scheduled_posts",
                                     {"space_uid": self.espacio, "limit": 100})
        for p in (datos.get("posts") if isinstance(datos, dict) else None) or []:
            if isinstance(p, dict) and _uid(p) == uid:
                return p.get("status"), _liga(p)
        return None, None

    def borrar(self, uid: str) -> None:
        self.mcp.herramienta("delete_scheduled_post", {"post_uid": uid})


def desde_entorno(*, http=requests) -> Posts:
    clave = os.getenv("STICKYHIVE_API_KEY", "").strip()
    espacio = os.getenv("STICKYHIVE_ESPACIO", "").strip()
    faltan = [n for n, v in (("STICKYHIVE_API_KEY", clave), ("STICKYHIVE_ESPACIO", espacio))
              if not v]
    if faltan:
        raise FaltaConfig(f"Falta en el entorno: {', '.join(faltan)}")
    return Posts(ClienteMCP(clave, http=http), espacio)
