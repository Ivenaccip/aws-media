// /glosario · buscador, tarjeta y mapa. Las palabras vienen de glosario-datos.js.
//
// La página se sirve con style-src 'self': un style="…" dentro de innerHTML el
// navegador lo tira sin avisar. Las medidas del mapa y de la barra se ponen
// después, con elemento.style (eso sí se permite).
(() => {
'use strict';

const {familias: FAMILIAS, palabras: PALABRAS} = GLOSARIO;
const SUAVE = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
const POR_ID = Object.fromEntries(PALABRAS.map(p => [p.id, p]));
const INICIO = 'prompt';
const LLAVE = 'glosario-se';        // las que la persona ya se sabe (localStorage)

const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
const sinAcentos = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const liga = id => `?termino=${encodeURIComponent(id)}`;
const deFamilia = f => PALABRAS.filter(p => p.familia === f);

const TRAZOS = {
  izq: 'M14.5 5.5 8 12l6.5 6.5',
  der: 'M9.5 5.5 16 12l-6.5 6.5',
  clase: 'M8 5.5v13l10.5-6.5Z',
  listo: 'M5 12.5l4.5 4.5L19 7.5',
};
const icono = n => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${TRAZOS[n]}"/></svg>`;

const mapa = $('#mapa'), ventana = $('#ventana'), tarjeta = $('#tarjeta');
const buscador = $('#buscador'), resultados = $('#resultados');
let elegida = INICIO, centros = {}, sabidas = new Set();
try {
  sabidas = new Set(JSON.parse(localStorage.getItem(LLAVE) || '[]').filter(id => POR_ID[id]));
} catch { /* sin localStorage (modo privado): solo no se recuerda */ }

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
  resultados.innerHTML = q && (buscar(q).slice(0, 7)
    .map(p => `<a href="${liga(p.id)}">${esc(p.nombre)}<small>${esc(p.significado)}</small></a>`).join('')
    || `<p class="sec">No tenemos «${esc(q)}» todavía.</p>`);
});
buscador.addEventListener('keydown', e => {
  const primera = resultados.hidden ? null : resultados.querySelector('a');
  if (e.key === 'Enter' && primera) primera.click();
  if (e.key === 'Escape') cerrarBuscador();
  if (e.key === 'ArrowDown' && primera) { e.preventDefault(); primera.focus(); }
});
resultados.addEventListener('keydown', e => {
  if (e.key === 'Escape') { cerrarBuscador(); buscador.focus(); }
  const paso = {ArrowDown: 'nextElementSibling', ArrowUp: 'previousElementSibling'}[e.key];
  if (!paso) return;
  e.preventDefault();
  const otra = document.activeElement[paso];
  if (otra) otra.focus();
  else if (e.key === 'ArrowUp') buscador.focus();
});
document.addEventListener('click', e => {
  if (!e.target.closest('.caja')) resultados.hidden = true;
});

// ── la tarjeta ──────────────────────────────────────────────────────────────

// Palabras del glosario que se vuelven enlace dentro de otra definición. Solo las
// que no se confunden con el uso común («modelo» o «agente» quedan fuera).
const CRUCES = [
  ['Prompt injection', 'prompt-injection'], ['automatización', 'automatizacion'], ['n8n', 'n8n'],
  ['API', 'api'], ['WhatsApp Business', 'whatsapp-business'], ['JSON prompt', 'json'], ['bot', 'bot'],
  ['petición', 'peticion'], ['inteligencia artificial', 'inteligencia-artificial'],
  ['servidor', 'servidor'], ['Evolution API', 'evolution-api'],
];

function conCruces(p) {
  let html = esc(p.significado);
  for (const [texto, id] of CRUCES) {
    if (id === p.id || html.includes(`"${liga(id)}"`)) continue;
    const m = html.match(new RegExp(`(^|[^\\p{L}>=-])(${texto})(?![\\p{L}<])`, 'u'));
    // ni dentro de un enlace que ya se puso
    if (!m || /<a[^>]*>[^<]*$/.test(html.slice(0, m.index + m[1].length))) continue;
    const i = m.index + m[1].length;
    html = `${html.slice(0, i)}<a class="vermas" href="${liga(id)}">${esc(texto)}</a>${html.slice(i + texto.length)}`;
  }
  return html;
}

