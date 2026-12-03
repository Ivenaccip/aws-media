// Piezas del sistema de diseño «Irremplazables» (Button, Badge, Avatar,
// ProgressBar, Tabs…) reescritas en React a partir del prototipo v4.
import type { LucideIcon } from 'lucide-react';
import { CircleAlert, Info, X } from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';

import logoH from '../assets/logo-horizontal.png';
import logoM from '../assets/logo-mark.png';
import { iniciales } from '../lib/ficha';

type Variante = 'primary' | 'inverse' | 'secondary' | 'ghost';
interface BotonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  v?: Variante;
  tam?: 'sm' | 'md' | 'lg';
  ico?: LucideIcon;
  icoDer?: LucideIcon;
  /** botón sobre fondo oscuro */
  inv?: boolean;
  /** si se pasa, se dibuja como enlace */
  href?: string;
}
export function Boton({ v = 'secondary', tam = 'md', ico: I, icoDer: D, inv, href, className, children, type, ...rest }: BotonProps) {
  const cls = ['btn', v, tam === 'md' ? '' : tam, inv ? 'on-inv' : '', className ?? ''].filter(Boolean).join(' ');
  const t = tam === 'sm' ? 16 : 18;
  const dentro = (
    <>
      {I && <I size={t} aria-hidden />}
      {children}
      {D && <D size={t} aria-hidden />}
    </>
  );
  if (href) {
    return (
      <a className={cls} href={href} target="_blank" rel="noopener noreferrer">
        {dentro}
      </a>
    );
  }
  return (
    <button type={type ?? 'button'} className={cls} {...rest}>
      {dentro}
    </button>
  );
}

export type Tono = 'brand' | 'neutral' | 'soft' | 'inverse' | 'success' | 'warning' | 'line' | 'glass';
export function Insignia({ tono = 'neutral', tam = 'sm', ico: I, children }: { tono?: Tono; tam?: 'sm' | 'md'; ico?: LucideIcon; children: ReactNode }) {
  return (
    <span className={`bdg ${tono} ${tam === 'sm' ? 'sm' : ''}`}>
      {I && <I size={tam === 'sm' ? 13 : 15} aria-hidden />}
      {children}
    </span>
  );
}

export function Avatar({ nombre, tam = 40, anillo }: { nombre: string; tam?: number; anillo?: boolean }) {
  return (
    <span className={`av${anillo ? ' ring' : ''}`} style={{ width: tam, height: tam, fontSize: Math.round(tam * 0.36) }} aria-hidden>
      {iniciales(nombre)}
    </span>
  );
}

export function Barra({ valor, max, inv, etiqueta }: { valor: number; max: number; inv?: boolean; etiqueta: string }) {
  const pct = max ? Math.max(0, Math.min(100, (valor / max) * 100)) : 0;
  return (
    <div className={`bar${inv ? ' inv' : ''}`} role="progressbar" aria-label={etiqueta} aria-valuemin={0} aria-valuemax={max} aria-valuenow={valor}>
      <i style={{ width: pct + '%' }} />
    </div>
  );
}

export function Pestanas<T extends string>({ items, valor, cambia, etiqueta }: { items: readonly (readonly [T, string])[]; valor: T; cambia: (v: T) => void; etiqueta: string }) {
  return (
    <div className="tabs" role="group" aria-label={etiqueta}>
      {items.map(([k, t]) => (
        <button key={k} type="button" aria-pressed={k === valor} onClick={() => cambia(k)}>
          {t}
        </button>
      ))}
    </div>
  );
}

export function Ayuda({ ico: I = Info, children }: { ico?: LucideIcon; children: ReactNode }) {
  return (
    <p className="ayuda">
      <I size={16} aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function Err({ children }: { children: ReactNode }) {
  return (
    <p className="err" role="alert">
      <CircleAlert size={16} aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function Tip({ ico: I, children, cierra }: { ico: LucideIcon; children: ReactNode; cierra?: () => void }) {
  return (
    <div className="tip" role="note">
      <span className="tip-i">
        <I size={20} aria-hidden />
      </span>
      <div>{children}</div>
      {cierra && (
        <button type="button" className="xx" aria-label="Cerrar consejo" onClick={cierra}>
          <X size={16} aria-hidden />
        </button>
      )}
    </div>
  );
}

/** Logo: horizontal sobre claro; sobre oscuro, el símbolo dorado con el nombre en blanco. */
export function Logo({ oscuro, os = true }: { oscuro?: boolean; os?: boolean }) {
  if (oscuro) {
    return (
      <span className="marca">
        <img className="logo-m" src={logoM} alt="" />
        <span className="marca-t">
          <b>Irremplazables</b>
          <span>by FAI</span>
        </span>
        {os && <span className="os inv">OS</span>}
      </span>
    );
  }
  return (
    <span className="marca">
      <img className="logo-h" src={logoH} alt="Irremplazables by FAI" />
      {os && <span className="os">OS</span>}
    </span>
  );
}

export function Tarjeta({ eb, titulo, extra, children, className }: { eb?: string; titulo?: ReactNode; extra?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className ?? ''}`}>
      {(eb || titulo || extra) && (
        <div className="card-h">
          <div className="sp">
            {eb && <span className="eb">{eb}</span>}
            {titulo && <b>{titulo}</b>}
          </div>
          {extra}
        </div>
      )}
      {children}
    </section>
  );
}
