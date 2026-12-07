// Cómo enseña el panel los números, las fechas y los estados. Puro: se prueba
// sin navegador (formato.test.ts).
import type { Tono } from '../../components/ui';
import type { Envio, Miembro } from './tipos';

/** La zona del dueño: las horas del panel son «hora centro». */
export const ZONA = 'America/Mexico_City';
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const MESES_LARGOS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

/** «$0.0045 dólares»: los precios del repo se escriben así, nunca «centavos». */
export function dolares(usd: number): string {
  const cifra = usd.toLocaleString('en-US', { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  return `$${cifra} dólares`;
}

/** «2026-12-07 18:00:00.000000» (texto UTC del servidor) → Date. Inválido → null. */
export function deUtc(texto: string | null | undefined): Date | null {
  if (!texto) return null;
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?/.exec(texto.trim());
  if (!m) return null;
  const ms = (m[3] ?? '').padEnd(3, '0').slice(0, 3);
  const d = new Date(`${m[1]}T${m[2]}.${ms}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

function partes(d: Date): Record<string, string> {
  const f = new Intl.DateTimeFormat('en-US', {
    timeZone: ZONA, year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  return Object.fromEntries(f.formatToParts(d).map((p) => [p.type, p.value]));
}

/** «7 dic 2026, 12:00» en hora centro. Sin fecha: «—». */
export function fechaHora(texto: string | null | undefined): string {
  const d = deUtc(texto);
  if (!d) return '—';
  const p = partes(d);
  return `${Number(p.day)} ${MESES[Number(p.month) - 1]} ${p.year}, ${p.hour}:${p.minute}`;
}

/**
 * «1 oct 2026»: solo el día, tal como viene (sin pasarlo a hora centro). Es para
 * fechas sin hora, como el ingreso del export de Skool: la medianoche UTC en
 * hora centro caería en el día anterior.
 */
export function dia(texto: string | null | undefined): string {
  const d = deUtc(texto);
  if (!d) return '—';
  return `${d.getUTCDate()} ${MESES[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

/** «2026-12» → «diciembre 2026». */
export function nombreMes(mes: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(mes);
  const i = m ? Number(m[2]) - 1 : -1;
  return m && i >= 0 && i < 12 ? `${MESES_LARGOS[i]} ${m[1]}` : mes;
}

/** Cómo se llama una herramienta del contador en pantalla: «coi» → «COI», «copia_estilos» → «Copia estilos». */
const NOMBRES_HERRAMIENTA: Readonly<Record<string, string>> = { coi: 'COI' };
export function nombreHerramienta(h: string): string {
  const fijo = NOMBRES_HERRAMIENTA[h];
  if (fijo) return fijo;
  const s = h.replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Los últimos `n` meses en UTC (como factura el proveedor), del actual hacia atrás. */
export function mesesRecientes(ahora: Date, n = 12): string[] {
  const out: string[] = [];
  let y = ahora.getUTCFullYear();
  let mo = ahora.getUTCMonth();
  for (let i = 0; i < n; i++) {
    out.push(`${y}-${String(mo + 1).padStart(2, '0')}`);
    mo -= 1;
    if (mo < 0) {
      mo = 11;
      y -= 1;
    }
  }
  return out;
}

export const ORIGEN: Record<Envio['origen'], string> = {
  bot: 'El bot',
  pagina: 'Página /acceso',
  manual: 'Manual (consola)',
  historial: 'Historial',
};

/** Cómo se lee el resultado de un envío. */
export function resultado(r: string): { texto: string; tono: Tono } {
  if (r === 'enviado') return { texto: 'Enviado', tono: 'success' };
  if (r === 'enviando') return { texto: 'Enviándose', tono: 'warning' };
  if (r === 'ensayo') return { texto: 'Ensayo', tono: 'line' };
  if (r.startsWith('fallo')) {
    const codigo = r.split(':', 2)[1];
    return { texto: codigo ? `Falló · ${codigo}` : 'Falló', tono: 'warning' };
  }
  return { texto: r, tono: 'neutral' };
}

/** El estado de un miembro respecto al export de Skool. */
export function estadoMiembro(m: Pick<Miembro, 'estado' | 'en_export'>): { texto: string; tono: Tono } {
  if (!m.estado) return { texto: 'Sin export', tono: 'line' };
  if (!m.en_export) return { texto: 'Ya no está en el export', tono: 'line' };
  if (m.estado === 'revisar') return { texto: 'Por revisar', tono: 'warning' };
  if (m.estado === 'excluido') return { texto: 'Excluido', tono: 'neutral' };
  return { texto: 'En el export', tono: 'success' };
}

export type Filtro = 'export' | 'sin_cuenta' | 'nunca' | 'revisar' | 'fuera' | 'todos';

export const FILTROS: readonly (readonly [Filtro, string])[] = [
  ['export', 'En el export'],
  ['sin_cuenta', 'Sin cuenta'],
  ['nunca', 'Nunca invitados'],
  ['revisar', 'Por revisar'],
  ['fuera', 'Fuera del export'],
  ['todos', 'Todos'],
];

/** Sin acentos ni mayúsculas, para buscar «maria» y encontrar «María». */
export function normal(t: string): string {
  return t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

/**
 * Los mismos cortes que el resumen del servidor (pipeline/dynamo/panel.py):
 * «sin cuenta», «nunca invitados» y «por revisar» cuentan solo a los del export
 * vigente; «nunca invitados» deja fuera a los excluidos.
 */
export function filtrar(lista: readonly Miembro[], filtro: Filtro, busca = ''): Miembro[] {
  const q = normal(busca);
  return lista.filter((m) => {
    const pasa = (() => {
      switch (filtro) {
        case 'export': return m.en_export;
        case 'sin_cuenta': return m.en_export && !m.tiene_cuenta;
        case 'nunca': return m.en_export && !m.tiene_cuenta && m.enviados === 0 && m.estado !== 'excluido';
        case 'revisar': return m.en_export && m.estado === 'revisar';
        case 'fuera': return !m.en_export;
        case 'todos': return true;
      }
    })();
    return pasa && (!q || normal(m.correo).includes(q) || normal(m.nombre ?? '').includes(q));
  });
}

/** «Tope 0 · apagado» → lo que el panel dice del modo. */
export function modo(m: string): { texto: string; tono: Tono } {
  if (m === 'activo') return { texto: 'Activo · manda correos reales', tono: 'success' };
  if (m === 'ensayo') return { texto: 'Ensayo · anota sin mandar', tono: 'soft' };
  return { texto: 'Apagado', tono: 'neutral' };
}

// ─────────────────────────────────────────── la gráfica de costos por día

/** Las cuatro cifras de costos: cada una se puede ver día a día. */
export type Metrica = 'usd' | 'llamadas' | 'miembros' | 'sin_precio';

export const METRICAS: Record<Metrica, { cifra: string; grafica: string }> = {
  usd: { cifra: 'Gasto', grafica: 'Gasto por día' },
  llamadas: { cifra: 'Llamadas', grafica: 'Llamadas por día' },
  miembros: { cifra: 'Miembros que usaron IA', grafica: 'Miembros que usaron IA por día' },
  sin_precio: { cifra: 'Sin tarifa', grafica: 'Llamadas sin tarifa por día' },
};

/** Una cifra completa: dólares con «dólares», lo demás como conteo. */
export function cifraMetrica(m: Metrica, v: number): string {
  return m === 'usd' ? dolares(v) : v.toLocaleString('en-US');
}

/** La marca del eje: «$0.005» (sin «dólares», cabe junto a la gráfica), «1,200». */
export function marcaEje(m: Metrica, v: number): string {
  if (m !== 'usd') return v.toLocaleString('en-US');
  return `$${v.toLocaleString('en-US', { maximumFractionDigits: 4 })}`;
}

/**
 * Las marcas redondas del eje vertical, de 0 al tope, unas `cuantas`: pasos de 1, 2, 2.5 o
 * 5 por potencia de 10. Los conteos van en enteros. Sin datos, un eje mínimo para que la
 * línea base no quede sola.
 */
export function eje(max: number, entero: boolean, cuantas = 4): number[] {
  if (!(max > 0)) return entero ? [0, 1] : [0, 0.001];
  const crudo = max / cuantas;
  const mag = 10 ** Math.floor(Math.log10(crudo));
  const n = crudo / mag;
  let paso = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  if (entero && !Number.isInteger(paso)) paso = Math.ceil(paso);
  const tope = Math.ceil(max / paso - 1e-9) * paso;
  const marcas: number[] = [];
  for (let i = 0; i * paso <= tope + paso * 1e-9; i++) marcas.push(Number((i * paso).toFixed(10)));
  return marcas;
}

/** «2026-12-07» → «7 dic». */
export function diaCorto(dia: string): string {
  const m = /^\d{4}-(\d{2})-(\d{2})$/.exec(dia);
  return m ? `${Number(m[2])} ${MESES[Number(m[1]) - 1]}` : dia;
}

/** Qué días llevan su número bajo el eje: el 1 y cada 5 (cada 10 si el ancho no da). */
export function diasConEtiqueta(total: number, anchoPx: number): number[] {
  const cada = anchoPx / total < 14 ? 10 : 5;
  const out = [1];
  for (let n = cada; n <= total; n += cada) out.push(n);
  return out;
}
