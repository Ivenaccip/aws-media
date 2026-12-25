"""tools/medir_pregunta.py (24 dic 2026, la medición de las 10 preguntas en dev):

- 5 de 10 salieron con APIConnectionError: `main()` hacía un `asyncio.run()` por pregunta y
  `llm.client_sin_trazas()` guarda UN cliente sin reintentos cuyas conexiones se atan al loop donde
  se abrieron; la siguiente pregunta reusaba una conexión de un loop ya cerrado. Ahora todas van en
  un solo loop. La prueba de punta a punta corre el SDK real en un proceso aparte contra un OpenAI
  falso local (el guardián de la suite bloquea la red en el proceso de pytest).
- En el API no pasa: Mangum corre cada petición en el mismo loop, que no cierra (se prueba aquí).
- La salida dice qué se encontró: número, lección y puntaje de cada fragmento, sin su texto.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import aula_catalogo, llm
from pipeline.buscador import MARCA_CONTEXTO, Hallazgo
from test_os_pregunta_ia import USO, salida

RAIZ = Path(__file__).resolve().parent.parent


def hallazgos_de(ids_y_puntajes, cuerpo="lo que se dijo en la clase"):
    return [Hallazgo(f"{i}#v#{n}", i, p, None, None, f"Curso · Lección\n{MARCA_CONTEXTO}x\n{cuerpo}")
            for n, (i, p) in enumerate(ids_y_puntajes)]


class Motor:
    def __init__(self, hallazgos):
        self.hallazgos = hallazgos

    def buscar(self, consulta, *, lecciones, k, rerank):
        assert rerank is None and k == 20
        return self.hallazgos


# ---------------------------------------------------------------------------
# qué se encontró

def test_la_fila_dice_que_se_encontro_en_orden_con_puntaje_y_sin_texto(monkeypatch):
    from tools import medir_pregunta
    lecciones, familias = aula_catalogo.cargar_con_familias()
    ids = aula_catalogo.ids_buscables(lecciones)
    resumen = Hallazgo(f"{ids[2]}#r#0", ids[2], 0.9, None, None, "Curso · Lección\nresumen")
    motor = Motor([resumen] + hallazgos_de([(ids[0], 0.58123), (ids[1], 0.49), (ids[0], 0.32)],
                                            cuerpo="SECRETO del fragmento"))

    async def modelo(system, user, **kw):
        return salida("alta", [{"texto": "Dile quién eres.", "citas": [2]}]), USO
    monkeypatch.setattr(llm, "chat_texto", modelo)

    async def medir(esperada):
        return await medir_pregunta.medir_una({"id": 3, "texto": "¿Cómo?", "esperada": esperada},
                                              motor, lecciones, familias)
    fila = asyncio.run(medir([ids[1], ids[3]]))
    assert fila["error"] is None and fila["fragmentos"] == 3
    assert fila["encontrados"] == [{"n": 1, "leccion_id": ids[0], "puntaje": 0.5812},
                                   {"n": 2, "leccion_id": ids[1], "puntaje": 0.49},
                                   {"n": 3, "leccion_id": ids[0], "puntaje": 0.32}]
    assert "SECRETO" not in json.dumps(fila["encontrados"])          # el resumen no lo leyó el modelo
    assert fila["esperadas_entre_fragmentos"] == [ids[1]] and fila["citadas"] == [ids[1]]
    assert asyncio.run(medir(None))["esperadas_entre_fragmentos"] is None
    assert asyncio.run(medir([]))["esperadas_entre_fragmentos"] == []


def test_si_la_busqueda_falla_la_fila_queda_vacia_y_dice_la_clase(monkeypatch):
    from tools import medir_pregunta
    lecciones, familias = aula_catalogo.cargar_con_familias()

    class Roto:
        def buscar(self, *a, **k):
            raise ConnectionError("detalle")
    fila = asyncio.run(medir_pregunta.medir_una({"id": 1, "texto": "x", "esperada": []}, Roto(),
                                                lecciones, familias))
    assert fila["error"] == "ConnectionError" and fila["encontrados"] == []
    assert fila["esperadas_entre_fragmentos"] is None


def test_medir_todas_va_en_un_solo_loop(monkeypatch):
    """El doble se ata al loop de la primera llamada, como las conexiones del SDK."""
    from tools import medir_pregunta
    lecciones, familias = aula_catalogo.cargar_con_familias()
    ids = aula_catalogo.ids_buscables(lecciones)
    loops = []

    async def modelo(system, user, **kw):
        loop = asyncio.get_running_loop()
        if loops and loop is not loops[0]:
            raise ConnectionError("conexión de un loop ya cerrado")
        loops.append(loop)
        return salida("alta", [{"texto": "a", "citas": [1]}]), USO
    monkeypatch.setattr(llm, "chat_texto", modelo)
    preguntas = [{"id": i, "texto": f"p{i}", "esperada": None} for i in range(1, 5)]
    vistas = []
    filas = asyncio.run(medir_pregunta.medir_todas(preguntas, Motor(hallazgos_de([(ids[0], 0.5)])),
                                                   lecciones, familias, lambda p, f: vistas.append(p["id"])))
    assert [f["error"] for f in filas] == [None] * 4 and len(loops) == 4 and vistas == [1, 2, 3, 4]


# ---------------------------------------------------------------------------
# punta a punta: main() con el SDK real contra un OpenAI falso local con keep-alive

GUION = r'''
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

raiz, salida_json = sys.argv[1], sys.argv[2]
sys.path.insert(0, raiz)
os.environ["LANGFUSE_TRACING_ENABLED"] = "false"
for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PROMPTS"):
    os.environ.pop(k, None)

CONTENIDO = json.dumps({"fuera_de_tema": False, "cobertura": "alta",
                        "parrafos": [{"texto": "Dile quién eres.", "citas": [1]}]})
RESP = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": CONTENIDO}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"          # keep-alive: la conexión queda en el pool entre preguntas

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        b = json.dumps(RESP).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(OPENAI_API_KEY="sk-falsa", PINECONE_API_KEY="falsa",
                  OPENAI_BASE_URL=f"http://127.0.0.1:{srv.server_address[1]}/v1")

from pipeline import aula_catalogo
from pipeline.buscador import MARCA_CONTEXTO, Hallazgo
from tools import medir_pregunta

lecciones, _ = aula_catalogo.cargar_con_familias()
ids = aula_catalogo.ids_buscables(lecciones)


class Motor:
    def buscar(self, consulta, *, lecciones, k, rerank):
        return [Hallazgo(f"{ids[0]}#v#0", ids[0], 0.55, None, None,
                         f"Curso · Lección\n{MARCA_CONTEXTO}x\nlo que se dijo")]


medir_pregunta._motor = lambda indice: Motor()
print("CODIGO", medir_pregunta.main(["--confirmar", "--solo", "1,2,3,4,5,6", "--indice", "aula-dev",
                                     "--salida", salida_json]))
'''


def test_main_mide_todas_sin_conexiones_de_un_loop_cerrado(tmp_path):
    """Antes: bien, APIConnectionError, bien, APIConnectionError… Ahora: todas bien."""
    guion = tmp_path / "medir.py"
    guion.write_text(GUION, encoding="utf-8")
    salida_json = tmp_path / "medicion.json"
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    env["NO_PROXY"] = "127.0.0.1,localhost"
    r = subprocess.run([sys.executable, str(guion), str(RAIZ), str(salida_json)], cwd=tmp_path,
                       env=env, capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert "CODIGO 0" in r.stdout, f"el guion no terminó:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
    datos = json.loads(salida_json.read_text(encoding="utf-8"))
    assert [f["error"] for f in datos["preguntas"]] == [None] * 6
    assert datos["resumen"]["errores"] == 0
    assert all(f["encontrados"][0]["puntaje"] == 0.55 for f in datos["preguntas"])


# ---------------------------------------------------------------------------
# en el API no pasa: Mangum corre cada petición en el mismo loop

MANGUM = r'''
import asyncio, json, sys
sys.path.insert(0, sys.argv[1])
from fastapi import FastAPI
from mangum import Mangum

app = FastAPI()


@app.get("/loop")
async def loop():
    return {"id": id(asyncio.get_running_loop())}


handler = Mangum(app, lifespan="off")          # como server/lambda_handler.py
evento = {"version": "2.0", "routeKey": "$default", "rawPath": "/loop", "rawQueryString": "",
          "headers": {"host": "api.prueba"}, "isBase64Encoded": False,
          "requestContext": {"http": {"method": "GET", "path": "/loop", "protocol": "HTTP/1.1",
                                      "sourceIp": "1.2.3.4"}, "stage": "$default"}}
print("IDS " + json.dumps([json.loads(handler(evento, None)["body"])["id"] for _ in range(3)]))
'''


def test_mangum_corre_cada_peticion_en_el_mismo_loop(tmp_path):
    """En un proceso nuevo, como la Lambda: tres invocaciones del handler, un solo loop. Por eso el
    cliente sin trazas del API no se topa con conexiones de un loop cerrado."""
    guion = tmp_path / "invocar_handler.py"
    guion.write_text(MANGUM, encoding="utf-8")
    r = subprocess.run([sys.executable, str(guion), str(RAIZ)], cwd=tmp_path, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    linea = [x for x in r.stdout.splitlines() if x.startswith("IDS ")]
    assert linea, f"el guion no terminó:\n{r.stdout}\n{r.stderr[-2000:]}"
    assert len(set(json.loads(linea[0].removeprefix("IDS ")))) == 1


# ---------------------------------------------------------------------------
# el prompt no le hace prometer lo que no puede saber

def test_el_prompt_no_dice_que_algo_no_viene_en_las_clases():
    texto = (RAIZ / "prompts" / "pregunta_system.md").read_text(encoding="utf-8")
    assert "«No lo encontré en las clases, pero en general…»" in texto
    assert "Esto no viene en las clases" not in texto
    assert "nunca digas que algo no viene en las clases" in texto
