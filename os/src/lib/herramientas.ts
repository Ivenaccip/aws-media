// Qué puede hacer cada herramienta para esta persona. La usan Herramientas e Inicio («Mis herramientas»),
// para que los bloqueos sean los mismos en los dos lados:
//   · una página pública (el diccionario) → se abre siempre, en otra pestaña;
//   · sin pantalla todavía → «Próximamente», sin botón;
//   · sin cuenta conectada (visitante) → COI abre su página pública (/coi, 3 al día) y lo demás se abre
//     cuando conecte su cuenta.
// COI ya no espera a la ficha (dueño, 31 dic 2026): con cuenta abre siempre, y sin límite.
import type { Herramienta } from '../data/contenido';
import type { Ruta } from './router';

export type EstadoHerr = { tipo: 'abre'; ruta: Ruta } | { tipo: 'pagina'; url: string } | { tipo: 'pronto' } | { tipo: 'bloqueada'; motivo: string };

export const SIN_CUENTA = 'Se abre cuando conectes tu cuenta';

export function estadoHerr(x: Pick<Herramienta, 'abre' | 'pagina'>, p: { visitante: boolean }): EstadoHerr {
  if (x.pagina && (p.visitante || !x.abre)) return { tipo: 'pagina', url: x.pagina };
  if (!x.abre) return { tipo: 'pronto' };
  if (p.visitante) return { tipo: 'bloqueada', motivo: SIN_CUENTA };
  return { tipo: 'abre', ruta: x.abre };
}
