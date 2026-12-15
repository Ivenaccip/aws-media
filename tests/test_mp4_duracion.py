"""E3: medir la duración de una clase leyendo solo el índice del MP4 (pipeline/mp4_duracion.py).

Los archivos se arman aquí, caja por caja (sin ffmpeg): un video de 678.8 MB con el índice al final se
«lee» con una función que calcula los bytes sin tenerlos en memoria."""
from __future__ import annotations

import struct

from pipeline import mp4_duracion as m


def caja(tipo: bytes, contenido: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(contenido), tipo) + contenido


def mvhd(escala: int, dur: int, version: int = 0) -> bytes:
    if version == 1:
        cuerpo = bytes([1, 0, 0, 0]) + struct.pack(">QQIQ", 0, 0, escala, dur)
    else:
        cuerpo = bytes(4) + struct.pack(">IIII", 0, 0, escala, dur)
    return caja(b"mvhd", cuerpo + bytes(80))


def trak(manejador: bytes) -> bytes:
    hdlr = caja(b"hdlr", bytes(4) + bytes(4) + manejador + bytes(12) + b"\0")
    return caja(b"trak", caja(b"tkhd", bytes(84)) + caja(b"mdia", caja(b"mdhd", bytes(24)) + hdlr))


def moov(escala=1000, dur=75_500, version=0, pistas=(b"vide", b"soun"), extra=b"") -> bytes:
    return caja(b"moov", mvhd(escala, dur, version) + b"".join(trak(p) for p in pistas) + extra)


FTYP = caja(b"ftyp", b"isom" + bytes(4) + b"isomiso2avc1mp41")


class Archivo:
    """Un archivo hecho de partes: bytes de verdad o «relleno» de N bytes que no se guardan."""

    def __init__(self, *partes):
        self.partes = partes
        self.lecturas: list[tuple[int, int]] = []

    @property
    def tamano(self) -> int:
        return sum(p if isinstance(p, int) else len(p) for p in self.partes)

    def leer(self, inicio: int, n: int) -> bytes:
        self.lecturas.append((inicio, n))
        salida, pos = bytearray(), 0
        for p in self.partes:
            largo = p if isinstance(p, int) else len(p)
            a, b = max(inicio, pos), min(inicio + n, pos + largo)
            if a < b:
                salida += bytes(b - a) if isinstance(p, int) else p[a - pos:b - pos]
            pos += largo
        return bytes(salida)


def mdat_grande(n: int) -> tuple[bytes, int]:
    """La cabecera de un mdat de 64 bits (size == 1) y cuántos bytes de relleno lleva."""
    return struct.pack(">I4sQ", 1, b"mdat", 16 + n), n


def test_el_indice_al_principio():
    a = Archivo(FTYP, moov(), caja(b"mdat", bytes(1000)))
    assert m.medir(a.leer, a.tamano) == {"duracion_s": 75.5, "video": True, "audio": True}
    assert len(a.lecturas) == 3


def test_un_video_de_678_mb_con_el_indice_al_final_se_mide_en_pocas_lecturas():
    cab, relleno = mdat_grande(678_800_000)
    a = Archivo(FTYP, caja(b"free"), cab, relleno, moov(escala=600, dur=600 * 3720))
    assert a.tamano > 678_000_000
    assert m.medir(a.leer, a.tamano)["duracion_s"] == 3720.0
    assert len(a.lecturas) <= 5, "nunca se lee el mdat"
    assert max(n for _, n in a.lecturas) < 10_000


def test_mvhd_de_64_bits():
    a = Archivo(FTYP, moov(escala=90_000, dur=90_000 * 4000 + 45_000, version=1))
    assert m.medir(a.leer, a.tamano)["duracion_s"] == 4000.5


def test_un_mp4_fragmentado_toma_la_duracion_de_mehd():
    mvex = caja(b"mvex", caja(b"mehd", bytes(4) + struct.pack(">I", 61_000)))
    a = Archivo(FTYP, moov(dur=0, extra=mvex))
    assert m.medir(a.leer, a.tamano)["duracion_s"] == 61.0


def test_sin_duracion_sin_video_o_sin_indice_es_none():
    for partes in ((FTYP, moov(dur=0)),                         # fragmentado sin mehd
                   (FTYP, moov(pistas=(b"soun",))),             # solo audio
                   (FTYP, caja(b"mdat", bytes(100))),           # sin moov
                   (b"<MPD xmlns='urn:mpeg:dash'>" + bytes(40),),   # no es un MP4
                   (bytes(64),),                                # ceros
                   (FTYP, struct.pack(">I4s", 4, b"moov")),     # caja rota
                   (FTYP, struct.pack(">I4s", 10_000, b"moov") + bytes(20))):   # más grande que el archivo
        a = Archivo(*partes)
        assert m.medir(a.leer, a.tamano) is None, partes


def test_un_indice_demasiado_grande_no_se_lee():
    a = Archivo(FTYP, struct.pack(">I4s", m.MAX_MOOV + 9, b"moov"), m.MAX_MOOV + 1)
    assert m.medir(a.leer, a.tamano) is None
    assert all(n <= 16 for _, n in a.lecturas), "no se pide el índice gigante"


def test_un_archivo_de_puras_cajas_pequenas_no_se_recorre_para_siempre():
    a = Archivo(FTYP, *(caja(b"free") for _ in range(m.MAX_CAJAS + 10)), moov())
    assert m.medir(a.leer, a.tamano) is None
    assert len(a.lecturas) == m.MAX_CAJAS
