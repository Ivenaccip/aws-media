"""Grabaciones · G3: el worker que avanza la operación de una lección (docs/AULA-GRABACIONES.md, C5).

El API crea la operación en la clase y encola su id (`server/clases_admin_api.py`); aquí se corren
sus pasos en orden, uno por uno, con escrituras condicionadas a la operación que se leyó
(`clases.grabacion_guardar`): si el admin u otro worker la cambiaron en medio, este se detiene sin
pisar nada.

Reglas:
  - Cada paso es IDEMPOTENTE y anota lo que produjo en `trabajo` (interno, no sale hacia la web) o en
    S3 (`clases/<id>/grabacion/`). Reintentar sigue desde el paso que falló y no vuelve a pagar lo
    hecho: la transcripción y el resumen guardados no se piden otra vez.
  - Lo que cuesta se anota con `costos.sumar("grabaciones", <admin>, usd)` y en `operacion.costo
    .real_usd`. Precios SOLO de tools/pricing.json; sin tarifa no se inventa un cero.
  - `error` de un paso es un texto FIJO para la persona: ni URLs firmadas, ni ARNs, ni el texto de un
    proveedor (eso va al log, y solo el tipo de la excepción).
  - El post no bloquea la clase (C2): una falla después de `publicar` deja la clase en línea y marca
    el post o la operación, nunca `estado = error` en la clase.
  - Esperar (AssemblyAI) no ocupa al worker: el paso dice cuánto esperar y el handler vuelve a encolar
    la clase con ese retraso.

Este módulo no toca la red por su cuenta: todo proveedor llega en `Servicios` (los de verdad los arma
`servicios_reales`; las pruebas pasan falsos).
"""
from __future__ import annotations

import json
import logging
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pipeline import (aula_catalogo, aula_loom, aula_resumen, aula_skool, aula_stickyhive,
                      aula_trozos, grabaciones, transcripcion)

log = logging.getLogger("aula_grabaciones")

HERRAMIENTA = "grabaciones"          # la fila de costos del admin
ESPERA_TRANSCRIPCION_S = 60          # cada cuánto se pregunta a AssemblyAI
LIGA_TRANSCRIPCION_S = 12 * 3600     # vida de la liga firmada que lee AssemblyAI
LIMITE_S = 10 * 60                   # tras esto el worker suelta y vuelve a encolar (Lambda corta a 15)
PASOS_LARGOS = ("subir_loom",)       # solo arrancan en una invocación recién empezada
VISIBILIDAD_LOOM = "PUBLIC"          # C-D5: las clases se ven desde Skool
VISIBILIDAD_RETIRADA = "OWNER"       # C-D4: al retirar o sustituir, privado…
CARPETA_RETIRADAS = "Retiradas"      # …y a esta carpeta (se puede deshacer; Loom no deja borrar)
ESPERA_POST_S = 30                   # cada cuánto se pregunta a StickyHive si ya salió el post
MAX_CONSULTAS_POST = 40              # ~20 min: después se avisa en vez de esperar para siempre
ESPERA_AULA_S = 30                   # G4: cada cuánto se pregunta por una escritura en cola en Skool
MAX_CONSULTAS_AULA = 20              # ~10 min
AULA_BORRADOR, AULA_PUBLICADA, AULA_DESPUBLICADA = "borrador", "publicada", "despublicada"

# textos fijos para la persona (el detalle técnico va al log)
TEXTOS = {
    "transcribir_incierto": "No sabemos si AssemblyAI recibió el video. Revisa su dashboard antes de "
                            "reintentar para no pagar dos veces.",
    "transcribir_error": "AssemblyAI no pudo transcribir el video. Reintenta; si vuelve a fallar, "
                         "revisa que el archivo tenga audio.",
    "transcripcion_vacia": "La transcripción salió vacía: el video no tiene voz que se entienda.",
    "resumir_error": "El resumen no salió bien. Reintenta.",
    "resumir_sin_precio": "El modelo del resumen no tiene precio en la tarifa; no se corre sin él.",
    "cambio_error": "No se pudo poner la clase nueva en lugar de la vieja. Reintenta.",
    "loom_sin_config": "Faltan las claves de Loom (Atlassian) en este entorno.",
    "loom_sin_acceso": "Loom no dejó entrar con la clave guardada: revisa el token de Atlassian y "
                       "su acceso a Loom.",
    "loom_archivo": "Loom no acepta este video (formato, tamaño o duración). Revisa el archivo.",
    "loom_error": "Loom no respondió como se esperaba. Reintenta.",
    "post_sin_config": "Faltan la clave de StickyHive o el espacio de Skool donde van los anuncios.",
    "post_sin_acceso": "StickyHive no dejó entrar con la clave guardada: revísala.",
    "post_error": "StickyHive no pudo publicar el post. Revisa en StickyHive si salió.",
    "post_tarda": "StickyHive no confirmó el post en 20 minutos. Revisa en StickyHive si salió.",
    "post_borrar": "StickyHive no pudo borrar el post: bórralo a mano en Skool.",
    "post_a_mano": "Este post no lo publicó el OS: bórralo a mano en Skool.",
    "aula_sin_config": "Falta la clave de StickyHive en este entorno: la lección no puede ir al Aula "
                       "de Skool.",
    "aula_sin_acceso": "StickyHive no dejó entrar con la clave guardada: revísala.",
    "aula_sin_curso": "Este curso no tiene lugar en el Aula de Skool: agrégalo al mapa "
                      "(skool.json) y reintenta.",
    "aula_error": "StickyHive no pudo guardar la lección en el Aula de Skool. Revisa en Skool si "
                  "quedó un borrador y reintenta.",
    "aula_tarda": "Skool no confirmó la lección en 10 minutos. Revisa en Skool y reintenta.",
    "aula_retirar": "StickyHive no pudo despublicar la lección del Aula: despublícala a mano en "
                    "Skool.",
    "inesperado": "Algo falló en este paso. Reintenta; si se repite, avisa a quien mantiene el OS.",
}