function pintarTarjeta(p) {
  const familia = deFamilia(p.familia), n = PALABRAS.indexOf(p), total = PALABRAS.length;
  const anterior = PALABRAS[(n + total - 1) % total], siguiente = PALABRAS[(n + 1) % total];
  const sabe = familia.filter(x => sabidas.has(x.id)).length, ya = sabidas.has(p.id);
  // al volver a pintar se pierde el foco de quien navega con teclado: se le regresa
  const foco = tarjeta.contains(document.activeElement) ? document.activeElement.id : null;

  tarjeta.innerHTML = `
    <div class="paso">
      <p><span>Tarjeta ${familia.indexOf(p) + 1} de ${familia.length}</span>
         <span>${sabe === familia.length ? 'Ya te sabes esta familia' : `Te sabes ${sabe}`}</span></p>
      <div class="av" aria-hidden="true"><i></i></div>
    </div>
    <h2 id="palabra" class="${p.nombre.length > 16 ? 'largo' : ''}" tabindex="-1">${esc(p.nombre)}</h2>
    <p class="def">${conCruces(p)}</p>
    <p class="ej"><span class="rot">Por ejemplo</span>${esc(p.ejemplo)}</p>
    <div><span class="rot">Sigue con</span><ul class="chips">${p.sigue.map(id =>
      `<li><a class="chip" href="${liga(id)}">${esc(POR_ID[id].nombre)}</a></li>`).join('')}</ul></div>
    <a class="clase" href="${esc(p.clase.url)}" target="_blank" rel="noopener">${icono('clase')}<span><b>${esc(p.clase.nombre)}</b><br>
      <span class="sec mini">Minuto ${esc(p.clase.minuto)} · para miembros</span></span></a>
    <div class="acc">
      <a class="rb" id="anterior" href="${liga(anterior.id)}" aria-label="Anterior: ${esc(anterior.nombre)}">${icono('izq')}</a>
      <button class="pb" id="ya" type="button" aria-pressed="${ya}">${ya ? `${icono('listo')}Ya te la sabes` : 'Ya me la sé'}</button>
      <a class="rb" id="siguiente" href="${liga(siguiente.id)}" aria-label="Siguiente: ${esc(siguiente.nombre)}">${icono('der')}</a>
    </div>`;
  tarjeta.querySelector('.av i').style.width = `${sabe / familia.length * 100}%`;
  $('#ya').addEventListener('click', () => marcar(p.id));
  if (foco !== null) (document.getElementById(foco) || $('#palabra')).focus({preventScroll: true});
}

function marcar(id) {
  if (!sabidas.delete(id)) sabidas.add(id);
  try { localStorage.setItem(LLAVE, JSON.stringify([...sabidas])); } catch { /* no se recuerda */ }
  pintar();
}

// ── el mapa ─────────────────────────────────────────────────────────────────

$('#familia').innerHTML = FAMILIAS.map((f, i) => `<option value="${i}">${esc(f)}</option>`).join('');
const regla = document.createElement('canvas').getContext('2d');
const pareja = (a, b) => [a, b].sort().join('|');

