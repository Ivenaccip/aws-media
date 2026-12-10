"""Grabaciones · contrato v1 (docs/AULA-GRABACIONES.md): la lógica pura (pipeline/grabaciones.py), las
filas en DynamoDB (pipeline/dynamo/clases.py) y las rutas nuevas de /api/admin/clases.

Las rutas corren sobre el DynamoDB falso de moto, con el mismo `mundo` (S3 falso, medidor falso) de
tests/test_clases_admin.py. Nada de aquí llama a un proveedor; el worker (G3) tiene sus pruebas en test_grabaciones_worker.py.
"""
from __future__ import annotations

import json
import logging
import uuid

import pytest

import test_clases_admin as admin
from pipeline import grabaciones
from test_clases_admin import PREFIJO, codigo, mundo  # noqa: F401 — fixture por nombre
from test_dynamo_clases import bd  # noqa: F401 — la base de `mundo`: DynamoDB (moto)

pytest.importorskip("moto")

FAMILIAS = [
    {"nombre": "Academia de Fundamentos", "primero": True, "cursos": ["Prompting", "Flash Básico"]},
    {"nombre": "Automatizaciones", "cursos": ["Vende 24/7 en WhatsApp"]},
]
COLA = "https://sqs.us-east-1.amazonaws.com/000000000000/grabaciones-dev"


@pytest.fixture(autouse=True)
def encolados(monkeypatch):
    """La cola del worker (G3): cada prueba ve aquí los ids que el API encoló, sin SQS."""
    from pipeline import jobs
    ids: list[str] = []
    monkeypatch.setattr(jobs, "encolar_grabacion", lambda clase_id, retraso_s=0: ids.append(clase_id))
    return ids


@pytest.fixture
def d():
    from pipeline.dynamo import clases as clases_d
    return clases_d


@pytest.fixture
def aula(mundo, d):  # noqa: F811
    d.familias_guardar(grabaciones.validar_familias(FAMILIAS))
    return mundo


def leccion(m, curso="Prompting", numero=1, titulo="Cómo darle contexto", **extra) -> dict:
    r = m.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": numero, "titulo": titulo,
                                      "origen": "archivo", "curso": curso, **extra})
    assert r.status_code == 201, r.text
    return r.json()["clase"]


def subida_medida(m, **kw) -> dict:
    """Una lección con su video confirmado y medido (3720.4 s, el del medidor falso)."""
    c = leccion(m, **kw)
    assert admin.pedir_subida(m, c["id"], bytes_=1000).status_code == 200
    m.s3.poner(admin.clave_pedida(m), 1000)
    assert m.cliente.post(f"{PREFIJO}/{c['id']}/confirmar", json={}).status_code == 200
    r = m.cliente.post(f"{PREFIJO}/{c['id']}/medir")
    assert r.status_code == 200, r.text
    return r.json()["clase"]


def publicada(m, d, **kw) -> dict:
    """Una lección en línea (lo que deja el paso `publicar` del worker)."""
    c = leccion(m, **kw)
    d._cambiar(c["id"], cambios={"estado": "lista", "publicada": True})
    return m.cliente.get(f"{PREFIJO}/{c['id']}").json()["clase"]


def ensayo(m, id_):
    return m.cliente.post(f"{PREFIJO}/{id_}/procesar", json={"confirmar": False})


def confirmar(m, id_, usd):
    return m.cliente.post(f"{PREFIJO}/{id_}/procesar", json={"confirmar": True, "costo_visto_usd": usd})


# ===========================================================================
# 1. la lógica pura

def test_los_pasos_de_cada_operacion_van_en_el_orden_del_contrato():
    assert grabaciones.PASOS["nueva"] == ("transcribir", "trocear", "resumir", "subir_rag", "subir_loom",
                                          "subir_aula", "publicar", "redactar_post", "publicar_post")
    assert grabaciones.PASOS["sustituir"][:6] == ("transcribir", "trocear", "resumir", "subir_loom",
                                                  "subir_aula", "cambio")
    # G4: la lección del Aula se despublica antes de que su video de Loom se haga privado
    assert grabaciones.PASOS["retirar"] == ("ocultar", "retirar_aula", "borrar_rag", "borrar_post",
                                            "retirar_loom")


def test_una_operacion_nueva_nace_pendiente_y_con_lo_hecho_y_omitido_marcado():
    op = grabaciones.operacion_nueva("retirar", creada_por="sub-a", ahora="2026-12-09T20:00:00Z",
                                     hechos=("ocultar",), omitidos=("borrar_post",))
    assert [(p["paso"], p["estado"]) for p in op["pasos"]] == [
        ("ocultar", "hecho"), ("retirar_aula", "pendiente"), ("borrar_rag", "pendiente"),
        ("borrar_post", "omitido"), ("retirar_loom", "pendiente")]
    assert op["estado"] == "en_curso" and op["creada_por"] == "sub-a"
    todo = grabaciones.operacion_nueva("retirar", creada_por="s", ahora="t", hechos=("ocultar",),
                                       omitidos=("retirar_aula", "borrar_rag", "borrar_post",
                                                 "retirar_loom"))
    assert todo["estado"] == "hecha"
    with pytest.raises(ValueError):
        grabaciones.operacion_nueva("borrar", creada_por="s", ahora="t")


