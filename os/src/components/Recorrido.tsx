// Sección 2 · Recorrido reducido a la columna izquierda. Va después del regalo
// y empieza donde quedó: Herramientas, con la tarjeta de COI resaltada; luego
// Inicio → Mi roadmap → Beneficios → Miembros (próximamente). En cada parada se
// abre esa sección detrás (atenuada) y se resalta su botón del menú. Al terminar
// (o al saltarlo) se llega a Mi roadmap.
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';

import { NAV, TOUR, type Seccion } from '../data/contenido';
import { ve } from '../lib/router';
import { Beneficios } from '../screens/Beneficios';
import { Herramientas } from '../screens/Herramientas';
import { Inicio } from '../screens/Inicio';
import { Miembros } from '../screens/Miembros';
import { Perfil } from '../screens/Perfil';
import { Roadmap } from '../screens/Roadmap';
import { useOS } from '../state/store';
import { Llama } from './Llama';
import { Shell } from './Shell';
import { Boton } from './ui';

const PAGINA: Record<Seccion, () => ReactNode> = {
  inicio: () => <Inicio />,
  perfil: () => <Perfil />,
  roadmap: () => <Roadmap />,
  herramientas: () => <Herramientas destaca="COI" />,
  beneficios: () => <Beneficios />,
  miembros: () => <Miembros />,
};

export function Recorrido() {
  const { e } = useOS();
  const [i, setI] = useState(0);
  const caja = useRef<HTMLDivElement>(null);
  const { id, t, d } = TOUR[i] ?? TOUR[0]!;
  const nav = NAV.find((n) => n.id === id);
  /** El globo se pone a la altura del botón de esa sección en el menú. */
  const fila = NAV.findIndex((n) => n.id === id) + 1;
  const ultimo = i === TOUR.length - 1;
  // Si la parada resalta una tarjeta (COI), el globo va a su lado y la señala.
  const [junto, setJunto] = useState<CSSProperties | undefined>();
  const sigue = () => (e.armado ? ve('roadmap') : ve('cuentanos'));

  useEffect(() => {
    caja.current?.focus();
    // La tarjeta resaltada (COI) se trae a la vista; si no hay, arriba.
    const foco = document.querySelector<HTMLElement>('.foco');
    if (foco) foco.scrollIntoView({ block: 'start' });
    else window.scrollTo({ top: 0 });
    const mide = () => {
      // en el teléfono el globo va abajo, fijo
      if (!foco || window.matchMedia('(max-width: 760px)').matches) return setJunto(undefined);
      const r = foco.getBoundingClientRect();
      setJunto({ top: Math.max(16, r.top), left: Math.min(r.right + 24, window.innerWidth - 396) });
    };
    mide();
    window.addEventListener('resize', mide);
    return () => window.removeEventListener('resize', mide);
  }, [i]);
  useEffect(() => {
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') sigue();
      if (ev.key === 'ArrowRight') setI((n) => Math.min(TOUR.length - 1, n + 1));
      if (ev.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1));
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  });

  return (
    <>
      <div inert>
        <Shell activa={id} resalta={id}>
          {PAGINA[id]()}
        </Shell>
      </div>
      <div className="vel" aria-hidden />
      <div className={`glo s${fila}`} style={junto} role="dialog" aria-modal="true" aria-labelledby="glo-t" tabIndex={-1} ref={caja}>
        <div className="row" style={{ alignItems: 'flex-start' }}>
          <Llama pose="senala" alto={52} cara />
          <div className="sp">
            <p className="eb go">Recorrido · {i + 1} de {TOUR.length}{nav?.pronto ? ' · próximamente' : ''}</p>
            <h2 className="h4" id="glo-t" style={{ marginTop: 4 }}>{t}</h2>
          </div>
        </div>
        <p className="sm sec">{d}</p>
        <div className="g-pie">
          <span className="dots" aria-hidden>
            {TOUR.map((n, k) => <i key={n.id} className={`dot${k === i ? ' on' : ''}`} />)}
          </span>
          <Boton v="ghost" tam="sm" onClick={sigue}>Saltar</Boton>
          {i > 0 && <Boton tam="sm" ico={ArrowLeft} onClick={() => setI(i - 1)} aria-label="Parada anterior" />}
          {ultimo ? (
            <Boton v="inverse" tam="sm" icoDer={ArrowRight} onClick={sigue}>{e.armado ? 'Ver mi roadmap' : 'Armar mi ficha'}</Boton>
          ) : (
            <Boton v="inverse" tam="sm" icoDer={ArrowRight} onClick={() => setI(i + 1)}>Siguiente</Boton>
          )}
        </div>
      </div>
    </>
  );
}
