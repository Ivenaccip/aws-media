"""Grabaciones · G3: el worker (pipeline/aula_grabaciones.py y worker/grabaciones.py).

Corre sobre el DynamoDB falso de moto (la tabla `clases` de verdad, con sus condiciones) y con
proveedores falsos: AssemblyAI, OpenAI y Pinecone no se tocan. S3 es un diccionario.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from pipeline import aula_grabaciones as ag
from pipeline import grabaciones
from test_dynamo_clases import bd  # noqa: F401 — fixture por nombre

pytest.importorskip("moto")

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MUESTRA = json.loads((FIXTURES / "assemblyai_sample.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# los falsos

class Transcriptor:
    def __init__(self, estados=("processing", "completed")):
        self.estados = list(estados)
        self.creadas: list[str] = []
        self.consultas = 0

    def crear(self, url, terminos=None):
        self.creadas.append(url)
        return f"tx-{len(self.creadas)}"

    def consultar(self, tid):
        self.consultas += 1
        estado = self.estados.pop(0) if self.estados else "completed"
        return {**MUESTRA, "id": tid, "status": estado} if estado == "completed" else {"status": estado}


class Resumidor:
    def __init__(self, error=None):
        self.llamadas = 0
        self.error = error

    def resumir(self, leccion, trozos, nombre=None):
        self.llamadas += 1
        uso = {"modelo": nombre, "entrada": 1000, "salida": 200, "cache_leida": 0}
        if self.error:
            return None, uso, self.error
        return ({"resumen": "Cómo darle contexto a Claude.", "temas": ["contexto", "prompts"],
                 "contextos": [f"Parte {i}" for i in range(len(trozos))]}, uso, None)


class Motor:
    def __init__(self):
        self.registros: dict[str, dict] = {}

    def subir(self, registros):
        for r in registros:
            self.registros[r["_id"]] = r
        return len(registros)

    def listar_ids(self, prefijo):
        return sorted(i for i in self.registros if i.startswith(prefijo))

    def borrar(self, ids):
        for i in ids:
            self.registros.pop(i, None)


class Loom:
    """El cliente de aula_loom.Loom, sin red. `falla` = {operación: excepción} (una sola vez)."""
    WS = "ari:cloud:loom:sitio-1:workspace/act-1"

    def __init__(self, falla=None):
        self.llamadas: list[tuple] = []
        self.falla = dict(falla or {})
        self.n = 0

    def _anotar(self, *llamada):
        self.llamadas.append(llamada)
        e = self.falla.pop(llamada[0], None)
        if e:
            raise e

    def receta(self, nombre, tipo, tam):
        self._anotar("receta", nombre, tipo, tam)
        return {"completionPayload": {"workspaceArn": self.WS, "keyPath": "k", "fileName": nombre}}

    def publicar(self, receta, carpeta=None):
        self._anotar("publicar", carpeta)
        self.n += 1
        return {"ari": f"ari:cloud:loom:sitio-1:video/v{self.n}",
                "url": f"https://www.loom.com/share/v{self.n}"}

    def visibilidad(self, ari, valor):
        self._anotar("visibilidad", ari, valor)

    def titular(self, ari, titulo):
        self._anotar("titular", ari, titulo)

    def crear_carpeta(self, nombre, workspace):
        self._anotar("crear_carpeta", nombre, workspace)
        return f"ari:cloud:loom:sitio-1:folder/activation/act-1/{nombre.lower().replace(' ', '-')}"

    def mover(self, ari, carpeta):
        self._anotar("mover", ari, carpeta)

    def hechas(self, nombre):
        return [l for l in self.llamadas if l[0] == nombre]


class Posts:
    """El cliente de aula_stickyhive.Posts, sin red. `estados`: lo que va diciendo StickyHive."""

    def __init__(self, estados=("publishing", "published"), falla=None):
        self.estados = list(estados)
        self.falla = dict(falla or {})
        self.llamadas: list[tuple] = []
        self.n = 0

    def _anotar(self, *llamada):
        self.llamadas.append(llamada)
        e = self.falla.pop(llamada[0], None)
        if e:
            raise e

    def crear(self, texto):
        self._anotar("crear", texto)
        self.n += 1
        return f"post-{self.n}"

    def publicar(self, uid):
        self._anotar("publicar", uid)

    def estado(self, uid):
        self._anotar("estado", uid)
        e = self.estados.pop(0) if self.estados else "published"
        return e, (f"https://www.skool.com/irremplazables/{uid}" if e == "published" else None)

    def borrar(self, uid):
        self._anotar("borrar", uid)

    def hechas(self, nombre):
        return [l for l in self.llamadas if l[0] == nombre]


class Aula:
    """El cliente de aula_skool.Aula, sin red. `falla` = {operación: excepción} (una sola vez);
    `cola` = operaciones que StickyHive deja en cola (Pendiente) y cuántas consultas tarda el job."""

    def __init__(self, falla=None, cola=None):
        self.falla = dict(falla or {})
        self.cola = dict(cola or {})
        self.jobs: dict[str, list] = {}         # job → [consultas que faltan, resultado]
        self.llamadas: list[tuple] = []
        self.paginas: dict[str, dict] = {}
        self.n = 0

    def _anotar(self, *llamada):
        self.llamadas.append(llamada)
        e = self.falla.pop(llamada[0], None)
        if e:
            raise e

    def _quizas_en_cola(self, que, resultado):
        if que in self.cola:
            job = f"job-{que}-{len(self.jobs) + 1}"
            self.jobs[job] = [self.cola.pop(que), resultado]
            from pipeline import aula_skool
            raise aula_skool.Pendiente(job)
        return resultado

    def crear(self, curso_id, padre, titulo):
        self._anotar("crear", curso_id, padre, titulo)
        self.n += 1
        pagina = f"pag{self.n}"
        self.paginas[pagina] = {"curso_id": curso_id, "padre": padre, "titulo": titulo,
                                "estado": "borrador"}
        return self._quizas_en_cola("crear", pagina)

    def actualizar(self, pagina, *, titulo_=None, texto=None, video=None, video_ms=None):
        self._anotar("actualizar", pagina, titulo_, texto, video, video_ms)
        self.paginas.setdefault(pagina, {}).update(titulo=titulo_, texto=texto, video=video,
                                                   video_ms=video_ms)
        return self._quizas_en_cola("actualizar", None)

    def publicar(self, pagina):
        self._anotar("publicar", pagina)
        self.paginas.setdefault(pagina, {})["estado"] = "publicada"
        return self._quizas_en_cola("publicar", None)

    def despublicar(self, pagina):
        self._anotar("despublicar", pagina)
        self.paginas.setdefault(pagina, {})["estado"] = "despublicada"
        return self._quizas_en_cola("despublicar", None)

    def terminar(self, job):
        from pipeline import aula_skool
        self._anotar("terminar", job)
        falta = self.jobs[job]
        if falta[0] > 0:
            falta[0] -= 1
            raise aula_skool.Pendiente(job)
        r = falta[1]
        return {"id": r} if isinstance(r, str) else {}

    def hechas(self, nombre):
        return [l for l in self.llamadas if l[0] == nombre]


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def d(bd):  # noqa: F811
    from pipeline.dynamo import clases as clases_d
    return clases_d


@pytest.fixture
def srv(d):
    s3: dict[str, dict] = {}
    costos: list = []
    contador = iter(range(10 ** 6))
    s = ag.Servicios(
        tabla=d,
        guardar_json=lambda k, datos: s3.__setitem__(k, json.loads(json.dumps(datos))),
        leer_json=lambda k: s3.get(k),
        liga_video=lambda k: f"https://s3.firmada/{k}?X-Amz-Signature=SECRETO",
        transcriptor=None, resumidor=None, motor=None,
        sumar_costo=lambda h, u, usd: costos.append((h, u, usd)),
        ahora=lambda: f"2026-12-09T20:00:00.{next(contador):06d}Z",
        reloj=Reloj())
    s.s3, s.costos = s3, costos
    s.tx, s.res, s.pc = Transcriptor(), Resumidor(), Motor()
    s.transcriptor, s.resumidor, s.motor = (lambda: s.tx), (lambda: s.res), (lambda: s.pc)
    s.bajadas = []
    s.au = Aula()                       # G4: el Aula de Skool «conectada» (sin red)
    s.aula = lambda: s.au
    return s


@pytest.fixture
def con_loom(srv, monkeypatch):
    """Loom «conectado»: el video se baja a un archivo temporal de verdad; ffprobe y el PUT a S3 se
    fingen (sin red ni ffmpeg)."""
    from pipeline import aula_loom
    srv.lm = Loom()
    srv.loom = lambda: srv.lm
    srv.rutas = []

    def bajar(k, ruta):
        srv.bajadas.append(k)
        srv.rutas.append(ruta)
        ruta.write_bytes(b"video")
    srv.bajar_video = bajar
    srv.ficha = aula_loom.Ficha(bytes=5 * 1024 ** 2, duracion_s=600, ancho=1920, alto=1080, fps=30,
                                tipo="video/mp4", extension=".mp4")
    monkeypatch.setattr(aula_loom, "leer_ficha", lambda ruta: srv.ficha)
    monkeypatch.setattr(aula_loom, "transferir", lambda ruta, receta, **k: 1.0)
    return srv


def nueva(d, *, curso="Prompting", numero=1, titulo="Cómo darle contexto", sustituye=None,
          leccion_id=None, tipo=grabaciones.NUEVA, id_=None, seccion=None) -> str:
    """Una lección de archivo subida y medida, ya en `procesando` con su operación (lo que deja el
    POST /procesar del API)."""
    id_ = id_ or f"cl-{numero:02d}{'s' if sustituye else 'n'}aaaaa"[:11]
    d.leccion_crear(id_=id_, clave=f"k-{id_}", numero=numero, titulo=titulo, resumen=None,
                    grabada_en=None, origen="archivo", liga=None, creado_por="sub-admin",
                    curso=curso, leccion_id=leccion_id, sustituye=sustituye,
                    extra={"seccion": seccion} if seccion else None)
    d._cambiar(id_, cambios={"estado": "subido", "video_key": f"clases/{id_}/video.mp4",
                             "duracion_s": 600.0, "bytes": 1000, "nombre_original": "clase.mp4"})
    op = grabaciones.operacion_nueva(tipo, creada_por="sub-admin", ahora="2026-12-09T19:00:00Z",
                                     costo={"estimado_usd": 0.1, "visto_usd": 0.1})
    assert d.clases_a_procesando(id_, op) is not None
    return id_


def sin_loom(monkeypatch):
    """G3a: Loom todavía no conectado; en estas pruebas el paso se da por hecho sin liga."""
    monkeypatch.setitem(ag.PASOS, "subir_loom", lambda c: None)


def pasos(d, id_) -> dict[str, str]:
    return {p["paso"]: p["estado"] for p in d.clases_obtener(id_)["operacion"]["pasos"]}


def hasta_parar(srv, id_, veces=20):
    """Corre el worker como la cola: mientras diga esperar o seguir, otra vez."""
    for _ in range(veces):
        r = ag.avanzar(id_, srv)
        if r.estado not in ("esperar", "seguir"):
            return r
    raise AssertionError("el worker no paró")


# ===========================================================================
# nueva

def test_nueva_de_punta_a_punta_queda_en_linea_y_el_post_espera_al_admin(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d)
    r = ag.avanzar(id_, srv)
    assert (r.estado, r.esperar_s) == ("esperar", ag.ESPERA_TRANSCRIPCION_S)
    assert srv.tx.creadas == [f"https://s3.firmada/clases/{id_}/video.mp4?X-Amz-Signature=SECRETO"]
    assert pasos(d, id_)["transcribir"] == "en_curso"

    r = hasta_parar(srv, id_)
    assert r.estado == "esperando"
    clase = d.clases_obtener(id_)
    assert clase["estado"] == "lista" and clase["publicada"] is True
    assert clase["operacion"]["estado"] == "esperando_aprobacion"
    assert pasos(d, id_) == {"transcribir": "hecho", "trocear": "hecho", "resumir": "hecho",
                             "subir_rag": "hecho", "subir_loom": "hecho", "subir_aula": "hecho",
                             "publicar": "hecho", "redactar_post": "hecho",
                             "publicar_post": "pendiente"}
    assert clase["post"]["estado"] == "por_aprobar"
    assert clase["post"]["texto"].startswith("Nueva clase en Prompting: Cómo darle contexto")
    assert "Cómo darle contexto a Claude." in clase["post"]["texto"]
    # el RAG: los trozos con contexto y el registro del resumen, bajo el prefijo de la lección
    ids = srv.pc.listar_ids(f"{id_}#")
    assert f"{id_}#r#0" in ids and len(ids) == clase["trozos_n"]
    assert all("Parte" in srv.pc.registros[i]["texto"] for i in ids if "#v#" in i)
    # lo producido, junto al video
    assert set(srv.s3) == {ag.llave(id_, "transcripcion"), ag.llave(id_, "resumen")}
    assert srv.s3[ag.llave(id_, "transcripcion")]["source"]["id"] == id_


def test_el_costo_real_se_anota_con_precios_de_la_tarifa(d, srv, monkeypatch):
    from pipeline import aula_resumen, transcripcion
    sin_loom(monkeypatch)
    id_ = nueva(d)
    hasta_parar(srv, id_)
    tx = round(transcripcion.costo_usd(600.0, False), 6)
    res = aula_resumen.costo_usd(aula_resumen.modelo(), 1000, 200, 0)
    assert srv.costos == [("grabaciones", "sub-admin", tx), ("grabaciones", "sub-admin", res)]
    costo = d.clases_obtener(id_)["operacion"]["costo"]
    assert costo["real_usd"] == pytest.approx(tx + res)
    assert costo["estimado_usd"] == 0.1, "el estimado que vio el admin no se toca"


def test_nada_secreto_sale_hacia_la_web_ni_al_log(d, srv, monkeypatch, caplog):
    sin_loom(monkeypatch)
    caplog.set_level(logging.DEBUG, logger="aula_grabaciones")
    id_ = nueva(d)
    hasta_parar(srv, id_)
    clase = d.clases_obtener(id_)
    assert "trabajo" not in clase, "lo interno del worker no sale hacia el API"
    assert "SECRETO" not in json.dumps(clase) and "SECRETO" not in caplog.text
    assert d.grabacion_leer(id_)[1]["transcribir"] == {"id": "tx-1", "listo": True}


def test_post_aprobado_sin_conector_queda_en_error_y_la_clase_sigue_en_linea(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "publicando", "texto": "Va"}, "por_aprobar")
    assert ag.avanzar(id_, srv).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["estado"] == "lista" and clase["publicada"] is True
    assert clase["post"]["estado"] == "error"
    assert clase["operacion"]["estado"] == "error"
    assert pasos(d, id_)["publicar_post"] == "error"
    assert clase["post"] == {**clase["post"], "estado": "error"}
    assert pasos(d, id_)["publicar_post"] == "error" and \
        clase["operacion"]["pasos"][-1]["error"] == ag.TEXTOS["post_sin_config"]


def test_omitir_el_post_cierra_la_operacion(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido", "texto": "x"}, "por_aprobar")
    assert ag.avanzar(id_, srv).estado == "hecha"
    clase = d.clases_obtener(id_)
    assert clase["operacion"]["estado"] == "hecha" and pasos(d, id_)["publicar_post"] == "omitido"
    historial = d.historial(id_)
    assert historial[0]["accion"] == "procesada" and historial[0]["costo_usd"] > 0
    assert historial[0]["por"] == "sub-admin", "el admin que la mandó a procesar"
    for p in d.clases_obtener(id_)["operacion"]["pasos"]:
        assert p["fin"] and (p["estado"] == "omitido" or p["inicio"] <= p["fin"]), p
    assert ag.avanzar(id_, srv).estado == "nada", "una operación hecha no se vuelve a correr"


# ===========================================================================
# fallas y reintentos

def test_sin_loom_conectado_la_clase_queda_en_error_en_ese_paso(d, srv):
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["estado"] == "error" and clase["publicada"] is False
    assert pasos(d, id_)["subir_loom"] == "error"
    assert clase["error"] == ag.TEXTOS["loom_sin_config"]
    assert d.historial(id_)[0] == {**d.historial(id_)[0], "accion": "fallo", "paso": "subir_loom"}


def test_reintentar_no_vuelve_a_pagar_lo_hecho(d, srv, monkeypatch):
    id_ = nueva(d)
    hasta_parar(srv, id_)                                    # cae en subir_loom
    assert len(srv.tx.creadas) == 1 and srv.res.llamadas == 1
    fila = d.clases_obtener(id_)
    op = grabaciones.reintentar(fila["operacion"], ahora="2026-12-09T21:00:00Z")
    assert d.clases_a_procesando(id_, op) is not None       # lo que hace POST /procesar
    sin_loom(monkeypatch)
    assert hasta_parar(srv, id_).estado == "esperando"
    assert len(srv.tx.creadas) == 1 and srv.res.llamadas == 1, "ni transcribe ni resume otra vez"
    assert pasos(d, id_)["subir_loom"] == "hecho"


def test_assemblyai_con_error_deja_reintentar_mandando_otra_vez(d, srv):
    srv.tx = Transcriptor(estados=("error",))
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS["transcribir_error"]
    assert "id" not in d.grabacion_leer(id_)[1]["transcribir"]


def test_envio_incierto_no_se_reintenta_solo(d, srv):
    from pipeline import transcripcion

    class Incierto(Transcriptor):
        def crear(self, url, terminos=None):
            raise transcripcion.EnvioIncierto("cortado")
    srv.tx = Incierto()
    id_ = nueva(d)
    assert ag.avanzar(id_, srv).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS["transcribir_incierto"]


def test_un_resumen_que_no_sirve_se_cobra_y_deja_error(d, srv):
    srv.res = Resumidor(error="la respuesta no es JSON")
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    assert pasos(d, id_)["resumir"] == "error"
    assert len(srv.costos) == 2, "la llamada que no sirvió también se anota"


def test_un_error_inesperado_da_un_texto_fijo(d, srv, monkeypatch):
    def truena(c):
        raise ValueError("https://interno… SECRETO")
    monkeypatch.setitem(ag.PASOS, "trocear", truena)
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["error"] == ag.TEXTOS["inesperado"] and "SECRETO" not in json.dumps(clase)


def test_si_el_admin_cambia_la_operacion_en_medio_el_worker_no_la_pisa(d, srv, monkeypatch):
    id_ = nueva(d)

    def otro_toca(c):
        # mientras el paso corre, alguien guarda otra operación
        d._cambiar(id_, cambios={"operacion": {**c.op, "actualizada": "otra"}})
    monkeypatch.setitem(ag.PASOS, "transcribir", otro_toca)
    assert ag.avanzar(id_, srv).estado == "detenido"
    assert d.clases_obtener(id_)["operacion"]["actualizada"] == "otra"


def test_se_suelta_al_pasar_del_limite_y_loom_arranca_en_invocacion_nueva(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    srv.tx = Transcriptor(estados=("completed",))
    id_ = nueva(d)
    assert ag.avanzar(id_, srv).estado == "esperar"           # mandó a transcribir
    reloj = srv.reloj
    original = ag.PASOS["trocear"]

    def lento(c):
        reloj.t += ag.LIMITE_S + 1
        original(c)
    monkeypatch.setitem(ag.PASOS, "trocear", lento)
    assert ag.avanzar(id_, srv).estado == "seguir"
    assert pasos(d, id_)["trocear"] == "hecho" and pasos(d, id_)["resumir"] == "pendiente"
    monkeypatch.setitem(ag.PASOS, "trocear", original)
    reloj.t = 0
    corrida = []
    monkeypatch.setitem(ag.PASOS, "subir_rag", lambda c: reloj.__setattr__("t", reloj.t + 5))
    monkeypatch.setitem(ag.PASOS, "subir_loom", lambda c: corrida.append("loom"))
    assert ag.avanzar(id_, srv).estado == "seguir", "Loom no arranca a media invocación"
    assert corrida == [] and pasos(d, id_)["subir_loom"] == "pendiente"


# ===========================================================================
# sustituir y retirar

def test_sustituir_cambia_la_leccion_en_su_lugar_sin_perder_el_prefijo(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    vieja = nueva(d, id_="cl-vieja001")
    hasta_parar(srv, vieja)
    viejos = set(srv.pc.listar_ids("cl-vieja001#"))
    srv.pc.registros["cl-vieja001#v#99"] = {"_id": "cl-vieja001#v#99", "texto": "sobrante"}
    srv.tx = Transcriptor()
    nueva_id = nueva(d, id_="cl-nueva001", sustituye=vieja, leccion_id="cl-vieja001",
                     titulo="Cómo darle contexto (2026)", tipo=grabaciones.SUSTITUIR)
    r = hasta_parar(srv, nueva_id)
    assert r.estado == "esperando", "el post de la nueva espera al admin"
    assert pasos(d, nueva_id)["cambio"] == "hecho"
    assert pasos(d, nueva_id)["borrar_post"] == "hecho", "la vieja no tenía post publicado"
    assert pasos(d, nueva_id)["retirar_loom"] == "hecho", "la vieja no estaba en Loom: nada que hacer"
    n, v = d.clases_obtener(nueva_id), d.clases_obtener(vieja)
    assert n["publicada"] is True and n["estado"] == "lista" and n["sustituye"] is None
    assert v["archivada_en"] and v["publicada"] is False
    assert d._candado(d._llave_numero(1, "Prompting"))["id"] == nueva_id, "el lugar pasó a la nueva"
    ids = set(srv.pc.listar_ids("cl-vieja001#"))
    assert "cl-vieja001#v#99" not in ids and ids == viejos, "mismo prefijo, sin sobrantes"
    assert all("2026" in srv.pc.registros[i]["texto"] for i in ids)
    assert n["estado"] == "lista", "una falla después del cambio no tumba la clase en línea"
    assert d.grabacion_leer(nueva_id)[1]["vieja"] == vieja


def test_el_cambio_repetido_no_hace_nada(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    monkeypatch.setitem(ag.PASOS, "retirar_loom", lambda c: None)
    vieja = nueva(d, id_="cl-vieja002")
    hasta_parar(srv, vieja)
    nueva_id = nueva(d, id_="cl-nueva002", sustituye=vieja, leccion_id="cl-vieja002",
                     tipo=grabaciones.SUSTITUIR)
    srv.tx = Transcriptor()
    hasta_parar(srv, nueva_id)
    antes = d.clases_obtener(nueva_id)
    assert d.grabacion_cambio(nueva_id, vieja, cambios_nueva={"estado": "lista"})["id"] == nueva_id
    assert d.clases_obtener(nueva_id)["publicada"] == antes["publicada"] is True


def test_retirar_borra_los_registros_de_la_leccion(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
    hasta_parar(srv, id_)
    otra = "otra-leccion#v#0"
    srv.pc.registros[otra] = {"_id": otra}
    op = grabaciones.operacion_nueva(grabaciones.RETIRAR, creada_por="sub-admin",
                                     ahora="2026-12-09T22:00:00Z", hechos=("ocultar",),
                                     omitidos=("borrar_post", "retirar_loom"))
    assert d.clases_retirar(id_, op) is not None
    assert hasta_parar(srv, id_).estado == "hecha"
    assert srv.pc.listar_ids(f"{id_}#") == [] and otra in srv.pc.registros
    assert d.historial(id_)[0]["accion"] == "retirada"


# ===========================================================================
# Loom (G3b)

def test_subir_loom_publica_en_la_carpeta_del_curso_y_la_liga_es_la_de_skool(d, con_loom):
    srv = con_loom
    id_ = nueva(d, titulo="Cómo darle contexto")
    assert hasta_parar(srv, id_).estado == "esperando"
    lm = srv.lm
    assert srv.bajadas == [f"clases/{id_}/video.mp4"]
    assert lm.hechas("receta") == [("receta", f"{id_}.mp4", "video/mp4", 5 * 1024 ** 2)]
    carpeta = "ari:cloud:loom:sitio-1:folder/activation/act-1/prompting"
    assert lm.hechas("crear_carpeta") == [("crear_carpeta", "Prompting", Loom.WS)]
    assert lm.hechas("publicar") == [("publicar", carpeta)]
    ari = "ari:cloud:loom:sitio-1:video/v1"
    assert lm.hechas("visibilidad") == [("visibilidad", ari, "PUBLIC")], "C-D5"
    assert lm.hechas("titular") == [("titular", ari, "Prompting · 1. Cómo darle contexto")]
    clase = d.clases_obtener(id_)
    assert clase["loom"] == {"ari": ari, "url": "https://www.loom.com/share/v1", "carpeta": carpeta,
                             "visibilidad": "PUBLIC"}
    skool = clase["aula"]["url"]
    assert skool.startswith("https://www.skool.com/irremplazables/classroom/")
    assert clase["liga"] == skool and clase["publicada"] is True, "OS·43.4: el alumno ve Skool"
    assert skool in clase["post"]["texto"] and "loom.com" not in clase["post"]["texto"]
    assert all(not r.exists() for r in srv.rutas), "el video bajado no se queda en /tmp"


def test_la_segunda_leccion_del_curso_usa_la_misma_carpeta(d, con_loom):
    srv = con_loom
    hasta_parar(srv, nueva(d, numero=1))
    srv.tx = Transcriptor()
    hasta_parar(srv, nueva(d, numero=2))
    assert len(srv.lm.hechas("crear_carpeta")) == 1
    assert srv.lm.hechas("publicar")[0] == srv.lm.hechas("publicar")[1]


def test_si_loom_falla_tras_publicar_el_reintento_no_vuelve_a_subir(d, con_loom):
    from pipeline import aula_loom
    srv = con_loom
    srv.lm.falla = {"visibilidad": aula_loom.ErrorLoom("https://algo?X-Amz-Signature=SECRETO")}
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["error"] == ag.TEXTOS["loom_error"] and "SECRETO" not in json.dumps(clase)
    op = grabaciones.reintentar(clase["operacion"], ahora="2026-12-09T21:00:00Z")
    assert d.clases_a_procesando(id_, op) is not None
    assert hasta_parar(srv, id_).estado == "esperando"
    assert len(srv.lm.hechas("receta")) == 1 and len(srv.lm.hechas("publicar")) == 1
    assert len(srv.bajadas) == 1, "no se vuelve a bajar ni a subir"
    assert d.clases_obtener(id_)["loom"]["visibilidad"] == "PUBLIC"


def test_un_video_que_loom_no_acepta_no_se_sube(d, con_loom):
    import dataclasses
    srv = con_loom
    srv.ficha = dataclasses.replace(srv.ficha, tipo=None)
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS["loom_archivo"]
    assert srv.lm.hechas("receta") == []


@pytest.mark.parametrize("clave,excepcion", [("loom_sin_config", "FaltaConfig"),
                                             ("loom_sin_acceso", "SinAcceso")])
def test_sin_claves_o_sin_acceso_a_loom_da_un_texto_fijo(d, con_loom, clave, excepcion, caplog):
    from pipeline import aula_loom
    srv = con_loom
    srv.lm.falla = {"receta": getattr(aula_loom, excepcion)("token=SECRETO")}
    id_ = nueva(d)
    with caplog.at_level(logging.INFO):
        assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS[clave]
    assert "SECRETO" not in caplog.text


def _retirar(d, id_):
    op = grabaciones.operacion_nueva(grabaciones.RETIRAR, creada_por="sub-admin",
                                     ahora="2026-12-09T22:00:00Z", hechos=("ocultar",),
                                     omitidos=("borrar_post",))
    assert d.clases_retirar(id_, op) is not None


def test_retirar_deja_el_video_privado_en_retiradas(d, con_loom):
    srv = con_loom
    a, b = nueva(d, numero=1), nueva(d, numero=2)
    for id_ in (a, b):
        srv.tx = Transcriptor()
        hasta_parar(srv, id_)
        d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
        hasta_parar(srv, id_)
    _retirar(d, a)
    assert hasta_parar(srv, a).estado == "hecha"
    retiradas = "ari:cloud:loom:sitio-1:folder/activation/act-1/retiradas"
    ari = "ari:cloud:loom:sitio-1:video/v1"
    assert ("visibilidad", ari, "OWNER") in srv.lm.llamadas
    assert srv.lm.hechas("crear_carpeta")[-1] == ("crear_carpeta", "Retiradas", Loom.WS)
    assert srv.lm.hechas("mover") == [("mover", ari, retiradas)]
    loom = d.grabacion_leer(a)[0]["loom"]
    assert loom == {**loom, "visibilidad": "OWNER", "carpeta": retiradas, "retirada": True,
                    "mover_pendiente": False}
    _retirar(d, b)
    assert hasta_parar(srv, b).estado == "hecha"
    assert len([c for c in srv.lm.hechas("crear_carpeta") if c[1] == "Retiradas"]) == 1, \
        "la segunda retirada usa la misma carpeta"


def test_si_mover_falla_el_video_queda_privado_y_se_anota(d, con_loom):
    from pipeline import aula_loom
    srv = con_loom
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
    hasta_parar(srv, id_)
    srv.lm.falla = {"mover": aula_loom.ErrorLoom("entrada desconocida")}
    _retirar(d, id_)
    assert hasta_parar(srv, id_).estado == "hecha"
    loom = d.grabacion_leer(id_)[0]["loom"]
    assert loom["visibilidad"] == "OWNER" and loom["mover_pendiente"] is True
    assert "retiradas" not in loom["carpeta"]


def test_si_no_se_puede_hacer_privado_el_retiro_queda_en_error(d, con_loom):
    from pipeline import aula_loom
    srv = con_loom
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
    hasta_parar(srv, id_)
    srv.lm.falla = {"visibilidad": aula_loom.ErrorLoom("no")}
    _retirar(d, id_)
    assert hasta_parar(srv, id_).estado == "error"
    assert pasos(d, id_)["retirar_loom"] == "error"
    assert d.grabacion_leer(id_)[0]["loom"]["visibilidad"] == "PUBLIC"


def test_sustituir_deja_privado_el_video_de_la_vieja(d, con_loom):
    srv = con_loom
    vieja = nueva(d, id_="cl-vieja003")
    hasta_parar(srv, vieja)
    srv.tx = Transcriptor()
    nueva_id = nueva(d, id_="cl-nueva003", sustituye=vieja, leccion_id="cl-vieja003",
                     tipo=grabaciones.SUSTITUIR)
    hasta_parar(srv, nueva_id)
    assert pasos(d, nueva_id)["retirar_loom"] == "hecho"
    v, n = d.grabacion_leer(vieja)[0], d.clases_obtener(nueva_id)
    assert v["loom"]["visibilidad"] == "OWNER" and v["loom"]["retirada"] is True
    assert n["loom"]["visibilidad"] == "PUBLIC" and n["liga"] == n["aula"]["url"] == v["aula"]["url"], \
        "la nueva conserva la liga de la MISMA página de Skool"
    assert v["loom"]["url"] != n["loom"]["url"]


# ===========================================================================
# el post en Skool, por StickyHive (G3c)

@pytest.fixture
def con_post(srv, monkeypatch):
    sin_loom(monkeypatch)
    srv.ps = Posts()
    srv.post = lambda: srv.ps
    return srv


def _aprobar(d, srv, id_, texto="Nueva clase en Prompting: Contexto\n\nCómo darle contexto."):
    hasta_parar(srv, id_)
    assert d.clases_post(id_, {**d.clases_obtener(id_)["post"], "estado": "publicando",
                               "texto": texto}, "por_aprobar") is not None


def test_el_post_aprobado_se_publica_y_queda_su_liga(d, con_post):
    srv = con_post
    id_ = nueva(d)
    _aprobar(d, srv, id_)
    r = ag.avanzar(id_, srv)
    assert (r.estado, r.esperar_s) == ("esperar", ag.ESPERA_POST_S), "StickyHive publica aparte"
    assert hasta_parar(srv, id_).estado == "hecha"
    assert srv.ps.hechas("crear") == [("crear", "Nueva clase en Prompting: Contexto\n\n"
                                                "Cómo darle contexto.")]
    assert srv.ps.hechas("publicar") == [("publicar", "post-1")]
    post = d.clases_obtener(id_)["post"]
    assert post == {**post, "estado": "publicado", "uid": "post-1",
                    "liga": "https://www.skool.com/irremplazables/post-1"}
    assert d.clases_obtener(id_)["operacion"]["estado"] == "hecha"


def test_si_stickyhive_falla_el_reintento_no_crea_otro_post(d, con_post):
    srv = con_post
    srv.ps.estados = ["failed"]
    id_ = nueva(d)
    _aprobar(d, srv, id_)
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["post"]["estado"] == "error" and clase["estado"] == "lista", "la clase sigue"
    assert clase["operacion"]["pasos"][-1]["error"] == ag.TEXTOS["post_error"]
    op = grabaciones.reintentar(clase["operacion"], ahora="2026-12-09T23:00:00Z")
    assert d.grabacion_guardar(id_, antes=clase["operacion"]["actualizada"], operacion=op,
                               cambios={"post": {**clase["post"], "estado": "publicando"}})
    assert hasta_parar(srv, id_).estado == "hecha"
    assert srv.ps.hechas("crear") == [("crear", srv.ps.hechas("crear")[0][1])], "un solo post"
    assert srv.ps.hechas("publicar") == [("publicar", "post-1")] * 2


def test_si_stickyhive_no_confirma_se_avisa_en_vez_de_esperar_siempre(d, con_post):
    srv = con_post
    srv.ps.estados = ["pending"] * (ag.MAX_CONSULTAS_POST + 5)
    id_ = nueva(d)
    _aprobar(d, srv, id_)
    assert hasta_parar(srv, id_, veces=ag.MAX_CONSULTAS_POST + 5).estado == "error"
    assert d.clases_obtener(id_)["operacion"]["pasos"][-1]["error"] == ag.TEXTOS["post_tarda"]
    assert len(srv.ps.hechas("publicar")) == 1, "no se pide publicar dos veces"


def test_sin_acceso_a_stickyhive_da_un_texto_fijo(d, con_post, caplog):
    from pipeline import aula_stickyhive
    srv = con_post
    srv.ps.falla = {"crear": aula_stickyhive.SinAcceso("Bearer SECRETO")}
    id_ = nueva(d)
    _aprobar(d, srv, id_)
    with caplog.at_level(logging.INFO):
        assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["operacion"]["pasos"][-1]["error"] == ag.TEXTOS["post_sin_acceso"]
    assert "SECRETO" not in caplog.text


def test_retirar_borra_el_post_publicado(d, con_post):
    srv = con_post
    id_ = nueva(d)
    _aprobar(d, srv, id_)
    hasta_parar(srv, id_)
    op = grabaciones.operacion_nueva(grabaciones.RETIRAR, creada_por="sub-admin",
                                     ahora="2026-12-09T22:00:00Z", hechos=("ocultar",),
                                     omitidos=("retirar_loom",))
    assert d.clases_retirar(id_, op) is not None
    assert hasta_parar(srv, id_).estado == "hecha"
    assert srv.ps.hechas("borrar") == [("borrar", "post-1")]
    assert d.grabacion_leer(id_)[0]["post"]["borrado_en"]


def test_un_post_que_no_publico_el_os_se_avisa_para_borrarlo_a_mano(d, con_post):
    srv = con_post
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido", "liga": "https://www.skool.com/x/y"}, "por_aprobar")
    hasta_parar(srv, id_)
    op = grabaciones.operacion_nueva(grabaciones.RETIRAR, creada_por="sub-admin",
                                     ahora="2026-12-09T22:00:00Z", hechos=("ocultar",),
                                     omitidos=("retirar_loom",))
    assert d.clases_retirar(id_, op) is not None
    assert hasta_parar(srv, id_).estado == "error"
    assert pasos(d, id_)["borrar_post"] == "error"
    assert srv.ps.hechas("borrar") == []


def test_sustituir_borra_el_post_de_la_vieja(d, con_post):
    srv = con_post
    vieja = nueva(d, id_="cl-vieja004")
    _aprobar(d, srv, vieja)
    hasta_parar(srv, vieja)
    srv.tx = Transcriptor()
    nueva_id = nueva(d, id_="cl-nueva004", sustituye=vieja, leccion_id="cl-vieja004",
                     tipo=grabaciones.SUSTITUIR)
    assert hasta_parar(srv, nueva_id).estado == "esperando"
    assert srv.ps.hechas("borrar") == [("borrar", "post-1")]
    assert d.grabacion_leer(vieja)[0]["post"]["borrado_en"]
    assert d.clases_obtener(nueva_id)["post"]["estado"] == "por_aprobar"


# ===========================================================================
# el handler de la Lambda

def test_el_handler_vuelve_a_encolar_cuando_toca(d, srv, monkeypatch):
    import worker.grabaciones as w
    sin_loom(monkeypatch)
    id_ = nueva(d)
    encolados = []
    assert w.procesar(id_, servicios=srv, encolar=lambda i, s: encolados.append((i, s))) == "esperar"
    assert encolados == [(id_, ag.ESPERA_TRANSCRIPCION_S)]
    monkeypatch.setattr(w, "procesar", lambda clase_id: encolados.append(clase_id))
    w.handler({"Records": [{"body": json.dumps({"tipo": "grabacion", "clase_id": id_})},
                           {"body": json.dumps({"tipo": "otra", "clase_id": id_})}]})
    assert encolados[-1] == id_ and len(encolados) == 2, "un mensaje ajeno se descarta"


# ===========================================================================
# G4: la lección en el Aula de Skool

PROMPTING = ("04dbf9e6a11a428582da2a6a10602122", "d52ba240175e4a9e92f34dc56ef96e05")
VENDE = "e4cddd9a105b4178846a6085d7c4ad74"
GRANDES = "650eb980ba13410e89373724c887ec50"


def test_la_leccion_va_al_aula_en_borrador_con_su_video_y_se_publica_al_publicar(d, con_loom):
    srv = con_loom
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "esperando"
    au = srv.au
    assert au.hechas("crear") == [("crear", *PROMPTING, "Cómo darle contexto")], \
        "al curso y la sección fijos del mapa"
    pagina = "pag1"
    _, pag, titulo, texto, video, ms = au.hechas("actualizar")[0]
    assert (pag, titulo, video, ms) == (pagina, "Cómo darle contexto",
                                        "https://www.loom.com/share/v1", 600_000)
    assert texto.startswith("[v2]") and "Cómo darle contexto a Claude." in texto
    assert [l[0] for l in au.llamadas] == ["crear", "actualizar", "publicar"], \
        "se publica DESPUÉS de tener video y resumen"
    aula = d.clases_obtener(id_)["aula"]
    assert aula == {**aula, "pagina": pagina, "curso_id": PROMPTING[0], "seccion": PROMPTING[1],
                    "estado": "publicada",
                    "url": f"https://www.skool.com/irremplazables/classroom/00fb9fa3?md={pagina}"}
    assert d.clases_obtener(id_)["liga"] == aula["url"], "OS·43.4: la liga es la de Skool, no la de Loom"


def test_omitir_el_post_igual_deja_la_leccion_publicada_en_el_aula(d, con_loom):
    srv = con_loom
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido", "texto": "x"}, "por_aprobar")
    assert hasta_parar(srv, id_).estado == "hecha"
    assert d.clases_obtener(id_)["aula"]["estado"] == "publicada"
    assert len(srv.au.hechas("publicar")) == 1


@pytest.mark.parametrize("seccion,padre", [(GRANDES, GRANDES), (None, VENDE)])
def test_vende_24_7_va_a_la_carpeta_elegida_o_a_la_raiz(d, srv, monkeypatch, seccion, padre):
    sin_loom(monkeypatch)
    id_ = nueva(d, curso="Vende 24/7 en WhatsApp", seccion=seccion)
    hasta_parar(srv, id_)
    assert srv.au.hechas("crear") == [("crear", VENDE, padre, "Cómo darle contexto")]
    assert d.clases_obtener(id_)["aula"]["seccion"] == seccion


def test_un_curso_fuera_del_mapa_deja_la_clase_en_error_sin_tocar_skool(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d, curso="Curso sin lugar")
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert clase["estado"] == "error" and clase["error"] == ag.TEXTOS["aula_sin_curso"]
    assert clase["publicada"] is False and pasos(d, id_)["subir_aula"] == "error"
    assert srv.au.llamadas == []


@pytest.mark.parametrize("clave,excepcion", [("aula_sin_config", "FaltaConfig"),
                                             ("aula_sin_acceso", "SinAcceso"),
                                             ("aula_error", "ErrorPost")])
def test_las_fallas_de_stickyhive_en_el_aula_dan_un_texto_fijo(d, srv, monkeypatch, caplog,
                                                                 clave, excepcion):
    from pipeline import aula_stickyhive
    sin_loom(monkeypatch)
    srv.au.falla = {"crear": getattr(aula_stickyhive, excepcion)("Bearer SECRETO")}
    id_ = nueva(d)
    with caplog.at_level(logging.INFO):
        assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS[clave]
    assert "SECRETO" not in caplog.text


def test_sin_aula_conectada_la_clase_no_se_publica(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    srv.aula = None
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS["aula_sin_config"]


def test_si_publicar_falla_el_reintento_no_crea_otra_pagina(d, srv, monkeypatch):
    from pipeline import aula_stickyhive
    sin_loom(monkeypatch)
    srv.au.falla = {"publicar": aula_stickyhive.ErrorPost("no")}
    id_ = nueva(d)
    assert hasta_parar(srv, id_).estado == "error"
    clase = d.clases_obtener(id_)
    assert pasos(d, id_)["publicar"] == "error" and clase["error"] == ag.TEXTOS["aula_error"]
    assert clase["publicada"] is False
    d.grabacion_guardar(id_, antes=clase["operacion"]["actualizada"],
                        operacion=grabaciones.reintentar(clase["operacion"],
                                                         ahora="2026-12-09T23:00:00Z"))
    assert hasta_parar(srv, id_).estado == "esperando"
    assert len(srv.au.hechas("crear")) == 1 and len(srv.au.hechas("actualizar")) == 1
    assert d.clases_obtener(id_)["aula"]["estado"] == "publicada"


def test_una_escritura_en_cola_se_espera_sin_pedirla_otra_vez(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    srv.au.cola = {"crear": 2, "publicar": 0}
    id_ = nueva(d)
    estados = []
    for _ in range(20):
        r = ag.avanzar(id_, srv)
        estados.append((r.estado, r.esperar_s))
        if r.estado not in ("esperar", "seguir"):
            break
    assert estados.count(("esperar", ag.ESPERA_AULA_S)) == 4, "crear: 3 veces; publicar: 1"
    assert len(srv.au.hechas("crear")) == 1, "nunca se pide crear dos veces"
    assert d.clases_obtener(id_)["aula"]["pagina"] == "pag1", "el id sale del job"
    assert d.clases_obtener(id_)["aula"]["estado"] == "publicada"


def test_un_job_que_no_termina_avisa_y_el_reintento_pregunta_por_el_mismo(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    srv.au.cola = {"crear": ag.MAX_CONSULTAS_AULA + 5}
    id_ = nueva(d)
    assert hasta_parar(srv, id_, veces=ag.MAX_CONSULTAS_AULA + 10).estado == "error"
    assert d.clases_obtener(id_)["error"] == ag.TEXTOS["aula_tarda"]
    job = d.grabacion_leer(id_)[1]["aula"]["job"]
    assert job["que"] == "crear" and job["consultas"] == 0
    clase = d.clases_obtener(id_)
    d.grabacion_guardar(id_, antes=clase["operacion"]["actualizada"],
                        operacion=grabaciones.reintentar(clase["operacion"],
                                                         ahora="2026-12-09T23:00:00Z"))
    assert hasta_parar(srv, id_).estado == "esperando"
    assert len(srv.au.hechas("crear")) == 1


def test_sustituir_cambia_el_video_en_la_misma_pagina_del_aula(d, con_loom):
    srv = con_loom
    vieja = nueva(d, id_="cl-vieja004")
    hasta_parar(srv, vieja)
    srv.tx = Transcriptor()
    nueva_id = nueva(d, id_="cl-nueva004", sustituye=vieja, leccion_id="cl-vieja004",
                     titulo="Cómo darle contexto (2026)", tipo=grabaciones.SUSTITUIR)
    hasta_parar(srv, nueva_id)
    au = srv.au
    assert len(au.hechas("crear")) == 1 and len(au.hechas("publicar")) == 1, \
        "ni página nueva ni otra publicación"
    ultima = au.hechas("actualizar")[-1]
    assert ultima[1] == "pag1" and ultima[2] == "Cómo darle contexto (2026)"
    assert ultima[4] == d.clases_obtener(nueva_id)["loom"]["url"] == "https://www.loom.com/share/v2"
    n = d.clases_obtener(nueva_id)
    assert n["aula"]["pagina"] == "pag1" and n["aula"]["estado"] == "publicada"
    # el video viejo se hace privado DESPUÉS de que la página ya tiene el nuevo
    orden = [p["paso"] for p in n["operacion"]["pasos"]]
    assert orden.index("subir_aula") < orden.index("retirar_loom")


def test_sustituir_una_importada_del_catalogo_solo_cambia_el_video_de_su_pagina(d, con_loom):
    """OS·43.4: la página de una lección importada la escribió el dueño a mano: al sustituir se le
    cambia el video (y la duración), no el título ni el texto, y la liga sigue siendo la de Skool."""
    srv = con_loom
    url = "https://www.skool.com/irremplazables/classroom/00fb9fa3?md=" + "a" * 32
    d.leccion_crear(id_="cl-impor006", clave="aula-prompting-03", numero=3, titulo="Estructuras",
                    resumen=None, grabada_en=None, origen="liga", liga=url, creado_por="import-catalogo",
                    curso="Prompting", leccion_id="prompting-03",
                    extra={"estado": "lista", "publicada": True, "post": {"estado": "omitido"},
                           "aula": {"pagina": "a" * 32, "curso_id": PROMPTING[0], "url": url,
                                    "estado": "publicada", "importada": True}})
    nueva_id = nueva(d, id_="cl-nueva006", numero=3, sustituye="cl-impor006",
                     leccion_id="prompting-03", titulo="Estructuras (2026)", tipo=grabaciones.SUSTITUIR)
    hasta_parar(srv, nueva_id)
    au = srv.au
    assert not au.hechas("crear") and not au.hechas("publicar"), "la misma página, ya publicada"
    (act,) = au.hechas("actualizar")
    assert act[1] == "a" * 32 and act[2] is None and act[3] is None, "ni título ni texto"
    assert act[4] == "https://www.loom.com/share/v1"
    n = d.clases_obtener(nueva_id)
    assert n["liga"] == url and n["aula"]["importada"] is True and n["aula"]["pagina"] == "a" * 32


def test_sustituir_una_leccion_sin_pagina_crea_una_y_la_publica_en_el_cambio(d, con_loom,
                                                                              monkeypatch):
    srv = con_loom
    vieja = nueva(d, id_="cl-vieja005")
    original = ag.PASOS["subir_aula"]
    monkeypatch.setitem(ag.PASOS, "subir_aula", lambda c: None)   # una lección de antes de G4
    hasta_parar(srv, vieja)
    monkeypatch.setitem(ag.PASOS, "subir_aula", original)
    srv.tx = Transcriptor()
    nueva_id = nueva(d, id_="cl-nueva005", sustituye=vieja, leccion_id="cl-vieja005",
                     tipo=grabaciones.SUSTITUIR)
    hasta_parar(srv, nueva_id)
    assert [l[0] for l in srv.au.llamadas] == ["crear", "actualizar", "publicar"]
    assert d.clases_obtener(nueva_id)["aula"]["estado"] == "publicada"


def test_retirar_despublica_la_leccion_del_aula_antes_que_el_video(d, con_loom):
    srv = con_loom
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
    hasta_parar(srv, id_)
    _retirar(d, id_)
    assert hasta_parar(srv, id_).estado == "hecha"
    assert srv.au.hechas("despublicar") == [("despublicar", "pag1")]
    aula = d.grabacion_leer(id_)[0]["aula"]
    assert aula["estado"] == "despublicada" and aula["despublicada_en"]
    assert not srv.au.hechas("borrar"), "no se borra: se puede deshacer"


def test_si_no_se_puede_despublicar_se_avisa_y_la_clase_no_se_toca(d, con_loom):
    from pipeline import aula_stickyhive
    srv = con_loom
    id_ = nueva(d)
    hasta_parar(srv, id_)
    d.clases_post(id_, {"estado": "omitido"}, "por_aprobar")
    hasta_parar(srv, id_)
    srv.au.falla = {"despublicar": aula_stickyhive.ErrorPost("no")}
    _retirar(d, id_)
    assert hasta_parar(srv, id_).estado == "error"
    fila = d.grabacion_leer(id_)[0]
    assert pasos(d, id_)["retirar_aula"] == "error"
    assert fila["operacion"]["pasos"][1]["error"] == ag.TEXTOS["aula_retirar"]
    assert fila["aula"]["estado"] == "publicada" and fila["estado"] == "lista"
    assert pasos(d, id_)["retirar_loom"] == "pendiente", "el video no se hace privado antes"


def test_una_operacion_de_antes_de_g4_sigue_sin_el_aula(d, srv, monkeypatch):
    sin_loom(monkeypatch)
    id_ = nueva(d)
    fila = d.clases_obtener(id_)
    op = fila["operacion"]
    op["pasos"] = [p for p in op["pasos"] if p["paso"] != "subir_aula"]
    d.grabacion_guardar(id_, antes=op["actualizada"], operacion=op)
    assert hasta_parar(srv, id_).estado == "esperando"
    assert srv.au.llamadas == [] and d.clases_obtener(id_)["aula"] is None
    assert d.clases_obtener(id_)["publicada"] is True