class FallaPaso(Exception):
    """El paso no se pudo hacer. `clave` es la de TEXTOS (lo que ve la persona)."""

    def __init__(self, clave: str):
        super().__init__(clave)
        self.clave = clave


class Esperar(Exception):
    """El paso sigue en otro lado (AssemblyAI): volver a preguntar en `segundos`."""

    def __init__(self, segundos: int):
        super().__init__(segundos)
        self.segundos = segundos


@dataclass
class Servicios:
    """Todo lo que toca la red o la base, para poder probar el worker sin ninguno."""
    tabla: object                                   # pipeline.dynamo.clases (o un falso)
    guardar_json: Callable[[str, dict], None]       # (llave S3, datos)
    leer_json: Callable[[str], dict | None]         # llave S3 → datos o None
    liga_video: Callable[[str], str]                # llave S3 → liga firmada (solo para AssemblyAI)
    transcriptor: Callable[[], object] | None = None    # → transcripcion.AssemblyAI
    resumidor: Callable[[], object] | None = None       # → aula_resumen.OpenAI
    motor: Callable[[], object] | None = None           # → buscador_pinecone.BuscadorPinecone
    loom: Callable[[], object] | None = None            # → aula_loom.Loom
    bajar_video: Callable[[str, Path], None] | None = None  # (llave S3, ruta local) para Loom
    post: Callable[[], object] | None = None            # → aula_stickyhive.Posts
    aula: Callable[[], object] | None = None            # → aula_skool.Aula (G4)
    sumar_costo: Callable[[str, str | None, float | None], object] = lambda *a: None
    pricing: dict | None = None
    terminos: list[str] = field(default_factory=list)
    ahora: Callable[[], str] = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    reloj: Callable[[], float] = time.monotonic


@dataclass
class Resultado:
    """Qué hacer con el mensaje: nada, volver a encolar ya (`seguir`) o tras `esperar_s`."""
    estado: str                 # hecha · esperando · error · detenido · seguir · esperar · nada
    esperar_s: int = 0


# ---------------------------------------------------------------------------
# utilidades

def llave(id_: str, nombre: str) -> str:
    """Dónde guarda el worker lo que produce, junto al video de la clase."""
    return f"clases/{id_}/grabacion/{nombre}.json"


def leccion(fila: dict) -> aula_catalogo.Leccion:
    """La clase como lección del Aula, con la que trocean y resumen las mismas funciones de siempre."""
    return aula_catalogo.Leccion(id=fila.get("leccion_id") or fila["id"], curso=fila["curso"],
                                 orden=int(fila["numero"]), titulo=fila["titulo"],
                                 url=fila.get("liga") or "", archivo=fila.get("nombre_original"))


def _paso(op: dict, nombre: str) -> dict:
    for p in op["pasos"]:
        if p["paso"] == nombre:
            return p
    raise KeyError(nombre)


def siguiente(op: dict, post: dict | None) -> str | None:
    """El paso que toca: el que quedó `en_curso` (se cortó a la mitad) o el primero `pendiente`.
    `publicar_post` solo cuando el admin ya aprobó (post `publicando`) u omitió (`omitido`)."""
    for estado in (grabaciones.EN_CURSO, grabaciones.PENDIENTE):
        for p in op["pasos"]:
            if p["estado"] == estado:
                if p["paso"] == "publicar_post" and (post or {}).get("estado") not in (
                        grabaciones.PUBLICANDO, grabaciones.POST_OMITIDO):
                    return None
                return p["paso"]
    return None


def _sumar(srv: Servicios, op: dict, usd: float | None, quien: str | None) -> None:
    srv.sumar_costo(HERRAMIENTA, quien, usd)
    costo = dict(op.get("costo") or {})
    if usd is None:
        costo["real_sin_precio"] = True
    else:
        costo["real_usd"] = round(float(costo.get("real_usd") or 0) + usd, 6)
    op["costo"] = costo


class _Ctx:
    """Lo que ve un paso: la clase, su `trabajo` (mutable), la operación (mutable) y los servicios.
    `cambios` son columnas de la clase que el paso deja para guardarse junto con su resultado."""

    def __init__(self, fila: dict, trabajo: dict, op: dict, srv: Servicios):
        self.fila, self.trabajo, self.op, self.srv = fila, trabajo, op, srv
        self.cambios: dict = {}

    @property
    def id(self) -> str:
        return self.fila["id"]

    def canonico(self) -> dict:
        datos = self.srv.leer_json(llave(self.id, "transcripcion"))
        if datos is None:
            raise FallaPaso("inesperado")         # `transcribir` dice que la guardó: no debería
        return datos

    def crudos(self) -> list:
        trozos = aula_trozos.trocear_leccion(leccion(self.fila), self.canonico())
        if not trozos:
            raise FallaPaso("transcripcion_vacia")
        return trozos

    def trozos_finales(self) -> list:
        """Los trozos con su contexto y el registro del resumen, listos para Pinecone."""
        crudos = self.crudos()
        resumen = self.srv.leer_json(llave(self.id, "resumen"))
        return aula_resumen.aplicar(leccion(self.fila), crudos, resumen)


# ---------------------------------------------------------------------------
# los pasos

