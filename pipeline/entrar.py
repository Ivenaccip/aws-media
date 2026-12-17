"""OS·40 — entrar al OS sin el Hosted UI: buscarse, pedir un código y crear (o cambiar) la contraseña.

El flujo (lo pinta el OS; el servidor es `server/os_entrar_api.py`):

  1. **Encuentra tu lugar.** La persona escribe su nombre o su correo. Sale lo mínimo de quien
     coincide: su nombre con la inicial del apellido («Ana L.») y el mes en que entró. Nunca el
     correo, ni tapado. Cada resultado lleva un `ref` opaco (un HMAC del correo): el correo no
     viaja al navegador en ningún paso.
  2. **¿Eres tú?** Si ya tiene contraseña, la escribe y entra.
  3. **Si no tiene (o la olvidó)** pide un código de 6 números. Llega a SU correo, el registrado,
     nunca a uno que escriba la persona: encontrar a alguien por su nombre no basta para entrar a su
     cuenta. Sale por Resend desde hola@irremplazables.xyz (decisión del dueño).
  4. Escribe el código y su contraseña nueva, y entra.

Aquí vive lo que no habla con AWS: cómo se compara un nombre, qué se enseña de cada persona, quién
puede crear cuenta, el código (se guarda solo su HMAC), la regla de la contraseña y el envío por
Resend. Lo de DynamoDB está en `pipeline/dynamo/entrar.py`.

Quién aparece y quién puede crear cuenta (la fila de `miembros`):
  - **Aparece** quien no está excluido ni suspendido y, además, está en Skool hoy (`en_skool`) o ya
    tiene cuenta (`sub`). Quien se fue y todavía tiene cuenta sigue apareciendo: suspender lo decide
    el admin desde el panel («Bajas por revisar»), igual que dice el aviso de privacidad.
  - **Puede crear una cuenta nueva** solo quien está en Skool hoy con estado `ok`. No se pide plan:
    las altas que avisa StickyHive llegan sin plan hasta la siguiente carga del CSV, y desde OS·45
    el plan ya no da créditos. Estado `revisar` (un dominio sospechoso, un conflicto del export):
    se le encuentra, pero el código no sale hasta que el dueño lo revise.
  - **Puede cambiar su contraseña** quien ya tiene cuenta habilitada en Cognito y no está excluido.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets

from pipeline import invitaciones as inv

log = logging.getLogger("entrar")

LARGO_MINIMO_BUSQUEDA = 3        # letras, sin contar espacios («al menos 3 letras de tu nombre»)
LARGO_MAXIMO_BUSQUEDA = 120
MAX_RESULTADOS = 5
DIGITOS = 6
MINUTOS_CODIGO = 10
INTENTOS_POR_CODIGO = 5
SEGUNDOS_ENTRE_CODIGOS = 60
CODIGOS_POR_PERSONA_AL_DIA = 3
# El plan gratis de Resend manda 100 correos al día (captura del dueño, 14 dic 2026): se deja
# margen para los que se manden a mano. Se cambia sin desplegar con ENTRAR_TOPE_DIA en SSM.
TOPE_DIA_DEFECTO = 90
VAR_TOPE_DIA = "ENTRAR_TOPE_DIA"
# La regla de contraseñas del pool (infra/stacks/api.py no fija una: es la de fábrica de Cognito).
LARGO_MINIMO_CLAVE = 8
LARGO_MAXIMO_CLAVE = 256
# Lo que Cognito cuenta como símbolo (su documentación de la política de contraseñas): una «ñ» o
# una letra con acento NO cuentan. El espacio cuenta si no va al principio ni al final.
SIMBOLOS_COGNITO = frozenset("^$*.[]{}()?\"!@#%&/\\,><':;|_~`=+- ")

# A quién se le puede mandar un código. En prod a todos (ENTRAR_A_TODOS=1, lo pone el CDK). Fuera
# de prod solo a la lista blanca (ENTRAR_PERMITIDOS, la misma del invitador). Sin ninguna de las
# dos, a nadie: un entorno mal configurado no le escribe a miembros reales.
VAR_A_TODOS = "ENTRAR_A_TODOS"
VAR_PERMITIDOS = "ENTRAR_PERMITIDOS"

RESEND_URL = "https://api.resend.com/emails"
VAR_RESEND = "RESEND_API_KEY"
VAR_REMITENTE = "RESEND_REMITENTE"
REMITENTE_DEFECTO = "Irremplazables <hola@irremplazables.xyz>"
TIMEOUT_RESEND_S = 10


class SinCupo(Exception):
    """Resend ya no manda más hoy (429: el tope del plan o el de velocidad)."""


class FalloEnvio(Exception):
    """Resend no aceptó el correo, o no se pudo hablar con él."""


class SinConfig(Exception):
    """Falta la clave de Resend en este entorno."""


# ---------------------------------------------------------------------------
# buscar

def normal(texto: str | None) -> str:
    """Minúsculas, sin acentos, sin signos y con un solo espacio (= `inv.nombre_normal`)."""
    return inv.nombre_normal(texto or "")


def es_correo(texto: str) -> bool:
    return "@" in (texto or "")


def letras(texto: str) -> int:
    return len(normal(texto).replace(" ", ""))


def coincide(consulta: str, nombre: str) -> bool:
    """¿Cada palabra de lo que escribió es el principio de una palabra distinta del nombre?
    «ana lo» encuentra a «Ana López Ruiz»; «lopez ana» también; «na» no encuentra a «Ana»."""
    palabras = normal(nombre).split()
    for parte in normal(consulta).split():
        hallada = next((i for i, p in enumerate(palabras) if p.startswith(parte)), None)
        if hallada is None:
            return False
        palabras.pop(hallada)          # una palabra del nombre no cuenta dos veces
    return True


def nombre_corto(nombre: str | None) -> str:
    """Lo que se enseña antes de entrar: el nombre y la inicial del apellido. «Ana López» →
    «Ana L.», «María José Pérez» → «María José P.», «Ana» → «Ana»."""
    partes = " ".join((nombre or "").split()).split(" ")
    partes = [p for p in partes if p]
    if not partes:
        return ""
    if len(partes) == 1:
        return partes[0]
    return " ".join(partes[:-1]) + f" {partes[-1][0].upper()}."


def mes_de(fila: dict) -> str | None:
    """El mes en que entró («2026-10»), de `ingreso` o, si no está, de `skool_entro`."""
    for campo in ("ingreso", "skool_entro"):
        valor = fila.get(campo)
        if isinstance(valor, str) and re.match(r"^\d{4}-\d{2}", valor):
            return valor[:7]
    return None


# ---------------------------------------------------------------------------
# quién aparece y quién puede crear cuenta

def suspendido(fila: dict) -> bool:
    return bool(fila.get("suspendido_en"))


def se_fue(fila: dict) -> bool:
    """StickyHive avisó que su acceso a Skool terminó y no ha regresado después."""
    salida = fila.get("skool_se_fue")
    if not salida:
        return False
    regreso = max((r for r in (fila.get("skool_regreso"), fila.get("skool_entro")) if r), default=None)
    return not (regreso and regreso > salida)


def en_skool(fila: dict, vigente_desde: str | None) -> bool:
    """Está en el export vigente (o llegó por StickyHive después de esa carga) y no se ha ido."""
    visto = fila.get("visto_en")
    if not visto or not vigente_desde or visto < vigente_desde:
        return False
    return not se_fue(fila)


def aparece(fila: dict, vigente_desde: str | None) -> bool:
    if fila.get("estado") == "excluido" or suspendido(fila):
        return False
    return en_skool(fila, vigente_desde) or bool(fila.get("sub"))


def puede_crear_cuenta(fila: dict, vigente_desde: str | None) -> str | None:
    """None si puede; si no, el porqué (`en_revision` o `sin_acceso`)."""
    if fila.get("estado") == "excluido" or suspendido(fila):
        return "sin_acceso"
    if not en_skool(fila, vigente_desde):
        return "sin_acceso"
    if fila.get("estado") == "revisar":
        return "en_revision"
    return None


def puede_cambiar_clave(fila: dict) -> str | None:
    """Quien ya tiene cuenta (habilitada; eso lo dice Cognito, no la fila)."""
    if fila.get("estado") == "excluido" or suspendido(fila):
        return "sin_acceso"
    return None


# ---------------------------------------------------------------------------
# huellas y el código

def _hmac(sal: str, uso: str, texto: str) -> str:
    return hmac.new(sal.encode(), f"{uso}:{texto}".encode(), hashlib.sha256).hexdigest()


def ref_de(correo: str, sal: str) -> str:
    """Lo que viaja al navegador en lugar del correo. Fijo por persona (mientras no cambie la sal)."""
    return _hmac(sal, "entrar-ref", inv.normalizar_correo(correo))[:24]


def huella_de(correo: str, sal: str) -> str:
    """La llave de sus filas en `sistema` (código y contador del día): sin el correo en claro."""
    return _hmac(sal, "entrar-huella", inv.normalizar_correo(correo))[:32]


def nuevo_codigo() -> str:
    return f"{secrets.randbelow(10 ** DIGITOS):0{DIGITOS}d}"


def hash_codigo(codigo: str, correo: str, sal: str) -> str:
    return _hmac(sal, "entrar-codigo", f"{inv.normalizar_correo(correo)}:{codigo}")


def codigo_valido(codigo: str, correo: str, sal: str, guardado: str) -> bool:
    return hmac.compare_digest(hash_codigo(codigo, correo, sal), guardado or "")


def limpiar_codigo(texto) -> str | None:
    """«123 456», «123-456» → «123456». None si no son 6 dígitos."""
    if not isinstance(texto, str):
        return None
    solo = re.sub(r"[\s-]", "", texto)
    return solo if re.fullmatch(rf"\d{{{DIGITOS}}}", solo) else None


# ---------------------------------------------------------------------------
# la contraseña (la regla de fábrica del pool de Cognito)

def revisar_clave(clave) -> str | None:
    """None si Cognito la va a aceptar; si no, qué le falta, para decírselo antes de gastar el código."""
    if not isinstance(clave, str) or not clave:
        return "Escribe una contraseña."
    if clave != clave.strip():
        return "La contraseña no puede empezar ni terminar con un espacio."
    if len(clave) < LARGO_MINIMO_CLAVE:
        return f"La contraseña necesita al menos {LARGO_MINIMO_CLAVE} caracteres."
    if len(clave) > LARGO_MAXIMO_CLAVE:
        return "La contraseña es demasiado larga."
    faltan = []
    if not re.search(r"[a-z]", clave):
        faltan.append("una minúscula")
    if not re.search(r"[A-Z]", clave):
        faltan.append("una mayúscula")
    if not re.search(r"\d", clave):
        faltan.append("un número")
    if not any(c in SIMBOLOS_COGNITO for c in clave):
        faltan.append("un símbolo (como ! o #)")
    if faltan:
        return "A tu contraseña le falta " + (", ".join(faltan[:-1]) + " y " + faltan[-1]
                                               if len(faltan) > 1 else faltan[0]) + "."
    return None


# ---------------------------------------------------------------------------
# a quién se le manda

def tope_del_dia() -> int:
    try:
        return max(0, int(os.getenv(VAR_TOPE_DIA, "") or TOPE_DIA_DEFECTO))
    except ValueError:
        return TOPE_DIA_DEFECTO


def a_quien() -> str:
    """«todos» (prod), «lista» (fuera de prod, con lista blanca) o «nadie» (sin configurar)."""
    if os.getenv(VAR_A_TODOS) == "1":
        return "todos"
    if os.getenv(VAR_PERMITIDOS, "").strip():
        return "lista"
    return "nadie"


def se_le_puede_mandar(correo: str) -> bool:
    modo = a_quien()
    if modo == "todos":
        return True
    if modo == "lista":
        return inv.permitido(correo, os.getenv(VAR_PERMITIDOS, ""))
    return False


# ---------------------------------------------------------------------------
# el correo (Resend)

def _textos(codigo: str) -> tuple[str, str, str]:
    prefijo = "" if a_quien() == "todos" else "[dev] "
    asunto = f"{prefijo}{codigo} es tu código para entrar a Irremplazables"
    texto = (f"Hola:\n\nTu código para entrar a Irremplazables es: {codigo}\n\n"
             f"Escríbelo en la pantalla donde lo pediste. Vence en {MINUTOS_CODIGO} minutos.\n\n"
             "Si no lo pediste tú, ignora este correo: sin este código nadie puede entrar a tu "
             "cuenta.\n")
    html = (f"<p>Hola:</p><p>Tu código para entrar a Irremplazables es:</p>"
            f"<p style=\"font-size:28px;letter-spacing:6px\"><b>{codigo}</b></p>"
            f"<p>Escríbelo en la pantalla donde lo pediste. Vence en {MINUTOS_CODIGO} minutos.</p>"
            "<p>Si no lo pediste tú, ignora este correo: sin este código nadie puede entrar a tu "
            "cuenta.</p>")
    return asunto, texto, html


def mandar_codigo(correo: str, codigo: str, *, cliente=None) -> None:
    """Un correo por Resend. Lanza SinConfig, SinCupo o FalloEnvio. Nada del correo, del código ni
    de la respuesta de Resend llega al log: solo el estado HTTP."""
    clave = os.getenv(VAR_RESEND, "").strip()
    if not clave:
        raise SinConfig(f"falta {VAR_RESEND}")
    asunto, texto, html = _textos(codigo)
    cuerpo = {"from": os.getenv(VAR_REMITENTE, "").strip() or REMITENTE_DEFECTO,
              "to": [correo], "subject": asunto, "text": texto, "html": html}
    cabeceras = {"Authorization": f"Bearer {clave}", "Content-Type": "application/json",
                 "User-Agent": "irremplazables-os/1"}
    if cliente is None:
        import httpx
        cliente = httpx
    try:
        r = cliente.post(RESEND_URL, json=cuerpo, headers=cabeceras, timeout=TIMEOUT_RESEND_S)
    except Exception as err:                         # noqa: BLE001 — red caída, timeout
        raise FalloEnvio(type(err).__name__) from None
    if r.status_code == 429:
        raise SinCupo("429")
    if not 200 <= r.status_code < 300:
        raise FalloEnvio(str(r.status_code))
