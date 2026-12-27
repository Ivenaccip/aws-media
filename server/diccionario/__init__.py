"""El «Diccionario de la IA» en páginas: la lista por secciones (/glosario/palabras) y
una página por palabra (/glosario/<id>). Pedido del dueño, 27-dic-2026.

Los datos cortos (nombre, grupo, significado, ejemplo) salen de static/glosario-datos.js,
el mismo archivo que usa el mapa. La explicación larga de cada palabra vive en
palabras/<id>.md, para corregir una sin tocar las demás:

  ## Título          una sección
  - renglón          una lista
  [[id|texto]]       enlace a otra palabra, puesto a mano

Lo demás es texto tal cual. Las palabras del diccionario se enlazan SOLAS (`FORMAS`), la
primera vez que salen en cada sección. A mano van únicamente las que también se usan con
otro sentido, como «persona», «método» o «atención».
"""
import html
import json
import math
import re
from functools import lru_cache
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = AQUI.parent.parent / "static" / "glosario-datos.js"
SITIO = "https://irremplazables.xyz"
SKOOL = "https://www.skool.com/irremplazables"

# Cómo se reconoce cada palabra dentro de un texto. Con mayúscula se busca tal cual
# («Veo» es la herramienta y «veo» no); en minúsculas vale también al empezar una frase.
FORMAS = {
    "inteligencia-artificial": ("inteligencia artificial", "IA"),
    "ia-generativa": ("IA generativa",),
    "modelo": ("modelos?",),
    "llm": ("LLM",),
    "token": ("tokens?",),
    "arquitectura": ("arquitecturas?",),
    "atencion": (),
    "prompt": ("prompts?", "prompting"),
    "contexto": ("contexto",),
    "ventana-de-contexto": ("ventanas? de contexto",),
    "compactar": ("compactar", "compacta"),
    "comprimir": (),
    "persona": (),
    "agente-de-ia": ("agentes? de IA", "agentes?"),
    "flujo-agentico": ("flujos? agénticos?",),
    "skill": ("skills?",),
    "artefacto": ("artefactos?",),
    "conector": ("conector", "conectores"),
    "mcp": ("MCP",),
    "plugin": ("plugins?",),
    "vibe-coding": ("vibe coding",),
    "veo": ("Veo",),
    "higgsfield": ("Higgsfield",),
    "semilla": ("semillas?",),
    "renderizado": ("renderizado", "renderizar"),
    "sistema-de-diseno": ("sistemas? de diseño",),
    "automatizacion": ("automatización", "automatizaciones", "automatizar"),
    "flujo": ("flujos?",),
    "nodo": ("nodos?", "subnodos?"),
    "n8n": ("n8n",),
    "bot": ("bots?", "chatbots?"),
    "whatsapp-business": ("WhatsApp Business",),
    "evolution-api": ("Evolution API",),
    "meta-business": ("Meta Business Suite", "Meta Business"),
    "plantilla": ("plantillas?",),
    "instancia": ("instancias?",),
    "api": ("API",),
    "peticion": ("petición", "peticiones"),
    "endpoint": ("endpoints?",),
    "metodo": (),
    "json": ("JSON",),
    "variable": ("variables?",),
    "parametro": ("parámetros?",),
    "scraping": ("scraping",),
    "csv": ("CSV",),
    "texto-plano": ("texto plano",),
    "markdown": ("Markdown",),
    "zip": ("ZIP",),
    "html": ("HTML",),
    "latex": ("LaTeX",),
    "script": ("scripts?",),
    "url": ("URL",),
    "error-404": ("error 404", "404"),
    "nube": ("nube",),
    "servidor": ("servidor", "servidores"),
    "digitalocean": ("DigitalOcean",),
    "docker": ("Docker",),
    "ip-publica": ("IP pública",),
    "terminal": ("terminal",),
    "comando": ("comandos?",),
    "base-de-datos": ("bases? de datos",),
    "desplegar": ("desplegar", "desplegarlo", "desplegarla"),
    "credencial": ("credencial", "credenciales"),
    "llave-ssh": ("llaves? SSH",),
    "encriptacion": ("encriptación", "encriptar", "encriptada"),
    "firewall": ("firewall",),
    "prompt-injection": ("prompt injection", "jailbreak"),
    "lead": ("leads?",),
    "crm": ("CRM",),
    "icp": ("ICP",),
    "funnel-de-ventas": ("funnel de ventas", "funnel"),
    "cta": ("CTA",),
    "seo": ("SEO",),
    "pasarela-de-pagos": ("pasarelas? de pagos?",),
    "dropshipping": ("dropshipping",),
    "cuello-de-botella": ("cuellos? de botella",),
}
# Donde la palabra sale con otro sentido: (página, palabra que ahí no se enlaza).
OTRO_SENTIDO = {("pasarela-de-pagos", "terminal"), ("zip", "comprimir")}


