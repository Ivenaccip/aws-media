// /glosario/palabras · filtra las tarjetas, marca en el índice la sección que se está
// leyendo y pone ✓ en las palabras que la persona marcó en el mapa. Sin JS la lista
// se lee igual: la arma server/diccionario.
(() => {
'use strict';
const sinAcentos = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const filtro = document.querySelector('#filtro'), nada = document.querySelector('#nada');
const grupos = [...document.querySelectorAll('.grupo')];
const indice = grupos.map(g => document.querySelector(`.indice a[href="#${g.id}"]`));
const tarjetas = [...document.querySelectorAll('.tarjetas li')].map(li => ({
  li, nombre: sinAcentos(`${li.querySelector('h3').textContent} ${li.dataset.tambien}`), texto: sinAcentos(li.textContent),
}));

filtro.closest('label').hidden = false;
filtro.addEventListener('input', () => {
  const q = sinAcentos(filtro.value.trim());
  // si alguna se llama así, solo esas; si no, las que lo mencionan
  const porNombre = tarjetas.some(t => t.nombre.includes(q));
  for (const t of tarjetas) t.li.hidden = !(porNombre ? t.nombre : t.texto).includes(q);
  grupos.forEach((g, i) => {
    g.hidden = !g.querySelector('.tarjetas li:not([hidden])');
    indice[i].parentElement.hidden = g.hidden;
  });
  nada.hidden = grupos.some(g => !g.hidden);
  nada.textContent = nada.hidden ? '' : `No tenemos «${filtro.value.trim()}» todavía.`;
  marcar();
});
filtro.addEventListener('keydown', e => {
  if (e.key === 'Enter' && filtro.value.trim()) document.querySelector('.grupo:not([hidden]) .tarjetas li:not([hidden]) a')?.click();
});
document.addEventListener('keydown', e => {
  if (e.key !== '/' || e.target === filtro || e.altKey || e.metaKey || e.ctrlKey) return;
  e.preventDefault();
  filtro.focus();
});

let activa = null;
function marcar() {
  const raya = innerHeight * 0.35;
  let aqui = grupos.findLastIndex(g => !g.hidden && g.getBoundingClientRect().top <= raya);
  if (scrollY + innerHeight >= document.documentElement.scrollHeight - 2) aqui = grupos.findLastIndex(g => !g.hidden);
  if (aqui < 0) aqui = grupos.findIndex(g => !g.hidden);
  if (activa === indice[aqui]) return;
  activa?.removeAttribute('aria-current');
  activa = indice[aqui];
  if (!activa) return;
  activa.setAttribute('aria-current', 'true');
  const riel = activa.closest('ul');       // en el teléfono el índice es una fila que se desliza
  if (riel.scrollWidth > riel.clientWidth) riel.scrollTo({left: activa.offsetLeft - 16});
}
addEventListener('scroll', marcar, {passive: true});
addEventListener('resize', marcar);
marcar();

try {
  const sabidas = new Set(JSON.parse(localStorage.getItem('glosario-se') || '[]'));
  for (const t of tarjetas) t.li.classList.toggle('sabida', sabidas.has(t.li.dataset.id));
} catch { /* sin localStorage: solo no salen las ✓ */ }
})();
