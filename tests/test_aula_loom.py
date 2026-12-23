"""Subida de las clases a Loom (pipeline/aula_loom.py + `ingesta_aula.py subir-loom`).

Nada de red: el http, Loom y ffprobe son falsos. Los datos de ejemplo salen de la
prueba real del 2026-12-07 (recorte de 20 s de bot-wpp-01), con las credenciales
cambiadas por inventadas.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pipeline import aula_catalogo, aula_loom
from tools import ingesta_aula

PUT_URL = ("https://loom-media-production.s3.us-west-2.amazonaws.com/uploads/57208981/"
           "2026-12-07T23:51:41.386Z/4e80ebebebd94e26926d50785a2885df.mov")
AHORA = datetime(2026, 12, 7, 23, 54, 50, tzinfo=timezone.utc)
WORKSPACE = "ari:cloud:loom:sitio-uuid:workspace/activacion-uuid"


def receta(**cambios) -> dict:
    base = {"uploadMethod": "s3", "fileName": "bot-wpp-01.mov", "contentType": "video/quicktime",
            "putUrl": PUT_URL, "putMethod": "PUT", "putHeaders": {"Content-Type": "video/quicktime"},
            "expectedStatusCode": 200,
            "awsSigV4": {"service": "s3", "region": "us-west-2", "accessKeyId": "AKIDINVENTADA",
                         "secretAccessKey": "secreto-inventado", "sessionToken": "token-inventado"},
            "completionPayload": {"workspaceArn": WORKSPACE,
                                  "keyPath": "2026-12-07T23:51:41.386Z/4e80eb.mov",
                                  "fileName": "bot-wpp-01.mov"}}
    base.update(cambios)
    return base


def ffprobe(**cambios) -> dict:
    """Lo que dio ffprobe con el video real: QuickTime con extensión .mp4."""
    datos = {"format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "547.781950",
                        "size": "432003978", "tags": {"major_brand": "qt  "}},
             "streams": [{"codec_type": "video", "width": 1920, "height": 1080,
                          "r_frame_rate": "30/1", "avg_frame_rate": "30/1"},
                         {"codec_type": "audio"}]}
    for k, v in cambios.items():
        datos["format"][k] = v
    return datos


# ------------------------------------------------------------------ el archivo

def test_quicktime_con_extension_mp4_se_declara_como_lo_que_es(tmp_path):
    f = aula_loom.ficha_de_ffprobe(ffprobe(), tmp_path / "FIA_WPP_1.mp4")
    assert (f.tipo, f.extension) == ("video/quicktime", ".mov")
    assert (f.bytes, f.ancho, f.alto, f.fps) == (432003978, 1920, 1080, 30.0)
    assert aula_loom.problemas(f) == []


def test_mp4_de_verdad_se_queda_mp4(tmp_path):
    f = aula_loom.ficha_de_ffprobe(ffprobe(tags={"major_brand": "isom"}), tmp_path / "x.mp4")
    assert (f.tipo, f.extension) == ("video/mp4", ".mp4")


def test_lo_que_loom_rechaza(tmp_path):
    base = aula_loom.ficha_de_ffprobe(ffprobe(), tmp_path / "x.mp4")
    malos = aula_loom.problemas(aula_loom.Ficha(
        bytes=5 * 1000 ** 3, duracion_s=13 * 3600, ancho=7680, alto=4320, fps=120,
        tipo=None, extension=".flv"))
    texto = " | ".join(malos)
    for pista in ("formato", "4 GB", "12 h", "60", "4096"):
        assert pista in texto
    vertical = aula_loom.Ficha(**{**base.__dict__, "ancho": 2160, "alto": 3840})
    assert aula_loom.problemas(vertical) == []


# ------------------------------------------------------------------ firma

def test_la_firma_codifica_los_dos_puntos_y_coincide_con_botocore():
    pytest.importorskip("botocore")
    from botocore.auth import S3SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials

    sha = "abfa86d53b79041b9c3d635a2ff54629d54682fc900871488aae767aca7e7c3a"
    url, cab = aula_loom.firmar_put(PUT_URL, {"Content-Type": "video/quicktime"},
                                    sha256_cuerpo=sha, region="us-west-2", llave="AKID",
                                    secreto="SECRETO", token="TOKEN", ahora=AHORA)
    assert "23%3A51%3A41.386Z" in url and "23:51" not in url
    assert ("SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date;"
            "x-amz-security-token") in cab["Authorization"]
    req = AWSRequest(method="PUT", url=url,
                     headers={k: v for k, v in cab.items() if k != "Authorization"})
    req.context["timestamp"] = "20261207T235450Z"
    auth = S3SigV4Auth(Credentials("AKID", "SECRETO", "TOKEN"), "s3", "us-west-2")
    firma = auth.signature(auth.string_to_sign(req, auth.canonical_request(req)), req)
    assert cab["Authorization"].endswith(f"Signature={firma}")


def test_una_liga_ya_codificada_no_se_codifica_dos_veces():
    assert aula_loom.ruta_canonica("/u/2026-12-07T23%3A51%3A41Z/a b.mov") == \
        "/u/2026-12-07T23%3A51%3A41Z/a%20b.mov"


class HttpFalso:
    def __init__(self, *respuestas):
        self.respuestas, self.pedidas = list(respuestas), []

    def request(self, metodo, url, **kw):
        cuerpo = kw.get("data")
        if cuerpo is not None and hasattr(cuerpo, "read"):
            kw = {**kw, "leido": b"".join(iter(lambda: cuerpo.read(4096), b"")),
                  "largo": len(cuerpo)}
        self.pedidas.append(SimpleNamespace(metodo=metodo, url=url, **kw))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def resp(status=200, cuerpo=None, *, tipo="application/json", cabeceras=None, texto=None):
    texto = texto if texto is not None else (json.dumps(cuerpo) if cuerpo is not None else "")
    return SimpleNamespace(status_code=status, text=texto,
                           headers={"Content-Type": tipo, **(cabeceras or {})},
                           json=lambda: json.loads(texto))


def test_transferir_manda_un_solo_put_firmado(tmp_path):
    video = tmp_path / "clase.mp4"
    video.write_bytes(b"v" * 10_000)
    http = HttpFalso(resp(200))
    avisos = []
    aula_loom.transferir(video, receta(), http=http, avisar=avisos.append, ahora=AHORA)
    (put,) = http.pedidas
    assert put.metodo == "PUT" and "%3A" in put.url
    assert put.leido == b"v" * 10_000 and put.largo == 10_000
    assert put.headers["Content-Type"] == "video/quicktime"
    assert put.headers["X-Amz-Security-Token"] == "token-inventado"
    assert put.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIDINVENTADA/")
    assert avisos == [0.25, 0.5, 0.75]


def test_transferir_truena_si_s3_no_acepta(tmp_path):
    video = tmp_path / "clase.mp4"
    video.write_bytes(b"v")
    with pytest.raises(aula_loom.ErrorLoom, match="403"):
        aula_loom.transferir(video, receta(), http=HttpFalso(resp(403, texto="SignatureDoesNotMatch")))


def test_transferir_no_adivina_una_receta_que_no_conoce(tmp_path):
    video = tmp_path / "clase.mp4"
    video.write_bytes(b"v")
    with pytest.raises(aula_loom.ErrorLoom, match="no conozco"):
        aula_loom.transferir(video, receta(uploadMethod="multipart"), http=HttpFalso())


# ------------------------------------------------------------------ MCP

def _sse(id_, resultado) -> str:
    return (f"event: message\ndata: {json.dumps({'jsonrpc': '2.0', 'id': id_, 'result': resultado})}"
            "\n\n")


def test_mcp_inicia_y_llama_la_envoltura_con_el_sitio():
    publicado = {"data": {"ari": "ari:cloud:loom:s:video/x", "url": "https://www.loom.com/share/x"}}
    http = HttpFalso(
        resp(200, {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-03-26"}},
             cabeceras={"Mcp-Session-Id": "sesion-1"}),
        resp(202, texto=""),
        resp(200, tipo="text/event-stream",
             texto=_sse(2, {"content": [{"type": "text", "text": json.dumps(publicado)}]})))
    loom = aula_loom.Loom(aula_loom.ClienteMCP("yo@x.com", "tkn", http=http), "sitio.atlassian.net")
    datos = loom.publicar(receta(), "ari:cloud:loom:s:folder/activation/a/f")
    assert datos["url"] == "https://www.loom.com/share/x"
    init, aviso, llamada = http.pedidas
    assert init.json["method"] == "initialize"
    assert init.headers["Authorization"].startswith("Basic ")
    assert aviso.json == {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert llamada.headers["Mcp-Session-Id"] == "sesion-1"
    assert llamada.headers["MCP-Protocol-Version"] == "2025-03-26"
    assert llamada.json["params"] == {"name": "executeWrite", "arguments": {
        "name": "publishLoomObject", "cloudId": "sitio.atlassian.net",
        "inputs": {"keyPath": "2026-12-07T23:51:41.386Z/4e80eb.mov", "fileName": "bot-wpp-01.mov",
                   "folderId": "ari:cloud:loom:s:folder/activation/a/f"}}}


def _cliente_iniciado(*respuestas):
    http = HttpFalso(resp(200, {"jsonrpc": "2.0", "id": 1, "result": {}}), resp(202, texto=""),
                     *respuestas)
    return aula_loom.ClienteMCP("yo@x.com", "tkn", http=http, dormir=lambda s: None), http


def test_mover_a_una_carpeta_usa_move_loom_object_to_folder():
    cliente, http = _cliente_iniciado(resp(200, {"jsonrpc": "2.0", "id": 2, "result": {
        "content": [{"type": "text", "text": "{}"}]}}))
    aula_loom.Loom(cliente, "s").mover("ari:video", "ari:folder")
    assert http.pedidas[-1].json["params"] == {"name": "executeWrite", "arguments": {
        "name": "moveLoomObjectToFolder", "cloudId": "s",
        "inputs": {"identifier": "ari:video", "folderId": "ari:folder"}}}


def test_mcp_token_rechazado_es_sin_acceso():
    cliente = aula_loom.ClienteMCP("yo@x.com", "malo", http=HttpFalso(resp(401, texto="no")))
    with pytest.raises(aula_loom.SinAcceso, match="activado"):
        cliente.iniciar()


def test_mcp_error_de_la_herramienta_se_explica():
    cliente, _ = _cliente_iniciado(resp(200, {"jsonrpc": "2.0", "id": 2, "result": {
        "isError": True, "content": [{"type": "text", "text": "visibility: expected OWNER"}]}}))
    with pytest.raises(aula_loom.ErrorLoom, match="updateLoomObjectVisibility: visibility"):
        aula_loom.Loom(cliente, "s").visibilidad("ari", "OWNER")


def test_token_sin_permisos_de_loom_detiene_todo():
    # Lo que contestó Atlassian el 8-dic a un token sin los scopes de Loom (HTTP 200, isError).
    texto = json.dumps({"error": True, "statusCode": 401, "message": (
        'Unable to resolve user scopes from the user-context token for "createLoomObjectUpload". '
        "The session token is missing the scope claim required to authorize this operation.")})
    cliente, _ = _cliente_iniciado(resp(200, {"jsonrpc": "2.0", "id": 2, "result": {
        "isError": True, "content": [{"type": "text", "text": texto}]}}))
    with pytest.raises(aula_loom.SinAcceso, match="write:loom:agent-interface"):
        aula_loom.Loom(cliente, "s").receta("a.mov", "video/quicktime", 10)


def test_mcp_reintenta_lo_pasajero():
    cliente, http = _cliente_iniciado(
        resp(503, texto="ocupado"),
        resp(200, {"jsonrpc": "2.0", "id": 2, "result": {"structuredContent": {"data": {"ok": 1}}}}))
    assert aula_loom.Loom(cliente, "s").titular("ari", "t") == {"ok": 1}
    assert len(http.pedidas) == 4


@pytest.mark.parametrize("datos, esperado", [
    ({"folder": {"ari": "ari:cloud:loom:s:folder/activation/a/f1"}},
     "ari:cloud:loom:s:folder/activation/a/f1"),
    ({"folderId": "f2"}, "ari:cloud:loom:sitio-uuid:folder/activation/activacion-uuid/f2"),
    ({"nada": 1}, None),
])
def test_ari_de_la_carpeta(datos, esperado):
    assert aula_loom.ari_carpeta(datos, WORKSPACE) == esperado


# ------------------------------------------------------------------ el comando

def lecciones(*ids):
    filas = [{"id": i, "curso": "Bot de WhatsApp", "orden": n, "titulo": f"Clase {n}",
              "url": f"https://www.skool.com/x/{i}", "archivo": f"Bot WPP/{i}.mp4"}
             for n, i in enumerate(ids, 1)]
    return aula_catalogo.validar({"version": 1, "lecciones": filas})


def carpeta_videos(tmp_path, *ids, tam=1000):
    base = tmp_path / "videos"
    (base / "Bot WPP").mkdir(parents=True)
    for i in ids:
        (base / "Bot WPP" / f"{i}.mp4").write_bytes(b"v" * tam)
    return base


class LoomFalso:
    def __init__(self, *, fallar=None, carpeta_falla=False):
        self.llamadas, self.fallar, self.carpeta_falla = [], dict(fallar or {}), carpeta_falla
        self.mcp = SimpleNamespace(iniciar=lambda: self.llamadas.append(("iniciar",)))

    def _anotar(self, *llamada):
        self.llamadas.append(llamada)
        if self.fallar.get(llamada[0]):
            self.fallar[llamada[0]] -= 1
            raise aula_loom.ErrorLoom(f"{llamada[0]} falló")

    def receta(self, nombre, tipo, tam):
        self._anotar("receta", nombre, tipo, tam)
        return receta(fileName=nombre)

    def crear_carpeta(self, nombre, workspace):
        self._anotar("carpeta", nombre, workspace)
        if self.carpeta_falla:
            raise aula_loom.ErrorLoom("sin permiso de carpetas")
        return "ari:cloud:loom:s:folder/activation/a/curso"

    def publicar(self, rec, carpeta):
        self._anotar("publicar", rec["fileName"], carpeta)
        return {"ari": f"ari:{rec['fileName']}", "url": f"https://www.loom.com/share/{rec['fileName']}"}

    def visibilidad(self, ari, valor):
        self._anotar("visibilidad", ari, valor)

    def titular(self, ari, titulo):
        self._anotar("titular", ari, titulo)


def ficha_falsa(ruta):
    return aula_loom.ficha_de_ffprobe(ffprobe(size=str(ruta.stat().st_size)), ruta)


def correr(tmp_path, lecs, loom, *, confirmar=True, visibilidad="OWNER", ids=None, leer=ficha_falsa,
           errores=None):
    ids = ids or [l.id for l in lecs]
    videos = tmp_path / "videos"
    if not videos.exists():
        carpeta_videos(tmp_path, *ids)
    return ingesta_aula.cmd_subir_loom(
        [aula_loom.pieza_de_leccion(l) for l in lecs], videos=videos, confirmar=confirmar,
        visibilidad=visibilidad, errores_lista=errores, loom=loom,
        ruta_estado=tmp_path / "loom.json", leer_ficha=leer,
        transferir=lambda ruta, rec, avisar: 1.0)


def test_el_ensayo_no_abre_videos_ni_llama_a_loom(tmp_path, capsys):
    def no_abras(ruta):
        raise AssertionError("el ensayo no debe abrir videos")
    loom = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01"), loom, confirmar=False, leer=no_abras) == 0
    assert loom.llamadas == [] and not (tmp_path / "loom.json").exists()
    salida = capsys.readouterr().out
    assert "por subir" in salida and "Bot de WhatsApp · 1. Clase 1" in salida
    assert "Rovo" in salida and "Ensayo" in salida


def test_sube_publica_en_su_carpeta_fija_visibilidad_y_titulo(tmp_path):
    loom = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), loom) == 0
    nombres = [c[0] for c in loom.llamadas]
    assert nombres == ["iniciar", "receta", "carpeta", "publicar", "visibilidad", "titular",
                       "receta", "publicar", "visibilidad", "titular"]
    assert loom.llamadas[1][1:3] == ("bot-wpp-01.mov", "video/quicktime")
    assert loom.llamadas[2] == ("carpeta", "Bot de WhatsApp", WORKSPACE)
    assert loom.llamadas[3][2] == "ari:cloud:loom:s:folder/activation/a/curso"
    assert loom.llamadas[4][2] == "OWNER"
    estado = json.loads((tmp_path / "loom.json").read_text(encoding="utf-8"))
    reg = estado["videos"]["Bot WPP/bot-wpp-01.mp4"]
    assert reg["url"] == "https://www.loom.com/share/bot-wpp-01.mov"
    assert reg["visibilidad"] == "OWNER" and reg["titulo"] == "Bot de WhatsApp · 1. Clase 1"
    assert reg["leccion"] == "bot-wpp-01"
    assert estado["carpetas"] == {"Bot de WhatsApp": "ari:cloud:loom:s:folder/activation/a/curso"}

    otra = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), otra) == 0
    assert otra.llamadas == []               # ya está todo: no se vuelve a subir

    publico = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), publico,
                  visibilidad="PUBLIC") == 0
    assert [c[0] for c in publico.llamadas] == ["iniciar", "visibilidad", "visibilidad"]


def test_si_se_corta_sigue_donde_se_quedo_sin_volver_a_subir(tmp_path):
    loom = LoomFalso(fallar={"visibilidad": 1})
    assert correr(tmp_path, lecciones("bot-wpp-01"), loom) == 1
    estado = json.loads((tmp_path / "loom.json").read_text(encoding="utf-8"))
    reg = estado["videos"]["Bot WPP/bot-wpp-01.mp4"]
    assert reg["ari"] and "visibilidad" not in reg
    otra = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01"), otra) == 0
    assert [c[0] for c in otra.llamadas] == ["iniciar", "visibilidad", "titular"]


def test_sin_carpeta_igual_sube_y_no_reintenta_en_la_misma_corrida(tmp_path, capsys):
    loom = LoomFalso(carpeta_falla=True)
    assert correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), loom) == 0
    assert [c[0] for c in loom.llamadas].count("carpeta") == 1
    assert all(c[2] is None for c in loom.llamadas if c[0] == "publicar")
    assert "sueltos" in capsys.readouterr().out


def test_lo_que_loom_rechazaria_no_se_manda(tmp_path, capsys):
    def ficha_8k(ruta):
        f = ficha_falsa(ruta)
        return aula_loom.Ficha(**{**f.__dict__, "ancho": 7680, "alto": 4320})
    loom = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01"), loom, leer=ficha_8k) == 1
    assert [c[0] for c in loom.llamadas] == ["iniciar"]
    assert "4096" in capsys.readouterr().out


def test_token_rechazado_detiene_todo(tmp_path):
    class LoomSinAcceso(LoomFalso):
        def receta(self, *a):
            raise aula_loom.SinAcceso("token malo")
    loom = LoomSinAcceso()
    with pytest.raises(aula_loom.SinAcceso):
        correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), loom)


def test_sin_configuracion_avisa_que_falta(monkeypatch):
    for n in ("ATLASSIAN_EMAIL", "ATLASSIAN_API_TOKEN", "LOOM_SITIO"):
        monkeypatch.delenv(n, raising=False)
    with pytest.raises(aula_loom.FaltaConfig, match="ATLASSIAN_EMAIL, ATLASSIAN_API_TOKEN, LOOM_SITIO"):
        aula_loom.desde_entorno()


# ------------------------------------------------------------------ la lista del dueño

DISPONIBLES = ["Bot WPP/FIA_WPP_1_Formas de conectar.mp4", "Bot WPP/FIA_WPP_4_Conexion API.mp4",
               "Marketing/Clase 3 - Ads.mp4", "Otro/Clase 3 - Ads.mp4"]


def test_la_lista_acepta_ruta_nombre_o_ruta_completa():
    texto = "\n".join([
        "# comentario", "",
        "Bot WPP/FIA_WPP_1_Formas de conectar.mp4",
        r'"C:\Users\yo\OneDrive\Mate - FAI\Bot WPP\FIA_WPP_4_Conexion API.mp4"',
        "fia_wpp_1_formas de conectar.mp4",            # repetida, en minúsculas: una sola vez
    ])
    rutas, errores = aula_loom.leer_lista(texto, DISPONIBLES, r"C:\Users\yo\OneDrive\Mate - FAI")
    assert errores == []
    assert rutas == DISPONIBLES[:2]


def test_la_lista_explica_cada_linea_que_no_sirve():
    texto = "Clase 3 - Ads.mp4\nno-existe.mp4\nBot WPP/otra.mp4\nD:\\otra\\x.mp4"
    rutas, errores = aula_loom.leer_lista(texto, DISPONIBLES, r"C:\videos")
    assert rutas == []
    assert "línea 1: hay 2 videos" in errores[0] and "escribe también la carpeta" in errores[0]
    assert errores[1].startswith("línea 2: no existe") and errores[2].startswith("línea 3: no existe")
    assert "no está dentro de la carpeta" in errores[3]


def test_acentos_de_mac_y_bloc_de_notas_en_ansi(tmp_path):
    import unicodedata
    nfd = unicodedata.normalize("NFD", "Curso/Clase 1 - Página.mp4")
    rutas, errores = aula_loom.leer_lista("Curso/Clase 1 - Página.mp4", [nfd])
    assert rutas == [nfd] and errores == []
    ansi = tmp_path / "lista.txt"
    ansi.write_bytes("Curso/Clase 1 - Página.mp4\n".encode("cp1252"))
    assert aula_loom.leer_texto(ansi).strip() == "Curso/Clase 1 - Página.mp4"


def test_un_video_fuera_del_catalogo_toma_curso_y_titulo_del_nombre():
    catalogo = lecciones("bot-wpp-01")
    nueva = aula_loom.pieza_de_archivo("Bot WPP/FIA_WPP_4_Conexion API.mp4", catalogo)
    assert nueva.curso == "Bot de WhatsApp"            # el de su carpeta en el catálogo
    assert nueva.titulo == "Bot de WhatsApp · 4. Conexion API"
    assert nueva.leccion_id is None and nueva.nombre == "fia-wpp-4-conexion-api"
    ajena = aula_loom.pieza_de_archivo("Marketing/Clase 3 - Ads.mp4", catalogo)
    assert (ajena.curso, ajena.titulo) == ("Marketing", "Marketing · 3. Ads")
    suelta = aula_loom.pieza_de_archivo("intro.mp4", catalogo)
    assert (suelta.curso, suelta.titulo) == (None, "intro")
    del_catalogo = aula_loom.pieza_de_archivo("bot wpp/BOT-WPP-01.MP4", catalogo)
    assert del_catalogo.leccion_id == "bot-wpp-01"


def test_crear_lista_trae_todos_y_no_pisa_la_tuya(tmp_path):
    videos = carpeta_videos(tmp_path, "bot-wpp-01", "bot-wpp-02")
    (videos / "Bot WPP" / "vacio.mp4").write_bytes(b"")
    lista = tmp_path / "lista.txt"
    assert ingesta_aula.cmd_crear_lista_loom(videos, lista) == 0
    texto = lista.read_text(encoding="utf-8")
    rutas, errores = aula_loom.leer_lista(texto, ["Bot WPP/bot-wpp-01.mp4", "Bot WPP/bot-wpp-02.mp4",
                                                  "Bot WPP/vacio.mp4"])
    assert rutas == ["Bot WPP/bot-wpp-01.mp4", "Bot WPP/bot-wpp-02.mp4"] and errores == []
    assert "# (0 bytes" in texto
    with pytest.raises(SystemExit, match="Ya existe"):
        ingesta_aula.cmd_crear_lista_loom(videos, lista)


def test_con_errores_en_la_lista_no_se_sube_nada(tmp_path, capsys):
    loom = LoomFalso()
    assert correr(tmp_path, lecciones("bot-wpp-01"), loom, errores=["línea 2: no existe «x»"]) == 2
    assert loom.llamadas == []
    assert "No se subió nada" in capsys.readouterr().out


def test_subir_desde_la_lista(tmp_path):
    videos = carpeta_videos(tmp_path, "bot-wpp-01")
    (videos / "Marketing").mkdir()
    (videos / "Marketing" / "Clase 3 - Ads.mp4").write_bytes(b"v" * 500)
    lista = tmp_path / "lista.txt"
    lista.write_text("Clase 3 - Ads.mp4\n", encoding="utf-8")
    piezas, errores = ingesta_aula.piezas_de_lista(lista, videos, lecciones("bot-wpp-01"))
    assert errores == [] and [p.archivo for p in piezas] == ["Marketing/Clase 3 - Ads.mp4"]
    loom = LoomFalso()
    assert ingesta_aula.cmd_subir_loom(
        piezas, videos=videos, confirmar=True, loom=loom, ruta_estado=tmp_path / "loom.json",
        leer_ficha=ficha_falsa, transferir=lambda ruta, rec, avisar: 1.0) == 0
    assert loom.llamadas[1][:2] == ("receta", "clase-3-ads.mov")
    assert loom.llamadas[2][:2] == ("carpeta", "Marketing")
    assert loom.llamadas[-1] == ("titular", "ari:clase-3-ads.mov", "Marketing · 3. Ads")
    estado = json.loads((tmp_path / "loom.json").read_text(encoding="utf-8"))
    assert estado["videos"]["Marketing/Clase 3 - Ads.mp4"]["leccion"] is None


def test_carpeta_excluida_sin_acentos_ni_mayusculas_y_a_cualquier_nivel():
    fuera = ["Empieza aquí FIX", "Grabaciones"]
    assert aula_loom.carpeta_excluida("Empieza aqui fix/Clase 1.mp4", fuera) == "Empieza aquí FIX"
    assert aula_loom.carpeta_excluida("Viejo/grabaciones/x.mp4", fuera) == "Grabaciones"
    assert aula_loom.carpeta_excluida("Bot WPP/Grabaciones.mp4", fuera) is None   # el archivo no cuenta
    assert aula_loom.carpeta_excluida("Grabaciones 2/x.mp4", fuera) is None       # nombre completo


def test_crear_lista_deja_fuera_las_carpetas_comentadas(tmp_path, capsys):
    videos = carpeta_videos(tmp_path, "bot-wpp-01")
    for rel in ("Grabaciones/Zoom 1.mp4", "Empieza aquí FIX/Bienvenida.mp4"):
        (videos / rel).parent.mkdir(parents=True, exist_ok=True)
        (videos / rel).write_bytes(b"v" * 10)
    lista = tmp_path / "lista.txt"
    assert ingesta_aula.cmd_crear_lista_loom(
        videos, lista, excluir=["grabaciones", "Empieza aqui FIX"]) == 0
    texto = lista.read_text(encoding="utf-8")
    assert "# ===== Grabaciones =====" in texto
    assert "# (carpeta fuera: grabaciones) Grabaciones/Zoom 1.mp4" in texto
    disponibles = ["Bot WPP/bot-wpp-01.mp4", "Grabaciones/Zoom 1.mp4", "Empieza aquí FIX/Bienvenida.mp4"]
    rutas, errores = aula_loom.leer_lista(texto, disponibles)
    assert rutas == ["Bot WPP/bot-wpp-01.mp4"] and errores == []
    salida = capsys.readouterr().out
    assert "1 videos van" in salida and "fuera: grabaciones (1 videos)" in salida


def test_crear_lista_no_se_escribe_si_una_carpeta_no_existe(tmp_path, capsys):
    videos = carpeta_videos(tmp_path, "bot-wpp-01")
    lista = tmp_path / "lista.txt"
    assert ingesta_aula.cmd_crear_lista_loom(videos, lista, excluir=["Grabacione"]) == 2
    assert not lista.exists()
    salida = capsys.readouterr().out
    assert "«Grabacione»" in salida and "  Bot WPP" in salida


def test_excluir_solo_va_con_crear_lista():
    with pytest.raises(SystemExit, match="--excluir va con --crear-lista"):
        ingesta_aula.main(["subir-loom", "--lista", "--excluir", "X"])


def test_acentos_de_mac_en_disco_y_compuestos_en_el_catalogo(tmp_path):
    # El 8-dic: «Introducción», «Enseña» y «práctico» salían como ARCHIVO NO ENCONTRADO.
    import unicodedata
    videos = tmp_path / "Mate - FAI"
    nfd = unicodedata.normalize("NFD", "Blotato Listo/BLOTATO_1. Introducción.mp4")
    (videos / nfd).parent.mkdir(parents=True)
    (videos / nfd).write_bytes(b"v" * 10)
    nfc = unicodedata.normalize("NFC", nfd)
    ruta = ingesta_aula.ruta_video(videos, nfc)
    assert ruta.is_file() and ruta.stat().st_size == 10
    assert ingesta_aula.ruta_video(videos, "Blotato Listo/no-existe.mp4") == videos / "Blotato Listo/no-existe.mp4"
    lec = aula_catalogo.validar({"version": 1, "lecciones": [
        {"id": "blotato-01", "curso": "Blotato", "orden": 1, "titulo": "Introducción",
         "url": "https://www.skool.com/x", "archivo": nfc}]})
    assert ingesta_aula.cmd_validar(lec, videos) == 0


def test_la_subida_dice_el_avance_general(tmp_path, capsys):
    assert correr(tmp_path, lecciones("bot-wpp-01", "bot-wpp-02"), LoomFalso()) == 0
    salida = capsys.readouterr().out
    assert "[1/2] Bot WPP/bot-wpp-01.mp4" in salida and "[2/2] Bot WPP/bot-wpp-02.mp4" in salida
    assert "Avance: 1 de 2 videos" in salida and "Avance: 2 de 2 videos" in salida and "(100%)" in salida


def test_las_corridas_largas_dejan_registro(tmp_path, monkeypatch, capsys):
    import sys
    al_salir = []
    monkeypatch.setattr(ingesta_aula.atexit, "register", al_salir.append)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    ruta = ingesta_aula.registrar("subir-loom", tmp_path / "registros")
    print("  Avance: 1 de 2 videos · ñandú")
    al_salir[0]()
    texto = ruta.read_text(encoding="utf-8")
    assert ruta.name.startswith("subir-loom-") and "Avance: 1 de 2 videos · ñandú" in texto
    assert "== Fin de la corrida" in texto
    assert "Avance: 1 de 2" in capsys.readouterr().out          # y la pantalla lo sigue viendo


def test_leer_ficha_lee_la_salida_de_ffprobe_en_utf8(monkeypatch, tmp_path):
    """En Windows, sin encoding, subprocess lee con cp1252 y truena con un nombre con acentos
    (byte 0x81 de una «ó» descompuesta): 22-dic-2026, «Edicion con IA/00 Introducción…»."""
    from pipeline import aula_loom
    visto = {}
    salida = json.dumps({"format": {"size": "10", "duration": "2.5", "format_name": "mov,mp4",
                                    "tags": {"title": "Introducción"}},
                         "streams": [{"codec_type": "video", "width": 1920, "height": 1080,
                                      "avg_frame_rate": "30/1"}]}, ensure_ascii=False)

    def run(cmd, **kw):
        visto.update(kw)
        return SimpleNamespace(returncode=0, stdout=salida, stderr="")
    monkeypatch.setattr(aula_loom.subprocess, "run", run)
    ficha = aula_loom.leer_ficha(tmp_path / "Introducción.mp4")
    assert visto.get("encoding") == "utf-8" and ficha.duracion_s == 2.5 and ficha.ancho == 1920
