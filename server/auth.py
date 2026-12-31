"""M2 — login: exige el id_token del pool de Cognito en /api/* y /editor/*.

La exigencia vive EN LA APP (no en un authorizer de API Gateway) a propósito:
los <img>/<audio>/<video> de la web piden /api/.../archivo/... sin poder
adjuntar el header Authorization, y el authorizer del gateway solo lee headers.
Aquí el token se acepta por header `Authorization: Bearer` (lo adjunta
static/auth.js) o por cookie `token` (la pone callback.html — con ella los tags
de media funcionan solos). La firma se verifica RS256 contra el JWKS del pool.

Encendido por env: COGNITO_POOL_ID + COGNITO_CLIENT_ID (las cablea el stack
aws-media-api). Sin ellas —dev local— el middleware no hace nada y todo corre
como DEFAULT_USER_ID, igual que siempre.
"""
from __future__ import annotations

import logging
import os
from contextvars import ContextVar
from functools import lru_cache
from urllib.parse import quote

from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from pipeline import db
from pipeline import publico

log = logging.getLogger("auth")

# M6 — grupos de Cognito del token del request (p. ej. "admin"); los fija el
# middleware junto con el sub. En dev local (sin Cognito) el dueño es admin.
_grupos_request: ContextVar[tuple] = ContextVar("grupos_request", default=())


def es_admin() -> bool:
    if db.en_camino_publico():   # RAG·2: un anónimo nunca es admin, ni en local
        return False
    if not activo():
        return True
    return "admin" in _grupos_request.get()

# rutas con datos → token obligatorio; el cascarón estático queda público
# (no revela nada: la primera llamada a /api devuelve 401 y auth.js manda
# al Hosted UI). /api/auth/config es público: el frontend lo necesita ANTES
# de tener token para saber a dónde ir a loguearse.
PREFIJOS_PROTEGIDOS = ("/api/", "/editor/")
# /api/pagos/stripe: Stripe no trae JWT — su gate es la firma HMAC del webhook
# /api/acceso/nueva-clave: quien la pide es justo quien no puede entrar (server/acceso.py).
# Es esa ruta exacta: cualquier otra bajo /api/acceso/ sigue pidiendo sesión.
# /api/skool/eventos: StickyHive no trae JWT — su puerta es el secreto compartido
# SKOOL_EVENTOS_SECRETO (server/skool_eventos_api.py), y solo anota, nunca suspende.
# /api/os/entrar/*: OS·40, quien entra todavía no tiene sesión (server/os_entrar_api.py). Son las
# cuatro rutas exactas, con límite por IP; cualquier otra bajo /api/os/ sigue pidiendo sesión.
# /api/coi/visita: COI sin cuenta (página /coi), con tope por dispositivo, por IP y entre todos
# (server/coi_api.py). Las demás de /api/coi siguen pidiendo sesión.
RUTAS_PUBLICAS = {"/api/auth/config", "/api/pagos/stripe", "/api/acceso/nueva-clave",
                  "/api/skool/eventos",
                  "/api/os/entrar/buscar", "/api/os/entrar/codigo", "/api/os/entrar/clave",
                  "/api/os/entrar/nueva-clave",
                  "/api/coi/visita"}
# RAG·2 — secciones públicas enteras (/automatiza). Una ruta exacta no alcanza:
# /api/publico/corrida/{id} lleva parámetro. Todo lo que cae aquí corre SIN
# token y dentro del candado de identidad (db.camino_publico): usuario_actual()
# revienta. Solo puede servirlo server/publico_api.py; lo fija
# tests/test_rag_camino_publico.py para que nadie cuelgue aquí una ruta con
# datos privados por prisa.
PREFIJOS_PUBLICOS = ("/api/publico/",)


def es_publica(ruta: str) -> bool:
    return ruta.startswith(PREFIJOS_PUBLICOS)


def activo() -> bool:
    return bool(os.getenv("COGNITO_POOL_ID"))


def _region() -> str:
    return os.environ["COGNITO_POOL_ID"].split("_")[0]


def _emisor() -> str:
    return f"https://cognito-idp.{_region()}.amazonaws.com/{os.environ['COGNITO_POOL_ID']}"


@lru_cache(maxsize=1)
def _jwks():
    import jwt
    return jwt.PyJWKClient(f"{_emisor()}/.well-known/jwks.json", cache_keys=True)


