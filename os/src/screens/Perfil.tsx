// Mi perfil (dic 2026): algo sencillo. Tu foto, quién eres y tus medallas. La única de verdad es
// «Le puse nombre a la llama» (se gana al votar, lib/llama.ts); las demás dicen «Próximamente»: la vitrina de muestra (lib/medallas.ts,
// components/Medalla.tsx) contaba los pasos hechos y no el uso real, y las
// medallas de verdad las define el dueño. Lo del día a día vive en Inicio.
import { Award, BadgeCheck, ExternalLink, Route } from 'lucide-react';

import { Avatar, Boton, Insignia, Proximamente } from '../components/ui';
import { caminoDe, SKOOL } from '../data/contenido';
import { INSIGNIA, useLlama } from '../lib/llama';
import { planTxt, ritmoTxt, useOS } from '../state/store';

export function Perfil() {
  const { e } = useOS();
  const k = caminoDe(e.camino);
  const v = useLlama();
  const llama = v.tipo === 'listo' && v.estado.insignia;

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

      {/* Las medallas se contaban con los pasos hechos, no con el uso real: «Próximamente» (24 dic 2026).
          La de votar el nombre de la llama sí es real: sale a quien la tiene. */}
      <section className="pfm-med" aria-labelledby="pfm-m">
        <div className="pfm-t">
          <h2 className="h3" id="pfm-m">Mis medallas</h2>
          {!llama && <Proximamente />}
        </div>
        {llama ? (
          <>
            <ul className="pfm-ins">
              <li>
                <span className="vl-ins-i" aria-hidden><Award size={24} /></span>
                <div className="sp">
                  <b>{INSIGNIA}</b>
                  <span className="cap">Por votar el nombre de la llama</span>
                </div>
              </li>
            </ul>
            <p className="sm sec row wrap" style={{ gap: 8 }}>Las demás medallas: <Proximamente /></p>
          </>
        ) : (
          <p className="sm sec">Aquí vas a ver las medallas que ganes en Irremplazables OS.</p>
        )}
      </section>
    </article>
  );
}
