"""El «Diccionario de la IA» en páginas: la lista por secciones (/temario/palabras) y
una página por palabra (/temario/<id>). Pedido del dueño, 27-dic-2026. La dirección es
/temario (`RUTA`) desde ese mismo día; las de /glosario redirigen (server/app.py). Los
archivos siguen llamándose glosario-*.

Las palabras salen de la tabla `sistema` del OS, con una copia en el repo (datos.py). El mapa
usa las mismas: las pide en /glosario-datos.js (`js`). La explicación larga de cada una es
texto con esto y nada más:

  ## Título          una sección
  - renglón          una lista
  [[id|texto]]       enlace a otra palabra, puesto a mano

Lo demás es texto tal cual. Las palabras del diccionario se enlazan SOLAS (sus `formas`), la
primera vez que salen en cada sección. A mano van únicamente las que también se usan con
otro sentido, como «persona», «método» o «atención».

También lo usa el OS: `en_textos` (las palabras de una respuesta de «Pregúntale a la clase»)
y `de_clase` (las de la clase de un paso de «Mi roadmap»).
"""
import html
import json
import math
import re
from urllib.parse import parse_qs, quote, urlparse

from server.diccionario.datos import Foto, foto

SITIO = "https://irremplazables.xyz"
RUTA = "/temario"
NOMBRE = "Diccionario de la IA"
SKOOL = "https://www.skool.com/irremplazables"

_A_MANO = re.compile(r"\[\[([a-z0-9-]+)\|([^\]]+)\]\]")


def e(texto: str) -> str:
    return html.escape(str(texto), quote=True)


def enlazar(texto: str, propia: str, ya: set[str] | None = None, *, f: Foto | None = None) -> str:
    """`texto` escapado y con cada palabra del diccionario enlazada. `ya` son las que esa
    sección ya enlazó: no se repiten."""
    f = f or foto()
    salida, ya = [], set() if ya is None else ya
    no = set(f.por_id[propia]["sin_enlazar"]) if propia in f.por_id else set()

    def enlace(id_: str, visible: str) -> str:
        if id_ == propia or id_ in ya or id_ in no or id_ not in f.por_id:
            return e(visible)
        ya.add(id_)
        return f'<a class="termino" href="{RUTA}/{id_}">{e(visible)}</a>'

    def solas(trozo: str) -> None:
        fin = 0
        for m in f.patron.finditer(trozo):
            salida.append(e(trozo[fin:m.start()]))
            salida.append(enlace(f.grupos[m.lastgroup], m.group(0)))
            fin = m.end()
        salida.append(e(trozo[fin:]))

    fin = 0
    for m in _A_MANO.finditer(texto):
        solas(texto[fin:m.start()])
        salida.append(enlace(m.group(1), m.group(2)))
        fin = m.end()
    solas(texto[fin:])
    return "".join(salida)


def explicacion(id_: str, f: Foto) -> str:
    """La explicación larga como HTML."""
    salida, lista, ya = [], [], set()

    def cerrar_lista() -> None:
        if lista:
            salida.append("<ul>" + "".join(f"<li>{x}</li>" for x in lista) + "</ul>")
            lista.clear()

    for renglon in f.por_id[id_]["explicacion"].splitlines():
        if renglon.startswith("- "):
            lista.append(enlazar(renglon[2:], id_, ya, f=f))
            continue
        cerrar_lista()
        if renglon.startswith("## "):
            ya.clear()
            salida.append(f"<h2>{e(renglon[3:])}</h2>")
        elif renglon.strip():
            salida.append(f"<p>{enlazar(renglon, id_, ya, f=f)}</p>")
    cerrar_lista()
    return "\n".join(salida)


# ── lo que comparten las páginas ────────────────────────────────────────────

_FLECHA = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 16.5l9-9M9 7.5h7.5V15"/></svg>'
_LUPA = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM16 16l4.5 4.5"/></svg>'


def _ficha(*datos_: dict) -> str:
    """Datos estructurados (schema.org) para buscadores y asistentes. Es un bloque de datos, no
    código: el navegador no lo corre y la CSP de lo público no lo bloquea."""
    texto = json.dumps({"@context": "https://schema.org", "@graph": list(datos_)}, ensure_ascii=False)
    return f'<script type="application/ld+json">{texto.replace("<", chr(92) + "u003c")}</script>\n'