def p_transcribir(c: _Ctx) -> None:
    t = c.trabajo.setdefault("transcribir", {})
    if t.get("listo") and c.srv.leer_json(llave(c.id, "transcripcion")) is not None:
        return
    cli = c.srv.transcriptor()
    if not t.get("id"):
        url = c.srv.liga_video(c.fila["video_key"])
        try:
            t["id"] = cli.crear(url, c.srv.terminos or None)      # AQUÍ se paga
        except transcripcion.EnvioIncierto:
            raise FallaPaso("transcribir_incierto") from None
        raise Esperar(ESPERA_TRANSCRIPCION_S)
    data = cli.consultar(t["id"])
    estado = data.get("status")
    if estado == "error":
        log.warning("clase %s: AssemblyAI devolvió error", c.id)
        t.pop("id", None)                         # reintentar manda otra vez (este no se cobró)
        raise FallaPaso("transcribir_error")
    if estado != "completed":
        raise Esperar(ESPERA_TRANSCRIPCION_S)
    lid = c.fila.get("leccion_id") or c.id
    doc = transcripcion.a_canonico(data, lid, c.fila.get("nombre_original"))
    c.srv.guardar_json(llave(c.id, "transcripcion"), doc)
    t["listo"] = True
    usd = transcripcion.costo_usd(float(c.fila["duracion_s"]), bool(c.srv.terminos), c.srv.pricing)
    _sumar(c.srv, c.op, round(usd, 6), c.op.get("creada_por"))


def p_trocear(c: _Ctx) -> None:
    c.trabajo["trocear"] = {"n": len(c.crudos())}


def p_resumir(c: _Ctx) -> None:
    crudos = c.crudos()
    l = leccion(c.fila)
    actual = c.srv.leer_json(llave(c.id, "resumen"))
    if actual is not None and aula_resumen.vigente(actual, crudos):
        return
    nombre = aula_resumen.modelo()
    if aula_resumen.precio(nombre, c.srv.pricing) is None:
        raise FallaPaso("resumir_sin_precio")
    try:
        respuesta, uso, error = c.srv.resumidor().resumir(l, crudos, nombre)
    except aula_resumen.ErrorResumen:
        raise FallaPaso("resumir_error") from None
    usd = aula_resumen.costo_usd(nombre, uso["entrada"], uso["salida"], uso["cache_leida"],
                                 c.srv.pricing)
    _sumar(c.srv, c.op, usd, c.op.get("creada_por"))    # se cobró aunque la respuesta no sirva
    if error:
        log.warning("clase %s: el resumen no sirvió", c.id)
        raise FallaPaso("resumir_error")
    c.srv.guardar_json(llave(c.id, "resumen"), aula_resumen.armar(l, crudos, respuesta, uso=uso,
                                                                   costo=usd))


def _subir_trozos(c: _Ctx) -> int:
    """Sube los trozos de la lección y DESPUÉS borra los que sobraron de su prefijo (como
    `tools/ingesta_aula.py subir`): un borrado nunca alcanza a un trozo recién subido."""
    registros = [t.registro() for t in c.trozos_finales()]
    motor = c.srv.motor()
    motor.subir(registros)
    nuevas = {r["_id"] for r in registros}
    lid = c.fila.get("leccion_id") or c.id
    sobrantes = [i for i in motor.listar_ids(aula_trozos.prefijo(lid)) if i not in nuevas]
    if sobrantes:
        motor.borrar(sobrantes)
    c.cambios.update({"trozos_n": len(registros), "indexada_en": c.srv.ahora()})
    return len(registros)


def p_subir_rag(c: _Ctx) -> None:
    _subir_trozos(c)


def _liga_loom(c: _Ctx) -> str | None:
    return (c.trabajo.get("loom") or {}).get("url") or (c.fila.get("loom") or {}).get("url")


def _liga_alumno(c: _Ctx) -> str | None:
    """La liga de la clase (OS·43.4): la de su lección en el Aula de Skool, que es lo que ve el alumno;
    sin página, la de Loom; sin Loom, la que ya tenía."""
    pagina = (c.cambios.get("aula") or {}).get("url") or (c.trabajo.get("aula") or {}).get("url")
    return pagina or _liga_loom(c) or c.fila.get("liga")


def p_publicar(c: _Ctx) -> None:
    _publicar_aula(c)
    liga = _liga_alumno(c)
    c.cambios.update({"estado": "lista", "publicada": True, "error": None})
    if liga:
        c.cambios["liga"] = liga


def p_cambio(c: _Ctx) -> None:
    """Sustituir: ocultar la vieja, subir los trozos nuevos con el MISMO `leccion_id` (y borrar los
    sobrantes), y en una transacción archivar la vieja y poner la nueva en su lugar, en línea."""
    vieja = c.fila["sustituye"] if c.fila.get("sustituye") else None
    if vieja is None:                    # ya se hizo (la nueva ya no sustituye a nadie)
        return
    c.trabajo["vieja"] = vieja
    _publicar_aula(c)                    # una página nueva (la vieja no tenía); la heredada ya está
    c.srv.tabla.grabacion_ocultar(vieja)
    _subir_trozos(c)
    cambios = {"estado": "lista", "error": None, **c.cambios}
    liga = _liga_alumno(c)
    if liga:
        cambios["liga"] = liga
    try:
        nueva = c.srv.tabla.grabacion_cambio(c.id, vieja, cambios_nueva=cambios)
    except RuntimeError:
        raise FallaPaso("cambio_error") from None
    c.cambios = {}                       # ya quedaron escritos en la transacción
    c.fila = nueva


