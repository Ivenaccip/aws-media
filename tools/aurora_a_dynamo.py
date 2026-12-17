"""Copia el estado del OS de Aurora a DynamoDB (M3, docs/os-v4/MIGRACION-DYNAMO.md §4).

Lee las tablas que se quedan, arma las filas de DynamoDB con el MISMO diseño de llaves que usa
la app (`filas_de_copia` de cada sección en `pipeline/dynamo/`) y las compara con lo que ya hay en
las tablas nuevas. Sin `--ejecutar` no escribe nada: es el ensayo, y también la comparación de
conteos de M5.

    venv/Scripts/python tools/aurora_a_dynamo.py --entorno dev               # ensayo
    venv/Scripts/python tools/aurora_a_dynamo.py --entorno dev --ejecutar    # copia

Corre desde la máquina del dueño, desde la raíz del repo. Los ARNs de Aurora salen de los outputs
del stack del entorno (`aws-media-db` / `aws-media-db-dev`) y las tablas, del prefijo de
`infra/entornos.py` (`aws-media-os` / `aws-media-os-dev`). Dev se auto-pausa: la primera consulta
puede tardar 1–2 min en despertar.

QUÉ SE COPIA (lo de la sección 1.A del documento):

    usuarios                  el sub de Cognito, en la fila del miembro (por correo)
    invitaciones_miembros     miembros, sk=MIEMBRO
    invitaciones_envios       actividad (con sus candados BOT#/PAGINA#/HISTORIAL#) y, en
                              sistema, los punteros ENVIO, el contador de ids y el CUPO por día
    invitaciones_cargas       sistema, CARGA
    invitaciones_interruptor  sistema, INTERRUPTOR#invitaciones (y su contador de ids)
    biblioteca_mios           herramientas, PROMPT# y PROMPT_CLAVE#
    biblioteca_fijados        herramientas, FIJADOS
    clases                    clases, CLASE y los candados NUMERO# (solo vivas) y CLAVE#
    clases_config             clases, CONFIG#

    No se copian `coi_estado` (se reinicia cada día) ni `invitaciones_solicitudes` (dura un
    día): el ensayo solo dice cuántas filas tienen.

CÓMO ESCRIBE. `--ejecutar` deja las filas de la copia IGUALES a Aurora: escribe las nuevas y las
que cambiaron y borra las que sobran (p. ej. el candado NUMERO# de una clase que se archivó entre
dos copias). Correrla dos veces deja lo mismo. Al terminar vuelve a leer y compara. No toca lo que
la copia no escribe (COI, los límites por IP de /acceso, lo nuevo de Fase 1).

CUÁNDO NO. La copia es para ANTES del cambio (M4 en dev, M5 en prod): después, la app ya escribe
en DynamoDB y copiar encima regresaría contadores y borraría lo nuevo. Si ve señales de eso (filas
que solo escribe la app, o el contador de envíos de DynamoDB adelante del de Aurora) se niega;
`--forzar` la corre igual (solo en dev, sabiendo lo que se pierde).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import pipeline.config  # noqa: E402,F401 — carga el .env (credenciales y región)

# El stack de Aurora de cada entorno (sus outputs ClusterArn y SecretArn, infra/stacks/db.py).
STACK_AURORA = {"prod": "aws-media-db", "dev": "aws-media-db-dev"}
TABLAS = ("miembros", "actividad", "herramientas", "clases", "sistema")

_TS = "to_char({c} AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') AS {c}"


def _ts(*columnas: str) -> str:
    return ", ".join(_TS.format(c=c) for c in columnas)


# Cada tabla que se copia: (SELECT sin ORDER BY, columna para ordenar las páginas). Las fechas
# salen como texto UTC con 6 decimales y el jsonb como texto, igual por el Data API que por
# psycopg: así lo que ve la copia no depende de cómo se habló con la base.
LECTURAS: dict[str, tuple[str, str]] = {
    "usuarios": (
        f"SELECT id, lower(trim(email)) AS correo, {_ts('creado')} FROM usuarios "
        "WHERE email IS NOT NULL AND trim(email) <> ''", "id"),
    "invitaciones_miembros": (
        f"SELECT correo, nombre, plan, categoria, precio, estado, "
        f"{_ts('ingreso', 'visto_en', 'creado')} FROM invitaciones_miembros", "correo"),
    "invitaciones_envios": (
        f"SELECT id, correo, paso, origen, resultado, detalle, {_ts('creado')} "
        "FROM invitaciones_envios", "id"),
    "invitaciones_cargas": (
        f"SELECT filas, {_ts('visto_en', 'creado')} FROM invitaciones_cargas", "visto_en"),
    "invitaciones_interruptor": (
        f"SELECT id, modo, tope, cada_dias, nota, {_ts('creado')} "
        "FROM invitaciones_interruptor", "id"),
    "biblioteca_mios": (
        f"SELECT usuario, id, clave, titulo, para_que, prompt, categoria, "
        f"etiquetas::text AS etiquetas, origen, {_ts('creado')} FROM biblioteca_mios",
        "usuario, id"),
    "biblioteca_fijados": (
        f"SELECT usuario, ids::text AS ids, {_ts('actualizado')} FROM biblioteca_fijados",
        "usuario"),
    "clases": (
        "SELECT id, clave, numero, titulo, resumen, grabada_en::text AS grabada_en, origen, "
        "video_key, nombre_original, liga, bytes, duracion_s, estado, error, publicada, "
        "transcript_key, indice_version, indice_modelo, trozos_n, creado_por, subida_token, "
        f"{_ts('indexada_en', 'creado', 'actualizado', 'archivada_en')} FROM clases", "id"),
    "clases_config": (
        f"SELECT clave, valor, {_ts('actualizado')} FROM clases_config", "clave"),
}
NO_SE_COPIAN = {"coi_estado": "se reinicia cada día", "invitaciones_solicitudes": "dura un día"}
# Columnas de las tablas que SÍ se copian y que la copia deja a propósito (van en la exportación
# de M6 con todo lo demás). Cualquier otra columna nueva de Aurora la tiene que leer la copia: lo
# vigila tests/test_aurora_a_dynamo.py.
COLUMNAS_QUE_SE_QUEDAN = {
    "usuarios": {"slots": "cupo de proyectos de la app de edición (M12): se va con ella"},
}
_PAGINA = 500   # filas por consulta: el Data API corta las respuestas grandes
# Aurora de dev se pausa sola. `db.ejecutar` espera ~24 s a que despierte (lo que aguanta una
# Lambda) y se rinde; aquí, en la máquina del dueño, se le da más.
_ESPERA_DESPERTAR_S = 180
_PAUSA_S = 2


# ---------------------------------------------------------------------------
# leer Aurora

def _despertar(ejecutar, sql: str, aviso) -> list[dict]:
    """La primera consulta, esperando a que Aurora despierte (hasta `_ESPERA_DESPERTAR_S`)."""
    from pipeline.db import DespertandoError
    limite = time.monotonic() + _ESPERA_DESPERTAR_S
    avisado = False
    while True:
        try:
            return ejecutar(sql)
        except DespertandoError:
            if time.monotonic() > limite:
                raise
            if not avisado:
                aviso("Aurora está despertando (dev se pausa sola cuando nadie la usa); "
                      "espero hasta 3 minutos…")
                avisado = True
            time.sleep(_PAUSA_S)


def leer_aurora(ejecutar=None, aviso=None) -> dict[str, list[dict]]:
    """Todas las filas de cada tabla que se copia, paginando. `ejecutar` es `db.ejecutar` (las
    pruebas pasan el suyo). Una tabla que no existe en ese entorno (nunca corrió
    `tools/db_migrate.py` con ella) cuenta como vacía."""
    if ejecutar is None:
        from pipeline import db
        ejecutar = db.ejecutar
    aviso = aviso or (lambda texto: print(texto, flush=True))
    datos: dict[str, list[dict]] = {}
    existentes = {f["table_name"] for f in _despertar(
        ejecutar, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'",
        aviso)}
    for tabla, (sql, orden) in LECTURAS.items():
        filas: list[dict] = []
        if tabla in existentes:
            while True:
                pagina = ejecutar(f"{sql} ORDER BY {orden} LIMIT :n OFFSET :o",
                                  {"n": _PAGINA, "o": len(filas)})
                filas.extend(pagina)
                if len(pagina) < _PAGINA:
                    break
        datos[tabla] = filas
    for tabla in NO_SE_COPIAN:
        datos[tabla] = ([{"n": f["n"]} for f in ejecutar(f"SELECT count(*) AS n FROM {tabla}")]
                        if tabla in existentes else [{"n": 0}])
    return datos


# ---------------------------------------------------------------------------
# armar las filas de DynamoDB

def armar(aurora: dict[str, list[dict]]) -> tuple[dict[str, dict[tuple, dict]], list[str]]:
    """Lo leído → {tabla: {(pk, sk): fila}} y los avisos (lo que no se pudo copiar tal cual)."""
    from pipeline.dynamo import biblioteca, clases, invitaciones

    partes = [
        invitaciones.filas_de_copia(
            miembros=aurora["invitaciones_miembros"], envios=aurora["invitaciones_envios"],
            cargas=aurora["invitaciones_cargas"], interruptor=aurora["invitaciones_interruptor"]),
        biblioteca.filas_de_copia(mios=aurora["biblioteca_mios"],
                                  fijados=aurora["biblioteca_fijados"]),
        clases.filas_de_copia(clases=aurora["clases"], config=aurora["clases_config"]),
    ]
    filas: dict[str, dict[tuple, dict]] = {t: {} for t in TABLAS}
    for parte in partes:
        for tabla, lista in parte.items():
            for f in lista:
                llave = (f["pk"], f["sk"])
                if llave in filas[tabla]:
                    raise ValueError(f"la copia armó dos veces la fila {llave} de {tabla}")
                filas[tabla][llave] = _listo(f)

    avisos: list[str] = []
    # usuarios → el sub en la fila del miembro. Si un correo tiene dos cuentas (se borró y se
    # volvió a crear), se queda la más reciente, que es la que puede entrar.
    por_correo: dict[str, list[dict]] = {}
    for u in aurora["usuarios"]:
        por_correo.setdefault(u["correo"], []).append(u)
    for correo, cuentas in sorted(por_correo.items()):
        cuentas.sort(key=lambda u: (u.get("creado") or "", u["id"]))
        if len(cuentas) > 1:
            avisos.append(f"{correo} tiene {len(cuentas)} cuentas en `usuarios`: se copia la más "
                          f"reciente ({cuentas[-1]['id']})")
        fila = filas["miembros"].setdefault((correo, invitaciones.SK_MIEMBRO),
                                            {"pk": correo, "sk": invitaciones.SK_MIEMBRO,
                                             "correo": correo})
        fila["sub"] = cuentas[-1]["id"]
    return filas, avisos


def _listo(valor):
    """Lo que DynamoDB acepta: float → Decimal, en todo el árbol."""
    if isinstance(valor, float):
        return Decimal(str(valor))
    if isinstance(valor, dict):
        return {k: _listo(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_listo(v) for v in valor]
    return valor


# ---------------------------------------------------------------------------
# lo que hay en DynamoDB

def de_la_copia(tabla: str, fila: dict) -> bool:
    """¿Esta fila es de las que escribe la copia? Solo esas se comparan y se borran si sobran."""
    pk, sk = fila["pk"], fila["sk"]
    if tabla == "miembros":
        return sk == "MIEMBRO"
    if tabla == "actividad":
        return fila.get("tipo") == "INVITACION" or sk.split("#", 1)[0] in ("BOT", "PAGINA",
                                                                           "HISTORIAL")
    if tabla == "herramientas":
        return sk.startswith(("PROMPT#", "PROMPT_CLAVE#")) or sk == "FIJADOS"
    if tabla == "clases":
        return sk in ("CLASE", "CANDADO", "CONFIG")
    if tabla == "sistema":
        return (pk in ("ENVIO", "CUPO", "CARGA", "INTERRUPTOR#invitaciones")
                or (pk == "CONTADOR"
                    and sk in ("invitaciones_envios", "invitaciones_interruptor")))
    return False


def de_la_app(tabla: str, fila: dict) -> bool:
    """Filas que SOLO escribe la app ya funcionando sobre DynamoDB: si hay, el cambio ya ocurrió.
    Son el estado de COI, el límite por IP, el contador de costos (`pipeline/dynamo/costos.py`) y
    el avance del OS que guardó una persona (OS·44, `pipeline/dynamo/avance.py`): la copia escribe
    la fila del miembro entera y lo borraría."""
    return ((tabla == "herramientas" and fila["sk"] == "COI")
            or (tabla == "sistema" and str(fila["pk"]).startswith(("IP#", "COSTO#")))
            or (tabla == "miembros" and "os_version" in fila)
            or (tabla == "actividad" and fila.get("tipo") == "PASO"))


def leer_dynamo() -> dict[str, list[dict]]:
    """Todas las filas de las 5 tablas (lectura consistente). Son pocos MB."""
    from pipeline.dynamo import base
    return {t: base.recorrer_todo(base.tabla(t), ConsistentRead=True) for t in TABLAS}


# ---------------------------------------------------------------------------
# comparar y escribir

def comparar(esperado: dict[str, dict[tuple, dict]], actual: dict[str, list[dict]]) -> dict:
    """Por tabla: las filas nuevas, las que cambian, las que sobran y cuántas ya son iguales."""
    from pipeline.dynamo import base
    resultado = {}
    for tabla in TABLAS:
        hay = {(f["pk"], f["sk"]): f for f in actual.get(tabla, []) if de_la_copia(tabla, f)}
        quiero = esperado.get(tabla, {})
        nuevas = [f for k, f in quiero.items() if k not in hay]
        cambian = [f for k, f in quiero.items()
                   if k in hay and base.limpio(hay[k]) != base.limpio(f)]
        sobran = [k for k in hay if k not in quiero]
        resultado[tabla] = {"nuevas": nuevas, "cambian": cambian, "sobran": sobran,
                            "iguales": len(quiero) - len(nuevas) - len(cambian)}
    return resultado


def senales_de_uso(esperado: dict[str, dict[tuple, dict]], actual: dict[str, list[dict]]) -> list[str]:
    """Por qué parece que la app ya escribe en estas tablas (vacío = se puede copiar)."""
    from pipeline.dynamo import base
    senales = []
    for tabla in TABLAS:
        n = sum(1 for f in actual.get(tabla, []) if de_la_app(tabla, f))
        if n:
            senales.append(f"{tabla}: {n} filas que solo escribe la app (COI, límite por IP, costos o "
                            "avance del OS)")
    for sk in ("invitaciones_envios", "invitaciones_interruptor"):
        llave = ("CONTADOR", sk)
        quiero = int(esperado["sistema"].get(llave, {}).get("n", 0))
        hay = next((int(base.limpio(f.get("n", 0))) for f in actual.get("sistema", [])
                    if (f["pk"], f["sk"]) == llave), 0)
        if hay > quiero:
            senales.append(f"el contador de {sk} va en {hay} en DynamoDB y en {quiero} en Aurora")
    return senales


def aplicar(diferencias: dict) -> int:
    """Escribe las nuevas y las que cambian, borra las que sobran. Devuelve cuántas tocó."""
    from pipeline.dynamo import base
    tocadas = 0
    for tabla, d in diferencias.items():
        if not (d["nuevas"] or d["cambian"] or d["sobran"]):
            continue
        with base.tabla(tabla).batch_writer(overwrite_by_pkeys=["pk", "sk"]) as lote:
            for f in d["nuevas"] + d["cambian"]:
                lote.put_item(Item=f)
                tocadas += 1
            for pk, sk in d["sobran"]:
                lote.delete_item(Key={"pk": pk, "sk": sk})
                tocadas += 1
    return tocadas


def pendientes(diferencias: dict) -> int:
    return sum(len(d["nuevas"]) + len(d["cambian"]) + len(d["sobran"])
               for d in diferencias.values())


# ---------------------------------------------------------------------------
# la corrida

def copiar(*, ejecutar: bool, forzar: bool = False, leer=leer_aurora, salida=print) -> int:
    """El flujo completo. Devuelve el código de salida (0 = bien; 1 = no se pudo o quedó distinto).
    Supone OS_TABLAS ya puesto (el prefijo) y, para leer Aurora, las variables de `db`."""
    from botocore.exceptions import ClientError

    aurora = leer()
    salida("Leído de Aurora:")
    for tabla in LECTURAS:
        salida(f"  {tabla:<26} {len(aurora[tabla]):>7}")
    for tabla, por_que in NO_SE_COPIAN.items():
        salida(f"  {tabla:<26} {int(aurora[tabla][0]['n']):>7}   no se copia: {por_que}")

    esperado, avisos = armar(aurora)
    for aviso in avisos:
        salida(f"  aviso: {aviso}")

    try:
        actual = leer_dynamo()
    except ClientError as err:
        if (err.response or {}).get("Error", {}).get("Code") != "ResourceNotFoundException":
            raise
        salida("\nLas tablas de DynamoDB no existen todavía: primero el deploy del stack de "
               "tablas (aws-media-os-dev o aws-media-os).")
        _tabla_de_filas(salida, esperado, None)
        return 0 if not ejecutar else 1

    diferencias = comparar(esperado, actual)
    _tabla_de_filas(salida, esperado, diferencias)
    if not pendientes(diferencias):
        salida("\nDynamoDB ya tiene exactamente lo de Aurora: no hay nada que copiar.")
        return 0
    if not ejecutar:
        salida("\nENSAYO: no se escribió nada. Para copiar, lo mismo con --ejecutar.")
        return 0

    senales = senales_de_uso(esperado, actual)
    if senales and not forzar:
        salida("\nNO SE COPIÓ: parece que la app ya escribe en estas tablas (el cambio ya se hizo)."
               " Copiar encima regresaría contadores y borraría lo nuevo:")
        for s in senales:
            salida(f"  - {s}")
        salida("Si es dev y sabes lo que se pierde: --forzar.")
        return 1

    tocadas = aplicar(diferencias)
    despues = comparar(esperado, leer_dynamo())
    quedan = pendientes(despues)
    if quedan:
        salida(f"\nSe escribieron {tocadas} filas, pero al volver a leer quedan {quedan} distintas:")
        _tabla_de_filas(salida, esperado, despues)
        return 1
    total = sum(len(v) for v in esperado.values())
    salida(f"\nCopiado: {tocadas} filas escritas o borradas. Comprobado al volver a leer: "
           f"DynamoDB tiene exactamente las {total} filas de Aurora.")
    return 0


def _tabla_de_filas(salida, esperado, diferencias) -> None:
    if diferencias is None:
        salida("\nFilas que la copia escribiría:")
        for tabla in TABLAS:
            salida(f"  {tabla:<14} {len(esperado[tabla]):>7}")
        return
    salida(f"\n{'Filas en DynamoDB':<17} {'de Aurora':>10} {'iguales':>8} {'nuevas':>7} "
           f"{'cambian':>8} {'sobran':>7}")
    for tabla in TABLAS:
        d = diferencias[tabla]
        salida(f"  {tabla:<15} {len(esperado[tabla]):>10} {d['iguales']:>8} {len(d['nuevas']):>7} "
               f"{len(d['cambian']):>8} {len(d['sobran']):>7}")


def prefijo_de(entorno: str) -> str:
    """El prefijo de las tablas de `infra/entornos.py` (se carga por su ruta: no necesita el CDK)."""
    spec = importlib.util.spec_from_file_location("entornos_os", RAIZ / "infra" / "entornos.py")
    modulo = sys.modules.get(spec.name)
    if modulo is None:
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = modulo        # el @dataclass lo busca ahí al armar la clase
        spec.loader.exec_module(modulo)
    return {"prod": modulo.PROD, "dev": modulo.DEV}[entorno].tablas_os


def _arns_de_stack(stack: str) -> tuple[str, str]:
    import boto3
    pila = boto3.client("cloudformation").describe_stacks(StackName=stack)["Stacks"][0]
    salidas = {o["OutputKey"]: o["OutputValue"] for o in pila.get("Outputs", [])}
    try:
        return salidas["ClusterArn"], salidas["SecretArn"]
    except KeyError:
        sys.exit(f"El stack {stack} no tiene los outputs ClusterArn y SecretArn: {sorted(salidas)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entorno", required=True, choices=("dev", "prod"))
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument("--ensayo", action="store_true", help="solo lee y compara (lo de siempre)")
    modo.add_argument("--ejecutar", action="store_true", help="escribe en DynamoDB")
    ap.add_argument("--forzar", action="store_true",
                    help="copia aunque parezca que la app ya escribe en DynamoDB (solo dev)")
    ap.add_argument("--database", default=os.getenv("DB_NAME", "media"))
    args = ap.parse_args()
    if args.forzar and args.entorno == "prod":
        ap.error("--forzar no se permite en prod")

    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    cluster_arn, secret_arn = _arns_de_stack(STACK_AURORA[args.entorno])
    os.environ["DB_CLUSTER_ARN"] = cluster_arn
    os.environ["DB_SECRET_ARN"] = secret_arn
    os.environ["DB_NAME"] = args.database
    os.environ["OS_TABLAS"] = prefijo_de(args.entorno)

    print(f"Aurora {cluster_arn.rsplit(':', 1)[-1]} (solo lee) → DynamoDB "
          f"{os.environ['OS_TABLAS']}-* · {'COPIA' if args.ejecutar else 'ensayo'}\n", flush=True)
    sys.exit(copiar(ejecutar=args.ejecutar, forzar=args.forzar))


if __name__ == "__main__":
    main()
