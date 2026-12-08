// Geometría del mapa de la temporada (el tablero oscuro del roadmap y del
// rompecabezas): 16 puntos en un lienzo de 1000 × 460, portado del prototipo.

export const ANCHO = 1000;
export const ALTO = 460;

export const NX = (k: number): number => 45 + k * (910 / 15);
export const NY = (k: number): number => 300 + 85 * Math.sin((2 * Math.PI * k) / 8 - Math.PI / 4);

/** Curva suave (Catmull-Rom → Bézier) que pasa por los puntos 0..n. */
export function trazo(n: number): string {
  if (n < 1) return 'M ' + NX(0) + ' ' + NY(0);
  const r = (v: number) => Math.round(v * 10) / 10;
  const P: [number, number][] = [];
  for (let k = 0; k <= n; k++) P.push([NX(k), NY(k)]);
  const p = (i: number): [number, number] => P[Math.max(0, Math.min(P.length - 1, i))] ?? [0, 0];
  let d = 'M ' + r(p(0)[0]) + ' ' + r(p(0)[1]);
  for (let i = 0; i < P.length - 1; i++) {
    const p0 = p(i - 1), p1 = p(i), p2 = p(i + 1), p3 = p(i + 2);
    d += ' C ' + r(p1[0] + (p2[0] - p0[0]) / 6) + ' ' + r(p1[1] + (p2[1] - p0[1]) / 6) +
      ' ' + r(p2[0] - (p3[0] - p1[0]) / 6) + ' ' + r(p2[1] - (p3[1] - p1[1]) / 6) +
      ' ' + r(p2[0]) + ' ' + r(p2[1]);
  }
  return d;
}

/** Semana en curso según los pasos hechos (0..16). */
export const semanaDe = (hechos: number): number => Math.min(4, Math.floor(Math.min(hechos, 15) / 4) + 1);

// ── Piezas del rompecabezas: 4 × 4, con pestañas ──
export const FILAS = 4;
export const COLS = 4;
export const PW = ANCHO / COLS; // 250
export const PH = ALTO / FILAS; // 115

/** +1: la pestaña sale hacia +x/+y; −1: entra. Determinístico. */
const signoV = (r: number, c: number) => ((r * 3 + c * 5) % 2 === 0 ? 1 : -1); // borde vertical entre c y c+1
const signoH = (r: number, c: number) => ((r * 5 + c * 3 + 1) % 2 === 0 ? 1 : -1); // borde horizontal entre r y r+1

/**
 * Un borde de (x0,y0) a (x1,y1). `s` = 0 plano; ±1 pestaña hacia el lado
 * izquierdo/derecho del sentido de avance (normal = rotar 90° a la izquierda).
 */
function borde(x0: number, y0: number, x1: number, y1: number, s: number): string {
  if (!s) return ` L ${x1} ${y1}`;
  const L = Math.hypot(x1 - x0, y1 - y0);
  const ux = (x1 - x0) / L, uy = (y1 - y0) / L;
  const nx = uy * s, ny = -ux * s;
  const c = L / 2, a = 9, b = 15, H = 22;
  const P = (u: number, v: number) => `${Math.round((x0 + ux * u + nx * v) * 10) / 10} ${Math.round((y0 + uy * u + ny * v) * 10) / 10}`;
  return (
    ` L ${P(c - a, 0)}` +
    ` C ${P(c - a + 2, 0.3 * H)} ${P(c - b - 2, 0.4 * H)} ${P(c - b, 0.65 * H)}` +
    ` C ${P(c - b + 1, 0.95 * H)} ${P(c - 0.4 * b, H)} ${P(c, H)}` +
    ` C ${P(c + 0.4 * b, H)} ${P(c + b - 1, 0.95 * H)} ${P(c + b, 0.65 * H)}` +
    ` C ${P(c + b + 2, 0.4 * H)} ${P(c + a - 2, 0.3 * H)} ${P(c + a, 0)}` +
    ` L ${x1} ${y1}`
  );
}

/** Contorno de la pieza i (fila r = i/4, columna c = i%4), en coordenadas del tablero. */
export function pieza(i: number): string {
  const r = Math.floor(i / COLS), c = i % COLS;
  const x0 = c * PW, y0 = r * PH, x1 = x0 + PW, y1 = y0 + PH;
  // Arriba (de izq. a der.): la normal izquierda apunta hacia arriba (−y).
  const top = r === 0 ? 0 : signoH(r - 1, c) === 1 ? -1 : 1;
  // Derecha (de arriba a abajo): la normal izquierda apunta a +x.
  const der = c === COLS - 1 ? 0 : signoV(r, c);
  // Abajo (de der. a izq.): la normal izquierda apunta a +y.
  const abj = r === FILAS - 1 ? 0 : signoH(r, c);
  // Izquierda (de abajo a arriba): la normal izquierda apunta a −x.
  const izq = c === 0 ? 0 : signoV(r, c - 1) === 1 ? -1 : 1;
  return `M ${x0} ${y0}` + borde(x0, y0, x1, y0, top) + borde(x1, y0, x1, y1, der) + borde(x1, y1, x0, y1, abj) + borde(x0, y1, x0, y0, izq) + ' Z';
}
