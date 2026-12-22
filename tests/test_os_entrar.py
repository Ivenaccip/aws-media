"""OS·40 — entrar al OS: buscarse, pedir un código por Resend, crear la contraseña o entrar con ella.

Lo que se fija:
  - `pipeline/entrar.py`: cómo se compara un nombre, qué se enseña («Ana L.» y el mes, nunca el
    correo), quién aparece y quién puede crear cuenta, la regla de la contraseña, a quién se le
    manda el código (prod: todos; dev: lista blanca; sin configurar: nadie) y el correo de Resend.
  - `server/os_entrar_api.py`: las cuatro rutas públicas, sus límites (por IP, por persona, del
    día), el código (solo su HMAC guardado, 10 minutos, 5 intentos) y la cuenta en Cognito (se crea
    sin el correo de Cognito, la contraseña es definitiva, se cierran otras sesiones al cambiarla).
  - Ni el correo, ni el código, ni la contraseña llegan a las respuestas de búsqueda ni al log.

Cognito es un falso en memoria (moto no trae Cognito sin `joserfc`); DynamoDB es el de moto.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from pipeline import db
from pipeline import entrar as en
from pipeline.dynamo import entrar as dyn
from pipeline.dynamo import skool_eventos as sk
from server import auth, os_entrar_api as api

UTC = timezone.utc
SAL = "sal-de-prueba-0123456789abcdef"
POOL, CLIENTE = "us-east-1_prueba", "cliente-web"
V1, V2 = "2026-11-20T10:00:00+00:00", "2026-12-16T10:00:00+00:00"
CLAVE = "Nueva#Clave2026"
PRE = "/api/os/entrar"


# ---------------------------------------------------------------------------
# Cognito falso

class ErrorCognito(Exception):
    def __init__(self, codigo: str, mensaje: str = ""):
        super().__init__(codigo)
        self.response = {"Error": {"Code": codigo, "Message": mensaje}}


class CognitoFalso:
    def __init__(self):
        self.cuentas: dict[str, dict] = {}
        self.llamadas: list[tuple] = []
        self.rechazar_clave = False
        self.fallar_auth: Exception | None = None

    def agregar(self, correo, *, estado="CONFIRMED", clave=None, habilitada=True):
        sub = f"sub-{len(self.cuentas) + 1}"
        self.cuentas[correo] = {"sub": sub, "estado": estado, "clave": clave, "habilitada": habilitada}
        return sub

    def admin_get_user(self, UserPoolId, Username):
        assert UserPoolId == POOL
        c = self.cuentas.get(Username)
        if not c:
            raise ErrorCognito("UserNotFoundException", "User does not exist.")
        return {"Username": c["sub"], "UserStatus": c["estado"], "Enabled": c["habilitada"],
                "UserAttributes": [{"Name": "sub", "Value": c["sub"]}, {"Name": "email", "Value": Username}]}

    def admin_create_user(self, UserPoolId, Username, MessageAction=None, UserAttributes=(), **kw):
        assert UserPoolId == POOL
        self.llamadas.append(("crear", Username, MessageAction, tuple(sorted(
            (a["Name"], a["Value"]) for a in UserAttributes)), tuple(sorted(kw))))
        if Username in self.cuentas:
            raise ErrorCognito("UsernameExistsException")
        sub = self.agregar(Username, estado="FORCE_CHANGE_PASSWORD")
        return {"User": {"Username": sub, "Attributes": [{"Name": "sub", "Value": sub}]}}

    def admin_set_user_password(self, UserPoolId, Username, Password, Permanent):
        self.llamadas.append(("clave", Username, Permanent))
        if self.rechazar_clave:
            raise ErrorCognito("InvalidPasswordException", "Password did not conform with policy")
        c = self.cuentas[Username]
        c["clave"], c["estado"] = Password, ("CONFIRMED" if Permanent else "FORCE_CHANGE_PASSWORD")

    def admin_initiate_auth(self, UserPoolId, ClientId, AuthFlow, AuthParameters):
        assert (UserPoolId, ClientId, AuthFlow) == (POOL, CLIENTE, "ADMIN_USER_PASSWORD_AUTH")
        self.llamadas.append(("entrar", AuthParameters["USERNAME"]))
        if self.fallar_auth:
            raise self.fallar_auth
        c = self.cuentas.get(AuthParameters["USERNAME"])
        if not c:
            raise ErrorCognito("UserNotFoundException", "User does not exist.")
        if not c["habilitada"]:
            raise ErrorCognito("NotAuthorizedException", "User is disabled.")
        if c["clave"] != AuthParameters["PASSWORD"]:
            raise ErrorCognito("NotAuthorizedException", "Incorrect username or password.")
        if c["estado"] == "FORCE_CHANGE_PASSWORD":
            return {"ChallengeName": "NEW_PASSWORD_REQUIRED", "Session": "s"}
        return {"AuthenticationResult": {"IdToken": "id." + c["sub"], "AccessToken": "acceso",
                                         "RefreshToken": "refresco", "ExpiresIn": 3600,
                                         "TokenType": "Bearer"}}

    def admin_user_global_sign_out(self, UserPoolId, Username):
        self.llamadas.append(("cerrar_sesiones", Username))


# ---------------------------------------------------------------------------
# el mundo

@pytest.fixture(autouse=True)
def _sin_cache():
    dyn.olvidar_cache()
    yield
    dyn.olvidar_cache()


@pytest.fixture
def mundo(os_dynamo, monkeypatch):
    os_dynamo.reloj("2026-12-17 18:00:00+00")
    for var, valor in {"AUTOMATIZA_SAL_IP": SAL, "COGNITO_POOL_ID": POOL,
                       "COGNITO_CLIENT_ID": CLIENTE, "ENTRAR_A_TODOS": "1",
                       "RESEND_API_KEY": "re_prueba"}.items():
        monkeypatch.setenv(var, valor)
    for var in ("ENTRAR_PERMITIDOS", "ENTRAR_TOPE_DIA", "RESEND_REMITENTE"):
        monkeypatch.delenv(var, raising=False)
    cognito = CognitoFalso()
    monkeypatch.setattr(api, "_cognito", lambda: (cognito, POOL, CLIENTE))
    enviados: list[tuple[str, str]] = []
    monkeypatch.setattr(en, "mandar_codigo", lambda correo, codigo: enviados.append((correo, codigo)))

    def verificar(token):
        raise AssertionError("las rutas de entrar no piden token")
    monkeypatch.setattr(auth, "verificar", verificar)
    from server.app import app
    os_dynamo.cognito, os_dynamo.enviados = cognito, enviados
    os_dynamo.app = TestClient(app)
    return os_dynamo


def _fila(correo, nombre, **kw):
    fila = {"correo": correo, "nombre": nombre, "plan": "anual", "categoria": "anual",
            "precio": "$197", "ingreso": "2026-10-03T00:00:00+00:00", "estado": "ok"}
    fila.update(kw)
    return fila


def _export(*filas, visto=V2):
    db.invitaciones_guardar_miembros(list(filas), visto)
    dyn.olvidar_cache()


def _marcar(m, correo, **campos):
    m.tabla("miembros").update_item(
        Key={"pk": correo, "sk": "MIEMBRO"},
        UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in campos),
        ExpressionAttributeNames={f"#{k}": k for k in campos},
        ExpressionAttributeValues={f":{k}": v for k, v in campos.items()})
    dyn.olvidar_cache()


def _post(m, ruta, cuerpo, **kw):
    return m.app.post(PRE + ruta, json=cuerpo, **kw)


def _ref(correo):
    return en.ref_de(correo, SAL)


def _codigo_vivo(correo):
    return dyn.codigo_vivo(en.huella_de(correo, SAL))


# ===========================================================================
# pipeline/entrar.py

@pytest.mark.parametrize("consulta, nombre, sale", [
    ("ana lo", "Ana López Ruiz", True),
    ("lopez ana", "Ana López Ruiz", True),
    ("ANA LÓPEZ", "ana lopez", True),
    ("ruiz", "Ana López Ruiz", True),
    ("na", "Ana", False),
    ("ana ana", "Ana López", False),          # una palabra del nombre no cuenta dos veces
    ("ana pe", "Ana López", False),
])
def test_coincide_por_principio_de_cada_palabra(consulta, nombre, sale):
    assert en.coincide(consulta, nombre) is sale


@pytest.mark.parametrize("nombre, corto", [
    ("Ana López", "Ana L."), ("María José Pérez", "María José P."), ("Ana", "Ana"),
    ("  ana   lópez ", "ana L."), ("", ""), (None, ""),
])
def test_nombre_corto_solo_lleva_la_inicial_del_apellido(nombre, corto):
    assert en.nombre_corto(nombre) == corto


@pytest.mark.parametrize("clave, bien", [
    ("Nueva#Clave2026", True), ("corta#1A", True), ("Corta#1", False), ("sinsimbolo1A", False),
    ("Contraseña1A", False), ("Mi clave 1A", True),
    ("SIN#MINUSCULA1", False), ("sin#mayuscula1", False), ("Sin#Numero", False),
    (" Espacio#1a", False), ("Espacio#1a ", False), ("", False), (None, False),
])
def test_la_clave_sigue_la_regla_de_fabrica_de_cognito(clave, bien):
    assert (en.revisar_clave(clave) is None) is bien


def test_lo_que_le_falta_a_la_clave_se_dice_en_espanol():
    assert en.revisar_clave("abcdefgh") == ("A tu contraseña le falta una mayúscula, un número y "
                                           "un símbolo (como ! o #).")


@pytest.mark.parametrize("texto, limpio", [
    ("123456", "123456"), ("123 456", "123456"), ("123-456", "123456"), ("12345", None),
    ("1234567", None), ("abcdef", None), (123456, None), (None, None),
])
def test_el_codigo_se_limpia(texto, limpio):
    assert en.limpiar_codigo(texto) == limpio


def test_el_ref_no_lleva_el_correo_y_depende_de_la_sal():
    r = en.ref_de("Ana@X.com", SAL)
    assert r == en.ref_de("ana@x.com", SAL) and len(r) == 24
    assert "ana" not in r and r != en.ref_de("ana@x.com", "otra-sal")
    assert en.huella_de("ana@x.com", SAL) != r


def test_el_codigo_guardado_es_un_hmac_y_se_compara_en_tiempo_constante():
    h = en.hash_codigo("123456", "ana@x.com", SAL)
    assert "123456" not in h
    assert en.codigo_valido("123456", "ANA@x.com", SAL, h)
    assert not en.codigo_valido("123457", "ana@x.com", SAL, h)
    assert not en.codigo_valido("123456", "otra@x.com", SAL, h)


def test_a_quien_se_le_manda(monkeypatch):
    monkeypatch.delenv("ENTRAR_A_TODOS", raising=False)
    monkeypatch.delenv("ENTRAR_PERMITIDOS", raising=False)
    assert en.a_quien() == "nadie" and not en.se_le_puede_mandar("ana@x.com")
    monkeypatch.setenv("ENTRAR_PERMITIDOS", "dueno@x.com,dueno+")
    assert en.a_quien() == "lista"
    assert en.se_le_puede_mandar("dueno+prueba@x.com") and en.se_le_puede_mandar("DUENO@x.com")
    assert not en.se_le_puede_mandar("ana@x.com")
    monkeypatch.setenv("ENTRAR_A_TODOS", "1")
    assert en.a_quien() == "todos" and en.se_le_puede_mandar("ana@x.com")


def test_el_tope_del_dia(monkeypatch):
    monkeypatch.delenv("ENTRAR_TOPE_DIA", raising=False)
    assert en.tope_del_dia() == 90
    monkeypatch.setenv("ENTRAR_TOPE_DIA", "40")
    assert en.tope_del_dia() == 40
    monkeypatch.setenv("ENTRAR_TOPE_DIA", "basura")
    assert en.tope_del_dia() == 90


class _Respuesta:
    def __init__(self, estado):
        self.status_code = estado


class _Http:
    def __init__(self, estado=200, error=None):
        self.estado, self.error, self.peticiones = estado, error, []

    def post(self, url, json, headers, timeout):
        self.peticiones.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        if self.error:
            raise self.error
        return _Respuesta(self.estado)


def test_el_correo_sale_por_resend_desde_hola(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_prueba")
    monkeypatch.setenv("ENTRAR_A_TODOS", "1")
    monkeypatch.delenv("RESEND_REMITENTE", raising=False)
    http = _Http()
    en.mandar_codigo("ana@x.com", "123456", cliente=http)
    p = http.peticiones[0]
    assert p["url"] == "https://api.resend.com/emails"
    assert p["headers"]["Authorization"] == "Bearer re_prueba"
    assert p["json"]["from"] == "Irremplazables <hola@irremplazables.xyz>"
    assert p["json"]["to"] == ["ana@x.com"]
    assert p["json"]["subject"] == "123456 es tu código para entrar a Irremplazables"
    assert "123456" in p["json"]["text"] and "123456" in p["json"]["html"]
    assert "10 minutos" in p["json"]["text"]


def test_fuera_de_prod_el_asunto_dice_dev(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_prueba")
    monkeypatch.delenv("ENTRAR_A_TODOS", raising=False)
    monkeypatch.setenv("ENTRAR_PERMITIDOS", "dueno+")
    http = _Http()
    en.mandar_codigo("dueno+1@x.com", "123456", cliente=http)
    assert http.peticiones[0]["json"]["subject"].startswith("[dev] ")


@pytest.mark.parametrize("estado, error, lanza", [
    (429, None, en.SinCupo), (422, None, en.FalloEnvio), (500, None, en.FalloEnvio),
    (200, TimeoutError("lento"), en.FalloEnvio),
])
def test_los_errores_de_resend(monkeypatch, estado, error, lanza):
    monkeypatch.setenv("RESEND_API_KEY", "re_prueba")
    with pytest.raises(lanza):
        en.mandar_codigo("ana@x.com", "123456", cliente=_Http(estado, error))


def test_sin_clave_de_resend_no_se_intenta(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    http = _Http()
    with pytest.raises(en.SinConfig):
        en.mandar_codigo("ana@x.com", "123456", cliente=http)
    assert http.peticiones == []


# ===========================================================================
# buscar

def test_buscar_por_nombre_ensena_lo_minimo(mundo):
    _export(_fila("ana@x.com", "Ana López Ruiz"), _fila("beto@x.com", "Beto Gómez"))
    r = _post(mundo, "/buscar", {"texto": "ana lo"})
    assert r.status_code == 200, r.text
    assert r.json() == {"resultados": [{"ref": _ref("ana@x.com"), "nombre": "Ana López R.",
                                        "desde": "2026-10"}], "mas": False}
    assert "ana@x.com" not in r.text and "x.com" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_buscar_por_correo_es_exacto_y_sin_importar_mayusculas(mundo):
    _export(_fila("ana@x.com", "Ana López"), _fila("ana2@x.com", "Ana Pérez"))
    r = _post(mundo, "/buscar", {"texto": "  ANA@X.com "})
    assert [x["ref"] for x in r.json()["resultados"]] == [_ref("ana@x.com")]
    assert _post(mundo, "/buscar", {"texto": "ana@x.co"}).json()["resultados"] == []


def test_buscar_pide_tres_letras(mundo):
    r = _post(mundo, "/buscar", {"texto": "a b"})
    assert r.status_code == 400 and r.json()["detail"]["codigo"] == "texto_corto"


def test_buscar_sin_resultados_dice_que_espere_si_acaba_de_entrar(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    r = _post(mundo, "/buscar", {"texto": "zoila"})
    assert r.status_code == 200 and r.json()["resultados"] == []
    assert "espera unos minutos" in r.json()["texto"]


def test_buscar_corta_en_cinco_y_avisa_que_hay_mas(mundo):
    _export(*[_fila(f"ana{i}@x.com", f"Ana Persona{i}") for i in range(7)], _fila("z@x.com", "Ana"))
    r = _post(mundo, "/buscar", {"texto": "ana"}).json()
    assert len(r["resultados"]) == 5 and r["mas"] is True
    assert r["resultados"][0]["nombre"] == "Ana", "el nombre exacto va primero"


def test_quien_aparece(mundo):
    _export(_fila("vieja@x.com", "Ana Vieja"), visto=V1)                 # solo en un export viejo
    _export(_fila("ana@x.com", "Ana Activa"), _fila("exc@x.com", "Ana Excluida", estado="excluido"),
            _fila("sus@x.com", "Ana Suspendida"), _fila("fue@x.com", "Ana Sefue"),
            _fila("fuecta@x.com", "Ana Seconcuenta"), _fila("rev@x.com", "Ana Revisar", estado="revisar"))
    _marcar(mundo, "sus@x.com", suspendido_en="2026-12-16 10:00:00.000000", sub="s1")
    _marcar(mundo, "fue@x.com", skool_se_fue="2026-12-16 12:00:00.000000")
    _marcar(mundo, "fuecta@x.com", skool_se_fue="2026-12-16 12:00:00.000000", sub="s2")
    sk.alta("nueva@x.com", datetime(2026, 12, 17, 17, 0, tzinfo=UTC), nombre="Ana Stickyhive")
    dyn.olvidar_cache()
    nombres = {x["nombre"] for x in _post(mundo, "/buscar", {"texto": "ana"}).json()["resultados"]}
    assert nombres == {"Ana A.", "Ana S.", "Ana R."}, nombres
    # «Ana S.» son dos: la que se fue pero tiene cuenta (el admin decide) y la de StickyHive
    refs = {x["ref"] for x in _post(mundo, "/buscar", {"texto": "ana s"}).json()["resultados"]}
    assert refs == {_ref("fuecta@x.com"), _ref("nueva@x.com")}


def test_la_de_stickyhive_sin_plan_aparece_con_su_mes(mundo):
    _export(_fila("otra@x.com", "Otra Persona"))
    sk.alta("nueva@x.com", datetime(2026, 12, 17, 17, 0, tzinfo=UTC), nombre="Lupita Nueva")
    dyn.olvidar_cache()
    r = _post(mundo, "/buscar", {"texto": "lupita"}).json()
    assert r["resultados"] == [{"ref": _ref("nueva@x.com"), "nombre": "Lupita N.", "desde": "2026-12"}]


# ===========================================================================
# el código y la contraseña nueva: cuenta nueva

def _pedir(m, correo):
    return _post(m, "/codigo", {"ref": _ref(correo)})


def _ultimo_codigo(m):
    return m.enviados[-1][1]


def test_cuenta_nueva_de_punta_a_punta(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 200, r.text
    assert r.json() == {"estado": "enviado", "minutos": 10}
    assert mundo.enviados and mundo.enviados[0][0] == "ana@x.com"
    codigo = _ultimo_codigo(mundo)
    vivo = _codigo_vivo("ana@x.com")
    assert codigo not in json.dumps(vivo, default=str) and vivo["intentos"] == 0
    assert vivo["vence"] == "2026-12-17 18:10:00.000000"

    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": codigo, "clave": CLAVE})
    assert r.status_code == 200, r.text
    assert r.json() == {"estado": "listo", "tokens": {
        "id_token": "id.sub-1", "access_token": "acceso", "refresh_token": "refresco",
        "expires_in": 3600, "token_type": "Bearer"}}
    crear = [c for c in mundo.cognito.llamadas if c[0] == "crear"]
    assert crear == [("crear", "ana@x.com", "SUPPRESS",
                      (("email", "ana@x.com"), ("email_verified", "true")), ())], \
        "sin el correo de Cognito y sin DesiredDeliveryMediums"
    assert ("clave", "ana@x.com", True) in mundo.cognito.llamadas
    assert ("cerrar_sesiones", "ana@x.com") not in mundo.cognito.llamadas, "era cuenta nueva"
    assert mundo.cognito.cuentas["ana@x.com"]["estado"] == "CONFIRMED"
    fila = mundo.tabla("miembros").get_item(Key={"pk": "ana@x.com", "sk": "MIEMBRO"})["Item"]
    assert fila["sub"] == "sub-1", "OS·78: el sub queda anotado desde ya"
    assert _codigo_vivo("ana@x.com") is None, "el código se gasta"
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": codigo, "clave": CLAVE})
    assert r.status_code == 410 and r.json()["detail"]["codigo"] == "codigo_vencido"


def test_la_de_stickyhive_sin_plan_puede_crear_su_cuenta(mundo):
    _export(_fila("otra@x.com", "Otra Persona"))
    sk.alta("nueva@x.com", datetime(2026, 12, 17, 17, 0, tzinfo=UTC), nombre="Lupita Nueva")
    dyn.olvidar_cache()
    assert _pedir(mundo, "nueva@x.com").status_code == 200
    r = _post(mundo, "/nueva-clave", {"ref": _ref("nueva@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": CLAVE})
    assert r.status_code == 200 and r.json()["estado"] == "listo"


def test_el_codigo_acepta_espacios_y_guion(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    c = _ultimo_codigo(mundo)
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": f"{c[:3]} {c[3:]}",
                                      "clave": CLAVE})
    assert r.status_code == 200, r.text


def test_codigo_incorrecto_cuenta_intentos_y_al_quinto_se_borra(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    bueno = _ultimo_codigo(mundo)
    malo = "000000" if bueno != "000000" else "111111"
    for quedan in (4, 3, 2, 1):
        r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": malo, "clave": CLAVE})
        assert r.status_code == 401 and r.json()["detail"]["intentos_restantes"] == quedan
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": malo, "clave": CLAVE})
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "sin_intentos"
    assert _codigo_vivo("ana@x.com") is None
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": bueno, "clave": CLAVE})
    assert r.status_code == 410, "ni el bueno sirve ya"
    assert not [c for c in mundo.cognito.llamadas if c[0] in ("crear", "clave")]


def test_el_codigo_vence_a_los_diez_minutos(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    mundo.reloj("2026-12-17 18:10:01+00")
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": CLAVE})
    assert r.status_code == 410 and r.json()["detail"]["codigo"] == "codigo_vencido"


def test_clave_debil_no_gasta_el_codigo_ni_un_intento(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": "debil"})
    assert r.status_code == 400 and r.json()["detail"]["codigo"] == "clave_debil"
    assert r.json()["detail"]["campo"] == "clave" and "8 caracteres" in r.json()["detail"]["texto"]
    assert _codigo_vivo("ana@x.com")["intentos"] == 0


def test_si_cognito_rechaza_la_clave_el_codigo_sigue_sirviendo(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    c = _ultimo_codigo(mundo)
    mundo.cognito.rechazar_clave = True
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": c, "clave": CLAVE})
    assert r.status_code == 400 and r.json()["detail"]["codigo"] == "clave_debil"
    mundo.cognito.rechazar_clave = False
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": c, "clave": CLAVE + "x"})
    assert r.status_code == 200, r.text


def test_si_no_puede_entrar_sola_la_clave_ya_quedo(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    mundo.cognito.fallar_auth = ErrorCognito("InvalidParameterException", "Auth flow not enabled")
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": CLAVE})
    assert r.status_code == 200 and r.json() == {"estado": "clave_creada"}
    assert mundo.cognito.cuentas["ana@x.com"]["clave"] == CLAVE


# ===========================================================================
# el código: cuentas que ya existen

def test_quien_ya_entro_cambia_su_clave_y_se_cierran_sus_otras_sesiones(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", estado="CONFIRMED", clave="Vieja#Clave1")
    _pedir(mundo, "ana@x.com")
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": CLAVE})
    assert r.status_code == 200 and r.json()["estado"] == "listo"
    assert not [c for c in mundo.cognito.llamadas if c[0] == "crear"]
    assert ("cerrar_sesiones", "ana@x.com") in mundo.cognito.llamadas
    assert mundo.cognito.cuentas["ana@x.com"]["clave"] == CLAVE


def test_la_invitada_que_nunca_entro_crea_su_clave_sin_la_provisional(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", estado="FORCE_CHANGE_PASSWORD", clave="Provisional#1")
    _pedir(mundo, "ana@x.com")
    r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": _ultimo_codigo(mundo),
                                      "clave": CLAVE})
    assert r.status_code == 200 and r.json()["estado"] == "listo"
    assert mundo.cognito.cuentas["ana@x.com"]["estado"] == "CONFIRMED"
    assert ("cerrar_sesiones", "ana@x.com") not in mundo.cognito.llamadas


def test_cuenta_deshabilitada_no_recibe_codigo(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", habilitada=False)
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "sin_acceso"
    assert mundo.enviados == []


def test_en_revision_sin_cuenta_no_recibe_codigo_pero_con_cuenta_si(mundo):
    _export(_fila("rev@x.com", "Rita Revisar", estado="revisar"),
            _fila("rev2@x.com", "Rosa Revisar", estado="revisar"))
    r = _pedir(mundo, "rev@x.com")
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "en_revision"
    mundo.cognito.agregar("rev2@x.com")
    assert _pedir(mundo, "rev2@x.com").status_code == 200


def test_con_sub_pero_fuera_de_skool_y_sin_cuenta_no_crea_cuenta(mundo):
    _export(_fila("fue@x.com", "Ana Sefue"))
    _marcar(mundo, "fue@x.com", skool_se_fue="2026-12-16 12:00:00.000000", sub="s-viejo")
    r = _pedir(mundo, "fue@x.com")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "sin_acceso"


def test_ref_que_no_existe_es_404(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    r = _post(mundo, "/codigo", {"ref": "0" * 24})
    assert r.status_code == 404 and r.json()["detail"]["codigo"] == "no_encontrado"


def test_suspendida_no_se_encuentra_por_ref(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com")
    _marcar(mundo, "ana@x.com", suspendido_en="2026-12-17 10:00:00.000000")
    assert _pedir(mundo, "ana@x.com").status_code == 404
    assert _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": "x"}).status_code == 404


# ===========================================================================
# los topes del código

def test_un_codigo_por_minuto(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    assert _pedir(mundo, "ana@x.com").status_code == 200
    mundo.reloj("2026-12-17 18:00:30+00")
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "espera"
    assert r.json()["detail"]["segundos"] == 31
    mundo.reloj("2026-12-17 18:01:01+00")
    assert _pedir(mundo, "ana@x.com").status_code == 200
    assert len(mundo.enviados) == 2


def test_pedir_otro_codigo_invalida_el_anterior(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    _pedir(mundo, "ana@x.com")
    primero = _ultimo_codigo(mundo)
    mundo.reloj("2026-12-17 18:02:00+00")
    _pedir(mundo, "ana@x.com")
    if _ultimo_codigo(mundo) != primero:
        r = _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": primero, "clave": CLAVE})
        assert r.status_code == 401


def test_tres_codigos_al_dia_por_persona(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    for minuto in (0, 2, 4):
        mundo.reloj(f"2026-12-17 18:0{minuto}:00+00")
        assert _pedir(mundo, "ana@x.com").status_code == 200
    mundo.reloj("2026-12-17 18:06:00+00")
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite_persona"
    mundo.reloj("2026-12-18 00:00:01+00")
    assert _pedir(mundo, "ana@x.com").status_code == 200, "al día siguiente sí"


def test_el_tope_del_dia_para_todos(mundo, monkeypatch):
    monkeypatch.setenv("ENTRAR_TOPE_DIA", "1")
    _export(_fila("ana@x.com", "Ana López"), _fila("beto@x.com", "Beto Gómez"))
    assert _pedir(mundo, "ana@x.com").status_code == 200
    r = _pedir(mundo, "beto@x.com")
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "sin_cupo"
    assert len(mundo.enviados) == 1


def test_si_resend_falla_no_cuenta_y_se_puede_pedir_otra_vez(mundo, monkeypatch):
    _export(_fila("ana@x.com", "Ana López"))

    def falla(correo, codigo):
        raise en.FalloEnvio("500")
    monkeypatch.setattr(en, "mandar_codigo", falla)
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"
    assert _codigo_vivo("ana@x.com") is None
    dia = "2026-12-17"
    total = mundo.tabla("sistema").get_item(Key={"pk": dyn.PK_TOTAL, "sk": dia})["Item"]
    assert int(total["n"]) == 0, "lo que Resend no aceptó no cuenta para el tope"
    monkeypatch.setattr(en, "mandar_codigo", lambda correo, codigo: mundo.enviados.append((correo, codigo)))
    assert _pedir(mundo, "ana@x.com").status_code == 200, "sin esperar el minuto"


def test_resend_sin_cupo_es_429(mundo, monkeypatch):
    _export(_fila("ana@x.com", "Ana López"))

    def sin_cupo(correo, codigo):
        raise en.SinCupo("429")
    monkeypatch.setattr(en, "mandar_codigo", sin_cupo)
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "sin_cupo"


def test_fuera_de_prod_solo_la_lista_blanca(mundo, monkeypatch):
    monkeypatch.delenv("ENTRAR_A_TODOS")
    monkeypatch.setenv("ENTRAR_PERMITIDOS", "dueno+")
    _export(_fila("ana@x.com", "Ana López"), _fila("dueno+1@x.com", "Dueño Prueba"))
    r = _pedir(mundo, "ana@x.com")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "solo_lista_blanca"
    assert _pedir(mundo, "dueno+1@x.com").status_code == 200
    assert [c for c, _ in mundo.enviados] == ["dueno+1@x.com"]


def test_sin_configurar_a_quien_no_se_le_manda_a_nadie(mundo, monkeypatch):
    monkeypatch.delenv("ENTRAR_A_TODOS")
    _export(_fila("ana@x.com", "Ana López"))
    assert _pedir(mundo, "ana@x.com").status_code == 403
    assert mundo.enviados == []


# ===========================================================================
# entrar con la contraseña

def test_entrar_con_la_clave(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", clave=CLAVE)
    r = _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": CLAVE})
    assert r.status_code == 200 and r.json()["tokens"]["id_token"] == "id.sub-1"
    assert r.json()["tokens"]["refresh_token"] == "refresco"


@pytest.mark.parametrize("preparar, clave, estado, codigo", [
    (lambda c: c.agregar("ana@x.com", clave=CLAVE), "Otra#Clave1", 401, "clave_incorrecta"),
    (lambda c: c.agregar("ana@x.com", estado="FORCE_CHANGE_PASSWORD", clave="Prov#1234"),
     "Prov#1234", 409, "sin_clave"),
    (lambda c: None, "Lo#que1sea", 409, "sin_clave"),
    (lambda c: c.agregar("ana@x.com", clave=CLAVE, habilitada=False), CLAVE, 403, "sin_acceso"),
])
def test_entrar_con_la_clave_errores(mundo, preparar, clave, estado, codigo):
    _export(_fila("ana@x.com", "Ana López"))
    preparar(mundo.cognito)
    r = _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": clave})
    assert r.status_code == estado and r.json()["detail"]["codigo"] == codigo


def test_demasiados_intentos_de_clave_en_cognito(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", clave=CLAVE)
    mundo.cognito.fallar_auth = ErrorCognito("NotAuthorizedException", "Password attempts exceeded")
    r = _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": CLAVE})
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "bloqueada"


def test_otro_error_de_cognito_es_503(mundo):
    _export(_fila("ana@x.com", "Ana López"))
    mundo.cognito.agregar("ana@x.com", clave=CLAVE)
    mundo.cognito.fallar_auth = ErrorCognito("InternalErrorException", "ana@x.com algo")
    r = _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": CLAVE})
    assert r.status_code == 503 and "ana@x.com" not in r.text


# ===========================================================================
# lo común: límites, cuerpo, disponibilidad, rutas públicas, log

def test_limite_por_ip(mundo, monkeypatch):
    monkeypatch.setitem(api.TOPES_IP, "buscar", 2)
    _export(_fila("ana@x.com", "Ana López"))
    assert _post(mundo, "/buscar", {"texto": "ana"}).status_code == 200
    assert _post(mundo, "/buscar", {"texto": "ana"}).status_code == 200
    r = _post(mundo, "/buscar", {"texto": "ana"})
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite"
    assert _pedir(mundo, "ana@x.com").status_code == 200, "cada ruta lleva su propio contador"


@pytest.mark.parametrize("contenido, tipo", [
    (b'{"texto": "ana"}', "text/plain"),
    (b'{"texto": "ana"}', "text/plain; x=application/json"),
    (b"no es json", "application/json"),
    (b'["ana"]', "application/json"),
    (b'{"texto": "' + b"a" * 3000 + b'"}', "application/json"),
    (b'{"texto": 5}', "application/json"),
])
def test_solo_json_chico_y_bien_formado(mundo, contenido, tipo):
    r = mundo.app.post(PRE + "/buscar", content=contenido, headers={"Content-Type": tipo})
    assert r.status_code == 400 and r.json()["detail"]["codigo"] == "cuerpo_invalido"


@pytest.mark.parametrize("quitar", ["AUTOMATIZA_SAL_IP", "COGNITO_POOL_ID", "COGNITO_CLIENT_ID", "OS_BACKEND"])
def test_sin_lo_necesario_es_503(mundo, monkeypatch, quitar):
    monkeypatch.delenv(quitar)
    r = _post(mundo, "/buscar", {"texto": "ana"})
    assert r.status_code == 503 and r.json()["detail"]["codigo"] == "no_disponible"


def test_si_dynamo_falla_es_503_sin_datos_en_el_log(mundo, monkeypatch, caplog):
    def revienta():
        raise RuntimeError("ana@x.com no se pudo")
    monkeypatch.setattr(dyn, "miembros_y_vigente", revienta)
    with caplog.at_level(logging.INFO):
        r = _post(mundo, "/buscar", {"texto": "ana"})
    assert r.status_code == 503 and "ana@x.com" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_las_cuatro_rutas_son_publicas_y_lo_demas_de_os_no():
    for ruta in api.RUTAS:
        assert ruta in auth.RUTAS_PUBLICAS
        assert not auth.es_publica(ruta)
    assert not any(r.startswith("/api/os/") and r not in api.RUTAS for r in auth.RUTAS_PUBLICAS)


def test_las_rutas_existen_en_la_app():
    from server.app import app
    caminos = set(app.openapi()["paths"])
    assert set(api.RUTAS) <= caminos


def test_con_cognito_encendido_el_avance_sigue_pidiendo_sesion(mundo):
    r = mundo.app.get("/api/os/avance")
    assert r.status_code == 401


def test_ni_correo_ni_codigo_ni_clave_en_el_log(mundo, caplog):
    _export(_fila("ana@x.com", "Ana López"))
    with caplog.at_level(logging.DEBUG):
        _post(mundo, "/buscar", {"texto": "ana"})
        _pedir(mundo, "ana@x.com")
        codigo = _ultimo_codigo(mundo)
        _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": "999999" if codigo != "999999" else "888888", "clave": CLAVE})
        _post(mundo, "/nueva-clave", {"ref": _ref("ana@x.com"), "codigo": codigo, "clave": CLAVE})
        _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": CLAVE})
        _post(mundo, "/clave", {"ref": _ref("ana@x.com"), "clave": "Mala#Clave1"})
    # botocore en DEBUG imprime cada petición a AWS entera; en Lambda el nivel es INFO. Aquí se
    # revisa todo lo NUESTRO, en cualquier nivel.
    texto = "\n".join(r.getMessage() for r in caplog.records
                      if not r.name.startswith(("botocore", "boto3", "urllib3", "moto")))
    for secreto in ("ana@x.com", codigo, CLAVE, "Mala#Clave1", "id.sub-1", "refresco"):
        assert secreto not in texto, secreto
    assert "entró" in texto and "cuenta creada" in texto


# ===========================================================================
# la infraestructura de las claves y el precio

def test_la_clave_de_resend_viaja_con_ssm_env_y_tambien_a_dev():
    from infra.entornos import DEV
    from tools import ssm_env
    assert "RESEND_API_KEY" in ssm_env.CLAVES and "ENTRAR_TOPE_DIA" in ssm_env.CLAVES
    suben, vetadas = ssm_env.filtrar(["RESEND_API_KEY", "ENTRAR_TOPE_DIA"], DEV)
    assert set(suben) == {"RESEND_API_KEY", "ENTRAR_TOPE_DIA"} and not vetadas


def test_resend_esta_en_pricing_con_su_fuente():
    from pathlib import Path
    precios = json.loads((Path(__file__).resolve().parent.parent / "tools" / "pricing.json")
                         .read_text(encoding="utf-8"))["resend"]
    assert precios["usd_por_correo"] == 0 and precios["correos_por_dia"] == 100
    assert precios["correos_por_mes"] == 3000 and precios["verified_on"] == "2026-12-14"
    assert "dueño" in precios["fuente"]
    assert not any(k.startswith("usd_por_mes") for k in precios), "el plan de pago no se inventa"
    assert en.TOPE_DIA_DEFECTO < precios["correos_por_dia"]


# --- la foto de Skool (docs/os-v4/SKOOL-FOTOS.md) ---

def test_buscar_trae_la_foto_solo_de_quien_tiene_y_solo_encendido(mundo, monkeypatch):
    import boto3

    from pipeline import skool_fotos as sf
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="fotos-prueba")
    monkeypatch.setenv("MEDIA_BUCKET", "fotos-prueba")
    sf.olvidar_cache()
    key = sf.key_nueva()
    s3.put_object(Bucket="fotos-prueba", Key=key, Body=b"\xff\xd8foto")
    _export(_fila("ana@x.com", "Ana López"), _fila("ana2@x.com", "Ana Paz"),
            _fila("ana3@x.com", "Ana Oculta"))
    _marcar(mundo, "ana@x.com", foto_key=key, foto_fuente="1", skool_uid="u1")
    _marcar(mundo, "ana3@x.com", foto_key=key, foto_fuente="1", foto_oculta=True)

    apagado = _post(mundo, "/buscar", {"texto": "ana"}).json()["resultados"]
    assert len(apagado) == 3 and all(set(x) == {"ref", "nombre", "desde"} for x in apagado)

    monkeypatch.setenv("FOTOS_BUSCADOR", "1")
    r = _post(mundo, "/buscar", {"texto": "ana"})
    por_ref = {x["ref"]: x for x in r.json()["resultados"]}
    assert por_ref[_ref("ana@x.com")]["foto"] == "data:image/jpeg;base64,/9hmb3Rv"
    assert "foto" not in por_ref[_ref("ana2@x.com")] and "foto" not in por_ref[_ref("ana3@x.com")]
    assert key not in r.text and "u1" not in r.text and "@" not in r.text
    sf.olvidar_cache()
