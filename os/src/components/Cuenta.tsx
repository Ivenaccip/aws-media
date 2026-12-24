// Menú de tu cuenta: se abre desde tu nombre (arriba a la derecha y al pie del
// lateral). Ahí están «Invita y gana» (abre tus referidos en Skool, donde está tu
// enlace) y «Cerrar sesión»: te regresa a Entrar y tu avance se queda guardado
// para cuando vuelvas. Quien es del grupo `admin` ve además «Admin» (en dorado),
// que lleva al panel (#/admin).
import { ChevronDown, ChevronUp, CircleUser, Compass, ExternalLink, Gift, LogOut, ShieldCheck } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';

import { REFERIDOS } from '../data/contenido';
import { ve, type Ruta } from '../lib/router';
import { esAdminDeSesion } from '../lib/sesion';
import { pila, planTxt, useOS } from '../state/store';
import { Avatar } from './ui';

/** `activa`: estás en Mi perfil (tu nombre se marca como la sección abierta). */
export function Cuenta({ lado, activa }: { lado: 'abajo' | 'arriba'; activa?: boolean }) {
  const { e, cerrar, avisa } = useOS();
  const [abierto, setAbierto] = useState(false);
  const raiz = useRef<HTMLDivElement>(null);
  const boton = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    if (!abierto) return;
    const items = () => [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
    items()[0]?.focus();
    const fuera = (ev: PointerEvent) => {
      if (!raiz.current?.contains(ev.target as Node)) setAbierto(false);
    };
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.stopPropagation();
        setAbierto(false);
        boton.current?.focus();
      }
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        const l = items();
        const i = l.indexOf(document.activeElement as HTMLElement);
        l[(i + (ev.key === 'ArrowDown' ? 1 : -1) + l.length) % l.length]?.focus();
      }
      if (ev.key === 'Tab') setAbierto(false);
    };
    document.addEventListener('pointerdown', fuera);
    document.addEventListener('keydown', tecla);
    return () => {
      document.removeEventListener('pointerdown', fuera);
      document.removeEventListener('keydown', tecla);
    };
  }, [abierto]);

  const ir = (r: Ruta) => {
    setAbierto(false);
    ve(r);
  };
  const salir = () => {
    setAbierto(false);
    cerrar(); // borra los tokens de este navegador (OS·40); el avance ya está en el API
    ve('entrar');
    avisa('Cerraste tu sesión. Tu avance queda guardado para cuando vuelvas.');
  };
  const Flecha = abierto === (lado === 'abajo') ? ChevronUp : ChevronDown;

  return (
    <div className={`cta cta-${lado}`} ref={raiz}>
      <button
        ref={boton} type="button" className={`${lado === 'abajo' ? 'top-yo' : 'yo'}${activa ? ' on' : ''}`}
        aria-haspopup="menu" aria-expanded={abierto} aria-controls={abierto ? id : undefined}
        aria-label={`Tu cuenta: ${e.nombre}`} onClick={() => setAbierto((a) => !a)}
      >
        {lado === 'abajo' ? (
          <>
            <Avatar nombre={e.nombre} tam={36} anillo={e.plan === 'anual'} />
            <span className="top-hola">Hola, {pila(e)}</span>
          </>
        ) : (
          <>
            <Avatar nombre={e.nombre} tam={40} anillo={e.plan === 'anual'} />
            <span className="sp">
              <b>{e.nombre}</b>
              <span className="cap">{planTxt(e.plan)}</span>
            </span>
          </>
        )}
        <Flecha size={16} aria-hidden className="cta-f" />
      </button>
      {abierto && (
        <div className="cta-m" id={id} ref={menu} role="menu" aria-label="Tu cuenta">
          <div className="cta-h" role="presentation">
            <b>{e.nombre}</b>
            <span className="cap">{e.correo}</span>
          </div>
          {/* Solo pinta la entrada: quién puede abrir el panel lo decide el API con el mismo token. */}
          {esAdminDeSesion() && (
            <button type="button" role="menuitem" className="cta-i cta-admin" onClick={() => ir('admin')}>
              <ShieldCheck size={18} aria-hidden />Admin
            </button>
          )}
          <button type="button" role="menuitem" className="cta-i" onClick={() => ir('perfil')}>
            <CircleUser size={18} aria-hidden />Mi perfil
          </button>
          {/* Cada quien ve su enlace de referidos en Skool. La recompensa es la que dio el dueño (24 dic 2026). */}
          <a role="menuitem" className="cta-i cta-inv" href={REFERIDOS} target="_blank" rel="noopener noreferrer" onClick={() => setAbierto(false)}>
            <Gift size={18} aria-hidden />
            <span className="sp">
              Invita y gana: ver mi enlace en Skool
              <span className="cap">Por cada persona que invites ganas el 50%</span>
            </span>
            <ExternalLink size={16} aria-hidden className="cta-f" />
          </a>
          <button type="button" role="menuitem" className="cta-i" onClick={() => ir('recorrido')}>
            <Compass size={18} aria-hidden />Ver el recorrido otra vez
          </button>
          <hr className="cta-s" />
          <button type="button" role="menuitem" className="cta-i" onClick={salir}>
            <LogOut size={18} aria-hidden />Cerrar sesión
          </button>
        </div>
      )}
    </div>
  );
}