def test_reintentar_sigue_desde_el_paso_que_fallo_sin_rehacer_lo_hecho():
    op = grabaciones.operacion_nueva("nueva", creada_por="s", ahora="t0")
    op["pasos"][0].update(estado="hecho", intentos=1)
    op["pasos"][1].update(estado="error", error="No se pudo trocear.", intentos=2)
    op["estado"] = "error"
    assert grabaciones.paso_actual(op) == "trocear"
    otra = grabaciones.reintentar(op, ahora="t1")
    assert [p["estado"] for p in otra["pasos"][:3]] == ["hecho", "pendiente", "pendiente"]
    assert otra["pasos"][1]["intentos"] == 2 and otra["pasos"][1]["error"] is None
    assert otra["estado"] == "en_curso" and otra["actualizada"] == "t1"
    assert op["pasos"][1]["estado"] == "error", "no cambia la de antes"
    assert grabaciones.paso_actual(None) is None
    assert grabaciones.paso_actual(dict(otra, estado="hecha")) is None


def test_el_costo_sale_de_pricing_json_y_lo_que_no_tiene_tarifa_no_suma():
    pricing = json.loads((grabaciones.RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))
    aai = pricing["assemblyai"]
    tarifa = aai["models"]["universal-3-5-pro"]["usd_per_hour"] + aai["addons"]["keyterms_prompt"]["usd_per_hour"]
    c = grabaciones.costo(1800, terminos=True)
    partidas = {p["concepto"]: p["usd"] for p in c["partidas"]}
    assert partidas["transcribir"] == round(0.5 * tarifa, 4)
    assert partidas["resumir"] is not None and partidas["resumir"] > 0
    assert partidas["pinecone"] is None and partidas["stickyhive"] is None
    assert c["sin_precio"] == ["pinecone", "stickyhive"]
    assert c["estimado_usd"] == round(partidas["transcribir"] + partidas["resumir"], 4)
    assert grabaciones.costo(1800, terminos=False)["partidas"][0]["usd"] < partidas["transcribir"]
    assert grabaciones.costo(1800, tipo="retirar")["estimado_usd"] == 0
    assert grabaciones.mismo_costo(0.271, 0.2718) and not grabaciones.mismo_costo(0.26, 0.2718)


def test_sin_precio_del_modelo_del_resumen_la_partida_dice_sin_precio_no_cero():
    pricing = json.loads((grabaciones.RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))
    pricing["rag"]["modelos"] = {}
    c = grabaciones.costo(600, pricing=pricing, terminos=False)
    assert {p["concepto"]: p["usd"] for p in c["partidas"]}["resumir"] is None
    assert "resumir" in c["sin_precio"]


@pytest.mark.parametrize("valor", ["", "   ", None, 5, "a" * (grabaciones.POST_MAX + 1), "hola\x00",
                                   "hola mundo"])
def test_el_texto_del_post_invalido(valor):
    with pytest.raises(grabaciones.TextoInvalido):
        grabaciones.validar_texto_post(valor)


def test_el_texto_del_post_conserva_saltos_de_linea():
    assert grabaciones.validar_texto_post("  Nueva clase 🎬\r\n\r\nMira la parte 2  ") == \
        "Nueva clase 🎬\n\nMira la parte 2"


def test_el_titulo_de_confirmacion_ignora_mayusculas_y_espacios_pero_no_letras():
    assert grabaciones.mismo_titulo("  cómo  DARLE contexto ", "Cómo darle contexto")
    assert not grabaciones.mismo_titulo("Como darle contexto", "Cómo darle contexto")
    assert not grabaciones.mismo_titulo(None, "x")


def test_familias_y_cursos():
    fams = grabaciones.validar_familias(FAMILIAS)
    assert grabaciones.familia_de("Prompting", fams) == "Academia de Fundamentos"
    assert grabaciones.familia_de("Otro", fams) is None and grabaciones.familia_de(None, fams) is None
    assert grabaciones.cursos(fams) == ["Prompting", "Flash Básico", "Vende 24/7 en WhatsApp"]
    for malo in ({"x": 1}, [{"cursos": []}], [{"nombre": "A", "cursos": "x"}],
                 [{"nombre": "A", "cursos": ["c"]}, {"nombre": "B", "cursos": ["c"]}]):
        with pytest.raises(ValueError):
            grabaciones.validar_familias(malo)


