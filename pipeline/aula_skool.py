"""G4 — la lección de una clase en el Aula (classroom) de Skool, por el MCP de StickyHive.

docs/AULA-GRABACIONES.md, «La lección en el Aula (G4)». Decisiones del dueño (9-dic-2026):
  - cada curso del OS va a un curso y una sección FIJOS de Skool (`media/library/aula/skool.json`),
    salvo los que traen `opciones` (Vende 24/7): ahí la carpeta se elige al subir (`seccion` de la
    clase; sin elegir = la raíz del curso);
  - la lección se crea en BORRADOR, se le pone el video de Loom, la duración y el resumen, y solo
    entonces se publica: nadie ve una lección sin video;
  - retirar la despublica (no la borra: se puede deshacer); sustituir le cambia el video a la MISMA
    lección (conserva su liga y sus comentarios).

Herramientas del MCP (las mismas credenciales que el post, `STICKYHIVE_API_KEY`):
  - `create_course_page` {course_id, parent_id, title, state}: parent_id = el curso o la sección;
    state 1 = borrador, 2 = publicada. No recibe posición: la lección queda al final;
  - `update_course_page` {page_id, title, content, video_link, video_len_ms}: content en el formato
    v2 de Skool («[v2]» + nodos ProseMirror en JSON);
  - `publish_course_item` / `unpublish_course_item` {item_id};
  - `get_job` {job_id}: las escrituras en Skool pueden quedar «en cola» y se terminan aquí.

Por confirmar en la primera corrida real (solo se probó la LECTURA de cursos, el 9-dic):
  - con qué llave devuelve `create_course_page` el id de la página (se busca `id`/`page_id`/
    `module_id`, arriba o dentro de `page`/`module`/`result`), y si responde con un job;
  - que Skool acepte la liga de Loom en `video_link` (Skool sí incrusta Loom a mano).
"""
from __future__ import annotations

import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path

import requests

from pipeline.aula_stickyhive import ClienteMCP, ErrorPost, FaltaConfig, SinAcceso

__all__ = ["Aula", "ErrorPost", "FaltaConfig", "SinAcceso", "Pendiente", "SinCurso",
           "SeccionInvalida", "mapa", "destino", "opciones", "tiene_lugar", "validar_seccion",
           "url", "de_url", "titulo", "contenido", "desde_entorno"]

MAPA = Path(__file__).resolve().parent.parent / "media" / "library" / "aula" / "skool.json"
TITULO_MAX = 50                # Skool: título de una página del Aula
BORRADOR, PUBLICADA = 1, 2
ESPERA_JOB_S = 2.0             # dentro de una llamada: cuánto esperar entre preguntas a get_job
CONSULTAS_JOB = 8              # ~15 s; después el paso suelta (Esperar) y vuelve a preguntar
JOB_LISTO, JOB_FALLO = "completed", ("failed", "error", "cancelled")


class Pendiente(ErrorPost):
    """StickyHive dejó la escritura en cola: `job_id` para preguntar después (get_job)."""

    def __init__(self, job_id: str):
        super().__init__(f"job en cola: {job_id}")
        self.job_id = job_id


class SinCurso(LookupError):
    """El curso del OS no está en el mapa al Aula de Skool."""


class SeccionInvalida(ValueError):
    """La carpeta elegida no es una de las opciones de ese curso."""


# ---------------------------------------------------------------------------
# el mapa

@lru_cache(maxsize=1)
def _mapa_cacheado(ruta: str) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def mapa(ruta: Path | None = None) -> dict:
    return _mapa_cacheado(str(ruta or MAPA))


def tiene_lugar(curso: str | None, datos: dict | None = None) -> bool:
    """¿El curso del OS tiene curso de Skool en el mapa? (Sin él, `subir_aula` no sabe adónde ir.)"""
    datos = mapa() if datos is None else datos
    return bool(curso) and curso in datos["cursos"]


