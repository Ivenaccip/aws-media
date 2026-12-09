"""El cliente del post en Skool por el MCP de StickyHive (pipeline/aula_stickyhive.py), sin red."""
from __future__ import annotations

import json

import pytest

from pipeline import aula_stickyhive as sh
from test_aula_loom import HttpFalso, resp


def _iniciado(*respuestas):
    http = HttpFalso(resp(200, {"jsonrpc": "2.0", "id": 1, "result": {}}), resp(202, texto=""),
                     *respuestas)
    return sh.Posts(sh.ClienteMCP("clave-x", http=http, dormir=lambda s: None), "esp-1"), http


def _res(id_, datos, *, error=False):
    return resp(200, {"jsonrpc": "2.0", "id": id_, "result": {
        "isError": error, "content": [{"type": "text", "text": json.dumps(datos)}]}})


def test_crear_manda_titulo_cuerpo_y_espacio_con_bearer():
    posts, http = _iniciado(_res(2, {"post": {"uid": "p-1", "status": "draft"}}))
    assert posts.crear("Nueva clase en X: Y\n\nResumen.\n\nhttps://www.loom.com/share/v") == "p-1"
    init, _, llamada = http.pedidas
    assert init.headers["Authorization"] == "Bearer clave-x"
    assert llamada.json["params"] == {"name": "create_scheduled_post", "arguments": {
        "title": "Nueva clase en X: Y", "content": "Resumen.\n\nhttps://www.loom.com/share/v",
        "space_uid": "esp-1"}}


def test_crear_sin_uid_es_error():
    posts, _ = _iniciado(_res(2, {"ok": True}))
    with pytest.raises(sh.ErrorPost, match="uid"):
        posts.crear("Hola")


def test_estado_busca_el_post_y_su_liga_de_skool():
    posts, http = _iniciado(_res(2, {"count": 2, "posts": [
        {"uid": "otro", "status": "pending"},
        {"uid": "p-1", "status": "published",
         "space": {"url": "https://www.skool.com/irremplazables?c=abc"},
         "published_url": "https://www.skool.com/irremplazables/nueva-clase-abc"}]}))
    assert posts.estado("p-1") == ("published",
                                   "https://www.skool.com/irremplazables/nueva-clase-abc")
    assert http.pedidas[-1].json["params"]["arguments"] == {"space_uid": "esp-1", "limit": 100}


def test_la_liga_de_un_espacio_o_de_la_comunidad_no_es_la_del_post():
    posts, _ = _iniciado(_res(2, {"posts": [{"uid": "p-1", "status": "published",
                                             "url": "https://www.skool.com/irremplazables?c=a",
                                             "community": {"url": "https://www.skool.com/irremplazables"}}]}))
    assert posts.estado("p-1") == ("published", None)


def test_estado_de_un_post_que_no_sale_en_la_lista():
    posts, _ = _iniciado(_res(2, {"count": 0, "posts": []}))
    assert posts.estado("p-1") == (None, None)


def test_publicar_y_borrar_usan_su_herramienta():
    posts, http = _iniciado(_res(2, {"ok": True}), _res(3, {"ok": True}))
    posts.publicar("p-1")
    posts.borrar("p-1")
    assert [p.json["params"]["name"] for p in http.pedidas[2:]] == ["publish_post_now",
                                                                     "delete_scheduled_post"]
    assert http.pedidas[-1].json["params"]["arguments"] == {"post_uid": "p-1"}


def test_clave_rechazada_es_sin_acceso_y_no_lleva_la_clave():
    cliente = sh.ClienteMCP("clave-secreta", http=HttpFalso(resp(401, texto="no")))
    with pytest.raises(sh.SinAcceso) as e:
        sh.Posts(cliente, "esp").crear("Hola")
    assert "clave-secreta" not in str(e.value)


def test_error_de_la_herramienta():
    posts, _ = _iniciado(_res(2, {"message": "Cannot delete posts currently being published"},
                              error=True))
    with pytest.raises(sh.ErrorPost, match="delete_scheduled_post"):
        posts.borrar("p-1")


def test_partir_saca_el_titulo_de_la_primera_linea():
    assert sh.partir("Solo título") == ("Solo título", "Solo título")
    assert sh.partir("  T\n\nCuerpo\nmás ") == ("T", "Cuerpo\nmás")
    assert len(sh.partir("x" * 500)[0]) == sh.TITULO_MAX


def test_sin_clave_o_sin_espacio_no_arranca(monkeypatch):
    monkeypatch.delenv("STICKYHIVE_API_KEY", raising=False)
    monkeypatch.setenv("STICKYHIVE_ESPACIO", "esp")
    with pytest.raises(sh.FaltaConfig, match="STICKYHIVE_API_KEY"):
        sh.desde_entorno()
    monkeypatch.setenv("STICKYHIVE_API_KEY", "k")
    monkeypatch.delenv("STICKYHIVE_ESPACIO")
    with pytest.raises(sh.FaltaConfig, match="STICKYHIVE_ESPACIO"):
        sh.desde_entorno()
