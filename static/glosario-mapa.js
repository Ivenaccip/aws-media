// /temario · el mapa: bolitas que flotan, líneas curvas y puntitos que las recorren.
//
// Se dibuja en un <canvas>. Un cálculo de fuerzas (como el de d3-force, aquí sin
// librería: son 76 bolitas) decide dónde va cada una; en pantalla, cada bolita llega
// a su lugar jalada por un resorte. Cada una tiene además su profundidad (z): las
// cercanas son más grandes y se mueven más al girar la cámara. Hay dos acomodos: el mapa completo y el de una
// palabra abierta, con ella al centro y las suyas alrededor.
//
// No sabe nada de la hoja ni de la dirección: glosario.js le dice qué abrir con
// abrir(id) y se entera de los toques por alTocar(id).
'use strict';

// La misma condición que en glosario.css: ahí el panel sube desde abajo.
const TELEFONO = matchMedia('(max-width:640px),(max-width:860px) and (max-aspect-ratio:4/3)');

const crearMapa = ({lienzo, palabras, esSabida, alTocar}) => {

const c = lienzo.getContext('2d');
const QUIETO = matchMedia('(prefers-reduced-motion: reduce)').matches;
const limitar = (v, a, b) => Math.max(a, Math.min(b, v));

// ── los colores salen de glosario.css ───────────────────────────────────────

const deHex = h => [1, 3, 5].map(i => parseInt(h.trim().slice(i, i + 2), 16));
const css = ([r, g, b], a = 1) => `rgba(${r | 0},${g | 0},${b | 0},${a})`;
const variable = (el, n) => deHex(getComputedStyle(el).getPropertyValue(n));
const PUNTOS = Array.from({length: 9}, (_, i) => variable(document.documentElement, `--punto-${i}`));
let fondo = variable(document.body, '--mapa'), fondoMeta = fondo;
let tinta = variable(document.body, '--tinta'), tintaMeta = tinta;

// ── las bolitas ─────────────────────────────────────────────────────────────

const nodos = palabras.map((p, i) => ({
  p, id: p.id, texto: p.nombre.toUpperCase(), color: PUNTOS[p.familia],
  x: 0, y: 0, vx: 0, vy: 0, r: 0,             // lo que se ve
  mx: 0, my: 0, mr: 0, casa: [0, 0],          // a dónde va
  z: 0, mz: 0,                                // qué tan cerca está: 1 enfrente, -2 al fondo
  luz: 1, rotulo: 0,                          // qué tan encendida está, y su nombre
  fase: i * 2.4, ritmo: 0.35 + (i * 7 % 10) / 30,
}));
const POR_ID = Object.fromEntries(nodos.map(n => [n.id, n]));
for (const n of nodos) n.junto = new Set();
for (const n of nodos) for (const id of n.p.sigue) { n.junto.add(POR_ID[id]); POR_ID[id].junto.add(n); }
const lineas = nodos.flatMap((a, i) => [...a.junto].filter(b => nodos.indexOf(b) > i).map(b => ({a, b, luz: 0})));
const centralisima = nodos.reduce((a, b) => (b.junto.size * 4 + b.p.veces > a.junto.size * 4 + a.p.veces ? b : a));

let ancho = 0, alto = 0, zona = null, elegida = null, encima = null;
const vista = {x: 0, y: 0, k: 1}, centro = {x: 0, y: 0};

// La cámara: se asoma hacia donde está el puntero y, sola, se mece despacio.
const camara = {x: 0, y: 0}, mira = {x: 0, y: 0};
let foco3d = 800;                              // qué tan lejos está la cámara
const HONDO = 0.26;                            // cuánto mide z = 1, en distancias de cámara
const escalaDe = z => 1 / (1 - z * HONDO);
const revuelto = n => (n.fase * 0.618 + n.p.veces * 0.13) % 1;   // 0 a 1, siempre igual para cada una

const letra = n => (n.id === elegida?.id ? 14 : limitar(n.mr * 0.42 + 5.5, 10, 13));
const ANCHO_LETRA = 0.66;                      // JetBrains Mono: 0.6 em más el espaciado
const cajaDe = (n, conNombre) => {
  const f = letra(n), w = Math.max(n.mr, conNombre ? n.texto.length * f * ANCHO_LETRA / 2 : 0) + 5;
  return {w, arriba: n.mr + (conNombre ? f + 8 : 0) + 4, abajo: n.mr + 5};
};

// Separa las que se enciman, empujando por donde menos estorben.
function separar(grupo, fijo) {
  for (let i = 0; i < grupo.length; i++) for (let j = i + 1; j < grupo.length; j++) {
    const a = grupo[i], b = grupo[j], A = a.caja, B = b.caja;
    const sx = A.w + B.w - Math.abs(a.mx - b.mx);
    if (sx <= 0) continue;
    const sy = a.my < b.my ? a.my + A.abajo - (b.my - B.arriba) : b.my + B.abajo - (a.my - A.arriba);
    if (sy <= 0) continue;
    const pa = a === fijo ? 0 : b === fijo ? 1 : 0.5, pb = 1 - pa;
    if (sx < sy * 1.6) { const s = a.mx < b.mx ? -sx : sx; a.mx += s * pa; b.mx -= s * pb; }
    else { const s = a.my < b.my ? -sy : sy; a.my += s * pa; b.my -= s * pb; }
  }
}
function encerrar(n) {
  // dentro de un óvalo, para que el mapa sea una figura y no se pegue a las orillas
  const fuera = Math.hypot(n.mx / zona.w, n.my / zona.h);
  if (!elegida && fuera > 1) { n.mx /= fuera; n.my /= fuera; }
  n.mx = limitar(n.mx, -zona.w + n.caja.w, zona.w - n.caja.w);
  n.my = limitar(n.my, -zona.h + n.caja.arriba, zona.h - n.caja.abajo);
}

// El mapa completo: una sola figura. Las líneas jalan, las bolitas se empujan y cada
// grupo tira hacia su lado. Es determinista: siempre sale el mismo mapa.
function acomodarTodo() {
  const chico = ancho < 700, escala = limitar(Math.sqrt(zona.w * zona.h) / 380, 0.55, 1.2);
  const anclas = PUNTOS.map((_, f) => {
    const a = [1, 3, 4, 6, 7, 5, 8, 2, 0].indexOf(f) / 9 * 2 * Math.PI - 2.6;
    return [Math.cos(a) * zona.w * 0.42, Math.sin(a) * zona.h * 0.42];
  });
  for (const n of nodos) {
    n.mr = (5 + Math.sqrt(n.p.veces) * 2.7) * escala;
    n.caja = cajaDe(n, !chico);
    const [ax, ay] = anclas[n.p.familia];
    n.mx = ax + Math.cos(n.fase) * 40;
    n.my = ay + Math.sin(n.fase) * 40;
  }
  const VUELTAS = 320, aspecto = zona.w / zona.h;
  for (let v = 0; v < VUELTAS; v++) {
    const fuerza = 1 - v / VUELTAS;
    for (const n of nodos) {
      const [ax, ay] = anclas[n.p.familia];
      n.fx = (ax - n.mx) * 0.07 - n.mx * 0.05;
      n.fy = (ay - n.my) * 0.07 - n.my * 0.05;
    }
    for (const {a, b} of lineas) {
      const dx = b.mx - a.mx, dy = b.my - a.my;
      a.fx += dx * 0.012; a.fy += dy * 0.012; b.fx -= dx * 0.012; b.fy -= dy * 0.012;
    }
    for (let i = 0; i < nodos.length; i++) for (let j = i + 1; j < nodos.length; j++) {
      const a = nodos[i], b = nodos[j], dx = (b.mx - a.mx) / aspecto, dy = b.my - a.my;
      const q = 34 * escala * escala / Math.max(dx * dx + dy * dy, 60);
      a.fx -= dx * q; a.fy -= dy * q; b.fx += dx * q; b.fy += dy * q;
    }
    for (const n of nodos) { n.mx += n.fx * fuerza; n.my += n.fy * fuerza; }
    separar(nodos);
    nodos.forEach(encerrar);
  }
  // se estira hasta llenar su lugar; en el teléfono, sobre todo a lo alto
  for (const [eje, medio] of [['mx', zona.w], ['my', zona.h]]) {
    const v = nodos.map(n => n[eje]), a = Math.min(...v), b = Math.max(...v);
    const f = limitar(medio * 1.84 / (b - a), 1, chico ? 2.6 : 1.2);
    for (const n of nodos) n[eje] = (n[eje] - (a + b) / 2) * f;
  }
  // como un globo: el centro viene hacia uno y las orillas se van al fondo
  for (const n of nodos) {
    const orilla = Math.min(1, Math.hypot(n.mx / zona.w, n.my / zona.h));
    n.mz = (0.75 - 1.4 * orilla * orilla) * 0.55 + (revuelto(n) * 2 - 1) * 0.6;
    n.mr *= escalaDe(n.mz);
    n.caja = cajaDe(n, !chico);
  }
  for (let v = 0; v < 160; v++) { separar(nodos); nodos.forEach(encerrar); }
  for (const n of nodos) n.casa = [n.mx, n.my, n.mr, n.mz];
}

// Una palabra abierta: ella al centro, las suyas alrededor y las demás se apartan.
function acomodarElegida() {
  const e = elegida, suyas = [...e.junto], chico = zona.h < 220;
  const crece = chico ? 1.05 : 1.45, minimo = chico ? 8 : 15;
  for (const n of nodos) {
    const [x, y, r] = n.casa, [ex, ey] = e.casa;
    n.mx = (x - ex * 0.25) * 1.3; n.my = (y - ey * 0.25) * 1.3;
    const plano = r / escalaDe(n.casa[3]);
    if (n === e || e.junto.has(n)) n.mr = Math.max(plano * crece, minimo);
    else { n.mz = -1 - revuelto(n); n.mr = plano * 1.3 * escalaDe(n.mz); }
  }
  e.mx = 0; e.my = 0; e.mz = 0.9; e.mr = Math.max(e.mr, chico ? 12 : 24) * escalaDe(e.mz);
  // conservan el lado por el que venían, pero repartidas en toda la vuelta
  suyas.sort((a, b) => Math.atan2(a.casa[1] - e.casa[1], a.casa[0] - e.casa[0]) - Math.atan2(b.casa[1] - e.casa[1], b.casa[0] - e.casa[0]));
  suyas.forEach((n, i) => {
    const antes = Math.atan2(suyas[0].casa[1] - e.casa[1], suyas[0].casa[0] - e.casa[0]);
    const a = antes + i / suyas.length * 2 * Math.PI, lejos = suyas.length > 5 ? [0.86, 0.56, 0.74][i % 3] : [0.7, 0.54][i % 2];
    n.mx = Math.cos(a) * zona.w * lejos; n.my = Math.sin(a) * zona.h * lejos;
    n.mz = [0.55, -0.5, 0.1][i % 3]; n.mr *= escalaDe(n.mz);
  });
  const grupo = [e, ...suyas];
  for (const n of grupo) n.caja = cajaDe(n, true);
  for (let v = 0; v < 200; v++) {
    separar(grupo, e);
    for (const n of suyas) encerrar(n);
  }
}

function acomodar() {
  vista.x = vista.y = 0; vista.k = 1;
  if (elegida) return acomodarElegida();
  for (const n of nodos) { [n.mx, n.my, n.mr, n.mz] = n.casa; }
}

// ── el tamaño y el hueco que deja la hoja ───────────────────────────────────

let marca = {width: 0};
// 0 detrás del logo, 1 lejos de él: lo que pasa por ahí se desvanece para que se lea.
function despejado(x, y, rx, ry = rx) {
  if (!marca.width) return 1;
  const dx = Math.max(marca.left - x, x - marca.right, 0) - rx, dy = Math.max(marca.top - y, y - marca.bottom, 0) - ry;
  return limitar(Math.max(dx, dy) / 16, 0, 1);
}
function medir() {
  const abierta = Boolean(elegida), telefono = TELEFONO.matches;
  const hoja = document.getElementById('panel').getBoundingClientRect();
  ancho = innerWidth; alto = innerHeight;
  const densidad = Math.min(devicePixelRatio || 1, 2);
  if (lienzo.width !== Math.round(ancho * densidad) || lienzo.height !== Math.round(alto * densidad)) {
    lienzo.width = Math.round(ancho * densidad); lienzo.height = Math.round(alto * densidad);
  }
  c.setTransform(densidad, 0, 0, densidad, 0, 0);
  marca = document.getElementById('marca').getBoundingClientRect();
  const w = abierta && !telefono ? ancho - hoja.width : ancho, h = abierta && telefono ? alto - hoja.height : alto;
  // en el teléfono, lo de abajo es el logo, que va a la orilla de la hoja
  const arriba = telefono ? 74 : 84, abajo = abierta && telefono ? 30 : 80, lado = telefono ? 8 : 28;
  foco3d = Math.max(w, h) * 0.6;
  // con el teclado abierto casi no queda alto: nunca menos que esto, o las cuentas dan NaN
  const libre = Math.max(h - arriba - abajo, 40);
  zona = {w: Math.max(w / 2 - lado, 20), h: libre / 2, cx: w / 2, cy: arriba + libre / 2};
}
function recalcular() {
  const abierta = elegida;
  elegida = null; medir(); acomodarTodo();
  elegida = abierta; medir(); acomodar();
}

// ── pintar ──────────────────────────────────────────────────────────────────

const GRANO = new Image();
GRANO.src = '/glosario-grano.png';
let trama = null;
GRANO.onload = () => { trama = c.createPattern(GRANO, 'repeat'); };

// De su lugar en el mapa a la pantalla. Con la cámara de frente cada bolita cae justo
// donde la puso el acomodo; al girarla, las cercanas y las lejanas se separan.
function proyectar(n) {
  const e0 = escalaDe(n.z), X = n.x / e0, Y = n.y / e0, Z = n.z * HONDO * foco3d;
  const e = foco3d / Math.max(foco3d * 0.4, foco3d - Z - X * camara.x * 0.07 - Y * camara.y * 0.07);
  return {x: (X - Z * camara.x * 0.24) * e, y: (Y - Z * camara.y * 0.24) * e, e: e / e0};
}
function aPantalla(n) {
  const p = proyectar(n);
  return [centro.x + vista.x + p.x * vista.k, centro.y + vista.y + p.y * vista.k];
}
const radio = n => n.r * proyectar(n).e * Math.sqrt(vista.k);

const mezclar = (a, b, u) => a.map((v, i) => v + (b[i] - v) * u);
const BLANCO = [255, 255, 255];
const claro = () => fondo[0] * 0.3 + fondo[1] * 0.59 + fondo[2] * 0.11 > 130;

// Motas de polvo a varias distancias: casi no se ven, pero al moverse dan el espacio.
const POLVO = Array.from({length: 70}, (_, i) => ({
  x: (i * 0.618034) % 1 - 0.5, y: (i * 0.754877) % 1 - 0.5, z: -2.6 + (i * 0.569840) % 1 * 3.6, fase: i * 1.7,
}));
function empolvar(t) {
  for (const m of POLVO) {
    const e = escalaDe(m.z), Z = m.z * HONDO * foco3d * 0.24;
    const x = centro.x + (m.x * ancho * 1.5 + Math.sin(t * 0.09 + m.fase) * 14 - Z * camara.x) * e + vista.x * e * 0.5;
    const y = centro.y + (m.y * alto * 1.6 + Math.cos(t * 0.07 + m.fase) * 14 - Z * camara.y) * e + vista.y * e * 0.5;
    c.fillStyle = css(tinta, 0.1 + 0.07 * (m.z + 2.6));
    c.beginPath(); c.arc(x, y, 0.9 * e * e, 0, 7); c.fill();
  }
}

// Una esfera: su sombra al fondo, la luz desde arriba a la izquierda y el borde oscuro.
// Se dibuja una vez en su propia hojita y se reutiliza: repintar 76 luces y sombras en
// cada cuadro traba los teléfonos. Solo se rehace si cambia de color, foco o tamaño.
function esfera(n, x, y, r, color) {
  const borroso = Math.round(limitar(-n.z - 1, 0, 1) * 20) / 20, alzada = Math.round((0.3 + 0.22 * (n.z + 1)) * 20) / 20;
  const talla = Math.ceil(Math.log(Math.max(r, 2)) / 0.18), sombreada = n.luz > 0.25 && borroso < 0.7;
  const clave = [talla, borroso, alzada, sombreada, Boolean(trama), claro(), ...color.map(v => v >> 2)].join();
  if (n.clave !== clave) { n.clave = clave; dibujarEsfera(n, Math.exp(talla * 0.18), borroso, alzada, sombreada, color); }
  const e = r / n.hojaR, lado = n.hoja.width / n.hojaD * e;
  c.drawImage(n.hoja, x - n.hojaC * e, y - n.hojaC * e, lado, lado);
}
function dibujarEsfera(n, r, borroso, alzada, sombreada, color) {
  const d = Math.min(devicePixelRatio || 1, 2), sr = r * (1.25 + alzada * 0.5), x = r * 1.3 + 1, y = x;
  const sx = x + r * alzada * 0.8 + 3, sy = y + r * alzada * 1.5 + 5;
  n.hoja ||= document.createElement('canvas');
  n.hoja.width = n.hoja.height = Math.ceil((Math.max(sy + sr, x + r * 1.3) + 1) * d);
  n.hojaR = r; n.hojaC = x; n.hojaD = d;
  const h = n.hoja.getContext('2d');
  h.scale(d, d);
  const bola = (px, py, pr, relleno) => { h.fillStyle = relleno; h.beginPath(); h.arc(px, py, pr, 0, 7); h.fill(); };
  if (sombreada) {
    const s = h.createRadialGradient(sx, sy, r * 0.35, sx, sy, sr);
    s.addColorStop(0, css([0, 0, 0], (claro() ? 0.26 : 0.5) * (1 - borroso))); s.addColorStop(1, css([0, 0, 0], 0));
    bola(sx, sy, sr, s);
  }
  const R = r * (1 + borroso * 0.25);
  if (borroso > 0.05) {
    // fuera de foco: sin brillo y con la orilla deshecha
    const g = h.createRadialGradient(x, y, R * (0.85 - borroso * 0.5), x, y, R);
    g.addColorStop(0, css(color)); g.addColorStop(1, css(color, 0));
    bola(x, y, R, g);
  } else {
    const brillo = mezclar(color, BLANCO, 0.12 + 0.4 * n.luz), sombra = color.map((v, i) => v * 0.5 + fondo[i] * 0.08);
    const g = h.createRadialGradient(x - R * 0.36, y - R * 0.42, R * 0.04, x - R * 0.12, y - R * 0.14, R * 1.16);
    g.addColorStop(0, css(brillo)); g.addColorStop(0.38, css(color)); g.addColorStop(0.72, css(mezclar(color, sombra, 0.35))); g.addColorStop(1, css(sombra));
    bola(x, y, R, g);
  }
  if (trama && borroso < 0.3) { bola(x, y, r, trama); bola(x, y, r, trama); }
}

function curva({a, b}, t) {
  const [x1, y1] = aPantalla(a), [x2, y2] = aPantalla(b);
  const dx = x2 - x1, dy = y2 - y1, comba = 0.07 * Math.sin(a.fase + b.fase) + (QUIETO ? 0 : 0.02 * Math.sin(t * 0.7 + a.fase));
  return [x1, y1, (x1 + x2) / 2 - dy * comba, (y1 + y2) / 2 + dx * comba, x2, y2];
}

function pintar(t) {
  c.clearRect(0, 0, ancho, alto);
  const foco = encima || elegida || centralisima;

  empolvar(t);

  for (const l of lineas) {
    if (l.luz < 0.01) continue;
    const [x1, y1, qx, qy, x2, y2] = curva(l, t);
    // la punta cercana va más gruesa y más clara que la lejana
    const ea = escalaDe(l.a.z), eb = escalaDe(l.b.z);
    if (l.luz > 0.3) {
      const g = c.createLinearGradient(x1, y1, x2, y2);
      g.addColorStop(0, css(tinta, Math.min(1, l.luz * ea ** 1.6))); g.addColorStop(1, css(tinta, Math.min(1, l.luz * eb ** 1.6)));
      c.strokeStyle = g;
    } else c.strokeStyle = css(tinta, l.luz * ea * eb);
    c.lineWidth = (ea + eb) / 2 * (l.luz > 0.3 ? 1.25 : 1);
    c.beginPath(); c.moveTo(x1, y1); c.quadraticCurveTo(qx, qy, x2, y2); c.stroke();
    if (QUIETO || l.luz < 0.3) continue;
    c.fillStyle = css(tinta, Math.min(1, l.luz * 1.7));
    const cuantos = 3 + Math.floor((l.a.fase * 3) % 3), haciaA = foco === l.a;
    for (let i = 0; i < cuantos; i++) {
      let u = (t * (0.07 + (i * 5 % 3) * 0.02) + i * 0.37 + l.b.fase) % 1;
      if (haciaA) u = 1 - u;
      const v = 1 - u;
      c.beginPath();
      c.arc(v * v * x1 + 2 * v * u * qx + u * u * x2, v * v * y1 + 2 * v * u * qy + u * u * y2, (1.3 + (i % 3) * 0.45) * (v * ea + u * eb) ** 1.5, 0, 7);
      c.fill();
    }
  }

  // del fondo hacia el frente
  const orden = [...nodos].sort((a, b) => a.z - b.z);
  for (const n of orden) {
    const [x, y] = aPantalla(n), r = radio(n);
    if (r < 0.3) continue;
    c.globalAlpha = n === elegida || elegida?.junto.has(n) ? 1 : despejado(x, y, r);
    if (!c.globalAlpha) continue;
    // la distancia también apaga un poco, como neblina
    esfera(n, x, y, r, mezclar(fondo, n.tono, n.luz * (1 - 0.22 * limitar(-n.z, 0, 1))));
    if (n === elegida || n === encima) {
      c.strokeStyle = css(n.tono); c.lineWidth = 1.2;
      c.beginPath(); c.arc(x, y, r + 4, 0, 7); c.stroke();
    }
    if (esSabida(n.id) && r > 6) {
      c.strokeStyle = css(fondo); c.lineWidth = Math.max(1.6, r * 0.14); c.lineCap = c.lineJoin = 'round';
      c.beginPath(); c.moveTo(x - r * 0.4, y + r * 0.02); c.lineTo(x - r * 0.1, y + r * 0.32); c.lineTo(x + r * 0.42, y - r * 0.28); c.stroke();
    }
  }
  c.globalAlpha = 1;

  // Los nombres: el que no cabe se apaga, empezando por los menos importantes.
  const peso = n => (n === encima ? 1e6 : 0) + (n === elegida ? 1e5 : 0) + (elegida?.junto.has(n) ? 1e4 : 0) + n.p.veces;
  const puestos = [];
  c.textAlign = 'center'; c.lineJoin = 'round';
  for (const n of [...nodos].sort((a, b) => peso(b) - peso(a))) {
    const [nx, y] = aPantalla(n), f = letra(n) * Math.pow(vista.k, 0.2), w = n.texto.length * f * ANCHO_LETRA / 2 + 2, base = y - radio(n) - 6;
    // junto a la orilla, el nombre se corre hacia adentro para leerse completo
    const x = nx > 0 && nx < ancho ? limitar(nx, w + 4, Math.max(w + 4, zona.cx * 2 - w - 4)) : nx;
    const toca = !elegida || n === elegida || n === encima || elegida.junto.has(n);
    const cabe = toca && (elegida || Math.min(despejado(nx, y, radio(n)), despejado(x, base - f / 2, w, f / 2)) > 0.5) && !puestos.some(p => Math.abs(p.x - x) < p.w + w && Math.abs(p.y - base) < (p.f + f) / 2 + 2);
    if (cabe) puestos.push({x, y: base, w, f, id: n.id});
    n.rotulo += ((cabe ? 1 : 0) - n.rotulo) * (QUIETO ? 1 : 0.12);
    if (n.rotulo < 0.02) continue;
    c.font = `500 ${f}px "JetBrains Mono", monospace`;
    c.letterSpacing = `${f * 0.05}px`;
    c.strokeStyle = css(fondo, n.rotulo * 0.75); c.lineWidth = 3.5; c.strokeText(n.texto, x, base);
    c.fillStyle = css(tinta, n.rotulo); c.fillText(n.texto, x, base);
  }
  api.nombres = puestos;
}

// ── mover ───────────────────────────────────────────────────────────────────

let jalada = null, nacio = 0;
function mover(t) {
  nacio ||= t;
  // al nacer salen despacio del centro; en dos segundos ya responden como siempre
  const brio = 0.25 + 0.75 * limitar((t - nacio) / 2, 0, 1);
  const paso = QUIETO ? 1 : 0.07;
  for (const eje of ['x', 'y']) centro[eje] += (zona[`c${eje}`] - centro[eje]) * (QUIETO ? 1 : 0.11);
  fondo = fondo.map((v, i) => v + (fondoMeta[i] - v) * paso);
  tinta = tinta.map((v, i) => v + (tintaMeta[i] - v) * paso);
  const foco = encima || elegida;
  if (!QUIETO) {
    const solo = TELEFONO.matches ? 0.75 : 0.4;       // sin puntero, se mece más
    camara.x += (mira.x + Math.sin(t * 0.32) * solo - camara.x) * 0.05;
    camara.y += (mira.y + Math.cos(t * 0.25) * solo * 0.7 - camara.y) * 0.05;
  }
  for (const n of nodos) {
    // en el mapa completo cada bolita lleva el color de su grupo; con una abierta, todas la tinta
    const tono = elegida ? tintaMeta : n.color;
    n.tono = (n.tono || tono).map((v, i) => v + (tono[i] - v) * paso);
    const luz = !foco || n === foco || foco.junto.has(n) || n === elegida || elegida?.junto.has(n) ? 1 : elegida ? 0.36 : 0.3;
    n.luz += (luz - n.luz) * (QUIETO ? 1 : 0.1);
    n.r += (n.mr * (n === encima ? 1.12 : 1) - n.r) * (QUIETO ? 1 : 0.1 * brio);
    n.z += (n.mz + (n === encima && n !== elegida ? 0.35 : 0) - n.z) * (QUIETO ? 1 : 0.08);
    if (n === jalada) continue;
    let mx = n.mx, my = n.my;
    if (!QUIETO) {
      const vaiven = elegida && luz < 1 ? 7 : 3;
      mx += Math.sin(t * n.ritmo + n.fase) * vaiven;
      my += Math.cos(t * n.ritmo * 0.8 + n.fase * 1.7) * vaiven;
    }
    if (jalada?.junto.has(n)) { mx += (jalada.x - jalada.mx) * 0.35; my += (jalada.y - jalada.my) * 0.35; }
    if (QUIETO) { n.x = mx; n.y = my; continue; }
    n.vx = (n.vx + (mx - n.x) * 0.022 * brio) * 0.82;
    n.vy = (n.vy + (my - n.y) * 0.022 * brio) * 0.82;
    n.x += n.vx; n.y += n.vy;
  }
  for (const l of lineas) {
    const f = encima || elegida || centralisima, suya = l.a === f || l.b === f;
    l.luz += ((suya ? 0.6 : elegida ? 0 : 0.09) - l.luz) * (QUIETO ? 1 : 0.08);
  }
}

// ── tocar, arrastrar y acercarse ────────────────────────────────────────────

const dedos = new Map();
let inicio = null, movio = false, separados = 0;

function cual(px, py) {
  let mejor = null, d = Infinity;
  for (const n of nodos) {
    const [x, y] = aPantalla(n), r = radio(n), cerca = Math.hypot(px - x, py - y) - r;
    const enNombre = n.rotulo > 0.5 && Math.abs(px - x) < n.texto.length * letra(n) * ANCHO_LETRA / 2 && py < y && py > y - r - letra(n) - 9;
    const v = enNombre ? Math.min(cerca, 2) : cerca;
    if (v < 9 && v < d) { d = v; mejor = n; }
  }
  return mejor;
}
function acercar(px, py, factor) {
  const k = limitar(vista.k * factor, 0.7, 5), f = k / vista.k;
  vista.x = px - centro.x - (px - centro.x - vista.x) * f;
  vista.y = py - centro.y - (py - centro.y - vista.y) * f;
  vista.k = k;
}
function senalar(n) {
  encima = n;
  lienzo.classList.toggle('sobre', Boolean(n));
}

// innerWidth y no `ancho`: durante la entrada todavía no se mide, y 0 / 0 congela el mapa
const mirar = e => { mira.x = limitar(e.clientX / innerWidth * 2 - 1, -1, 1); mira.y = limitar(e.clientY / innerHeight * 2 - 1, -1, 1); };
addEventListener('pointermove', e => { if (!jalada) mirar(e); });
document.addEventListener('pointerleave', () => { mira.x = mira.y = 0; });
lienzo.addEventListener('pointerdown', e => {
  dedos.set(e.pointerId, [e.clientX, e.clientY]);
  lienzo.setPointerCapture(e.pointerId);
  if (dedos.size === 1) {
    movio = false;
    inicio = {x: e.clientX, y: e.clientY, vx: vista.x, vy: vista.y, n: cual(e.clientX, e.clientY)};
  } else {
    movio = true; jalada = null; inicio = null;
    const [a, b] = [...dedos.values()];
    separados = Math.hypot(a[0] - b[0], a[1] - b[1]);
  }
});
lienzo.addEventListener('pointermove', e => {
  if (!dedos.has(e.pointerId)) { if (e.pointerType !== 'touch') senalar(cual(e.clientX, e.clientY)); return; }
  dedos.set(e.pointerId, [e.clientX, e.clientY]);
  if (dedos.size === 2) {
    const [a, b] = [...dedos.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
    acercar((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, d / (separados || d));
    separados = d;
    return;
  }
  if (!inicio) return;
  const dx = e.clientX - inicio.x, dy = e.clientY - inicio.y;
  if (!movio && Math.hypot(dx, dy) < 6) return;
  movio = true;
  lienzo.classList.add('jala');
  if (inicio.n) {
    jalada = inicio.n;
    for (let i = 0; i < 4; i++) {
      const [x, y] = aPantalla(jalada);
      jalada.x += (e.clientX - x) / vista.k; jalada.y += (e.clientY - y) / vista.k;
    }
    jalada.vx = jalada.vy = 0;
  } else { vista.x = inicio.vx + dx; vista.y = inicio.vy + dy; }
});
for (const fin of ['pointerup', 'pointercancel']) lienzo.addEventListener(fin, e => {
  const n = inicio?.n;
  dedos.delete(e.pointerId);
  lienzo.classList.remove('jala');
  jalada = null; inicio = null;
  if (e.pointerType === 'touch') mira.x = mira.y = 0;
  if (fin === 'pointerup' && !movio && n) { senalar(null); alTocar(n.id); }
});
lienzo.addEventListener('pointerleave', () => senalar(null));
lienzo.addEventListener('wheel', e => {
  e.preventDefault();
  acercar(e.clientX, e.clientY, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)));
}, {passive: false});

let medida = '';
addEventListener('resize', () => {
  // en el teléfono, la barra del navegador y el teclado cambian solo el alto
  const nueva = TELEFONO.matches ? `${innerWidth}` : `${innerWidth}x${innerHeight}`;
  if (nueva === medida) { medir(); return; }
  medida = nueva;
  recalcular();
});

function cuadro(ms) {
  if (!document.hidden) { mover(ms / 1000); pintar(ms / 1000); }
  requestAnimationFrame(cuadro);
}

const api = {
  nodos, lineas, nombres: [], enPantalla: id => aPantalla(POR_ID[id]),
  abrir(id) {
    elegida = id ? POR_ID[id] : null;
    encima = null;
    fondoMeta = variable(document.body, '--mapa');
    tintaMeta = variable(document.body, '--tinta');
    medir(); acomodar();
  },
  // Dos tiempos: preparar() hace el cálculo pesado y empezar() suelta las bolitas, que
  // nacen al centro y al fondo.
  preparar(id) {
    elegida = id ? POR_ID[id] : null;
    fondo = fondoMeta = variable(document.body, '--mapa');
    tinta = tintaMeta = variable(document.body, '--tinta');
    recalcular();
    Object.assign(centro, {x: zona.cx, y: zona.cy});
    for (const n of nodos) n.z = -2;
  },
  empezar() {
    requestAnimationFrame(cuadro);
  },
};
return api;
};
