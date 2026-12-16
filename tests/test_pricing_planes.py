"""OS·36 — los planes fijos del dueño en tools/pricing.json (Pinecone, StickyHive y Zapier).

Lo que se prueba es lo que dijo el dueño el 13 dic 2026 y nada más: cero dólares por uso, el
nombre del plan y de dónde salió el dato. Ningún monto de suscripción se inventa.
"""
from __future__ import annotations

import json
from pathlib import Path

PRICING = Path(__file__).resolve().parent.parent / "tools" / "pricing.json"


def _planes() -> dict:
    return json.loads(PRICING.read_text(encoding="utf-8"))["planes_del_dueno"]


def test_los_tres_servicios_no_cobran_por_uso():
    planes = _planes()
    for servicio, plan in (("pinecone", "capa gratuita"), ("stickyhive", "suscripción"), ("zapier", "suscripción")):
        assert planes[servicio]["plan"] == plan
        assert planes[servicio]["usd_por_uso"] == 0


def test_dice_de_donde_salio_y_no_inventa_montos():
    planes = _planes()
    assert planes["verified_on"] == "2026-12-13"
    assert "dueño" in planes["fuente"]
    for servicio in ("pinecone", "stickyhive", "zapier"):
        assert not any(k.startswith("usd_por_mes") for k in planes[servicio])


def test_pinecone_no_promete_limites():
    assert "dashboard de Pinecone" in _planes()["pinecone"]["nota"]
