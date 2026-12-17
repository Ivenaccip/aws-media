// Suspender y reactivar la cuenta de un miembro desde el panel (server/miembros_admin_api.py).
// El panel solo LEE en /api/admin/panel; lo que escribe va aparte, en /api/admin/miembros.
// El correo va en el cuerpo, nunca en la ruta. Nadie se suspende solo: lo decide el admin
// con un botón y una confirmación.
import { pedirApi } from './clases';

export const BASE_MIEMBROS = '/api/admin/miembros';

export type Accion = 'suspender' | 'reactivar';

export interface RespuestaAccion {
  estado: 'suspendida' | 'activa';
  /** false: Cognito sí cambió, pero esa persona no tiene fila en `miembros` (el panel no la marca). */
  anotado: boolean;
}

export const cambiarCuenta = (accion: Accion, correo: string) =>
  pedirApi<RespuestaAccion>(`${BASE_MIEMBROS}/${accion}`, { cuerpo: { correo } });

/** Lo que pregunta y lo que explica la confirmación de cada acción. */
export const CONFIRMA: Record<Accion, { pregunta: (nombre: string) => string; explica: string; boton: string; enCurso: string; listo: (nombre: string) => string }> = {
  suspender: {
    pregunta: (n) => `¿Suspender la cuenta de ${n}?`,
    explica: 'Ya no podrá entrar a la plataforma y se cierran sus sesiones abiertas. No se borra nada: puedes reactivarla cuando quieras.',
    boton: 'Suspender',
    enCurso: 'Suspendiendo…',
    listo: (n) => `La cuenta de ${n} quedó suspendida.`,
  },
  reactivar: {
    pregunta: (n) => `¿Reactivar la cuenta de ${n}?`,
    explica: 'Podrá volver a entrar con su misma contraseña.',
    boton: 'Reactivar',
    enCurso: 'Reactivando…',
    listo: (n) => `La cuenta de ${n} está activa otra vez.`,
  },
};

/** Qué acción le toca a un miembro en la lista, si alguna. */
export function accionDe(m: { tiene_cuenta: boolean; suspendido_en: string | null; baja: boolean }): Accion | null {
  if (!m.tiene_cuenta) return null;
  if (m.suspendido_en) return 'reactivar';
  return m.baja ? 'suspender' : null;
}