def p_borrar_rag(c: _Ctx) -> None:
    lid = c.fila.get("leccion_id") or c.id
    motor = c.srv.motor()
    ids = motor.listar_ids(aula_trozos.prefijo(lid))
    if ids:
        motor.borrar(ids)


def redactar(fila: dict, resumen: dict | None, liga: str | None) -> str:
    """El borrador del post (C-D3: lo redactamos nosotros con el resumen; siempre lo aprueba el
    admin). Sin costo: no llama a ningún modelo."""
    partes = [f"Nueva clase en {fila['curso']}: {fila['titulo']}"]
    if resumen and resumen.get("resumen"):
        partes.append(resumen["resumen"])
    if resumen and resumen.get("temas"):
        partes.append("Temas: " + ", ".join(resumen["temas"]))
    if liga:
        partes.append(liga)
    return grabaciones.validar_texto_post("\n\n".join(partes)[:grabaciones.POST_MAX])


def p_redactar_post(c: _Ctx) -> None:
    resumen = c.srv.leer_json(llave(c.id, "resumen"))
    texto = redactar(c.fila, resumen, c.cambios.get("liga") or c.fila.get("liga"))
    c.cambios["post"] = {**(c.fila.get("post") or {}), "estado": grabaciones.POR_APROBAR,
                         "texto": texto, "liga": None}


def _loom(c: _Ctx):
    if c.srv.loom is None:
        raise FallaPaso("loom_sin_config")
    try:
        return c.srv.loom()
    except aula_loom.FaltaConfig:
        raise FallaPaso("loom_sin_config") from None


def _con_loom(paso: Callable[[_Ctx], None]) -> Callable[[_Ctx], None]:
    """Las fallas de Loom como textos fijos (su mensaje puede traer ligas: solo su tipo va al log)."""
    def envuelto(c: _Ctx) -> None:
        try:
            paso(c)
        except aula_loom.SinAcceso:
            raise FallaPaso("loom_sin_acceso") from None
        except aula_loom.FaltaConfig:
            raise FallaPaso("loom_sin_config") from None
        except aula_loom.ErrorLoom:
            raise FallaPaso("loom_error") from None
    envuelto.__name__ = paso.__name__
    return envuelto


def _carpetas(c: _Ctx) -> list[dict]:
    """Los registros de Loom de todas las lecciones (vivas y archivadas)."""
    return [f["loom"] for f in c.srv.tabla.lecciones_del_aula() if isinstance(f.get("loom"), dict)]


def _carpeta_del_curso(c: _Ctx, curso: str | None) -> str | None:
    """La carpeta del curso: la de cualquier lección suya que siga en ella (la crea la primera)."""
    if not curso:
        return None
    for f in c.srv.tabla.lecciones_del_aula():
        reg = f.get("loom") if isinstance(f.get("loom"), dict) else {}
        if f.get("curso") == curso and reg.get("carpeta") and not reg.get("retirada"):
            return reg["carpeta"]
    return None


def _workspace(ari_carpeta: str | None) -> str | None:
    """El ARN del workspace a partir del ARI de una carpeta que ya existe (el que pide
    `aula_loom.ari_carpeta` cuando el servidor da solo el id suelto)."""
    m = re.match(r"^ari:cloud:loom:([^:]+):folder/activation/([^/]+)/", ari_carpeta or "")
    return f"ari:cloud:loom:{m.group(1)}:workspace/{m.group(2)}" if m else None


