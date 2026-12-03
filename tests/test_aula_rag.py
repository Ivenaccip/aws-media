"""RAG del Aula: catálogo, transcripción, troceo, buscador y la herramienta de ingesta.

Todo con dobles: ni AssemblyAI ni Pinecone ni ffmpeg. Cero dólares, cero red.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from pipeline import aula_catalogo, aula_trozos, buscador, buscador_pinecone, transcripcion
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
    l = aula_catalogo.Leccion(id="sjc-03", curso="C", orden=1, titulo="x" * 1200, url="u")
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
