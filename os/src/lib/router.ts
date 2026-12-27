// Router mínimo por hash: #/inicio, #/ficha/camino… Sin dependencias. Lo que vaya después de un «?»
// no cambia la pantalla: lo lee cada una (#/herramientas/pregunta?palabra=Token).
import { useEffect, useState } from 'react';

export type Ruta =
  | 'entrar' | 'eres' | 'clave' | 'codigo' | 'registro'
  | 'bienvenida' | 'recorrido'
  | 'cuentanos' | 'entendimos' | 'camino'
  | 'premio' | 'armando'
  | 'inicio' | 'perfil' | 'roadmap' | 'herramientas' | 'pregunta' | 'coi' | 'biblioteca' | 'beneficios' | 'miembros'
  | 'admin';

/** Pantallas de acceso: las únicas que se ven sin sesión. */
export const PUERTA: readonly Ruta[] = ['entrar', 'eres', 'clave', 'codigo', 'registro'];

/** El panel de administrador no usa la sesión de la demo: quién entra lo decide el
 *  servidor (grupo `admin` de Cognito), así que no se manda a «Entrar». */
export const SIN_SESION_DEMO: readonly Ruta[] = ['admin'];

export const RUTAS: readonly { id: Ruta; t: string; grupo: string }[] = [
  { id: 'entrar', t: 'Encuentra tu lugar', grupo: '1 · Entrar' },
  { id: 'eres', t: '¿Eres tú?', grupo: '1 · Entrar' },
  { id: 'clave', t: 'Tengo contraseña', grupo: '1 · Entrar' },
  { id: 'codigo', t: 'Escribe tu código', grupo: '1 · Entrar' },
  { id: 'registro', t: 'Entra con tu nombre', grupo: '1 · Entrar' },
  { id: 'bienvenida', t: 'Bienvenida', grupo: '2 · Bienvenida' },
  { id: 'cuentanos', t: 'Paso 1 · Cuéntanos', grupo: '3 · Ficha' },
  { id: 'entendimos', t: 'Paso 2 · Esto entendimos', grupo: '3 · Ficha' },
  { id: 'camino', t: 'Paso 3 · Camino y ritmo', grupo: '3 · Ficha' },
  { id: 'armando', t: 'La llama arma tu mapa', grupo: '4 · Construcción' },
  { id: 'premio', t: 'Tu regalo: COI (ventana)', grupo: '5 · Regalo y recorrido' },
  { id: 'recorrido', t: 'Recorrido', grupo: '5 · Regalo y recorrido' },
  { id: 'inicio', t: 'Inicio', grupo: '6 · Tu espacio' },
  { id: 'perfil', t: 'Mi perfil', grupo: '6 · Tu espacio' },
  { id: 'roadmap', t: 'Mi roadmap', grupo: '6 · Tu espacio' },
  { id: 'herramientas', t: 'Herramientas', grupo: '6 · Tu espacio' },
  { id: 'pregunta', t: 'Pregúntale a la clase', grupo: '6 · Tu espacio' },
  { id: 'coi', t: 'COI', grupo: '6 · Tu espacio' },
  { id: 'biblioteca', t: 'Biblioteca de prompts', grupo: '6 · Tu espacio' },
  { id: 'beneficios', t: 'Beneficios', grupo: '6 · Tu espacio' },
  { id: 'miembros', t: 'Miembros (próximamente)', grupo: '6 · Tu espacio' },
  { id: 'admin', t: 'Panel (costos, miembros, invitador)', grupo: '7 · Administrador' },
];

const RUTA: Record<string, Ruta> = {
  '': 'entrar', entrar: 'entrar', 'entrar/eres': 'eres', 'entrar/clave': 'clave', 'entrar/codigo': 'codigo', 'entrar/registro': 'registro',
  bienvenida: 'bienvenida', recorrido: 'recorrido',
  'ficha/cuentanos': 'cuentanos', 'ficha/entendimos': 'entendimos', 'ficha/camino': 'camino',
  premio: 'premio', armando: 'armando',
  inicio: 'inicio', perfil: 'perfil', roadmap: 'roadmap', herramientas: 'herramientas', 'herramientas/pregunta': 'pregunta', 'herramientas/coi': 'coi', 'herramientas/biblioteca': 'biblioteca', beneficios: 'beneficios', miembros: 'miembros',
  admin: 'admin',
};
const HASH: Record<Ruta, string> = Object.fromEntries(Object.entries(RUTA).filter(([k]) => k).map(([k, v]) => [v, k])) as Record<Ruta, string>;

export const hashDe = (r: Ruta): string => '#/' + HASH[r];
const leer = (): Ruta => RUTA[window.location.hash.replace(/\?.*$/, '').replace(/^#\/?/, '').replace(/\/$/, '')] ?? 'entrar';

export function ve(r: Ruta): void {
  if (leer() === r) return;
  window.location.hash = hashDe(r);
}

export function useRuta(): Ruta {
  const [r, setR] = useState<Ruta>(leer);
  useEffect(() => {
    const cambio = () => {
      setR(leer());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener('hashchange', cambio);
    return () => window.removeEventListener('hashchange', cambio);
  }, []);
  return r;
}
