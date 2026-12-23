"""RAG del Aula — de los videos de las clases a Pinecone (lo corre el dueño en su máquina).

    python tools/ingesta_aula.py videos                          # lista los videos de la carpeta
    python tools/ingesta_aula.py catalogo-borrador               # propone el catálogo desde los nombres
    python tools/ingesta_aula.py validar                         # revisa el catálogo y los archivos
    python tools/ingesta_aula.py transcribir                     # ENSAYO: duración y costo, no manda nada
    python tools/ingesta_aula.py transcribir --confirmar         # AssemblyAI (CUESTA): clase por clase,
                                                                 #   con su costo y el acumulado
    python tools/ingesta_aula.py trocear                         # gratis: parte y da el reporte
    python tools/ingesta_aula.py resumir                         # ENSAYO: costo del resumen por lección
    python tools/ingesta_aula.py resumir --confirmar             # OpenAI (CUESTA): resumen + contextos
    python tools/ingesta_aula.py probar-pinecone --confirmar     # prueba la clave de punta a punta
    python tools/ingesta_aula.py crear-indice --confirmar        # una vez por proyecto de Pinecone
    python tools/ingesta_aula.py subir --confirmar               # sube los trozos a Pinecone
    python tools/ingesta_aula.py buscar "¿cómo le doy contexto a Claude?"   # la directa y la ruta
        [--corte 0.3]                                            #   en el orden del curso
    python tools/ingesta_aula.py evaluar                         # las preguntas de prueba, con su lección
    python tools/ingesta_aula.py subir-loom --crear-lista         # tu lista de videos para Loom, para editar
        [--excluir "Carpeta 1" "Carpeta 2"]                    #   (esas carpetas quedan fuera)
    python tools/ingesta_aula.py catalogo-borrador --lista       # el borrador, solo con los videos de tu lista
    python tools/ingesta_aula.py subir-loom --lista               # ENSAYO: qué videos de tu lista subiría
    python tools/ingesta_aula.py subir-loom --lista --confirmar   # los sube a Loom (privados)
    python tools/ingesta_aula.py subir-loom --solo bot-wpp-01 --confirmar   # o por lección del catálogo

`--solo id1,id2` limita cualquier paso a esas lecciones.

DE DÓNDE SALE CADA COSA

- Catálogo: media/library/aula/catalogo.json (pipeline/aula_catalogo.py). Cada
  lección con video trae `archivo`: su ruta dentro de la carpeta de videos.
- Carpeta de videos: `--videos <carpeta>` o AULA_VIDEOS_DIR en .env (la carpeta
  de OneDrive sincronizada en tu máquina).
- Claves en .env: ASSEMBLYAI_API_KEY, PINECONE_API_KEY y OPENAI_API_KEY (solo
  para `resumir`). Nunca se imprimen. Dev y prod comparten la clave de Pinecone y se separan
  por índice: sin nada va al de prod (`aula-v1`); para dev, antepón PINECONE_INDICE=aula-dev.
- Modelo de `resumir`: gpt-6-luna (AULA_RESUMEN_MODELO lo cambia; tiene que tener
  precio en tools/pricing.json §rag.modelos o no corre).
- Preguntas de `evaluar`: media/library/aula/preguntas.json (pregunta, lección
  esperada y minuto; lección null = de control, no debería salir nada fuerte;
  `ruta_esperada` opcional: las lecciones en el orden en que deberían salir).
- Orden de los cursos en la ruta de `buscar`: «familias» en catalogo.json (opcional;
  docs/AULA-RAG.md, decisión 8). Las que dicen «primero» van arriba; las demás, en cada
  búsqueda, de la que mejor contesta a la que menos; un curso sin familia va al final.
- Términos clave: media/library/aula/terminos.txt (uno por línea). Mejoran la
  jerga en inglés y suben la tarifa (tools/pricing.json); `--sin-terminos` los apaga.

LO QUE SE GUARDA

- Transcripts: media/library/aula/transcripts/<id>.canonical.json (fuera de git).
  Se transcribe UNA vez por lección: si existe, no se vuelve a pagar.
- El id de cada transcripción en curso se anota en _pendientes.json ANTES de
  esperar. Si se corta (Ctrl+C, la laptop se duerme), volver a correr
  `transcribir` retoma esos ids sin pagar otra vez.
- Resúmenes: media/library/aula/resumenes/<id>.json (fuera de git). Revísalos y
  edítalos a mano si algo no cuadra; `trocear` y `subir` usan lo que diga el
  archivo. Si el troceo cambia, el resumen queda «desactualizado» y no se usa
  hasta volver a correr `resumir`.
- Trozos del último `trocear`: work/aula/trozos.jsonl.
- Registro de cada corrida con --confirmar (transcribir, resumir, subir, subir-loom):
  work/aula/registros/<acción>-<fecha>.log, lo mismo que sale en pantalla, renglón por
  renglón; termina con «== Fin de la corrida ==». Sirve para seguir el avance desde otra
  ventana o que otra sesión de Claude lo lea sin tomar la ventana.
- Lo subido a Loom: media/library/aula/loom.json (fuera de git): ari, liga, carpeta,
  visibilidad y título por video (la llave es la ruta del video). Se guarda tras cada
  paso; volver a correr `subir-loom` sigue donde se quedó y no vuelve a subir lo que ya está.
- Tu lista para Loom: media/library/aula/loom-lista.txt (fuera de git), un video por
  línea. Un video del catálogo toma su curso y título; uno que no está, los saca del
  nombre como `catalogo-borrador` («Bot WPP/FIA_WPP_4_Conexion API.mp4» → «4. Conexion API»).
- Borrador del catálogo: media/library/aula/catalogo.borrador.json (fuera de git).
  NUNCA se escribe encima de catalogo.json: lo revisas, lo validas con
  `--catalogo media/library/aula/catalogo.borrador.json validar` y pasas a
  catalogo.json lo que esté bien.

LOOM (pipeline/aula_loom.py): por el servidor MCP de Atlassian, con un token de API.
En el .env: ATLASSIAN_EMAIL, ATLASSIAN_API_TOKEN (con permisos de Loom; el admin de la
organización tiene que activar el acceso por token) y LOOM_SITIO (p. ej.
tusitio.atlassian.net). Cada curso va a su carpeta. Loom no deja leer la visibilidad
con la que nace un video: se fija justo después de publicar (`--visibilidad`,
privado por omisión).

SUBIR REEMPLAZA: las claves son `<id>#v#<n>`; se suben los trozos nuevos y luego
se borran los de esa lección que ya no existen. Así no quedan trozos fantasma.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path, PurePosixPath

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from datetime import datetime, timezone  # noqa: E402

from pipeline import (aula_borrador, aula_catalogo, aula_loom, aula_resumen,  # noqa: E402
                      aula_trozos, buscador, transcripcion)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

AULA = RAIZ / "media" / "library" / "aula"
TRANSCRIPTS = AULA / "transcripts"
PENDIENTES = TRANSCRIPTS / "_pendientes.json"
TERMINOS = AULA / "terminos.txt"
RESUMENES = AULA / "resumenes"
PREGUNTAS = AULA / "preguntas.json"
BORRADOR = AULA / "catalogo.borrador.json"
TRABAJO = RAIZ / "work" / "aula"
INTERVALO_S = 15


# ------------------------------------------------------------------ utilidades

def seleccionar(lecciones: list, solo: str | None) -> list:
    if not solo:
        return lecciones
    pedidas = [s.strip() for s in solo.split(",") if s.strip()]
    ids = {l.id for l in lecciones}
    faltan = [p for p in pedidas if p not in ids]
    if faltan:
        raise SystemExit(f"--solo: no están en el catálogo: {', '.join(faltan)}")
    return [l for l in lecciones if l.id in pedidas]


def ruta_canonico(leccion_id: str, base: Path = TRANSCRIPTS) -> Path:
    return base / f"{leccion_id}.canonical.json"


def leer_terminos(ruta: Path = TERMINOS) -> list[str]:
    if not ruta.exists():
        return []
    return [t.strip() for t in ruta.read_text(encoding="utf-8").splitlines()
            if t.strip() and not t.strip().startswith("#")]


def leer_pendientes(ruta: Path = PENDIENTES) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}


def guardar_pendientes(pendientes: dict, ruta: Path = PENDIENTES) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(pendientes, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ruta)


def carpeta_videos(arg: str | None) -> Path:
    valor = arg or os.getenv("AULA_VIDEOS_DIR", "")
    if not valor:
        raise SystemExit("Falta la carpeta de videos: --videos <carpeta> o AULA_VIDEOS_DIR en .env")
    carpeta = Path(valor).expanduser()
    if not carpeta.is_dir():
        raise SystemExit(f"No existe la carpeta de videos: {carpeta}")
    return carpeta


def duracion_s(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(video)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def extraer_audio(video: Path, destino: Path) -> Path:
    """Solo la voz, mono 16 kHz en AAC: una hora pesa ~30 MB en vez de los GB del video."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1",
                    "-ar", "16000", "-c:a", "aac", "-b:a", "64k", str(destino)], check=True)
    return destino


