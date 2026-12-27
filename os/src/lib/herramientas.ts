// Qué puede hacer cada herramienta para esta persona. La usan Herramientas e Inicio («Mis herramientas»),
// para que los bloqueos sean los mismos en los dos lados:
//   · una página pública (el diccionario) → se abre siempre, en otra pestaña;
//   · sin pantalla todavía → «Próximamente», sin botón;
//   · sin cuenta conectada (visitante) → se abre cuando conecte su cuenta;
//   · COI (el premio) sin la ficha terminada → se desbloquea al terminar la ficha.
import type { Herramienta } from '../data/contenido';
import type { Ruta } from './router';

export type EstadoHerr = { tipo: 'abre'; ruta: Ruta } | { tipo: 'pagina'; url: string } | { tipo: 'pronto' } | { tipo: 'bloqueada'; motivo: string };

export const SIN_CUENTA = 'Se abre cuando conectes tu cuenta';
export const SIN_FICHA = 'Se desbloquea al terminar tu ficha';

export function estadoHerr(x: Pick<Herramienta, 'abre' | 'premio' | 'pagina'>, p: { visitante: boolean; armado: boolean }): EstadoHerr {
  if (x.pagina) return { tipo: 'pagina', url: x.pagina };
  if (!x.abre) return { tipo: 'pronto' };
  if (p.visitante) return { tipo: 'bloqueada', motivo: SIN_CUENTA };
  if (x.premio && !p.armado) return { tipo: 'bloqueada', motivo: SIN_FICHA };
  return { tipo: 'abre', ruta: x.abre };
}