def _migas(*pasos: tuple[str, str]) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": nombre, "item": f"{SITIO}{ruta}"}
        for i, (nombre, ruta) in enumerate(pasos, 1)]}


def _termino(p: dict) -> dict:
    otros = {"alternateName": p["tambien"]} if p["tambien"] else {}
    return {"@type": "DefinedTerm", "@id": f"{SITIO}{RUTA}/{p['id']}#termino", "name": p["nombre"], **otros,
            "description": p["significado"], "url": f"{SITIO}{RUTA}/{p['id']}", "inLanguage": "es",
            "inDefinedTermSet": f"{SITIO}{RUTA}/palabras#diccionario"}


def _documento(titulo: str, descripcion: str, ruta: str, cuerpo: str, *,
               guion: str = "", ficha: str = "") -> str:
    aqui = "page" if ruta == f"{RUTA}/palabras" else "true"
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<meta name="description" content="{e(descripcion)}">
<meta name="theme-color" content="#0b0b0c">
<link rel="canonical" href="{SITIO}{ruta}">
<meta property="og:type" content="article">
<meta property="og:locale" content="es_MX">
<meta property="og:site_name" content="Irremplazables">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{e(descripcion)}">
<meta property="og:url" content="{SITIO}{ruta}">
<meta property="og:image" content="{SITIO}/glosario-og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Diccionario de la IA, de Irremplazables, en español sencillo">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="/glosario-logo.png">
<link rel="preload" href="/fuentes/jakarta-latin.v1.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/glosario.css">
<link rel="stylesheet" href="/glosario-paginas.css">
{ficha}</head>
<body class="pagina">
<header class="barra">
  <a class="logo-fai" href="{SKOOL}" target="_blank" rel="noopener" aria-label="Irremplazables by FAI: ir a la comunidad en Skool"><img src="/glosario-irremplazables-blanco.png" alt="" width="656" height="180"></a>
  <nav aria-label="Diccionario"><a href="{RUTA}/palabras" aria-current="{aqui}">Palabras</a><a href="{RUTA}">Mapa</a></nav>
</header>
{cuerpo}
<footer class="pie"><p>Diccionario de la IA</p><p><a href="/">Entrar a Irremplazables</a><a href="/privacidad">Aviso de privacidad</a><a href="/terminos">Términos</a></p></footer>
{guion}</body>
</html>
"""


# ── la lista ────────────────────────────────────────────────────────────────

def _mapita(d: Foto) -> str:
    """El mapa en chico para la portada: cada grupo junto, con sus líneas de verdad."""
    lugar = {}
    for f in range(len(d.familias)):
        giro = f / len(d.familias) * math.tau - 1.9
        for i, p in enumerate(x for x in d.palabras if x["familia"] == f):
            r, a = 15 * math.sqrt(i), i * 2.4 + f
            lugar[p["id"]] = (260 + 170 * math.cos(giro) + r * math.cos(a) * 1.2,
                              200 + 125 * math.sin(giro) + r * math.sin(a))
    lineas = {tuple(sorted((p["id"], o))) for p in d.palabras for o in p["sigue"]}
    hilos = "".join("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*lugar[a], *lugar[b]) for a, b in sorted(lineas))
    bolas = "".join('<circle class="p{}" cx="{:.0f}" cy="{:.0f}" r="{:.1f}"/>'.format(
        p["familia"], *lugar[p["id"]], 3 + min(6, math.sqrt(p["veces"]) * .9)) for p in d.palabras)
    return f'<svg viewBox="0 0 520 400" aria-hidden="true"><path d="{hilos}"/>{bolas}</svg>'


def lista() -> str:
    f = foto()
    return f.una_vez("#lista", lambda: _lista(f))


def _lista(d: Foto) -> str:
    indice, secciones = [], []
    for f, nombre in enumerate(d.familias):
        suyas = [p for p in d.palabras if p["familia"] == f]
        indice.append(f'<li><a href="#g{f}"><i class="f{f}"></i><span>{e(nombre)}</span><small>{len(suyas)}</small></a></li>')
        tarjetas = "\n".join(
            f'<li data-id="{p["id"]}" data-tambien="{e(" ".join(p["tambien"]))}"><a href="{RUTA}/{p["id"]}">'
            f'<h3>{e(p["nombre"])}</h3>{_FLECHA}<p>{e(p["significado"])}</p></a></li>' for p in suyas)
        secciones.append(f'<section id="g{f}" class="grupo" data-grupo="{f}">\n<header><h2><i class="f{f}"></i>{e(nombre)}</h2>'
                         f'<p>{len(suyas)} palabras</p></header>\n<ul class="tarjetas">\n{tarjetas}\n</ul>\n</section>')
    total = len(d.palabras)
    cuerpo = f"""<main>
