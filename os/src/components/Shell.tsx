// Tu espacio: lateral (solo para navegar), barra de arriba con la siguiente
// sesión en vivo y, en el teléfono, barra de pestañas abajo.
import type { LucideIcon } from 'lucide-react';
import { CalendarDays, CircleUser, Gift, LayoutGrid, Link2, Route, Users } from 'lucide-react';
import type { ReactNode } from 'react';

import { NAV, OFERTA, SKOOL, type Seccion } from '../data/contenido';
import { cuando, HORA, proximas } from '../lib/sesiones';
import { ve } from '../lib/router';
import { pila, planTxt, useOS } from '../state/store';
import { Avatar, Boton, Logo } from './ui';

export const ICONO_NAV: Record<Seccion, LucideIcon> = {
  perfil: CircleUser,
  roadmap: Route,
  herramientas: LayoutGrid,
  beneficios: Gift,
  miembros: Users,
};

export function Shell({ activa, resalta, children }: { activa: Seccion; resalta?: Seccion; children: ReactNode }) {
  const { e } = useOS();
  const ses = proximas(2);
  const vis = e.plan === 'visitante';

  return (
    <div className="shell">
      <nav className="side" aria-label="Principal">
        <a className="side-marca" href="#/perfil" aria-label="Ir a mi perfil"><Logo /></a>
        {NAV.map((n) => {
          const I = ICONO_NAV[n.id];
          const on = n.id === activa;
          const nuevo = n.id === 'roadmap' && e.armado && e.hechos === 0 && activa !== 'roadmap';
          return (
            <button
              key={n.id} type="button" className={`ni${on ? ' on' : ''}${resalta === n.id ? ' hi' : ''}${n.pronto ? ' pronto' : ''}`}
              aria-current={on ? 'page' : undefined} onClick={() => ve(n.id)}
            >
              <I size={20} aria-hidden />
              <span className="sp">{n.t}</span>
              {n.pronto && <span className="ni-b">Pronto</span>}
              {nuevo && <span className="ni-b nuevo">Listo</span>}
            </button>
          );
        })}
        <div className="side-pie">
          {e.plan === 'mensual' && (
            <div className="promo">
              <span className="eb go">Plan anual</span>
              <b>{OFERTA.titulo}</b>
              <span className="cap">Club Anual y todos los beneficios.</span>
              <button type="button" className="tx" onClick={() => ve('beneficios')}>Ver qué incluye</button>
            </div>
          )}
          {vis && (
            <div className="promo">
              <span className="eb go">Cuenta sin conectar</span>
              <b>Únete a la comunidad</b>
              <a className="tx" href={SKOOL} target="_blank" rel="noopener noreferrer">Ir a Skool</a>
            </div>
          )}
          <button type="button" className="yo" onClick={() => ve('perfil')}>
            <Avatar nombre={e.nombre} tam={40} anillo={e.plan === 'anual'} />
            <span className="sp">
              <b>{e.nombre}</b>
              <span className="cap">{planTxt(e.plan)}</span>
            </span>
          </button>
        </div>
      </nav>

      <div className="cuerpo">
        <header className="top">
          <a className="top-marca" href="#/perfil" aria-label="Ir a mi perfil"><Logo /></a>
          <div className="ses-ch" role="group" aria-label="Próximas sesiones en vivo">
            {ses.map((s, i) => (
              <a key={i} className={`sch${i === 0 ? ' hoy' : ''}`} href={s.url} target="_blank" rel="noopener noreferrer">
                <span className="sch-i"><CalendarDays size={16} aria-hidden /></span>
                <span className="sch-t">{s.t}</span>
                <span className="cd">{cuando(s)} · {HORA}</span>
              </a>
            ))}
          </div>
          <span className="sp" />
          <span className="top-yo">
            <Avatar nombre={e.nombre} tam={36} anillo={e.plan === 'anual'} />
            <span className="top-hola">Hola, {pila(e)}</span>
          </span>
        </header>

        <main className="main" id="contenido">
          <div className="wrap-c">
            {vis && (
              <div className="cab-v">
                <span className="tip-i" style={{ color: 'var(--ink-950)' }}><Link2 size={24} aria-hidden /></span>
                <div className="sp">
                  <b>Todavía no vemos tu correo en la comunidad.</b>
                  <span className="sm sec">Mientras, arma tu roadmap. Las clases, las herramientas y los beneficios se abren cuando aparezcas.</span>
                </div>
                <Boton v="inverse" tam="sm" href={SKOOL}>Unirme a la comunidad</Boton>
              </div>
            )}
            {children}
          </div>
        </main>

        <nav className="tabbar" aria-label="Principal (móvil)">
          {NAV.map((n) => {
            const I = ICONO_NAV[n.id];
            const on = n.id === activa;
            return (
              <button key={n.id} type="button" className={`tab${on ? ' on' : ''}${resalta === n.id ? ' hi' : ''}`} aria-current={on ? 'page' : undefined} onClick={() => ve(n.id)}>
                <I size={20} aria-hidden />
                <span>{n.m}</span>
                {n.pronto && <i className="tab-p" aria-label="pronto" />}
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
