"""Subida de las clases del Aula a Loom por el servidor MCP de Atlassian.

Loom no tiene API REST abierta («Loom does not offer a open API at this time»,
support.atlassian.com/loom/docs/does-loom-have-an-open-api/) y sus SDK no suben
archivos que ya existen. La única subida automática documentada es el servidor
MCP de Atlassian (https://mcp.atlassian.com/v2/mcp), que trae las operaciones de
Loom detrás de tres envolturas: `executeRead`, `executeWrite` y
`executeDestructive` ({name, cloudId, inputs}).

El flujo, probado a mano el 2026-12-07 con Claude Code y un recorte de 20 s:

1. `createLoomObjectUpload` (executeWrite) devuelve una «receta»: `putUrl` de S3
   y credenciales temporales de AWS (`awsSigV4`), NO una liga prefirmada.
2. Se manda el archivo con UN `PUT` firmado con SigV4. Ojo: el `keyPath` trae la
   hora con dos puntos («23:51:41»); S3 los espera como `%3A` en la firma. Firmar
   la ruta literal da `403 SignatureDoesNotMatch` (le pasó a la prueba con botocore).
3. `publishLoomObject` (executeWrite) con `keyPath` y `fileName` de
   `completionPayload`, SIN codificar. Devuelve `ari` y `url`.
4. `publishLoomObject` no recibe visibilidad: el video nace con la de tu workspace
   (el servidor no deja leerla) y se cambia con `updateLoomObjectVisibility`
   (executeDestructive) justo después.

Aquí se habla con el servidor sin Claude de por medio: JSON-RPC por HTTP («streamable
HTTP» de MCP) con un token de API de Atlassian (Basic email:token). Ese acceso lo
tiene que activar el admin de la organización; sin él solo sirve OAuth (navegador).

Por confirmar en la primera corrida real (salen en el mensaje de error si fallan):
los nombres de entrada de `updateLoomObjectVisibility` (`identifier`, `visibility`)
y cómo devuelve el id `createLoomObjectFolder`.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit, urlunsplit

import requests

URL_MCP = "https://mcp.atlassian.com/v2/mcp"
PROTOCOLO = "2025-06-18"
REINTENTOS = 4
ESPERA_S = 2.0
TIMEOUT = (15, 120)
TIMEOUT_PUT = (15, 900)          # el servidor contesta al terminar de recibir; 4 GB tardan

# Límites de Loom para subir (support.atlassian.com/loom/docs/upload-or-import-videos/).
# «4 GB» se toma en GB decimales: rechazar un poco antes es mejor que fallar a media subida.
MAX_BYTES = 4 * 1000 ** 3
MAX_DURACION_S = 12 * 3600
MAX_FPS = 60
MAX_LADO_LARGO, MAX_LADO_CORTO = 4096, 2160
VISIBILIDADES = ("OWNER", "WORKSPACE", "PUBLIC")

# Tipo que se declara según la extensión, cuando el contenedor no dice otra cosa.
TIPOS = {".mp4": "video/mp4", ".m4v": "video/x-m4v", ".mov": "video/quicktime",
         ".webm": "video/webm", ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
         ".wmv": "video/x-ms-wmv"}


class ErrorLoom(RuntimeError):
    """Algo falló hablando con Atlassian o con S3. El mensaje ya va en español."""


class SinAcceso(ErrorLoom):
    """Atlassian rechazó el token: no tiene caso seguir con las demás lecciones."""


class FaltaConfig(ErrorLoom):
    """Falta algo en el .env."""


# ------------------------------------------------------------------ el archivo

@dataclass(frozen=True)
class Ficha:
    bytes: int
    duracion_s: float
    ancho: int
    alto: int
    fps: float
    tipo: str | None          # contentType que se declara; None = Loom no lo acepta
    extension: str            # la del nombre que se le da a Loom (`fileName`)


def _fps(texto: str | None) -> float:
    if not texto or texto in ("0/0",):
        return 0.0
    if "/" in texto:
        a, b = texto.split("/", 1)
        return float(a) / float(b) if float(b) else 0.0
    return float(texto)


def ficha_de_ffprobe(datos: dict, ruta: Path) -> Ficha:
    """El tipo sale del CONTENIDO, no del nombre: los videos del Aula son QuickTime
    (`major_brand: qt`) con extensión .mp4, y el esquema de Loom avisa que cambiar la
    extensión no convierte nada. Se declaran como lo que son: video/quicktime y .mov."""
    formato = datos.get("format") or {}
    video = next((s for s in datos.get("streams") or [] if s.get("codec_type") == "video"), {})
    marca = ((formato.get("tags") or {}).get("major_brand") or "").strip().lower()
    nombres = (formato.get("format_name") or "").split(",")
    ext = ruta.suffix.lower()
    if marca.startswith("qt"):
        tipo, ext = "video/quicktime", ".mov"
    elif "mov" in nombres or "mp4" in nombres:
        tipo = "video/x-m4v" if ext == ".m4v" else "video/mp4"
        ext = ".m4v" if ext == ".m4v" else ".mp4"
    elif "matroska" in nombres or "webm" in nombres:
        tipo = "video/webm" if ext == ".webm" else "video/x-matroska"
        ext = ".webm" if ext == ".webm" else ".mkv"
    elif "avi" in nombres:
        tipo, ext = "video/x-msvideo", ".avi"
    elif "asf" in nombres:
        tipo, ext = "video/x-ms-wmv", ".wmv"
    else:
        tipo = None
    return Ficha(bytes=int(formato.get("size") or ruta.stat().st_size),
                 duracion_s=float(formato.get("duration") or 0),
                 ancho=int(video.get("width") or 0), alto=int(video.get("height") or 0),
                 fps=_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")),
                 tipo=tipo, extension=ext)


def leer_ficha(ruta: Path) -> Ficha:
    """Abre el video con ffprobe. Con OneDrive «a petición» esto lo descarga: se llama
    solo al ir a subirlo, nunca en el ensayo. ffprobe escribe UTF-8 (nombres y etiquetas con
    acentos): sin `encoding`, Windows lee con cp1252 y truena en un byte como 0x81."""
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", str(ruta)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ErrorLoom(f"ffprobe no pudo leer {ruta.name}: {r.stderr.strip()[:200]}")
    return ficha_de_ffprobe(json.loads(r.stdout), ruta)


def problemas(f: Ficha) -> list[str]:
    """Lo que Loom rechazaría. Vacío = se puede subir."""
    malos = []
    if f.tipo is None:
        malos.append("Loom no acepta ese formato (convierte a MP4: H.264 + AAC)")
    if f.bytes <= 0:
        malos.append("el archivo está vacío")
    if f.bytes > MAX_BYTES:
        malos.append(f"pesa {f.bytes / 1000 ** 3:.2f} GB y Loom acepta hasta 4 GB")
    if f.duracion_s > MAX_DURACION_S:
        malos.append(f"dura {f.duracion_s / 3600:.1f} h y Loom acepta hasta 12 h")
    if f.fps > MAX_FPS + 0.5:
        malos.append(f"va a {f.fps:.0f} fps y Loom acepta hasta 60")
    if max(f.ancho, f.alto) > MAX_LADO_LARGO or min(f.ancho, f.alto) > MAX_LADO_CORTO:
        malos.append(f"mide {f.ancho}×{f.alto} y Loom acepta hasta 4096×2160")
    return malos


# ------------------------------------------------------------------ firma SigV4 para S3

def _hmac(llave: bytes, texto: str) -> bytes:
    return hmac.new(llave, texto.encode("utf-8"), hashlib.sha256).digest()


def _codificar(texto: str, seguros: str) -> str:
    return quote(texto, safe=seguros)


def ruta_canonica(ruta: str) -> str:
    """Cada byte fuera de A-Z a-z 0-9 - _ . ~ va como %XX, la `/` se queda. Primero se
    decodifica por si la liga ya venía codificada: así nunca queda %253A."""
    return _codificar(unquote(ruta), "/") or "/"


def sha256_archivo(ruta: Path, bloque: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while datos := f.read(bloque):
            h.update(datos)
    return h.hexdigest()


def firmar_put(url: str, cabeceras: dict[str, str], *, sha256_cuerpo: str, region: str,
               llave: str, secreto: str, token: str | None, ahora: datetime | None = None
               ) -> tuple[str, dict[str, str]]:
    """(url con la ruta codificada, cabeceras a mandar con Authorization). Firma todas
    las cabeceras que recibe más host y las x-amz-* (como la petición que funcionó)."""
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fecha_hora = ahora.strftime("%Y%m%dT%H%M%SZ")
    fecha = fecha_hora[:8]
    partes = urlsplit(url)
    ruta = ruta_canonica(partes.path)
    consulta = "&".join(f"{_codificar(k, '')}={_codificar(v, '')}" for k, v in
                        sorted(parse_qsl(partes.query, keep_blank_values=True)))
    salida = dict(cabeceras)
    salida["X-Amz-Date"] = fecha_hora
    salida["X-Amz-Content-SHA256"] = sha256_cuerpo
    if token:
        salida["X-Amz-Security-Token"] = token
    firmadas = {k.lower(): " ".join(str(v).split()) for k, v in salida.items()}
    firmadas["host"] = partes.netloc
    nombres = sorted(firmadas)
    canonica = "\n".join([
        "PUT", ruta, consulta,
        "".join(f"{n}:{firmadas[n]}\n" for n in nombres),
        ";".join(nombres), sha256_cuerpo])
    alcance = f"{fecha}/{region}/s3/aws4_request"
    a_firmar = "\n".join(["AWS4-HMAC-SHA256", fecha_hora, alcance,
                          hashlib.sha256(canonica.encode("utf-8")).hexdigest()])
    k = _hmac(("AWS4" + secreto).encode("utf-8"), fecha)
    for parte in (region, "s3", "aws4_request"):
        k = _hmac(k, parte)
    firma = hmac.new(k, a_firmar.encode("utf-8"), hashlib.sha256).hexdigest()
    salida["Authorization"] = (f"AWS4-HMAC-SHA256 Credential={llave}/{alcance}, "
                               f"SignedHeaders={';'.join(nombres)}, Signature={firma}")
    return urlunsplit((partes.scheme, partes.netloc, ruta, partes.query, "")), salida


class _Lector:
    """El archivo con avance. requests lo manda con Content-Length (lee `__len__`) y
    lo va leyendo con `read()`, sin cargarlo entero en memoria."""

    def __init__(self, f, total: int, avisar):
        self.f, self.total, self.leidos, self.avisar, self.siguiente = f, total, 0, avisar, 0.25

    def __len__(self) -> int:
        return self.total

    def read(self, n: int = -1) -> bytes:
        datos = self.f.read(n)
        self.leidos += len(datos)
        while self.total and self.siguiente < 1 and self.leidos / self.total >= self.siguiente:
            self.avisar(self.siguiente)
            self.siguiente += 0.25
        return datos


def transferir(ruta: Path, receta: dict, *, http=requests, avisar=lambda p: None,
               ahora: datetime | None = None) -> float:
    """Manda el archivo como dice la receta. Devuelve los segundos que tardó el PUT."""
    if receta.get("uploadMethod") != "s3" or (receta.get("putMethod") or "PUT") != "PUT":
        raise ErrorLoom(f"Loom pidió una subida que no conozco: {receta.get('uploadMethod')} "
                        f"{receta.get('putMethod')}. Avísale a quien mantiene el script.")
    cred = receta.get("awsSigV4") or {}
    if not (receta.get("putUrl") and cred.get("accessKeyId") and cred.get("secretAccessKey")):
        raise ErrorLoom("La receta de Loom no trae putUrl o credenciales.")
    tam = ruta.stat().st_size
    url, cabeceras = firmar_put(receta["putUrl"], dict(receta.get("putHeaders") or {}),
                                sha256_cuerpo=sha256_archivo(ruta),
                                region=cred.get("region") or "us-east-1",
                                llave=cred["accessKeyId"], secreto=cred["secretAccessKey"],
                                token=cred.get("sessionToken"), ahora=ahora)
    esperado = int(receta.get("expectedStatusCode") or 200)
    inicio = time.monotonic()
    try:
        with open(ruta, "rb") as f:
            r = http.request("PUT", url, data=_Lector(f, tam, avisar), headers=cabeceras,
                             timeout=TIMEOUT_PUT)
    except (requests.ConnectionError, requests.Timeout) as e:
        raise ErrorLoom(f"Se cortó la subida a S3: {e}") from e
    if r.status_code != esperado:
        raise ErrorLoom(f"S3 respondió {r.status_code} (se esperaba {esperado}): {r.text[:300]}")
    return time.monotonic() - inicio


# ------------------------------------------------------------------ MCP de Atlassian

def _texto_resultado(resultado: dict) -> str:
    return " ".join(c.get("text", "") for c in resultado.get("content") or []
                    if c.get("type") == "text").strip()


def _leer_sse(texto: str, id_: int) -> dict | None:
    """Respuesta en «text/event-stream»: eventos separados por línea en blanco, con
    líneas `data:`. Se queda con el mensaje JSON-RPC de nuestro id."""
    for evento in re.split(r"\r?\n\r?\n", texto):
        datos = "\n".join(l[5:].lstrip() for l in evento.splitlines() if l.startswith("data:"))
        if not datos:
            continue
        try:
            msj = json.loads(datos)
        except json.JSONDecodeError:
            continue
        if isinstance(msj, dict) and msj.get("id") == id_:
            return msj
    return None


class ClienteMCP:
    """Lo mínimo de MCP por HTTP: initialize, notifications/initialized y tools/call."""

    def __init__(self, email: str, token: str, *, url: str = URL_MCP, http=requests,
                 dormir=time.sleep):
        cred = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
        self._url, self._http, self._dormir = url, http, dormir
        self._cabeceras = {"Authorization": f"Basic {cred}",
                           "Content-Type": "application/json",
                           "Accept": "application/json, text/event-stream"}
        self._id = 0
        self._iniciado = False

    def _mandar(self, cuerpo: dict):
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                r = self._http.request("POST", self._url, headers=self._cabeceras, json=cuerpo,
                                       timeout=TIMEOUT)
            except (requests.ConnectionError, requests.Timeout) as e:
                if ultimo:
                    raise ErrorLoom(f"El servidor de Atlassian no respondió: {e}") from e
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if r.status_code in (401, 403):
                raise SinAcceso(
                    f"Atlassian rechazó el token ({r.status_code}). Revisa ATLASSIAN_EMAIL y "
                    "ATLASSIAN_API_TOKEN, que el token tenga los permisos de Loom y que el admin "
                    "haya activado el acceso por token de API al servidor MCP.")
            if (r.status_code == 429 or r.status_code >= 500) and not ultimo:
                self._dormir(ESPERA_S * 2 ** intento)
                continue
            if r.status_code >= 400:
                raise ErrorLoom(f"El servidor de Atlassian respondió {r.status_code}: {r.text[:300]}")
            return r
        raise AssertionError("inalcanzable")

    def _pedir(self, metodo: str, params: dict) -> dict:
        self._id += 1
        id_ = self._id
        r = self._mandar({"jsonrpc": "2.0", "id": id_, "method": metodo, "params": params})
        tipo = (r.headers.get("Content-Type") or "").lower()
        msj = _leer_sse(r.text, id_) if "text/event-stream" in tipo else r.json()
        if not isinstance(msj, dict):
            raise ErrorLoom(f"Respuesta rara del servidor a {metodo}: {r.text[:300]}")
        if msj.get("error"):
            e = msj["error"]
            raise ErrorLoom(f"{metodo}: {e.get('message')} ({e.get('code')})")
        sesion = r.headers.get("Mcp-Session-Id")
        if sesion:
            self._cabeceras["Mcp-Session-Id"] = sesion
        return msj.get("result") or {}

    def iniciar(self) -> dict:
        res = self._pedir("initialize", {"protocolVersion": PROTOCOLO, "capabilities": {},
                                         "clientInfo": {"name": "aula-loom", "version": "1"}})
        self._cabeceras["MCP-Protocol-Version"] = res.get("protocolVersion") or PROTOCOLO
        self._mandar({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._iniciado = True
        return res

    def herramienta(self, nombre: str, argumentos: dict) -> dict:
        """Llama una herramienta y devuelve su `data` (o el JSON entero si no trae `data`)."""
        if not self._iniciado:
            self.iniciar()
        res = self._pedir("tools/call", {"name": nombre, "arguments": argumentos})
        texto = _texto_resultado(res)
        if res.get("isError"):
            op = argumentos.get("name") or nombre
            if _sin_permiso(texto):
                # Pasaría igual con cada video: se detiene todo en vez de abrir (y, con OneDrive
                # «a petición», descargar) cada archivo para fallar en el mismo lugar.
                raise SinAcceso(
                    f"{op}: Atlassian aceptó el token pero no lo deja hacer esto. El token tiene que "
                    "ser uno CON permisos (scopes) que incluya read:loom:agent-interface y "
                    "write:loom:agent-interface; si ya los trae, revisa que el admin no haya "
                    f"apagado las herramientas de Loom del servidor MCP. Atlassian dijo: {texto[:300]}")
            raise ErrorLoom(f"{op}: {texto[:500]}")
        datos = res.get("structuredContent")
        if datos is None:
            try:
                datos = json.loads(texto)
            except json.JSONDecodeError as e:
                raise ErrorLoom(f"{argumentos.get('name') or nombre} no devolvió JSON: "
                                f"{texto[:300]}") from e
        return datos.get("data", datos) if isinstance(datos, dict) else datos


def _sin_permiso(texto: str) -> bool:
    """¿El error de la herramienta es de permisos del token (401/403 o falta un scope)?"""
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        datos = None
    if isinstance(datos, dict) and datos.get("statusCode") in (401, 403):
        return True
    return "scope" in texto.casefold()


class Loom:
    """Las operaciones de Loom que usa la subida, sobre un sitio de Atlassian."""

    def __init__(self, mcp: ClienteMCP, sitio: str):
        self.mcp, self.sitio = mcp, sitio

    def _op(self, envoltura: str, nombre: str, entradas: dict) -> dict:
        return self.mcp.herramienta(envoltura, {"name": nombre, "cloudId": self.sitio,
                                                "inputs": entradas})

    def receta(self, nombre_archivo: str, tipo: str, tam: int) -> dict:
        return self._op("executeWrite", "createLoomObjectUpload",
                        {"fileName": nombre_archivo, "contentType": tipo, "fileSizeBytes": tam})

    def publicar(self, receta: dict, carpeta: str | None = None) -> dict:
        fin = receta.get("completionPayload") or {}
        entradas = {"keyPath": fin.get("keyPath"), "fileName": fin.get("fileName")}
        if carpeta:
            entradas["folderId"] = carpeta
        datos = self._op("executeWrite", "publishLoomObject", entradas)
        if not (datos.get("ari") and datos.get("url")):
            raise ErrorLoom(f"publishLoomObject no devolvió ari y url: {json.dumps(datos)[:300]}")
        return datos

    def visibilidad(self, ari: str, valor: str) -> dict:
        return self._op("executeDestructive", "updateLoomObjectVisibility",
                        {"identifier": ari, "visibility": valor})

    def titular(self, ari: str, titulo: str) -> dict:
        return self._op("executeWrite", "updateLoomObjectMetadata",
                        {"identifier": ari, "title": titulo[:200]})

    def mover(self, ari: str, carpeta: str) -> dict:
        """Por confirmar en la primera corrida real: los nombres de entrada (los mismos de
        `publishLoomObject` y `updateLoomObjectVisibility`). Si no son, el error lo dice."""
        return self._op("executeWrite", "moveLoomObjectToFolder",
                        {"identifier": ari, "folderId": carpeta})

    def crear_carpeta(self, nombre: str, workspace_arn: str | None) -> str:
        datos = self._op("executeWrite", "createLoomObjectFolder",
                         {"name": nombre, "visibility": "owner"})
        ari = ari_carpeta(datos, workspace_arn)
        if not ari:
            raise ErrorLoom(f"createLoomObjectFolder no devolvió un id que reconozca: "
                            f"{json.dumps(datos)[:300]}")
        return ari


def _textos(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _textos(v)
    elif isinstance(x, list):
        for v in x:
            yield from _textos(v)
    elif isinstance(x, str):
        yield x


def ari_carpeta(datos: dict, workspace_arn: str | None) -> str | None:
    """El ARI de la carpeta nueva. Si el servidor solo da el id suelto, se arma con el
    del workspace (`ari:cloud:loom:{sitio}:workspace/{activacion}`), que viene en la receta."""
    for t in _textos(datos):
        if t.startswith("ari:cloud:loom:") and ":folder/" in t:
            return t
    suelto = next((datos.get(k) for k in ("folderId", "id") if isinstance(datos, dict)
                   and isinstance(datos.get(k), str)), None)
    m = re.match(r"^ari:cloud:loom:([^:]+):workspace/(.+)$", workspace_arn or "")
    if suelto and m:
        return f"ari:cloud:loom:{m.group(1)}:folder/activation/{m.group(2)}/{suelto}"
    return None


def desde_entorno(*, http=requests) -> Loom:
    email = os.getenv("ATLASSIAN_EMAIL", "").strip()
    token = os.getenv("ATLASSIAN_API_TOKEN", "").strip()
    sitio = os.getenv("LOOM_SITIO", "").strip()
    faltan = [n for n, v in (("ATLASSIAN_EMAIL", email), ("ATLASSIAN_API_TOKEN", token),
                             ("LOOM_SITIO", sitio)) if not v]
    if faltan:
        raise FaltaConfig(f"Falta en el .env: {', '.join(faltan)}")
    return Loom(ClienteMCP(email, token, http=http), sitio)


# ------------------------------------------------------------------ lo que ya se subió

VERSION_ESTADO = 1


def estado_vacio() -> dict:
    return {"version": VERSION_ESTADO, "carpetas": {}, "videos": {}}


def cargar_estado(ruta: Path) -> dict:
    if not ruta.exists():
        return estado_vacio()
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if datos.get("version") != VERSION_ESTADO:
        raise ErrorLoom(f"{ruta.name} es de otra versión ({datos.get('version')}).")
    datos.setdefault("carpetas", {})
    datos.setdefault("videos", {})
    return datos


def guardar_estado(estado: dict, ruta: Path) -> None:
    """Se guarda después de CADA paso: si se corta, volver a correr sigue donde iba."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ruta)