# ===========================================================================
# 2. lecciones: crear con curso, el lugar dentro del curso

def test_la_lista_trae_las_familias_y_el_tope_de_loom(aula):
    lista = aula.cliente.get(PREFIJO).json()
    assert lista["familias"] == grabaciones.validar_familias(FAMILIAS)
    assert lista["limites"]["max_bytes_grabacion"] == 4 * 1000 ** 3


def test_una_leccion_nace_con_su_curso_su_lugar_y_el_post_sin_redactar(aula):
    c = leccion(aula, curso="Vende 24/7 en WhatsApp", numero=17)
    assert (c["curso"], c["familia"], c["orden"], c["numero"]) == (
        "Vende 24/7 en WhatsApp", "Automatizaciones", 17, 17)
    assert c["leccion_id"] == c["id"] and c["version"] == 1
    assert c["post"] == {"estado": "sin_redactar"} and c["operacion"] is None and c["paso"] is None
    assert c["sustituye"] is None and c["loom"] is None


def test_una_clase_de_s1_sin_curso_no_cambia(aula):
    c = admin.nueva(aula)
    r = aula.cliente.get(PREFIJO).json()["clases"]
    s1 = next(x for x in r if x["id"] == c)
    assert all(s1[k] is None for k in ("curso", "familia", "orden", "leccion_id", "post", "operacion"))


def test_el_lugar_es_unico_dentro_de_cada_curso(aula):
    leccion(aula, curso="Prompting", numero=3)
    leccion(aula, curso="Flash Básico", numero=3)        # otro curso: su propia lección 3
    admin.nueva(aula, numero=3)                         # y una clase de S1 con su número 3
    r = aula.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": 3, "titulo": "Otra",
                                         "origen": "archivo", "curso": "Prompting"})
    assert r.status_code == 409 and codigo(r) == "numero_repetido"


def test_un_curso_que_no_esta_en_las_familias_es_422(aula):
    r = aula.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": 1, "titulo": "X",
                                         "origen": "archivo", "curso": "Curso inventado"})
    assert r.status_code == 422 and codigo(r) == "curso_invalido"


# ===========================================================================
# 3. procesar: ensayo con el costo, confirmar, reintentar

def test_procesar_pide_una_leccion_subida_y_medida(aula):
    s1 = admin.subido(aula)
    assert codigo(ensayo(aula, s1)) == "no_es_leccion"
    c = leccion(aula)
    assert codigo(ensayo(aula, c["id"])) == "estado_no_permite"
    sin_medir = leccion(aula, numero=2)
    assert admin.pedir_subida(aula, sin_medir["id"]).status_code == 200
    aula.s3.poner(admin.clave_pedida(aula), 1000)
    aula.cliente.post(f"{PREFIJO}/{sin_medir['id']}/confirmar", json={})
    assert codigo(ensayo(aula, sin_medir["id"])) == "sin_duracion"


def test_el_ensayo_da_el_costo_y_no_cambia_nada(aula):
    c = subida_medida(aula)
    r = ensayo(aula, c["id"])
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    cuerpo = r.json()
    assert cuerpo["costo"] == grabaciones.costo(3720.4)
    assert cuerpo["reintento"] is False
    assert aula.cliente.get(f"{PREFIJO}/{c['id']}").json()["clase"]["estado"] == "subido"


