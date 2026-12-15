"""tools/prueba_caminos.py — la prueba de los caminos por cursos, con el buscador falso (cero dólares)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from pipeline import aula_catalogo, buscador

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("prueba_caminos", RAIZ / "tools" / "prueba_caminos.py")
prueba_caminos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prueba_caminos)


def _motor_que_contesta_todo() -> tuple[buscador.BuscadorFalso, list, list]:
    """Cada lección del catálogo «contesta» igual de bien todas las semanas: así lo único que
    puede dejar fuera una lección de otro curso es el filtro por cursos."""
    lecciones, familias = aula_catalogo.cargar_con_familias()
    caminos = prueba_caminos.cargar_caminos()
    temas = " ".join([t for c in caminos for t in c["semanas"]]
                     + [b for c in caminos for b in c.get("busqueda", {}).values()])
    m = buscador.BuscadorFalso()
    m.subir([{"_id": f"{l.id}#v#0", "leccion_id": l.id, "texto": temas, "inicio_s": 0.0}
             for l in lecciones])
    return m, lecciones, familias


def test_cada_semana_sale_solo_de_los_cursos_de_su_camino():
    m, lecciones, familias = _motor_que_contesta_todo()
    curso_de = {l.id: l.curso for l in lecciones}
    resultado = prueba_caminos.probar(prueba_caminos.cargar_caminos(), lecciones, familias,
                                      motor=m, corte=0.0)
    assert [c["id"] for c in resultado] == ["desde-cero", "mi-negocio", "vender-ia", "audiencia"]
    fijas = {c["id"]: c.get("fijas", {}) for c in prueba_caminos.cargar_caminos()}
    for c in resultado:
        assert len(c["semanas"]) == 4
        for n, s in enumerate(c["semanas"], 1):
            assert s["ruta"], (c["id"], s["tema"])
            assert {curso_de[i] for i, _ in s["ruta"]} <= set(c["cursos"])
            if str(n) in fijas[c["id"]]:
                assert s["busca"] is None
                assert sorted(i for i, _ in s["ruta"]) == sorted(fijas[c["id"]][str(n)])
                assert all(p is None for _, p in s["ruta"])


def test_un_camino_y_lo_que_imprime(capsys):
    m, _, _ = _motor_que_contesta_todo()
    assert prueba_caminos.main(["--camino", "audiencia", "--corte", "0"], motor=m) == 0
    salida = capsys.readouterr().out
    assert "== Crear audiencia con IA" in salida
    assert salida.count("   Semana ") == 4
    assert "lecciones distintas" in salida
    assert "== Empezar desde cero" not in salida


def test_sin_nada_que_pase_el_corte_lo_dice(capsys):
    m, _, _ = _motor_que_contesta_todo()
    assert prueba_caminos.main(["--camino", "desde-cero", "--corte", "2"], motor=m) == 0
    assert capsys.readouterr().out.count("ninguna lección pasó el corte de 2.00") == 4


def test_camino_que_no_existe():
    assert prueba_caminos.main(["--camino", "otro"], motor=buscador.BuscadorFalso()) == 2


def test_sin_clave_no_busca(monkeypatch, capsys):
    monkeypatch.setenv("PINECONE_API_KEY", "")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    assert prueba_caminos.main(["--camino", "audiencia"]) == 1
    assert "PINECONE_API_KEY" in capsys.readouterr().out


class _Grabador:
    """Anota lo que se busca y no encuentra nada."""
    def __init__(self):
        self.consultas: list[str] = []

    def buscar(self, consulta, *, lecciones, k, rerank):
        self.consultas.append(consulta)
        return []


def test_semana_fija_no_busca_y_la_busqueda_reemplaza_al_tema():
    lecciones, familias = aula_catalogo.cargar_con_familias()
    audiencia = [c for c in prueba_caminos.cargar_caminos() if c["id"] == "audiencia"]
    m = _Grabador()
    [c] = prueba_caminos.probar(audiencia, lecciones, familias, motor=m)
    # La semana 1 es fija: 3 búsquedas, y la 4 busca su texto, no el tema.
    assert m.consultas == audiencia[0]["semanas"][1:3] + [audiencia[0]["busqueda"]["4"]]
    assert c["semanas"][0]["busca"] is None
    assert c["semanas"][3]["busca"] == audiencia[0]["busqueda"]["4"]
    assert c["semanas"][3]["tema"] == audiencia[0]["semanas"][3]


def test_la_semana_fija_sale_en_el_orden_del_aula(capsys):
    m, _, _ = _motor_que_contesta_todo()
    assert prueba_caminos.main(["--camino", "mi-negocio", "--corte", "2"], motor=m) == 0
    salida = capsys.readouterr().out
    assert salida.count("(fija: no busca)") == 1
    assert salida.count("ninguna lección pasó el corte de 2.00") == 3
    assert "(busca: «conectar un bot de WhatsApp" in salida
    semana1 = salida.split("Semana 1 · ")[1].split("Semana 2 · ")[0]
    lineas = [l for l in semana1.splitlines() if l.strip().startswith("· [fija]")]
    assert len(lineas) == 5
    # Fundamentos: Prompting va antes que Flash Básico en el Aula.
    assert [("Prompting" in l) for l in lineas] == [True, True, False, False, False]
