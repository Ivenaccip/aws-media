"""Cliente de AssemblyAI para el RAG de clases: transcribir para BUSCAR, no para cortar.

Sale de `tools/transcribe.py` (que no se toca: es el de la rama de edición) y
cambia lo que en búsqueda estorba:

- Perfil de clase publicada: español fijo (una clase que arranca en inglés no se
  detecta como inglés), sin muletillas ni arranques en falso, y la jerga en
  inglés tal cual. `transcribe.py` pide lo contrario porque sirve para cortar.
- Términos clave opcionales (`keyterms_prompt`), que suben la tarifa: el costo
  se calcula SOLO con `tools/pricing.json`.
- Reintentos con espera creciente. Lo único que no se reintenta a ciegas es la
  petición que CREA la transcripción: si pudo haber llegado, reintentar es
  pagar dos veces. En ese caso truena con `EnvioIncierto`.
- Sin bucles de espera aquí: `crear()` devuelve el id para que quien llama lo
  guarde ANTES de esperar, y `consultar()` hace una sola consulta. Así una laptop
  que se duerme a media tanda retoma por id en vez de volver a mandar.

Es el `pipeline/transcripcion.py` que planeó docs/DISENO-GUIA.md §4.6: lo usa
hoy `tools/ingesta_aula.py` en la máquina del dueño y mañana puede usarlo un
worker en la nube.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from tools.normalizers.common import build_canonical, validate_canonical

RAIZ = Path(__file__).resolve().parent.parent
API_BASE = "https://api.assemblyai.com/v2"
SPEECH_MODELS = ["universal-3-5-pro", "universal-2"]
PROMPT_CLASES = (
    "Transcription of a published online class, mostly in Latin American Spanish "
    "with English technical terms (code-switching). Keep English terms exactly as "
    "spoken; do not translate them. Write clean, readable text with punctuation: "
    "omit filler words, false starts and stutters."
)
REINTENTOS = 4
ESPERA_S = 2.0
TIMEOUT_SUBIDA = (10, 900)   # (conectar, leer): un audio de 2 h comprimido sube en minutos
TIMEOUT_API = (10, 60)


class ErrorTranscripcion(RuntimeError):
    pass


class EnvioIncierto(ErrorTranscripcion):
    """La petición que crea la transcripción pudo haber llegado a AssemblyAI.
    No se reintenta: revisa el dashboard antes de volver a mandar."""


def _precios(pricing: dict | None) -> dict:
    if pricing is None:
        pricing = json.loads((RAIZ / "tools" / "pricing.json").read_text(encoding="utf-8"))
    return pricing["assemblyai"]


def tarifa_usd_hora(con_terminos: bool, pricing: dict | None = None) -> float:
    aai = _precios(pricing)
    tarifa = aai["models"][SPEECH_MODELS[0]]["usd_per_hour"]
    if con_terminos:
        tarifa += aai["addons"]["keyterms_prompt"]["usd_per_hour"]
    return tarifa


def costo_usd(duracion_s: float, con_terminos: bool, pricing: dict | None = None) -> float:
    """AssemblyAI factura por segundo."""
    return duracion_s / 3600 * tarifa_usd_hora(con_terminos, pricing)


def payload_clases(audio_url: str, terminos: list[str] | None = None) -> dict:
    payload = {"audio_url": audio_url, "speech_models": SPEECH_MODELS,
               "language_code": "es", "punctuate": True, "format_text": True,
               "prompt": PROMPT_CLASES}
    if terminos:
        payload["keyterms_prompt"] = list(terminos)
    return payload


class AssemblyAI:
    def __init__(self, clave: str, *, http=requests, dormir=time.sleep):
        if not clave:
            raise ErrorTranscripcion("falta ASSEMBLYAI_API_KEY en .env")
        self._cabeceras = {"authorization": clave}
        self._http = http
        self._dormir = dormir

    def _esperar(self, intento: int) -> None:
        self._dormir(ESPERA_S * 2 ** intento)

    def _pedir(self, metodo: str, url: str, **kw) -> requests.Response:
        """Para lo que se puede repetir sin costo: subir audio y consultar."""
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                r = self._http.request(metodo, url, headers=self._cabeceras, **kw)
            except (requests.ConnectionError, requests.Timeout) as e:
                if ultimo:
                    raise ErrorTranscripcion(f"AssemblyAI no respondió: {e}") from e
                self._esperar(intento)
                continue
            if (r.status_code == 429 or r.status_code >= 500) and not ultimo:
                self._esperar(intento)
                continue
            if r.status_code >= 400:
                raise ErrorTranscripcion(f"AssemblyAI respondió {r.status_code}: {r.text[:300]}")
            return r
        raise AssertionError("inalcanzable")

    def subir_audio(self, ruta: Path) -> str:
        """Sube el archivo de audio y devuelve la `upload_url` privada de AssemblyAI."""
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                with open(ruta, "rb") as f:
                    r = self._http.request("POST", f"{API_BASE}/upload", headers=self._cabeceras,
                                           data=f, timeout=TIMEOUT_SUBIDA)
            except (requests.ConnectionError, requests.Timeout) as e:
                if ultimo:
                    raise ErrorTranscripcion(f"no se pudo subir {ruta.name}: {e}") from e
                self._esperar(intento)
                continue
            if (r.status_code == 429 or r.status_code >= 500) and not ultimo:
                self._esperar(intento)
                continue
            if r.status_code >= 400:
                raise ErrorTranscripcion(f"subida rechazada ({r.status_code}): {r.text[:300]}")
            return r.json()["upload_url"]
        raise AssertionError("inalcanzable")

    def crear(self, audio_url: str, terminos: list[str] | None = None) -> str:
        """Pide la transcripción (AQUÍ se paga) y devuelve su id.

        Solo se reintenta lo que seguro no llegó: no poder conectar o un 429.
        Cualquier otro fallo puede haber creado la transcripción → EnvioIncierto."""
        payload = payload_clases(audio_url, terminos)
        for intento in range(REINTENTOS):
            ultimo = intento == REINTENTOS - 1
            try:
                r = self._http.request("POST", f"{API_BASE}/transcript", headers=self._cabeceras,
                                       json=payload, timeout=TIMEOUT_API)
            except requests.ConnectTimeout as e:
                if ultimo:
                    raise ErrorTranscripcion(f"AssemblyAI no respondió: {e}") from e
                self._esperar(intento)
                continue
            except (requests.ConnectionError, requests.Timeout) as e:
                raise EnvioIncierto(
                    "se cortó la conexión al pedir la transcripción; puede que AssemblyAI la "
                    "haya recibido. Revisa el dashboard antes de volver a mandar.") from e
            if r.status_code == 429 and not ultimo:
                self._esperar(intento)
                continue
            if r.status_code >= 500:
                raise EnvioIncierto(
                    f"AssemblyAI respondió {r.status_code} al pedir la transcripción; revisa el "
                    "dashboard antes de volver a mandar.")
            if r.status_code >= 400:
                raise ErrorTranscripcion(f"AssemblyAI rechazó la petición ({r.status_code}): "
                                         f"{r.text[:300]}")
            return r.json()["id"]
        raise AssertionError("inalcanzable")

    def consultar(self, transcript_id: str) -> dict:
        """Una sola consulta. `status`: queued · processing · completed · error."""
        return self._pedir("GET", f"{API_BASE}/transcript/{transcript_id}", timeout=TIMEOUT_API).json()


def a_canonico(data: dict, source_id: str, source_path: str | None = None) -> dict:
    """Respuesta completada de AssemblyAI (ms) → canónico 1.0 (docs/SCHEMA.md)."""
    if data.get("status") != "completed":
        raise ErrorTranscripcion(f"la transcripción no está completa: {data.get('status')}")
    palabras = []
    for w in data.get("words") or []:
        p = {"text": w["text"], "start": round(w["start"] / 1000, 3),
             "end": round(w["end"] / 1000, 3)}
        if w.get("confidence") is not None:
            p["confidence"] = round(w["confidence"], 4)
        palabras.append(p)
    if not palabras:
        raise ErrorTranscripcion("AssemblyAI devolvió una transcripción sin palabras")
    duracion = data.get("audio_duration") or palabras[-1]["end"]
    idioma = (data.get("language_code") or "es").split("_")[0]
    modelo = data.get("speech_model_used") or data.get("speech_model") or SPEECH_MODELS[0]
    doc = build_canonical(source_id, duracion, idioma, "assemblyai", modelo, palabras,
                          source_path=source_path)
    if data.get("id"):
        doc["asr"]["transcript_id"] = data["id"]
    validate_canonical(doc)
    return doc