def test_confirmar_con_otro_costo_es_409_con_el_costo_nuevo(aula, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = subida_medida(aula)
    for visto in (None, 0.01):
        r = aula.cliente.post(f"{PREFIJO}/{c['id']}/procesar",
                              json={"confirmar": True, **({} if visto is None else {"costo_visto_usd": visto})})
        assert r.status_code == 409 and codigo(r) == "costo_cambio"
        assert r.json()["detail"]["costo"] == grabaciones.costo(3720.4)


def test_sin_worker_confirmar_es_503_y_no_cambia_nada(aula, monkeypatch):
    monkeypatch.delenv("GRABACIONES_COLA_URL", raising=False)
    c = subida_medida(aula)
    usd = ensayo(aula, c["id"]).json()["costo"]["estimado_usd"]
    r = confirmar(aula, c["id"], usd)
    assert r.status_code == 503 and codigo(r) == "procesar_apagado"
    assert aula.cliente.get(f"{PREFIJO}/{c['id']}").json()["clase"]["estado"] == "subido"


def test_confirmar_pasa_a_procesando_con_la_operacion_y_queda_en_el_historial(aula, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    monkeypatch.setenv("DEFAULT_USER_ID", "sub-admin-1")
    c = subida_medida(aula)
    usd = ensayo(aula, c["id"]).json()["costo"]["estimado_usd"]
    r = confirmar(aula, c["id"], usd)
    assert r.status_code == 202, r.text
    nueva = r.json()["clase"]
    assert nueva["estado"] == "procesando" and nueva["paso"] == "transcribir"
    op = nueva["operacion"]
    assert op["tipo"] == "nueva" and op["estado"] == "en_curso" and op["creada_por"] == "sub-admin-1"
    assert [p["paso"] for p in op["pasos"]] == list(grabaciones.PASOS["nueva"])
    assert all(p["estado"] == "pendiente" for p in op["pasos"])
    assert op["costo"]["visto_usd"] == usd and op["costo"]["estimado_usd"] == usd
    # el segundo clic ya no encuentra la clase en `subido`
    assert codigo(confirmar(aula, c["id"], usd)) == "estado_no_permite"
    detalle = aula.cliente.get(f"{PREFIJO}/{c['id']}").json()
    assert [h["accion"] for h in detalle["historial"]] == ["procesar"]
    h = detalle["historial"][0]
    assert h["por"] == "sub-admin-1" and h["costo_usd"] == usd and h["por_correo"] is None


def test_reintentar_desde_error_conserva_lo_hecho(aula, d, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = subida_medida(aula)
    usd = ensayo(aula, c["id"]).json()["costo"]["estimado_usd"]
    op = confirmar(aula, c["id"], usd).json()["clase"]["operacion"]
    # lo que dejaría el worker: transcribió, y al trocear falló
    op["pasos"][0].update(estado="hecho", intentos=1)
    op["pasos"][1].update(estado="error", error="No se pudo trocear.", intentos=1)
    op["estado"] = "error"
    d._cambiar(c["id"], cambios={"estado": "error", "operacion": op, "error": "No se pudo trocear."})
    r = ensayo(aula, c["id"])
    assert r.json()["reintento"] is True
    r = confirmar(aula, c["id"], usd)
    assert r.status_code == 202
    otra = r.json()["clase"]["operacion"]
    assert [p["estado"] for p in otra["pasos"][:3]] == ["hecho", "pendiente", "pendiente"]
    assert otra["creada"] == op["creada"], "es la misma operación, no una nueva"
    assert r.json()["clase"]["paso"] == "trocear" and r.json()["clase"]["error"] is None
    historial = aula.cliente.get(f"{PREFIJO}/{c['id']}").json()["historial"]
    assert [h["accion"] for h in historial] == ["reintentar", "procesar"]


def test_un_video_de_mas_de_4_gb_no_se_procesa(aula, d):
    c = subida_medida(aula)
    d._cambiar(c["id"], cambios={"bytes": 4 * 1000 ** 3 + 1})
    assert codigo(ensayo(aula, c["id"])) == "video_grande"


# ===========================================================================
# 4. aprobar el post

def test_aprobar_solo_con_el_post_por_aprobar(aula, d, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = publicada(aula, d)
    r = aula.cliente.post(f"{PREFIJO}/{c['id']}/aprobar", json={"omitir": True})
    assert r.status_code == 409 and codigo(r) == "post_no_pendiente"


def test_aprobar_con_texto_lo_deja_publicando_y_omitir_lo_cierra(aula, d, monkeypatch, caplog):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    a, b = publicada(aula, d), publicada(aula, d, numero=2, titulo="Otra")
    for c in (a, b):
        d.clases_post(c["id"], {"estado": "por_aprobar", "texto": "Borrador del worker"}, "sin_redactar")
    caplog.set_level(logging.DEBUG)
    r = aula.cliente.post(f"{PREFIJO}/{a['id']}/aprobar", json={"texto": "  Clase nueva: SECRETO-POST  "})
    assert r.status_code == 202, r.text
    assert r.json()["clase"]["post"] == {"estado": "publicando", "texto": "Clase nueva: SECRETO-POST"}
    assert "SECRETO-POST" not in caplog.text, "el texto del post no va al log"
    r = aula.cliente.post(f"{PREFIJO}/{b['id']}/aprobar", json={"omitir": True})
    assert r.status_code == 202 and r.json()["clase"]["post"]["estado"] == "omitido"
    assert codigo(aula.cliente.post(f"{PREFIJO}/{b['id']}/aprobar", json={"omitir": True})) == "post_no_pendiente"
    historial = aula.cliente.get(f"{PREFIJO}/{a['id']}").json()["historial"]
    assert [h["accion"] for h in historial] == ["aprobar_post"]


def test_aprobar_valida_el_cuerpo_y_sin_worker_solo_se_puede_omitir(aula, d, monkeypatch):
    monkeypatch.delenv("GRABACIONES_COLA_URL", raising=False)
    c = publicada(aula, d)
    d.clases_post(c["id"], {"estado": "por_aprobar", "texto": "x"}, "sin_redactar")
    url = f"{PREFIJO}/{c['id']}/aprobar"
    for cuerpo in ({}, {"texto": "a", "omitir": True}, {"texto": "   "}):
        r = aula.cliente.post(url, json=cuerpo)
        assert r.status_code == 422 and codigo(r) == "texto_invalido", cuerpo
    r = aula.cliente.post(url, json={"texto": "Listo"})
    assert r.status_code == 503 and codigo(r) == "procesar_apagado"
    assert aula.cliente.post(url, json={"omitir": True}).status_code == 202


# ===========================================================================
# 5. retirar y sustituir

def test_retirar_pide_el_titulo_exacto_y_deja_de_servir_al_momento(aula, d):
    c = publicada(aula, d, titulo="Cómo darle contexto", numero=4)
    url = f"{PREFIJO}/{c['id']}/retirar"
    r = aula.cliente.post(url, json={"titulo": "Como darle contexto"})
    assert r.status_code == 422 and codigo(r) == "titulo_no_coincide"
    assert aula.cliente.get(f"{PREFIJO}/{c['id']}").json()["clase"]["publicada"] is True
    r = aula.cliente.post(url, json={"titulo": "  cómo darle CONTEXTO "})
    assert r.status_code == 202, r.text
    x = r.json()["clase"]
    assert x["publicada"] is False and x["archivada_en"] is not None
    op = x["operacion"]
    assert op["tipo"] == "retirar"
    assert {p["paso"]: p["estado"] for p in op["pasos"]} == {
        "ocultar": "hecho", "retirar_aula": "omitido", "borrar_rag": "pendiente", "borrar_post": "omitido",
        "retirar_loom": "omitido"}
    # su lugar en el curso queda libre
    leccion(aula, numero=4, titulo="La que la reemplaza a mano")
    assert codigo(aula.cliente.post(url, json={"titulo": "Cómo darle contexto"})) == "no_existe"


def test_retirar_con_loom_y_post_los_deja_pendientes(aula, d):
    c = publicada(aula, d)
    d._cambiar(c["id"], cambios={"loom": {"url": "https://www.loom.com/share/abc", "visibilidad": "PUBLIC"},
                                 "post": {"estado": "publicado", "liga": "https://www.skool.com/x/p"}})
    x = aula.cliente.post(f"{PREFIJO}/{c['id']}/retirar", json={"titulo": c["titulo"]}).json()["clase"]
    assert {p["paso"]: p["estado"] for p in x["operacion"]["pasos"]}["retirar_loom"] == "pendiente"
    assert {p["paso"]: p["estado"] for p in x["operacion"]["pasos"]}["borrar_post"] == "pendiente"


def test_una_leccion_publicada_no_se_archiva_se_retira_y_una_sin_publicar_no_se_retira(aula, d):
    c = publicada(aula, d)
    r = aula.cliente.delete(f"{PREFIJO}/{c['id']}")
    assert r.status_code == 409 and codigo(r) == "usa_retirar"
    borrador = leccion(aula, numero=9)
    r = aula.cliente.post(f"{PREFIJO}/{borrador['id']}/retirar", json={"titulo": borrador["titulo"]})
    assert r.status_code == 409 and codigo(r) == "no_publicada"
    assert aula.cliente.delete(f"{PREFIJO}/{borrador['id']}").status_code == 200


def test_sustituir_crea_una_clase_nueva_en_el_mismo_lugar_sin_quitarle_el_lugar_a_la_vieja(aula, d):
    vieja = publicada(aula, d, numero=5, titulo="Vieja")
    clave = str(uuid.uuid4())
    r = aula.cliente.post(f"{PREFIJO}/{vieja['id']}/sustituir", json={"clave": clave, "titulo": "Nueva"})
    assert r.status_code == 201, r.text
    n = r.json()["clase"]
    assert (n["estado"], n["sustituye"], n["curso"], n["orden"], n["leccion_id"], n["version"], n["titulo"]) == (
        "borrador", vieja["id"], "Prompting", 5, vieja["leccion_id"], 2, "Nueva")
    assert n["id"] != vieja["id"]
    # doble clic: la misma; otra clave: ya hay una sustituyendo
    otra = aula.cliente.post(f"{PREFIJO}/{vieja['id']}/sustituir", json={"clave": clave})
    assert otra.status_code == 201 and otra.json()["clase"]["id"] == n["id"]
    r = aula.cliente.post(f"{PREFIJO}/{vieja['id']}/sustituir", json={"clave": str(uuid.uuid4())})
    assert r.status_code == 409 and codigo(r) == "ya_se_sustituye"
    assert r.json()["detail"]["sustituta"] == n["id"]
    # la vieja sigue con su lugar: ni al nacer ni al archivarse la nueva lo toca
    assert aula.cliente.delete(f"{PREFIJO}/{n['id']}").status_code == 200
    r = aula.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": 5, "titulo": "Choca",
                                         "origen": "archivo", "curso": "Prompting"})
    assert codigo(r) == "numero_repetido"
    assert aula.cliente.post(f"{PREFIJO}/{n['id']}/restaurar").status_code == 200


def test_la_sustituta_se_procesa_como_sustituir(aula, d, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    vieja = publicada(aula, d, numero=6)
    n = aula.cliente.post(f"{PREFIJO}/{vieja['id']}/sustituir",
                          json={"clave": str(uuid.uuid4())}).json()["clase"]
    assert admin.pedir_subida(aula, n["id"]).status_code == 200
    aula.s3.poner(admin.clave_pedida(aula), 1000)
    aula.cliente.post(f"{PREFIJO}/{n['id']}/confirmar", json={})
    aula.cliente.post(f"{PREFIJO}/{n['id']}/medir")
    usd = ensayo(aula, n["id"]).json()["costo"]["estimado_usd"]
    op = confirmar(aula, n["id"], usd).json()["clase"]["operacion"]
    assert op["tipo"] == "sustituir" and [p["paso"] for p in op["pasos"]] == list(grabaciones.PASOS["sustituir"])


def test_solo_se_sustituye_una_publicada(aula):
    c = leccion(aula)
    r = aula.cliente.post(f"{PREFIJO}/{c['id']}/sustituir", json={"clave": str(uuid.uuid4())})
    assert r.status_code == 409 and codigo(r) == "no_publicada"


# ===========================================================================
# 6. lo que vale para todas las rutas nuevas

NUEVAS = (("GET", "", None), ("POST", "/procesar", {"confirmar": False}), ("POST", "/aprobar", {"omitir": True}),
          ("POST", "/sustituir", {"clave": str(uuid.uuid4())}), ("POST", "/retirar", {"titulo": "x"}))


def test_las_rutas_nuevas_estan_en_la_lista_de_la_puerta():
    rutas = admin.rutas_de_clases()
    for metodo, ruta, _ in NUEVAS:
        assert (metodo, PREFIJO + "/{clase_id}" + ruta) in rutas


def test_ids_inexistentes_son_404_en_las_rutas_nuevas(aula):
    for id_ in ("cl-ffffffff", "x", "CL-FFFFFFFF"):
        for metodo, ruta, cuerpo in NUEVAS:
            r = aula.cliente.request(metodo, f"{PREFIJO}/{id_}{ruta}", json=cuerpo)
            assert r.status_code == 404 and codigo(r) == "no_existe", (id_, metodo, ruta, r.status_code)


def test_sin_dynamo_las_rutas_nuevas_dicen_no_nube(aula, monkeypatch):
    from pipeline import db
    id_ = leccion(aula)["id"]
    monkeypatch.setattr(db, "os_backend", lambda: "postgres")
    for metodo, ruta, cuerpo in NUEVAS:
        r = aula.cliente.request(metodo, f"{PREFIJO}/{id_}{ruta}", json=cuerpo)
        assert r.status_code == 503 and codigo(r) == "no_nube", (metodo, ruta)


def test_las_rutas_nuevas_no_tocan_s3(aula, d, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = publicada(aula, d)
    antes = list(aula.s3.llamadas)
    aula.cliente.get(f"{PREFIJO}/{c['id']}")
    aula.cliente.post(f"{PREFIJO}/{c['id']}/sustituir", json={"clave": str(uuid.uuid4())})
    aula.cliente.post(f"{PREFIJO}/{c['id']}/retirar", json={"titulo": c["titulo"]})
    assert aula.s3.llamadas == antes


# ===========================================================================
# «Curso nuevo» (E1): POST /api/admin/clases/familias

def test_curso_nuevo_en_una_familia_que_existe(aula, d):
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "automatizaciones ", "curso": "Zapier"})
    assert r.status_code == 200, r.text
    fams = r.json()["familias"]
    assert fams[1] == {"nombre": "Automatizaciones", "cursos": ["Vende 24/7 en WhatsApp", "Zapier"]}
    assert d.familias_leer() == fams
    assert fams[0]["primero"] is True, "las demás familias no se tocan"
    leccion(aula, curso="Zapier")      # y ya se puede crear una lección en él


def test_familia_nueva_va_al_final_sin_primero(aula):
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "  Ventas   B2B ", "curso": "Cierre"})
    assert r.status_code == 200, r.text
    assert r.json()["familias"][-1] == {"nombre": "Ventas B2B", "cursos": ["Cierre"]}


