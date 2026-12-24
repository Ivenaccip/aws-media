// Estado del OS: React context + localStorage. Con un API detrás y sesión de Cognito (OS·40),
// la ficha y el avance se guardan además en el API (OS·44, lib/avance.ts): se traen al abrir la
// sesión y se suben cuando cambian. Sin API (el OS solo con Vite) sigue siendo la demo de siempre.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { CAMINO_INICIAL, idCamino } from '../data/contenido';
import { aAvance, deAvance, guardarAvance, huella, junta, leerAvance, sella, SELLO, type Avance, type Guardado } from '../lib/avance';
import { lee } from '../lib/ficha';
import { ve, type Ruta } from '../lib/router';
import { borrarTokens, config, correoDeSesion, haySesion, mantener, refrescar } from '../lib/sesion';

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
  // los pasos de quien empieza ya cuentan en el roadmap real (lib/avance.ts, SELLO)
  cerrados: { [SELLO]: true },
};

function cargar(): Estado {
  try {
    const crudo = window.localStorage.getItem(CLAVE);
    if (crudo) {
      const e = { ...INICIAL, ...(JSON.parse(crudo) as Partial<Estado>) };
      // hasta el 12 dic 2026 se guardaba el número del camino; los pasos marcados en la
      // repostería de muestra (sin SELLO) vuelven a 0
      return sella({ ...e, camino: idCamino(e.camino) });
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
  /** OS·40: ya hay tokens guardados. Abre la sesión, trae el avance y dice a dónde ir. */
  abrir: (nombre: string) => Promise<Ruta>;
  /** Cierra la sesión: borra los tokens de este navegador. El avance queda guardado. */
  cerrar: () => void;
}
const OS = createContext<Ctx | null>(null);

/** Cuánto espera para subir un cambio (se juntan los clics seguidos en una sola llamada). */
const ESPERA_GUARDAR_MS = 1200;
/** Reintentos cuando el API no pudo (sin_cuenta justo después del primer login, 503…). */
const REINTENTOS_MS = [5_000, 15_000, 30_000, 60_000];

interface Nube {
  /** Hay API y sesión: el avance se sincroniza. */
  activa: boolean;
  /** La última versión que dio el API (null: todavía no se pudo leer). */
  version: number | null;
  /** Huella de lo último que tiene el API: si el estado da otra, hay que subir. */
  subido: string;
  /** Hay una llamada en vuelo o un reintento esperando: no se manda otra. */
  ocupado: boolean;
  fallas: number;
  avisado: boolean;
  /** Ya se renovó el token por un 401 y no ha habido un 200 desde entonces: otro 401 es salir. */
  renovado: boolean;
  reloj?: number;
  reintento?: number;
}

const nubeNueva = (activa = false): Nube => ({ activa, version: null, subido: '', ocupado: false, fallas: 0, avisado: false, renovado: false });

/** El estado con lo guardado en el API encima, sin perder progreso de este navegador. */
const conGuardado = (e: Estado, guardado: Avance): Estado => ({ ...e, ...deAvance(junta(guardado, aAvance(e))) });

/** El plan que dice el API (el del export de Skool) manda sobre el del navegador. Si no dice
 *  ninguno (un API viejo, o la fila no trae plan), se queda el que había. */
export const conPlan = (e: Estado, g: Pick<Guardado, 'plan'>): Estado =>
  (g.plan === 'anual' || g.plan === 'mensual') && g.plan !== e.plan ? { ...e, plan: g.plan } : e;

export function ProveedorOS({ children }: { children: ReactNode }) {
  const [e, setE] = useState<Estado>(cargar);
  const [tost, setTost] = useState('');
  const [pulso, setPulso] = useState(0);
  const reloj = useRef<number | undefined>(undefined);
  const actual = useRef(e);
  actual.current = e;
  // una por sesión: al cerrar o abrir otra se cambia, y lo que estaba en vuelo ya no escribe
  const nube = useRef<Nube>(nubeNueva());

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

  const pararNube = useCallback((activa = false) => {
    const n = nube.current;
    window.clearTimeout(n.reloj);
    window.clearTimeout(n.reintento);
    nube.current = nubeNueva(activa);
    return nube.current;
  }, []);

  const cerrar = useCallback(() => {
    pararNube();
    borrarTokens();
    setE((p) => ({ ...p, sesion: false }));
  }, [pararNube]);

  /** La sesión venció y no se pudo renovar: de vuelta a Entrar. */
  const vencida = useCallback(() => {
    cerrar();
    ve('entrar');
    avisa('Tu sesión venció. Entra otra vez: tu avance quedó guardado.');
  }, [cerrar, avisa]);

  /** Un 401: renueva el token una vez y vuelve a intentar; si ya se renovó y sigue el 401, a Entrar. */
  const renovar = useCallback(
    async (n: Nube): Promise<boolean> => {
      if (!n.renovado) {
        n.renovado = true;
        if ((await refrescar()) && nube.current === n) return true;
      }
      if (nube.current === n) vencida();
      return false;
    },
    [vencida],
  );

  /** Algo falló: lo dice una sola vez y vuelve a intentar más tarde. */
  const reintentar = useCallback(
    (n: Nube, texto: string) => {
      if (!n.avisado) {
        n.avisado = true;
        avisa(texto);
      }
      n.ocupado = true;
      window.clearTimeout(n.reintento);
      n.reintento = window.setTimeout(() => {
        n.ocupado = false;
        setPulso((x) => x + 1);
      }, REINTENTOS_MS[Math.min(n.fallas, REINTENTOS_MS.length - 1)]);
      n.fallas += 1;
    },
    [avisa],
  );

  /** Lee el avance del API y lo pone encima del estado. */
  const traer = useCallback(
    async (n: Nube): Promise<void> => {
      n.ocupado = true;
      const r = await leerAvance();
      if (nube.current !== n) return;
      n.ocupado = false;
      if (r.tipo === 'sin_api') return void pararNube();
      if (r.tipo === 'sin_sesion') return void ((await renovar(n)) && traer(n));
      if (r.tipo !== 'ok') return reintentar(n, r.tipo === 'error' ? r.texto : 'No pudimos leer tu avance. Lo intentamos de nuevo en un momento.');
      n.version = r.datos.version;
      n.fallas = 0;
      n.renovado = false;
      const guardado = r.datos.avance;
      n.subido = guardado ? huella(guardado) : '';
      const { datos } = r;
      setE((p) => conPlan(guardado ? conGuardado(p, guardado) : p, datos));
      setPulso((x) => x + 1);
    },
    [pararNube, reintentar, renovar],
  );

  /** Sube el avance. Un 409 junta lo de los dos equipos y vuelve a subir. */
  const subir = useCallback(
    async (n: Nube): Promise<void> => {
      if (!n.activa || n.version === null || n.ocupado) return;
      const a = aAvance(actual.current);
      const h = huella(a);
      if (h === n.subido) return;
      n.ocupado = true;
      const r = await guardarAvance(n.version, a);
      if (nube.current !== n) return;
      n.ocupado = false;
      switch (r.tipo) {
        case 'ok':
          n.version = r.datos.version;
          n.subido = h;
          n.fallas = 0;
          n.avisado = false;
          n.renovado = false;
          break;
        case 'vieja': {
          n.version = r.actual.version;
          const guardado = r.actual.avance;
          n.subido = guardado ? huella(guardado) : '';
          // lo de este equipo manda (lo acaban de cambiar); los pasos y marcas de los dos se quedan
          if (guardado) setE((p) => ({ ...p, ...deAvance(junta(aAvance(p), guardado)) }));
          break;
        }
        case 'sin_sesion':
          if (!(await renovar(n))) return;
          break;
        case 'sin_api':
          return void pararNube();
        case 'error':
          return reintentar(n, r.texto);
      }
      // lo que cambió mientras estaba en vuelo se sube en la siguiente vuelta
      setPulso((x) => x + 1);
    },
    [pararNube, reintentar, renovar],
  );

  // al cambiar el estado (o al pedirlo `pulso`): si ya no es lo que tiene el API, se sube
  useEffect(() => {
    const n = nube.current;
    if (!n.activa || !e.sesion || n.ocupado) return;
    if (n.version === null) {
      void traer(n);
      return;
    }
    if (huella(aAvance(e)) === n.subido) return;
    window.clearTimeout(n.reloj);
    n.reloj = window.setTimeout(() => void subir(n), ESPERA_GUARDAR_MS);
  }, [e, pulso, traer, subir]);

  // al arrancar: con API de verdad, la sesión es la de Cognito, no la de la demo
  useEffect(() => {
    let vivo = true;
    let parar: (() => void) | undefined;
    void config().then((c) => {
      if (!vivo || !c?.activo) return;
      parar = mantener();
      const correo = correoDeSesion();
      const yo = actual.current;
      if (!haySesion() || !correo || yo.correo !== correo) {
        // sin tokens, o los tokens son de otra persona: la sesión de la demo no vale
        if (yo.sesion) setE((p) => ({ ...p, sesion: false }));
        return;
      }
      if (!yo.sesion) return;
      pararNube(true);
      setPulso((x) => x + 1);
    });
    return () => {
      vivo = false;
      parar?.();
    };
  }, [pararNube]);

  const abrir = useCallback<Ctx['abrir']>(
    async (nombre) => {
      const n = pararNube(true);
      const correo = correoDeSesion();
      const antes = actual.current;
      // la misma persona en este navegador conserva lo que llevaba; otra empieza de cero
      let sig: Estado = { ...(correo && antes.correo === correo ? antes : INICIAL), sesion: true, nombre, correo };
      n.ocupado = true;
      const r = await leerAvance();
      n.ocupado = false;
      if (r.tipo === 'ok') {
        n.version = r.datos.version;
        const guardado = r.datos.avance;
        n.subido = guardado ? huella(guardado) : '';
        if (guardado) sig = conGuardado(sig, guardado);
        sig = conPlan(sig, r.datos);
      } else if (r.tipo === 'sin_api') {
        n.activa = false;
      }
      // con sin_cuenta (justo después del primer login) o un 503, `version` sigue en null y el
      // efecto vuelve a leer
      setE(sig);
      return sig.armado ? 'inicio' : 'bienvenida';
    },
    [pararNube],
  );

  const valor = useMemo(() => ({ e, set, reinicia, avisa, tost, abrir, cerrar }), [e, set, reinicia, avisa, tost, abrir, cerrar]);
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