def opciones(datos: dict | None = None) -> dict[str, list[dict]]:
    """{curso del OS: [{id, titulo}]}: los cursos donde la carpeta se elige al subir."""
    datos = mapa() if datos is None else datos
    return {curso: [{"id": o["id"], "titulo": o["titulo"]} for o in d["opciones"]]
            for curso, d in datos["cursos"].items() if d.get("opciones")}


def validar_seccion(curso: str | None, seccion, datos: dict | None = None) -> str | None:
    """La `seccion` que manda el admin al crear la lección: None, o el id de una de las opciones del
    curso. Cualquier otra cosa (o una sección en un curso sin opciones) es SeccionInvalida."""
    if seccion is None:
        return None
    if not isinstance(seccion, str) or not curso:
        raise SeccionInvalida(seccion)
    ids = {o["id"] for o in opciones(datos).get(curso, [])}
    if seccion not in ids:
        raise SeccionInvalida(seccion)
    return seccion


def destino(curso: str, seccion: str | None = None, datos: dict | None = None) -> dict:
    """Adónde va la lección: {curso_id, curso_nombre, padre, seccion, seccion_titulo}. `padre` es lo
    que va en `parent_id`: la sección, o el curso mismo si va a la raíz."""
    datos = mapa() if datos is None else datos
    d = datos["cursos"].get(curso)
    if not d:
        raise SinCurso(curso)
    if d.get("opciones"):
        elegida = next((o for o in d["opciones"] if o["id"] == seccion), None)
        sec = elegida or d.get("seccion")
    else:
        sec = d.get("seccion")
    return {"curso_id": d["curso_id"], "curso_nombre": d["curso_nombre"],
            "padre": sec["id"] if sec else d["curso_id"], "seccion": sec["id"] if sec else None,
            "seccion_titulo": sec["titulo"] if sec else None}


def url(curso_nombre: str, pagina: str, datos: dict | None = None) -> str:
    datos = mapa() if datos is None else datos
    return f"{datos['comunidad'].rstrip('/')}/classroom/{curso_nombre}?md={pagina}"


_LIGA = re.compile(r"/classroom/([0-9a-f]{8})\?md=([0-9a-f]{32})(?:&|$)")


def de_url(liga: str | None, datos: dict | None = None) -> dict | None:
    """OS·43.4: la liga de una lección de NUESTRA comunidad (la forma que da `url`) → {curso_nombre,
    pagina, curso_id, url}. `curso_id` sale del mapa (None si ese curso de Skool no está en él).
    None si no es una liga de lección (otra comunidad, «POR-LLENAR», Loom…)."""
    datos = mapa() if datos is None else datos
    base = datos["comunidad"].rstrip("/")
    if not isinstance(liga, str) or not liga.startswith(base + "/classroom/"):
        return None
    m = _LIGA.search(liga[len(base):])
    if not m:
        return None
    curso_nombre, pagina = m.groups()
    curso_id = next((d["curso_id"] for d in datos["cursos"].values()
                     if d.get("curso_nombre") == curso_nombre), None)
    return {"curso_nombre": curso_nombre, "pagina": pagina, "curso_id": curso_id,
            "url": url(curso_nombre, pagina, datos)}


def titulo(texto: str) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= TITULO_MAX else texto[:TITULO_MAX - 1].rstrip() + "…"


def contenido(resumen: dict | None) -> str | None:
    """El texto de la lección en el formato v2 de Skool: el resumen y los temas. None sin resumen."""
    if not resumen or not (resumen.get("resumen") or resumen.get("temas")):
        return None
    nodos = []
    if resumen.get("resumen"):
        for parrafo in str(resumen["resumen"]).split("\n\n"):
            if parrafo.strip():
                nodos.append({"type": "paragraph",
                              "content": [{"type": "text", "text": parrafo.strip()}]})
    if resumen.get("temas"):
        nodos.append({"type": "paragraph", "content": [
            {"type": "text", "text": "Temas: ", "marks": [{"type": "bold"}]},
            {"type": "text", "text": ", ".join(str(t) for t in resumen["temas"])}]})
    return "[v2]" + json.dumps(nodos, ensure_ascii=False)