def test_curso_nuevo_es_idempotente(aula, d):
    antes = d.familias_leer()
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "ACADEMIA de fundamentos",
                                                       "curso": " prompting"})
    assert r.status_code == 200, r.text
    assert r.json()["familias"] == antes == d.familias_leer(), "se guarda como se escribió la 1.ª vez"


def test_un_curso_de_otra_familia_es_409(aula, d):
    antes = d.familias_leer()
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "Automatizaciones", "curso": "PROMPTING"})
    assert (r.status_code, codigo(r)) == (409, "curso_en_otra_familia")
    assert r.json()["detail"]["familia"] == "Academia de Fundamentos"
    assert d.familias_leer() == antes


@pytest.mark.parametrize("cuerpo", [
    {"familia": "", "curso": "X"},
    {"familia": "   ", "curso": "X"},
    {"familia": "Claude", "curso": "x" * 81},
    {"familia": "Claude\x07", "curso": "X"},
])
def test_nombres_que_no_sirven_son_422(aula, d, cuerpo):
    antes = d.familias_leer()
    r = aula.cliente.post(f"{PREFIJO}/familias", json=cuerpo)
    assert (r.status_code, codigo(r)) == (422, "nombre_invalido")
    assert "familia" in r.json()["detail"]["texto"]
    assert d.familias_leer() == antes