def titulo_de(leccion) -> str:
    return f"{leccion.curso} · {leccion.orden}. {leccion.titulo}"


# ------------------------------------------------------------------ qué se sube

@dataclass(frozen=True)
class Pieza:
    """Un video por subir. `archivo` (ruta dentro de la carpeta de videos, con «/») es la
    llave en loom.json: vale igual si el video viene del catálogo o de la lista."""
    archivo: str
    titulo: str                   # el que se le pone en Loom
    curso: str | None             # su carpeta en Loom; None = queda suelto
    nombre: str                   # el fileName que se declara, sin extensión (ASCII)
    leccion_id: str | None = None


def _llave(ruta: str) -> str:
    """Para comparar nombres: «/», NFC (una Mac guarda los acentos separados) y sin mayúsculas."""
    return unicodedata.normalize("NFC", ruta.replace("\\", "/")).casefold()


def pieza_de_leccion(leccion) -> Pieza:
    return Pieza(archivo=leccion.archivo.replace("\\", "/"), titulo=titulo_de(leccion),
                 curso=leccion.curso, nombre=leccion.id, leccion_id=leccion.id)


def pieza_de_archivo(archivo: str, lecciones: list) -> Pieza:
    """Si el video está en el catálogo, sale de su lección. Si no, curso y título salen del
    nombre como en `catalogo-borrador` («Bot WPP/FIA_WPP_4_Conexion API.mp4» → curso de esa
    carpeta en el catálogo, o «Bot WPP»; título «4. Conexion API»)."""
    from pipeline import aula_borrador
    for l in lecciones:
        if l.archivo and _llave(l.archivo) == _llave(archivo):
            return pieza_de_leccion(l)
    v = aula_borrador.leer_video(archivo, 1)
    curso = v.carpeta
    if curso:
        curso = next((l.curso for l in lecciones if l.archivo and
                      _llave(l.archivo).split("/")[0] == _llave(v.carpeta)), curso)
    titulo = f"{v.orden}. {v.titulo}" if v.orden and v.titulo else (v.titulo or Path(archivo).stem)
    return Pieza(archivo=archivo, titulo=f"{curso} · {titulo}" if curso else titulo, curso=curso,
                 nombre=aula_borrador.slug(Path(archivo).stem) or "video")