// Una sola figura: todas las palabras se acomodan pegadas alrededor del mismo
// centro, y las de una familia quedan juntas porque jalan hacia el mismo lado.
function acomodar() {
  const ancho = Math.max(ventana.clientWidth - 16, 620);
  const alto = Math.max(520, Math.min(640, 400000 / ancho));
  regla.font = '600 12px "Plus Jakarta Sans", sans-serif';

  const ancla = {};
  let van = 0;
  for (const f of [1, 3, 4, 6, 7, 5, 8, 2, 0]) {     // el orden de las familias alrededor del centro
    const n = deFamilia(f).length;
    const angulo = (van + n / 2) / PALABRAS.length * 2 * Math.PI - Math.PI * 0.95;
    van += n;
    ancla[f] = [ancho / 2 + Math.cos(angulo) * ancho * 0.27, alto / 2 + Math.sin(angulo) * alto * 0.27];
  }

  const cajas = [];
  for (const p of [...PALABRAS].sort((a, b) => b.veces - a.veces)) {
    const d = Math.round(11 + Math.sqrt(p.veces) * 5.5);            // la bolita
    const w = Math.max(d, regla.measureText(p.nombre).width) + 10, h = Math.max(36, d + 23);
    const [ax, ay] = ancla[p.familia];
    let mejor = null, menos = Infinity;
    for (let y = h / 2; y <= alto * 1.25 - h / 2; y += 6) {
      for (let x = w / 2; x <= ancho - w / 2; x += 6) {
        const alCentro = Math.hypot((x - ancho / 2) / (ancho / 2), (y - alto / 2) / (alto / 2));
        const aSuFamilia = Math.hypot((x - ax) / (ancho / 2), (y - ay) / (alto / 2));
        const costo = alCentro ** 2 * 1.1 + aSuFamilia * 1.25;
        if (costo < menos && !cajas.some(c => Math.abs(c.x - x) < (c.w + w) / 2 && Math.abs(c.y - y) < (c.h + h) / 2)) {
          menos = costo;
          mejor = {p, d, w, h, x, y};
        }
      }
    }
    cajas.push(mejor);
  }

  const izq = Math.min(...cajas.map(c => c.x - c.w / 2)), der = Math.max(...cajas.map(c => c.x + c.w / 2));
  const arriba = Math.min(...cajas.map(c => c.y - c.h / 2)) - 12, abajo = Math.max(...cajas.map(c => c.y + c.h / 2)) + 16;
  const corre = (ancho - (der - izq)) / 2 - izq;
  centros = {};
  for (const c of cajas) {
    c.x += corre;
    c.y -= arriba;
    centros[c.p.id] = [c.x, c.y - (c.d + 19) / 2 + c.d / 2];
  }

  const parejas = new Set(PALABRAS.flatMap(p => p.sigue.map(id => pareja(p.id, id))));
  const lineas = [...parejas].map(k => {
    const [[x1, y1], [x2, y2]] = k.split('|').map(id => centros[id]);
    return `<line data-pareja="${k}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
  });
  mapa.style.width = `${ancho}px`;
  mapa.style.height = `${abajo - arriba}px`;
  mapa.innerHTML = `<svg aria-hidden="true">${lineas.join('')}</svg>`
    + cajas.map(c => `<a class="n" href="${liga(c.p.id)}" data-id="${c.p.id}"><i></i>${esc(c.p.nombre)}</a>`).join('');
  mapa.querySelectorAll('.n').forEach((nodo, i) => {
    const c = cajas[i], px = v => `${v}px`;
    Object.assign(nodo.style, {left: px(c.x - c.w / 2), top: px(c.y - c.h / 2), width: px(c.w), height: px(c.h)});
    Object.assign(nodo.firstChild.style, {width: px(c.d), height: px(c.d)});
  });
}

function pintarMapa(p) {
  $('#familia').value = p.familia;
  $('#cuantas').textContent = `${deFamilia(p.familia).length} palabras`;
  for (const nodo of mapa.querySelectorAll('.n')) {
    const x = POR_ID[nodo.dataset.id];
    nodo.classList.toggle('sel', x === p);
    nodo.classList.toggle('fa', x.familia === p.familia);
    nodo.classList.toggle('li', x.sigue.includes(p.id) || p.sigue.includes(x.id));
    if (x === p) nodo.setAttribute('aria-current', 'true');
    else nodo.removeAttribute('aria-current');
    nodo.firstChild.innerHTML = sabidas.has(x.id) ? icono('listo') : '';
  }
  for (const l of mapa.querySelectorAll('line')) {
    l.classList.toggle('si', l.dataset.pareja.split('|').includes(p.id));
  }
  // en el teléfono el mapa no cabe entero: se corre hasta la palabra
  if (mapa.offsetWidth > ventana.clientWidth || mapa.offsetHeight > ventana.clientHeight) {
    const [x, y] = centros[p.id];
    ventana.scrollTo({left: x - ventana.clientWidth / 2, top: y - ventana.clientHeight / 2, behavior: SUAVE});
  }
}

// ── la dirección: ?termino=token ────────────────────────────────────────────

function pintar() {
  pintarTarjeta(POR_ID[elegida]);
  pintarMapa(POR_ID[elegida]);
}

function abrirLaDeLaDireccion() {
  const id = new URLSearchParams(location.search).get('termino');
  elegida = Object.hasOwn(POR_ID, id) ? id : INICIO;
  document.title = (elegida === id ? `${POR_ID[id].nombre} · ` : '') + 'Glosario de IA en español · Irremplazables';
  pintar();
}

function ir(id) {
  if (id !== elegida) history.pushState(null, '', liga(id));
  abrirLaDeLaDireccion();
  // en el teléfono la tarjeta va arriba del mapa: se sube a verla
  if (innerWidth <= 860 || tarjeta.getBoundingClientRect().top < 0) {
    tarjeta.scrollIntoView({behavior: SUAVE, block: 'start'});
  }
}

document.addEventListener('click', e => {
  const a = e.target.closest('a[href^="?termino="]');
  if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;   // abrir en otra pestaña sigue igual
  e.preventDefault();
  if (a.closest('.caja')) cerrarBuscador();
  ir(new URLSearchParams(a.search).get('termino'));
});
$('#familia').addEventListener('change', e => ir(deFamilia(Number(e.target.value))[0].id));
document.addEventListener('keydown', e => {
  if (e.target.closest('input, select, .caja') || e.altKey || e.metaKey || e.ctrlKey) return;
  const boton = {ArrowRight: '#siguiente', ArrowLeft: '#anterior'}[e.key];
  if (boton) $(boton).click();
});
addEventListener('popstate', abrirLaDeLaDireccion);

let anchoPintado = innerWidth;
addEventListener('resize', () => {
  if (innerWidth === anchoPintado) return;     // en el teléfono, la barra del navegador solo cambia el alto
  anchoPintado = innerWidth;
  acomodar();
  pintar();
});

// Las palabras se miden con su letra: primero la fuente, luego el mapa.
Promise.all([document.fonts.load('600 12px "Plus Jakarta Sans"'), document.fonts.ready])
  .catch(() => {}).then(() => { acomodar(); abrirLaDeLaDireccion(); });
})();