def test_curso_nuevo_sin_familias_guardadas(mundo, d):  # noqa: F811
    r = mundo.cliente.post(f"{PREFIJO}/familias", json={"familia": "Claude", "curso": "Claude 101"})
    assert r.status_code == 200, r.text
    assert d.familias_leer() == [{"nombre": "Claude", "cursos": ["Claude 101"]}]


def test_campos_de_mas_o_de_otro_tipo_son_422(aula):
    assert aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "C", "curso": "X", "primero": True}) \
        .status_code == 422
    assert aula.cliente.post(f"{PREFIJO}/familias", json={"familia": 3, "curso": "X"}).status_code == 422


def test_dos_admins_a_la_vez_no_se_pisan(aula, d, monkeypatch):
    """Otro admin escribe entre la lectura y la escritura: se vuelve a leer y quedan los dos cursos."""
    real = grabaciones.agregar_curso
    llamadas = []

    def con_carrera(actuales, familia, curso):
        llamadas.append(curso)
        if len(llamadas) == 1:
            d.familias_guardar(real(actuales, "Claude", "Claude Code"))
        return real(actuales, familia, curso)

    monkeypatch.setattr(grabaciones, "agregar_curso", con_carrera)
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "Claude", "curso": "Claude Cowork"})
    assert r.status_code == 200, r.text
    assert len(llamadas) == 2
    assert d.familias_leer()[-1] == {"nombre": "Claude", "cursos": ["Claude Code", "Claude Cowork"]}