def _patron() -> tuple[re.Pattern, dict[str, str]]:
    grupos, piezas = {}, []
    todas = [(forma, id_) for id_, formas in FORMAS.items() for forma in formas]
    # la más larga primero: «ventana de contexto» antes que «contexto»
    for i, (forma, id_) in enumerate(sorted(todas, key=lambda x: -len(x[0]))):
        grupos[f"g{i}"] = id_
        if forma[0].islower():
            forma = f"[{forma[0]}{forma[0].upper()}]{forma[1:]}"
        piezas.append(f"(?P<g{i}>{forma})")
    # ni a media palabra ni dentro de una dirección como «api.mitienda.com/clientes»
    return re.compile(rf"(?<![\w./@\\-])(?:{'|'.join(piezas)})(?![\w/@-]|\.\w)"), grupos


_PATRON, _GRUPOS = _patron()
_A_MANO = re.compile(r"\[\[([a-z0-9-]+)\|([^\]]+)\]\]")


def e(texto: str) -> str:
    return html.escape(str(texto), quote=True)


@lru_cache(maxsize=1)
def datos() -> dict:
    texto = DATOS.read_text(encoding="utf-8")
    d = json.loads(texto.split("const GLOSARIO =", 1)[1].rstrip().rstrip(";"))
    d["por_id"] = {p["id"]: p for p in d["palabras"]}
    return d


def enlazar(texto: str, propia: str, ya: set[str] | None = None) -> str:
    """`texto` escapado y con cada palabra del diccionario enlazada. `ya` son las que esa
    sección ya enlazó: no se repiten."""
    por_id, salida = datos()["por_id"], []
    ya = set() if ya is None else ya

    def enlace(id_: str, visible: str) -> str:
        if id_ == propia or id_ in ya or (propia, id_) in OTRO_SENTIDO:
            return e(visible)
        ya.add(id_)
        return f'<a class="termino" href="/glosario/{por_id[id_]["id"]}">{e(visible)}</a>'

    def solas(trozo: str) -> None:
        fin = 0
        for m in _PATRON.finditer(trozo):
            salida.append(e(trozo[fin:m.start()]))
            salida.append(enlace(_GRUPOS[m.lastgroup], m.group(0)))
            fin = m.end()
        salida.append(e(trozo[fin:]))

    fin = 0
    for m in _A_MANO.finditer(texto):
        solas(texto[fin:m.start()])
        salida.append(enlace(m.group(1), m.group(2)))
        fin = m.end()
    solas(texto[fin:])
    return "".join(salida)


def explicacion(id_: str) -> str:
    """palabras/<id>.md como HTML."""
    salida, lista, ya = [], [], set()

    def cerrar_lista() -> None:
        if lista:
            salida.append("<ul>" + "".join(f"<li>{x}</li>" for x in lista) + "</ul>")
            lista.clear()

    for renglon in (AQUI / "palabras" / f"{id_}.md").read_text(encoding="utf-8").splitlines():
        if renglon.startswith("- "):
            lista.append(enlazar(renglon[2:], id_, ya))
            continue
        cerrar_lista()
        if renglon.startswith("## "):
            ya.clear()
            salida.append(f"<h2>{e(renglon[3:])}</h2>")
        elif renglon.strip():
            salida.append(f"<p>{enlazar(renglon, id_, ya)}</p>")
    cerrar_lista()
    return "\n".join(salida)


# ── lo que comparten las páginas ────────────────────────────────────────────

