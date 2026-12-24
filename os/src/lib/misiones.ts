// «Tareas por hacer» de Inicio. Tres salen de datos reales (tu cuenta de Skool, tu roadmap y tu
// primer paso). Las otras cuatro no se pueden ver desde el OS (si te presentaste en Skool, si
// entraste al canal o a una sesión, si canjeaste un beneficio): se marcan cuando picas su botón.
// Hasta el 24 dic 2026 esas cuatro se marcaban solas con los pasos hechos.
import { CAL, SKOOL, WHATSAPP } from '../data/contenido';
import type { Estado } from '../state/store';
import { min } from './ficha';
import type { PasoVista } from './roadmap';
import { ve } from './router';
import { cuando, esDescanso, horaCdmx, type Sesion } from './sesiones';

/** `sola`: se marca con datos reales; las demás, solo cuando la persona pica su botón. */
export interface Mision { k: string; t: string; n: string; d: string; ok: boolean; sola: boolean; cta: string; url?: string; go?: () => void }

export function misiones(e: Estado, ses: Sesion | undefined, ahora: Date, primero: PasoVista | undefined): Mision[] {
  const h = e.armado ? e.hechos : 0;
  const vis = e.plan === 'visitante';
  const base: Omit<Mision, 'ok' | 'sola'>[] = [
    { k: 'conecta', t: 'Conecta tu cuenta de Skool', n: 'tu cuenta de Skool', d: 'Únete en Skool con el mismo correo de aquí: así entras a las clases del Aula.', cta: 'Conectar', url: SKOOL },
    { k: 'roadmap', t: 'Arma tu roadmap', n: 'tu roadmap', d: 'La llama arma tu mapa con tu ficha y el Aula.', cta: 'Armarlo', go: () => ve('cuentanos') },
    { k: 'paso1', t: 'Haz tu primera tarea', n: 'tu primera tarea', d: primero ? `${primero.t} · ${primero.m} min` : 'El primer paso de tu roadmap.', cta: 'Hacerla ahora', go: () => ve('roadmap') },
    { k: 'presenta', t: 'Preséntate en Skool', n: 'tu presentación en Skool', d: 'En Presentación: quién eres y qué quieres construir.', cta: 'Presentarme', url: SKOOL },
    { k: 'whats', t: 'Únete al canal de WhatsApp', n: 'el canal de WhatsApp', d: 'Ahí avisamos de las sesiones y los retos.', cta: 'Unirme', url: WHATSAPP },
    { k: 'sesion', t: 'Entra a tu primera sesión en vivo', n: 'tu primera sesión en vivo', d: ses && !esDescanso(ses) ? `La próxima: ${ses.titulo}, ${min(cuando(ses, ahora))} a las ${horaCdmx(ses)}.` : 'Mira el calendario en Skool.', cta: 'Ver la sesión', url: CAL },
    { k: 'beneficio', t: 'Canjea tu primer beneficio', n: 'tu primer beneficio', d: 'Descuentos en las herramientas de tu temporada.', cta: 'Ver beneficios', go: () => ve('beneficios') },
  ];
  // Las que salen de datos reales. Presentarte, el canal, la sesión y el beneficio no se pueden
  // ver desde aquí: se marcan cuando picas su botón (antes se marcaban solas con los pasos hechos).
  const auto: Record<string, boolean> = { conecta: !vis, roadmap: e.armado, paso1: e.armado && h >= 1 };
  return base.map((m) => {
    const sola = m.k in auto;
    return { ...m, sola, ok: sola ? !!auto[m.k] : !!e.misiones[m.k] };
  });
}
