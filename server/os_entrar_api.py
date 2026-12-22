"""OS·40 — entrar al OS: buscarse, pedir un código, crear la contraseña o entrar con ella.

Cuatro rutas PÚBLICAS (sin token: quien las usa todavía no ha entrado), en `auth.RUTAS_PUBLICAS`:

  POST /api/os/entrar/buscar       {texto}                 → {resultados: [{ref, nombre, desde, foto?}], mas}
  POST /api/os/entrar/codigo       {ref}                   → {estado: "enviado", minutos}
  POST /api/os/entrar/clave        {ref, clave}            → {estado: "listo", tokens}
  POST /api/os/entrar/nueva-clave  {ref, codigo, clave}    → {estado: "listo", tokens}
                                                             (o {estado: "clave_creada"} sin tokens)

El qué y el porqué están en `pipeline/entrar.py`; aquí, el orden y lo que se cuida:

  - **El correo no sale nunca.** Ni en las respuestas (el `ref` es un HMAC), ni en el log (una huella
    corta), ni el código ni la contraseña.
  - **Solo JSON, con su Content-Type exacto** (como /acceso): un formulario de otro sitio no puede
    mandar esto desde el navegador de sus visitas.
  - **Límites por IP**, por ruta y por día (`TOPES_IP`), con la IP en hash (`pipeline/publico.hash_ip`).
    Sin la sal (AUTOMATIZA_SAL_IP) o sin IP no se puede contar y todo responde 503: falla cerrado.
  - **El código:** 6 números, 10 minutos, 5 intentos, uno por minuto y 3 al día por persona, y un
    tope del día para todos (el plan gratis de Resend manda 100). Se guarda solo su HMAC.
  - **La cuenta:** si no existe, se crea en Cognito SIN que Cognito mande su correo (SUPPRESS) y con
    la contraseña definitiva; si existía (provisional o ya activa), se le pone la nueva. Si ya había
    entrado antes, se cierran sus otras sesiones. El sub se anota en `miembros` (OS·78).
  - **Entrar:** `AdminInitiateAuth` con la contraseña devuelve los mismos tokens que el Hosted UI, en
    la forma de `/oauth2/token` (`id_token`, `refresh_token`…): el OS los guarda con
    `auth.guardarTokens` (static/auth.js), igual que callback.html.

Errores: `detail` = {codigo, texto, …} con el estado HTTP de `ERRORES`.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from pipeline import db
from pipeline import entrar as en
from pipeline import invitaciones as inv
from pipeline import publico as freno
from pipeline import skool_fotos
from pipeline.dynamo import base
from pipeline.dynamo import entrar as dyn
from server.acceso import ip_del_visitante

log = logging.getLogger("os_entrar")
router = APIRouter(prefix="/api/os/entrar")

RUTAS = ("/api/os/entrar/buscar", "/api/os/entrar/codigo", "/api/os/entrar/clave",
         "/api/os/entrar/nueva-clave")
LARGO_MAXIMO_CUERPO = 2048
TOPES_IP = {"buscar": 60, "codigo": 10, "clave": 20, "nueva-clave": 30}

ERRORES: dict[str, tuple[int, str]] = {
    "cuerpo_invalido": (400, "No se entendió la petición."),
    "texto_corto": (400, f"Escribe al menos {en.LARGO_MINIMO_BUSQUEDA} letras de tu nombre, o tu correo."),
    "codigo_invalido": (400, f"El código son {en.DIGITOS} números."),
    "clave_debil": (400, "Esa contraseña no sirve."),
    "no_encontrado": (404, "No te encontramos. Búscate otra vez."),
    "clave_incorrecta": (401, "Esa contraseña no es correcta."),
    "codigo_incorrecto": (401, "Ese código no es correcto."),
    "sin_acceso": (403, "Tu cuenta no tiene acceso al OS. Si crees que es un error, escríbenos en Skool."),
    "solo_lista_blanca": (403, "En este entorno de pruebas solo se mandan códigos a la lista blanca."),
    "sin_clave": (409, "Todavía no tienes contraseña. Pide tu código para crearla."),
    "en_revision": (409, "Tu registro está en revisión. Escríbenos en Skool y te ayudamos a entrar."),
    "codigo_vencido": (410, "Ese código ya venció. Pide otro."),
    "limite": (429, "Ya hiciste muchos intentos hoy. Inténtalo mañana."),
    "espera": (429, "Ya te mandamos un código hace un momento. Revisa tu correo (y spam) o pide otro en un minuto."),
    "limite_persona": (429, "Hoy ya te mandamos varios códigos. Usa el último que te llegó, o inténtalo mañana."),
    "sin_intentos": (429, "Ese código ya tuvo demasiados intentos. Pide otro."),
    "bloqueada": (429, "Demasiados intentos con esa contraseña. Espera unos minutos o pide un código."),
    "sin_cupo": (429, "Hoy ya se mandaron todos los códigos disponibles. Inténtalo mañana."),
    "no_disponible": (503, "Ahorita no se puede entrar. Inténtalo más tarde."),
}
NO_ENCONTRADO_TEXTO = ("No encontramos a nadie con ese nombre. Revisa cómo lo escribiste o búscate "
                       "por tu correo. Si acabas de entrar a la comunidad, espera unos minutos.")


def _falla(codigo: str, **extra) -> HTTPException:
    estado, texto = ERRORES[codigo]
    return HTTPException(estado, detail={"codigo": codigo, "texto": texto, **extra})


def _huella_log(correo: str) -> str:
    sal = os.getenv(freno.VAR_SAL, "")
    return en.huella_de(correo, sal)[:12]


# ---------------------------------------------------------------------------
# Cognito

def _cognito():
    """(cliente, pool, client_id). Aparte para que las pruebas pongan uno falso."""
    import boto3
    pool = os.environ["COGNITO_POOL_ID"]
    return (boto3.client("cognito-idp", region_name=pool.split("_")[0]), pool,
            os.environ["COGNITO_CLIENT_ID"])


def _codigo_error(err: Exception) -> str:
    return (getattr(err, "response", None) or {}).get("Error", {}).get("Code", type(err).__name__)


def _mensaje_error(err: Exception) -> str:
    return (getattr(err, "response", None) or {}).get("Error", {}).get("Message", "") or ""


def _cuenta(cliente, pool: str, correo: str) -> dict | None:
    """{sub, estado, habilitada}, o None si no hay cuenta. Otro error de Cognito sube tal cual."""
    try:
        u = cliente.admin_get_user(UserPoolId=pool, Username=correo)
    except Exception as err:  # noqa: BLE001
        if _codigo_error(err) == "UserNotFoundException":
            return None
        raise
    attrs = {a["Name"]: a["Value"] for a in u.get("UserAttributes", [])}
    return {"sub": attrs.get("sub"), "estado": u.get("UserStatus"), "habilitada": u.get("Enabled", True)}


def _tokens(cliente, pool: str, client_id: str, correo: str, clave: str) -> dict:
    """Entra con la contraseña. → los tokens con la forma de /oauth2/token. Los errores de Cognito
    suben tal cual (quien llama los traduce)."""
    r = cliente.admin_initiate_auth(
        UserPoolId=pool, ClientId=client_id, AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": correo, "PASSWORD": clave})
    if r.get("ChallengeName"):
        raise _Reto(r["ChallengeName"])
    a = r["AuthenticationResult"]
    return {"id_token": a["IdToken"], "access_token": a.get("AccessToken"),
            "refresh_token": a.get("RefreshToken"), "expires_in": a.get("ExpiresIn"),
            "token_type": a.get("TokenType", "Bearer")}


class _Reto(Exception):
    """Cognito pidió otro paso (NEW_PASSWORD_REQUIRED: aún tiene la clave provisional)."""


# ---------------------------------------------------------------------------
# lo común

def _disponible() -> None:
    if db.os_backend() != "dynamo" or not os.getenv("COGNITO_POOL_ID") or not os.getenv("COGNITO_CLIENT_ID"):
        raise _falla("no_disponible")
    if not os.getenv(freno.VAR_SAL):
        log.error("entrar: falta %s: cerrado", freno.VAR_SAL)
        raise _falla("no_disponible")


def _cuerpo(crudo: bytes, tipo: str) -> dict:
    esencial = tipo.split(";")[0].strip().lower()
    if len(crudo) > LARGO_MAXIMO_CUERPO or esencial != "application/json":
        raise _falla("cuerpo_invalido")
    try:
        cuerpo = json.loads(crudo)
    except (ValueError, RecursionError):
        raise _falla("cuerpo_invalido") from None
    if not isinstance(cuerpo, dict):
        raise _falla("cuerpo_invalido")
    return cuerpo


def _texto(cuerpo: dict, campo: str) -> str:
    valor = cuerpo.get(campo)
    if not isinstance(valor, str) or not valor:
        raise _falla("cuerpo_invalido", campo=campo)
    return valor


def _limite_ip(accion: str, request: Request) -> None:
    ip_hash = freno.hash_ip(ip_del_visitante(request))
    if not ip_hash:
        log.error("entrar: sin IP o sin sal: cerrado")
        raise _falla("no_disponible")
    if not dyn.sumar(dyn.pk_ip(accion, ip_hash), TOPES_IP[accion]):
        log.info("entrar: %s límite por IP", accion)
        raise _falla("limite")


def _persona(ref: str) -> tuple[dict, str | None]:
    """La fila (fresca) de quien tiene ese `ref`, y vigente_desde. 404 si ya no aparece."""
    sal = os.environ[freno.VAR_SAL]
    filas, vigente = dyn.miembros_y_vigente()
    correo = next((f.get("correo") or f["pk"] for f in filas
                   if en.ref_de(f.get("correo") or f["pk"], sal) == ref), None)
    if correo is None:
        dyn.olvidar_cache()                # quizá llegó hace segundos: se relee una vez
        filas, vigente = dyn.miembros_y_vigente()
        correo = next((f.get("correo") or f["pk"] for f in filas
                       if en.ref_de(f.get("correo") or f["pk"], sal) == ref), None)
    fila = dyn.fila_de(correo) if correo else None
    if fila is None or not en.aparece(fila, vigente):
        raise _falla("no_encontrado")
    fila["correo"] = fila.get("correo") or fila["pk"]
    return fila, vigente


async def _atender(request: Request, accion: str, hacer):
    """Lo común de las cuatro: disponible, cuerpo JSON, límite por IP, candado de identidad y
    DynamoDB caído = 503 sin datos en el log."""
    _disponible()
    cuerpo = _cuerpo(await request.body(), request.headers.get("content-type", ""))

    def correr():
        with db.camino_publico():
            _limite_ip(accion, request)
            return hacer(cuerpo)
    try:
        resultado = await run_in_threadpool(correr)
    except HTTPException:
        raise
    except Exception as err:  # noqa: BLE001 — ni el correo ni el texto del error al log
        log.error("entrar: %s falló: %s", accion, _codigo_error(err))
        raise _falla("no_disponible") from None
    return JSONResponse(resultado, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# 1. buscar

def buscar(texto: str) -> dict:
    sal = os.environ[freno.VAR_SAL]
    texto = " ".join(texto.split())[:en.LARGO_MAXIMO_BUSQUEDA]
    filas, vigente = dyn.miembros_y_vigente()
    visibles = [f for f in filas if en.aparece(f, vigente)]
    if en.es_correo(texto):
        correo = inv.normalizar_correo(texto)
        hallados = [f for f in visibles if (f.get("correo") or f["pk"]) == correo]
    else:
        if en.letras(texto) < en.LARGO_MINIMO_BUSQUEDA:
            raise _falla("texto_corto")
        hallados = [f for f in visibles if f.get("nombre") and en.coincide(texto, f["nombre"])]
        exacto = en.normal(texto)
        hallados.sort(key=lambda f: (en.normal(f["nombre"]) != exacto, en.normal(f["nombre"])))
    hallados_5 = hallados[:en.MAX_RESULTADOS]
    resultados = [{"ref": en.ref_de(f.get("correo") or f["pk"], sal),
                   "nombre": en.nombre_corto(f.get("nombre")) or "Miembro de la comunidad",
                   "desde": en.mes_de(f), **({"foto": foto} if foto else {})}
                  for f, foto in zip(hallados_5, skool_fotos.para_buscador(hallados_5))]
    salida = {"resultados": resultados, "mas": len(hallados) > en.MAX_RESULTADOS}
    if not resultados:
        salida["texto"] = NO_ENCONTRADO_TEXTO
    return salida


@router.post("/buscar")
async def ruta_buscar(request: Request):
    return await _atender(request, "buscar", lambda c: buscar(_texto(c, "texto")))


# ---------------------------------------------------------------------------
# 2. pedir el código

def pedir_codigo(ref: str) -> dict:
    sal = os.environ[freno.VAR_SAL]
    fila, vigente = _persona(ref)
    correo = fila["correo"]
    huella = en.huella_de(correo, sal)
    cliente, pool, _ = _cognito()
    cuenta = _cuenta(cliente, pool, correo)
    if cuenta is not None and not cuenta["habilitada"]:
        raise _falla("sin_acceso")
    motivo = en.puede_cambiar_clave(fila) if cuenta else en.puede_crear_cuenta(fila, vigente)
    if motivo:
        log.info("entrar: codigo %s %s", huella[:12], motivo)
        raise _falla(motivo)
    if not en.se_le_puede_mandar(correo):
        log.info("entrar: codigo %s fuera de la lista blanca (%s)", huella[:12], en.a_quien())
        raise _falla("solo_lista_blanca")

    ahora = base.ahora()
    vivo = dyn.codigo_vivo(huella)
    if vivo and vivo.get("creado"):
        pasaron = (ahora - base.de_texto_utc(vivo["creado"])).total_seconds()
        if pasaron < en.SEGUNDOS_ENTRE_CODIGOS:
            raise _falla("espera", segundos=int(en.SEGUNDOS_ENTRE_CODIGOS - pasaron) + 1)
    if not dyn.sumar(dyn.pk_persona(huella), en.CODIGOS_POR_PERSONA_AL_DIA, ahora):
        raise _falla("limite_persona")
    if not dyn.sumar(dyn.PK_TOTAL, en.tope_del_dia(), ahora):
        log.warning("entrar: tope del día de códigos (%s)", en.tope_del_dia())
        raise _falla("sin_cupo")

    codigo = en.nuevo_codigo()
    hash_ = en.hash_codigo(codigo, correo, sal)
    dyn.guardar_codigo(huella, hash_, ahora, ahora + timedelta(minutes=en.MINUTOS_CODIGO))
    try:
        en.mandar_codigo(correo, codigo)
    except (en.SinCupo, en.FalloEnvio, en.SinConfig) as err:
        dyn.borrar_codigo(huella, hash_)
        dyn.devolver(dyn.PK_TOTAL, ahora)
        dyn.devolver(dyn.pk_persona(huella), ahora)
        log.error("entrar: codigo %s Resend %s %s", huella[:12], type(err).__name__, err)
        raise _falla("sin_cupo" if isinstance(err, en.SinCupo) else "no_disponible") from None
    log.info("entrar: codigo %s enviado (%s)", huella[:12], "con cuenta" if cuenta else "sin cuenta")
    return {"estado": "enviado", "minutos": en.MINUTOS_CODIGO}


@router.post("/codigo")
async def ruta_codigo(request: Request):
    return await _atender(request, "codigo", lambda c: pedir_codigo(_texto(c, "ref")))


# ---------------------------------------------------------------------------
# 3. entrar con la contraseña

def entrar_con_clave(ref: str, clave: str) -> dict:
    fila, _ = _persona(ref)
    correo = fila["correo"]
    huella = _huella_log(correo)
    if en.puede_cambiar_clave(fila):
        raise _falla("sin_acceso")
    cliente, pool, client_id = _cognito()
    try:
        tokens = _tokens(cliente, pool, client_id, correo, clave)
    except _Reto:
        raise _falla("sin_clave") from None
    except Exception as err:  # noqa: BLE001
        codigo, mensaje = _codigo_error(err), _mensaje_error(err).lower()
        if codigo in ("UserNotFoundException", "PasswordResetRequiredException"):
            raise _falla("sin_clave") from None
        if codigo == "NotAuthorizedException":
            if "disabled" in mensaje:
                raise _falla("sin_acceso") from None
            if "attempts exceeded" in mensaje:
                raise _falla("bloqueada") from None
            log.info("entrar: clave %s incorrecta", huella)
            raise _falla("clave_incorrecta") from None
        raise
    log.info("entrar: clave %s entró", huella)
    return {"estado": "listo", "tokens": tokens}


@router.post("/clave")
async def ruta_clave(request: Request):
    return await _atender(request, "clave",
                          lambda c: entrar_con_clave(_texto(c, "ref"), _texto(c, "clave")))


# ---------------------------------------------------------------------------
# 4. el código y la contraseña nueva

def nueva_clave(ref: str, codigo_crudo, clave: str) -> dict:
    sal = os.environ[freno.VAR_SAL]
    codigo = en.limpiar_codigo(codigo_crudo)
    if codigo is None:
        raise _falla("codigo_invalido")
    problema = en.revisar_clave(clave)
    if problema:
        raise HTTPException(400, detail={"codigo": "clave_debil", "texto": problema, "campo": "clave"})
    fila, vigente = _persona(ref)
    correo = fila["correo"]
    huella = en.huella_de(correo, sal)

    vivo = dyn.codigo_vivo(huella)
    if not vivo or base.de_texto_utc(vivo["vence"]) <= base.ahora():
        raise _falla("codigo_vencido")
    intentos = dyn.gastar_intento(huella, vivo["hash"], en.INTENTOS_POR_CODIGO)
    if intentos is None:
        raise _falla("sin_intentos")
    if not en.codigo_valido(codigo, correo, sal, vivo["hash"]):
        quedan = en.INTENTOS_POR_CODIGO - intentos
        log.info("entrar: nueva-clave %s código incorrecto (quedan %s)", huella[:12], quedan)
        if quedan <= 0:
            dyn.borrar_codigo(huella, vivo["hash"])
            raise _falla("sin_intentos")
        raise _falla("codigo_incorrecto", intentos_restantes=quedan)

    cliente, pool, client_id = _cognito()
    cuenta = _cuenta(cliente, pool, correo)
    if cuenta is not None and not cuenta["habilitada"]:
        raise _falla("sin_acceso")
    motivo = en.puede_cambiar_clave(fila) if cuenta else en.puede_crear_cuenta(fila, vigente)
    if motivo:
        raise _falla(motivo)
    creada = cuenta is None
    if creada:
        r = cliente.admin_create_user(
            UserPoolId=pool, Username=correo, MessageAction="SUPPRESS",
            UserAttributes=[{"Name": "email", "Value": correo},
                            {"Name": "email_verified", "Value": "true"}])
        attrs = {a["Name"]: a["Value"] for a in r["User"].get("Attributes", [])}
        cuenta = {"sub": attrs.get("sub"), "estado": "FORCE_CHANGE_PASSWORD", "habilitada": True}
    try:
        cliente.admin_set_user_password(UserPoolId=pool, Username=correo, Password=clave,
                                        Permanent=True)
    except Exception as err:  # noqa: BLE001
        if _codigo_error(err) == "InvalidPasswordException":
            # el código no se gasta: puede intentar con otra contraseña
            raise HTTPException(400, detail={"codigo": "clave_debil", "campo": "clave",
                                             "texto": ERRORES["clave_debil"][1]}) from None
        raise
    dyn.borrar_codigo(huella, vivo["hash"])
    if cuenta["estado"] != "FORCE_CHANGE_PASSWORD":
        # ya había entrado antes: la contraseña cambió, sus otras sesiones se cierran
        try:
            cliente.admin_user_global_sign_out(UserPoolId=pool, Username=correo)
        except Exception as err:  # noqa: BLE001 — la contraseña ya cambió; se dice y se sigue
            log.warning("entrar: nueva-clave %s no cerró sesiones: %s", huella[:12], _codigo_error(err))
    if cuenta.get("sub"):
        try:
            from pipeline.dynamo import cuentas
            cuentas.guardar_sub(correo, cuenta["sub"])
        except Exception as err:  # noqa: BLE001 — lo anota su primer login (OS·78)
            log.warning("entrar: nueva-clave %s sin sub anotado: %s", huella[:12], _codigo_error(err))
    log.info("entrar: nueva-clave %s %s", huella[:12], "cuenta creada" if creada else "clave cambiada")
    try:
        tokens = _tokens(cliente, pool, client_id, correo, clave)
    except Exception as err:  # noqa: BLE001 — la clave ya quedó: que entre por la pantalla normal
        log.error("entrar: nueva-clave %s no pudo entrar solo: %s", huella[:12], _codigo_error(err))
        return {"estado": "clave_creada"}
    return {"estado": "listo", "tokens": tokens}


@router.post("/nueva-clave")
async def ruta_nueva_clave(request: Request):
    return await _atender(request, "nueva-clave",
                          lambda c: nueva_clave(_texto(c, "ref"), c.get("codigo"),
                                                _texto(c, "clave")))
