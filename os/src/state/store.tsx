// Estado de la demo: React context + localStorage. Sin back: cuando llegue la
// lógica, cada `set` de aquí se cambia por su llamada real.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { CAMINO_INICIAL, idCamino } from '../data/contenido';
import { lee } from '../lib/ficha';

export type Plan = 'mensual' | 'anual' | 'visitante';
/** normal · enfría (12 días sin avanzar) · sinia (la IA no contesta al armar) */
export type Caso = 'normal' | 'enfria' | 'sinia';

export interface Estado {
  /** Hay sesión abierta. Al salir se apaga; el avance se queda guardado. */
  sesion: boolean;
  nombre: string;
  correo: string;
  plan: Plan;
  caso: Caso;
  /** Lo que escribió en «Cuéntanos». */
  texto: string;
  para: string[];
  nivel: string;
  busca: string;
  /** Id del camino (`caminos.json`), no su lugar en la lista. */
  camino: string;
  /** Horas a la semana (1..HORAS_MAX). */
  horas: number;
  /** El roadmap ya está armado. */
  armado: boolean;
  /** Versión sencilla (la IA no contestó). */
  sencillo: boolean;
  /** Pasos hechos, 0..16. */
  hechos: number;
  misiones: Record<string, boolean>;
  cerrados: Record<string, boolean>;
}

// v4.1: el paso 2 ya no llega marcado; con otra clave nadie arrastra
// respuestas marcadas de la versión anterior.
const CLAVE = 'irremplazables-os-v4.1';
/** Tope del control de horas a la semana. */
export const HORAS_MAX = 12;

export const INICIAL: Estado = {
  sesion: false,
  nombre: 'Mariana López',
  correo: 'ma••••@gmail.com',
  plan: 'mensual',
  caso: 'normal',
  texto: '',
  para: [],
  nivel: '',
  busca: '',
  camino: CAMINO_INICIAL,
  horas: 3,
  armado: false,
  sencillo: false,
  hechos: 0,
  misiones: {},
  cerrados: {},
};

function cargar(): Estado {
  try {
    const crudo = window.localStorage.getItem(CLAVE);
    if (crudo) {
      const e = { ...INICIAL, ...(JSON.parse(crudo) as Partial<Estado>) };
      // hasta el 12 dic 2026 se guardaba el número del camino
      return { ...e, camino: idCamino(e.camino) };
    }
  } catch {
    /* localStorage bloqueado: seguimos con el inicial */
  }
  return INICIAL;
}

/** Lo que pasa al terminar «Cuéntanos»: guarda el texto y las horas que dijo.
 *  Las tres preguntas del paso 2 NO se marcan: las elige la persona. */
export function desdeTexto(texto: string): Partial<Estado> {
  const h = lee(texto).horas;
  return { texto, horas: h ? Math.max(1, Math.min(HORAS_MAX, Math.round(h))) : 3 };
}

interface Ctx {
  e: Estado;
  set: (p: Partial<Estado> | ((e: Estado) => Partial<Estado>)) => void;
  reinicia: () => void;
  avisa: (msg: string) => void;
  tost: string;
}
const OS = createContext<Ctx | null>(null);

export function ProveedorOS({ children }: { children: ReactNode }) {
  const [e, setE] = useState<Estado>(cargar);
  const [tost, setTost] = useState('');
  const reloj = useRef<number | undefined>(undefined);

  useEffect(() => {
    try {
      window.localStorage.setItem(CLAVE, JSON.stringify(e));
    } catch {
      /* sin persistencia */
    }
  }, [e]);

  const set = useCallback<Ctx['set']>((p) => setE((prev) => ({ ...prev, ...(typeof p === 'function' ? p(prev) : p) })), []);
  const reinicia = useCallback(() => setE(INICIAL), []);
  const avisa = useCallback((msg: string) => {
    setTost(msg);
    window.clearTimeout(reloj.current);
    reloj.current = window.setTimeout(() => setTost(''), 3200);
  }, []);

  const valor = useMemo(() => ({ e, set, reinicia, avisa, tost }), [e, set, reinicia, avisa, tost]);
  return <OS.Provider value={valor}>{children}</OS.Provider>;
}

export function useOS(): Ctx {
  const c = useContext(OS);
  if (!c) throw new Error('useOS fuera de <ProveedorOS>');
  return c;
}

/** Datos derivados que usan varias pantallas. */
export const pila = (e: Estado): string => e.nombre.trim().split(/\s+/)[0] ?? '';
export const planTxt = (p: Plan): string => (p === 'anual' ? 'Plan anual' : p === 'mensual' ? 'Plan mensual' : 'Cuenta nueva');
export const ritmoTxt = (h: number): string => h + (h === 1 ? ' hora' : ' horas') + ' a la semana';
/** Tu enlace de «Invita y gana» (vive en el menú de tu cuenta). */
export const enlaceInvita = (e: Estado): string =>
  'irremplazables.com/r/' + e.nombre.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().split(/\s+/).join('-');