# ===========================================================================
# G3: el API le avisa al worker (la cola)

def test_procesar_aprobar_y_retirar_encolan_la_clase(aula, d, monkeypatch, encolados):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = subida_medida(aula)
    usd = ensayo(aula, c["id"]).json()["costo"]["estimado_usd"]
    assert encolados == [], "el ensayo no encola nada"
    assert confirmar(aula, c["id"], usd).status_code == 202
    assert encolados == [c["id"]]

    a, b = publicada(aula, d, numero=2, titulo="A"), publicada(aula, d, numero=3, titulo="B")
    for x in (a, b):
        d.clases_post(x["id"], {"estado": "por_aprobar", "texto": "Borrador"}, "sin_redactar")
    assert aula.cliente.post(f"{PREFIJO}/{a['id']}/aprobar", json={"texto": "Va"}).status_code == 202
    assert aula.cliente.post(f"{PREFIJO}/{b['id']}/aprobar", json={"omitir": True}).status_code == 202
    assert encolados[1:] == [a["id"], b["id"]], "omitir también avisa: el worker cierra la operación"

    r = aula.cliente.post(f"{PREFIJO}/{a['id']}/retirar", json={"titulo": "A"})
    assert r.status_code == 202 and encolados[-1] == a["id"]


def test_sin_worker_retirar_y_omitir_no_encolan(aula, d, monkeypatch, encolados):
    monkeypatch.delenv("GRABACIONES_COLA_URL", raising=False)
    c = publicada(aula, d)
    d.clases_post(c["id"], {"estado": "por_aprobar", "texto": "x"}, "sin_redactar")
    assert aula.cliente.post(f"{PREFIJO}/{c['id']}/aprobar", json={"omitir": True}).status_code == 202
    assert aula.cliente.post(f"{PREFIJO}/{c['id']}/retirar",
                             json={"titulo": "Cómo darle contexto"}).status_code == 202
    assert encolados == []