def p_subir_loom(c: _Ctx) -> None:
    """Del S3 del OS al de Loom, en la carpeta del curso, PUBLIC y con su título. Cada parte queda en
    `trabajo["loom"]`: un reintento no vuelve a subir un video que Loom ya publicó."""
    t = c.trabajo.setdefault("loom", {})
    loom = _loom(c)
    l = leccion(c.fila)
    if not t.get("ari"):
        if c.srv.bajar_video is None:
            raise FallaPaso("loom_sin_config")
        with tempfile.TemporaryDirectory(prefix="grabacion-") as carpeta_tmp:
            ext = Path(c.fila.get("nombre_original") or c.fila["video_key"]).suffix.lower() or ".mp4"
            ruta = Path(carpeta_tmp) / f"video{ext}"
            c.srv.bajar_video(c.fila["video_key"], ruta)
            ficha = aula_loom.leer_ficha(ruta)
            malos = aula_loom.problemas(ficha)
            if malos:
                log.warning("clase %s: Loom no lo acepta: %s", c.id, "; ".join(malos))
                raise FallaPaso("loom_archivo")
            receta = loom.receta(f"{l.id}{ficha.extension}", ficha.tipo, ficha.bytes)
            segundos = aula_loom.transferir(ruta, receta)
            log.info("clase %s: %d MB a Loom en %.0f s", c.id, ficha.bytes // 1024 ** 2, segundos)
        carpeta = _carpeta_del_curso(c, l.curso)
        if not carpeta:
            try:
                carpeta = loom.crear_carpeta(
                    l.curso, (receta.get("completionPayload") or {}).get("workspaceArn"))
            except aula_loom.SinAcceso:
                raise
            except aula_loom.ErrorLoom as e:          # el video queda suelto en la biblioteca
                log.warning("clase %s: sin carpeta en Loom (%s)", c.id, type(e).__name__)
                carpeta = None
        publicado = loom.publicar(receta, carpeta)
        t.update(ari=publicado["ari"], url=publicado["url"], carpeta=carpeta)
    if t.get("visibilidad") != VISIBILIDAD_LOOM:
        loom.visibilidad(t["ari"], VISIBILIDAD_LOOM)
        t["visibilidad"] = VISIBILIDAD_LOOM
    titulo = aula_loom.titulo_de(l)
    if t.get("titulo") != titulo:
        loom.titular(t["ari"], titulo)
        t["titulo"] = titulo
    c.cambios["loom"] = {k: t.get(k) for k in ("ari", "url", "carpeta", "visibilidad")}


def _carpeta_retiradas(c: _Ctx, loom, conocida: str | None) -> str | None:
    """La carpeta «Retiradas»: la que ya anotó otra lección retirada, o una nueva (con el workspace
    que sale de la carpeta de algún curso). None si no se puede: el video queda privado donde está."""
    regs = _carpetas(c)
    for reg in regs:
        if reg.get("retiradas"):
            return reg["retiradas"]
    workspace = next((w for w in (_workspace(conocida), *(_workspace(r.get("carpeta"))
                                                           for r in regs)) if w), None)
    if not workspace:
        return None
    try:
        return loom.crear_carpeta(CARPETA_RETIRADAS, workspace)
    except aula_loom.SinAcceso:
        raise
    except aula_loom.ErrorLoom as e:
        log.warning("clase %s: no se creó la carpeta de retiradas (%s)", c.id, type(e).__name__)
        return None


def p_retirar_loom(c: _Ctx) -> None:
    """C-D4: el video de la lección que se va (la misma al retirar; la vieja al sustituir) queda
    PRIVADO y pasa a «Retiradas». Lo obligatorio es lo privado; mover es orden (si falla, se anota
    y el video se queda en su carpeta, ya privado)."""
    if c.op["tipo"] == grabaciones.SUSTITUIR:
        objetivo = c.trabajo.get("vieja") or c.fila.get("sustituye")
        leido = c.srv.tabla.grabacion_leer(objetivo) if objetivo else None
        fila = leido[0] if leido else None
    else:
        objetivo, fila = c.id, c.fila
    reg = dict((fila or {}).get("loom") or {})
    if not reg.get("ari"):
        return                                    # nunca estuvo en Loom (o era solo una liga)
    if reg.get("retirada") and reg.get("visibilidad") == VISIBILIDAD_RETIRADA and \
            not reg.get("mover_pendiente"):
        return
    loom = _loom(c)
    loom.visibilidad(reg["ari"], VISIBILIDAD_RETIRADA)
    reg.update(visibilidad=VISIBILIDAD_RETIRADA, retirada=True)
    retiradas = _carpeta_retiradas(c, loom, reg.get("carpeta"))
    reg["mover_pendiente"] = True
    if retiradas:
        reg["retiradas"] = retiradas
        try:
            loom.mover(reg["ari"], retiradas)
            reg.update(carpeta=retiradas, mover_pendiente=False)
        except aula_loom.SinAcceso:
            raise
        except aula_loom.ErrorLoom as e:
            log.warning("clase %s: el video quedó privado pero no se movió (%s)", objetivo,
                        type(e).__name__)
    if objetivo == c.id:
        c.cambios["loom"] = reg
    else:
        c.srv.tabla.grabacion_loom(objetivo, reg)


def _posts(c: _Ctx):
    if c.srv.post is None:
        raise FallaPaso("post_sin_config")
    return c.srv.post()


def _con_post(paso: Callable[[_Ctx], None], falla: str) -> Callable[[_Ctx], None]:
    """Las fallas de StickyHive como textos fijos (solo su tipo va al log)."""
    def envuelto(c: _Ctx) -> None:
        try:
            paso(c)
        except aula_stickyhive.SinAcceso:
            raise FallaPaso("post_sin_acceso") from None
        except aula_stickyhive.FaltaConfig:
            raise FallaPaso("post_sin_config") from None
        except aula_stickyhive.ErrorPost:
            raise FallaPaso(falla) from None
    envuelto.__name__ = paso.__name__
    return envuelto


def p_publicar_post(c: _Ctx) -> None:
    """El texto que aprobó el admin va a Skool: se crea en StickyHive, se pide publicarlo y se vuelve a
    preguntar hasta que salga. El uid queda en `trabajo["post"]`: un reintento no crea otro post."""
    post = c.fila.get("post") or {}
    t = c.trabajo.setdefault("post", {})
    posts = _posts(c)
    if not t.get("uid"):
        t["uid"] = posts.crear(post["texto"])
    if not t.get("pedido"):
        posts.publicar(t["uid"])
        t.update(pedido=True, consultas=0)
        raise Esperar(ESPERA_POST_S)
    estado, liga = posts.estado(t["uid"])
    if estado == aula_stickyhive.PUBLICADO:
        c.cambios["post"] = {**post, "estado": grabaciones.PUBLICADO, "liga": liga,
                             "uid": t["uid"], "publicado_en": c.srv.ahora()}
        return
    if estado in aula_stickyhive.FALLIDO:
        t["pedido"] = False                       # reintentar lo vuelve a pedir, con el mismo uid
        log.warning("clase %s: StickyHive dice %s", c.id, estado)
        raise FallaPaso("post_error")
    t["consultas"] = int(t.get("consultas") or 0) + 1
    if t["consultas"] > MAX_CONSULTAS_POST:
        t["consultas"] = 0                        # reintentar vuelve a esperar (sin pedir otra vez)
        raise FallaPaso("post_tarda")
    raise Esperar(ESPERA_POST_S)


def p_borrar_post(c: _Ctx) -> None:
    """El post de la lección que se va (la misma al retirar; la vieja al sustituir) se borra de
    StickyHive. Si no hay post, no hay nada que hacer; si lo publicó alguien más, se avisa."""
    if c.op["tipo"] == grabaciones.SUSTITUIR:
        objetivo = c.trabajo.get("vieja") or c.fila.get("sustituye")
        leido = c.srv.tabla.grabacion_leer(objetivo) if objetivo else None
        fila = leido[0] if leido else None
    else:
        objetivo, fila = c.id, c.fila
    post = dict((fila or {}).get("post") or {})
    if post.get("borrado_en"):
        return
    if not post.get("uid"):
        if post.get("liga"):
            raise FallaPaso("post_a_mano")
        return
    _posts(c).borrar(post["uid"])
    post["borrado_en"] = c.srv.ahora()
    if objetivo == c.id:
        c.cambios["post"] = post
    else:
        c.srv.tabla.grabacion_post(objetivo, post)


# ---------------------------------------------------------------------------
# G4: la lección en el Aula de Skool (pipeline/aula_skool.py)

def _aula(c: _Ctx):
    if c.srv.aula is None:
        raise FallaPaso("aula_sin_config")
    try:
        return c.srv.aula()
    except aula_stickyhive.FaltaConfig:
        raise FallaPaso("aula_sin_config") from None


def _con_aula(paso: Callable[[_Ctx], None], falla: str) -> Callable[[_Ctx], None]:
    """Las fallas del Aula como textos fijos (solo su tipo va al log)."""
    def envuelto(c: _Ctx) -> None:
        try:
            paso(c)
        except aula_skool.SinCurso:
            raise FallaPaso("aula_sin_curso") from None
        except aula_stickyhive.SinAcceso:
            raise FallaPaso("aula_sin_acceso") from None
        except aula_stickyhive.FaltaConfig:
            raise FallaPaso("aula_sin_config") from None
        except aula_stickyhive.ErrorPost:
            raise FallaPaso(falla) from None
    envuelto.__name__ = paso.__name__
    return envuelto


def _en_skool(aula, t: dict, que: str, hacer: Callable[[], object]) -> tuple[object, bool]:
    """Una escritura en Skool que StickyHive puede dejar en cola. Si quedó en cola, su job se anota en
    `t["job"]` y el paso espera; al volver se pregunta por ESE job (no se pide otra vez: crear dos
    veces dejaría dos páginas). Devuelve (resultado, salió_de_un_job)."""
    job = t.get("job")
    if job and job.get("que") == que:
        try:
            datos = aula.terminar(job["id"])
        except aula_skool.Pendiente:
            job["consultas"] = int(job.get("consultas") or 0) + 1
            if job["consultas"] > MAX_CONSULTAS_AULA:
                job["consultas"] = 0              # reintentar vuelve a preguntar por el mismo job
                raise FallaPaso("aula_tarda") from None
            raise Esperar(ESPERA_AULA_S) from None
        except aula_stickyhive.ErrorPost:
            t.pop("job", None)                    # el job falló: reintentar lo vuelve a pedir
            raise
        t.pop("job", None)
        return datos, True
    try:
        return hacer(), False
    except aula_skool.Pendiente as p:
        t["job"] = {"que": que, "id": p.job_id, "consultas": 0}
        raise Esperar(ESPERA_AULA_S) from None


def _registro(t: dict, estado: str, **extra) -> dict:
    """La columna `aula` de la clase: dónde quedó su página y en qué estado."""
    reg = {k: t.get(k) for k in ("pagina", "curso_id", "seccion", "url")}
    if t.get("importada"):
        reg["importada"] = True          # la escribió el dueño a mano: al sustituir solo cambia el video
    return {**reg, "estado": estado, **extra}


def _pagina_de_la_vieja(c: _Ctx) -> dict | None:
    """Sustituir: el registro del Aula de la clase vieja, si tiene una página viva."""
    if c.op["tipo"] != grabaciones.SUSTITUIR:
        return None
    vieja = c.fila.get("sustituye") or c.trabajo.get("vieja")
    leido = c.srv.tabla.grabacion_leer(vieja) if vieja else None
    reg = (leido[0].get("aula") if leido else None) or {}
    if reg.get("pagina") and reg.get("estado") != AULA_DESPUBLICADA:
        return reg
    return None


def p_subir_aula(c: _Ctx) -> None:
    """La lección en el Aula de Skool, en BORRADOR, con el video de Loom, su duración y el resumen.
    Va al curso y la sección del mapa (o a la carpeta que se eligió al subir). Al sustituir, a la
    MISMA página de la vieja se le cambia el video (conserva su liga y sus comentarios). Si esa página
    es de las importadas del catálogo (OS·43.4, la escribió el dueño a mano), solo se le cambia el
    video y la duración: su título y su texto se quedan. La página queda en `trabajo["aula"]`: un
    reintento no crea otra."""
    t = c.trabajo.setdefault("aula", {})
    fila = c.fila
    aula = _aula(c)
    if not t.get("pagina"):
        previa = _pagina_de_la_vieja(c)
        if previa:
            t.update(pagina=previa["pagina"], curso_id=previa.get("curso_id"),
                     seccion=previa.get("seccion"), url=previa.get("url"),
                     publicada=previa.get("estado") == AULA_PUBLICADA, de_la_vieja=True,
                     importada=bool(previa.get("importada")))
        else:
            dest = aula_skool.destino(fila["curso"], fila.get("seccion"))
            datos, de_job = _en_skool(aula, t, "crear", lambda: aula.crear(
                dest["curso_id"], dest["padre"], fila["titulo"]))
            pagina = aula_skool.Aula.pagina_de(datos) if de_job else datos
            t.update(pagina=pagina, curso_id=dest["curso_id"], seccion=dest["seccion"],
                     url=aula_skool.url(dest["curso_nombre"], pagina), publicada=False)
    if not t.get("puesta"):
        duracion = fila.get("duracion_s")
        if t.get("importada"):
            titulo_, texto = None, None
        else:
            titulo_ = fila["titulo"]
            texto = aula_skool.contenido(c.srv.leer_json(llave(c.id, "resumen")))
        _en_skool(aula, t, "actualizar", lambda: aula.actualizar(
            t["pagina"], titulo_=titulo_, texto=texto,
            video=_liga_loom(c), video_ms=int(duracion * 1000) if duracion else None))
        t["puesta"] = True
    c.cambios["aula"] = _registro(t, AULA_PUBLICADA if t.get("publicada") else AULA_BORRADOR)


def _publicar_aula(c: _Ctx) -> None:
    """`publicar` / `cambio`: la página que dejó `subir_aula` se publica (si no lo está ya). Sin
    página (una operación de antes de G4) no hay nada que hacer."""
    t = c.trabajo.get("aula") or {}
    if not t.get("pagina"):
        return
    if not t.get("publicada"):
        aula = _aula(c)
        _en_skool(aula, t, "publicar", lambda: aula.publicar(t["pagina"]))
        t["publicada"] = True
    c.cambios["aula"] = _registro(t, AULA_PUBLICADA, publicada_en=c.srv.ahora())


def p_retirar_aula(c: _Ctx) -> None:
    """Retirar: la lección del Aula se DESPUBLICA (no se borra: se puede deshacer en Skool). Sin
    página que haya creado el OS no hay nada que hacer (el API ya omite el paso)."""
    reg = dict(c.fila.get("aula") or {})
    if not reg.get("pagina") or reg.get("estado") == AULA_DESPUBLICADA:
        return
    t = c.trabajo.setdefault("aula", {})
    aula = _aula(c)
    _en_skool(aula, t, "despublicar", lambda: aula.despublicar(reg["pagina"]))
    c.cambios["aula"] = {**reg, "estado": AULA_DESPUBLICADA, "despublicada_en": c.srv.ahora()}


PASOS: dict[str, Callable[[_Ctx], None]] = {
    "transcribir": p_transcribir,
    "trocear": p_trocear,
    "resumir": p_resumir,
    "subir_rag": p_subir_rag,
    "publicar": _con_aula(p_publicar, "aula_error"),
    "cambio": _con_aula(p_cambio, "aula_error"),
    "borrar_rag": p_borrar_rag,
    "redactar_post": p_redactar_post,
    "subir_loom": _con_loom(p_subir_loom),
    "retirar_loom": _con_loom(p_retirar_loom),
    "publicar_post": _con_post(p_publicar_post, "post_error"),
    "borrar_post": _con_post(p_borrar_post, "post_borrar"),
    "subir_aula": _con_aula(p_subir_aula, "aula_error"),
    "retirar_aula": _con_aula(p_retirar_aula, "aula_retirar"),
}

# Una falla en estos ya no toca la clase (ya está en línea o ya se retiró): solo la operación.
_TRAS_PUBLICAR = ("redactar_post", "publicar_post", "retirar_loom", "borrar_post", "retirar_aula")


# ---------------------------------------------------------------------------
# el motor

def _cerrar(op: dict) -> None:
    """Sin paso que correr: hecha (todo hecho u omitido) o esperando al admin (el post)."""
    if all(p["estado"] in (grabaciones.HECHO, grabaciones.OMITIDO) for p in op["pasos"]):
        op["estado"] = grabaciones.OP_HECHA
    else:
        op["estado"] = grabaciones.OP_ESPERANDO


def avanzar(id_: str, srv: Servicios, *, limite_s: float = LIMITE_S) -> Resultado:
    """Corre los pasos que tocan de la operación de la clase `id_` hasta terminarla, tener que
    esperar o pasar de `limite_s`. Nunca lanza por un paso: lo deja en `error` con su texto."""
    inicio = srv.reloj()
    while True:
        leido = srv.tabla.grabacion_leer(id_)
        if leido is None:
            return Resultado("nada")
        fila, trabajo = leido
        op = fila.get("operacion")
        if not op or op.get("estado") not in (grabaciones.OP_EN_CURSO, grabaciones.OP_ESPERANDO):
            return Resultado("nada")
        antes = op["actualizada"]
        op = json.loads(json.dumps(op))           # copia honda: lo de la tabla no se toca
        nombre = siguiente(op, fila.get("post"))
        if nombre is None:
            estado_previo = op["estado"]
            _cerrar(op)
            if op["estado"] != estado_previo:
                op["actualizada"] = srv.ahora()
                if srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op,
                                               trabajo=trabajo) is None:
                    return Resultado("detenido")
                if op["estado"] == grabaciones.OP_HECHA:
                    _anotar(srv, id_, op)
            return Resultado("hecha" if op["estado"] == grabaciones.OP_HECHA else "esperando")
        if nombre in PASOS_LARGOS and srv.reloj() - inicio > 1:
            return Resultado("seguir")            # que empiece con la invocación entera por delante
        paso = _paso(op, nombre)
        if paso["estado"] == grabaciones.PENDIENTE:
            paso.update(estado=grabaciones.EN_CURSO, intentos=int(paso.get("intentos") or 0) + 1,
                        inicio=srv.ahora(), fin=None)
        if nombre == "publicar_post" and (fila.get("post") or {}).get("estado") == \
                grabaciones.POST_OMITIDO:
            paso.update(estado=grabaciones.OMITIDO, fin=srv.ahora())
            op["estado"] = grabaciones.OP_EN_CURSO
            op["actualizada"] = srv.ahora()
            if srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op, trabajo=trabajo) is None:
                return Resultado("detenido")
            continue
        op["estado"] = grabaciones.OP_EN_CURSO
        op["actualizada"] = srv.ahora()
        if srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op, trabajo=trabajo) is None:
            return Resultado("detenido")
        antes = op["actualizada"]

        c = _Ctx(fila, trabajo, op, srv)
        try:
            PASOS[nombre](c)
        except Esperar as e:
            op["actualizada"] = srv.ahora()
            if srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op, trabajo=trabajo) is None:
                return Resultado("detenido")
            return Resultado("esperar", e.segundos)
        except Exception as e:  # noqa: BLE001 — un paso nunca tumba al worker
            clave = e.clave if isinstance(e, FallaPaso) else "inesperado"
            if not isinstance(e, FallaPaso):
                log.exception("clase %s: el paso %s falló (%s)", id_, nombre, type(e).__name__)
            else:
                log.warning("clase %s: el paso %s falló (%s)", id_, nombre, clave)
            paso.update(estado=grabaciones.ERROR, error=TEXTOS[clave], fin=srv.ahora())
            op["estado"] = grabaciones.OP_ERROR
            op["actualizada"] = srv.ahora()
            cambios = {}
            if nombre in ("publicar_post",):
                cambios["post"] = {**(fila.get("post") or {}), "estado": grabaciones.POST_ERROR}
            elif nombre not in _TRAS_PUBLICAR and op["tipo"] != grabaciones.RETIRAR:
                cambios.update({"estado": "error", "error": TEXTOS[clave]})
            srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op, trabajo=trabajo,
                                        cambios=cambios)
            _anotar(srv, id_, op, fallo=nombre)
            return Resultado("error")

        paso.update(estado=grabaciones.HECHO, error=None, fin=srv.ahora())
        op["actualizada"] = srv.ahora()
        if srv.tabla.grabacion_guardar(id_, antes=antes, operacion=op, trabajo=c.trabajo,
                                       cambios=c.cambios) is None:
            return Resultado("detenido")
        log.info("clase %s: %s hecho", id_, nombre)
        if srv.reloj() - inicio > limite_s:
            return Resultado("seguir")


