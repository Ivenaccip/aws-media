"""La foto de Skool de cada miembro, en nuestro S3 (22 dic 2026, lo pidió el dueño).

El camino: se lee la lista (`pipeline/skool_lista.py`), se quitan repetidos, se sabe quién es quién
(`enlazar`), se copia cada foto a `miembros/<al azar>.jpg` y se anota en su fila de `miembros`. La usa
el buscador de «Encuentra tu lugar» (`server/os_entrar_api.py`).

QUIÉN ES QUIÉN. El export de Skool no trae ids y el `skool_id` que manda StickyHive es casi seguro de
StickyHive (su `author_member_uid` tiene otra forma que el id de Skool). Por eso el id de verdad se
guarda aparte, en `skool_uid`, y la primera vez se liga con algo que no deje dudas, en este orden:

  1. `skool_uid`: ya se había ligado. Es lo normal desde la segunda vez.
  2. `skool_id`, si resulta que sí es el id de Skool (o el de su membresía).
  3. El correo, si Skool lo manda.
  4. El nombre completo Y el día en que entró, y solo si nadie más de los dos lados coincide.

El nombre solo NUNCA alcanza: dos «Ana López» y una se queda con la cara de la otra. Lo que no queda
claro se cuenta como dudoso, se queda con sus iniciales y el dueño lo une con `tools/skool_fotos.py`.

LA FOTO. Se baja solo de `assets.skool.com`, por https, sin redirecciones y con tope de tamaño. Se
vuelve a guardar desde cero: cuadrada, de 192 px, en JPEG y sin sus metadatos (una foto de celular
puede traer el lugar donde se tomó). Una foto que no cambió no se vuelve a bajar.

Ni nombres, ni correos, ni ligas en los logs: solo cuentas y la clase del error.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import re
import secrets
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import timedelta
from threading import Lock
from urllib.parse import urlsplit

from pipeline import invitaciones as inv
from pipeline import skool_lista as sl

log = logging.getLogger("skool_fotos")

PREFIJO = "miembros/"
HOSTS_FOTO = frozenset({"assets.skool.com"})
FOTO_MAXIMO = 12 * 1024 * 1024
PIXELES_MAXIMO = 40_000_000
LADO = 192
CALIDAD = 82
TIMEOUT_S = 15
PAUSA_FOTO_S = 0.2
FALLOS_SEGUIDOS = 5                  # tantas fotos seguidas sin bajar = no es la foto, es el sitio
# El «día en que entró» del export no dice su zona horaria: se aceptan hasta 26 horas de diferencia.
MARGEN_ENTRADA = timedelta(hours=26)
# La del aviso de StickyHive (`skool_entro`) sí es exacta: llega a los ~11 minutos. Un alta usa este
# margen para todo, porque solo ve dos páginas de la lista: con el ancho, una homónima de ayer pasaría.
MARGEN_ALTA = timedelta(hours=2)

VAR_BUSCADOR = "FOTOS_BUSCADOR"      # «1» = el buscador de Entrar enseña la foto (lo pone el CDK)

_KEY_OK = re.compile(r"^miembros/[0-9a-f]{32}\.jpg$")


class FotoError(Exception):
    """La foto no se pudo traer o no sirve. Lleva solo un código."""


# ---------------------------------------------------------------------------
# quién es quién

@dataclass
class Enlace:
    pares: list[tuple[dict, sl.Persona, str]] = field(default_factory=list)   # (fila, persona, cómo)
    dudosos: list[tuple[dict, list[sl.Persona]]] = field(default_factory=list)
    sin_persona: int = 0             # filas nuestras que no salieron en la lista
    sin_fila: int = 0                # personas de Skool que no tenemos


def _id(valor) -> str:
    """Un id sin guiones y en minúsculas: «1DF9-00…» y «1df900…» son el mismo."""
    return re.sub(r"[^0-9a-z]", "", str(valor or "").lower())


def _cerca(fila: dict, p: sl.Persona, margen: timedelta) -> bool | None:
    """¿Entraron a la vez? `margen` es para la fecha del CSV; la del aviso de StickyHive es exacta. None
    si a alguno de los dos le falta la fecha: no se sabe."""
    cerca = []
    for campo, tope in (("ingreso", margen), ("skool_entro", MARGEN_ALTA)):
        try:
            nuestra = inv.fecha(fila.get(campo))
        except ValueError:
            nuestra = None
        if nuestra is not None and p.entro is not None:
            cerca.append(abs(nuestra - p.entro) <= tope)
    return any(cerca) if cerca else None


def enlazar(filas: list[dict], personas: list[sl.Persona], *,
            margen: timedelta = MARGEN_ENTRADA) -> Enlace:
    """Une cada fila con su persona de Skool. Una persona es de una sola fila y al revés: si un paso
    da más de una respuesta, esos quedan dudosos y no se les pone foto. `margen` es qué tan cerca hay que
    haber entrado para ligarse por nombre; quién más PODRÍA ser se busca siempre con el margen ancho."""
    salida = Enlace()
    libres_f = {f["pk"]: f for f in filas}
    libres_p = {p.uid: p for p in personas}
    en_duda: dict[str, list[sl.Persona]] = {}

    def paso(como: str, coincide, seguro=lambda f, p: True) -> None:
        """`coincide(fila)` → las personas libres que le podrían tocar. Solo se une lo que es uno a uno
        y además `seguro`."""
        de_fila = {pk: coincide(f) for pk, f in libres_f.items()}
        veces = Counter(p.uid for ps in de_fila.values() for p in ps)
        for pk, ps in de_fila.items():
            if len(ps) == 1 and veces[ps[0].uid] == 1 and seguro(libres_f[pk], ps[0]):
                salida.pares.append((libres_f.pop(pk), libres_p.pop(ps[0].uid), como))
                en_duda.pop(pk, None)
            elif ps:
                en_duda[pk] = ps

    def por(llaves_p, llave_f):
        indice: dict[str, dict[str, sl.Persona]] = {}
        for p in libres_p.values():
            for llave in filter(None, llaves_p(p)):
                indice.setdefault(llave, {})[p.uid] = p
        return lambda f: list(indice.get(llave_f(f), {}).values()) if llave_f(f) else []

    paso("skool_uid", por(lambda p: [_id(p.uid)], lambda f: _id(f.get("skool_uid"))))
    # quien ya tiene su id ligado no se vuelve a adivinar por otro lado: si hoy no salió, no salió
    ligadas = [libres_f.pop(pk) for pk in [k for k, f in libres_f.items() if f.get("skool_uid")]]
    # dos filas con el mismo id: una de las dos está mal, y solo el dueño sabe cuál
    repetidas = [(f, en_duda.pop(f["pk"])) for f in ligadas if f["pk"] in en_duda]
    for uid in {p.uid for _, ps in repetidas for p in ps}:
        libres_p.pop(uid, None)
    salida.dudosos += repetidas
    paso("skool_id", por(lambda p: [_id(p.uid), _id(p.membresia)], lambda f: _id(f.get("skool_id"))))
    paso("correo", por(lambda p: [p.correo or ""], lambda f: f.get("correo") or f["pk"]))

    nombres: dict[str, list[sl.Persona]] = {}
    for p in libres_p.values():
        if n := inv.nombre_normal(p.nombre):
            nombres.setdefault(n, []).append(p)

    def homonimos(f: dict) -> list[sl.Persona]:
        n = inv.nombre_normal(f.get("nombre") or "")
        return [p for p in nombres.get(n, []) if p.uid in libres_p] if n else []

    # Un homónimo sin fecha también cuenta como posible: mientras exista, nadie es el único.
    paso("nombre_y_fecha",
         lambda f: [p for p in homonimos(f) if _cerca(f, p, MARGEN_ENTRADA) is not False
                    and (not p.correo or p.correo == (f.get("correo") or f["pk"]))],
         lambda f, p: _cerca(f, p, margen) is True)
    dudosas = [(f, en_duda.get(pk) or homonimos(f)) for pk, f in libres_f.items()]
    dudosas = [(f, ps) for f, ps in dudosas if ps]
    salida.dudosos += dudosas
    salida.sin_persona = len(libres_f) - len(dudosas) + len(ligadas) - len(repetidas)
    salida.sin_fila = len(libres_p)
    return salida


# ---------------------------------------------------------------------------
# la foto

def liga_valida(url: str | None) -> bool:
    try:
        u = urlsplit(url or "")
        return (u.scheme == "https" and (u.hostname or "").lower() in HOSTS_FOTO
                and u.port in (None, 443) and not u.username and not u.password)
    except ValueError:
        return False


def fuente_de(url: str) -> str:
    """La huella de la liga: si no cambia, la foto es la misma."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def bajar(url: str, http=None) -> bytes:
    """Los bytes de la foto. Sin cookies y sin seguir redirecciones."""
    if not liga_valida(url):
        raise FotoError("liga")
    if http is None:
        import requests
        http = requests
    try:
        r = http.get(url, headers={"User-Agent": sl.AGENTE, "Accept": "image/*"},
                     timeout=TIMEOUT_S, allow_redirects=False, stream=True)
    except Exception:  # noqa: BLE001
        raise FotoError("red") from None
    try:
        if r.status_code != 200:
            raise FotoError(f"http_{r.status_code}")
        partes, n = [], 0
        for trozo in r.iter_content(65536):
            n += len(trozo)
            if n > FOTO_MAXIMO:
                raise FotoError("grande")
            partes.append(trozo)
        return b"".join(partes)
    except FotoError:
        raise
    except Exception:  # noqa: BLE001 — se cortó a media descarga
        raise FotoError("red") from None
    finally:
        r.close()


