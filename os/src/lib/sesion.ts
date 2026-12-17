// La sesión de Cognito del OS. Usa las MISMAS llaves que static/auth.js: `auth_id_token` y
// `auth_refresh_token` en localStorage, más la cookie `token` con el id_token. Así el OS, el
// Estudio y el panel comparten la sesión, y el API la lee de la cookie (server/auth.py), sin
// encabezado Authorization (el OS se sirve junto al API, D-H6).
//
// La pone OS·40 (`lib/entrar.ts`), con los tokens que devuelve /api/os/entrar/clave o
// /nueva-clave, en la misma forma que /oauth2/token. El id_token dura 60 min: `mantener` lo
// renueva con el refresh_token en el /oauth2/token del pool, como hace auth.js en el Estudio.
//
// Nada de aquí se escribe en consola: los tokens no salen del navegador.

export interface Tokens {
  id_token?: string;
  access_token?: string;
  refresh_token?: string;
  expires_in?: number;
  token_type?: string;
}

export interface Config {
  activo: boolean;
  dominio: string;
  client_id: string;
}

export const LLAVE_ID = 'auth_id_token';
export const LLAVE_REFRESCO = 'auth_refresh_token';
/** Se renueva cuando al id_token le quedan menos de estos segundos (lo mismo que auth.js). */
export const RENOVAR_ANTES_S = 300;

function lee(llave: string): string | null {
  try {
    return window.localStorage.getItem(llave);
  } catch {
    return null;
  }
}

/** Los datos del token (la parte del medio del JWT). Puro: no valida la firma, eso lo hace el API. */
export function reclamos(token: string | null | undefined): Record<string, unknown> | null {
  if (!token) return null;
  const parte = token.split('.')[1];
  if (!parte) return null;
  try {
    const b64 = parte.replace(/-/g, '+').replace(/_/g, '/');
    const relleno = b64 + '='.repeat((4 - (b64.length % 4)) % 4);
    const binario = atob(relleno);
    const bytes = Uint8Array.from(binario, (c) => c.charCodeAt(0));
    const datos: unknown = JSON.parse(new TextDecoder().decode(bytes));
    return datos && typeof datos === 'object' ? (datos as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** Segundos que le quedan a un token (0 si no hay, no se lee o ya venció). */
export function segundosDe(token: string | null | undefined, ahoraMs = Date.now()): number {
  const exp = reclamos(token)?.exp;
  return typeof exp === 'number' ? Math.max(0, exp - ahoraMs / 1000) : 0;
}

/** El correo del token, en minúsculas ('' si no trae). */
export function correoDe(token: string | null | undefined): string {
  const c = reclamos(token)?.email;
  return typeof c === 'string' ? c.trim().toLowerCase() : '';
}

export const idToken = (): string | null => lee(LLAVE_ID);
export const segundosRestantes = (): number => segundosDe(idToken());
export const correoDeSesion = (): string => correoDe(idToken());

/** ¿Hay sesión de Cognito en este navegador? Un id_token vigente o, si ya venció, con qué renovarlo. */
export function haySesion(): boolean {
  return segundosRestantes() > 0 || !!lee(LLAVE_REFRESCO);
}

/** Lo mismo que `auth.guardarTokens` (static/auth.js). */
export function guardarTokens(t: Tokens): void {
  try {
    if (t.id_token) {
      window.localStorage.setItem(LLAVE_ID, t.id_token);
      document.cookie = 'token=' + t.id_token + '; path=/; SameSite=Lax' + (location.protocol === 'https:' ? '; Secure' : '');
    }
    if (t.refresh_token) window.localStorage.setItem(LLAVE_REFRESCO, t.refresh_token);
  } catch {
    /* sin localStorage no hay sesión que guardar */
  }
}

/** Cierra la sesión en este navegador (lo mismo que `auth.salir`, sin ir al Hosted UI: el OS no entra por ahí). */
export function borrarTokens(): void {
  try {
    window.localStorage.removeItem(LLAVE_ID);
    window.localStorage.removeItem(LLAVE_REFRESCO);
  } catch {
    /* nada que borrar */
  }
  document.cookie = 'token=; path=/; Max-Age=0';
}

let configPromesa: Promise<Config | null> | null = null;

/** /api/auth/config (público). null si no hay API detrás (Vite solo) o no responde. */
export function config(): Promise<Config | null> {
  configPromesa ??= fetch('/api/auth/config', { credentials: 'omit', headers: { Accept: 'application/json' } })
    .then(async (r) => {
      if (!r.ok || !(r.headers.get('content-type') ?? '').includes('application/json')) return null;
      const d = (await r.json()) as Partial<Config>;
      return { activo: d.activo === true, dominio: String(d.dominio ?? ''), client_id: String(d.client_id ?? '') };
    })
    .catch(() => null);
  return configPromesa;
}

let refrescoEnCurso: Promise<boolean> | null = null;

/** Renueva el id_token con el refresh_token. Single-flight, como auth.js. */
export function refrescar(): Promise<boolean> {
  refrescoEnCurso ??= (async () => {
    const c = await config();
    const rt = lee(LLAVE_REFRESCO);
    if (!c?.activo || !c.dominio || !c.client_id || !rt) return false;
    try {
      const r = await fetch('https://' + c.dominio + '/oauth2/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'grant_type=refresh_token&client_id=' + encodeURIComponent(c.client_id) + '&refresh_token=' + encodeURIComponent(rt),
      });
      if (!r.ok) return false;
      guardarTokens((await r.json()) as Tokens);
      return true;
    } catch {
      return false;
    }
  })().finally(() => {
    refrescoEnCurso = null;
  });
  return refrescoEnCurso;
}

/** Cada minuto y al volver a la pestaña: renueva si le quedan menos de 5 min. Devuelve cómo pararlo. */
export function mantener(): () => void {
  const revisa = () => {
    if (document.visibilityState === 'hidden' || !lee(LLAVE_REFRESCO)) return;
    if (segundosRestantes() < RENOVAR_ANTES_S) void refrescar();
  };
  const reloj = window.setInterval(revisa, 60_000);
  document.addEventListener('visibilitychange', revisa);
  revisa();
  return () => {
    window.clearInterval(reloj);
    document.removeEventListener('visibilitychange', revisa);
  };
}
