// Sección 2 · Recorrido reducido a la columna izquierda: Mi perfil → Mi
// roadmap → Herramientas → Beneficios → Miembros (pronto).
import { ArrowRight } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { NAV, TOUR } from '../data/contenido';
import { ve } from '../lib/router';
import { useOS } from '../state/store';
import { Llama } from './Llama';
import { Perfil } from '../screens/Perfil';
import { Shell } from './Shell';
import { Boton } from './ui';

export function Recorrido() {
  const { e } = useOS();
  const [i, setI] = useState(0);
  const caja = useRef<HTMLDivElement>(null);
  const paso = NAV[i] ?? NAV[0]!;
  const [t, d] = TOUR[i] ?? TOUR[0]!;
  const ultimo = i === NAV.length - 1;
  const sigue = () => (e.armado ? ve('perfil') : ve('cuentanos'));

  useEffect(() => {
    caja.current?.focus();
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
        <Shell activa="perfil" resalta={paso.id}>
          <Perfil />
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
          {ultimo ? (
            <Boton v="inverse" tam="sm" icoDer={ArrowRight} onClick={sigue}>{e.armado ? 'Ir a mi perfil' : 'Armar mi ficha'}</Boton>
          ) : (
            <Boton v="inverse" tam="sm" icoDer={ArrowRight} onClick={() => setI(i + 1)}>Siguiente</Boton>
          )}
        </div>
      </div>
    </>
  );
}