def achicar(datos: bytes) -> bytes:
    """Cuadrada, de 192 px, en JPEG y sin metadatos."""
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(datos), formats=("JPEG", "PNG", "WEBP", "GIF")) as im:
            if im.width * im.height > PIXELES_MAXIMO:
                raise FotoError("grande")
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":                       # transparencias sobre blanco, no sobre negro
                rgba = im.convert("RGBA")
                im = Image.new("RGB", rgba.size, "white")
                im.paste(rgba, mask=rgba.getchannel("A"))
            im = ImageOps.fit(im, (LADO, LADO), Image.Resampling.LANCZOS)
            limpia = Image.new("RGB", im.size)         # imagen nueva: no hereda EXIF ni comentarios
            limpia.paste(im)
        salida = io.BytesIO()
        limpia.save(salida, "JPEG", quality=CALIDAD, optimize=True)
        return salida.getvalue()
    except FotoError:
        raise
    except Exception:  # noqa: BLE001 — no es una imagen, o viene rota
        raise FotoError("imagen") from None


def key_nueva() -> str:
    """Al azar: la key no dice de quién es."""
    return f"{PREFIJO}{secrets.token_hex(16)}.jpg"


def aplicar(enlace: Enlace, *, s3, bucket: str, http=None, dormir=time.sleep, sigue=None) -> Counter:
    """Anota los ids y copia las fotos que falten. `sigue()` en False la corta (se acaba el tiempo);
    como lo que no cambió se salta, volver a correrla retoma donde iba."""
    from pipeline.dynamo import skool_fotos as dyn
    hecho: Counter = Counter()
    # Primero todos los ids, que es rápido: así pasa poco entre leer las filas y ligarlas.
    pares = []
    for fila, p, como in enlace.pares:
        if _id(fila.get("skool_uid")) != _id(p.uid):
            if not dyn.ligar(fila["pk"], p.uid):       # se fue la fila, o ya se ligó a otro id
                hecho["sin_ligar"] += 1
                continue
            fila = {**fila, "skool_uid": p.uid}
            hecho[f"por_{como}"] += 1
        pares.append((fila, p))
    for fila, _ in enlace.dudosos:                      # dos filas con el mismo id: ninguna se enseña
        if fila.get("skool_uid") and fila.get("foto_fuente"):
            dyn.soltar_foto(fila["pk"])
    seguidas = 0
    for n, (fila, p) in enumerate(pares):
        if sigue is not None and not sigue():
            hecho["pendientes"] = len(pares) - n
            break
        if fila.get("foto_oculta"):
            hecho["ocultas"] += 1
            continue
        if not liga_valida(p.foto):
            if not p.foto and fila.get("foto_fuente"):   # la quitó en Skool: aquí también deja de salir
                dyn.soltar_foto(fila["pk"])
                hecho["retiradas"] += 1
            else:
                hecho["sin_foto"] += 1
            continue
        fuente = fuente_de(p.foto)
        if fila.get("foto_key") and fila.get("foto_fuente") == fuente:
            hecho["iguales"] += 1
            seguidas = 0
            continue
        try:
            jpeg = achicar(bajar(p.foto, http))
        except FotoError as err:
            hecho["con_error"] += 1
            log.warning("skool_fotos: una foto no se copió (%s)", err)
            seguidas = 0 if str(err) in ("imagen", "grande") else seguidas + 1
            if seguidas >= FALLOS_SEGUIDOS:
                hecho["detenida"] = 1
                break
            continue
        seguidas = 0
        # La key se anota ANTES de subir: así no hay archivo en S3 que ninguna fila conozca, y `quitar`
        # siempre lo puede borrar.
        key = dyn.reservar_key(fila["pk"], fila["skool_uid"], key_nueva())
        if key is None:                                  # pidió quitarla, o el dueño la unió a otro id
            hecho["ocultas"] += 1
            continue
        s3.put_object(Bucket=bucket, Key=key, Body=jpeg, ContentType="image/jpeg",
                      CacheControl="private, no-store")
        if dyn.guardar_foto(fila["pk"], fila["skool_uid"], fuente):
            hecho["nuevas"] += 1
        else:                                            # cambió mientras subía: que no se enseñe esta
            dyn.soltar_foto(fila["pk"])
            hecho["ocultas"] += 1
        dormir(PAUSA_FOTO_S)
    return hecho