ENCABEZADO_LISTA = """\
# Los videos que van: `subir-loom --lista` los sube a Loom y `catalogo-borrador --lista`
# arma con ellos el borrador del catálogo (el RAG). Uno por línea, con la ruta dentro de la carpeta de videos (como los muestra el
# comando `videos`). También sirve solo el nombre del archivo, si no hay otro igual.
# Borra (o pon # al inicio de) los que NO quieras subir. Las líneas con # no cuentan.
"""


def _comparable(texto: str) -> str:
    """Sin acentos, sin mayúsculas y sin espacios en las orillas: «Empieza aqui fix» encuentra
    la carpeta «Empieza aquí FIX» aunque en la terminal no se pueda escribir la «í»."""
    sin = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin.casefold().split())


def carpeta_excluida(archivo: str, excluir) -> str | None:
    """La carpeta de `excluir` en la que está el video, en cualquier nivel, o None."""
    claves = {_comparable(e.strip().strip("/\\")): e for e in excluir}
    for parte in archivo.replace("\\", "/").split("/")[:-1]:
        if _comparable(parte) in claves:
            return claves[_comparable(parte)]
    return None


def texto_lista_inicial(archivos: list[tuple[str, int]], excluir=()) -> str:
    """La lista para editar, agrupada por carpeta. Van comentados (no se suben) los de
    0 bytes y los que están en una carpeta de `excluir`: se ven, y quitar el # los regresa."""
    lineas = [ENCABEZADO_LISTA]
    actual = None
    for rel, tam in archivos:
        carpeta = rel.split("/", 1)[0] if "/" in rel else "(sueltos, sin carpeta)"
        if carpeta != actual:
            lineas.append(f"\n# ===== {carpeta} =====")
            actual = carpeta
        fuera = carpeta_excluida(rel, excluir)
        if tam == 0:
            lineas.append(f"# (0 bytes, no tiene video) {rel}")
        elif fuera:
            lineas.append(f"# (carpeta fuera: {fuera}) {rel}")
        else:
            lineas.append(rel)
    return "\n".join(lineas) + "\n"


