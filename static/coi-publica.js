// /coi · COI para cualquiera. Sin cuenta usa /api/coi/visita (3 al día por dispositivo: los cuenta el
// servidor, con una cookie que este archivo ni ve). Con una sesión guardada usa /api/coi, sin límite.
//
// auth.js solo se carga si hay sesión, y aquí se usa nada más para renovarla: su `fetch` manda al
// login cuando la sesión venció, y en esta página lo que toca es seguir como visitante.
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const pedirReal = window.fetch.bind(window);
  const MAX = 2000, ESPERA_MS = 45000, APARTE = 'coi_aparte';
  const NO_HAY = 'COI no está disponible por ahora. Inténtalo en unos minutos.';
  // los que cierran la entrada hasta la medianoche, y cómo se dice cada uno
  const CIERRAN = {
    agotado: 'Ya usaste tus 3 COI de hoy',
    conexion: 'Se acabaron los COI gratis de tu conexión',
    todas: 'Se acabaron los COI gratis de hoy',
    demasiados_intentos: 'Hoy ya lo intentaste muchas veces',
  };
  const texto = $('texto');
  let conCuenta = false, armando = false, cierre = null, vence = 0, respuesta = null, clave = '', reloj = 0;

  // ── hablar con el servidor ────────────────────────────────────────────────
  async function pedir(ruta, cuerpo) {
    const corte = new AbortController(), t = setTimeout(() => corte.abort(), ESPERA_MS);
    const token = conCuenta && localStorage.getItem('auth_id_token');
    try {
      const r = await pedirReal(ruta, {
        method: cuerpo ? 'POST' : 'GET', signal: corte.signal, cache: 'no-store',
        headers: { ...(cuerpo && { 'Content-Type': 'application/json' }), ...(token && { Authorization: 'Bearer ' + token }) },
        ...(cuerpo && { body: JSON.stringify(cuerpo) }),
      });
      const datos = await r.json().catch(() => null);
      if (r.ok && datos) return { ok: true, datos };
      const d = datos && datos.detail;
      return { ok: false, estado: r.status, ...(d && d.texto ? d : { codigo: '', texto: NO_HAY }) };
    } catch {
      return { ok: false, codigo: '', texto: corte.signal.aborted
        ? 'Tardó demasiado en responder. Inténtalo de nuevo.' : 'No pudimos conectarnos. Revisa tu internet e inténtalo de nuevo.' };
    } finally { clearTimeout(t); }
  }

  // con la sesión vencida se renueva una vez; si no se puede, la persona sigue como visitante
  async function pedirConCuenta(ruta, cuerpo) {
    let r = await pedir(ruta, cuerpo);
    if (r.estado === 401) {
      if (await renovar()) r = await pedir(ruta, cuerpo);
      if (r.estado === 401) { conCuenta = false; await leerEstado(); }
    }
    return r;
  }
  async function renovar() {
    if (!window.auth) {
      const cargado = await new Promise((listo) => {
        const s = document.createElement('script');
        s.src = '/auth.js'; s.onload = () => listo(true); s.onerror = () => listo(false);
        document.head.append(s);
      });
      if (!cargado) return false;
    }
    return window.auth.refrescar();
  }

  // ── lo que se ve ──────────────────────────────────────────────────────────
  function pintar() {
    document.querySelectorAll('[data-ve]').forEach((n) => { n.hidden = (n.dataset.ve === 'cuenta') !== conCuenta; });
    $('forma').hidden = !!cierre;
    $('acabado').hidden = !cierre || armando;
    $('armando').hidden = !armando;
    $('resultado').hidden = !respuesta || armando;
    $('ejemplos').hidden = !!respuesta || armando;
    $('armar').disabled = armando;
    $('armar').textContent = armando ? 'Armando…' : respuesta ? 'Armar otro COI' : 'Armar COI';
    $('letras').textContent = Array.from(texto.value).length + ' / ' + MAX;
    if (cierre) { $('acabado-t').textContent = CIERRAN[cierre]; $('renueva').textContent = seRenuevan(); }
  }
  function seRenuevan() {
    const min = Math.ceil((vence - Date.now()) / 60000), h = Math.floor(min / 60), m = min % 60;
    const faltan = min < 1 ? '' : ': ' + (min === 1 ? 'falta ' : 'faltan ') + [h && h + ' h', m && m + ' min'].filter(Boolean).join(' ');
    return 'Se renuevan a la medianoche, hora de México' + faltan + '.';
  }
  function contar(d) {
    if (d.renueva_en_s) vence = Date.now() + d.renueva_en_s * 1000;
    if (typeof d.quedan !== 'number') return;
    $('quedan').textContent = d.quedan === 1 ? 'Te queda 1 de ' + d.tope + ' hoy' : 'Te quedan ' + d.quedan + ' de ' + d.tope + ' hoy';
    [...$('fichas').children].forEach((f, i) => f.classList.toggle('usada', i >= d.quedan));
    cierre = d.quedan > 0 ? null : 'agotado';
  }
  async function leerEstado() {
    const r = conCuenta ? await pedirConCuenta('/api/coi/estado') : await pedir('/api/coi/visita');
    if (r.ok) { if (conCuenta) cierre = null; contar(r.datos); }
    pintar();
  }

  function bloques({ coi, idioma }) {
    if (!coi.estructura_ok) return [['', coi.completo.trim()]];
    const t = idioma === 'en' ? ['#CONTEXT', '#OBJECTIVE', '#INSTRUCTIONS'] : ['#CONTEXTO', '#OBJETIVO', '#INSTRUCCIONES'];
    return [coi.contexto, coi.objetivo, coi.instrucciones].map((x, i) => [t[i], (x || '').trim()]);
  }
  const enTexto = (r) => bloques(r).map(([t, x]) => (t ? t + '\n' + x : x)).join('\n\n');
  function ensenar(r) {
    respuesta = r;
    clave = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
    $('hoja').replaceChildren(...bloques(r).map(([t, x]) => {
      const caja = document.createElement('div'), cuerpo = document.createElement('span');
      if (t) { const b = document.createElement('b'); b.textContent = t; caja.append(b); }
      cuerpo.textContent = x.replace(/\*\*/g, '');
      caja.append(cuerpo);
      return caja;
    }));
    $('guardar').disabled = false;
    $('guardar').textContent = 'Guardar en mi Biblioteca';
    $('copiar').textContent = 'Copiar todo';
    $('aviso-guardar').textContent = '';
  }

  // ── lo que hace la persona ────────────────────────────────────────────────
  $('forma').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (armando) return;
    const pide = texto.value.trim();
    if (!pide) { $('aviso').textContent = 'Escribe qué necesitas para armar tu COI.'; texto.focus(); return; }
    armando = true;
    $('aviso').textContent = '';
    pintar();
    const r = conCuenta ? await pedirConCuenta('/api/coi', { texto: pide }) : await pedir('/api/coi/visita', { texto: pide });
    armando = false;
    if (r.ok) { ensenar(r.datos); contar(r.datos); }
    else if (r.estado === 401) $('aviso').textContent = 'Tu sesión terminó. Entra otra vez, o ármalo sin cuenta.';
    else {
      contar(r);
      if (!conCuenta && r.codigo in CIERRAN) cierre = r.codigo;
      $('aviso').textContent = r.texto;
    }
    pintar();
    if (r.ok) $('resultado-t').focus();
    else if (cierre) $('acabado').scrollIntoView({ block: 'nearest' });
  });

  texto.addEventListener('input', () => { $('aviso').textContent = ''; pintar(); });
  texto.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); $('forma').requestSubmit(); } });
  $('ejemplos').addEventListener('click', (ev) => {
    const b = ev.target.closest('button');
    if (!b) return;
    texto.value = b.textContent;
    $('aviso').textContent = '';
    pintar();
    texto.focus();
  });

  $('copiar').addEventListener('click', async () => {
    let dice = 'Copiado';
    try { await navigator.clipboard.writeText(enTexto(respuesta)); }
    catch { dice = 'Selecciónalo y cópialo'; }
    $('copiar').textContent = dice;
    clearTimeout(reloj);
    reloj = setTimeout(() => { $('copiar').textContent = 'Copiar todo'; }, 2000);
  });

  $('guardar').addEventListener('click', async () => {
    const b = $('guardar'), { coi } = respuesta;
    b.disabled = true;
    b.textContent = 'Guardando…';
    $('aviso-guardar').textContent = '';
    const frase = (coi.objetivo || coi.completo).replace(/\*\*/g, '').replace(/^[\s#*_>-]+/, '').split('\n')[0].trim();
    const letras = Array.from(frase), titulo = letras.length > 80 ? letras.slice(0, 79).join('').trimEnd() + '…' : frase;
    const r = await pedirConCuenta('/api/biblioteca/mios', {
      titulo: titulo || 'Mi COI', prompt: enTexto(respuesta), para_que: '', categoria: 'guion', etiquetas: [], origen: 'coi', clave });
    b.disabled = r.ok;
    b.textContent = r.ok ? 'Guardado en tu Biblioteca' : 'Guardar en mi Biblioteca';
    if (!r.ok) $('aviso-guardar').textContent = r.estado === 401 ? 'Tu sesión terminó. Entra otra vez para guardarlo.' : r.texto;
  });

  // al ir a entrar, lo escrito y el COI esperan en esta pestaña y vuelven con la persona
  document.querySelectorAll('[data-entrar]').forEach((a) => a.addEventListener('click', () => {
    try { sessionStorage.setItem(APARTE, JSON.stringify({ texto: texto.value, respuesta })); } catch { /* sin sitio: solo se pierde lo escrito */ }
  }));
  function recuperar() {
    try {
      const a = JSON.parse(sessionStorage.getItem(APARTE) || 'null');
      sessionStorage.removeItem(APARTE);
      if (!a) return;
      texto.value = a.texto || '';
      if (a.respuesta) ensenar(a.respuesta);
    } catch { /* lo guardado no se puede leer: se empieza de cero */ }
  }

  // la cuenta atrás: cada medio minuto, y al llegar a cero (o al volver a la pestaña) se pregunta
  setInterval(() => { if (!cierre) return; if (Date.now() >= vence) leerEstado(); else pintar(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && cierre && Date.now() >= vence) leerEstado(); });

  try { conCuenta = !!(localStorage.getItem('auth_id_token') || localStorage.getItem('auth_refresh_token')); } catch { /* sin localStorage: visitante */ }
  recuperar();
  pintar();
  leerEstado();
})();
