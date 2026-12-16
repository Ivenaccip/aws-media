"""Prueba de los caminos por cursos (13 dic 2026, la pidió el dueño). Todavía no hay temporada.

Para cada camino de media/library/aula/caminos.json busca el tema de cada una de sus 4 semanas
SOLO en los cursos de ese camino, y enseña las lecciones que salen en el orden del Aula. Eso es
lo que vería un miembro con la «recuperación por cursos». Una semana con «fijas» no busca: enseña
esas lecciones. Una con «busqueda» busca ese texto en lugar del tema (13 dic 2026, provisional).

    python tools/prueba_caminos.py                        # los 4 caminos
    python tools/prueba_caminos.py --camino mi-negocio    # solo uno
        [--corte 0.3] [--rerank 8] [--k 20]

La corre el dueño en su máquina: la clave de Pinecone está en su .env (hoy, el proyecto de dev).
No escribe nada. Cada semana sin «fijas» es una búsqueda (13 con los 4 caminos). Pinecone va en la capa
gratuita (tools/pricing.json, planes_del_dueno): no cobra por uso, pero gasta de esa capa.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pipeline import aula_catalogo, buscador  # noqa: E402

CAMINOS = RAIZ / "media" / "library" / "aula" / "caminos.json"
PRICING = RAIZ / "tools" / "pricing.json"


def cargar_caminos(ruta: Path = CAMINOS) -> list[dict]:
    return json.loads(ruta.read_text(encoding="utf-8"))["caminos"]


def probar(caminos: list[dict], lecciones: list, familias: list = (), *, motor,
           k: int = 20, rerank: int | None = 8, corte: float = buscador.CORTE) -> list[dict]:
    """Por camino y semana, las lecciones que pasan el corte, en el orden del Aula.

    [{"id", "nombre", "cursos", "semanas": [{"tema", "busca", "ruta": [(leccion_id, puntaje), ...]}]}]

    En una semana fija, `busca` es None y el puntaje de cada lección también: no hubo búsqueda."""
    orden = aula_catalogo.orden_de_lecciones(lecciones, familias)
    resultado = []
    for c in caminos:
        ids = aula_catalogo.ids_buscables(lecciones, list(c["cursos"]))
        fijas, busqueda = c.get("fijas", {}), c.get("busqueda", {})
        semanas = []
        for n, tema in enumerate(c["semanas"], 1):
            if str(n) in fijas:
                dentro = [i for i in fijas[str(n)] if i in orden.llaves]
                ruta_fija = sorted(dentro, key=lambda i: orden.llaves[i])
                semanas.append({"tema": tema, "busca": None, "ruta": [(i, None) for i in ruta_fija]})
                continue
            consulta = busqueda.get(str(n), tema)
            hallazgos = buscador.buscar(consulta, lecciones=ids, k=k, rerank=rerank, motor=motor)
            ruta = buscador.ruta_por_curso(hallazgos, orden.llaves, libres=orden.libres, corte=corte)
            semanas.append({"tema": tema, "busca": consulta,
                            "ruta": [(p.leccion_id, p.puntaje) for p in ruta]})
        resultado.append({"id": c["id"], "nombre": c["nombre"], "cursos": list(c["cursos"]),
                          "semanas": semanas})
    return resultado


def imprimir(resultado: list[dict], lecciones: list, *, corte: float) -> None:
    catalogo = aula_catalogo.por_id(lecciones)
    for c in resultado:
        print(f"\n== {c['nombre']}\n   Cursos: {', '.join(c['cursos'])}")
        vistas: dict[str, int] = {}
        for n, s in enumerate(c["semanas"], 1):
            print(f"\n   Semana {n} · {s['tema']}")
            if s["busca"] is None:
                print("     (fija: no busca)")
            elif s["busca"] != s["tema"]:
                print(f"     (busca: «{s['busca']}»)")
            if s["busca"] is not None and not s["ruta"]:
                print(f"     (ninguna lección pasó el corte de {corte:.2f})")
            for leccion_id, puntaje in s["ruta"]:
                l = catalogo[leccion_id]
                vistas[leccion_id] = vistas.get(leccion_id, 0) + 1
                marca = "fija" if puntaje is None else f"{puntaje:.3f}"
                print(f"     · [{marca}] {l.curso} · Lección {l.orden}: {l.titulo}")
        repetidas = sum(1 for v in vistas.values() if v > 1)
        salieron = {catalogo[i].curso for i in vistas}
        faltan = [x for x in c["cursos"] if x not in salieron]
        print(f"\n   En las 4 semanas: {len(vistas)} lecciones distintas; "
              f"{repetidas} salen en más de una semana.")
        if faltan:
            print(f"   Cursos del camino que no salieron: {', '.join(faltan)}.")


def _plan_pinecone() -> str:
    try:
        plan = json.loads(PRICING.read_text(encoding="utf-8"))["planes_del_dueno"]["pinecone"]["plan"]
    except (OSError, ValueError, KeyError, TypeError):
        return "sin precio confirmado"
    return f"{plan}: no cobra por uso; verifica tu uso en el dashboard de Pinecone"


def main(argv: list[str] | None = None, *, motor=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--camino", help="id del camino (desde-cero, mi-negocio, vender-ia, audiencia)")
    ap.add_argument("--catalogo", type=Path, default=aula_catalogo.RUTA)
    ap.add_argument("--k", type=int, default=20)
    ap.add_argument("--rerank", type=int, default=8, help="0 = sin rerank")
    ap.add_argument("--corte", type=float, default=buscador.CORTE,
                    help="puntaje mínimo para que una lección salga")
    args = ap.parse_args(argv)

    caminos = cargar_caminos()
    if args.camino:
        caminos = [c for c in caminos if c["id"] == args.camino]
        if not caminos:
            print(f"No hay un camino «{args.camino}». Los que hay: "
                  f"{', '.join(c['id'] for c in cargar_caminos())}.")
            return 2
    try:
        lecciones, familias = aula_catalogo.cargar_con_familias(args.catalogo)
    except aula_catalogo.CatalogoInvalido as e:
        print(e)
        return 2

    if motor is None:
        from dotenv import load_dotenv
        load_dotenv(RAIZ / ".env")
        load_dotenv(RAIZ / ".env.local", override=True)
        try:
            motor = buscador.obtener("pinecone")
        except buscador.NoDisponible as e:
            print(f"No se pudo: {e}. Revisa que PINECONE_API_KEY esté en el .env de la raíz del repo.")
            return 1
    rerank = args.rerank or None
    try:
        resultado = probar(caminos, lecciones, familias, motor=motor, k=args.k, rerank=rerank,
                           corte=args.corte)
    except Exception as e:      # noqa: BLE001 — solo la clase: el texto puede traer datos de la cuenta
        print(f"Pinecone no contestó ({type(e).__name__}). No se escribió nada.")
        return 1
    imprimir(resultado, lecciones, corte=args.corte)
    uso = getattr(motor, "uso", None)
    if uso:
        print(f"\nUso de Pinecone: {uso} ({_plan_pinecone()}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
