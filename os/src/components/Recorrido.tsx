// Sección 2 · Recorrido reducido a la columna izquierda: Mi perfil → Mi
// roadmap → Herramientas → Beneficios → Miembros (pronto). Va después del
// regalo: en cada parada se abre esa sección detrás (atenuada) y se resalta su
// botón del menú. Al terminar (o al saltarlo) se llega a Mi roadmap.
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { NAV, TOUR, type Seccion } from '../data/contenido';
import { ve } from '../lib/router';
import { Beneficios } from '../screens/Beneficios';
import { Herramientas } from '../screens/Herramientas';
import { Miembros } from '../screens/Miembros';
import { Perfil } from '../screens/Perfil';
import { Roadmap } from '../screens/Roadmap';
import { useOS } from '../state/store';
import { Llama } from './Llama';
import { Shell } from './Shell';
import { Boton } from './ui';

const PAGINA: Record<Seccion, () => ReactNode> = {
  perfil: () => <Perfil />,
  roadmap: () => <Roadmap />,
  herramientas: () => <Herramientas />,
  beneficios: () => <Beneficios />,
  miembros: () => <Miembros />,
};

export function Recorrido() {
  const { e } = useOS();
  const [i, setI] = useState(0);
  const caja = useRef<HTMLDivElement>(null);
  const paso = NAV[i] ?? NAV[0]!;
  const [t, d] = TOUR[i] ?? TOUR[0]!;
  const ultimo = i === NAV.length - 1;
  const sigue = () => (e.armado ? ve('roadmap') : ve('cuentanos'));

  useEffect(() => {
    caja.current?.focus();
    window.scrollTo({ top: 0 });
  }, [i]);
  useEffect(() => {
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') sigue();
      if (ev.key === 'ArrowRight') setI((n) => Math.min(NAV.length - 1, n + 1));
      if (ev.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1));
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  });

  return (
    <>
      <div inert>
        <Shell activa={paso.id} resalta={paso.id}>
          {PAGINA[paso.id]()}
        </Shell>
      </div>
      <div className="vel" aria-hidden />
      <div className={`glo s${i + 1}`} role="dialog" aria-modal="true" aria-labelledby="glo-t" tabIndex={-1} ref={caja}>
        <div className="row" style={{ alignItems: 'flex-start' }}>
          <Llama pose="senala" alto={52} cara />
          <div className="sp">
            <p className="eb go">Recorrido · {i + 1} de {NAV.length}{paso.pronto ? ' · muy pronto' : ''}</p>
            <h2 className="h4" id="glo-t" style={{ marginTop: 4 }}>{t}</h2>
          </div>
        </div>
        <p className="sm sec">{d}</p>
        <div className="g-pie">
          <span className="dots" aria-hidden>
            {NAV.map((n, k) => <i key={n.id} className={`dot${k === i ? ' on' : ''}`} />)}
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
