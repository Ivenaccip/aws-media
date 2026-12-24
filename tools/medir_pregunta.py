"""Medir «Pregúntale a la clase» con la respuesta redactada (pipeline/aula_respuesta.py).

    python tools/medir_pregunta.py                      # ensayo: no sale nada de la máquina
    python tools/medir_pregunta.py --confirmar          # busca en Pinecone y llama al modelo
    python tools/medir_pregunta.py --confirmar --indice aula-dev --solo 1,9,10

CUESTA (una búsqueda en Pinecone y una llamada al modelo por pregunta): sin `--confirmar` no sale
nada de la máquina; el ensayo revisa el archivo de preguntas y da el techo del costo con la tarifa
de `tools/pricing.json`.

Lee `media/library/aula/preguntas-respuesta.json` (o `--preguntas`) y el catálogo de la imagen
(`media/library/aula/catalogo.json`). Busca en el índice de `PINECONE_INDICE` o, si no está, en el
de prod (`aula-v1`); `--indice` lo cambia (buscar solo lee). Necesita `PINECONE_API_KEY` y
`OPENAI_API_KEY` en tu `.env`; nunca las imprime. El modelo es el de COI (`coi.modelo()`).

No pasa por la moderación ni por el tope diario y no anota nada en DynamoDB: es una medición del
dueño, con sus preguntas. Hace lo mismo que el API: 20 fragmentos sin rerank, el modelo redacta
y el servidor valida las citas.

Escribe `work/medicion-pregunta/<fecha>-<hora>.json` (o `--salida`) con, por pregunta: la
respuesta, las fuentes, la cobertura, `fuera_de_tema`, las lecciones citadas, si acertó contra
`esperada`, el tiempo (búsqueda, modelo, total), los tokens y el costo en dólares. `acierto`: con
`esperada` vacía, que salga «ninguna» sin «fuera de tema»; con lecciones, que cite al menos una;
con `esperada` null, no se califica. `cifras_sin_cita` marca los párrafos de conocimiento general
que traen números, para revisarlos a mano (precios o plazos que el modelo pudo inventar).

Qué se encontró (24 dic 2026): `encontrados` lista, en el orden en que los leyó el modelo, el
número, el `leccion_id` y el puntaje de similitud de cada fragmento, sin su texto; y
`esperadas_entre_fragmentos` dice cuáles de las lecciones esperadas venían entre ellos. Así se
distingue «la búsqueda no la trajo» de «la trajo y el modelo no la citó».

Todas las preguntas corren en UN solo event loop: `llm.client_sin_trazas()` guarda un único
cliente de OpenAI (sin reintentos) cuyas conexiones se atan al loop donde se abrieron, y con un
`asyncio.run()` por pregunta la siguiente reusaba una conexión de un loop ya cerrado
(APIConnectionError en 5 de 10 el 24 dic 2026). En el API no pasa: Mangum corre cada petición en
el mismo loop, que no cierra.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pipeline import aula_catalogo, aula_respuesta, coi, costos_rag  # noqa: E402

PREGUNTAS = RAIZ / "media" / "library" / "aula" / "preguntas-respuesta.json"
SALIDA = RAIZ / "work" / "medicion-pregunta"
# Para el techo del ensayo: lo que mide de más un mensaje (prompt + 20 fragmentos de ~1 000
# caracteres ≈ 250 tokens cada uno). Es un techo: la salida se cuenta completa (MAX_SALIDA_TOKENS).
TOKENS_PROMPT = 600
TOKENS_POR_FRAGMENTO = 300


class PreguntasInvalidas(ValueError):
    pass


def cargar_preguntas(ruta: Path, ids_validos: set[str]) -> list[dict]:
    """Las preguntas del archivo, revisadas: id entero único, texto, y `esperada` null o una lista
    de lecciones que existen en el catálogo."""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    preguntas = datos.get("preguntas") if isinstance(datos, dict) else None
    if not isinstance(preguntas, list) or not preguntas:
        raise PreguntasInvalidas("el archivo necesita «preguntas»: una lista")
    vistos = set()
    for p in preguntas:
        if not isinstance(p, dict) or not isinstance(p.get("id"), int) or p["id"] in vistos:
            raise PreguntasInvalidas(f"cada pregunta necesita un «id» entero único: {p!r}")
        vistos.add(p["id"])
        if not isinstance(p.get("texto"), str) or not p["texto"].strip():
            raise PreguntasInvalidas(f"la pregunta {p['id']} no trae «texto»")
        esperada = p.get("esperada")
        if esperada is not None and (not isinstance(esperada, list)
                                     or not all(isinstance(x, str) for x in esperada)):
            raise PreguntasInvalidas(f"la pregunta {p['id']}: «esperada» es null o una lista")
        faltan = [x for x in esperada or [] if x not in ids_validos]
        if faltan:
            raise PreguntasInvalidas(f"la pregunta {p['id']} espera lecciones que no están en el "
                                     f"catálogo: {faltan}")
    return preguntas


def techo_usd(n: int) -> float | None:
    """El techo del costo del modelo para `n` preguntas, con la tarifa de pricing.json. None si el
    modelo no está en la tarifa (jamás se inventa un precio)."""
    p = costos_rag.precios().get(coi.modelo())
    if not p or not isinstance(p.get("entrada"), (int, float)) or not isinstance(p.get("salida"), (int, float)):
        return None
    entrada = TOKENS_PROMPT + aula_respuesta.K * TOKENS_POR_FRAGMENTO
    una = (entrada * p["entrada"] + aula_respuesta.MAX_SALIDA_TOKENS * p["salida"]) / 1_000_000
    return round(n * una, 4)


def acierto(esperada: list[str] | None, cobertura: str, citadas: list[str],
            fuera_de_tema: bool = False) -> bool | None:
    if esperada is None:
        return None
    if not esperada:
        return cobertura == "ninguna" and not fuera_de_tema
    return bool(set(esperada) & set(citadas))


def cifras_sin_cita(respuesta: dict | None) -> bool:
    """¿Algún párrafo de conocimiento general (sin citas) trae números? Para revisar a mano."""
    return any(not p["citas"] and any(ch.isdigit() for ch in p["texto"])
               for p in (respuesta or {}).get("parrafos", []))


def encontrados(frags) -> list[dict]:
    """Lo que leyó el modelo, en orden: número, lección y puntaje. Nunca el texto."""
    return [{"n": f.n, "leccion_id": f.hallazgo.leccion_id, "puntaje": round(float(f.hallazgo.puntaje), 4)}
            for f in frags]


def esperadas_entre(esperada: list[str] | None, frags) -> list[str] | None:
    """De las lecciones esperadas, cuáles venían entre los fragmentos (None si no se califica)."""
    if esperada is None:
        return None
    vistas = {f.hallazgo.leccion_id for f in frags}
    return [x for x in esperada if x in vistas]


async def medir_todas(preguntas: list[dict], motor, lecciones, familias, al_medir=None) -> list[dict]:
    """Todas las preguntas, una tras otra, en el MISMO event loop (ver el docstring del módulo)."""
    filas = []
    for p in preguntas:
        fila = await medir_una(p, motor, lecciones, familias)
        filas.append(fila)
        if al_medir:
            al_medir(p, fila)
    return filas


def _motor(indice: str):
    from pipeline.buscador_pinecone import BuscadorPinecone
    return BuscadorPinecone(os.environ["PINECONE_API_KEY"], indice=indice)


async def medir_una(p: dict, motor, lecciones, familias) -> dict:
    """Una pregunta: buscar, redactar, validar y armar, como el API. Los errores se anotan por su
    clase, nunca por su texto."""
    fila = {"id": p["id"], "texto": p["texto"], "esperada": p.get("esperada"), "cobertura": None,
            "fuera_de_tema": None, "respuesta": None, "fuentes": [], "citadas": [], "acierto": None,
            "cifras_sin_cita": None,
            "tiempo_s": {}, "tokens": {}, "costo_usd": None, "fragmentos": 0, "encontrados": [],
            "esperadas_entre_fragmentos": None, "error": None}
    ids = aula_catalogo.ids_buscables(lecciones)
    inicio = time.monotonic()
    antes = dict(motor.uso) if hasattr(motor, "uso") else {}
    try:
        hallazgos = motor.buscar(p["texto"], lecciones=ids, k=aula_respuesta.K, rerank=None)
        fila["tiempo_s"]["busqueda"] = round(time.monotonic() - inicio, 2)
        if hasattr(motor, "uso"):
            fila["pinecone"] = {k: motor.uso[k] - antes.get(k, 0) for k in motor.uso}
        frags = aula_respuesta.fragmentos(hallazgos, aula_catalogo.por_id(lecciones))
        fila["fragmentos"] = len(frags)
        fila["encontrados"] = encontrados(frags)
        fila["esperadas_entre_fragmentos"] = esperadas_entre(p.get("esperada"), frags)
        t0 = time.monotonic()
        salida, uso = await aula_respuesta.redactar(p["texto"], frags,
                                                    plazo=aula_respuesta.PLAZO_MODELO_S)
        fila["tiempo_s"]["modelo"] = round(time.monotonic() - t0, 2)
        fila["tokens"] = {k: uso.get(k) for k in ("entrada", "salida", "cache_leida")}
        fila["costo_usd"] = coi.costo_usd(uso)
        if uso.get("fin") != "stop":
            raise aula_respuesta.SalidaInvalida(f"fin={uso.get('fin')}")
        respuesta = aula_respuesta.armar(aula_respuesta.validar(salida, frags), lecciones, familias)
        fila.update(cobertura=respuesta["cobertura"], fuera_de_tema=respuesta["fuera_de_tema"],
                    respuesta=respuesta["respuesta"], fuentes=respuesta["fuentes"],
                    cifras_sin_cita=cifras_sin_cita(respuesta["respuesta"]))
        fila["citadas"] = list(dict.fromkeys(f["leccion_id"] for f in respuesta["fuentes"]))
        fila["acierto"] = acierto(p.get("esperada"), respuesta["cobertura"], fila["citadas"],
                                  respuesta["fuera_de_tema"])
    except Exception as err:  # noqa: BLE001 — se anota la clase y se sigue con la siguiente
        fila["error"] = type(err).__name__
    fila["tiempo_s"]["total"] = round(time.monotonic() - inicio, 2)
    return fila


def resumen(filas: list[dict]) -> dict:
    calificadas = [f for f in filas if f["acierto"] is not None]
    tiempos = [f["tiempo_s"]["total"] for f in filas if not f["error"]]
    costos = [f["costo_usd"] for f in filas if f["costo_usd"] is not None]
    return {"preguntas": len(filas), "errores": sum(1 for f in filas if f["error"]),
            "aciertos": sum(1 for f in calificadas if f["acierto"]), "calificadas": len(calificadas),
            "costo_usd": round(sum(costos), 6) if costos else None,
            "por_cobertura": {c: sum(1 for f in filas if f["cobertura"] == c)
                              for c in aula_respuesta.COBERTURAS},
            "fuera_de_tema": sum(1 for f in filas if f["fuera_de_tema"]),
            "con_cifras_sin_cita": [f["id"] for f in filas if f["cifras_sin_cita"]],
            "sin_precio": sum(1 for f in filas if f["tokens"] and f["costo_usd"] is None),
            "tiempo_medio_s": round(sum(tiempos) / len(tiempos), 2) if tiempos else None,
            "tiempo_max_s": max(tiempos) if tiempos else None}


def main(argv: list[str] | None = None) -> int:
    # La consola de Windows es cp1252 y no sabe encodear «→»: sin esto, el informe muere con
    # UnicodeEncodeError. Mismo idiom que tools/usuarios.py; va aquí y no al importar el módulo
    # para no tocar la salida de quien lo importa (las pruebas).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--preguntas", type=Path, default=PREGUNTAS)
    ap.add_argument("--salida", type=Path, default=None)
    ap.add_argument("--indice", default=None, help="índice de Pinecone (por omisión PINECONE_INDICE o aula-v1)")
    ap.add_argument("--solo", default="", help="ids separados por coma, p. ej. 1,9,10")
    ap.add_argument("--confirmar", action="store_true", help="busca y llama al modelo (cuesta)")
    args = ap.parse_args(argv)

    lecciones, familias = aula_catalogo.cargar_con_familias()
    try:
        preguntas = cargar_preguntas(args.preguntas, {l.id for l in lecciones})
    except (OSError, ValueError) as err:
        print(f"No se pudo leer el archivo de preguntas: {err}")
        return 2
    if args.solo:
        solo = {int(x) for x in args.solo.split(",") if x.strip()}
        preguntas = [p for p in preguntas if p["id"] in solo]
    from pipeline.buscador_pinecone import indice_del_entorno
    indice = args.indice or indice_del_entorno()
    techo = techo_usd(len(preguntas))

    print(f"{len(preguntas)} preguntas · índice {indice} · modelo {coi.modelo()} "
          f"(razonamiento {coi.razonamiento() or 'sin parámetro'}) · {aula_respuesta.K} fragmentos sin rerank")
    print("Techo del costo del modelo: " + (f"{techo} dólares" if techo is not None
                                             else "sin precio en tools/pricing.json")
          + "; Pinecone: verifica tu crédito en el dashboard.")
    if not args.confirmar:
        for p in preguntas:
            print(f"  {p['id']:>2}. {p['texto']}  →  esperada: {p.get('esperada')}")
        print("Ensayo: no se buscó ni se llamó al modelo. Corre con --confirmar para medir.")
        return 0

    for clave in ("PINECONE_API_KEY", "OPENAI_API_KEY"):
        if not os.getenv(clave):
            print(f"Falta {clave} en tu .env.")
            return 2
    motor = _motor(indice)

    def al_medir(p: dict, fila: dict) -> None:
        print(f"  {p['id']:>2}. {fila['cobertura'] or fila['error']:<9} acierto={fila['acierto']} "
              f"fuera_de_tema={fila['fuera_de_tema']} cifras_sin_cita={fila['cifras_sin_cita']} "
              f"citadas={fila['citadas']} esperadas_entre_fragmentos={fila['esperadas_entre_fragmentos']} "
              f"{fila['tiempo_s'].get('total')} s · {fila['costo_usd']} dólares")

    filas = asyncio.run(medir_todas(preguntas, motor, lecciones, familias, al_medir))
    total = resumen(filas)
    salida = args.salida or SALIDA / f"{datetime.now():%Y%m%d-%H%M}.json"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"indice": indice, "modelo": coi.modelo(), "resumen": total,
                                  "preguntas": filas}, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8")
    print(f"Aciertos {total['aciertos']} de {total['calificadas']} · costo {total['costo_usd']} dólares · "
          f"tiempo medio {total['tiempo_medio_s']} s · máximo {total['tiempo_max_s']} s")
    print(f"Escrito en {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