# ---------------------------------------------------------------------------
# el buscador de «Encuentra tu lugar»

_CACHE_MAXIMO = 300                  # ~8 KB cada una
_cache: OrderedDict[tuple[str, str], str] = OrderedDict()
_candado = Lock()
_s3 = None


def olvidar_cache() -> None:
    global _s3
    with _candado:
        _cache.clear()
        _s3 = None


def _cliente_s3():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config
        _s3 = boto3.client("s3", config=Config(connect_timeout=2, read_timeout=2,
                                               retries={"max_attempts": 1}))
    return _s3


def _en_linea(fila: dict) -> str | None:
    # sin `foto_fuente` no se enseña: la key está reservada, pero la foto no es (o ya no es) la suya
    key, fuente = fila.get("foto_key"), str(fila.get("foto_fuente") or "")
    if fila.get("foto_oculta") or not fuente or not isinstance(key, str) or not _KEY_OK.match(key):
        return None
    with _candado:
        if (key, fuente) in _cache:
            _cache.move_to_end((key, fuente))
            return _cache[(key, fuente)]
    try:
        datos = _cliente_s3().get_object(Bucket=os.environ["MEDIA_BUCKET"], Key=key)["Body"].read()
    except Exception as err:  # noqa: BLE001 — sin foto se ven sus iniciales: buscar no se cae
        log.warning("skool_fotos: no se leyó una foto (%s)", type(err).__name__)
        return None
    uri = "data:image/jpeg;base64," + base64.b64encode(datos).decode()
    with _candado:
        _cache[(key, fuente)] = uri
        while len(_cache) > _CACHE_MAXIMO:
            _cache.popitem(last=False)
    return uri


def para_buscador(filas: list[dict]) -> list[str | None]:
    """La foto de cada fila como `data:`, o None. Va dentro de la respuesta de la búsqueda, así que no
    hay una dirección pública de la foto que se pueda guardar, adivinar o compartir, y cuenta en el
    mismo límite por IP. Apagado (FOTOS_BUSCADOR), todas None."""
    if os.getenv(VAR_BUSCADOR) != "1" or not filas:
        return [None] * len(filas)
    from concurrent.futures import ThreadPoolExecutor
    if any(f.get("foto_key") for f in filas):
        _cliente_s3()                # se arma una vez, antes de los hilos
    with ThreadPoolExecutor(max_workers=len(filas)) as hilos:
        return list(hilos.map(_en_linea, filas))
