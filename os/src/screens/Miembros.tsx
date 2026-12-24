// Miembros es fase 2: en fase 1 se anuncia como «Próximamente».
import { ExternalLink, Route, Search, Users } from 'lucide-react';

import { Llama } from '../components/Llama';
import { Boton } from '../components/ui';
import { caminoDe, SKOOL } from '../data/contenido';
import { ve } from '../lib/router';
import { useOS } from '../state/store';

const MUESTRA = ['Camila Duarte', 'Tomás Aguirre', 'Marisol Vega'];

export function Miembros() {
  const { e } = useOS();
  const k = caminoDe(e.camino);
  return (
    <>
      <div className="cab">
        <p className="eb go">Comunidad · próximamente</p>
        <h1 className="h1">Miembros</h1>
        <p className="sub">Encuentra a quien va en tu mismo camino y pregúntale cómo lo hizo. Lo estamos terminando.</p>
      </div>
      <div className="pronto-w">
        <div className="pronto-v" aria-hidden>
          <div className="pronto-b"><Search size={18} /><span>Busca por nombre, oficio o lo que construye</span></div>
          <p className="eb">En tu mismo camino: {k.nm}</p>
          <div className="gr3">
            {MUESTRA.map((n) => (
              <div key={n} className="mbc">
                <span className="av" style={{ width: 48, height: 48 }} />
                <span className="lin l1" />
                <span className="lin l2" />
                <span className="lin l3" />
              </div>
            ))}
          </div>
        </div>
        <div className="pronto-c">
          <Llama pose="trabaja" alto={170} alt="La llama trabaja en su laptop en la sección de miembros" />
          <span className="bdg brand"><Users size={15} aria-hidden />Próximamente</span>
          <h2 className="h2">Próximamente vas a ver quién va en tu camino</h2>
          <p className="sub">Vas a poder abrir su perfil, ver qué construye y escribirle. Mientras, preséntate en la comunidad: así te encuentran a ti.</p>
          <div className="row wrap" style={{ justifyContent: 'center' }}>
            <Boton v="inverse" icoDer={ExternalLink} href={SKOOL}>Presentarme en Skool</Boton>
            <Boton ico={Route} onClick={() => ve('roadmap')}>Seguir con mi roadmap</Boton>
          </div>
        </div>
      </div>
    </>
  );
}
