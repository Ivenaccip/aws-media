// Mi perfil (dic 2026): algo sencillo. Tu foto, quién eres y tu vitrina de 6
// medallas (3 × 2; 2 × 3 en el teléfono). Cada medalla tiene su forma y sube de
// nivel con el uso: bronce → plata → oro → diamante; apagada se ve gris con lo
// que hay que hacer para encenderla. Lo del día a día vive en Inicio.
// Las medallas son de MUESTRA (data/contenido.ts › MEDALLAS): las define el dueño.
import { BadgeCheck, ExternalLink, LayoutGrid, Route } from 'lucide-react';

import { Escalera, FormaMedalla } from '../components/Medalla';
import { Avatar, Barra, Boton, Insignia } from '../components/ui';
import { CAMINOS, SKOOL } from '../data/contenido';
import { faltaTxt, medallas, NIVELES } from '../lib/medallas';
import { ve } from '../lib/router';
import { planTxt, ritmoTxt, useOS } from '../state/store';

export function Perfil() {
  const { e } = useOS();
  const k = CAMINOS[e.camino] ?? CAMINOS[0]!;
  const meds = medallas(e);
  const encendidas = meds.filter((a) => a.nivel > 0).length;

  return (
    <article className="card pfm" aria-labelledby="pfm-n">
      <div className="pfm-cab">
        <Avatar nombre={e.nombre} tam={112} anillo={e.plan === 'anual'} />
        <div className="sp stack8">
          <p className="eb go">Mi perfil</p>
          <h1 className="h1" id="pfm-n">{e.nombre}</h1>
          <div className="wrapx">
            {e.armado && <Insignia tam="md" tono="inverse" ico={Route}>{k.nm}</Insignia>}
            {e.armado && <Insignia tam="md" tono="neutral">{ritmoTxt(e.horas)}</Insignia>}
            <Insignia tam="md" tono="soft" ico={BadgeCheck}>{planTxt(e.plan)}</Insignia>
          </div>
        </div>
        <Boton tam="sm" icoDer={ExternalLink} href={SKOOL}>Mi perfil en Skool</Boton>
      </div>

      <section className="pfm-med" aria-labelledby="pfm-m">
        <div className="pfm-t">
          <h2 className="h3" id="pfm-m">Mis medallas <span className="sec">· {encendidas} de {meds.length}</span></h2>
          <ul className="niv-ley" aria-label="Niveles de cada medalla">
            {NIVELES.map((n, i) => <li key={n}><i className={`p${i + 1}`} aria-hidden />{n}</li>)}
          </ul>
        </div>
        <ul className="mdv">
          {meds.map((a) => (
            <li key={a.m.k} className={`mdv-c n${a.nivel}`}>
              <FormaMedalla a={a} tam={96} />
              <b className="mdv-t">{a.m.t}</b>
              <span className="mdv-n">{a.nivel ? NIVELES[a.nivel - 1] : 'Sin empezar'}</span>
              <Escalera nivel={a.nivel} />
              {a.nivel !== 4 && (
                <Barra valor={Math.round(a.pct * 100)} max={100} etiqueta={`${a.m.t}: avance hacia ${NIVELES[a.nivel]!.toLowerCase()}`} />
              )}
              <span className="cap">{faltaTxt(a)}</span>
            </li>
          ))}
        </ul>
        <div className="pfm-pie">
          <p className="sm sec">Mientras más usas cada herramienta, más sube su medalla.</p>
          <Boton tam="sm" ico={LayoutGrid} onClick={() => ve('herramientas')}>Ir a Herramientas</Boton>
        </div>
      </section>
    </article>
  );
}
