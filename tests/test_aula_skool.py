"""G4: la lección en el Aula de Skool por el MCP de StickyHive (pipeline/aula_skool.py), sin red."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import aula_skool as sk
from pipeline import aula_stickyhive as sh
from test_aula_loom import HttpFalso, resp

RAIZ = Path(__file__).resolve().parent.parent


def _aula(*respuestas):
    http = HttpFalso(resp(200, {"jsonrpc": "2.0", "id": 1, "result": {}}), resp(202, texto=""),
                     *respuestas)
    dormidas: list[float] = []
    aula = sk.Aula(sh.ClienteMCP("clave-x", http=http, dormir=lambda s: None),
                   dormir=dormidas.append)
    return aula, http, dormidas


def _res(id_, datos, *, error=False):
    return resp(200, {"jsonrpc": "2.0", "id": id_, "result": {
        "isError": error, "content": [{"type": "text", "text": json.dumps(datos)}]}})


def _llamadas(http):
    return [(p.json["params"]["name"], p.json["params"]["arguments"]) for p in http.pedidas[2:]]


# ---------------------------------------------------------------------------
# el mapa

def test_el_mapa_tiene_curso_y_seccion_para_cada_curso_del_os():
    datos = sk.mapa()
    assert datos["comunidad"] == "https://www.skool.com/irremplazables"
    for curso, d in datos["cursos"].items():
        assert d["curso_id"] and d["curso_nombre"], curso
        assert d.get("seccion") is None or d["seccion"]["id"], curso
        for o in d.get("opciones") or []:
            assert o["id"] and o["titulo"], curso


def test_el_mapa_va_en_la_imagen_del_worker():
    assert "!media/library/aula/skool.json" in (RAIZ / ".dockerignore").read_text(encoding="utf-8")


def test_destino_fijo_con_seccion_y_en_la_raiz():
    d = sk.destino("Flash Básico")
    assert (d["curso_id"], d["padre"]) == ("04dbf9e6a11a428582da2a6a10602122",
                                           "ec1e88b71bcd4f32a9fad604faeff773")
    b = sk.destino("Blotato")
    assert b["padre"] == b["curso_id"] and b["seccion"] is None
    assert sk.destino("Blotato", "cualquier-cosa") == b, "un curso sin opciones ignora la carpeta"
    with pytest.raises(sk.SinCurso):
        sk.destino("No existe")


def test_vende_24_7_va_a_la_carpeta_elegida_o_a_la_raiz():
    raiz = sk.destino("Vende 24/7 en WhatsApp")
    assert raiz["padre"] == raiz["curso_id"] == "e4cddd9a105b4178846a6085d7c4ad74"
    chicas = sk.destino("Vende 24/7 en WhatsApp", "e3d3bd748b0c4886a6c3ab59da74237e")
    assert chicas["padre"] == chicas["seccion"] == "e3d3bd748b0c4886a6c3ab59da74237e"
    assert chicas["seccion_titulo"] == "Ventas WA - empresas chicas"


def test_validar_seccion():
    assert sk.validar_seccion("Vende 24/7 en WhatsApp", None) is None
    assert sk.validar_seccion("Prompting", None) is None
    ok = "1df7b83907c44e01861959133e5e4067"
    assert sk.validar_seccion("Vende 24/7 en WhatsApp", ok) == ok
    for curso, malo in (("Vende 24/7 en WhatsApp", "x"), ("Prompting", ok), (None, ok),
                        ("Vende 24/7 en WhatsApp", 3), ("Vende 24/7 en WhatsApp", "")):
        with pytest.raises(sk.SeccionInvalida):
            sk.validar_seccion(curso, malo)


def test_url_titulo_y_contenido():
    assert sk.url("9f81bd1b", "abc") == "https://www.skool.com/irremplazables/classroom/9f81bd1b?md=abc"
    assert sk.titulo("  Cómo   darle contexto ") == "Cómo darle contexto"
    largo = sk.titulo("x" * 80)
    assert len(largo) == sk.TITULO_MAX and largo.endswith("…")
    assert sk.contenido(None) is None and sk.contenido({"resumen": "", "temas": []}) is None
    texto = sk.contenido({"resumen": "Uno.\n\nDos.", "temas": ["contexto", "prompts"]})
    assert texto.startswith("[v2]")
    nodos = json.loads(texto[4:])
    assert [n["type"] for n in nodos] == ["paragraph"] * 3
    assert nodos[2]["content"][1]["text"] == "contexto, prompts"


# ---------------------------------------------------------------------------
# el cliente

def test_crear_va_en_borrador_y_devuelve_la_pagina():
    aula, http, _ = _aula(_res(2, {"page": {"id": "pag-1", "title": "T"}}))
    assert aula.crear("curso-1", "sec-1", "T") == "pag-1"
    assert _llamadas(http) == [("create_course_page", {
        "course_id": "curso-1", "parent_id": "sec-1", "title": "T", "state": 1})]


@pytest.mark.parametrize("datos", [{"page_id": "pag-1"}, {"module_id": "pag-1"},
                                   {"result": {"id": "pag-1"}}, {"id": "pag-1"}])
def test_crear_reconoce_el_id_en_varias_formas(datos):
    aula, _, _ = _aula(_res(2, datos))
    assert aula.crear("c", "c", "T") == "pag-1"


def test_crear_sin_id_es_error():
    aula, _, _ = _aula(_res(2, {"ok": True}))
    with pytest.raises(sh.ErrorPost, match="id"):
        aula.crear("c", "c", "T")


def test_una_escritura_en_cola_se_termina_preguntando_por_el_job():
    aula, http, dormidas = _aula(_res(2, {"job_id": "j-1", "status": "queued"}),
                                 _res(3, {"job_id": "j-1", "status": "working"}),
                                 _res(4, {"job_id": "j-1", "status": "completed",
                                          "result": {"page": {"id": "pag-9"}}}))
    assert aula.crear("c", "c", "T") == "pag-9"
    assert [n for n, _ in _llamadas(http)] == ["create_course_page", "get_job", "get_job"]
    assert _llamadas(http)[1][1] == {"job_id": "j-1"}
    assert dormidas, "espera entre preguntas"


def test_un_job_que_sigue_en_cola_es_pendiente_con_su_id():
    respuestas = [_res(2, {"job_id": "j-1", "status": "queued"})]
    respuestas += [_res(3 + i, {"job_id": "j-1", "status": "working"})
                   for i in range(sk.CONSULTAS_JOB)]
    aula, _, _ = _aula(*respuestas)
    with pytest.raises(sk.Pendiente) as e:
        aula.publicar("pag-1")
    assert e.value.job_id == "j-1"


def test_un_job_fallido_es_error():
    aula, _, _ = _aula(_res(2, {"job_id": "j-1", "status": "queued"}),
                       _res(3, {"job_id": "j-1", "status": "failed", "error": "x"}))
    with pytest.raises(sh.ErrorPost, match="failed"):
        aula.despublicar("pag-1")


def test_actualizar_pone_video_duracion_y_contenido():
    aula, http, _ = _aula(_res(2, {"ok": True}))
    aula.actualizar("pag-1", titulo_="T", texto="[v2][]", video="https://www.loom.com/share/v1",
                    video_ms=600000)
    assert _llamadas(http) == [("update_course_page", {
        "page_id": "pag-1", "title": "T", "content": "[v2][]",
        "video_link": "https://www.loom.com/share/v1", "video_len_ms": 600000})]


def test_publicar_y_despublicar_usan_su_herramienta():
    aula, http, _ = _aula(_res(2, {"ok": True}), _res(3, {"ok": True}))
    aula.publicar("pag-1")
    aula.despublicar("pag-1")
    assert _llamadas(http) == [("publish_course_item", {"item_id": "pag-1"}),
                               ("unpublish_course_item", {"item_id": "pag-1"})]


def test_nunca_borra_una_leccion():
    import inspect
    assert "delete_course_item" not in inspect.getsource(sk)


def test_desde_entorno_pide_la_clave(monkeypatch):
    monkeypatch.delenv("STICKYHIVE_API_KEY", raising=False)
    with pytest.raises(sh.FaltaConfig):
        sk.desde_entorno()
    monkeypatch.setenv("STICKYHIVE_API_KEY", "clave-x")
    monkeypatch.delenv("STICKYHIVE_ESPACIO", raising=False)
    assert isinstance(sk.desde_entorno(), sk.Aula), "el Aula no necesita el espacio de los posts"


def test_de_url_lee_la_pagina_de_una_liga_de_leccion():
    md = "57cc147141b84110904a3419e83541b2"
    r = sk.de_url(f"https://www.skool.com/irremplazables/classroom/d0806466?md={md}")
    assert r == {"curso_nombre": "d0806466", "pagina": md, "curso_id": "c7a488310d254151a4b4b97a9067b85c",
                 "url": f"https://www.skool.com/irremplazables/classroom/d0806466?md={md}"}
    con_utm = sk.de_url(f"https://www.skool.com/irremplazables/classroom/d0806466?md={md}&utm=x")
    assert con_utm["url"] == r["url"], "sin lo que venga detrás"
    for no in ("https://www.skool.com/POR-LLENAR-blotato-01", "https://www.loom.com/share/x", None,
               f"https://www.skool.com/otra/classroom/d0806466?md={md}",
               "https://www.skool.com/irremplazables/classroom/d0806466",
               f"https://www.skool.com/irremplazables/classroom/d0806466?md={md}x"):
        assert sk.de_url(no) is None, no
