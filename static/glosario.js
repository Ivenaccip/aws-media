// /glosario · el buscador, la hoja de la palabra y la dirección (?termino=token).
// Las palabras vienen de glosario-datos.js y el mapa lo dibuja glosario-mapa.js.
(() => {
'use strict';

const {familias: FAMILIAS, palabras: PALABRAS} = GLOSARIO;
const POR_ID = Object.fromEntries(PALABRAS.map(p => [p.id, p]));
const LLAVE = 'glosario-se';        // las que la persona ya se sabe (localStorage)
const TITULO = document.title;

const $ = s => document.querySelector(s);
const sinAcentos = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const liga = id => `?termino=${encodeURIComponent(id)}`;
const crear = (etiqueta, texto, extra = {}) => Object.assign(document.createElement(etiqueta), {textContent: texto}, extra);
const enlace = p => crear('a', p.nombre, {href: liga(p.id)});

const buscador = $('#buscador'), resultados = $('#resultados'), panel = $('#panel');
let abierta = null, sabidas = new Set();
try {
  sabidas = new Set(JSON.parse(localStorage.getItem(LLAVE) || '[]').filter(id => POR_ID[id]));
} catch { /* sin localStorage (modo privado): solo no se recuerda */ }

const mapa = crearMapa({lienzo: $('#mapa'), palabras: PALABRAS, esSabida: id => sabidas.has(id), alTocar: id => ir(id)});

// ── buscar ──────────────────────────────────────────────────────────────────

const ALFABETO = [...PALABRAS].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', {sensitivity: 'base'}));

function buscar(texto) {
  const q = sinAcentos(texto.trim());
  const puesto = p => {
    const nombres = [p.nombre, ...p.tambien].map(sinAcentos);
    if (nombres.some(n => n === q)) return 0;
    if (nombres.some(n => n.startsWith(q))) return 1;
    if (nombres.some(n => n.includes(q))) return 2;
    return sinAcentos(`${p.significado} ${p.ejemplo}`).includes(q) ? 3 : 9;
  };
  return ALFABETO.map(p => [puesto(p), p]).filter(x => x[0] < 9)
    .sort((a, b) => a[0] - b[0]).map(x => x[1]);
}
function cerrarBuscador() {
  buscador.value = '';
  resultados.hidden = true;
}
buscador.addEventListener('input', () => {
  const q = buscador.value.trim();
  resultados.hidden = !q;
  if (!q) return;
  const salen = buscar(q).slice(0, 7).map(p => {
    const a = enlace(p);
    a.append(crear('small', p.significado));
    return a;
  });
  resultados.replaceChildren(...(salen.length ? salen : [crear('p', `No tenemos «${q}» todavía.`)]));
});
buscador.addEventListener('keydown', e => {
  const primera = resultados.hidden ? null : resultados.querySelector('a');
  if (e.key === 'Enter' && primera) { buscador.blur(); primera.click(); }
  if (e.key === 'Escape') { e.stopPropagation(); cerrarBuscador(); buscador.blur(); }
  if (e.key === 'ArrowDown' && primera) { e.preventDefault(); primera.focus(); }
});
resultados.addEventListener('keydown', e => {
  if (e.key === 'Escape') { e.stopPropagation(); cerrarBuscador(); buscador.focus(); }
  const paso = {ArrowDown: 'nextElementSibling', ArrowUp: 'previousElementSibling'}[e.key];
  if (!paso) return;
  e.preventDefault();
  const otra = document.activeElement[paso];
  if (otra) otra.focus();
  else if (e.key === 'ArrowUp') buscador.focus();
});
document.addEventListener('pointerdown', e => {
  if (!e.target.closest('#caja')) resultados.hidden = true;
});

// ── la hoja ─────────────────────────────────────────────────────────────────

function pintarHoja(p) {
  const n = PALABRAS.indexOf(p), total = PALABRAS.length;
  $('#familia').textContent = FAMILIAS[p.familia];
  $('#numero').replaceChildren(crear('b', String(n + 1).padStart(2, '0')), ` / ${total}`);
  $('#palabra').textContent = p.nombre;
  $('#palabra').classList.toggle('largo', p.nombre.length > 14);
  $('#significado').textContent = p.significado;
  $('#ejemplo').textContent = p.ejemplo;
  $('#sigue').replaceChildren(...p.sigue.map(id => {
    const li = document.createElement('li');
    li.append(enlace(POR_ID[id]));
    return li;
  }));
  $('#clase').href = p.clase.url;
  $('#clase b').textContent = p.clase.nombre;
  $('#clase span').textContent = `Minuto ${p.clase.minuto} · para miembros`;
  for (const [boton, otra] of [['#anterior', PALABRAS[(n + total - 1) % total]], ['#siguiente', PALABRAS[(n + 1) % total]]]) {
    $(boton).href = liga(otra.id);
    $(`${boton} b`).textContent = otra.nombre;
  }
  pintarSabida();
  $('.hoja').scrollTop = 0;
}
function pintarSabida() {
  const ya = sabidas.has(abierta);
  $('#ya').textContent = ya ? '✓ Ya te la sabes' : 'Ya me la sé';
  $('#ya').setAttribute('aria-pressed', ya);
}
$('#ya').addEventListener('click', () => {
  if (!sabidas.delete(abierta)) sabidas.add(abierta);
  try { localStorage.setItem(LLAVE, JSON.stringify([...sabidas])); } catch { /* no se recuerda */ }
  pintarSabida();
});

// ── todas las palabras, por grupo ───────────────────────────────────────────

$('#ver-grupos').addEventListener('click', () => {
  $('#lista').replaceChildren(...FAMILIAS.map((familia, f) => {
    const seccion = document.createElement('section'), titulo = crear('h3', familia);
    titulo.prepend(crear('i', '', {className: `f${f}`}));
    seccion.append(titulo, ...PALABRAS.filter(p => p.familia === f).map(p => {
      const a = enlace(p);
      a.classList.toggle('sabida', sabidas.has(p.id));
      return a;
    }));
    return seccion;
  }));
  $('#grupos').showModal();
});
$('#ver-info').addEventListener('click', () => $('#info').showModal());
for (const d of document.querySelectorAll('dialog')) {
  d.addEventListener('click', e => { if (e.target === d) d.close(); });     // tocar afuera
}

// ── la dirección ────────────────────────────────────────────────────────────

function leerDireccion() {
  const id = new URLSearchParams(location.search).get('termino');
  abierta = Object.hasOwn(POR_ID, id) ? id : null;
  const p = POR_ID[abierta];
  document.title = p ? `${p.nombre} · ${TITULO}` : TITULO;
  if (p) { document.body.dataset.familia = p.familia; pintarHoja(p); }
  else delete document.body.dataset.familia;
  panel.inert = !p;
  $('meta[name=theme-color]').content = getComputedStyle(document.body).getPropertyValue('--mapa').trim();
}
function mostrar() {
  leerDireccion();
  mapa.abrir(abierta);
}
function ir(id) {
  if (id !== abierta) history.pushState(null, '', id ? liga(id) : location.pathname);
  mostrar();
}
$('#cerrar').addEventListener('click', () => ir(null));

document.addEventListener('click', e => {
  const a = e.target.closest('a[href^="?termino="]');
  if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;   // abrir en otra pestaña sigue igual
  e.preventDefault();
  const enPasos = a.closest('.pasos');
  cerrarBuscador();
  a.closest('dialog')?.close();
  ir(new URLSearchParams(a.search).get('termino'));
  // el enlace tocado pudo desaparecer: quien va con teclado sigue en la palabra
  if (!enPasos) $('#palabra').focus({preventScroll: true});
});
document.addEventListener('keydown', e => {
  if (e.target.closest('input, dialog, #caja') || e.altKey || e.metaKey || e.ctrlKey) return;
  if (e.key === '/') { e.preventDefault(); buscador.focus(); }
  if (!abierta) return;
  if (e.key === 'Escape') ir(null);
  if (e.key === 'ArrowRight') $('#siguiente').click();
  if (e.key === 'ArrowLeft') $('#anterior').click();
});
addEventListener('popstate', mostrar);

// Los nombres del mapa se dibujan con su letra: primero la fuente, luego el mapa.
leerDireccion();
document.fonts.load('500 12px "JetBrains Mono"').catch(() => {}).then(() => mapa.empezar(abierta));
window.mapaDelGlosario = mapa;        // para las pruebas de navegador
})();