<div class="portadilla">
  <div>
    <p class="rotulo">Diccionario de la IA</p>
    <h1>El vocabulario de la IA, en español sencillo</h1>
    <p class="entradilla">{total} palabras que salen en las clases, explicadas sin tecnicismos. Toca una para leer su explicación completa.</p>
  </div>
  <a class="al-mapa" href="{RUTA}">{_mapita(d)}<span>Abrir el mapa {_FLECHA}</span></a>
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
                      f"{RUTA}/palabras", cuerpo, guion='<script src="/glosario-lista.js"></script>\n',
                      ficha=_ficha(
                          {"@type": "DefinedTermSet", "@id": f"{SITIO}{RUTA}/palabras#diccionario", "name": NOMBRE,
                           "url": f"{SITIO}{RUTA}/palabras", "inLanguage": "es",
                           "publisher": {"@type": "Organization", "name": "Irremplazables", "url": f"{SITIO}/", "sameAs": [SKOOL]},
                           "hasDefinedTerm": [_termino(p) for p in d.palabras]},
                          _migas((NOMBRE, RUTA), ("Palabras", f"{RUTA}/palabras"))))


# ── una palabra ─────────────────────────────────────────────────────────────

def _titulo(p: dict) -> str:
    """Hasta 60 letras, que es más o menos lo que enseña un buscador: si no cabe, sin el apellido."""
    corto = f'{p["nombre"]}: qué es y para qué sirve'
    largo = f"{corto} · {NOMBRE}"
    return largo if len(largo) <= 60 else corto


def _clase(c: dict) -> str:
    """La clase donde sale. Con la liga de relleno (la lección aún no está en Skool) va sin enlace."""
    dentro = f'<b>{e(c["nombre"])}</b><span>Minuto {e(c["minuto"])} · para miembros</span>'
    if "POR-LLENAR" in c["url"]:
        return f'<p class="clase">{dentro}</p>'
    return f'<a class="clase" href="{e(c["url"])}" target="_blank" rel="noopener">{dentro}</a>'


def _pregunta(p: dict) -> str:
    """«Pregúntale a la clase» con la palabra puesta: la lee os/src/lib/pregunta.ts. /os/ lleva al OS
    en los dos modos (server/os_web.py) y el navegador conserva lo que va después del #."""
    return f'/os/#/herramientas/pregunta?palabra={quote(p["nombre"])}'


def _pagina(id_: str, d: Foto) -> str:
    p, palabras = d.por_id[id_], d.palabras
    n, total = palabras.index(p), len(palabras)
    antes, despues = palabras[n - 1], palabras[(n + 1) % total]
    sigue = "".join(f'<li><a href="{RUTA}/{o["id"]}"><i class="f{o["familia"]}"></i><b>{e(o["nombre"])}</b>'
                    f'<span>{e(o["significado"])}</span></a></li>' for o in (d.por_id[x] for x in p["sigue"]))
    cuerpo = f"""<main>
<div class="cabecera">
  <nav class="migas" aria-label="Dónde estás"><a href="{RUTA}/palabras">Palabras</a><span aria-hidden="true">›</span><a href="{RUTA}/palabras#g{p["familia"]}"><i class="f{p["familia"]}"></i>{e(d.familias[p["familia"]])}</a></nav>
  <p class="rotulo">Palabra {n + 1} de {total}</p>
  <h1>{e(p["nombre"])}</h1>
  <p class="corta">{enlazar(p["significado"], id_, f=d)}</p>
  <a class="boton" href="{RUTA}?termino={id_}">Ver en el mapa {_FLECHA}</a>
</div>
<div class="lectura">
  <article>
    <aside class="ejemplo"><h2 class="rotulo">Por ejemplo</h2><p>{enlazar(p["ejemplo"], id_, f=d)}</p></aside>
{explicacion(id_, d)}
  </article>
  <div class="lado">
    <section><h2 class="rotulo">Sigue con</h2><ul>{sigue}</ul></section>
    <section><h2 class="rotulo">En las clases</h2>{_clase(p["clase"])}</section>
    <section><h2 class="rotulo">¿Te quedó una duda?</h2><a class="clase" href="{e(_pregunta(p))}"><b>Pregúntale a la clase</b><span>Te responde con la clase y el minuto · para miembros</span></a></section>
  </div>
</div>
<nav class="vecinas" aria-label="Otras palabras"><a href="{RUTA}/{antes["id"]}" rel="prev"><small class="rotulo">Anterior</small><b>{e(antes["nombre"])}</b></a><a href="{RUTA}/{despues["id"]}" rel="next"><small class="rotulo">Siguiente</small><b>{e(despues["nombre"])}</b></a></nav>
</main>"""
    return _documento(_titulo(p), p["significado"], f"{RUTA}/{id_}", cuerpo,
                      ficha=_ficha(_termino(p), _migas((NOMBRE, RUTA), ("Palabras", f"{RUTA}/palabras"),
                                                       (p["nombre"], f"{RUTA}/{id_}"))))