_FLECHA = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 16.5l9-9M9 7.5h7.5V15"/></svg>'
_LUPA = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM16 16l4.5 4.5"/></svg>'


def _documento(titulo: str, descripcion: str, ruta: str, cuerpo: str, *,
               guion: str = "") -> str:
    aqui = "page" if ruta == "/glosario/palabras" else "true"
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<meta name="description" content="{e(descripcion)}">
<meta name="theme-color" content="#eeede8">
<link rel="canonical" href="{SITIO}{ruta}">
<meta property="og:type" content="article">
<meta property="og:locale" content="es_MX">
<meta property="og:site_name" content="Irremplazables">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{e(descripcion)}">
<meta property="og:url" content="{SITIO}{ruta}">
<meta name="twitter:card" content="summary">
<link rel="icon" type="image/png" href="/glosario-logo.png">
<link rel="preload" href="/fuentes/jakarta-latin.v1.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/glosario.css">
<link rel="stylesheet" href="/glosario-paginas.css">
</head>
<body class="pagina">
<header class="barra">
  <a class="logo-fai" href="{SKOOL}" target="_blank" rel="noopener" aria-label="Irremplazables by FAI: ir a la comunidad en Skool"><img src="/glosario-irremplazables-negro.png" alt="" width="656" height="180"></a>
  <nav aria-label="Diccionario"><a href="/glosario/palabras" aria-current="{aqui}">Palabras</a><a href="/glosario">Mapa</a></nav>
</header>
{cuerpo}
<footer class="pie"><p>Diccionario de la IA</p><p><a href="/">Entrar a Irremplazables</a><a href="/privacidad">Aviso de privacidad</a><a href="/terminos">Términos</a></p></footer>
{guion}</body>
</html>
"""


# ── la lista ────────────────────────────────────────────────────────────────

def _mapita() -> str:
    """El mapa en chico para la portada: cada grupo junto, con sus líneas de verdad."""
    d, lugar = datos(), {}
    for f in range(len(d["familias"])):
        giro = f / len(d["familias"]) * math.tau - 1.9
        for i, p in enumerate(x for x in d["palabras"] if x["familia"] == f):
            r, a = 15 * math.sqrt(i), i * 2.4 + f
            lugar[p["id"]] = (260 + 170 * math.cos(giro) + r * math.cos(a) * 1.2,
                              200 + 125 * math.sin(giro) + r * math.sin(a))
    lineas = {tuple(sorted((p["id"], o))) for p in d["palabras"] for o in p["sigue"]}
    hilos = "".join("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*lugar[a], *lugar[b]) for a, b in sorted(lineas))
    bolas = "".join('<circle class="p{}" cx="{:.0f}" cy="{:.0f}" r="{:.1f}"/>'.format(
        p["familia"], *lugar[p["id"]], 3 + min(6, math.sqrt(p["veces"]) * .9)) for p in d["palabras"])
    return f'<svg viewBox="0 0 520 400" aria-hidden="true"><path d="{hilos}"/>{bolas}</svg>'


@lru_cache(maxsize=1)
def lista() -> str:
    d = datos()
    indice, secciones = [], []
    for f, nombre in enumerate(d["familias"]):
        suyas = [p for p in d["palabras"] if p["familia"] == f]
        indice.append(f'<li><a href="#g{f}"><i class="f{f}"></i><span>{e(nombre)}</span><small>{len(suyas)}</small></a></li>')
        tarjetas = "\n".join(
            f'<li data-id="{p["id"]}" data-tambien="{e(" ".join(p["tambien"]))}"><a href="/glosario/{p["id"]}">'
            f'<h3>{e(p["nombre"])}</h3>{_FLECHA}<p>{e(p["significado"])}</p></a></li>' for p in suyas)
        secciones.append(f'<section id="g{f}" class="grupo" data-grupo="{f}">\n<header><h2><i class="f{f}"></i>{e(nombre)}</h2>'
                         f'<p>{len(suyas)} palabras</p></header>\n<ul class="tarjetas">\n{tarjetas}\n</ul>\n</section>')
    total = len(d["palabras"])
    cuerpo = f"""<main>