def _dolares(x: float) -> str:
    if 0 < x < 0.01:
        return "menos de $0.01 dólares"
    return f"${x:.2f} dólares"


# ------------------------------------------------------------------ videos

EXTENSIONES_VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}


def listar_videos(videos: Path) -> list[Path]:
    """Los videos de la carpeta, ordenados. Solo lee nombres y tamaños: no abre los
    archivos (con OneDrive «a petición», abrirlos los descargaría)."""
    # «._algo.mp4» son metadatos que deja una Mac al copiar (AppleDouble): no son videos.
    return sorted(p for p in videos.rglob("*")
                  if p.is_file() and p.suffix.lower() in EXTENSIONES_VIDEO
                  and not p.name.startswith("._"))


def ruta_video(videos: Path, archivo: str) -> Path:
    """Dónde está en disco el video de `archivo`. El catálogo guarda los acentos compuestos
    (NFC: «ó» es un carácter) y una carpeta que pasó por una Mac los trae descompuestos (NFD:
    «o» + acento); se ven igual, pero Windows no los iguala. Si no está tal cual, se busca
    carpeta por carpeta sin distinguir esas dos formas ni mayúsculas. Solo lee nombres: no
    abre nada (OneDrive «a petición» no descarga). Si no aparece, devuelve la ruta tal cual."""
    directa = videos / archivo
    if directa.is_file():
        return directa
    actual = videos
    for parte in PurePosixPath(str(archivo).replace("\\", "/")).parts:
        if (actual / parte).exists():
            actual = actual / parte
            continue
        clave = unicodedata.normalize("NFC", parte).casefold()
        try:
            actual = next(h for h in actual.iterdir()
                          if unicodedata.normalize("NFC", h.name).casefold() == clave)
        except (OSError, StopIteration):
            return directa
    return actual


def cmd_videos(videos: Path, lecciones: list) -> int:
    """Lista los videos de la carpeta con la ruta que va en `archivo` del catálogo."""
    en_catalogo = {aula_loom._llave(l.archivo): l.id for l in lecciones if l.archivo}
    archivos = listar_videos(videos)
    print(f"Carpeta: {videos} ({len(archivos)} videos)")
    vacios = 0
    for p in archivos:
        rel = p.relative_to(videos).as_posix()
        tam = p.stat().st_size
        vacios += tam == 0
        id_ = en_catalogo.get(aula_loom._llave(rel))
        marca = f"  → en el catálogo como {id_}" if id_ else ""
        aviso = "  (VACÍO: 0 bytes)" if tam == 0 else ""
        print(f"  {tam / 1024**2:>9,.0f} MB  {rel}{aviso}{marca}")
    if vacios:
        print(f"{vacios} archivo(s) pesan 0 bytes: no tienen video y no se pueden transcribir.")
    return 0


# ------------------------------------------------------------------ catálogo (borrador)

