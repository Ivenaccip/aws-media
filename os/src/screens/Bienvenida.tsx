// Sección 2 · Bienvenida con la llama (tal cual) y Sección 3 · Tu premio: COI.
import { ArrowRight, Check, FileText, Gift, Route, Sparkles } from 'lucide-react';

import { Llama } from '../components/Llama';
import { Regalo } from '../components/Regalo';
import { Boton, Insignia, Logo } from '../components/ui';
import { CAMINOS } from '../data/contenido';
import { ve } from '../lib/router';
import { pila, useOS } from '../state/store';

const TRES = [
  { n: '01', min: '1 min', t: 'Recorrido', d: 'Te muestro dónde está cada cosa.', prem: false },
  { n: '02', min: '3 min', t: 'Tu ficha en 3 pasos', d: 'Cuéntanos, revisa lo que entendimos y elige tu camino.', prem: false },
  { n: '03', min: 'Tu premio', t: 'COI y tu temporada', d: 'Desbloqueas tu primera herramienta y 4 semanas con clases del Aula.', prem: true },
];

export function Bienvenida() {
  const { e } = useOS();
  return (
    <div className="hero2">
      <div className="tx2">
        <Logo />
        <p className="eb go" style={{ marginTop: 12 }}>Bienvenida</p>
        <h1>Te damos la bienvenida, {pila(e)}</h1>
        <p className="lead">
          Soy la llama y te acompaño estos primeros minutos. Primero te muestro dónde está cada cosa; después armamos tu ficha en 3 pasos y te entrego tu temporada 1.
        </p>
        <p className="premio-t">
          <span className="pi"><Gift size={18} aria-hidden /></span>
          <span>Al terminar tu ficha ganas tu primera herramienta: <b>COI</b></span>
        </p>
        <ol className="tres">
          {TRES.map((b) => (
            <li key={b.n} className={`card${b.prem ? ' prem' : ''}`}>
              <span className="n">{b.n} · {b.min}</span>
              <b>{b.t}</b>
              <span className="sm sec">{b.d}</span>
            </li>
          ))}
        </ol>
        <div className="row wrap" style={{ marginTop: 4 }}>
          <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('recorrido')}>Empezar el recorrido</Boton>
          <Boton v="ghost" onClick={() => ve('cuentanos')}>Saltar al paso 1</Boton>
        </div>
        <p className="cap">Son 4 minutos en total. Después puedes repetir el recorrido desde tu perfil.</p>
      </div>
      <div className="ll-w">
        <span className="say">Hola, {pila(e)}. Yo te guío.</span>
        <Llama pose="saluda" alto={460} alt="La llama de Irremplazables saluda con los brazos abiertos" />
      </div>
    </div>
  );
}

export function Premio() {
  const { e, set, avisa } = useOS();
  const cam = CAMINOS[e.camino] ?? CAMINOS[0]!;
  const usarYa = () => {
    set({ armado: true, sencillo: false });
    avisa('Tu temporada se terminó de armar mientras tanto. Ya está en «Mi roadmap».');
    ve('herramientas');
  };
  return (
    <div className="flujo">
      <header className="f-top">
        <Logo />
      </header>
      <div className="f-body">
        <Regalo pasos={3} />
        <div className="hero2 premio">
          <div className="tx2">
            <p className="eb go">Ficha completa · tu premio</p>
            <h1>¡Ganaste tu primera herramienta, {pila(e)}!</h1>
            <p className="lead">Por terminar tu ficha desbloqueaste COI. Ya está en tus herramientas y es el primer paso de tu temporada.</p>
            <div className="gana">
              <span className="gi"><FileText size={30} aria-hidden /></span>
              <div className="sp">
                <p className="eb oro">Herramienta desbloqueada</p>
                <b>COI</b>
                <p className="sm" style={{ color: 'var(--text-on-inverse-muted)' }}>
                  Contexto, Objetivo e Instrucciones. Escribes una vez quién eres y qué necesitas, lo guardas en tu Biblioteca y lo pegas en tu IA cuando haga falta.
                </p>
                <div className="wrapx" style={{ marginTop: 14 }}>
                  <Insignia tono="brand" ico={Check}>Tuya desde hoy</Insignia>
                  <Insignia tono="glass" ico={Route}>Paso 1 de tu temporada</Insignia>
                </div>
              </div>
            </div>
            <p className="temp-l">
              <Route size={18} aria-hidden />
              <span>Tu temporada 1: <b>{cam.nm}</b> · 4 semanas · 16 pasos</span>
            </p>
            <div className="row wrap" style={{ marginTop: 4 }}>
              <Boton v="inverse" tam="lg" ico={Sparkles} onClick={() => ve('armando')}>Ver cómo se arma mi temporada</Boton>
              <Boton onClick={usarYa}>Usar mi COI ahora</Boton>
            </div>
          </div>
          <div className="ll-w">
            <span className="say">Te lo ganaste. Ahora armo tu mapa.</span>
            <Llama pose="celebra" alto={400} alt="La llama celebra con los puños arriba" />
          </div>
        </div>
      </div>
    </div>
  );
}
