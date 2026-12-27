// Sección 5/6 · Inicio en 3 niveles (24 dic 2026, lo decidió el dueño; diseño: artefacto «Propuestas
// para Inicio», propuesta A). El perfil, con la foto, es screens/Perfil.tsx.
//   1 · La parte negra a todo lo ancho: saludo, semana, minutos, el paso que sigue, la llama y los 4
//       pasos de la semana. Sin roadmap, temporada terminada, cuando se enfría y si el roadmap no
//       llegó, aquí va lo que dicen hoy.
//   2 · «Mis herramientas»: COI, la Biblioteca y Pregúntale a la clase, con los bloqueos de siempre.
//   3 · «Invita y gana el 50%» (los referidos de Skool) y, a un lado, el canal de WhatsApp.
// Se fueron de Inicio: las tareas por hacer, «Lo que has construido» y el nivel de Skool. La siguiente
// sesión sigue en el aviso de la esquina. La ventana para votar el nombre de la llama vive aparte
// (components/VotoLlama.tsx), solo sobre esta ruta.
import { ArrowRight, Check, ExternalLink, Lock, MessageCircle } from 'lucide-react';

import { Llama } from '../components/Llama';
import { SinRoadmap } from '../components/SinRoadmap';
import { Boton } from '../components/ui';
import { caminoDe, HERR, INVITA, OFERTA, REFERIDOS, SKOOL, WHATSAPP } from '../data/contenido';
import { min } from '../lib/ficha';
import { estadoHerr } from '../lib/herramientas';
import { useRoadmap, type PasoVista } from '../lib/roadmap';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';

/** Las de «Mis herramientas»: las centrales, en su orden. */
const MIAS = HERR.filter((x) => x.cat === 'Central');

export function Inicio() {
  const { e } = useOS();
  const arm = e.armado;
  const h = arm ? Math.min(16, e.hechos) : 0;
  const termino = arm && h >= 16;
  const enfria = arm && !termino && e.caso === 'enfria';
  const k = caminoDe(e.camino);
  const { r, otraVez } = useRoadmap(k.id);
  // los pasos del camino; mientras llegan (o si no llegaron) no se inventa ninguno
  const PASOS: readonly PasoVista[] = r.tipo === 'listo' ? r.pasos : [];

  return (
    <div className="ini">
      <h1 className="oculto">Inicio</h1>
      <Nivel1 arm={arm} h={h} termino={termino} enfria={enfria} pasos={PASOS} r={r} otraVez={otraVez} />
      <MisHerramientas />
      <div className="n3">
        <Invita />
        <WhatsApp />
      </div>
    </div>
  );
}

