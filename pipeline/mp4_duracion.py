"""La duración de un MP4/MOV leyendo SOLO su índice (la caja `moov`), con lecturas parciales.

Para medir una clase grande (E3, 9-dic-2026): ffprobe sobre la liga firmada de S3 no terminaba en su
plazo con un video de 678.8 MB. Las grabaciones de OBS, Zoom y del teléfono suelen dejar el índice
AL FINAL del archivo, y ffprobe va y viene por la red hasta encontrarlo. Aquí se recorren las cajas
de primer nivel leyendo solo su cabecera (8 o 16 bytes) y saltando el resto (el `mdat`, que es casi
todo el archivo), y se lee el `moov` entero: unas pocas lecturas, sin importar el tamaño del video.

Las clases solo aceptan .mp4, .mov y .m4v (`pipeline/clases.EXTENSIONES`), todos de la familia ISO
BMFF, así que este lector basta; si no puede (otro formato, un MP4 fragmentado sin duración, un
índice roto), devuelve None y quien llama usa ffprobe como antes.

`leer(inicio, n)` es lo único que toca la red (en el API, un GET con Range a S3): devuelve hasta `n`
bytes desde `inicio`. Nada de aquí ejecuta ni interpreta el contenido más allá de los números de las
cajas, y todo tiene tope (cajas recorridas, tamaño del índice).
"""
from __future__ import annotations

import struct
from typing import Callable

MAX_CAJAS = 64                       # cajas de primer nivel que se recorren antes de rendirse
MAX_MOOV = 64 * 1024 ** 2            # un índice de más de esto no es el de una clase
TIPOS_INICIALES = (b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot", b"uuid")
_CONTENEDORES = (b"trak", b"mdia", b"mvex")


def _cajas(datos: bytes):
    """(tipo, contenido) de las cajas seguidas en `datos`; se detiene en la primera rota."""
    pos = 0
    while pos + 8 <= len(datos):
        tam, tipo = struct.unpack(">I4s", datos[pos:pos + 8])
        cab = 8
        if tam == 1:
            if pos + 16 > len(datos):
                return
            tam = struct.unpack(">Q", datos[pos + 8:pos + 16])[0]
            cab = 16
        elif tam == 0:
            tam = len(datos) - pos
        if tam < cab or pos + tam > len(datos):
            return
        yield tipo, datos[pos + cab:pos + tam]
        pos += tam


def _escala_y_duracion(contenido: bytes) -> tuple[int, int] | None:
    """mvhd / mdhd / mehd comparten forma: versión 0 = 32 bits, versión 1 = 64 bits."""
    if len(contenido) < 4:
        return None
    version = contenido[0]
    try:
        if version == 1:
            escala, dur = struct.unpack(">IQ", contenido[20:32])
        else:
            escala, dur = struct.unpack(">II", contenido[12:20])
    except struct.error:
        return None
    return escala, dur


def leer_moov(moov: bytes) -> dict | None:
    """{"duracion_s", "video", "audio"} del contenido de una caja `moov`, o None si no da."""
    mvhd = None
    pistas: list[str] = []
    fragmentado = None
    for tipo, cont in _cajas(moov):
        if tipo == b"mvhd":
            mvhd = _escala_y_duracion(cont)
        elif tipo == b"trak":
            for t2, c2 in _cajas(cont):
                if t2 == b"mdia":
                    for t3, c3 in _cajas(c2):
                        if t3 == b"hdlr" and len(c3) >= 12:
                            pistas.append(c3[8:12].decode("latin-1"))
        elif tipo == b"mvex":
            for t2, c2 in _cajas(cont):
                if t2 == b"mehd" and len(c2) >= 8:
                    # mehd no lleva escala: la de mvhd
                    version = c2[0]
                    try:
                        fragmentado = (struct.unpack(">Q", c2[4:12])[0] if version == 1
                                       else struct.unpack(">I", c2[4:8])[0])
                    except struct.error:
                        fragmentado = None
    if not mvhd or not mvhd[0]:
        return None
    escala, dur = mvhd
    if dur in (0, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF) and fragmentado:
        dur = fragmentado
    if dur in (0, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return None
    return {"duracion_s": dur / escala, "video": "vide" in pistas, "audio": "soun" in pistas}


def medir(leer: Callable[[int, int], bytes], tamano: int) -> dict | None:
    """La duración del archivo de `tamano` bytes, leyendo con `leer(inicio, n)`. None si no se pudo
    (no es MP4/MOV, no hay índice o no trae pista de video)."""
    pos = 0
    for i in range(MAX_CAJAS):
        if pos + 8 > tamano:
            return None
        cab = leer(pos, 16)
        if len(cab) < 8:
            return None
        tam, tipo = struct.unpack(">I4s", cab[:8])
        if i == 0 and tipo not in TIPOS_INICIALES:
            return None                          # no empieza como un MP4/MOV
        largo_cab = 8
        if tam == 1:
            if len(cab) < 16:
                return None
            tam = struct.unpack(">Q", cab[8:16])[0]
            largo_cab = 16
        elif tam == 0:
            tam = tamano - pos
        if tam < largo_cab:
            return None
        if tipo == b"moov":
            if tam > MAX_MOOV or pos + tam > tamano:
                return None
            datos = leer(pos + largo_cab, tam - largo_cab)
            if len(datos) != tam - largo_cab:
                return None
            r = leer_moov(datos)
            return r if r and r["video"] else None
        pos += tam
    return None
