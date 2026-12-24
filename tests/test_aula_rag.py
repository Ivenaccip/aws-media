"""RAG del Aula: catálogo, transcripción, troceo, resumen, buscador y la herramienta de ingesta.

Todo con dobles: ni AssemblyAI ni OpenAI ni Pinecone ni ffmpeg. Cero dólares, cero red.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from pipeline import (aula_catalogo, aula_resumen, aula_trozos, buscador, buscador_pinecone,
                      transcripcion)
from tools import ingesta_aula

RAIZ = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fila(**cambios) -> dict:
    base = {"id": "sjc-03", "curso": "Sácale el Jugo a Claude", "orden": 3,
            "titulo": "Claude 101", "url": "https://www.skool.com/irremplazables/classroom/x",
            "archivo": "clase 3.mp4"}
    base.update(cambios)
    return {k: v for k, v in base.items() if v is not None}


def catalogo(*filas) -> dict:
    return {"version": 1, "lecciones": list(filas) or [fila()]}


def leccion(**cambios) -> aula_catalogo.Leccion:
    return aula_catalogo.validar(catalogo(fila(**cambios)))[0]


def canonico(leccion_id: str, frases: list[str], *, pausa: float = 1.0) -> dict:
    """Un canónico de juguete: cada frase cierra en punto, 0.4 s por palabra."""
    from tools.normalizers.common import build_canonical
    palabras, t = [], 0.0
    for frase in frases:
        for w in frase.split():
            palabras.append({"text": w, "start": round(t, 3), "end": round(t + 0.3, 3)})
            t += 0.4
        t += pausa
    return build_canonical(leccion_id, t, "es", "assemblyai", "universal-3-5-pro", palabras)


def frase(n: int, palabras: int = 30) -> str:
    return " ".join(f"palabra{n}x{i}" for i in range(palabras - 1)) + f" fin{n}."


# ------------------------------------------------------------------ catálogo

def test_el_ejemplo_del_repo_es_valido():
    lecciones = aula_catalogo.cargar(aula_catalogo.EJEMPLO)
    assert [l.id for l in lecciones] == ["demo-sjc-01", "demo-sjc-02", "demo-ind-01"]
    assert aula_catalogo.ids_buscables(lecciones) == ["demo-sjc-01", "demo-sjc-02"]
    assert aula_catalogo.ids_buscables(lecciones, ["Industrial y Autónoma"]) == []


@pytest.mark.parametrize("cambio, mensaje", [
    ({"id": "Mayus"}, "id inválido"),
    ({"id": "a#b"}, "id inválido"),
    ({"url": "https://youtube.com/x"}, "«url» debe empezar"),
    ({"url": "http://www.skool.com/x"}, "«url» debe empezar"),
    ({"archivo": "/abs/clase.mp4"}, "ruta relativa"),
    ({"archivo": "C:\\videos\\clase.mp4"}, "ruta relativa"),
    ({"archivo": "../fuera.mp4"}, "ruta relativa"),
    ({"archivo": None}, "no hay nada que indexar"),
    ({"nivel": "experto"}, "«nivel»"),
    ({"orden": 0}, "«orden»"),
    ({"orden": True}, "«orden»"),
    ({"visible": "si"}, "«visible»"),
    ({"ligaa": "x"}, "campo desconocido"),
    ({"titulo": "  "}, "«titulo» vacío"),
])
def test_el_validador_rechaza(cambio, mensaje):
    with pytest.raises(aula_catalogo.CatalogoInvalido) as e:
        aula_catalogo.validar(catalogo(fila(**cambio)))
    assert any(mensaje in err for err in e.value.errores), e.value.errores


def test_ids_repetidos_y_todos_los_errores_juntos():
    with pytest.raises(aula_catalogo.CatalogoInvalido) as e:
        aula_catalogo.validar(catalogo(fila(), fila(), fila(id="otra", url="x")))
    assert len(e.value.errores) == 2
    assert "id repetido" in e.value.errores[0]


def test_loom_se_acepta_porque_las_ligas_pueden_cambiar():
    assert leccion(url="https://www.loom.com/share/abc").url.startswith("https://www.loom.com/")


@pytest.mark.parametrize("seg, texto", [(0, "0:00"), (760.4, "12:40"), (3725, "1:02:05")])
def test_minuto(seg, texto):
    assert aula_catalogo.minuto(seg) == texto


# ------------------------------------------------------------------ transcripción

class Resp:
    def __init__(self, status=200, datos=None):
        self.status_code = status
        self._datos = datos or {}
        self.text = json.dumps(self._datos)

    def json(self):
        return self._datos


class HttpFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def request(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def cliente(*respuestas):
    http = HttpFalso(*respuestas)
    return transcripcion.AssemblyAI("clave", http=http, dormir=lambda s: None), http


def test_el_perfil_es_de_busqueda_no_de_corte():
    p = transcripcion.payload_clases("u", ["Claude", "MCP"])
    assert p["language_code"] == "es"
    assert "language_detection" not in p and "disfluencies" not in p
    assert "omit filler words" in p["prompt"]
    assert p["keyterms_prompt"] == ["Claude", "MCP"]
    assert "keyterms_prompt" not in transcripcion.payload_clases("u", [])


def test_costo_solo_de_pricing_json():
    precios = json.loads((RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))["assemblyai"]
    base = precios["models"]["universal-3-5-pro"]["usd_per_hour"]
    extra = precios["addons"]["keyterms_prompt"]["usd_per_hour"]
    assert transcripcion.costo_usd(3600, False) == pytest.approx(base)
    assert transcripcion.costo_usd(30 * 3600, True) == pytest.approx(30 * (base + extra))


def test_subir_y_consultar_reintentan():
    cli, http = cliente(requests.ConnectionError("x"), Resp(503), Resp(200, {"upload_url": "u"}))
    ruta = FIXTURES / "assemblyai_sample.json"
    assert cli.subir_audio(ruta) == "u"
    assert len(http.llamadas) == 3
    cli, _ = cliente(requests.ReadTimeout("x"), Resp(200, {"status": "processing"}))
    assert cli.consultar("t1")["status"] == "processing"


def test_crear_no_reintenta_lo_que_pudo_haber_llegado():
    for falla in (requests.ReadTimeout("x"), requests.ConnectionError("reset"), Resp(502)):
        cli, http = cliente(falla, Resp(200, {"id": "doble"}))
        with pytest.raises(transcripcion.EnvioIncierto):
            cli.crear("u")
        assert len(http.llamadas) == 1


def test_crear_reintenta_lo_que_seguro_no_llego():
    cli, http = cliente(requests.ConnectTimeout("x"), Resp(429), Resp(200, {"id": "t1"}))
    assert cli.crear("u", ["Claude"]) == "t1"
    assert http.llamadas[-1][2]["json"]["keyterms_prompt"] == ["Claude"]


def test_a_canonico():
    data = json.loads((FIXTURES / "assemblyai_sample.json").read_text(encoding="utf-8"))
    doc = transcripcion.a_canonico(data, "sjc-03", "clase 3.mp4")
    assert doc["source"] == {"id": "sjc-03", "duration": data["audio_duration"], "path": "clase 3.mp4"}
    assert doc["words"][0]["start"] == 0.12 and doc["asr"]["backend"] == "assemblyai"
    assert doc["asr"]["transcript_id"] == data["id"]
    with pytest.raises(transcripcion.ErrorTranscripcion):
        transcripcion.a_canonico({**data, "status": "processing"}, "sjc-03")


# ------------------------------------------------------------------ troceo

def test_trozos_de_video_tamano_solape_y_minutos():
    l = leccion()
    doc = canonico("sjc-03", [frase(n) for n in range(40)])
    trozos = aula_trozos.trocear_leccion(l, doc)
    assert len(trozos) > 3
    for t in trozos[:-1]:
        assert aula_trozos.MIN_CARACTERES <= len(t.cuerpo) <= aula_trozos.MAX_CARACTERES
    assert len(trozos[-1].cuerpo) <= aula_trozos.MAX_CARACTERES
    for a, b in zip(trozos, trozos[1:]):        # solape de 1 segmento
        ultima = a.cuerpo.rsplit(" fin", 2)[-2].split(". ")[-1]
        assert b.cuerpo.startswith(ultima)
        assert b.inicio_s < a.fin_s
    assert trozos[0].inicio_s == 0.0
    assert trozos[-1].fin_s == doc["words"][-1]["end"]
    assert [t.clave for t in trozos[:2]] == ["sjc-03#v#0", "sjc-03#v#1"]
    assert trozos[0].texto.startswith("Curso: Sácale el Jugo a Claude · Lección 3: Claude 101\n")


def test_un_segmento_gigante_se_parte_por_palabras():
    doc = canonico("sjc-03", [frase(0, palabras=600)])
    trozos = aula_trozos.trocear_leccion(leccion(), doc)
    assert len(trozos) >= 2
    assert all(len(t.cuerpo) <= aula_trozos.MAX_CARACTERES for t in trozos)


def test_la_cola_chica_se_funde():
    doc = canonico("sjc-03", [frase(0, 200), frase(1, 20)])   # ~2000 + ~250 caracteres
    trozos = aula_trozos.trocear_leccion(leccion(), doc)
    assert all(len(t.cuerpo) >= aula_trozos.COLA_MIN for t in trozos)


def test_texto_escrito_y_video_conviven():
    l = leccion(texto="Primer párrafo.\n\nSegundo párrafo.")
    trozos = aula_trozos.trocear_leccion(l, canonico("sjc-03", [frase(0)]))
    assert [t.tipo for t in trozos] == ["video", "texto"]
    assert trozos[1].clave == "sjc-03#t#0" and trozos[1].inicio_s is None
    assert "inicio_s" not in trozos[1].registro()


def test_un_canonico_ajeno_truena():
    with pytest.raises(aula_trozos.CanonicoAjeno):
        aula_trozos.trocear_leccion(leccion(), canonico("otra", [frase(0)]))


def test_titulo_enorme_truena_en_vez_de_cortar():
    assert "pasa de 200" in str(pytest.raises(aula_catalogo.CatalogoInvalido,
                                              leccion, titulo="x" * 201).value)
    l = aula_catalogo.Leccion(id="sjc-03", curso="C", orden=1, titulo="x" * 2000, url="u")
    with pytest.raises(ValueError, match="tope"):
        aula_trozos.trocear_leccion(l, canonico("sjc-03", [frase(n) for n in range(10)]))


def test_nada_personal_ni_la_liga_entra_a_pinecone():
    """HANDOFF-RAG §3.3: solo el corpus. Y la liga/el título se resuelven del catálogo."""
    l = leccion(texto="Un texto.", nivel="cero", herramienta="COI")
    for t in aula_trozos.trocear_leccion(l, canonico("sjc-03", [frase(0)])):
        r = t.registro()
        assert set(r) <= aula_trozos.CAMPOS_REGISTRO
        assert "url" not in r and "titulo" not in r and "curso" not in r


# ------------------------------------------------------------------ buscador

def test_falso_filtra_reemplaza_y_agrupa():
    m = buscador.BuscadorFalso()
    m.subir([{"_id": "a#v#0", "leccion_id": "a", "texto": "contexto para Claude", "inicio_s": 5.0},
             {"_id": "a#v#1", "leccion_id": "a", "texto": "contexto contexto Claude", "inicio_s": 9.0},
             {"_id": "b#v#0", "leccion_id": "b", "texto": "contexto en n8n"}])
    m.subir([{"_id": "b#v#0", "leccion_id": "b", "texto": "otra cosa"}])
    assert len(m.registros) == 3
    hs = buscador.buscar("contexto Claude", lecciones=["a", "b"], motor=m)
    assert {h.leccion_id for h in hs} == {"a"}
    mejores = buscador.mejor_por_leccion(hs)
    assert len(mejores) == 1 and mejores[0].clave == "a#v#0"
    assert buscador.buscar("contexto", lecciones=["b"], motor=m) == []
    assert buscador.buscar("contexto", lecciones=[], motor=m) == []


def test_sin_clave_no_cae_al_falso(monkeypatch):
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    with pytest.raises(buscador.NoDisponible, match="PINECONE_API_KEY"):
        buscador.obtener("pinecone")
    monkeypatch.delenv("AULA_BUSCADOR", raising=False)
    with pytest.raises(buscador.NoDisponible):
        buscador.obtener()


def test_solo_un_archivo_importa_pinecone():
    culpables = []
    for ruta in RAIZ.rglob("*.py"):
        rel = ruta.relative_to(RAIZ).as_posix()
        if rel.split("/")[0] in {"venv", ".venv", "node_modules", "tests", "vendor"}:
            continue
        try:
            arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for n in ast.walk(arbol):
            mods = ([a.name for a in n.names] if isinstance(n, ast.Import)
                    else [n.module or ""] if isinstance(n, ast.ImportFrom) else [])
            if any(m == "pinecone" or m.startswith("pinecone.") for m in mods):
                culpables.append(rel)
    assert set(culpables) == {"pipeline/buscador_pinecone.py"}


class IndiceFalso:
    def __init__(self, matches):
        self.llamadas = {}
        self._matches = matches
        self.documents = self

    def search(self, **kw):
        self.llamadas["search"] = kw
        return SimpleNamespace(matches=self._matches,
                               usage=SimpleNamespace(read_units=1, embed_total_tokens=7))


class Doc(dict):
    def __init__(self, id_, score, **campos):
        super().__init__(campos)
        self.id, self.score = id_, score


def pc_falso(matches, orden_rerank):
    idx = IndiceFalso(matches)
    pc = SimpleNamespace(
        index=lambda name: idx,
        indexes=SimpleNamespace(exists=lambda n: False,
                                create=lambda **kw: kw, describe=lambda n: {"name": n}),
        inference=SimpleNamespace(rerank=lambda **kw: SimpleNamespace(
            data=[SimpleNamespace(index=i, score=s) for i, s in orden_rerank],
            usage=SimpleNamespace(rerank_units=1))))
    return pc, idx


def test_pinecone_busca_filtra_por_leccion_y_rerankea():
    pytest.importorskip("pinecone")
    pc, idx = pc_falso([Doc("a#v#0", 0.5, leccion_id="a", texto="t0", inicio_s=1.0, fin_s=2.0),
                        Doc("b#v#3", 0.4, leccion_id="b", texto="t1")], [(1, 0.9), (0, 0.2)])
    m = buscador_pinecone.BuscadorPinecone("k", pc=pc)
    hs = m.buscar("¿cómo?", lecciones=["a", "b"], k=20, rerank=8)
    assert [(h.clave, h.puntaje) for h in hs] == [("b#v#3", 0.9), ("a#v#0", 0.2)]
    kw = idx.llamadas["search"]
    assert kw["namespace"] == "clases" and kw["top_k"] == 20
    assert kw["filter"] == {"leccion_id": {"$in": ["a", "b"]}}
    assert kw["score_by"][0].field == "texto" and kw["score_by"][0].query == "¿cómo?"
    assert m.uso == {"read_units": 1, "embed_tokens": 7, "rerank_units": 1}


def test_pinecone_crea_el_indice_con_embedding_integrado_en_us_east_1():
    pytest.importorskip("pinecone")
    pc, _ = pc_falso([], [])
    kw = buscador_pinecone.BuscadorPinecone("k", pc=pc).crear_indice()
    assert kw["name"] == "aula-v1"
    assert kw["deployment"] == {"deployment_type": "managed", "cloud": "aws", "region": "us-east-1"}
    assert kw["schema"] == {"fields": {"texto": {"type": "string",
                                                 "embed": {"model": "llama-text-embed-v2"}}}}


# ------------------------------------------------------------------ herramienta

@pytest.fixture
def aula(tmp_path, monkeypatch):
    videos = tmp_path / "videos"
    videos.mkdir()
    (videos / "clase 3.mp4").write_bytes(b"video")
    monkeypatch.setattr(ingesta_aula, "duracion_s", lambda v: 1800.0)
    monkeypatch.setattr(ingesta_aula, "extraer_audio",
                        lambda v, d: (d.parent.mkdir(parents=True, exist_ok=True),
                                      d.write_bytes(b"a"), d)[2])
    return SimpleNamespace(videos=videos, base=tmp_path / "tr", pend=tmp_path / "tr" / "_p.json",
                           trabajo=tmp_path / "w")


class AaiFalso:
    def __init__(self, estados):
        self.estados = list(estados)
        self.creadas = 0

    def subir_audio(self, ruta):
        return "u"

    def crear(self, url, terminos=None):
        self.creadas += 1
        return f"t{self.creadas}"

    def consultar(self, tid):
        estado = self.estados.pop(0)
        if estado != "completed":
            return {"id": tid, "status": estado}
        data = json.loads((FIXTURES / "assemblyai_sample.json").read_text(encoding="utf-8"))
        return {**data, "id": tid}


def _transcribir(aula, cli, confirmar=True, terminos=()):
    return ingesta_aula.cmd_transcribir(
        [leccion()], videos=aula.videos, terminos=list(terminos), confirmar=confirmar, cli=cli,
        dormir=lambda s: None, base=aula.base, ruta_pendientes=aula.pend, trabajo=aula.trabajo)


def test_transcribir_sin_confirmar_no_manda_nada(aula, capsys):
    cli = AaiFalso([])
    assert _transcribir(aula, cli, confirmar=False, terminos=["Claude"]) == 0
    assert cli.creadas == 0 and not aula.pend.exists()
    salida = capsys.readouterr().out
    assert "30:00" in salida and "dólares" in salida and "Ensayo" in salida


def test_transcribir_anota_el_id_antes_de_esperar_y_no_paga_dos_veces(aula):
    cli = AaiFalso(["processing", "completed"])
    assert _transcribir(aula, cli) == 0
    assert cli.creadas == 1
    assert ingesta_aula.ruta_canonico("sjc-03", aula.base).exists()
    assert json.loads(aula.pend.read_text()) == {}
    assert not list((aula.trabajo / "audio").glob("*"))      # el audio temporal se borra
    assert _transcribir(aula, AaiFalso([])) == 0              # ya existe: no se vuelve a pagar


def test_transcribir_confirmado_va_clase_por_clase(aula, monkeypatch, capsys):
    # Medir todo antes de mandar era bajar de OneDrive los 60 GB antes de la primera.
    pasos = []
    monkeypatch.setattr(ingesta_aula, "duracion_s", lambda v: (pasos.append(("mide", v.name)), 1800.0)[1])
    (aula.videos / "clase 4.mp4").write_bytes(b"video")
    cli = AaiFalso(["completed", "completed"])
    cli.crear = lambda url, terminos=None: (pasos.append(("manda", url)), f"t{len(pasos)}")[1]
    cli.subir_audio = lambda ruta: ruta.name
    l4 = aula_catalogo.validar({"version": 1, "lecciones": [
        {"id": "sjc-04", "curso": "SJC", "orden": 4, "titulo": "Cuatro",
         "url": "https://www.skool.com/x", "archivo": "clase 4.mp4"}]})[0]
    assert ingesta_aula.cmd_transcribir(
        [leccion(), l4], videos=aula.videos, terminos=[], confirmar=True, cli=cli,
        dormir=lambda s: None, base=aula.base, ruta_pendientes=aula.pend, trabajo=aula.trabajo) == 0
    assert pasos == [("mide", "clase 3.mp4"), ("manda", "sjc-03.m4a"),
                     ("mide", "clase 4.mp4"), ("manda", "sjc-04.m4a")]
    salida = capsys.readouterr().out
    assert "[1/2] sjc-03" in salida and "(van $" in salida and "TOTAL: 2 lección(es), 1.00 h" in salida


def test_transcribir_retoma_un_id_anotado_sin_crear_otro(aula):
    ingesta_aula.guardar_pendientes({"sjc-03": {"transcript_id": "viejo", "archivo": "clase 3.mp4"}},
                                    aula.pend)
    cli = AaiFalso(["completed"])
    assert _transcribir(aula, cli, confirmar=False) == 0
    assert cli.creadas == 0
    assert ingesta_aula.ruta_canonico("sjc-03", aula.base).exists()


def test_subir_reemplaza_y_borra_trozos_viejos(tmp_path):
    l = leccion()
    base = tmp_path / "tr"
    base.mkdir()
    doc = canonico("sjc-03", [frase(n) for n in range(10)])
    ingesta_aula.ruta_canonico("sjc-03", base).write_text(json.dumps(doc), encoding="utf-8")
    motor = buscador.BuscadorFalso()
    motor.subir([{"_id": f"sjc-03#v#{n}", "leccion_id": "sjc-03", "texto": "viejo"} for n in range(50)]
                + [{"_id": "sjc-030#v#0", "leccion_id": "sjc-030", "texto": "otra lección"}])
    r = ingesta_aula.subir([l], motor, base=base)
    nuevos = aula_trozos.trocear_leccion(l, doc)
    assert r["subidos"] == len(nuevos) and r["borrados"] == 50 - len(nuevos)
    assert motor.listar_ids("sjc-03#") == sorted(t.clave for t in nuevos)
    assert "sjc-030#v#0" in motor.registros          # el prefijo lleva «#»: no toca a sjc-030


def test_videos_lista_rutas_relativas_y_marca_las_del_catalogo(tmp_path, capsys):
    (tmp_path / "Mate - FAI" / "sub").mkdir(parents=True)
    (tmp_path / "Mate - FAI" / "clase 3.mp4").write_bytes(b"x")
    (tmp_path / "Mate - FAI" / "sub" / "Clase 4.MOV").write_bytes(b"x")
    (tmp_path / "Mate - FAI" / "notas.txt").write_text("no")
    (tmp_path / "Mate - FAI" / "._clase 3.mp4").write_bytes(b"x")      # metadatos de Mac
    (tmp_path / "Mate - FAI" / "vacio.mp4").write_bytes(b"")
    assert ingesta_aula.cmd_videos(tmp_path / "Mate - FAI", [leccion()]) == 0
    salida = capsys.readouterr().out
    assert "(3 videos)" in salida and "sub/Clase 4.MOV" in salida and "notas" not in salida
    assert "._clase" not in salida and "vacio.mp4  (VACÍO: 0 bytes)" in salida
    assert "clase 3.mp4  → en el catálogo como sjc-03" in salida


def test_probar_pinecone_sube_busca_y_borra_aunque_tarde(capsys):
    class Lento(buscador.BuscadorFalso):
        def __init__(self):
            super().__init__()
            self.vueltas, self.creado = 0, False

        def crear_indice(self):
            self.creado = True

        def buscar(self, consulta, **kw):
            """Como el real: devuelve todo lo visible, ordenado. La 1.ª vez aún no ve nada."""
            self.vueltas += 1
            if self.vueltas == 1:
                return []
            return [buscador.Hallazgo(r["_id"], r["leccion_id"], 1.0 - n / 10, None, None, r["texto"])
                    for n, r in enumerate(sorted(self.registros.values(), key=lambda r: r["_id"]))]

    m = Lento()
    assert ingesta_aula.cmd_probar(confirmar=True, motor=m, dormir=lambda s: None) == 0
    assert m.creado and m.vueltas == 2 and m.registros == {}
    assert "el de Claude quedó primero" in capsys.readouterr().out
    assert not aula_catalogo.PATRON_ID.match(ingesta_aula.LECCION_PRUEBA)


def test_probar_pinecone_borra_aunque_falle():
    m = buscador.BuscadorFalso()
    m.crear_indice = lambda: None
    m.buscar = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("se cayó"))
    with pytest.raises(RuntimeError):
        ingesta_aula.cmd_probar(confirmar=True, motor=m, dormir=lambda s: None)
    assert m.registros == {}


def test_probar_pinecone_sin_confirmar_no_toca_nada():
    assert ingesta_aula.cmd_probar(confirmar=False, motor=None) == 0


def test_validar_avisa_las_ligas_por_llenar(capsys):
    l = leccion(url="https://www.skool.com/POR-LLENAR-sjc-03")
    assert ingesta_aula.cmd_validar([l], None) == 0
    assert "Liga pendiente" in capsys.readouterr().out


def test_el_catalogo_del_repo_es_valido():
    lecciones = aula_catalogo.cargar()
    assert all(l.archivo for l in lecciones)


# ------------------------------------------------------------------ resumen y contexto (OpenAI)

PRECIOS = {"rag": {"modelos": {"gpt-5-mini": {"entrada": 0.25, "cache_leida": 0.025, "salida": 2.0},
                              "gpt-6-luna": {"entrada": 0.10, "cache_leida": 0.01, "salida": 0.50}}}}


def _trozos_y_doc(n=10):
    doc = canonico("sjc-03", [frase(i) for i in range(n)])
    return aula_trozos.trocear_leccion(leccion(), doc), doc


def respuesta_openai(n_trozos, *, contextos=None, fin="stop", uso=(1000, 300, 200), contenido=None):
    datos = {"resumen": "  La clase   explica Claude 101. ",
             "temas": ["Claude", "claude", "Projects", " "],
             "contextos": contextos if contextos is not None
             else [f"El instructor explica el paso {i} en Claude." for i in range(n_trozos)]}
    return Resp(200, {"choices": [{"finish_reason": fin, "message": {
                          "content": contenido if contenido is not None else json.dumps(datos)}}],
                      "usage": {"prompt_tokens": uso[0], "completion_tokens": uso[1],
                                "prompt_tokens_details": {"cached_tokens": uso[2]}}})


def openai_falso(*respuestas):
    http = HttpFalso(*respuestas)
    return aula_resumen.OpenAI("sk-x", http=http, dormir=lambda s: None), http


def test_la_peticion_pide_json_estricto_y_numera_los_trozos():
    trozos, _ = _trozos_y_doc()
    p = aula_resumen.payload(leccion(), trozos, "gpt-5-mini")
    assert p["model"] == "gpt-5-mini" and p["reasoning_effort"] == "low"
    assert p["response_format"]["json_schema"]["strict"] is True
    assert "temperature" not in p                       # gpt-5 no la acepta
    usuario = p["messages"][1]["content"]
    assert usuario.startswith("Curso: Sácale el Jugo a Claude\nLección 3: Claude 101")
    assert f"[{len(trozos) - 1}] " in usuario and "[0] 0:00–" in usuario
    assert "No escribas nombres de personas" in p["messages"][0]["content"]


def test_costo_del_resumen_solo_de_pricing_json():
    assert aula_resumen.costo_usd("gpt-5-mini", 1_000_000, 0, pricing=PRECIOS) == 0.25
    assert aula_resumen.costo_usd("gpt-5-mini", 1000, 100, 1000, pricing=PRECIOS) == pytest.approx(
        (1000 * 0.025 + 100 * 2.0) / 1e6)
    assert aula_resumen.costo_usd("gpt-9", 1000, 100, pricing=PRECIOS) is None


def test_el_cliente_reintenta_y_limpia_la_respuesta():
    trozos, _ = _trozos_y_doc()
    cli, http = openai_falso(requests.ConnectionError("x"), Resp(429), respuesta_openai(len(trozos)))
    r, uso, error = cli.resumir(leccion(), trozos, "gpt-5-mini")
    assert error is None and len(http.llamadas) == 3
    assert http.llamadas[0][2]["headers"]["Authorization"] == "Bearer sk-x"
    assert r["resumen"] == "La clase explica Claude 101."
    assert r["temas"] == ["Claude", "Projects"]          # sin repetidos ni vacíos
    assert r["avisos"] == []
    assert uso == {"modelo": "gpt-5-mini", "entrada": 1000, "salida": 300, "cache_leida": 200}


@pytest.mark.parametrize("cambio, error", [
    ({"contextos": ["uno"]}, "contextos para"),
    ({"contextos": "MUCHOS"}, "contexto 0"),
    ({"fin": "length"}, "se cortó"),
    ({"contenido": "no es json"}, "no es JSON"),
])
def test_una_respuesta_que_no_sirve_no_se_guarda_pero_su_uso_se_cuenta(cambio, error):
    trozos, _ = _trozos_y_doc()
    if cambio.get("contextos") == "MUCHOS":
        cambio = {"contextos": ["x" * 500] * len(trozos)}
    cli, _ = openai_falso(respuesta_openai(len(trozos), **cambio))
    r, uso, motivo = cli.resumir(leccion(), trozos, "gpt-5-mini")
    assert r is None and error in motivo and uso["entrada"] == 1000


def test_sin_clave_de_openai_no_manda_nada():
    with pytest.raises(aula_resumen.ErrorResumen, match="OPENAI_API_KEY"):
        aula_resumen.OpenAI("")


def test_el_contexto_va_en_lo_embebido_pero_no_en_el_fragmento():
    trozos, _ = _trozos_y_doc()
    l = leccion()
    respuesta = {"resumen": "Resumen.", "temas": ["Claude"],
                 "contextos": [f"Contexto {i}." for i in range(len(trozos))]}
    datos = aula_resumen.armar(l, trozos, respuesta, uso={"modelo": "gpt-5-mini"}, costo=0.001)
    con = aula_resumen.aplicar(l, trozos, aula_resumen.validar_archivo(datos, "sjc-03"))
    assert len(con) == len(trozos) + 1
    t0 = con[0]
    assert t0.texto == f"{aula_trozos.encabezado(l)}\nContexto: Contexto 0.\n{trozos[0].cuerpo}"
    assert aula_trozos.contexto_de(t0) == "Contexto 0." and t0.cuerpo == trozos[0].cuerpo
    h = buscador.Hallazgo(t0.clave, "sjc-03", 0.9, t0.inicio_s, t0.fin_s, t0.texto)
    assert h.cuerpo == trozos[0].cuerpo and not h.es_resumen
    r = con[-1]
    assert r.clave == "sjc-03#r#0" and r.tipo == "resumen" and r.inicio_s is None
    assert r.texto.endswith("\nResumen: Resumen.\nTemas: Claude")
    for t in con:
        assert set(t.registro()) <= aula_trozos.CAMPOS_REGISTRO


def test_un_resumen_de_otro_troceo_no_se_usa():
    trozos, _ = _trozos_y_doc()
    respuesta = {"resumen": "R.", "temas": ["T"], "contextos": ["c"] * len(trozos)}
    datos = aula_resumen.armar(leccion(), trozos, respuesta, uso={"modelo": "m"}, costo=None)
    otros = aula_trozos.trocear_leccion(leccion(), canonico("sjc-03", [frase(i) for i in range(11)]))
    assert aula_resumen.vigente(datos, trozos) and not aula_resumen.vigente(datos, otros)
    assert aula_resumen.aplicar(leccion(), otros, datos) == otros


@pytest.mark.parametrize("cambio, mensaje", [
    ({"leccion_id": "otra"}, "es de «otra»"),
    ({"version": 9}, "versión"),
    ({"temas": ["x" * 200]}, "«temas»"),
    ({"trozos": [{"clave": "a", "huella": "b", "contexto": ""}]}, "trozo 0"),
])
def test_un_resumen_editado_mal_truena_con_su_motivo(cambio, mensaje):
    datos = {"version": 1, "leccion_id": "sjc-03", "resumen": "R.", "temas": [], "trozos": []}
    datos.update(cambio)
    with pytest.raises(aula_resumen.ResumenInvalido, match=mensaje):
        aula_resumen.validar_archivo(datos, "sjc-03")


class ResumidorFalso:
    def __init__(self):
        self.llamadas = 0

    def resumir(self, leccion, trozos, nombre):
        self.llamadas += 1
        return ({"resumen": "Trata de Claude.", "temas": ["Claude"],
                 "contextos": [f"Paso {i} con Claude." for i in range(len(trozos))]},
                {"modelo": nombre, "entrada": 4000, "salida": 900, "cache_leida": 0}, None)


@pytest.fixture
def con_transcript(tmp_path):
    base = tmp_path / "tr"
    base.mkdir()
    doc = canonico("sjc-03", [frase(n) for n in range(10)])
    ingesta_aula.ruta_canonico("sjc-03", base).write_text(json.dumps(doc), encoding="utf-8")
    return SimpleNamespace(base=base, resumenes=tmp_path / "res", trabajo=tmp_path / "w", doc=doc)


def _resumir(c, cli, **kw):
    return ingesta_aula.cmd_resumir([leccion()], cli=cli, base=c.base, resumenes=c.resumenes,
                                    pricing=PRECIOS, **kw)


def test_resumir_sin_confirmar_da_el_costo_y_no_manda_nada(con_transcript, capsys):
    cli = ResumidorFalso()
    assert _resumir(con_transcript, cli, confirmar=False) == 0
    salida = capsys.readouterr().out
    assert cli.llamadas == 0 and not con_transcript.resumenes.exists()
    assert "gpt-6-luna" in salida and "dólares" in salida and "Ensayo" in salida


def test_resumir_sin_precio_no_corre(con_transcript, monkeypatch, capsys):
    monkeypatch.setenv("AULA_RESUMEN_MODELO", "gpt-9")
    assert _resumir(con_transcript, ResumidorFalso(), confirmar=True) == 1
    assert "No hay precio de gpt-9" in capsys.readouterr().out


def test_resumir_guarda_no_paga_dos_veces_y_subir_lleva_contexto(con_transcript, capsys):
    c = con_transcript
    cli = ResumidorFalso()
    assert _resumir(c, cli, confirmar=True) == 0
    assert cli.llamadas == 1 and (c.resumenes / "sjc-03.json").exists()
    assert _resumir(c, cli, confirmar=True) == 0                 # vigente: no se vuelve a pagar
    assert cli.llamadas == 1
    assert _resumir(c, cli, confirmar=True, rehacer=True) == 0
    assert cli.llamadas == 2
    capsys.readouterr()
    assert ingesta_aula.cmd_trocear([leccion()], muestra=1, base=c.base, trabajo=c.trabajo,
                                    resumenes=c.resumenes) == 0
    salida = capsys.readouterr().out
    assert "Contexto: Paso 0 con Claude." in salida and "resumen de la lección" in salida
    motor = buscador.BuscadorFalso()
    ingesta_aula.subir([leccion()], motor, base=c.base, resumenes=c.resumenes)
    assert "sjc-03#r#0" in motor.registros
    assert motor.registros["sjc-03#v#0"]["texto"].split("\n")[1] == "Contexto: Paso 0 con Claude."


def test_si_el_troceo_cambia_el_resumen_se_ignora_y_se_avisa(con_transcript, capsys):
    c = con_transcript
    _resumir(c, ResumidorFalso(), confirmar=True)
    doc = canonico("sjc-03", [frase(n) for n in range(12)])
    ingesta_aula.ruta_canonico("sjc-03", c.base).write_text(json.dumps(doc), encoding="utf-8")
    capsys.readouterr()
    trozos, _ = ingesta_aula.trozos_de([leccion()], c.base, c.resumenes)
    assert all(t.tipo != "resumen" and aula_trozos.contexto_de(t) is None for t in trozos)
    ingesta_aula.cmd_trocear([leccion()], muestra=0, base=c.base, trabajo=c.trabajo,
                             resumenes=c.resumenes)
    assert "desactualizado" in capsys.readouterr().out
    cli = ResumidorFalso()
    _resumir(c, cli, confirmar=True)
    assert cli.llamadas == 1                                      # lo desactualizado se repite


def test_buscar_por_el_resumen_muestra_el_minuto_del_trozo():
    motor = buscador.BuscadorFalso()
    l = leccion()
    motor.subir([{"_id": "sjc-03#r#0", "leccion_id": "sjc-03",
                  "texto": "Curso: C · Lección 3: T\nResumen: claude claude claude projects"},
                 {"_id": "sjc-03#v#4", "leccion_id": "sjc-03", "inicio_s": 125.0, "fin_s": 190.0,
                  "texto": "Curso: C · Lección 3: T\nContexto: claude projects\nlo que se dijo"}])
    hs = buscador.buscar("claude projects", lecciones=["sjc-03"], motor=motor)
    mejor = buscador.mejor_por_leccion(hs)[0]
    assert mejor.es_resumen
    m = ingesta_aula._para_mostrar(mejor, hs)
    assert m.clave == "sjc-03#v#4" and m.cuerpo == "lo que se dijo"


def test_evaluar_cuenta_aciertos_minutos_y_controles(capsys):
    motor = buscador.BuscadorFalso()
    l1, l2 = leccion(), leccion(id="sjc-04", orden=4, titulo="Projects")
    motor.subir([{"_id": "sjc-03#v#0", "leccion_id": "sjc-03", "inicio_s": 60.0, "fin_s": 120.0,
                  "texto": "Curso\nnúmero nuevo para whatsapp"},
                 {"_id": "sjc-04#v#0", "leccion_id": "sjc-04", "inicio_s": 0.0, "fin_s": 60.0,
                  "texto": "Curso\nprecio de builder bot"}])
    preguntas = [{"pregunta": "número nuevo whatsapp", "leccion": "sjc-03", "minuto": "1:30"},
                 {"pregunta": "precio builder bot", "leccion": "sjc-03", "minuto": "5:00"},
                 {"pregunta": "premiere", "leccion": None}]
    assert ingesta_aula.cmd_evaluar([l1, l2], preguntas=preguntas, motor=motor) == 0
    salida = capsys.readouterr().out
    assert "Primer lugar: 1/2" in salida and "minuto a ±1 min: 1/2" in salida
    assert "FALLA" in salida and "CONTROL" in salida


def test_las_preguntas_del_repo_apuntan_a_lecciones_del_catalogo():
    ids = {l.id for l in aula_catalogo.cargar()}
    preguntas = ingesta_aula.leer_preguntas()
    assert any(q["leccion"] is None for q in preguntas)
    assert all(q["leccion"] in ids for q in preguntas if q["leccion"])
    assert all(x in ids for q in preguntas for x in q.get("ruta_esperada") or [])


def test_un_tema_largo_se_quita_con_aviso_y_no_tumba_la_leccion():
    """Pasó con bot-wpp-02 (4-dic-2026): temas escritos como oraciones."""
    datos = {"resumen": "R.", "contextos": ["c"],
             "temas": ["Builder Bot", "x" * 120] + [f"tema {i}" for i in range(12)]}
    r = aula_resumen.validar_respuesta(datos, 1)
    assert r["temas"][0] == "Builder Bot" and len(r["temas"]) == aula_resumen.MAX_TEMAS
    assert any("por largo" in a for a in r["avisos"]) and any("de sobra" in a for a in r["avisos"])
    assert "Sin cifras" in aula_resumen.SISTEMA


def test_evaluar_ensena_lo_que_gano_cuando_falla(capsys):
    motor = buscador.BuscadorFalso()
    motor.subir([{"_id": "sjc-04#v#0", "leccion_id": "sjc-04", "inicio_s": 0.0, "fin_s": 60.0,
                  "texto": "Curso\nla pizzería de la orilla"}])
    l2 = leccion(id="sjc-04", orden=4, titulo="Projects")
    ingesta_aula.cmd_evaluar([leccion(), l2], motor=motor,
                             preguntas=[{"pregunta": "pizzería", "leccion": "sjc-03"}])
    assert "«la pizzería de la orilla…»" in capsys.readouterr().out


# ------------------------------------------------------------------ la ruta en el curso

def hallazgo(clave: str, puntaje: float, inicio=None, fin=None, texto="Curso\nlo que se dijo"):
    return buscador.Hallazgo(clave, clave.split("#")[0], puntaje, inicio, fin, texto)


def lecciones_ruta(familias=None):
    filas = [fila(id="b-02", curso="Bot", orden=2, titulo="Builder Bot"),
             fila(id="b-01", curso="Bot", orden=1, titulo="Conectar WhatsApp"),
             fila(id="b-03", curso="Bot", orden=3, titulo="Prompt"),
             fila(id="b-06", curso="Bot", orden=6, titulo="Pagos"),
             fila(id="a-01", curso="Avatares", orden=1, titulo="Voz"),
             fila(id="f-01", curso="Fundamentos", orden=1, titulo="Prompting básico")]
    datos = catalogo(*filas)
    if familias is not None:
        datos["familias"] = familias
    return aula_catalogo.validar(datos)


FAM = aula_catalogo.Familia
# Como el Aula: Fundamentos arriba; las otras familias sin orden fijo entre ellas.
FAMILIAS = [FAM("Academia", ("Fundamentos",), primero=True),
            FAM("Automatizaciones", ("Bot",)), FAM("Marketing", ("Avatares",))]
TODO_FIJO = [FAM("Todo", ("Fundamentos", "Bot", "Avatares"), primero=True)]


def test_las_familias_son_opcionales_y_se_validan():
    assert len(lecciones_ruta([{"nombre": "Academia", "primero": True, "cursos": ["Fundamentos"]},
                               {"nombre": "Auto", "cursos": ["Bot", "Avatares"]}])) == 6
    with pytest.raises(aula_catalogo.CatalogoInvalido) as e:
        lecciones_ruta([{"nombre": "Auto", "cursos": ["Bot", "Bott"], "primera": True},
                        {"nombre": "Auto", "cursos": ["Bot"], "primero": "sí"},
                        {"nombre": "Vacía", "cursos": []}, {"cursos": ["Avatares"]}])
    errores = "\n".join(e.value.errores)
    assert "«Bott» no es el curso de ninguna lección" in errores
    assert "campo desconocido «primera»" in errores
    assert "la familia está repetida" in errores
    assert "«Bot» ya está en «Auto»" in errores
    assert "«primero» es true o false" in errores
    assert "(Vacía): «cursos» debe ser una lista" in errores
    assert "familias[3]: falta «nombre»" in errores
    with pytest.raises(aula_catalogo.CatalogoInvalido):
        lecciones_ruta("Bot")
    datos = catalogo(fila(id="b-01", curso="Bot", orden=1))
    datos["cursos"] = ["Bot"]          # el campo de antes: que no se ignore en silencio
    with pytest.raises(aula_catalogo.CatalogoInvalido, match="«cursos» ya no se usa"):
        aula_catalogo.validar(datos)


def test_cargar_devuelve_las_familias(tmp_path):
    ruta = tmp_path / "catalogo.json"
    datos = catalogo(fila(id="b-01", curso="Bot", orden=1))
    datos["familias"] = [{"nombre": "Auto", "cursos": [" Bot "]}]
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    lecciones, familias = aula_catalogo.cargar_con_familias(ruta)
    assert [l.id for l in lecciones] == ["b-01"] and familias == [FAM("Auto", ("Bot",))]


def test_la_llave_va_por_bloques_y_sin_familia_al_final_alfabetico():
    ls = lecciones_ruta()
    o = aula_catalogo.orden_de_lecciones(ls)
    assert o.sin_familia == ["Avatares", "Bot", "Fundamentos"] and o.libres == {}
    assert sorted(o.llaves, key=o.llaves.get) == ["a-01", "b-01", "b-02", "b-03", "b-06", "f-01"]
    o = aula_catalogo.orden_de_lecciones(ls, FAMILIAS)
    assert o.sin_familia == []
    assert sorted(o.llaves, key=o.llaves.get) == ["f-01", "b-01", "b-02", "b-03", "b-06", "a-01"]
    assert o.libres["a-01"] == "Marketing" and o.libres["b-01"] == "Automatizaciones"
    assert "f-01" not in o.libres and o.familia_de["Fundamentos"] == "Academia"
    o = aula_catalogo.orden_de_lecciones(ls, FAMILIAS[:1])
    assert o.sin_familia == ["Avatares", "Bot"]
    assert sorted(o.llaves, key=o.llaves.get)[0] == "f-01"


def test_fundamentos_arriba_y_las_otras_familias_por_su_mejor_puntaje():
    o = aula_catalogo.orden_de_lecciones(lecciones_ruta(), FAMILIAS)

    def ruta(*hs):
        return [p.leccion_id for p in buscador.ruta_por_curso(list(hs), o.llaves,
                                                              libres=o.libres, corte=0.3)]
    # Marketing trae lo mejor (0.90): va antes que Automatizaciones; Fundamentos, arriba siempre.
    assert ruta(hallazgo("a-01#v#0", 0.90, 0, 60), hallazgo("b-03#v#1", 0.60, 60, 120),
                hallazgo("b-01#v#2", 0.50, 120, 180), hallazgo("f-01#v#0", 0.40, 0, 60)) \
        == ["f-01", "a-01", "b-01", "b-03"]
    # Si lo mejor es del Bot, se voltea; dentro del curso sigue el orden de las lecciones.
    assert ruta(hallazgo("a-01#v#0", 0.70, 0, 60), hallazgo("b-03#v#1", 0.95, 60, 120),
                hallazgo("b-01#v#2", 0.50, 120, 180)) == ["b-01", "b-03", "a-01"]
    # Sin `libres`, las familias van en el orden en que están escritas.
    assert [p.leccion_id for p in buscador.ruta_por_curso(
        [hallazgo("a-01#v#0", 0.90, 0, 60), hallazgo("b-01#v#2", 0.50, 120, 180)],
        o.llaves, corte=0.3)] == ["b-01", "a-01"]


def test_la_ruta_va_en_el_orden_del_curso_no_del_puntaje():
    llaves = aula_catalogo.orden_de_lecciones(lecciones_ruta(), TODO_FIJO).llaves
    hs = [hallazgo("b-03#v#2", 0.95, 100, 160), hallazgo("a-01#v#0", 0.80, 0, 60),
          hallazgo("b-01#v#4", 0.70, 300, 360), hallazgo("b-02#v#1", 0.40, 60, 120)]
    ruta = buscador.ruta_por_curso(hs, llaves, corte=0.3)
    assert [p.leccion_id for p in ruta] == ["b-01", "b-02", "b-03", "a-01"]
    assert buscador.mejor_por_leccion(hs)[0].leccion_id == "b-03"   # la directa no cambia


def test_el_corte_va_antes_de_reordenar_y_un_control_no_entra():
    llaves = aula_catalogo.orden_de_lecciones(lecciones_ruta(), TODO_FIJO).llaves
    # b-01 va primero en el curso, pero no pasó el corte: no sube a la cabeza de la ruta.
    hs = [hallazgo("b-03#v#2", 0.90, 100, 160), hallazgo("b-01#v#0", 0.10, 0, 60),
          hallazgo("b-01#r#0", 0.20)]
    assert [p.leccion_id for p in buscador.ruta_por_curso(hs, llaves, corte=0.3)] == ["b-03"]
    control = [hallazgo("b-01#v#0", 0.005, 0, 60), hallazgo("a-01#v#3", 0.001, 90, 150)]
    assert buscador.ruta_por_curso(control, llaves, corte=0.3) == []
    # Una lección que ya no está en el catálogo no sale aunque tenga puntaje.
    assert buscador.ruta_por_curso([hallazgo("vieja#v#0", 0.99, 0, 60)], llaves) == []


def test_los_trozos_contiguos_se_funden_en_tramos_en_orden_de_tiempo():
    llaves = aula_catalogo.orden_de_lecciones(lecciones_ruta()).llaves
    hs = [hallazgo("b-02#v#9", 0.50, 900, 960),
          hallazgo("b-02#v#1", 0.60, 60, 125, "Curso\nel mejor del primer tramo"),
          hallazgo("b-02#v#0", 0.40, 0, 65),       # se enciman con el 1
          hallazgo("b-02#v#3", 0.45, 150, 210),    # 25 s después del 1: mismo tramo
          hallazgo("b-02#v#5", 0.35, 300, 360),    # 90 s después: otro tramo
          hallazgo("b-02#v#7", 0.31, 600, 660)]    # cuarto tramo: se queda fuera (tope 3)
    (p,) = buscador.ruta_por_curso(hs, llaves, corte=0.3)
    assert [(t.inicio_s, t.fin_s) for t in p.tramos] == [(0, 210), (300, 360), (900, 960)]
    assert p.tramos[0].puntaje == 0.60 and p.tramos[0].mejor.cuerpo == "el mejor del primer tramo"
    assert p.puntaje == 0.60 and not p.por_resumen


def test_si_entra_por_el_resumen_el_minuto_sale_de_su_mejor_trozo():
    llaves = aula_catalogo.orden_de_lecciones(lecciones_ruta()).llaves
    hs = [hallazgo("b-02#r#0", 0.90), hallazgo("b-02#v#4", 0.20, 240, 300),
          hallazgo("b-02#v#1", 0.10, 60, 120), hallazgo("b-03#r#0", 0.80)]
    b2, b3 = buscador.ruta_por_curso(hs, llaves, corte=0.3)
    assert b2.por_resumen and [t.mejor.clave for t in b2.tramos] == ["b-02#v#4"]
    assert b3.por_resumen and b3.tramos == ()


def test_la_antecesora_es_la_anterior_visible_del_mismo_curso():
    ls = lecciones_ruta()
    llaves = aula_catalogo.orden_de_lecciones(ls).llaves
    assert aula_catalogo.anterior(ls, "b-06", llaves).id == "b-03"    # no hay 4 ni 5
    assert aula_catalogo.anterior(ls, "b-01", llaves) is None
    assert aula_catalogo.anterior(ls, "a-01", llaves) is None         # otro curso no cuenta


def _motor_ruta():
    motor = buscador.BuscadorFalso()
    motor.subir([
        {"_id": "b-03#v#0", "leccion_id": "b-03", "inicio_s": 40.0, "fin_s": 100.0,
         "texto": "Curso\nbot whatsapp prompt pizzeria"},
        {"_id": "b-01#v#2", "leccion_id": "b-01", "inicio_s": 120.0, "fin_s": 180.0,
         "texto": "Curso\nbot whatsapp numero nuevo conectar"},
        {"_id": "b-01#v#3", "leccion_id": "b-01", "inicio_s": 175.0, "fin_s": 240.0,
         "texto": "Curso\nbot whatsapp precio"},
        {"_id": "a-01#v#0", "leccion_id": "a-01", "inicio_s": 0.0, "fin_s": 60.0,
         "texto": "Curso\nclonar voz con ia"}])
    return motor


def test_buscar_muestra_la_directa_y_debajo_la_ruta(capsys):
    ls = lecciones_ruta()
    assert ingesta_aula.cmd_buscar(ls, "bot whatsapp prompt pizzeria", cursos=None, k=20,
                                   rerank=8, motor=_motor_ruta(), corte=0.3,
                                   familias=FAMILIAS) == 0
    salida = capsys.readouterr().out
    directa, ruta = salida.split("Ruta en el curso")
    assert "Lección 3: Prompt — desde el 0:40" in directa
    assert "  Automatizaciones › Bot\n" in ruta
    assert ruta.index("Lección 1: Conectar WhatsApp") < ruta.index("Lección 3: Prompt   ← la mejor")
    assert "2:00–4:00" in ruta                       # los dos trozos de b-01 en un tramo
    assert "Antes de la lección 3 conviene ver: Lección 2 · Builder Bot" in salida
    assert "Avatares" not in salida and "Ojo" not in salida and "Entre familias" not in salida


def test_buscar_sin_nada_arriba_del_corte_no_arma_ruta(capsys):
    ingesta_aula.cmd_buscar(lecciones_ruta(), "bot whatsapp prompt pizzeria", cursos=None, k=20,
                            rerank=8, motor=_motor_ruta(), corte=0.99)
    salida = capsys.readouterr().out
    assert "Ninguna lección pasó el corte de 0.99" in salida and "Ruta en el curso" not in salida


def test_buscar_avisa_si_la_ruta_cruza_cursos_sin_familia(capsys):
    def buscar(familias):
        ingesta_aula.cmd_buscar(lecciones_ruta(), "bot whatsapp voz ia", cursos=None, k=20,
                                rerank=8, motor=_motor_ruta(), corte=0.1, familias=familias)
        return capsys.readouterr().out
    assert "Ojo: el catálogo no dice en qué orden van los cursos" in buscar([])
    salida = buscar([FAM("Automatizaciones", ("Bot",))])
    assert "Ojo: «Avatares» no está en ninguna familia: va al final" in salida
    assert salida.index("  Automatizaciones › Bot\n") < salida.index("  Avatares\n")
    salida = buscar(FAMILIAS)
    assert "Ojo" not in salida and "Entre familias no hay un orden fijo" in salida


def test_evaluar_compara_la_ruta_sin_cambiar_las_cuentas(capsys):
    preguntas = [{"pregunta": "bot whatsapp prompt pizzeria", "leccion": "b-03",
                  "ruta_esperada": ["b-01", "b-03"]},
                 {"pregunta": "bot whatsapp precio", "leccion": "b-01", "ruta_esperada": ["b-01"]},
                 {"pregunta": "premiere", "leccion": None}]
    assert ingesta_aula.cmd_evaluar(lecciones_ruta(), preguntas=preguntas, motor=_motor_ruta(),
                                    corte=0.3, familias=FAMILIAS) == 0
    salida = capsys.readouterr().out
    assert "Primer lugar: 2/2" in salida
    assert "ruta: b-01 → b-03 (igual a la esperada)" in salida
    assert "Ruta igual a la esperada: 1/2" in salida and "(DISTINTA)" in salida
    assert "Controles sin ruta (nada pasó el corte de 0.30): 1/1" in salida


def test_ruta_esperada_mal_escrita_truena(tmp_path):
    ruta = tmp_path / "p.json"
    ruta.write_text(json.dumps({"preguntas": [{"pregunta": "x", "leccion": None,
                                               "ruta_esperada": "b-01"}]}), encoding="utf-8")
    with pytest.raises(SystemExit, match="ruta_esperada"):
        ingesta_aula.leer_preguntas(ruta)


def test_el_indice_de_pinecone_sale_del_entorno(monkeypatch):
    """Dev y prod comparten clave (21 dic 2026): sin PINECONE_INDICE va al de prod; el CDK le pone a
    dev el suyo. Un índice dado a mano gana."""
    from pipeline import buscador_pinecone as bp
    monkeypatch.delenv("PINECONE_INDICE", raising=False)
    assert bp.BuscadorPinecone("x", pc=object()).nombre == "aula-v1"
    monkeypatch.setenv("PINECONE_INDICE", " aula-dev ")
    assert bp.BuscadorPinecone("x", pc=object()).nombre == "aula-dev"
    assert bp.BuscadorPinecone("x", indice="otro", pc=object()).nombre == "otro"


def test_modelo_de_siempre_tiene_precio_en_pricing_json():
    """OpenAI retiró gpt-5-mini el 2026-12-22: el modelo de siempre (resumen, COI y
    pipeline.llm) tiene que tener fila de precio, o nada corre sin preview de costo."""
    import re
    modelos = json.loads((RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))["rag"]["modelos"]
    config = (RAIZ / "pipeline" / "config.py").read_text(encoding="utf-8")
    de_siempre = re.search(r'os\.getenv\("OPENAI_MODEL", "([^"]+)"\)', config).group(1)
    for m in (aula_resumen.MODELO, de_siempre):
        assert m in modelos and {"entrada", "salida"} <= set(modelos[m]), m


def test_crear_indice_nombra_el_indice_del_entorno(monkeypatch, capsys):
    # 22 dic 2026: con PINECONE_INDICE=aula-dev el mensaje decía «aula-v1» (el de prod).
    monkeypatch.setenv("PINECONE_INDICE", "aula-dev")
    assert ingesta_aula.cmd_crear_indice(confirmar=False) == 0
    salida = capsys.readouterr().out
    assert "Índice `aula-dev`" in salida and "aula-v1" not in salida
    monkeypatch.delenv("PINECONE_INDICE")
    assert ingesta_aula.cmd_crear_indice(confirmar=False) == 0
    assert "Índice `aula-v1`" in capsys.readouterr().out