function Nivel1({ arm, h, termino, enfria, pasos, r, otraVez }: {
  arm: boolean; h: number; termino: boolean; enfria: boolean; pasos: readonly PasoVista[];
  r: ReturnType<typeof useRoadmap>['r']; otraVez: () => void;
}) {
  const { e } = useOS();
  const k = caminoDe(e.camino);
  const SP = pasos[Math.min(h, 15)];

  if (!arm) {
    return (
      <section className="n1" aria-labelledby="n1-t">
        <div className="n1-top">
          <div className="n1-c">
            <p className="n1-eb">Hola, {pila(e)}</p>
            <h2 className="n1-t" id="n1-t">Arma tu roadmap y aquí aparece tu siguiente tarea</h2>
            <p className="n1-d">Cuéntanos qué quieres lograr y en un par de minutos la llama arma tu mapa con las clases de la comunidad.</p>
            <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Armar mi roadmap</Boton>
          </div>
          <Llama pose="explica" alto={240} oscura alt="La llama levanta el dedo junto a un foco: tiene una idea" />
        </div>
      </section>
    );
  }

  if (termino) {
    return (
      <section className="n1" aria-labelledby="n1-t">
        <div className="n1-top">
          <div className="n1-c">
            <p className="n1-eb">Temporada 1 terminada · 16 de 16 pasos</p>
            <h2 className="n1-t" id="n1-t">Lo lograste, {pila(e)}.</h2>
            <p className="n1-d">Ya tienes {min(k.entrega.replace(/\.$/, ''))}. Cuéntalo en Skool: tu resultado le sirve a quien va empezando.</p>
            <div className="row wrap" style={{ gap: 16 }}>
              <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('entendimos')}>Armar mi temporada 2</Boton>
              <a className="tx inv" href={SKOOL} target="_blank" rel="noopener noreferrer">Publicar mi resultado en Skool</a>
            </div>
            {e.plan === 'mensual' && (
              <p className="sm n1-nota">
                Antes de tu temporada 2: {OFERTA.titulo.toLowerCase()} con el plan anual.{' '}
                <button type="button" className="tx inv" onClick={() => ve('beneficios')}>Ver el plan anual</button>
              </p>
            )}
          </div>
          <Llama pose="celebra" alto={240} oscura alt="La llama celebra con los puños arriba" />
        </div>
      </section>
    );
  }

  if (enfria) {
    return (
      <section className="n1" aria-labelledby="n1-t">
        <div className="n1-top">
          <div className="n1-c">
            <p className="n1-eb">Hola, {pila(e)} · llevas 12 días sin avanzar</p>
            <h2 className="n1-t" id="n1-t">Retoma con 20 minutos</h2>
            <p className="n1-d">Tu avance sigue guardado. {SP ? `Tu siguiente tarea es «${SP.t}»: hoy` : 'Hoy'} no tienes que terminarla, con 20 minutos de la clase ya avanzas.</p>
            <div className="row wrap" style={{ gap: 12 }}>
              <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('roadmap')}>Hacer 20 minutos ahora</Boton>
              <Boton v="ghost" inv onClick={() => ve('camino')}>Bajar mi ritmo</Boton>
            </div>
          </div>
          <Llama pose="animo" alto={220} oscura alt="La llama te echa porras" />
        </div>
      </section>
    );
  }

  if (r.tipo !== 'listo' || !SP) {
    return (
      <section className="n1 n1-sin" aria-label="Tu siguiente tarea">
        <SinRoadmap r={r.tipo === 'listo' ? { tipo: 'cargando' } : r} otraVez={otraVez} oscuro />
      </section>
    );
  }

  const semana = pasos.map((p, i) => ({ p, i })).filter(({ p }) => p.s === SP.s);
  const conClase = !!SP.clase;
  return (
    <section className="n1" aria-labelledby="n1-t">
      <div className="n1-top">
        <div className="n1-c">
          <p className="n1-eb">Hola, {pila(e)} · semana {SP.s} de 4 · {SP.m} min</p>
          <h2 className="n1-t" id="n1-t">{SP.t}</h2>
          <p className="n1-d">
            {conClase ? 'Mira la clase y marca el paso.' : SP.ent ? 'Es la entrega de la semana: márcala cuando la tengas lista.' : 'Haz la tarea y marca el paso.'}
            {h === 0 && ' Con eso arranca tu primera semana.'}
          </p>
          {e.sencillo && <p className="cap n1-nota">Versión sencilla: las clases van en el orden del curso.</p>}
          <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('roadmap')}>
            {conClase ? 'Continúa con tu clase pendiente' : 'Continúa con tu tarea pendiente'}
          </Boton>
        </div>
        <Llama pose="senala" alto={250} oscura alt={conClase ? 'La llama señala tu clase pendiente' : 'La llama señala tu tarea pendiente'} />
      </div>
      <ol className="n1-sem" aria-label={`Semana ${SP.s}: tus ${semana.length} pasos`}>
        {semana.map(({ p, i }) => {
          const hecho = i < h;
          const hoy = i === h;
          return (
            <li key={i} className={`n1-p${hoy ? ' hoy' : ''}${hecho ? ' ok' : ''}`} aria-current={hoy ? 'step' : undefined}>
              <span className="n1-pm">
                {hecho && <span className="n1-ok"><Check size={12} strokeWidth={3} aria-hidden /></span>}
                {hoy ? `Hoy · ${p.m} min` : hecho ? `Paso ${i + 1} · hecho` : `Paso ${i + 1} · ${p.m} min`}
              </span>
              <b>{p.t}</b>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function MisHerramientas() {
  const { e } = useOS();
  const vis = e.plan === 'visitante';
  return (
    <section className="card mh" aria-labelledby="mh-t">
      <div className="mh-h">
        <h2 className="h3" id="mh-t">Mis herramientas</h2>
        <button type="button" className="tx" onClick={() => ve('herramientas')}>Ver todas</button>
      </div>
      <ul className="mh-l">
        {MIAS.map((x) => {
          const st = estadoHerr(x, { visitante: vis, armado: e.armado });
          const dentro = (
            <>
              <span className={`mh-i${x.premio ? ' osc' : ''}`} aria-hidden><x.ico size={22} /></span>
              <span className="sp">
                <b>{x.t}</b>
                <span className="cap">{st.tipo === 'bloqueada' ? st.motivo : st.tipo === 'pronto' ? 'Próximamente' : x.corta ?? x.d}</span>
              </span>
              {st.tipo === 'abre' ? <ArrowRight size={18} aria-hidden /> : st.tipo === 'pagina' ? <ExternalLink size={18} aria-hidden /> : <Lock size={16} aria-hidden />}
            </>
          );
          return (
            <li key={x.t}>
              {st.tipo === 'abre' ? (
                <button type="button" className="mh-c" onClick={() => ve(st.ruta)}>{dentro}</button>
              ) : st.tipo === 'pagina' ? (
                <a className="mh-c" href={st.url} target="_blank" rel="noopener noreferrer">{dentro}</a>
              ) : (
                <div className="mh-c off">{dentro}</div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Invita() {
  return (
    <section className="invita" aria-labelledby="inv-t">
      <Llama pose="saluda" alto={230} alt="La llama te saluda" />
      <div className="invita-c">
        <h2 id="inv-t">Invita y gana el 50%</h2>
        <p>{INVITA}</p>
        <a className="btn inverse" href={REFERIDOS} target="_blank" rel="noopener noreferrer">
          Ver mi enlace <ExternalLink size={18} aria-hidden />
        </a>
      </div>
    </section>
  );
}

function WhatsApp() {
  const { e, set } = useOS();
  const ya = !!e.misiones['whats'];
  return (
    <section className="card wa2" aria-labelledby="wa-t">
      <span className="wa-i" aria-hidden><MessageCircle size={24} /></span>
      <div>
        <h2 className="h3" id="wa-t">Únete a WhatsApp</h2>
        <p className="sm sec" style={{ marginTop: 2 }}>Ahí avisamos de las sesiones y los retos.</p>
      </div>
      <a
        className="btn secondary" href={WHATSAPP} target="_blank" rel="noopener noreferrer"
        onClick={() => { if (!ya) set({ misiones: { ...e.misiones, whats: true } }); }}
      >
        {ya ? 'Abrir el canal' : 'Unirme'} <ExternalLink size={18} aria-hidden />
      </a>
    </section>
  );
}
