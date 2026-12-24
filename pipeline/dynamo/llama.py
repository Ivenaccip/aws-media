"""La votación del nombre de la llama (la mascota del OS), en DynamoDB.

El dueño lo pidió el 24 dic 2026: una ventana con tres opciones (Lama, Lami u otro nombre que la
persona escriba). Votar da una insignia. Se vota hasta el 15 de enero de 2027, el día completo en
Ciudad de México. La ventana le sale UNA vez a cada quien, vote o no. Los nombres propuestos solo
los ve el admin, con el conteo. Lo sirve `server/os_llama_api.py`.

DÓNDE. En la fila del miembro, en dos campos sueltos (como el avance de OS·44, sin tocar lo demás):

    miembros  pk=<correo en minúsculas>  sk="MIEMBRO"
      llama_visto   «2026-12-24 18:20:00.123456» (UTC, `base.texto_utc`): la primera vez que vio la
                    ventana. Votar también lo pone.
      llama_voto    {"opcion": "lama" | "lami" | "otro", "nombre": "…" (solo con «otro"), "en": …}

NO va dentro de `os`: el PUT del avance reemplaza ese mapa entero y se llevaría el voto. Tampoco
se guarda la insignia: existe si hay voto. Si algún día se borra la fila del miembro, el voto se va
con ella (el 24 dic 2026 no hay ningún borrado de filas de miembro en el código).

UN VOTO. La escritura pide que `llama_voto` no exista: dos clics o dos equipos a la vez dejan un
solo voto, y el segundo recibe YaVotaste con lo que quedó. El voto no se cambia.
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from datetime import date, datetime, time, timedelta

from boto3.dynamodb.conditions import Attr

from pipeline.dynamo import avance, base
from pipeline.dynamo.invitaciones import SK_MIEMBRO

# La fecha de cierre vive SOLO aquí: el último día para votar, completo en Ciudad de México.
ULTIMO_DIA = date(2027, 1, 15)
CIERRE = datetime.combine(ULTIMO_DIA + timedelta(days=1), time(0), tzinfo=base.ZONA).astimezone(base.UTC)

OPCIONES = {"lama": "Lama", "lami": "Lami", "otro": None}
MAX_NOMBRE = 20
_CAMPOS_VOTO = {"opcion", "nombre"}
_PROHIBIDOS = {"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"}


class VotoInvalido(ValueError):
    """El voto que mandó el front no se puede guardar. El mensaje dice qué campo."""


class YaVotaste(Exception):
    """La persona ya tenía voto. `actual` es el estado con el voto que quedó."""

    def __init__(self, actual: dict):
        super().__init__("ya_votaste")
        self.actual = actual


def abierta(instante: datetime | None = None) -> bool:
    return (instante or base.ahora()) < CIERRE


def validar_nombre(v) -> str:
    """El nombre propuesto con «otro»: de 1 a 20 caracteres (NFC), sin espacios al principio ni al
    final, sin dos espacios seguidos y sin caracteres de control o invisibles."""
    if not isinstance(v, str):
        raise VotoInvalido("«nombre» debe ser texto")
    v = unicodedata.normalize("NFC", v)
    if not 0 < len(v) <= MAX_NOMBRE:
        raise VotoInvalido(f"«nombre» debe tener de 1 a {MAX_NOMBRE} caracteres")
    if v != v.strip() or "  " in v:
        raise VotoInvalido("«nombre» no puede llevar espacios de sobra")
    for c in v:
        if unicodedata.category(c) in _PROHIBIDOS or (c.isspace() and c != " "):
            raise VotoInvalido("«nombre» trae un carácter que no se puede guardar")
    return v


def validar_voto(cuerpo) -> tuple[str, str | None]:
    """El cuerpo del POST → (opcion, nombre). `nombre` solo cuenta con «otro»; con Lama o Lami se
    ignora. Lanza VotoInvalido."""
    if not isinstance(cuerpo, dict):
        raise VotoInvalido("el cuerpo debe ser un objeto")
    sobran = set(cuerpo) - _CAMPOS_VOTO
    if sobran:
        raise VotoInvalido(f"campo desconocido: {sorted(sobran)[0]}")
    opcion = cuerpo.get("opcion")
    if not isinstance(opcion, str) or opcion not in OPCIONES:
        raise VotoInvalido("«opcion» debe ser lama, lami u otro")
    if opcion != "otro":
        return opcion, None
    if "nombre" not in cuerpo:
        raise VotoInvalido("con «otro» hace falta «nombre»")
    return opcion, validar_nombre(cuerpo["nombre"])


# ---------------------------------------------------------------------------
# el estado de una persona

def estado(fila: dict | None, instante: datetime | None = None) -> dict:
    """Lo que ve la persona. Sin fila (la cuenta aún no está lista): no vio ni votó."""
    f = base.limpio(fila or {})
    voto = f.get("llama_voto") or None
    return {"abierta": abierta(instante), "visto": bool(f.get("llama_visto") or voto),
            "voto": {"opcion": voto["opcion"], "nombre": voto.get("nombre") or OPCIONES[voto["opcion"]]}
                    if voto else None,
            "insignia": bool(voto), "cierra": ULTIMO_DIA.isoformat()}


def _fila_fresca(sub: str) -> dict | None:
    """La fila del miembro con ese sub, releída consistente por su llave (el índice es eventual)."""
    fila = avance.fila_de(sub)
    if fila is None:
        return None
    fresca = base.tabla("miembros").get_item(Key={"pk": fila["pk"], "sk": SK_MIEMBRO},
                                             ConsistentRead=True).get("Item")
    return fresca if fresca and fresca.get("sub") == sub else None


def leer(sub: str) -> dict | None:
    """El estado de la persona; None si no tiene fila de miembro. Si DynamoDB falla, sale."""
    fila = _fila_fresca(sub)
    return None if fila is None else estado(fila)


def _escribir(sub: str, expresion: str, condicion: str, nombres: dict, valores: dict) -> dict | None:
    fila = avance.fila_de(sub)
    if fila is None:
        return None
    r = base.tabla("miembros").update_item(
        Key={"pk": fila["pk"], "sk": SK_MIEMBRO}, UpdateExpression=expresion,
        ConditionExpression="attribute_exists(pk) AND #sub = :sub" + condicion,
        ExpressionAttributeNames={"#sub": "sub", **nombres},
        ExpressionAttributeValues={":sub": sub, **valores}, ReturnValues="ALL_NEW")
    return r["Attributes"]


def marcar_visto(sub: str) -> dict | None:
    """Anota la primera vez que vio la ventana (las siguientes no cambian nada). El estado, o None
    si no tiene fila de miembro."""
    try:
        nueva = _escribir(sub, "SET #visto = if_not_exists(#visto, :ahora)", "",
                          {"#visto": "llama_visto"}, {":ahora": base.texto_utc(base.ahora())})
    except Exception as err:  # noqa: BLE001 — solo la condición se traduce
        if not base.condicion_fallida(err):
            raise
        return None                            # el sub se movió a otra fila
    return None if nueva is None else estado(nueva)


def votar(sub: str, opcion: str, nombre: str | None) -> dict | None:
    """Guarda el voto YA VALIDADO (`validar_voto`) si la persona no tenía. El estado nuevo; None si
    no tiene fila de miembro. Lanza YaVotaste si ya había votado (también si fue en otro equipo un
    instante antes). No mira el cierre: eso lo decide quien llama."""
    ahora = base.texto_utc(base.ahora())
    voto = {"opcion": opcion, "en": ahora, **({"nombre": nombre} if nombre is not None else {})}
    try:
        nueva = _escribir(sub, "SET #voto = :voto, #visto = if_not_exists(#visto, :ahora)",
                          " AND attribute_not_exists(#voto)",
                          {"#voto": "llama_voto", "#visto": "llama_visto"},
                          {":voto": voto, ":ahora": ahora})
    except Exception as err:  # noqa: BLE001
        if not base.condicion_fallida(err):
            raise
        fila = _fila_fresca(sub)
        if fila is None:                       # el sub se movió a otra fila
            return None
        if fila.get("llama_voto"):
            raise YaVotaste(estado(fila)) from None
        raise                                   # no debería pasar: que lo vea el log
    return None if nueva is None else estado(nueva)


# ---------------------------------------------------------------------------
# lo que ve el admin

def clave_de_nombre(nombre: str) -> str:
    """Para agrupar propuestas: sin mayúsculas, sin acentos y sin espacios de más."""
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c))
    return " ".join(sin_acentos.casefold().split())


def resumen(instante: datetime | None = None) -> dict:
    """El conteo para el panel. Solo lee los dos campos de la llama: ni correos ni nombres de
    miembros salen de aquí. `total` = votos; `vistos` = quienes vieron la ventana (votar cuenta)."""
    filas = base.limpio(base.recorrer_todo(
        base.tabla("miembros"),
        FilterExpression=Attr("sk").eq(SK_MIEMBRO) & (Attr("llama_visto").exists() | Attr("llama_voto").exists()),
        ProjectionExpression="#visto, #voto",
        ExpressionAttributeNames={"#visto": "llama_visto", "#voto": "llama_voto"}))
    conteo = {o: 0 for o in OPCIONES}
    formas: dict[str, Counter] = {}
    for f in filas:
        voto = f.get("llama_voto")
        if not voto or voto.get("opcion") not in OPCIONES:
            continue
        conteo[voto["opcion"]] += 1
        if voto["opcion"] == "otro" and isinstance(voto.get("nombre"), str):
            formas.setdefault(clave_de_nombre(voto["nombre"]), Counter())[voto["nombre"]] += 1
    propuestas = []
    for veces in formas.values():
        # se muestra la forma más escrita; si empatan, la primera en orden alfabético
        nombre = min(veces, key=lambda n: (-veces[n], n))
        propuestas.append({"nombre": nombre, "votos": sum(veces.values())})
    propuestas.sort(key=lambda p: (-p["votos"], clave_de_nombre(p["nombre"]), p["nombre"]))
    return {"abierta": abierta(instante), "cierra": ULTIMO_DIA.isoformat(),
            "total": sum(conteo.values()),
            "vistos": sum(1 for f in filas if f.get("llama_visto") or f.get("llama_voto")),
            "conteo": conteo, "propuestas": propuestas}