# ---------------------------------------------------------------------------
# respuestas de StickyHive

_LLAVES_ID = ("page_id", "module_id", "id")
_ANIDADOS = ("page", "module", "item", "result", "data")


def _id_pagina(datos) -> str | None:
    if not isinstance(datos, dict):
        return None
    for d in (datos, *(datos[k] for k in _ANIDADOS if isinstance(datos.get(k), dict))):
        for k in _LLAVES_ID:
            if isinstance(d.get(k), str) and d[k]:
                return d[k]
    return None


def _estado(datos) -> str:
    return str((datos or {}).get("status") or (datos or {}).get("state") or "").lower() \
        if isinstance(datos, dict) else ""


def _job(datos) -> tuple[str | None, str | None]:
    """(job_id, status) si la respuesta es un trabajo en cola; (None, None) si es el resultado."""
    if isinstance(datos, dict) and isinstance(datos.get("job_id"), str) and _estado(datos):
        return datos["job_id"], _estado(datos)
    return None, None


def _resultado(datos) -> dict:
    r = datos.get("result") if isinstance(datos, dict) else None
    return r if isinstance(r, dict) else {}


class Aula:
    """Las operaciones de una lección en el Aula. Cada una devuelve ya terminada, o levanta Pendiente
    con el job para volver a preguntar (`terminar`)."""

    def __init__(self, mcp: ClienteMCP, *, dormir=time.sleep):
        self.mcp, self._dormir = mcp, dormir

    def _resolver(self, datos):
        job, estado = _job(datos)
        if job is None:
            return datos
        if estado == JOB_LISTO:
            return _resultado(datos)
        if estado in JOB_FALLO:
            raise ErrorPost(f"StickyHive: el job terminó en {estado}")
        return self.terminar(job, estado=estado)

    def terminar(self, job_id: str, *, estado: str | None = None):
        """Pregunta por el job hasta que termine (unos segundos); si sigue, Pendiente."""
        for i in range(CONSULTAS_JOB):
            if estado != "queued" or i:
                datos = self.mcp.herramienta("get_job", {"job_id": job_id})
                estado = _estado(datos)
                if estado == JOB_LISTO:
                    return _resultado(datos)
                if estado in JOB_FALLO:
                    raise ErrorPost(f"StickyHive: el job terminó en {estado}")
            self._dormir(ESPERA_JOB_S)
        raise Pendiente(job_id)

    def crear(self, curso_id: str, padre: str, titulo_: str) -> str:
        datos = self._resolver(self.mcp.herramienta("create_course_page", {
            "course_id": curso_id, "parent_id": padre, "title": titulo(titulo_),
            "state": BORRADOR}))
        return self.pagina_de(datos)

    @staticmethod
    def pagina_de(datos) -> str:
        pagina = _id_pagina(datos)
        if not pagina:
            raise ErrorPost("create_course_page no devolvió un id de página que reconozca")
        return pagina

    def actualizar(self, pagina: str, *, titulo_: str | None = None, texto: str | None = None,
                   video: str | None = None, video_ms: int | None = None) -> None:
        args: dict = {"page_id": pagina}
        if titulo_:
            args["title"] = titulo(titulo_)
        if texto:
            args["content"] = texto
        if video:
            args["video_link"] = video
            if video_ms:
                args["video_len_ms"] = int(video_ms)
        self._resolver(self.mcp.herramienta("update_course_page", args))

    def publicar(self, pagina: str) -> None:
        self._resolver(self.mcp.herramienta("publish_course_item", {"item_id": pagina}))

    def despublicar(self, pagina: str) -> None:
        self._resolver(self.mcp.herramienta("unpublish_course_item", {"item_id": pagina}))


def desde_entorno(*, http=requests) -> Aula:
    clave = os.getenv("STICKYHIVE_API_KEY", "").strip()
    if not clave:
        raise FaltaConfig("Falta en el entorno: STICKYHIVE_API_KEY")
    return Aula(ClienteMCP(clave, http=http))
