"""Borrador del catálogo del Aula desde los nombres de los videos (pipeline/aula_borrador.py y
`ingesta_aula.py catalogo-borrador`). Cero red: solo nombres de archivo y carpetas de prueba."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import aula_borrador, aula_catalogo
from tools import ingesta_aula

# Las tres lecciones del piloto, como están en media/library/aula/catalogo.json.
PILOTO = [
    {"id": "bot-wpp-01", "curso": "Bot de WhatsApp", "orden": 1, "titulo": "Formas de conectar",
     "url": "https://www.skool.com/POR-LLENAR-bot-wpp-01",
     "archivo": "Bot WPP/FIA_WPP_1_Formas de conectar.mp4"},
    {"id": "bot-wpp-02", "curso": "Bot de WhatsApp", "orden": 2, "titulo": "Builder Bot",
     "url": "https://www.skool.com/POR-LLENAR-bot-wpp-02",
     "archivo": "Bot WPP/FIA_WPP_2_Builder Bot.mp4"},
    {"id": "bot-wpp-03", "curso": "Bot de WhatsApp", "orden": 3, "titulo": "Builder Bot: página web",
     "url": "https://www.skool.com/POR-LLENAR-bot-wpp-03",
     "archivo": "Bot WPP/FIA_WPP_3_Builder Bot Pagina We.mp4"},
]

# Una carpeta con los casos raros que ya se vieron en la del dueño (handoff §6.1).
CARPETA = {
    "Bot WPP/FIA_WPP_1_Formas de conectar.mp4": 10,
    "Bot WPP/FIA_WPP_2_Builder Bot.mp4": 10,
    "Bot WPP/FIA_WPP_3_Builder Bot Pagina We.mp4": 10,
    "Bot WPP/FIA_WPP_4_Conexion API.mp4": 10,
    "Bot WPP/FIA_WPP_4_Conexion API v2.mp4": 10,         # dos versiones de la 4
    "Bot WPP/FIA_WPP_5_Respuestas automaticas.mp4": 10,
    "IA Video/Veo 3.1.mp4": 10,
    "IA Video/Veo_3.1.mp4": 10,                             # la misma con «_»
    "Automatizaciones/Clase 10 - Make.mp4": 10,
    "Automatizaciones/Clase 11 - Zapier.mp4": 10,
    "Automatizaciones/Clase 12 - n8n.mp4": 10,
    "Automatizaciones/11y12_Zapier y n8n.mp4": 10,         # junta la 11 y la 12
    "Automatizaciones/BORRAR.mp4": 10,
    "Marketing v2.0/FIA_MKT_1_Embudos.mp4": 10,
    "Marketing v2.0/FIA_MKT_2_Anuncios.mp4": 0,             # vacíos
    "Marketing v2.0/FIA_MKT_3_Copys.mp4": 0,
    "Bienvenida 1.mp4": 10,                                  # suelto en la raíz
}


def borrador(carpeta=CARPETA, filas=PILOTO) -> dict:
    return aula_borrador.proponer(list(carpeta.items()), [dict(f) for f in filas])


def revisar_de(b: dict) -> dict[str, dict]:
    return {r["archivo"]: r for r in b["revisar"]}


# ------------------------------------------------------------------ el nombre

@pytest.mark.parametrize("nombre,esperado", [
    ("FIA_WPP_1_Formas de conectar", (1, None, "Formas de conectar")),
    ("FIA_MKT_10_Embudos", (10, None, "Embudos")),
    ("Clase 01 - Claude 101", (1, None, "Claude 101")),
    ("01. Introducción", (1, None, "Introducción")),
    ("Introducción 3", (3, None, "Introducción")),
    ("Módulo 2 Clase 3 - Prompts", (3, None, "Prompts")),      # «clase» manda sobre «módulo»
    ("11y12_Bot avanzado", (11, 12, "Bot avanzado")),
    ("Clase 11 y 12 - Repaso", (11, 12, "Repaso")),
    ("Veo 3.1", (None, None, "Veo 3.1")),                       # decimales: versión, no orden
    ("Veo_3.1", (None, None, "Veo 3.1")),
    ("Nano Banana v2", (None, None, "Nano Banana v2")),
    ("2024-05-01 grabación", (None, None, "2024-05-01 grabación")),
    ("BORRAR", (None, None, "BORRAR")),
    ("FIA_WPP_0_Intro", (None, None, "Intro")),                # el orden empieza en 1
])
def test_lee_orden_y_titulo_del_nombre(nombre, esperado):
    assert aula_borrador.leer_nombre(nombre) == esperado


def test_slug_cabe_en_un_id_del_catalogo():
    assert aula_borrador.slug("Bot WPP") == "bot-wpp"
    assert aula_borrador.slug("Marketing v2.0") == "marketing-v2-0"
    assert aula_borrador.slug("Sácale el Jugo a Claude") == "sacale-el-jugo-a-claude"
    assert aula_borrador.slug("  ") == ""


# ------------------------------------------------------------------ el borrador

def test_las_del_catalogo_van_primero_y_sin_cambios():
    b = borrador()
    assert b["lecciones"][:3] == PILOTO
    assert b["resumen"]["ya_en_catalogo"] == 3
    assert b["resumen"]["videos"] == len(CARPETA)


def test_lo_limpio_entra_con_el_curso_que_ya_corrigio_el_dueno():
    b = borrador()
    nuevas = {f["archivo"]: f for f in b["lecciones"][3:]}
    assert nuevas["Bot WPP/FIA_WPP_5_Respuestas automaticas.mp4"] == {
        "id": "bot-wpp-05", "curso": "Bot de WhatsApp", "orden": 5,
        "titulo": "Respuestas automaticas", "url": "https://www.skool.com/POR-LLENAR-bot-wpp-05",
        "archivo": "Bot WPP/FIA_WPP_5_Respuestas automaticas.mp4"}
    # Sin lección en el catálogo, el curso es la carpeta tal cual.
    assert nuevas["Marketing v2.0/FIA_MKT_1_Embudos.mp4"]["curso"] == "Marketing v2.0"
    assert nuevas["Marketing v2.0/FIA_MKT_1_Embudos.mp4"]["id"] == "marketing-v2-0-01"
    assert nuevas["Automatizaciones/Clase 10 - Make.mp4"]["titulo"] == "Make"
    assert len(nuevas) == b["resumen"]["nuevas"] == 3


def test_lo_dudoso_va_a_revisar_con_su_motivo_y_no_a_lecciones():
    b = borrador()
    r = revisar_de(b)
    en_lecciones = {f["archivo"] for f in b["lecciones"]}
    assert not set(r) & en_lecciones
    assert "mismo número" in " ".join(r["Bot WPP/FIA_WPP_4_Conexion API.mp4"]["motivos"])
    assert "Bot WPP/FIA_WPP_4_Conexion API v2.mp4" in " ".join(
        r["Bot WPP/FIA_WPP_4_Conexion API.mp4"]["motivos"])
    assert "parece otra versión de «IA Video/Veo_3.1.mp4»" in r["IA Video/Veo 3.1.mp4"]["motivos"]
    assert "no trae número" in " ".join(r["IA Video/Veo_3.1.mp4"]["motivos"])
    junta = r["Automatizaciones/11y12_Zapier y n8n.mp4"]["motivos"]
    assert "junta las lecciones 11 a 12 en un solo archivo" in junta
    for suelta in ("Automatizaciones/Clase 11 - Zapier.mp4", "Automatizaciones/Clase 12 - n8n.mp4"):
        assert "11y12_Zapier y n8n.mp4" in " ".join(r[suelta]["motivos"])
    assert "el nombre dice que se borra" in r["Automatizaciones/BORRAR.mp4"]["motivos"]
    assert "está suelto en la raíz" in " ".join(r["Bienvenida 1.mp4"]["motivos"])
    assert r["Bienvenida 1.mp4"]["propuesta"]["curso"] == "POR-LLENAR"
    assert b["resumen"]["por_revisar"] == len(r) == 11


def test_un_vacio_no_trae_propuesta():
    r = revisar_de(borrador())
    for vacio in ("Marketing v2.0/FIA_MKT_2_Anuncios.mp4", "Marketing v2.0/FIA_MKT_3_Copys.mp4"):
        assert r[vacio]["propuesta"] is None
        assert r[vacio]["motivos"] == ["pesa 0 bytes: no tiene video"]


def test_otra_version_de_una_leccion_del_catalogo_va_a_revisar():
    carpeta = dict(CARPETA)
    carpeta["Bot WPP/FIA_WPP_1_Formas de conectar (1).mp4"] = 10
    r = revisar_de(borrador(carpeta))
    motivos = " ".join(r["Bot WPP/FIA_WPP_1_Formas de conectar (1).mp4"]["motivos"])
    assert "«Bot WPP/FIA_WPP_1_Formas de conectar.mp4»" in motivos
    assert r["Bot WPP/FIA_WPP_1_Formas de conectar (1).mp4"]["propuesta"]["id"] == "bot-wpp-01-2"


def test_el_borrador_pasa_el_validador_y_no_repite_ids():
    b = borrador()
    lecciones = aula_catalogo.validar(b)
    ids = [l.id for l in lecciones] + [r["propuesta"]["id"] for r in b["revisar"] if r["propuesta"]]
    assert len(ids) == len(set(ids))
    for i in ids:
        assert aula_catalogo.PATRON_ID.match(i) and len(i) <= aula_catalogo.MAX_ID


def test_cada_propuesta_de_revisar_se_valida_si_ya_trae_orden():
    """Copiar una propuesta a «lecciones» tiene que pasar el validador, salvo el orden que
    falte: ese lo decide el dueño (y el validador lo pide)."""
    for r in borrador()["revisar"]:
        p = r["propuesta"]
        if p is None:
            continue
        if p["orden"] is None:
            with pytest.raises(aula_catalogo.CatalogoInvalido, match="orden"):
                aula_catalogo.validar({"version": 1, "lecciones": [p]})
        else:
            aula_catalogo.validar({"version": 1, "lecciones": [p]})


def test_windows_no_distingue_mayusculas():
    filas = [dict(PILOTO[0], archivo="bot wpp/fia_wpp_1_formas de conectar.mp4")]
    b = borrador({"Bot WPP/FIA_WPP_1_Formas de conectar.mp4": 10}, filas)
    assert b["resumen"]["ya_en_catalogo"] == 1 and not b["revisar"] and len(b["lecciones"]) == 1


def test_modulos_separan_lecciones_con_el_mismo_numero():
    b = borrador({"Curso X/Módulo 2/Clase 3 - Prompts.mp4": 10,
                  "Curso X/Módulo 3/Clase 3 - Agentes.mp4": 10}, [])
    assert not b["revisar"]
    filas = {f["modulo"]: f for f in b["lecciones"]}
    assert filas["Módulo 2"]["id"] == "curso-x-modulo-2-03"
    assert filas["Módulo 3"]["id"] == "curso-x-modulo-3-03"


def test_ids_largos_no_pasan_de_40_y_conservan_el_numero():
    nombre = "Un curso con un nombre larguísimo que no cabe en el id"
    b = borrador({f"{nombre}/Clase 101 - Final.mp4": 10, f"{nombre}/Clase 7 - Otra.mp4": 10}, [])
    ids = [f["id"] for f in b["lecciones"]]
    assert all(len(i) <= aula_catalogo.MAX_ID for i in ids)
    assert any(i.endswith("-101") for i in ids) and any(i.endswith("-07") for i in ids)
    aula_catalogo.validar(b)


def test_avisa_si_el_catalogo_no_esta_en_la_carpeta():
    b = borrador({"Otra carpeta/Clase 1 - Algo.mp4": 10})
    assert b["resumen"]["del_catalogo_sin_archivo"] == [f["archivo"] for f in PILOTO]


# ------------------------------------------------------------------ el comando

@pytest.fixture
def entorno(tmp_path):
    videos = tmp_path / "Mate - FAI"
    for rel, tam in CARPETA.items():
        (videos / rel).parent.mkdir(parents=True, exist_ok=True)
        (videos / rel).write_bytes(b"x" * tam)
    (videos / "Bot WPP" / "._FIA_WPP_5_Respuestas automaticas.mp4").write_bytes(b"x")
    (videos / "Bot WPP" / "notas.txt").write_text("no")
    catalogo = tmp_path / "catalogo.json"
    catalogo.write_text(json.dumps({"version": 1, "lecciones": PILOTO}, ensure_ascii=False),
                        encoding="utf-8")
    return videos, catalogo, tmp_path / "catalogo.borrador.json"


def test_escribe_el_borrador_y_no_toca_el_catalogo(entorno, capsys):
    videos, catalogo, destino = entorno
    antes = catalogo.read_bytes()
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino) == 0
    assert catalogo.read_bytes() == antes
    b = json.loads(destino.read_text(encoding="utf-8"))
    assert b == borrador()                                  # los ._ y los .txt no cuentan
    salida = capsys.readouterr().out
    assert "3 ya están en el catálogo" in salida and "3 lecciones nuevas" in salida
    assert "11 por revisar" in salida and "Automatizaciones/BORRAR.mp4: el nombre dice" in salida
    assert "validar" in salida


def test_las_familias_viajan_al_borrador(entorno):
    videos, catalogo, destino = entorno
    familias = [{"nombre": "Automatizaciones", "cursos": [PILOTO[0]["curso"]]}]
    catalogo.write_text(json.dumps({"version": 1, "familias": familias, "lecciones": PILOTO},
                                   ensure_ascii=False), encoding="utf-8")
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino) == 0
    b = json.loads(destino.read_text(encoding="utf-8"))
    assert list(b)[:3] == ["version", "familias", "lecciones"] and b["familias"] == familias


def test_no_pisa_un_borrador_que_ya_existe(entorno):
    videos, catalogo, destino = entorno
    destino.write_text("lo que ya edité", encoding="utf-8")
    with pytest.raises(SystemExit, match="--reemplazar"):
        ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino)
    assert destino.read_text(encoding="utf-8") == "lo que ya edité"
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino,
                                              reemplazar=True) == 0
    assert json.loads(destino.read_text(encoding="utf-8"))["version"] == 1


def test_nunca_escribe_encima_del_catalogo(entorno):
    videos, catalogo, _ = entorno
    antes = catalogo.read_bytes()
    with pytest.raises(SystemExit, match="encima del catálogo"):
        ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=catalogo,
                                           reemplazar=True)
    assert catalogo.read_bytes() == antes


def test_un_catalogo_invalido_no_genera_borrador(entorno, capsys):
    videos, catalogo, destino = entorno
    catalogo.write_text(json.dumps({"version": 1, "lecciones": [{"id": "x"}]}), encoding="utf-8")
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino) == 2
    assert not destino.exists()
    assert "Arregla el catálogo primero" in capsys.readouterr().out


def test_sin_catalogo_propone_todo(entorno):
    videos, catalogo, destino = entorno
    catalogo.unlink()
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino) == 0
    b = json.loads(destino.read_text(encoding="utf-8"))
    assert b["resumen"]["ya_en_catalogo"] == 0
    primera = next(f for f in b["lecciones"] if f["archivo"] == PILOTO[0]["archivo"])
    assert primera["id"] == "bot-wpp-01" and primera["curso"] == "Bot WPP"


def test_desde_la_linea_de_comandos_y_el_borrador_se_valida(entorno, monkeypatch, capsys):
    videos, catalogo, destino = entorno
    monkeypatch.delenv("AULA_VIDEOS_DIR", raising=False)
    assert ingesta_aula.main(["--catalogo", str(catalogo), "catalogo-borrador",
                              "--videos", str(videos), "--salida", str(destino)]) == 0
    capsys.readouterr()
    assert ingesta_aula.main(["--catalogo", str(destino), "validar"]) == 0
    salida = capsys.readouterr().out
    assert "Catálogo OK: 6 lecciones" in salida and "Liga pendiente" in salida


def test_con_lista_solo_entran_los_videos_de_la_lista(entorno, capsys):
    videos, catalogo, destino = entorno
    lista = entorno[0].parent / "lista.txt"
    lista.write_text("# ===== Bot WPP =====\nBot WPP/FIA_WPP_1_Formas de conectar.mp4\n"
                     "# (carpeta fuera: Automatizaciones) Automatizaciones/Clase 10 - Make.mp4\n"
                     "Veo_3.1.mp4\n", encoding="utf-8")
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino,
                                              lista=lista) == 0
    b = json.loads(destino.read_text(encoding="utf-8"))
    assert b == borrador({"Bot WPP/FIA_WPP_1_Formas de conectar.mp4": 10, "IA Video/Veo_3.1.mp4": 10})
    assert not any(f.get("archivo", "").startswith("Automatizaciones/") for f in b["lecciones"])
    salida = capsys.readouterr().out
    assert "Solo los 2 videos de tu lista" in salida
    assert "2 lección(es) del catálogo no están en tu lista (Bot WPP/FIA_WPP_2_Builder Bot.mp4" in salida
    assert "¿Es la carpeta correcta?" not in salida


def test_con_errores_en_la_lista_no_hay_borrador(entorno, capsys):
    videos, catalogo, destino = entorno
    lista = entorno[0].parent / "lista.txt"
    lista.write_text("Bot WPP/no-existe.mp4\n", encoding="utf-8")
    assert ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino,
                                              lista=lista) == 2
    assert not destino.exists()
    assert "línea 1: no existe" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="subir-loom --crear-lista"):
        ingesta_aula.cmd_catalogo_borrador(videos, catalogo=catalogo, destino=destino,
                                           lista=lista.parent / "otra.txt")