def verificar(token: str) -> dict:
    """Valida firma, expiración, audiencia y emisor; devuelve los claims.
    Solo aceptamos id_token (trae email y su aud es el client de la web)."""
    import jwt
    clave = _jwks().get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, clave, algorithms=["RS256"],
                        audience=os.environ["COGNITO_CLIENT_ID"],
                        issuer=_emisor())
    if claims.get("token_use") != "id":
        raise jwt.InvalidTokenError("se esperaba un id_token")
    return claims


# OS·78 — (sub, correo) que este proceso ya anotó en `miembros`: una escritura por persona y
# por contenedor, no una por request. Si crece de más (no debería: ~1,200 miembros) se vacía.
_cuentas_anotadas: set[tuple[str, str]] = set()
_TOPE_ANOTADAS = 5000


def _correo_verificado(claims: dict) -> str | None:
    """El correo del id_token, solo si Cognito lo marca verificado (el alta lo verifica)."""
    if claims.get("email_verified") not in (True, "true"):
        return None
    correo = (claims.get("email") or "").strip().lower()
    return correo or None


def _falta_anotar(claims: dict) -> bool:
    """¿Este login todavía no quedó anotado en `miembros` desde este proceso? (sin red)"""
    if os.getenv("OS_BACKEND") != "dynamo":
        return False
    sub, correo = claims.get("sub"), _correo_verificado(claims)
    return bool(sub and correo) and (sub, correo) not in _cuentas_anotadas


def anotar_cuenta(claims: dict) -> None:
    """OS·78: deja el sub del login en la fila del miembro (`pipeline/dynamo/cuentas.py`).

    Solo con el OS en DynamoDB (con Aurora, el sub ya vive en `usuarios`). Nunca tumba el
    login: si DynamoDB falla, se anota en el log SIN correo ni sub y se vuelve a intentar en
    el siguiente request."""
    if not _falta_anotar(claims):
        return
    sub, correo = claims["sub"], _correo_verificado(claims)
    try:
        from pipeline.dynamo import cuentas
        cuentas.guardar_sub(correo, sub)
    except Exception as err:  # noqa: BLE001
        log.warning("OS·78: no se pudo anotar la cuenta en miembros (%s)", type(err).__name__)
        return
    if len(_cuentas_anotadas) >= _TOPE_ANOTADAS:
        _cuentas_anotadas.clear()
    _cuentas_anotadas.add((sub, correo))


def _token_del_request(request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("token")


async def middleware(request, call_next):
    """Fija la identidad del request (sub y grupos del token) antes de entrar."""
    if es_publica(request.url.path):
        # 14-oct-2026: donde /automatiza no se sirve (producción hasta RAG·30;
        # pipeline/publico.py `publicado`) la sección no existe. El 404 va aquí,
        # antes de leer el cuerpo: más adentro un JSON roto daba 422 y delataba
        # la ruta. server/publico_api.py lo repite como segunda red.
        if not publico.publicado():
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        # sin token y sin identidad, con Cognito o sin él: aunque traiga un
        # token válido se ignora — el camino público no sabe de usuarios
        with db.camino_publico():
            return await call_next(request)
    marca = marca_g = None
    if activo():
        ruta = request.url.path
        if ruta.startswith(PREFIJOS_PROTEGIDOS) and ruta not in RUTAS_PUBLICAS:
            token = _token_del_request(request)
            if not token:
                return _rechazo(request, "Inicia sesión para continuar")
            try:
                claims = verificar(token)
            except Exception:  # noqa: BLE001 — firma/exp/aud inválidos: da igual cuál
                return _rechazo(request, "Tu sesión venció — vuelve a iniciar sesión")
            marca = db.fijar_usuario(claims["sub"])
            marca_g = _grupos_request.set(tuple(claims.get("cognito:groups") or ()))
            if _falta_anotar(claims):     # OS·78: la primera vez de cada persona
                await run_in_threadpool(anotar_cuenta, claims)
    try:
        return await call_next(request)
    finally:
        if marca is not None:
            db._usuario_request.reset(marca)
        if marca_g is not None:
            _grupos_request.reset(marca_g)


def _rechazo(request, detalle: str):
    # navegación directa (p. ej. /editor/x en la barra) → a /entrar, que
    # recupera la sesión o pide login y luego vuelve aquí (tarjeta 37; antes
    # iba a «/», que ahora es la portada pública); fetch → 401 y auth.js lo maneja
    if "text/html" in request.headers.get("accept", ""):
        ruta = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/entrar?volver=" + quote(ruta, safe=""))
    return JSONResponse({"detail": detalle}, status_code=401)
