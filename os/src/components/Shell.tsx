// Tu espacio: lateral (solo para navegar), barra de arriba con tu cuenta, el
// aviso de la siguiente sesión en vivo abajo a la derecha y, en el teléfono,
// barra de pestañas abajo.
import type { LucideIcon } from 'lucide-react';
import { CircleUser, Gift, House, LayoutGrid, Link2, Route, Users } from 'lucide-react';
import type { ReactNode } from 'react';

import { NAV, OFERTA, SKOOL, type Seccion } from '../data/contenido';
import { ve } from '../lib/router';
import { useOS } from '../state/store';
import { Cuenta } from './Cuenta';
import { AvisoSesion } from './Sesiones';
import { Boton, Logo } from './ui';

export const ICONO_NAV: Record<Seccion, LucideIcon> = {
  inicio: House,
  perfil: CircleUser,
  roadmap: Route,
  herramientas: LayoutGrid,
  beneficios: Gift,
  miembros: Users,
};

export function Shell({ activa, resalta, children }: { activa: Seccion; resalta?: Seccion; children: ReactNode }) {
  const { e } = useOS();
  const vis = e.plan === 'visitante';

  return (
    <div className="shell">
      <nav className="side" aria-label="Principal">
        <a className="side-marca" href="#/inicio" aria-label="Ir al inicio"><Logo /></a>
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
              {n.pronto && <span className="ni-b">Próximamente</span>}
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
          <Cuenta lado="arriba" activa={activa === 'perfil'} />
        </div>
      </nav>

      <div className="cuerpo">
        <header className="top">
          <a className="top-marca" href="#/inicio" aria-label="Ir al inicio"><Logo /></a>
          <span className="sp" />
          <Cuenta lado="abajo" activa={activa === 'perfil'} />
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

        <AvisoSesion />

        <nav className="tabbar" aria-label="Principal (móvil)">
          {NAV.map((n) => {
            const I = ICONO_NAV[n.id];
            const on = n.id === activa;
            return (
              <button key={n.id} type="button" className={`tab${on ? ' on' : ''}${resalta === n.id ? ' hi' : ''}`} aria-current={on ? 'page' : undefined} onClick={() => ve(n.id)}>
                <I size={20} aria-hidden />
                <span>{n.m}</span>
                {n.pronto && <i className="tab-p" aria-label="próximamente" />}
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
