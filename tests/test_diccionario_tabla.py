"""El «Diccionario de la IA» sale de la tabla `sistema` (dueño, 27-dic-2026) y, si la tabla está vacía
o no responde, de la copia del repo. La carga es tools/diccionario_a_tabla.py. DynamoDB falso (moto)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import diccionario_a_tabla  # noqa: E402

from server import diccionario  # noqa: E402
from server.diccionario import datos  # noqa: E402

pytest.importorskip("moto")


@pytest.fixture
def d(os_dynamo, monkeypatch):
    """La tabla del OS y la herramienta apuntando a ella (el prefijo de las pruebas)."""
    monkeypatch.setattr(diccionario_a_tabla, "PREFIJOS", {"dev": os_dynamo.prefijo, "prod": os_dynamo.prefijo})
    from pipeline.dynamo import diccionario as tabla
    datos.olvidar()
    yield tabla
    datos.olvidar()


def cargar(*args) -> int:
    datos.olvidar()
    return diccionario_a_tabla.main([*args, "--confirmar"])


def sin_dia() -> tuple:
    familias, palabras = datos.foto().crudo
    return familias, [{k: v for k, v in p.items() if k != "dia"} for p in palabras]


def cambiar(d, id_: str, **campos) -> None:
    """Como si alguien la corrigiera en la tabla."""
    d._tabla().put_item(Item={**d._tabla().get_item(Key={"pk": d.PK, "sk": d.SK_PALABRA + id_})["Item"], **campos})
    datos.olvidar()


def test_la_tabla_cargada_da_lo_mismo_que_el_repo(d, capsys):
    antes = {id_: diccionario.pagina(id_) for id_ in ("token", "zip", "pasarela-de-pagos")}
    assert datos.foto().origen == "copia"                    # vacía: la página ya abre
    assert cargar() == 0 and "creadas 76" in capsys.readouterr().out
    assert datos.foto().origen == "tabla" and sin_dia() == datos.copia()
    # la única diferencia: la fecha en que se escribió, que en la copia no se sabe
    dia = datos.foto().por_id["token"]["dia"]
    assert {id_: diccionario.pagina(id_).replace(f', "dateModified": "{dia}"', "") for id_ in antes} == antes
    assert len(diccionario.foto().palabras) == 76


def test_un_cambio_en_la_tabla_se_ve_en_todos_lados(d):
    cargar()
    cambiar(d, "token", nombre="Token nuevo", significado="Otra cosa.")
    assert "<h1>Token nuevo</h1>" in diccionario.pagina("token") and "Token nuevo" in diccionario.lista()
    assert '"nombre": "Token nuevo"' in diccionario.js()[0]
    assert diccionario.en_textos(["un token"]) == [{"id": "token", "nombre": "Token nuevo", "significado": "Otra cosa."}]


def test_el_sitemap_dice_cuando_cambio_cada_palabra(d):
    assert "<lastmod>" not in diccionario.sitemap()                # la copia no sabe cuándo
    cargar()
    cambiar(d, "token", actualizado="2031-05-02 10:00:00.000000")
    mapa = diccionario.sitemap()
    assert "/temario/token</loc><lastmod>2031-05-02</lastmod>" in mapa and mapa.count("<lastmod>") == 78
    assert "/temario</loc><lastmod>2031-05-02</lastmod>" in mapa      # la portada, la más nueva
    assert '"dateModified": "2031-05-02"' in diccionario.pagina("token")
    cambiar(d, "token", actualizado="ayer")
    assert "/temario/token</loc></url>" in diccionario.sitemap()


def test_los_asistentes_leen_lo_que_dice_la_tabla(d):
    cargar()
    cambiar(d, "token", nombre="Token nuevo", significado="Otra cosa.")
    renglon = "- [Token nuevo](https://irremplazables.xyz/temario/token.md): Otra cosa."
    assert renglon in diccionario.llms() and "## Token nuevo\n\n> Otra cosa." in diccionario.llms_completo()
    assert diccionario.texto("token").startswith("# Token nuevo\n\n> Otra cosa.") and renglon in diccionario.texto("llm") + diccionario.texto("contexto")


def test_una_palabra_nueva_en_medio_tiene_pagina_y_sale_en_el_sitemap(d):
    cargar()
    nueva = {**datos.copia()[1][0], "id": "embedding", "nombre": "Embedding", "formas": ["embeddings?"], "sin_enlazar": []}
    assert d.guardar(nueva, orden=15)
    datos.olvidar()
    assert [p["id"] for p in datos.foto().palabras][:3] == ["inteligencia-artificial", "embedding", "ia-generativa"]
    assert "<h1>Embedding</h1>" in diccionario.pagina("embedding") and "/temario/embedding</loc>" in diccionario.sitemap()
    assert 'href="/temario/embedding"' in diccionario.enlazar("Los embeddings", "token")
    assert "77 palabras" in diccionario.lista()


def test_se_guarda_un_rato_y_no_pregunta_cada_vez(d, monkeypatch):
    cargar()
    lecturas = []
    leer = d.leer
    monkeypatch.setattr(d, "leer", lambda: lecturas.append(1) or leer())
    primera = datos.foto()
    diccionario.pagina("token"), diccionario.lista(), diccionario.sitemap()
    assert len(lecturas) == 1
    monkeypatch.setattr(datos, "_CADA_S", -1.0)                # ya venció, y nada cambió
    assert datos.foto() is primera and len(lecturas) == 2      # las páginas armadas se quedan


def test_si_la_tabla_falla_se_queda_lo_ultimo_o_la_copia(d, monkeypatch, caplog):
    cargar()
    cambiar(d, "token", nombre="Token nuevo")
    assert "Token nuevo" in diccionario.pagina("token")

    def caida():
        raise RuntimeError("sin tabla")
    monkeypatch.setattr(d, "leer", caida)
    monkeypatch.setattr(datos, "_CADA_S", -1.0)
    assert "Token nuevo" in diccionario.pagina("token") and "no se pudo leer la tabla" in caplog.text
    datos.olvidar()                                            # una Lambda nueva, sin nada guardado
    assert "<h1>Token</h1>" in diccionario.pagina("token") and datos.foto().origen == "copia"


@pytest.mark.parametrize("malo", [
    {"clase": {"nombre": "x", "minuto": "1:00", "url": "javascript:alert(1)"}}, {"clase": {"nombre": "x"}},
    {"formas": ["(a+)+$"]}, {"formas": "token"}, {"familia": 9}, {"significado": " "}, {"explicacion": None}])
def test_una_palabra_mal_escrita_se_salta_y_las_demas_siguen(d, caplog, malo):
    cargar()
    cambiar(d, "token", **malo)
    assert diccionario.pagina("token") is None and len(datos.foto().palabras) == 75
    assert "se salta una palabra" in caplog.text
    # nadie enlaza a la que falta
    assert all('href="/temario/token"' not in diccionario.pagina(p["id"]) for p in datos.foto().palabras)


def test_lo_que_escriba_alguien_en_la_tabla_sale_escapado(d):
    cargar()
    cambiar(d, "token", nombre="<img src=x>", explicacion="## <b>\n- [[token|<i>]] y [[nada|algo]]\n</script>")
    html = diccionario.pagina("token")
    assert "<img src=x>" not in html and "<b>\n" not in html and html.count("</script>") == 1
    assert "&lt;i&gt; y algo" in html


def test_volver_a_cargar_no_pisa_lo_que_se_corrigio_en_la_tabla(d, capsys):
    cargar()
    cambiar(d, "token", nombre="Corregido")
    capsys.readouterr()
    assert cargar() == 0
    salida = capsys.readouterr().out
    assert "no se tocan (1): token" in salida and "creadas 0 · reescritas 0" in salida
    assert datos.foto().por_id["token"]["nombre"] == "Corregido"
    assert cargar("--pisar", "token") == 0 and sin_dia() == datos.copia()
    assert cargar("--pisar", "no-existe") == 2


def test_el_ensayo_no_escribe_y_prod_pide_teclear_prod(d, monkeypatch, capsys):
    assert diccionario_a_tabla.main([]) == 0 and d.leer() is None and "ENSAYO" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda _: "si")
    assert cargar("--entorno", "prod") == 1 and d.leer() is None
    monkeypatch.setattr("builtins.input", lambda _: "PROD")
    assert cargar("--entorno", "prod") == 0 and len(d.leer()[1]) == 76


def test_a_medio_cargar_se_usa_la_copia(d):
    d.guardar(datos.copia()[1][0], orden=10)                   # se cortó antes de los grupos
    assert datos.foto().origen == "copia" and len(datos.foto().palabras) == 76
    assert cargar() == 0 and datos.foto().origen == "tabla"


def test_el_mapa_pide_las_palabras_y_dice_de_donde_salieron(d):
    from server.app import app
    cliente = TestClient(app)
    r = cliente.get("/glosario-datos.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.headers["x-diccionario"] == "copia" and r.headers["cache-control"] == "no-cache"
    assert "explicacion" not in r.text and "formas" not in r.text       # solo lo que usa el mapa
    assert cliente.get("/glosario-datos.js", headers={"if-none-match": r.headers["etag"]}).status_code == 304
    cargar()
    assert cliente.get("/glosario-datos.js").headers["x-diccionario"] == "tabla"


def test_la_herramienta_escribe_en_las_tablas_del_os():
    assert diccionario_a_tabla.PREFIJOS == {"dev": "aws-media-os-dev", "prod": "aws-media-os"}