<div class="portadilla">
  <div>
    <p class="rotulo">Diccionario de la IA</p>
    <h1>El vocabulario de la IA, en español sencillo</h1>
    <p class="entradilla">{total} palabras que salen en las clases, explicadas sin tecnicismos. Toca una para leer su explicación completa.</p>
  </div>
  <a class="al-mapa" href="/glosario">{_mapita()}<span>Abrir el mapa {_FLECHA}</span></a>
</div>
<div class="cuerpo">
  <div class="indice">
    <label class="buscar" hidden>{_LUPA}<span class="oculto">Busca una palabra</span><input id="filtro" type="search" placeholder="Busca una palabra" autocomplete="off"></label>
    <nav aria-label="Secciones"><ul>{"".join(indice)}</ul></nav>
  </div>
  <div class="grupos">
{chr(10).join(secciones)}
  <p id="nada" role="status" hidden></p>
  </div>
</div>
</main>"""
    return _documento("Todas las palabras · Diccionario de la IA en español",
                      f"Las {total} palabras de la inteligencia artificial y la automatización, por secciones y explicadas en español sencillo.",
                      "/glosario/palabras", cuerpo, guion='<script src="/glosario-lista.js"></script>\n')


# ── una palabra ─────────────────────────────────────────────────────────────

@lru_cache(maxsize=None)
def _pagina(id_: str) -> str:
    d = datos()
    p, palabras = d["por_id"][id_], d["palabras"]
    n, total = palabras.index(p), len(palabras)
    antes, despues = palabras[n - 1], palabras[(n + 1) % total]
    sigue = "".join(f'<li><a href="/glosario/{o["id"]}"><i class="f{o["familia"]}"></i><b>{e(o["nombre"])}</b>'
                    f'<span>{e(o["significado"])}</span></a></li>' for o in (d["por_id"][x] for x in p["sigue"]))
    cuerpo = f"""<main>
<div class="cabecera">
  <nav class="migas" aria-label="Dónde estás"><a href="/glosario/palabras">Palabras</a><span aria-hidden="true">›</span><a href="/glosario/palabras#g{p["familia"]}"><i class="f{p["familia"]}"></i>{e(d["familias"][p["familia"]])}</a></nav>
  <p class="rotulo">Palabra {n + 1} de {total}</p>
  <h1>{e(p["nombre"])}</h1>
  <p class="corta">{enlazar(p["significado"], id_)}</p>
  <a class="boton" href="/glosario?termino={id_}">Ver en el mapa {_FLECHA}</a>
</div>
<div class="lectura">
  <article>
    <aside class="ejemplo"><h2 class="rotulo">Por ejemplo</h2><p>{enlazar(p["ejemplo"], id_)}</p></aside>
{explicacion(id_)}
  </article>
  <div class="lado">
    <section><h2 class="rotulo">Sigue con</h2><ul>{sigue}</ul></section>
    <section><h2 class="rotulo">En las clases</h2><a class="clase" href="{e(p["clase"]["url"])}" target="_blank" rel="noopener"><b>{e(p["clase"]["nombre"])}</b><span>Minuto {e(p["clase"]["minuto"])} · para miembros</span></a></section>
  </div>
</div>
<nav class="vecinas" aria-label="Otras palabras"><a href="/glosario/{antes["id"]}" rel="prev"><small class="rotulo">Anterior</small><b>{e(antes["nombre"])}</b></a><a href="/glosario/{despues["id"]}" rel="next"><small class="rotulo">Siguiente</small><b>{e(despues["nombre"])}</b></a></nav>
</main>"""
    return _documento(f'{p["nombre"]}: qué es y para qué sirve · Diccionario de la IA',
                      p["significado"], f"/glosario/{id_}", cuerpo)


def pagina(id_: str) -> str | None:
    return _pagina(id_) if id_ in datos()["por_id"] else None


def no_esta() -> str:
    return _documento("Palabra no encontrada · Diccionario de la IA", "Esa palabra todavía no está en el diccionario.",
                      "/glosario/palabras", '<main class="vacia"><h1>Esa palabra todavía no está</h1>'
                      '<p>Búscala en <a href="/glosario/palabras">la lista completa</a>.</p></main>')