def _anotar(srv: Servicios, id_: str, op: dict, *, fallo: str | None = None) -> None:
    """La línea del historial al cerrar: `procesada` / `retirada` con el costo real, o `fallo`."""
    costo = op.get("costo") or {}
    if fallo:
        entrada = {"accion": "fallo", "paso": fallo}
    else:
        entrada = {"accion": "retirada" if op["tipo"] == grabaciones.RETIRAR else "procesada"}
    if op.get("creada_por"):
        entrada["por"] = op["creada_por"]            # el admin que la mandó; el correo, al mostrarla
    if "real_usd" in costo:
        entrada["costo_usd"] = costo["real_usd"]
    try:
        srv.tabla.historial_anotar(id_, entrada)
    except Exception as err:  # noqa: BLE001 — el historial no tumba la operación
        log.warning("clase %s: no se anotó el historial (%s)", id_, type(err).__name__)


# ---------------------------------------------------------------------------
# los servicios de verdad (Lambda)

def servicios_reales() -> Servicios:
    import os

    import boto3

    from pipeline.dynamo import clases as tabla
    from pipeline.dynamo import costos

    bucket = os.environ["MEDIA_BUCKET"]
    s3 = boto3.client("s3")

    def guardar_json(k: str, datos: dict) -> None:
        s3.put_object(Bucket=bucket, Key=k, ContentType="application/json",
                      Body=json.dumps(datos, ensure_ascii=False).encode("utf-8"))

    def leer_json(k: str) -> dict | None:
        try:
            r = s3.get_object(Bucket=bucket, Key=k)
        except s3.exceptions.NoSuchKey:
            return None
        return json.loads(r["Body"].read())

    def liga_video(k: str) -> str:
        return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": k},
                                         ExpiresIn=LIGA_TRANSCRIPCION_S)

    def motor():
        from pipeline import buscador
        return buscador.obtener("pinecone")

    def bajar_video(k: str, ruta: Path) -> None:
        s3.download_file(bucket, k, str(ruta))

    terminos = []
    try:
        terminos = [l.strip() for l in grabaciones.TERMINOS.read_text(encoding="utf-8").splitlines()
                    if l.strip() and not l.lstrip().startswith("#")]
    except OSError:
        pass
    return Servicios(
        tabla=tabla, guardar_json=guardar_json, leer_json=leer_json, liga_video=liga_video,
        transcriptor=lambda: transcripcion.AssemblyAI(os.getenv("ASSEMBLYAI_API_KEY", "")),
        resumidor=lambda: aula_resumen.OpenAI(os.getenv("OPENAI_API_KEY", "")),
        motor=motor, loom=aula_loom.desde_entorno, bajar_video=bajar_video,
        post=aula_stickyhive.desde_entorno, aula=aula_skool.desde_entorno,
        sumar_costo=costos.sumar, terminos=terminos, ahora=ahora_iso)


def ahora_iso() -> str:
    """«2026-12-09T20:03:10.123456Z»: el formato del API con microsegundos, para que dos escrituras
    seguidas de la misma operación nunca lleven la misma `actualizada` (es la condición de guardar)."""
    from pipeline.dynamo import base
    t = base.texto_utc(base.ahora())
    return f"{t[:10]}T{t[11:]}Z"