def cmd_catalogo_borrador(videos: Path, *, catalogo: Path, destino: Path = BORRADOR,
                          reemplazar: bool = False, lista: Path | None = None) -> int:
    """Propone el catálogo a partir de los nombres de los videos (pipeline/aula_borrador.py).

    Escribe `destino`, nunca `catalogo`: las lecciones que ya están van tal cual, las nuevas
    con la liga en POR-LLENAR, y lo dudoso (vacíos, «BORRAR», versiones repetidas, «11y12»…)
    en «revisar», fuera de las lecciones, para que el dueño decida."""
    if destino.resolve() == catalogo.resolve():
        raise SystemExit("El borrador no se escribe encima del catálogo: usa otra --salida.")
    if destino.exists() and not reemplazar:
        raise SystemExit(f"Ya existe {destino}. Si ya lo editaste, guárdalo con otro nombre; "
                         "para generarlo de nuevo, agrega --reemplazar.")
    filas: list[dict] = []
    familias: list[dict] = []
    if catalogo.exists():
        try:
            aula_catalogo.cargar(catalogo)
        except aula_catalogo.CatalogoInvalido as e:
            print(f"{e}\nArregla el catálogo primero: el borrador copia sus lecciones tal cual.")
            return 2
        datos = json.loads(catalogo.read_text(encoding="utf-8"))
        filas, familias = datos["lecciones"], datos.get("familias") or []
    archivos = [(p.relative_to(videos).as_posix(), p.stat().st_size) for p in listar_videos(videos)]
    if lista is not None:
        # Solo los videos de la lista del dueño: la misma que decide qué sube a Loom.
        if not lista.exists():
            raise SystemExit(f"No existe la lista {_mostrar(lista)}. Créala con "
                             "`subir-loom --crear-lista`.")
        rutas, errores = aula_loom.leer_lista(aula_loom.leer_texto(lista),
                                              [a for a, _ in archivos], videos)
        if errores:
            print(f"No escribí el borrador: la lista tiene {len(errores)} línea(s) que no sirven:")
            for e in errores:
                print(f"  {e}")
            return 2
        en_lista = set(rutas)
        archivos = [(a, t) for a, t in archivos if a in en_lista]
        print(f"Solo los {len(archivos)} videos de tu lista ({_mostrar(lista)}).")
    borrador = aula_borrador.proponer(archivos, filas)
    if familias:    # el orden de los cursos que ya decidiste viaja con sus lecciones
        hay = {f["curso"] for f in borrador["lecciones"]}
        quedan = [{**f, "cursos": [c for c in f["cursos"] if c in hay]} for f in familias]
        fuera = [c for f in familias for c in f["cursos"] if c not in hay]
        if fuera:
            print(f"Fuera de «familias» en el borrador (ya no tienen lecciones): {', '.join(fuera)}")
        borrador = {"version": borrador["version"],
                    "familias": [f for f in quedan if f["cursos"]],
                    **{c: v for c, v in borrador.items() if c != "version"}}
    if borrador["lecciones"]:
        aula_catalogo.validar(borrador)          # si no pasa es un error nuestro: que truene aquí
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(borrador, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(destino)

    r = borrador["resumen"]
    print(f"Carpeta: {videos} ({r['videos']} videos)")
    print(f"  {r['ya_en_catalogo']:>4} ya están en el catálogo (van tal cual)")
    print(f"  {r['nuevas']:>4} lecciones nuevas propuestas")
    print(f"  {r['por_revisar']:>4} por revisar (no entran a «lecciones» hasta que decidas)")
    for item in borrador["revisar"]:
        print(f"    - {item['archivo']}: {'; '.join(item['motivos'])}")
    if r["del_catalogo_sin_archivo"] and lista is not None:
        print(f"\nOjo: {len(r['del_catalogo_sin_archivo'])} lección(es) del catálogo no están en tu "
              f"lista ({', '.join(r['del_catalogo_sin_archivo'])}). Siguen en el borrador tal cual: "
              "quítalas si ya no van.")
    elif r["del_catalogo_sin_archivo"]:
        print(f"\nOjo: {len(r['del_catalogo_sin_archivo'])} lección(es) del catálogo no están en esta "
              f"carpeta ({', '.join(r['del_catalogo_sin_archivo'])}). ¿Es la carpeta correcta?")
    ruta = destino.resolve()
    ruta = ruta.relative_to(RAIZ).as_posix() if ruta.is_relative_to(RAIZ) else str(ruta)
    print(f"\nEscrito: {destino}")
    print("Siguiente: revisa curso, título y orden; resuelve «revisar» (copia su «propuesta» a "
          "«lecciones» o quítala); valida con\n"
          f"  python tools/ingesta_aula.py --catalogo {ruta} validar\n"
          "y pasa a catalogo.json lo que esté bien. Las ligas quedan en POR-LLENAR.")
    return 0


# ------------------------------------------------------------------ validar

def cmd_validar(lecciones: list, videos: Path | None) -> int:
    con_video = [l for l in lecciones if l.archivo]
    print(f"Catálogo OK: {len(lecciones)} lecciones ({len(con_video)} con video, "
          f"{sum(1 for l in lecciones if l.texto.strip())} con texto, "
          f"{sum(1 for l in lecciones if not l.visible)} ocultas).")
    faltan = []
    for l in con_video:
        estado = "transcrita" if ruta_canonico(l.id).exists() else "sin transcribir"
        if videos is not None and not ruta_video(videos, l.archivo).is_file():
            faltan.append(l)
            estado += " · ARCHIVO NO ENCONTRADO"
        print(f"  {l.id:<24} {estado:<20} {l.archivo}")
    por_llenar = [l.id for l in lecciones if "POR-LLENAR" in l.url]
    if por_llenar:
        print(f"\nLiga pendiente (no frena la ingesta; la liga no va a Pinecone): {', '.join(por_llenar)}")
    if faltan:
        print(f"\n{len(faltan)} archivo(s) no están en {videos}.")
        return 1
    return 0


# ------------------------------------------------------------------ transcribir

def esperar(cli, pendientes: dict, lecciones_por_id: dict, *, dormir=time.sleep,
            ruta_pendientes: Path = PENDIENTES, base: Path = TRANSCRIPTS) -> list[str]:
    """Consulta los ids anotados hasta que terminen. Devuelve las lecciones que fallaron."""
    fallidas = []
    primero = True
    while pendientes:
        if not primero:
            dormir(INTERVALO_S)
        primero = False
        for lid, info in list(pendientes.items()):
            data = cli.consultar(info["transcript_id"])
            if data.get("status") == "completed":
                l = lecciones_por_id.get(lid)
                doc = transcripcion.a_canonico(data, lid, l.archivo if l else info.get("archivo"))
                destino = ruta_canonico(lid, base)
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
                audio = info.get("audio")
                if audio and Path(audio).exists():
                    Path(audio).unlink()
                print(f"  {lid}: listo, {len(doc['words'])} palabras")
            elif data.get("status") == "error":
                fallidas.append(lid)
                print(f"  {lid}: AssemblyAI devolvió error: {data.get('error')}")
            else:
                continue
            del pendientes[lid]
            guardar_pendientes(pendientes, ruta_pendientes)
        if pendientes:
            print(f"  … esperando {len(pendientes)}: {', '.join(pendientes)}")
    return fallidas


def cmd_transcribir(lecciones: list, *, videos: Path, terminos: list[str], confirmar: bool,
                    cli=None, dormir=time.sleep, base: Path = TRANSCRIPTS,
                    ruta_pendientes: Path = PENDIENTES, trabajo: Path = TRABAJO) -> int:
    pendientes = leer_pendientes(ruta_pendientes)
    por_id = aula_catalogo.por_id(lecciones)
    nuevas = [l for l in lecciones if l.archivo and l.id not in pendientes
              and not ruta_canonico(l.id, base).exists()]
    hechas = [l for l in lecciones if l.archivo and ruta_canonico(l.id, base).exists()]
    if hechas:
        print(f"Ya transcritas (no se vuelven a pagar): {', '.join(l.id for l in hechas)}")

    duraciones = {}
    if nuevas:
        faltan = [l for l in nuevas if not ruta_video(videos, l.archivo).is_file()]
        if faltan:
            raise SystemExit("No encuentro estos archivos en " + str(videos) + ":\n" +
                             "\n".join(f"  {l.id}: {l.archivo}" for l in faltan))
        tarifa = transcripcion.tarifa_usd_hora(bool(terminos))
        print(f"{'Costo' if confirmar else 'Preview de costo'} (AssemblyAI "
              f"{transcripcion.SPEECH_MODELS[0]}, ${tarifa:.2f} dólares por hora"
              f"{', con términos clave' if terminos else ''}; se cobra por segundo):")
        if not confirmar:
            # El ensayo mide todo antes. Con --confirmar se mide y se manda clase por clase
            # (abajo): con OneDrive «a petición», medir todo primero es bajar todo primero.
            total = 0.0
            for l in nuevas:
                duraciones[l.id] = duracion_s(ruta_video(videos, l.archivo))
                costo = transcripcion.costo_usd(duraciones[l.id], bool(terminos))
                total += costo
                print(f"  {l.id:<24} {aula_catalogo.minuto(duraciones[l.id]):>8}  ≈ {_dolares(costo)}")
            horas = sum(duraciones.values()) / 3600
            print(f"  TOTAL: {len(nuevas)} lección(es), {horas:.2f} h ≈ {_dolares(total)}. "
                  "(Free tier: verifica tu crédito en el dashboard de AssemblyAI.)")
            print("Ensayo: no se mandó nada. Agrega --confirmar para transcribir (cuesta).")

    if not pendientes and not (nuevas and confirmar):
        return 0
    if cli is None:
        cli = transcripcion.AssemblyAI(os.getenv("ASSEMBLYAI_API_KEY", ""))

    if nuevas and confirmar:
        total, segundos = 0.0, 0.0
        for n, l in enumerate(nuevas, 1):
            video = ruta_video(videos, l.archivo)
            duraciones[l.id] = duracion_s(video)
            costo = transcripcion.costo_usd(duraciones[l.id], bool(terminos))
            total += costo
            segundos += duraciones[l.id]
            print(f"  [{n}/{len(nuevas)}] {l.id:<24} {aula_catalogo.minuto(duraciones[l.id]):>8}  "
                  f"≈ {_dolares(costo)} (van {_dolares(total)})")
            audio = extraer_audio(video, trabajo / "audio" / f"{l.id}.m4a")
            url = cli.subir_audio(audio)
            tid = cli.crear(url, terminos or None)
            pendientes[l.id] = {"transcript_id": tid, "archivo": l.archivo, "audio": str(audio),
                                "duracion_s": round(duraciones[l.id], 3),
                                "terminos": bool(terminos)}
            guardar_pendientes(pendientes, ruta_pendientes)   # ANTES de esperar
            print(f"      enviada ({tid})")
        print(f"  TOTAL: {len(nuevas)} lección(es), {segundos / 3600:.2f} h ≈ {_dolares(total)}. "
              "(Free tier: verifica tu crédito en el dashboard de AssemblyAI.)")

    if pendientes:
        print(f"Esperando a AssemblyAI ({len(pendientes)}). Si lo cortas, vuelve a correr "
              "`transcribir`: retoma sin pagar otra vez.")
    fallidas = esperar(cli, pendientes, por_id, dormir=dormir, ruta_pendientes=ruta_pendientes,
                       base=base)
    return 1 if fallidas else 0


# ------------------------------------------------------------------ trocear

def _trocear(lecciones: list, base: Path = TRANSCRIPTS, resumenes: Path | None = RESUMENES
             ) -> tuple[list, list[str], dict[str, str]]:
    """(trozos, sin transcript, estado del resumen por lección: «sí» · «desactualizado» · «—»).
    Con `resumenes=None`, los trozos sin contexto (lo que se le manda al modelo)."""
    trozos, sin_transcript, estado = [], [], {}
    for l in lecciones:
        canonico = None
        if l.archivo:
            ruta = ruta_canonico(l.id, base)
            if ruta.exists():
                canonico = json.loads(ruta.read_text(encoding="utf-8"))
            else:
                sin_transcript.append(l.id)
                if not l.texto.strip():
                    continue
        ts = aula_trozos.trocear_leccion(l, canonico)
        if resumenes is not None and ts:
            resumen = aula_resumen.cargar(l.id, resumenes)
            if resumen is None:
                estado[l.id] = "—"
            elif aula_resumen.vigente(resumen, ts):
                estado[l.id] = "sí"
                ts = aula_resumen.aplicar(l, ts, resumen)
            else:
                estado[l.id] = "desactualizado"
        trozos += ts
    return trozos, sin_transcript, estado


def trozos_de(lecciones: list, base: Path = TRANSCRIPTS, resumenes: Path | None = RESUMENES
              ) -> tuple[list, list[str]]:
    trozos, sin_transcript, _ = _trocear(lecciones, base, resumenes)
    return trozos, sin_transcript


def _avisar_desactualizados(estado: dict[str, str]) -> None:
    viejos = [lid for lid, e in estado.items() if e == "desactualizado"]
    if viejos:
        print(f"Resumen desactualizado (el troceo cambió; no se usa): {', '.join(viejos)}. "
              "Corre `resumir` otra vez para esas.")


def cmd_trocear(lecciones: list, *, muestra: int, base: Path = TRANSCRIPTS,
                trabajo: Path = TRABAJO, resumenes: Path = RESUMENES) -> int:
    trozos, sin_transcript, estado = _trocear(lecciones, base, resumenes)
    por_leccion: dict[str, list] = {}
    for t in trozos:
        por_leccion.setdefault(t.leccion_id, []).append(t)
    print(f"{'Lección':<24} {'Trozos':>6}  {'Caracteres mín/prom/máx':>24}  {'Cubre':<15} Resumen")
    for lid, todos in por_leccion.items():
        ts = [t for t in todos if t.tipo != "resumen"]
        largos = [len(t.cuerpo) for t in ts]
        videos = [t for t in ts if t.tipo == "video"]
        cubre = (f"{aula_catalogo.minuto(videos[0].inicio_s)}–{aula_catalogo.minuto(videos[-1].fin_s)}"
                 if videos else "solo texto")
        print(f"{lid:<24} {len(ts):>6}  {min(largos):>7}/{sum(largos) // len(largos)}/{max(largos):<7}"
              f"       {cubre:<15} {estado.get(lid, '—')}")
    resumenes_n = sum(1 for t in trozos if t.tipo == "resumen")
    print(f"Total: {len(trozos) - resumenes_n} trozos"
          + (f" y {resumenes_n} resumen(es)." if resumenes_n else "."))
    if sin_transcript:
        print(f"Sin transcript (corre `transcribir`): {', '.join(sin_transcript)}")
    _avisar_desactualizados(estado)
    for lid, todos in por_leccion.items():
        if not muestra:
            break
        for t in todos:
            if t.tipo == "resumen":
                print(f"\n[{t.clave} · resumen de la lección]\n{t.texto.split(chr(10), 1)[1]}")
        for t in [t for t in todos if t.tipo != "resumen"][:muestra]:
            cuando = (f"{aula_catalogo.minuto(t.inicio_s)}–{aula_catalogo.minuto(t.fin_s)}"
                      if t.inicio_s is not None else "texto")
            contexto = aula_trozos.contexto_de(t)
            print(f"\n[{t.clave} · {cuando} · {len(t.cuerpo)} caracteres]"
                  + (f"\n{aula_trozos.MARCA_CONTEXTO}{contexto}\n---" if contexto else "")
                  + f"\n{t.cuerpo}")
    trabajo.mkdir(parents=True, exist_ok=True)
    with open(trabajo / "trozos.jsonl", "w", encoding="utf-8") as f:
        for t in trozos:
            f.write(json.dumps(t.registro(), ensure_ascii=False) + "\n")
    print(f"\nRegistros: {trabajo / 'trozos.jsonl'}")
    return 0


# ------------------------------------------------------------------ resumir

def cmd_resumir(lecciones: list, *, confirmar: bool, rehacer: bool = False, cli=None,
                base: Path = TRANSCRIPTS, resumenes: Path = RESUMENES,
                pricing: dict | None = None) -> int:
    """Una llamada a OpenAI por lección: resumen, temas y un contexto por trozo.
    Lo ya resumido (y vigente) no se vuelve a pagar, salvo con --rehacer."""
    nombre = aula_resumen.modelo()
    precio = aula_resumen.precio(nombre, pricing)
    if precio is None:
        print(f"No hay precio de {nombre} en tools/pricing.json (§rag.modelos): "
              "no se corre sin preview de costo.")
        return 1
    hechas, sin_transcript, nuevas = [], [], []
    for l in lecciones:
        if l.archivo and not ruta_canonico(l.id, base).exists():
            sin_transcript.append(l.id)
            continue
        crudos, _, _ = _trocear([l], base, None)
        if not crudos:
            continue
        actual = aula_resumen.cargar(l.id, resumenes)
        if actual and aula_resumen.vigente(actual, crudos) and not rehacer:
            hechas.append(l.id)
            continue
        nota = ("se rehace" if rehacer else "desactualizado") if actual else ""
        nuevas.append((l, crudos, nota))
    if hechas:
        print(f"Ya resumidas (no se vuelven a pagar; --rehacer las repite): {', '.join(hechas)}")
    if sin_transcript:
        print(f"Sin transcript (corre `transcribir` primero): {', '.join(sin_transcript)}")
    if not nuevas:
        print("Nada que resumir.")
        return 0
    print(f"Preview de costo (OpenAI {nombre}: ${precio['entrada']:.2f} dólares por millón de "
          f"tokens de entrada y ${precio['salida']:.2f} por millón de salida; es un estimado, el "
          "real sale al terminar):")
    total = 0.0
    for l, crudos, nota in nuevas:
        entrada, salida = aula_resumen.estimar_tokens(l, crudos)
        costo = aula_resumen.costo_usd(nombre, entrada, salida, pricing=pricing)
        total += costo
        print(f"  {l.id:<24} {len(crudos):>4} trozos  ~{entrada:,} tokens  ≈ {_dolares(costo)}"
              + (f"  ({nota})" if nota else ""))
    print(f"  TOTAL: {len(nuevas)} lección(es) ≈ {_dolares(total)}. "
          "(Verifica tu crédito en el dashboard de OpenAI.)")
    if not confirmar:
        print("Ensayo: no se mandó nada. Agrega --confirmar para resumir (cuesta).")
        return 0
    cli = cli or aula_resumen.OpenAI(os.getenv("OPENAI_API_KEY", ""))
    gastado, sin_precio, fallas = 0.0, False, []
    for l, crudos, _ in nuevas:
        try:
            respuesta, uso, error = cli.resumir(l, crudos, nombre)
        except aula_resumen.ErrorResumen as e:
            fallas.append(l.id)
            print(f"  {l.id}: falló: {e}")
            continue
        costo = aula_resumen.costo_usd(nombre, uso["entrada"], uso["salida"], uso["cache_leida"],
                                       pricing)
        if costo is None:
            sin_precio = True
        else:
            gastado += costo
        if error:
            fallas.append(l.id)
            print(f"  {l.id}: la respuesta no sirvió ({error}); no se guardó.")
            continue
        aula_resumen.guardar(aula_resumen.armar(l, crudos, respuesta, uso=uso, costo=costo),
                             resumenes)
        print(f"\n  {l.id}: listo · {len(crudos)} contextos · "
              f"{_dolares(costo) if costo is not None else 'sin precio confirmado'}")
        print(f"    Resumen: {respuesta['resumen']}")
        print(f"    Temas: {', '.join(respuesta['temas']) or '(ninguno)'}")
        for aviso in respuesta.get("avisos", []):
            print(f"    Aviso: {aviso}")
    print(f"\nCosto real: {_dolares(gastado)}" + (" (y llamadas sin precio)" if sin_precio else "")
          + f" en {len(nuevas)} llamada(s).")
    print(f"Revisa {resumenes} (puedes corregir a mano un tema o un contexto). "
          "Después: `trocear --muestra 2` y `subir --confirmar`.")
    if fallas:
        print(f"Fallaron: {', '.join(fallas)}. Vuelve a correr `resumir`: solo repite esas.")
        return 1
    return 0


# ------------------------------------------------------------------ Pinecone

def subir(lecciones: list, motor, *, base: Path = TRANSCRIPTS,
          resumenes: Path | None = RESUMENES) -> dict:
    """Por lección: sube lo nuevo y luego borra lo que sobró. En ese orden, para que
    un borrado (asíncrono en Pinecone) nunca alcance a un trozo recién subido."""
    trozos, _ = trozos_de(lecciones, base, resumenes)
    por_leccion: dict[str, list] = {}
    for t in trozos:
        por_leccion.setdefault(t.leccion_id, []).append(t)
    resumen = {"subidos": 0, "borrados": 0}
    for lid, ts in por_leccion.items():
        registros = [t.registro() for t in ts]
        assert all(set(r) <= aula_trozos.CAMPOS_REGISTRO for r in registros)
        resumen["subidos"] += motor.subir(registros)
        nuevas = {r["_id"] for r in registros}
        sobrantes = [i for i in motor.listar_ids(aula_trozos.prefijo(lid)) if i not in nuevas]
        if sobrantes:
            motor.borrar(sobrantes)
            resumen["borrados"] += len(sobrantes)
        print(f"  {lid}: {len(registros)} trozos" + (f", {len(sobrantes)} viejos borrados"
                                                     if sobrantes else ""))
    return resumen


def cmd_subir(lecciones: list, *, confirmar: bool, motor=None, base: Path = TRANSCRIPTS,
              resumenes: Path = RESUMENES) -> int:
    trozos, sin_transcript, estado = _trocear(lecciones, base, resumenes)
    caracteres = sum(len(t.texto) for t in trozos)
    n_resumen = sum(1 for t in trozos if t.tipo == "resumen")
    n_contexto = sum(1 for t in trozos if aula_trozos.contexto_de(t))
    print(f"{len(trozos) - n_resumen} trozos ({n_contexto} con contexto) y {n_resumen} resumen(es) "
          f"de {len({t.leccion_id for t in trozos})} lecciones ({caracteres:,} caracteres) al "
          f"índice `{_indice()}`, namespace `clases`.")
    if sin_transcript:
        print(f"Sin transcript, no suben: {', '.join(sin_transcript)}")
    _avisar_desactualizados(estado)
    print("Costo de Pinecone: sin precio confirmado (no está en tools/pricing.json). "
          "Verifica tu crédito y los límites del plan en el dashboard de Pinecone.")
    if not confirmar:
        print("Ensayo: no se subió nada. Agrega --confirmar para subir.")
        return 0
    motor = motor or buscador.obtener("pinecone")
    r = subir(lecciones, motor, base=base, resumenes=resumenes)
    print(f"Listo: {r['subidos']} subidos, {r['borrados']} borrados. Pinecone aplica las "
          "escrituras en segundo plano: pueden tardar unos segundos en salir en `buscar`.")
    return 0


def _indice() -> str:
    from pipeline import buscador_pinecone
    return buscador_pinecone.indice_del_entorno()


# ------------------------------------------------------------------ Loom

LOOM = AULA / "loom.json"
LISTA_LOOM = AULA / "loom-lista.txt"
VELOCIDAD_PRUEBA_MBIT = 7        # la primera subida real (8-dic, 412 MB desde OneDrive) fue a 7 Mbit/s


REGISTROS = TRABAJO / "registros"
CON_REGISTRO = ("transcribir", "resumir", "subir", "subir-loom")   # las corridas largas que cuestan


class _Copia:
    """Lo que se imprime va a la pantalla y a un archivo, renglón por renglón: el dueño ve la
    ventana en vivo y otra sesión (u otra ventana) sigue el avance leyendo el archivo."""

    def __init__(self, pantalla, archivo):
        self.pantalla, self.archivo = pantalla, archivo

    def write(self, texto):
        self.pantalla.write(texto)
        self.pantalla.flush()
        self.archivo.write(texto)
        self.archivo.flush()
        return len(texto)

    def flush(self):
        self.pantalla.flush()
        self.archivo.flush()

    def __getattr__(self, nombre):
        return getattr(self.pantalla, nombre)


def registrar(accion: str, carpeta: Path = REGISTROS) -> Path:
    """Copia la salida (y los errores) de esta corrida a work/aula/registros/<acción>-<fecha>.log.
    Al salir, por la razón que sea, escribe «== Fin de la corrida ==» para que quien lo lea
    sepa que ya terminó."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{accion}-{datetime.now():%Y%m%d-%H%M%S}.log"
    archivo = open(ruta, "a", encoding="utf-8")
    sys.stdout = _Copia(sys.stdout, archivo)
    sys.stderr = _Copia(sys.stderr, archivo)
    print(f"Registro de esta corrida: {_mostrar(ruta)} (empezó {datetime.now():%Y-%m-%d %H:%M})")
    atexit.register(lambda: print(f"== Fin de la corrida ({datetime.now():%Y-%m-%d %H:%M}) =="))
    return ruta


def _mostrar(ruta: Path) -> str:
    return ruta.relative_to(RAIZ).as_posix() if ruta.is_relative_to(RAIZ) else str(ruta)


def _corto(pieza) -> str:
    return pieza.leccion_id or Path(pieza.archivo).name


def cmd_crear_lista_loom(videos: Path, destino: Path = LISTA_LOOM, excluir=()) -> int:
    """Escribe la lista con TODOS los videos de la carpeta para que el dueño borre los que
    no quiere. Los de las carpetas de `excluir` van comentados. Nunca encima de una que ya
    existe (puede traer sus cambios), y no se escribe si una carpeta de `excluir` no existe:
    un nombre mal escrito dejaría dentro lo que se quería fuera."""
    if destino.exists():
        raise SystemExit(f"Ya existe {_mostrar(destino)}. Edítala, o bórrala si quieres una nueva.")
    archivos = [(p.relative_to(videos).as_posix(), p.stat().st_size) for p in listar_videos(videos)]
    fuera: dict[str, int] = {e: 0 for e in excluir}
    for rel, tam in archivos:
        cual = aula_loom.carpeta_excluida(rel, excluir)
        if cual and tam:
            fuera[cual] += 1
    no_estan = [e for e, n in fuera.items() if n == 0]
    if no_estan:
        carpetas = sorted({r.split("/", 1)[0] for r, _ in archivos if "/" in r})
        print("No escribí la lista: no encontré videos en " + ", ".join(f"«{e}»" for e in no_estan)
              + ".\nRevisa el nombre. Las carpetas que hay son:")
        for c in carpetas:
            print(f"  {c}")
        return 2
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(aula_loom.texto_lista_inicial(archivos, excluir), encoding="utf-8")
    vacios = sum(1 for _, t in archivos if t == 0)
    quedan = len(archivos) - vacios - sum(fuera.values())
    print(f"Lista en {_mostrar(destino)}: {quedan} videos van; "
          f"{sum(fuera.values())} quedan fuera por carpeta y {vacios} vacíos (comentados con #).")
    for e, n in fuera.items():
        print(f"  fuera: {e} ({n} videos)")
    print("Ábrela para revisar o quitar más, guárdala y sigue con `catalogo-borrador --lista` "
          "(RAG) y `subir-loom --lista` (Loom).")
    return 0


def piezas_de_lista(ruta: Path, videos: Path, lecciones: list) -> tuple[list, list[str]]:
    """(piezas, errores) de la lista del dueño. Un error en cualquier línea frena la subida."""
    if not ruta.exists():
        raise SystemExit(f"No existe la lista {_mostrar(ruta)}. Créala con "
                         "`subir-loom --crear-lista` o escríbela tú, un video por línea.")
    disponibles = [p.relative_to(videos).as_posix() for p in listar_videos(videos)]
    rutas, errores = aula_loom.leer_lista(aula_loom.leer_texto(ruta), disponibles, videos)
    return [aula_loom.pieza_de_archivo(r, lecciones) for r in rutas], errores


def _situacion_loom(pieza, registro: dict | None, visibilidad: str) -> str:
    if not registro or not registro.get("ari"):
        return "por subir"
    if registro.get("visibilidad") != visibilidad or registro.get("titulo") != pieza.titulo:
        return "falta terminar"
    return "en Loom"


def _subir_una_a_loom(pieza, ruta: Path, *, estado: dict, ruta_estado: Path, loom,
                      visibilidad: str, leer_ficha, transferir, sin_carpeta: set) -> bool:
    """Sube, publica, fija la visibilidad y pone el título, guardando tras cada paso."""
    def guardar():
        aula_loom.guardar_estado(estado, ruta_estado)

    nombre = _corto(pieza)
    reg = estado["videos"].get(pieza.archivo) or {}
    if not reg.get("ari"):
        ficha = leer_ficha(ruta)
        malos = aula_loom.problemas(ficha)
        if malos:
            print(f"  {nombre}: no se sube: {'; '.join(malos)}")
            return False
        print(f"  {nombre}: subiendo {ficha.bytes / 1024 ** 2:,.0f} MB como {ficha.tipo}…")
        receta = loom.receta(f"{pieza.nombre}{ficha.extension}", ficha.tipo, ficha.bytes)
        segundos = transferir(ruta, receta, avisar=lambda p: print(f"    {p:.0%}"))
        print(f"    100% en {segundos:.0f} s "
              f"({ficha.bytes * 8 / max(segundos, 0.001) / 1e6:.0f} Mbit/s)")
        carpeta = estado["carpetas"].get(pieza.curso) if pieza.curso else None
        if pieza.curso and not carpeta and pieza.curso not in sin_carpeta:
            try:
                carpeta = loom.crear_carpeta(
                    pieza.curso, (receta.get("completionPayload") or {}).get("workspaceArn"))
                estado["carpetas"][pieza.curso] = carpeta
                guardar()
                print(f"    carpeta «{pieza.curso}» creada (privada)")
            except aula_loom.SinAcceso:
                raise
            except aula_loom.ErrorLoom as e:
                sin_carpeta.add(pieza.curso)
                print(f"    No se pudo crear la carpeta «{pieza.curso}» ({e}). "
                      "Los videos de ese curso quedan sueltos en tu biblioteca.")
        publicado = loom.publicar(receta, carpeta)
        reg = {"ari": publicado["ari"], "url": publicado["url"], "carpeta": carpeta,
               "leccion": pieza.leccion_id, "bytes": ficha.bytes, "tipo": ficha.tipo,
               "subido": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        estado["videos"][pieza.archivo] = reg
        guardar()
        print(f"    publicado: {publicado['url']}")
    if reg.get("visibilidad") != visibilidad:
        loom.visibilidad(reg["ari"], visibilidad)
        reg["visibilidad"] = visibilidad
        guardar()
    if reg.get("titulo") != pieza.titulo:
        loom.titular(reg["ari"], pieza.titulo)
        reg["titulo"] = pieza.titulo
        guardar()
    print(f"  {nombre}: listo, {visibilidad} — {reg['url']}")
    return True


def cmd_subir_loom(piezas: list, *, videos: Path, confirmar: bool, visibilidad: str = "OWNER",
                   errores_lista: list[str] | None = None, loom=None, ruta_estado: Path = LOOM,
                   leer_ficha=None, transferir=None) -> int:
    """Ensayo sin --confirmar: solo nombres y tamaños, sin abrir los videos (con OneDrive
    «a petición», abrirlos los descargaría). Con --confirmar sube lo que falte."""
    estado = aula_loom.cargar_estado(ruta_estado)
    if errores_lista:
        print(f"La lista tiene {len(errores_lista)} línea(s) que no se pudieron usar:")
        for e in errores_lista:
            print(f"  {e}")
        print("Corrígelas (el comando `videos` muestra los nombres exactos) y vuelve a correr."
              + (" No se subió nada." if confirmar else ""))
        if confirmar:
            return 2
    sitio = os.getenv("LOOM_SITIO", "").strip() or "(falta LOOM_SITIO en el .env)"
    print(f"{len(piezas)} video(s) → Loom en {sitio}. Visibilidad final: {visibilidad}"
          + (" (solo tú)" if visibilidad == "OWNER" else ""))
    trabajo, bytes_por_subir, por_subir = [], 0, {}
    for pz in piezas:
        ruta = ruta_video(videos, pz.archivo)
        situacion = _situacion_loom(pz, estado["videos"].get(pz.archivo), visibilidad)
        tam = ruta.stat().st_size if ruta.exists() else None
        if situacion == "por subir":
            if tam is None:
                situacion = "falta el archivo"
            elif tam == 0:
                situacion = "vacío (0 bytes)"
            elif tam > aula_loom.MAX_BYTES:
                situacion = "pasa de 4 GB"
            else:
                bytes_por_subir += tam
                por_subir[pz.archivo] = tam
        if situacion in ("por subir", "falta terminar"):
            trabajo.append(pz)
        megas = f"{tam / 1024 ** 2:>8,.0f} MB" if tam is not None else " " * 11
        print(f"  {megas}  {situacion:<16} {pz.archivo}  →  «{pz.titulo}»")
    subir_n = sum(1 for pz in trabajo if not (estado["videos"].get(pz.archivo) or {}).get("ari"))
    minutos = bytes_por_subir * 8 / (VELOCIDAD_PRUEBA_MBIT * 1e6) / 60
    print(f"Por subir: {subir_n} video(s), {bytes_por_subir / 1000 ** 3:.2f} GB "
          f"(~{f'{minutos / 60:.0f} h' if minutos >= 120 else f'{max(minutos, 1):.0f} min'} a "
          f"{VELOCIDAD_PRUEBA_MBIT} Mbit/s, la velocidad de la primera subida; depende de tu "
          f"internet, y se puede cortar y retomar). Por terminar: {len(trabajo) - subir_n}.")
    print("Costo: subir no se cobra aparte (va en tu plan de Loom). La primera subida no gastó "
          "créditos de Rovo; verifica tu crédito en el panel de Atlassian (admin.atlassian.com/meters).")
    if not confirmar:
        print("Ensayo: no se subió nada ni se abrió ningún video. Agrega --confirmar para subir.")
        return 0
    if not trabajo:
        print("Nada que hacer.")
        return 0
    loom = loom or aula_loom.desde_entorno()
    loom.mcp.iniciar()                   # si el token está mal, que truene antes de subir nada
    leer_ficha = leer_ficha or aula_loom.leer_ficha
    transferir = transferir or aula_loom.transferir
    hechas, fallas, sin_carpeta, subidos = 0, [], set(), 0
    for k, pz in enumerate(trabajo, 1):
        print(f"[{k}/{len(trabajo)}] {pz.archivo}")
        try:
            ok = _subir_una_a_loom(pz, ruta_video(videos, pz.archivo), estado=estado,
                                   ruta_estado=ruta_estado, loom=loom, visibilidad=visibilidad,
                                   leer_ficha=leer_ficha, transferir=transferir,
                                   sin_carpeta=sin_carpeta)
        except aula_loom.SinAcceso:
            raise
        except aula_loom.ErrorLoom as e:
            print(f"  {_corto(pz)}: se detuvo: {e}")
            ok = False
        if ok:
            hechas += 1
            subidos += por_subir.get(pz.archivo, 0)
        else:
            fallas.append(_corto(pz))
        print(f"  Avance: {k} de {len(trabajo)} videos · {subidos / 1000 ** 3:.1f} de "
              f"{bytes_por_subir / 1000 ** 3:.1f} GB ({subidos / max(bytes_por_subir, 1):.0%})"
              + (f" · sin terminar: {len(fallas)}" if fallas else ""))
    print(f"Listo: {hechas} en Loom" + (f"; sin terminar: {', '.join(fallas)} (volver a correr "
                                        "sigue donde se quedó)" if fallas else "")
          + f". Las ligas quedan en {_mostrar(ruta_estado)}.")
    if hechas:
        print("Revisa en Loom que el título no lo haya cambiado Loom AI al procesar el video.")
    return 1 if fallas else 0


# Una «lección» que el catálogo nunca puede tener (el validador no acepta «_»): sus
# registros jamás salen en una búsqueda real, aunque la prueba se cortara a la mitad.
LECCION_PRUEBA = "_prueba"
REGISTROS_PRUEBA = [
    {"_id": f"{LECCION_PRUEBA}#t#0", "leccion_id": LECCION_PRUEBA, "tipo": "texto",
     "version_corpus": 0,
     "texto": "Curso: Prueba · Lección 1: Contexto\nPara darle contexto a Claude, crea un "
              "Project y sube ahí tus archivos e instrucciones."},
    {"_id": f"{LECCION_PRUEBA}#t#1", "leccion_id": LECCION_PRUEBA, "tipo": "texto",
     "version_corpus": 0,
     "texto": "Curso: Prueba · Lección 2: Repostería\nEl pastel de chocolate lleva harina, "
              "huevo, azúcar y cacao; se hornea 40 minutos."},
]


def cmd_probar(*, confirmar: bool, motor=None, dormir=time.sleep, espera_max_s: int = 90) -> int:
    """Prueba de punta a punta con la clave de tu .env: índice, subir, buscar con
    rerank y borrar. Deja el índice creado y ningún registro de prueba."""
    print("Prueba de Pinecone: crea el índice si no existe, sube 2 registros de prueba, "
          "busca y los borra.")
    if not confirmar:
        print("Ensayo: agrega --confirmar para correrla con tu PINECONE_API_KEY.")
        return 0
    motor = motor or buscador.obtener("pinecone")
    ids = [r["_id"] for r in REGISTROS_PRUEBA]
    try:
        print("1/4 Índice…")
        motor.crear_indice()
        print("    OK")
        print("2/4 Subiendo 2 registros…")
        motor.subir(REGISTROS_PRUEBA)
        print("    OK")
        print("3/4 Buscando «¿cómo le doy contexto a Claude?» (lo recién subido puede tardar)…")
        hallazgos, esperado = [], 0
        while True:
            hallazgos = motor.buscar("¿cómo le doy contexto a Claude?",
                                     lecciones=[LECCION_PRUEBA], k=5, rerank=2)
            if len(hallazgos) == len(REGISTROS_PRUEBA) or esperado >= espera_max_s:
                break
            dormir(5)
            esperado += 5
        for h in hallazgos:
            print(f"    [{h.puntaje:.3f}] {h.clave}")
        if not hallazgos:
            print(f"    FALLÓ: la búsqueda no devolvió nada tras {espera_max_s} s.")
            return 1
        if hallazgos[0].clave != ids[0]:
            print("    RARO: el mejor resultado no fue el de Claude; revisa el modelo del índice.")
            return 1
        print("    OK: el de Claude quedó primero")
        uso = getattr(motor, "uso", None)
        if uso:
            print(f"    Uso: {uso} (sin precio confirmado)")
    finally:
        print("4/4 Borrando los registros de prueba…")
        motor.borrar(ids)
        print("    OK")
    print("Pinecone funciona con tu clave.")
    return 0


def cmd_crear_indice(*, confirmar: bool, motor=None) -> int:
    from pipeline import buscador_pinecone as bp
    # El nombre es el que va a usar el motor (PINECONE_INDICE o el de prod): antes decía siempre
    # el de prod aunque se estuviera creando `aula-dev`.
    print(f"Índice `{_indice()}`: AWS us-east-1, embedding integrado `{bp.MODELO_EMBED}` en el "
          f"campo `{bp.CAMPO}`. El modelo no se puede cambiar después.")
    if not confirmar:
        print("Ensayo: agrega --confirmar para crearlo en el proyecto de tu PINECONE_API_KEY.")
        return 0
    motor = motor or buscador.obtener("pinecone")
    info = motor.crear_indice()
    print(f"Listo. Descripción que devolvió Pinecone (revisa el modelo y sus parámetros):\n{info}")
    return 0


def _para_mostrar(h, hallazgos: list):
    """Si la lección entró por su resumen, el minuto y el fragmento salen del mejor
    trozo de esa lección que también salió: el resumen no es prueba de nada."""
    if not h.es_resumen:
        return h
    return next((x for x in hallazgos if x.leccion_id == h.leccion_id and not x.es_resumen), h)


def _fragmento(h) -> str:
    if h.es_resumen:
        return "(entró por el resumen de la lección; ningún minuto salió entre los mejores)"
    cuerpo = h.cuerpo
    return "«" + (cuerpo[:140].rsplit(" ", 1)[0] if len(cuerpo) > 140 else cuerpo) + "…»"


def _tramo(t) -> str:
    if t.inicio_s is None:
        return "en el texto de la lección"
    if t.fin_s is None or t.fin_s - t.inicio_s < 1:
        return f"desde el {aula_catalogo.minuto(t.inicio_s)}"
    return f"{aula_catalogo.minuto(t.inicio_s)}–{aula_catalogo.minuto(t.fin_s)}"


def _imprimir_uso(motor) -> None:
    uso = getattr(motor, "uso", None)
    if uso:
        print(f"\nUso de Pinecone: {uso} (sin precio confirmado)")


def cmd_buscar(lecciones: list, consulta: str, *, cursos: list[str] | None, k: int,
               rerank: int | None, motor=None, corte: float = buscador.CORTE,
               familias: list = ()) -> int:
    """Primero la respuesta directa (la de más puntaje); debajo, la ruta: las lecciones que
    pasaron el corte, en el orden en que se recorre el Aula, cada una con sus momentos."""
    ids = aula_catalogo.ids_buscables(lecciones, cursos)
    motor = motor or buscador.obtener("pinecone")
    hallazgos = buscador.buscar(consulta, lecciones=ids, k=k, rerank=rerank, motor=motor)
    catalogo = aula_catalogo.por_id(lecciones)
    # En Pinecone pero ya no en el catálogo: no se muestra.
    mejores = [h for h in buscador.mejor_por_leccion(hallazgos) if h.leccion_id in catalogo]
    if not mejores:
        print("Sin resultados.")
        _imprimir_uso(motor)
        return 0
    h = mejores[0]
    l, m = catalogo[h.leccion_id], _para_mostrar(h, hallazgos)
    desde = f" — desde el {aula_catalogo.minuto(m.inicio_s)}" if m.inicio_s is not None else ""
    via = " (por el resumen)" if h.es_resumen else ""
    linea = (f"[{h.puntaje:.3f}] {l.curso} · Lección {l.orden}: {l.titulo}{desde}{via}\n"
             f"   {l.url}\n   {_fragmento(m)}")
    sin_rerank = ("\n(Sin rerank el puntaje es de similitud: el corte está pensado para el rerank; "
                  "ajústalo con --corte.)" if rerank is None else "")
    if h.puntaje < corte:
        print(f"Ninguna lección pasó el corte de {corte:.2f}: no hay una clase que conteste "
              f"esto con seguridad.\nLo más parecido: {linea}{sin_rerank}")
        _imprimir_uso(motor)
        return 0
    print(f"Respuesta directa\n   {linea}")

    orden = aula_catalogo.orden_de_lecciones(lecciones, familias)
    ruta = buscador.ruta_por_curso(hallazgos, orden.llaves, libres=orden.libres, corte=corte)
    print(f"\nRuta en el curso: {len(ruta)} lección(es) con puntaje desde {corte:.2f}, "
          "en el orden del Aula")
    curso = None
    for p in ruta:
        lp = catalogo[p.leccion_id]
        if lp.curso != curso:
            curso = lp.curso
            familia = orden.familia_de.get(curso)
            print(f"  {familia} › {curso}" if familia else f"  {curso}")
        marca = "   ← la mejor" if p.leccion_id == h.leccion_id else ""
        via = " (por el resumen)" if p.por_resumen else ""
        print(f"  · Lección {lp.orden}: {lp.titulo}{via}{marca}\n      {lp.url}")
        if not p.tramos:
            print("      (entró por el resumen de la lección; ningún minuto salió entre los mejores)")
        for t in p.tramos:
            print(f"      {_tramo(t)} [{t.puntaje:.3f}] {_fragmento(t.mejor)}")
    if len({orden.libres[p.leccion_id] for p in ruta if p.leccion_id in orden.libres}) > 1:
        print("  (Entre familias no hay un orden fijo: va antes la que mejor contesta.)")
    antes = aula_catalogo.anterior(lecciones, h.leccion_id, orden.llaves)
    if antes is not None and antes.id not in {p.leccion_id for p in ruta}:
        print(f"\nAntes de la lección {l.orden} conviene ver: Lección {antes.orden} · {antes.titulo}"
              f"\n   {antes.url}")
    en_ruta = {catalogo[p.leccion_id].curso for p in ruta}
    sueltos = sorted(en_ruta & set(orden.sin_familia), key=aula_catalogo.alfabetico)
    if len(en_ruta) > 1 and sueltos:
        if not familias:
            ojo = ("el catálogo no dice en qué orden van los cursos: por ahora van por orden "
                   "alfabético.")
        elif len(sueltos) == 1:
            ojo = f"«{sueltos[0]}» no está en ninguna familia: va al final, por orden alfabético."
        else:
            nombres = ", ".join(f"«{c}»" for c in sueltos[:-1]) + f" y «{sueltos[-1]}»"
            ojo = f"{nombres} no están en ninguna familia: van al final, por orden alfabético."
        print(f"\nOjo: {ojo} El orden se pone en «familias» de catalogo.json "
              "(docs/AULA-RAG.md, decisión 8).")
    if sin_rerank:
        print(sin_rerank)
    _imprimir_uso(motor)
    return 0


# ------------------------------------------------------------------ evaluar

def _segundos(minuto: str) -> float:
    partes = [int(x) for x in minuto.split(":")]
    if not 2 <= len(partes) <= 3:
        raise ValueError(minuto)
    total = 0
    for x in partes:
        total = total * 60 + x
    return float(total)


def leer_preguntas(ruta: Path = PREGUNTAS) -> list[dict]:
    """{"preguntas": [{"pregunta", "leccion" (null = control), "minuto" opcional "m:ss",
    "ruta_esperada" opcional: los ids de lección en el orden en que deberían salir}]}"""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    preguntas = datos.get("preguntas") if isinstance(datos, dict) else None
    if not isinstance(preguntas, list) or not preguntas:
        raise SystemExit(f"{ruta.name}: falta la lista «preguntas»")
    for i, q in enumerate(preguntas):
        ok = (isinstance(q, dict) and isinstance(q.get("pregunta"), str) and q["pregunta"].strip()
              and (q.get("leccion") is None or isinstance(q.get("leccion"), str)))
        if ok and q.get("minuto") is not None:
            try:
                _segundos(str(q["minuto"]))
            except ValueError:
                ok = False
        esperada = q.get("ruta_esperada") if isinstance(q, dict) else None
        if ok and esperada is not None and not (
                isinstance(esperada, list) and all(isinstance(x, str) and x for x in esperada)):
            ok = False
        if not ok:
            raise SystemExit(f"{ruta.name}: la pregunta {i} necesita «pregunta», «leccion» "
                             "(id o null), y si los trae, «minuto» en forma m:ss y "
                             "«ruta_esperada» como lista de ids")
    return preguntas


TOLERANCIA_S = 60


def _ruta_texto(ids: list[str]) -> str:
    return " → ".join(ids) if ids else "vacía"


def cmd_evaluar(lecciones: list, *, preguntas: list[dict], k: int = 20, rerank: int | None = 8,
                motor=None, corte: float = buscador.CORTE, familias: list = ()) -> int:
    """Cada pregunta contra el índice: ¿salió primero la lección esperada, y cerca del minuto?
    Las de control (lección null) dicen qué tan alto puntúa algo que no está en las clases.
    Aparte (no cambia esas cuentas): la ruta que dejaría el corte, contra «ruta_esperada»."""
    ids = aula_catalogo.ids_buscables(lecciones)
    orden = aula_catalogo.orden_de_lecciones(lecciones, familias)
    motor = motor or buscador.obtener("pinecone")
    positivas = primero = entre3 = con_minuto = minuto_ok = 0
    con_ruta = ruta_ok = controles_vacios = 0
    puntajes_bien, controles = [], []
    for q in preguntas:
        hallazgos = buscador.buscar(q["pregunta"], lecciones=ids, k=k, rerank=rerank, motor=motor)
        mejores = buscador.mejor_por_leccion(hallazgos)
        ruta = [p.leccion_id for p in buscador.ruta_por_curso(
            hallazgos, orden.llaves, libres=orden.libres, corte=corte)]
        linea_ruta = f"\n         ruta: {_ruta_texto(ruta)}"
        if q.get("ruta_esperada") is not None:
            con_ruta += 1
            igual = ruta == q["ruta_esperada"]
            ruta_ok += igual
            linea_ruta += (" (igual a la esperada)" if igual else
                           f" · esperada: {_ruta_texto(q['ruta_esperada'])} (DISTINTA)")
        esperada = q.get("leccion")
        if esperada is None:
            arriba = mejores[0] if mejores else None
            controles.append(arriba.puntaje if arriba else 0.0)
            controles_vacios += not ruta
            print(f"CONTROL  {q['pregunta']}\n         mejor: "
                  + (f"[{arriba.puntaje:.3f}] {arriba.leccion_id}" if arriba else "nada")
                  + linea_ruta)
            continue
        positivas += 1
        lugar = next((i for i, h in enumerate(mejores, 1) if h.leccion_id == esperada), None)
        if lugar == 1:
            primero += 1
            puntajes_bien.append(mejores[0].puntaje)
        if lugar and lugar <= 3:
            entre3 += 1
        detalle = "no salió"
        if lugar:
            h = mejores[lugar - 1]
            m = _para_mostrar(h, hallazgos)
            detalle = f"lugar {lugar} [{h.puntaje:.3f}]"
            if m.inicio_s is not None:
                detalle += f" desde el {aula_catalogo.minuto(m.inicio_s)}"
            if h.es_resumen:
                detalle += " (por el resumen)"
        if q.get("minuto"):
            con_minuto += 1
            if lugar:
                m = _para_mostrar(mejores[lugar - 1], hallazgos)
                s = _segundos(str(q["minuto"]))
                if (m.inicio_s is not None
                        and m.inicio_s - TOLERANCIA_S <= s <= m.fin_s + TOLERANCIA_S):
                    minuto_ok += 1
        marca = "BIEN" if lugar == 1 else ("CASI" if lugar and lugar <= 3 else "FALLA")
        if lugar != 1 and mejores:
            ganador = _para_mostrar(mejores[0], hallazgos)
            desde = (f" desde el {aula_catalogo.minuto(ganador.inicio_s)}"
                     if ganador.inicio_s is not None else "")
            detalle += (f"; primero salió {mejores[0].leccion_id}{desde} [{mejores[0].puntaje:.3f}]"
                        f"\n         {_fragmento(ganador)}")
        espera = f" ~{q['minuto']}" if q.get("minuto") else ""
        print(f"{marca:<8} {q['pregunta']}\n         esperada {esperada}{espera}: {detalle}"
              + linea_ruta)
    print(f"\nPrimer lugar: {primero}/{positivas} · entre los 3 primeros: {entre3}/{positivas} · "
          f"minuto a ±{TOLERANCIA_S // 60} min: {minuto_ok}/{con_minuto}")
    if controles:
        print(f"Controles sin ruta (nada pasó el corte de {corte:.2f}): "
              f"{controles_vacios}/{len(controles)}")
    if con_ruta:
        print(f"Ruta igual a la esperada: {ruta_ok}/{con_ruta}")
    if controles and puntajes_bien:
        print(f"Puntajes: el acierto más bajo {min(puntajes_bien):.3f} · el control más alto "
              f"{max(controles):.3f}. Entre esos dos va el umbral de «no hay clase sobre eso».")
    uso = getattr(motor, "uso", None)
    if uso:
        print(f"Uso de Pinecone: {uso} (sin precio confirmado)")
    return 0


# ------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalogo", type=Path, default=aula_catalogo.RUTA)
    sub = ap.add_subparsers(dest="accion", required=True)
    vs = sub.add_parser("videos", help="lista los videos de la carpeta (no pide catálogo)")
    vs.add_argument("--videos")
    cb = sub.add_parser("catalogo-borrador",
                        help="propone el catálogo desde los nombres de los videos (no lo pisa)")
    cb.add_argument("--videos")
    cb.add_argument("--salida", type=Path, default=BORRADOR)
    cb.add_argument("--reemplazar", action="store_true", help="vuelve a generar el borrador")
    cb.add_argument("--lista", nargs="?", const=AULA / "loom-lista.txt", type=Path,
                    metavar="ARCHIVO", help="solo los videos de tu lista (la de subir-loom)")
    v = sub.add_parser("validar")
    v.add_argument("--videos")
    t = sub.add_parser("transcribir")
    t.add_argument("--videos")
    t.add_argument("--solo")
    t.add_argument("--sin-terminos", action="store_true")
    t.add_argument("--confirmar", action="store_true", help="transcribe; sin esto, ensayo")
    tr = sub.add_parser("trocear")
    tr.add_argument("--solo")
    tr.add_argument("--muestra", type=int, default=1, help="trozos de muestra por lección")
    rs = sub.add_parser("resumir", help="resumen y contexto por lección con OpenAI (cuesta)")
    rs.add_argument("--solo")
    rs.add_argument("--rehacer", action="store_true", help="repite aunque ya haya resumen")
    rs.add_argument("--confirmar", action="store_true", help="resume; sin esto, ensayo")
    pp = sub.add_parser("probar-pinecone", help="prueba de punta a punta con tu clave")
    pp.add_argument("--confirmar", action="store_true")
    ci = sub.add_parser("crear-indice")
    ci.add_argument("--confirmar", action="store_true")
    s = sub.add_parser("subir")
    s.add_argument("--solo")
    s.add_argument("--confirmar", action="store_true", help="sube; sin esto, ensayo")
    b = sub.add_parser("buscar")
    b.add_argument("consulta")
    b.add_argument("--curso", action="append", help="limita a ese curso (se puede repetir)")
    b.add_argument("--k", type=int, default=20)
    b.add_argument("--rerank", type=int, default=8, help="0 = sin rerank")
    b.add_argument("--corte", type=float, default=buscador.CORTE,
                   help=f"puntaje mínimo para entrar a la ruta (omisión {buscador.CORTE})")
    ev = sub.add_parser("evaluar", help="corre las preguntas de prueba y dice cuáles acertó")
    ev.add_argument("--preguntas", type=Path, default=PREGUNTAS)
    ev.add_argument("--k", type=int, default=20)
    ev.add_argument("--rerank", type=int, default=8, help="0 = sin rerank")
    ev.add_argument("--corte", type=float, default=buscador.CORTE,
                    help=f"puntaje mínimo para entrar a la ruta (omisión {buscador.CORTE})")
    lm = sub.add_parser("subir-loom", help="sube los videos a Loom por el MCP de Atlassian")
    lm.add_argument("--videos")
    cual = lm.add_mutually_exclusive_group()
    cual.add_argument("--solo", help="lecciones del catálogo (ids separados por coma)")
    cual.add_argument("--lista", nargs="?", const=LISTA_LOOM, type=Path, metavar="ARCHIVO",
                      help="sube los videos de tu lista, uno por línea "
                           f"(sin ARCHIVO: {LISTA_LOOM.relative_to(RAIZ).as_posix()})")
    cual.add_argument("--crear-lista", nargs="?", const=LISTA_LOOM, type=Path, metavar="ARCHIVO",
                      help="escribe la lista con todos los videos para que borres los que no van")
    lm.add_argument("--excluir", nargs="+", metavar="CARPETA", default=[],
                    help="con --crear-lista: carpetas que no van (entre comillas si llevan espacios)")
    lm.add_argument("--visibilidad", choices=["owner", "workspace", "public"], default="owner",
                    help="owner = solo tú (omisión); workspace = tu equipo de Loom; "
                         "public = cualquiera con la liga")
    lm.add_argument("--confirmar", action="store_true", help="sube; sin esto, ensayo")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
    load_dotenv(RAIZ / ".env.local", override=True)     # igual que pipeline/config.py
    if args.accion in CON_REGISTRO and getattr(args, "confirmar", False):
        registrar(args.accion)

    if args.accion == "crear-indice":
        return cmd_crear_indice(confirmar=args.confirmar)
    if args.accion == "probar-pinecone":
        try:
            return cmd_probar(confirmar=args.confirmar)
        except buscador.NoDisponible as e:
            print(f"No se pudo: {e}. Revisa que PINECONE_API_KEY esté en el .env de la raíz del repo.")
            return 1
    if args.accion == "videos":
        try:
            lecciones = aula_catalogo.cargar(args.catalogo)
        except aula_catalogo.CatalogoInvalido:
            lecciones = []
        return cmd_videos(carpeta_videos(args.videos), lecciones)
    if args.accion == "catalogo-borrador":
        return cmd_catalogo_borrador(carpeta_videos(args.videos), catalogo=args.catalogo,
                                     destino=args.salida, reemplazar=args.reemplazar,
                                     lista=args.lista)
    try:
        lecciones, familias = aula_catalogo.cargar_con_familias(args.catalogo)
    except aula_catalogo.CatalogoInvalido as e:
        print(e)
        return 2
    if args.accion == "validar":
        return cmd_validar(lecciones, carpeta_videos(args.videos) if (args.videos or
                                                                      os.getenv("AULA_VIDEOS_DIR")) else None)
    if args.accion == "transcribir":
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise SystemExit("Falta ffmpeg/ffprobe en el PATH.")
        try:
            return cmd_transcribir(seleccionar(lecciones, args.solo),
                                   videos=carpeta_videos(args.videos),
                                   terminos=[] if args.sin_terminos else leer_terminos(),
                                   confirmar=args.confirmar)
        except transcripcion.ErrorTranscripcion as e:
            print(f"Se detuvo: {e}")
            pendientes = leer_pendientes()
            if pendientes:
                print(f"Ya se mandaron {', '.join(pendientes)}: quedaron anotadas en "
                      f"{PENDIENTES.name} y volver a correr `transcribir` las retoma sin pagar otra vez.")
            else:
                print("No se mandó nada a AssemblyAI: no se cobró nada.")
            return 1
    if args.accion == "subir-loom":
        if args.excluir and not args.crear_lista:
            raise SystemExit("--excluir va con --crear-lista. Si ya tienes la lista, pon # a "
                             "esos videos, o bórrala y créala de nuevo con --excluir.")
        if args.confirmar and not shutil.which("ffprobe"):
            raise SystemExit("Falta ffprobe en el PATH.")
        videos = carpeta_videos(args.videos)
        if args.crear_lista:
            return cmd_crear_lista_loom(videos, args.crear_lista, excluir=args.excluir)
        if args.lista:
            piezas, errores = piezas_de_lista(args.lista, videos, lecciones)
        else:
            piezas = [aula_loom.pieza_de_leccion(l) for l in seleccionar(lecciones, args.solo)
                      if l.archivo]
            errores = []
        try:
            return cmd_subir_loom(piezas, videos=videos, confirmar=args.confirmar,
                                  visibilidad=args.visibilidad.upper(), errores_lista=errores)
        except aula_loom.ErrorLoom as e:
            print(f"Se detuvo: {e}")
            if LOOM.exists():
                print(f"Lo que ya se subió quedó anotado en {_mostrar(LOOM)}: volver a correr "
                      "sigue donde se quedó.")
            return 1
    try:
        if args.accion == "trocear":
            return cmd_trocear(seleccionar(lecciones, args.solo), muestra=args.muestra)
        if args.accion == "resumir":
            try:
                return cmd_resumir(seleccionar(lecciones, args.solo), confirmar=args.confirmar,
                                   rehacer=args.rehacer)
            except aula_resumen.ErrorResumen as e:
                print(f"Se detuvo: {e}")
                return 1
        if args.accion == "subir":
            return cmd_subir(seleccionar(lecciones, args.solo), confirmar=args.confirmar)
        if args.accion == "evaluar":
            return cmd_evaluar(lecciones, preguntas=leer_preguntas(args.preguntas), k=args.k,
                               rerank=args.rerank or None, corte=args.corte,
                               familias=familias)
        return cmd_buscar(lecciones, args.consulta, cursos=args.curso, k=args.k,
                          rerank=args.rerank or None, corte=args.corte, familias=familias)
    except aula_resumen.ResumenInvalido as e:
        print(f"{e}. Corrige el archivo o bórralo y vuelve a correr `resumir`.")
        return 2
    except buscador.NoDisponible as e:
        print(f"No se pudo: {e}. Revisa que PINECONE_API_KEY esté en el .env de la raíz del repo.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
