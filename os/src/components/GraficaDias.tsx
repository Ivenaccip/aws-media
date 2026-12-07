// La gráfica día a día del panel de administrador (costos de IA): una sola serie
// en columnas, del día 1 al último del mes (UTC). Las especificaciones salen de la
// guía de gráficas: columnas de 24px como máximo con 2px de aire entre ellas,
// esquinas de 4px arriba y rectas en la base, líneas de guía de 1px, un tooltip por
// columna (el valor primero, luego el día) y una tabla oculta para lectores de
// pantalla. El color es `--gold-600` (pasa 3:1 contra la tarjeta blanca).
//
// Teclado: la gráfica toma el foco y las flechas recorren los días (Inicio/Fin van
// al primero y al último).
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

import { diaCorto, diasConEtiqueta, eje, marcaEje, cifraMetrica, type Metrica } from '../lib/admin/formato';
import type { Dia } from '../lib/admin/tipos';

const ALTO = 260;
const M = { izq: 60, der: 4, arr: 14, abj: 28 };
const MAX_BARRA = 24;
const AIRE = 2;
const RADIO = 4;

/** La columna con esquinas redondas arriba y recta en la base. */
function columna(x: number, y: number, w: number, base: number): string {
  const r = Math.min(RADIO, w / 2, base - y);
  return `M${x},${base}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${base}Z`;
}

export function GraficaDias({ dias, metrica, titulo }: { dias: readonly Dia[]; metrica: Metrica; titulo: string }) {
  const caja = useRef<HTMLDivElement>(null);
  const [ancho, setAncho] = useState(640);
  const [sel, setSel] = useState<number | null>(null);

  useEffect(() => {
    const el = caja.current;
    if (!el) return;
    const mide = () => setAncho(Math.max(240, Math.round(el.getBoundingClientRect().width)));
    mide();
    const ro = new ResizeObserver(mide);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const valores = dias.map((d) => d[metrica]);
  const marcas = eje(Math.max(0, ...valores), metrica !== 'usd');
  const tope = marcas[marcas.length - 1]!;
  const plotW = ancho - M.izq - M.der;
  const plotH = ALTO - M.arr - M.abj;
  const base = M.arr + plotH;
  const ranura = plotW / Math.max(1, dias.length);
  const w = Math.max(2, Math.min(MAX_BARRA, ranura - AIRE));
  const y = (v: number) => base - (v / tope) * plotH;
  const centro = (i: number) => M.izq + ranura * i + ranura / 2;
  const etiquetas = new Set(diasConEtiqueta(dias.length, plotW));

  const teclas = (ev: KeyboardEvent) => {
    const ultimo = dias.length - 1;
    const actual = sel ?? ultimo;
    const nuevo = ev.key === 'ArrowLeft' ? actual - 1 : ev.key === 'ArrowRight' ? actual + 1
      : ev.key === 'Home' ? 0 : ev.key === 'End' ? ultimo : null;
    if (nuevo === null) return;
    ev.preventDefault();
    setSel(Math.min(ultimo, Math.max(0, nuevo)));
  };

  const d = sel === null ? null : dias[sel];
  const tipX = sel === null ? 0 : Math.min(ancho - 70, Math.max(70, centro(sel)));

  return (
    <div className="gd" ref={caja}>
      <svg
        width={ancho} height={ALTO} viewBox={`0 0 ${ancho} ${ALTO}`} tabIndex={0} role="img"
        aria-label={`${titulo}. Usa las flechas para recorrer los días.`}
        onKeyDown={teclas} onFocus={() => setSel((s) => s ?? dias.length - 1)} onBlur={() => setSel(null)}
        onPointerLeave={() => setSel(null)}
      >
        {marcas.map((v) => (
          <g key={v}>
            <line className={v === 0 ? 'gd-base' : 'gd-guia'} x1={M.izq} x2={ancho - M.der} y1={y(v)} y2={y(v)} />
            <text x={M.izq - 8} y={y(v)} dy="0.32em" textAnchor="end">{marcaEje(metrica, v)}</text>
          </g>
        ))}
        {dias.map((dia, i) => {
          const v = dia[metrica];
          const x = centro(i) - w / 2;
          return (
            <g key={dia.dia}>
              {v > 0 && <path className={`gd-b${sel === i ? ' on' : ''}`} d={columna(x, Math.min(y(v), base - 1), w, base)} />}
              {etiquetas.has(i + 1) && <text x={centro(i)} y={ALTO - 8} textAnchor="middle">{i + 1}</text>}
              <rect
                className="gd-hit" x={M.izq + ranura * i} y={M.arr} width={ranura} height={plotH}
                onPointerEnter={() => setSel(i)} onPointerMove={() => setSel(i)}
              />
            </g>
          );
        })}
      </svg>
      {d && (
        <div className="gd-tip" style={{ left: tipX, top: Math.min(y(d[metrica]), base) }} aria-hidden>
          <b>{cifraMetrica(metrica, d[metrica])}</b>
          <span>{diaCorto(d.dia)}</span>
        </div>
      )}
      <table className="oculto">
        <caption>{titulo}</caption>
        <thead><tr><th>Día</th><th>Valor</th></tr></thead>
        <tbody>
          {dias.map((dia) => <tr key={dia.dia}><td>{diaCorto(dia.dia)}</td><td>{cifraMetrica(metrica, dia[metrica])}</td></tr>)}
        </tbody>
      </table>
    </div>
  );
}
