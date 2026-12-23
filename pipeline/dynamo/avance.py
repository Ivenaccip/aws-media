"""OS·44 — la ficha y el avance del roadmap de cada persona, en DynamoDB.

Hasta OS·44 el OS guardaba todo en el navegador (`os/src/state/store.tsx`, localStorage): otro
equipo u otro navegador empezaba de cero. Aquí vive la copia de verdad.

Solo DynamoDB: nace después de la migración y nunca vivió en Aurora, así que no pasa por
`pipeline/db.py` (`@_os`). El API (`server/os_avance_api.py`) exige `OS_BACKEND=dynamo`.

DÓNDE. En la fila del miembro (`docs/os-v4/MIGRACION-DYNAMO.md` §1.D: «avance del OS → os-miembros»):

    miembros  pk=<correo en minúsculas>  sk="MIEMBRO"
      os              el avance (mapa, ver CAMPOS): lo que la persona eligió y lleva
      os_version      sube 1 en cada guardado: dos equipos no se pisan sin saberlo
      os_actualizado  «2026-12-13 18:20:00.123456» (UTC, `base.texto_utc`), el último guardado
      os_empezo       el primer guardado
      os_avanzo       la última vez que `hechos` subió: con esto el panel calcula «enfriándose»

    actividad  pk=<correo>  sk="<instante UTC>#PASO#<hechos, 2 cifras>"  tipo="PASO"
      de, a           cada vez que `hechos` sube (para «Su historia» en el panel)

Se escriben con `update_item` de esos campos sueltos: lo del export de Skool, el `sub` y el
estado de invitaciones no se tocan. La fila se encuentra desde el login por el índice `por_sub`
(OS·78 deja ahí el sub la primera vez que la persona entra). Sin fila, no se crea nada: quien
llama responde «tu cuenta todavía no está lista».

NO se guarda lo que se calcula: las medallas (`os/src/lib/medallas.ts`), la semana
(`os/src/lib/mapa.ts`) ni el estado del panel (nuevo, constante, enfriándose…) salen de estos
campos. Tampoco lo que viene de otro lado: nombre, correo y plan.

VERSIÓN. Guardar pide la versión que la persona leyó; si en medio guardó otro equipo, no escribe
y devuelve lo que hay (quien llama responde 409 y el front decide). La versión 0 es «nunca guardó».
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path

from boto3.dynamodb.conditions import Key

from pipeline.dynamo import base
from pipeline.dynamo.invitaciones import SK_MIEMBRO

log = logging.getLogger("dynamo.avance")

ROOT = Path(__file__).resolve().parents[2]
CAMINOS = ROOT / "media" / "library" / "aula" / "caminos.json"

HORAS_MAX = 12                  # = HORAS_MAX de os/src/state/store.tsx
PASOS = 16                      # pasos del roadmap: `hechos` va de 0 a 16
MAX_TEXTO = 2000                # lo que escribió en «Cuéntanos»
MAX_CORTO = 80                  # una opción de la ficha (para, nivel, busca)
MAX_FICHA = 300                 # cada una de las 4 llaves de la ficha
MAX_PARA = 8
MAX_MARCAS = 60                 # misiones / cerrados
LLAVES_FICHA = ("meta", "hoy", "tiempo", "freno")   # = LLAVES de os/src/lib/ficha.ts
_MARCA = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_INVALIDO = re.compile("[\x00\ud800-\udfff]")

# campo → valor si no viene (el mismo arranque que INICIAL de store.tsx, sin nombre ni correo)
CAMPOS: dict[str, object] = {
    "texto": "",
    "para": [],
    "nivel": "",
    "busca": "",
    "camino": "",
    "horas": 3,
    "armado": False,
    "sencillo": False,
    "hechos": 0,
    "misiones": {},
    "cerrados": {},
    "ficha": {},
}


class AvanceInvalido(ValueError):
    """El avance que mandó el front no se puede guardar. El mensaje dice qué campo."""


@lru_cache(maxsize=1)
def ids_de_caminos() -> frozenset[str]:
    """Los ids de `media/library/aula/caminos.json` (desde-cero, mi-negocio…)."""
    datos = json.loads(CAMINOS.read_text(encoding="utf-8"))
    return frozenset(c["id"] for c in datos["caminos"])


# ---------------------------------------------------------------------------
# validar

def _texto(campo: str, v, maximo: int) -> str:
    if not isinstance(v, str):
        raise AvanceInvalido(f"«{campo}» debe ser texto")
    v = v.strip()
    if len(v) > maximo:
        raise AvanceInvalido(f"«{campo}» pasa de {maximo} caracteres")
    if _INVALIDO.search(v):
        raise AvanceInvalido(f"«{campo}» trae caracteres inválidos")
    return v


def _entero(campo: str, v, minimo: int, maximo: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not minimo <= v <= maximo:
        raise AvanceInvalido(f"«{campo}» debe ser un entero de {minimo} a {maximo}")
    return v


def _booleano(campo: str, v) -> bool:
    if not isinstance(v, bool):
        raise AvanceInvalido(f"«{campo}» debe ser true o false")
    return v


def _marcas(campo: str, v) -> dict[str, bool]:
    """{"sesion": true, "herr": true}: solo se guardan las que están en true."""
    if not isinstance(v, dict) or len(v) > MAX_MARCAS:
        raise AvanceInvalido(f"«{campo}» debe ser un objeto de hasta {MAX_MARCAS} marcas")
    for k, x in v.items():
        if not _MARCA.match(k) or not isinstance(x, bool):
            raise AvanceInvalido(f"«{campo}» trae una marca inválida")
    return {k: True for k, x in sorted(v.items()) if x}


def validar(avance) -> dict:
    """El avance del front → el que se guarda: todos los campos de CAMPOS, limpios.

    Los que faltan toman su valor inicial; uno que no está en CAMPOS es un error (así un
    nombre mal escrito en el front no se pierde en silencio)."""
    if not isinstance(avance, dict):
        raise AvanceInvalido("el avance debe ser un objeto")
    sobran = sorted(set(avance) - set(CAMPOS))
    if sobran:
        raise AvanceInvalido(f"campos que no se guardan: {', '.join(sobran)}")
    a = {**CAMPOS, **avance}
    para = a["para"]
    if not isinstance(para, list) or len(para) > MAX_PARA:
        raise AvanceInvalido(f"«para» debe ser una lista de hasta {MAX_PARA} opciones")
    para = list(dict.fromkeys(_texto("para", x, MAX_CORTO) for x in para))
    camino = _texto("camino", a["camino"], MAX_CORTO)
    if camino and camino not in ids_de_caminos():
        raise AvanceInvalido(f"«camino» no es uno de {', '.join(sorted(ids_de_caminos()))}")
    ficha = a["ficha"]
    if not isinstance(ficha, dict) or set(ficha) - set(LLAVES_FICHA):
        raise AvanceInvalido(f"«ficha» solo lleva {', '.join(LLAVES_FICHA)}")
    return {
        "texto": _texto("texto", a["texto"], MAX_TEXTO),
        "para": [x for x in para if x],
        "nivel": _texto("nivel", a["nivel"], MAX_CORTO),
        "busca": _texto("busca", a["busca"], MAX_CORTO),
        "camino": camino,
        "horas": _entero("horas", a["horas"], 1, HORAS_MAX),
        "armado": _booleano("armado", a["armado"]),
        "sencillo": _booleano("sencillo", a["sencillo"]),
        "hechos": _entero("hechos", a["hechos"], 0, PASOS),
        "misiones": _marcas("misiones", a["misiones"]),
        "cerrados": _marcas("cerrados", a["cerrados"]),
        "ficha": {k: _texto(f"ficha.{k}", ficha[k], MAX_FICHA)
                  for k in LLAVES_FICHA if k in ficha},
    }


# ---------------------------------------------------------------------------
# leer y guardar

def fila_de(sub: str) -> dict | None:
    """La fila del miembro con ese sub (por el índice `por_sub`), o None si no tiene.

    El índice es de lectura eventual: justo después del primer login puede tardar un instante.
    Si dos filas lo tuvieran (un instante, mientras `cuentas.guardar_sub` lo mueve), no se
    adivina: None, y quien llama pide reintentar."""
    filas = [f for f in base.consultar_todo(base.tabla("miembros"), IndexName="por_sub",
                                            KeyConditionExpression=Key("sub").eq(sub))
             if f.get("sk") == SK_MIEMBRO]
    return filas[0] if len(filas) == 1 else None


def plan_de(fila: dict) -> str | None:
    """El plan del export de Skool que trae la fila («anual» o «mensual»); None si no es ninguno.

    No se guarda con el avance (lo escribe el export, no la persona): solo se devuelve para que
    el OS sepa qué beneficios abrir."""
    plan = fila.get("plan")
    return plan if plan in ("anual", "mensual") else None


def _vista(fila: dict) -> dict:
    f = base.limpio(fila)
    return {"avance": {**CAMPOS, **f["os"]} if f.get("os") else None,
            "version": int(f.get("os_version") or 0),
            "actualizado_en": f.get("os_actualizado"),
            "plan": plan_de(f)}


def leer(sub: str) -> dict | None:
    """{avance, version, actualizado_en, plan} de la persona; `avance` es None si nunca guardó.
    None si no tiene fila de miembro. Si DynamoDB falla, la excepción sale."""
    fila = fila_de(sub)
    if fila is None:
        return None
    # el índice trae una copia eventual: la fila se relee consistente por su llave
    fresca = base.tabla("miembros").get_item(Key={"pk": fila["pk"], "sk": SK_MIEMBRO},
                                             ConsistentRead=True).get("Item")
    if not fresca or fresca.get("sub") != sub:
        return None
    return _vista(fresca)


class VersionVieja(Exception):
    """Otro equipo guardó después de que la persona leyó. `actual` es lo que hay ahora."""

    def __init__(self, actual: dict):
        super().__init__("version_vieja")
        self.actual = actual


def guardar(sub: str, version: int, avance: dict) -> dict | None:
    """Guarda el avance YA VALIDADO (`validar`) si la versión es la que hay.

    Devuelve {avance, version, actualizado_en, plan} con la versión nueva; None si la persona no tiene
    fila de miembro. Lanza VersionVieja si otro equipo guardó en medio. Nunca crea la fila."""
    fila = fila_de(sub)
    if fila is None:
        return None
    ahora = base.texto_utc(base.ahora())
    nombres = {"#os": "os", "#v": "os_version", "#act": "os_actualizado",
               "#emp": "os_empezo", "#sub": "sub"}
    valores = {":os": avance, ":nueva": version + 1, ":ahora": ahora, ":sub": sub}
    if version == 0:
        condicion = "attribute_exists(pk) AND #sub = :sub AND attribute_not_exists(#v)"
    else:
        condicion = "attribute_exists(pk) AND #sub = :sub AND #v = :v"
        valores[":v"] = version
    try:
        r = base.tabla("miembros").update_item(
            Key={"pk": fila["pk"], "sk": SK_MIEMBRO},
            UpdateExpression="SET #os = :os, #v = :nueva, #act = :ahora, "
                             "#emp = if_not_exists(#emp, :ahora)",
            ConditionExpression=condicion, ExpressionAttributeNames=nombres,
            ExpressionAttributeValues=valores, ReturnValues="ALL_OLD")
    except Exception as err:  # noqa: BLE001 — solo la condición se traduce
        if not base.condicion_fallida(err):
            raise
        actual = leer(sub)
        if actual is None:                     # el sub se movió a otra fila
            return None
        raise VersionVieja(actual) from None
    antes = int(base.limpio((r.get("Attributes") or {}).get("os") or {}).get("hechos") or 0)
    if avance["hechos"] > antes:
        _anotar_paso(fila["pk"], antes, avance["hechos"], ahora)
    return {"avance": avance, "version": version + 1, "actualizado_en": ahora, "plan": plan_de(fila)}


def _anotar_paso(correo: str, de: int, a: int, ahora: str) -> None:
    """`hechos` subió: `os_avanzo` en la fila y una fila PASO en `actividad`. Es la historia,
    no el avance: si falla, el guardado ya quedó y solo se anota en el log (sin el correo)."""
    try:
        base.tabla("miembros").update_item(
            Key={"pk": correo, "sk": SK_MIEMBRO}, UpdateExpression="SET #av = :ahora",
            ExpressionAttributeNames={"#av": "os_avanzo"},
            ExpressionAttributeValues={":ahora": ahora})
        base.tabla("actividad").put_item(Item={
            "pk": correo, "sk": f"{ahora}#PASO#{a:02d}", "tipo": "PASO", "de": de, "a": a})
    except Exception as err:  # noqa: BLE001
        log.warning("avance: no se anotó el paso %s→%s (%s)", de, a, type(err).__name__)