def test_si_la_cola_no_contesta_la_clase_queda_en_error_para_reintentar(aula, monkeypatch):
    from pipeline import jobs

    def cae(clase_id, retraso_s=0):
        raise RuntimeError("https://sqs… SECRETO-COLA")
    monkeypatch.setattr(jobs, "encolar_grabacion", cae)
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    c = subida_medida(aula)
    usd = ensayo(aula, c["id"]).json()["costo"]["estimado_usd"]
    r = confirmar(aula, c["id"], usd)
    assert r.status_code == 202, r.text
    clase = r.json()["clase"]
    assert clase["estado"] == "error" and "cola" in clase["error"]
    assert clase["operacion"]["estado"] == "error"
    primero = clase["operacion"]["pasos"][0]
    assert primero["paso"] == "transcribir" and primero["estado"] == "error"
    assert "SECRETO" not in json.dumps(clase)
    # Reintentar vuelve a encolar desde ese paso
    monkeypatch.setattr(jobs, "encolar_grabacion", lambda clase_id, retraso_s=0: None)
    r = confirmar(aula, c["id"], usd)
    assert r.status_code == 202 and r.json()["clase"]["estado"] == "procesando"
    assert r.json()["clase"]["operacion"]["pasos"][0]["estado"] == "pendiente"


# ===========================================================================
# G4: la carpeta del Aula de Skool y la página de la lección

GRANDES = "650eb980ba13410e89373724c887ec50"


def test_la_lista_dice_que_cursos_eligen_carpeta_en_el_aula(aula):
    secciones = aula.cliente.get(PREFIJO).json()["secciones_aula"]
    assert list(secciones) == ["Vende 24/7 en WhatsApp"]
    assert {"id": GRANDES, "titulo": "Ventas WA - empresas grandes"} in secciones["Vende 24/7 en WhatsApp"]


def test_la_carpeta_se_elige_al_subir_solo_en_los_cursos_con_opciones(aula):
    c = leccion(aula, curso="Vende 24/7 en WhatsApp", numero=1, seccion=GRANDES)
    assert c["seccion"] == GRANDES and c["aula"] is None
    assert leccion(aula, curso="Vende 24/7 en WhatsApp", numero=2)["seccion"] is None, "sin elegir: la raíz"
    for curso, seccion in (("Vende 24/7 en WhatsApp", "otra-carpeta"),
                           ("Prompting", GRANDES),         # Prompting va a su sección fija
                           ("Vende 24/7 en WhatsApp", "")):
        r = aula.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": 9, "titulo": "X",
                                             "origen": "archivo", "curso": curso, "seccion": seccion})
        assert r.status_code == 422 and codigo(r) == "seccion_invalida", (curso, seccion)
    r = aula.cliente.post(PREFIJO, json={"clave": str(uuid.uuid4()), "numero": 9, "titulo": "X",
                                         "origen": "archivo", "seccion": GRANDES})
    assert r.status_code == 422 and codigo(r) == "seccion_invalida", "una clase de S1 no va al Aula"


def test_la_sustituta_hereda_la_carpeta_de_la_vieja(aula, d):
    vieja = publicada(aula, d, curso="Vende 24/7 en WhatsApp", numero=7, seccion=GRANDES)
    r = aula.cliente.post(f"{PREFIJO}/{vieja['id']}/sustituir", json={"clave": str(uuid.uuid4())})
    assert r.status_code == 201 and r.json()["clase"]["seccion"] == GRANDES


def test_retirar_despublica_del_aula_solo_si_el_os_creo_la_pagina(aula, d):
    con = publicada(aula, d, numero=8)
    d._cambiar(con["id"], cambios={"aula": {"pagina": "pag1", "estado": "publicada"}})
    sin = publicada(aula, d, numero=9)
    pasos = {}
    for c in (con, sin):
        r = aula.cliente.post(f"{PREFIJO}/{c['id']}/retirar", json={"titulo": c["titulo"]})
        assert r.status_code == 202, r.text
        pasos[c["id"]] = {p["paso"]: p["estado"] for p in r.json()["clase"]["operacion"]["pasos"]}
    assert pasos[con["id"]]["retirar_aula"] == "pendiente"
    assert pasos[sin["id"]]["retirar_aula"] == "omitido"


def test_un_curso_sin_lugar_en_el_aula_no_se_procesa_antes_de_pagar(aula, d, monkeypatch):
    monkeypatch.setenv("GRABACIONES_COLA_URL", COLA)
    r = aula.cliente.post(f"{PREFIJO}/familias", json={"familia": "Automatizaciones",
                                                       "curso": "Curso sin lugar"})
    assert r.status_code == 200, r.text
    c = subida_medida(aula, curso="Curso sin lugar")
    for cuerpo in ({"confirmar": False}, {"confirmar": True, "costo_visto_usd": 0.0}):
        r = aula.cliente.post(f"{PREFIJO}/{c['id']}/procesar", json=cuerpo)
        assert r.status_code == 409 and codigo(r) == "curso_sin_aula", cuerpo
    assert aula.cliente.get(f"{PREFIJO}/{c['id']}").json()["clase"]["estado"] == "subido"