def pagina(id_: str) -> str | None:
    f = foto()
    return f.una_vez(id_, lambda: _pagina(id_, f)) if id_ in f.por_id else None


def existe(id_: str) -> bool:
    return id_ in foto().por_id


def no_esta() -> str:
    return _documento("Palabra no encontrada · Diccionario de la IA", "Esa palabra todavía no está en el diccionario.",
                      f"{RUTA}/palabras", '<main class="vacia"><h1>Esa palabra todavía no está</h1>'
                      f'<p>Búscala en <a href="{RUTA}/palabras">la lista completa</a>.</p></main>')


# ── para el mapa ────────────────────────────────────────────────────────────

_DEL_MAPA = ("id", "nombre", "familia", "significado", "ejemplo", "sigue", "tambien", "veces", "clase")


def js() -> tuple[str, str]:
    """(/glosario-datos.js, de dónde salió: «tabla» o «copia»). Lo lee static/glosario.js."""
    f = foto()
    return f.una_vez("#js", lambda: "const GLOSARIO = " + json.dumps(
        {"familias": f.familias, "palabras": [{k: p[k] for k in _DEL_MAPA} for p in f.palabras]},
        ensure_ascii=False) + ";\n"), f.origen


# ── para los buscadores ─────────────────────────────────────────────────────

def sitemap() -> str:
    rutas = [RUTA, f"{RUTA}/palabras", *(f'{RUTA}/{p["id"]}' for p in foto().palabras)]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{SITIO}{r}</loc></url>\n" for r in rutas) + "</urlset>\n")


# ── para el OS ──────────────────────────────────────────────────────────────

def _para_el_os(p: dict) -> dict:
    return {"id": p["id"], "nombre": p["nombre"], "significado": p["significado"]}


# Sale en casi toda respuesta: enseñarla cada vez no le explica nada a nadie.
OBVIAS = {"inteligencia-artificial"}


def en_textos(textos: list[str], maximo: int = 6) -> list[dict]:
    """Las palabras del diccionario que salen en `textos`, en orden, sin repetir y sin las obvias."""
    f, vistas = foto(), {}
    for texto in textos:
        for m in f.patron.finditer(texto):
            vistas.setdefault(f.grupos[m.lastgroup])
    ids = [id_ for id_ in vistas if id_ not in OBVIAS][:maximo]
    return [_para_el_os(f.por_id[id_]) for id_ in ids]


def _leccion(url: str | None) -> str | None:
    """El id de la lección de Skool (`md`). Se compara solo eso: el resto de la liga puede variar."""
    return (parse_qs(urlparse(url or "").query).get("md") or [None])[0]


def _por_clase(f: Foto) -> dict[str, list[dict]]:
    salida: dict[str, list[dict]] = {}
    for p in f.palabras:
        if md := _leccion(p["clase"]["url"]):
            salida.setdefault(md, []).append(_para_el_os(p))
    return salida


def de_clase(url: str | None) -> list[dict]:
    """Las palabras que se explican en una clase, por su liga de Skool."""
    f = foto()
    return f.una_vez("#clases", lambda: _por_clase(f)).get(_leccion(url) or "", [])