def leer_texto(ruta: Path) -> str:
    """El Bloc de notas de Windows guarda en UTF-8 (a veces con BOM) o en ANSI."""
    datos = ruta.read_bytes()
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252")


def leer_lista(texto: str, disponibles: list[str], carpeta: Path | None = None
               ) -> tuple[list[str], list[str]]:
    """(rutas encontradas, en el orden de la lista y sin repetir; errores, uno por línea).
    Cada línea es la ruta dentro de la carpeta de videos, la ruta completa o solo el nombre."""
    por_ruta = {_llave(d): d for d in disponibles}
    por_nombre: dict[str, list[str]] = {}
    for d in disponibles:
        por_nombre.setdefault(_llave(d).rsplit("/", 1)[-1], []).append(d)
    base = _llave(str(carpeta)).rstrip("/") + "/" if carpeta else None
    rutas, errores = [], []
    for n, cruda in enumerate(texto.splitlines(), 1):
        linea = cruda.strip().strip('"').strip("'").strip()
        if not linea or linea.startswith("#"):
            continue
        llave = _llave(linea)
        if base and llave.startswith(base):
            llave = llave[len(base):]
        elif re.match(r"^[a-z]:/|^/", llave):
            errores.append(f"línea {n}: «{linea}» no está dentro de la carpeta de videos")
            continue
        if "/" in llave:
            encontrada = por_ruta.get(llave)
            if not encontrada:
                errores.append(f"línea {n}: no existe «{linea}» en la carpeta de videos")
                continue
        else:
            candidatos = por_nombre.get(llave, [])
            if len(candidatos) != 1:
                errores.append(f"línea {n}: no existe «{linea}» en la carpeta de videos" if not candidatos
                               else f"línea {n}: hay {len(candidatos)} videos llamados «{linea}» "
                                    f"({', '.join(candidatos)}): escribe también la carpeta")
                continue
            encontrada = candidatos[0]
        if encontrada not in rutas:
            rutas.append(encontrada)
    return rutas, errores
