// Sección 4 · La llama arma un rompecabezas: 16 piezas (una por paso) salen
// de la bandeja y se ensamblan en la caja negra, de dos en dos: esquinas,
// bordes de arriba y abajo, lados y al final el centro. Va justo después de la
// ficha; al terminar se entrega el regalo (ventana sobre Inicio) y luego el
// recorrido.
// En escritorio: a la izquierda «Tu mapa está listo» y sus pasos; a la derecha,
// la caja negra armándose. Al terminar aparece ahí mismo el botón blanco
// «Recibir mi regalo». En tableta y teléfono va todo en una columna.
import { ArrowRight, Check, CircleAlert, Eye, Gift, Lightbulb, RotateCcw, Route } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Llama } from '../components/Llama';
import { Boton, Logo, Tip } from '../components/ui';
import { caminoDe, ORDEN_PIEZAS, VOZ } from '../data/contenido';
import { etapasArmado, pasosDeSemana, useRoadmap } from '../lib/roadmap';
import { ALTO, ANCHO, NX, NY, PH, PW, pieza, trazo } from '../lib/mapa';
import { ve } from '../lib/router';
import { useOS } from '../state/store';

const PASO_MS = 1500;
const ETAPAS_TOTAL = 8;

/** La bandeja de piezas va debajo de la caja en el teléfono y en escritorio
 * (donde la caja ocupa la columna derecha); en tableta, a un lado. */
function useBandejaAbajo(): boolean {
  const q = '(max-width: 760px), (min-width: 1000px)';
  const [m, setM] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const mm = window.matchMedia(q);
    const f = () => setM(mm.matches);
    mm.addEventListener('change', f);
    return () => mm.removeEventListener('change', f);
  }, []);
  return m;
}

/** Dónde espera cada pieza suelta (en unidades del lienzo). */
function bandeja(i: number, abajo: boolean) {
  const ruido = (n: number) => (((i * 37 + n * 17) % 13) - 6) * 1.6;
  const giro = (((i * 53) % 25) - 12) * 1.3;
  if (abajo) {
    const c = i % 4, f = Math.floor(i / 4);
    return { x: 125 + c * 250 + ruido(1), y: ALTO + 70 + f * 78 + ruido(2), s: 0.66, r: giro };
  }
  const c = i % 3, f = Math.floor(i / 3);
  return { x: ANCHO + 98 + c * 116 + ruido(1), y: 44 + f * 76 + ruido(2), s: 0.44, r: giro };
}

/** Parte un título en dos renglones para que quepa en su columna. */
function partir(t: string, max = 21): [string, string] {
  if (t.length <= max) return [t, ''];
  const p = t.split(' ');
  let a = '';
  while (p.length && (a + ' ' + p[0]).trim().length <= max) a = (a + ' ' + p.shift()).trim();
  return [a || t, a ? p.join(' ') : ''];
}

/** `entregas`: los pasos (0 a 15) que son entrega, del roadmap real; sin roadmap, ninguno. */
function MapaArte({ semanas, semAct, entregas }: { semanas: readonly string[]; semAct: number; entregas: ReadonlySet<number> }) {
  const anchoCol = (ANCHO - 24 - 30) / 4;
  return (
    <g id="mapa">
      <rect x="0" y="0" width={ANCHO} height={ALTO} fill="#161618" />
      {semanas.map((t, i) => {
        const x = 12 + i * (anchoCol + 10);
        const ya = i + 1 === semAct;
        return (
          <g key={t}>
            <rect x={x} y="12" width={anchoCol} height={ALTO - 24} rx="16" fill={ya ? 'rgba(184,130,47,.12)' : 'rgba(255,255,255,.02)'} stroke={ya ? '#b8822f' : 'rgba(255,255,255,.1)'} strokeWidth="1.5" />
            <text x={x + 16} y="40" className="m-eb">SEMANA {i + 1} · {pasosDeSemana(i + 1).toUpperCase()}</text>
            <text x={x + 16} y="68" className="m-t">
              <tspan x={x + 16}>{partir(t)[0]}</tspan>
              {partir(t)[1] && <tspan x={x + 16} dy="23">{partir(t)[1]}</tspan>}
            </text>
          </g>
        );
      })}
      <path d={trazo(15)} fill="none" stroke="#b8822f" strokeWidth="4" strokeLinecap="round" />
      {Array.from({ length: 16 }, (_, k) => {
        const ent = entregas.has(k);
        return ent ? (
          <g key={k}>
            <rect x={NX(k) - 20} y={NY(k) - 20} width="40" height="40" rx="11" fill="#26221c" stroke="#d39a43" strokeWidth="2" />
            <path d={`M ${NX(k) - 6} ${NY(k) + 9} V ${NY(k) - 9} L ${NX(k) + 8} ${NY(k) - 5} L ${NX(k) - 6} ${NY(k) - 1}`} fill="none" stroke="#e3c075" strokeWidth="2.2" strokeLinejoin="round" />
          </g>
        ) : (
          <g key={k}>
            <circle cx={NX(k)} cy={NY(k)} r="17" fill="#1c1c1d" stroke="rgba(255,255,255,.35)" strokeWidth="2" />
            <text x={NX(k)} y={NY(k) + 5} textAnchor="middle" className="m-n">{k + 1}</text>
          </g>
        );
      })}
    </g>
  );
}

export function Rompecabezas() {
  const { e, set } = useOS();
  const abajo = useBandejaAbajo();
  const sinIA = e.caso === 'sinia';
  const tope = sinIA ? 3 : ETAPAS_TOTAL;
  const [ob, setOb] = useState(0);
  const [vez, setVez] = useState(0);
  const k = caminoDe(e.camino);
  const { r } = useRoadmap(k.id);
  const pasos = r.tipo === 'listo' ? r.pasos : null;
  const etapas = etapasArmado(pasos, k.nm);
  const entregas = new Set((pasos ?? []).flatMap((p, i) => (p.ent ? [i] : [])));
  const listo = ob >= ETAPAS_TOTAL;
  const cortado = sinIA && ob >= tope;

  useEffect(() => {
    setOb(0);
    let n = 0;
    const t = window.setInterval(() => {
      n += 1;
      setOb(n);
      if (n >= tope) window.clearInterval(t);
    }, PASO_MS);
    return () => window.clearInterval(t);
  }, [tope, vez]);

  useEffect(() => {
    if (listo) set({ armado: true, sencillo: false });
  }, [listo, set]);

  // Al terminar, la bandeja vacía se va y el tablero ocupa todo el ancho.
  const [z, setZ] = useState(0);
  useEffect(() => {
    if (!listo) {
      setZ(0);
      return;
    }
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setZ(1);
      return;
    }
    let raf = 0;
    let t0 = 0;
    const paso = (t: number) => {
      if (!t0) t0 = t;
      const p = Math.min(1, (t - t0) / 900);
      setZ(1 - Math.pow(1 - p, 3));
      if (p < 1) raf = requestAnimationFrame(paso);
    };
    const espera = window.setTimeout(() => {
      raf = requestAnimationFrame(paso);
    }, 1100);
    return () => {
      window.clearTimeout(espera);
      cancelAnimationFrame(raf);
    };
  }, [listo]);

  const puestas = ORDEN_PIEZAS.slice(0, ob * 2);
  const recien = ORDEN_PIEZAS.slice(Math.max(0, ob * 2 - 2), ob * 2);
  const extra = 400 * (1 - z);
  const vb = abajo ? `0 0 ${ANCHO} ${ALTO + extra}` : `0 0 ${ANCHO + extra} ${ALTO}`;

  return (
    <div className="flujo">
      <header className="f-top">
        <Logo />
      </header>
      <div className="f-body ancho">
        <div className="pz-lay">
          <div className="cab">
            <p className="eb go">{listo ? 'Tu temporada 1 · lista' : 'Tu temporada 1 · la llama arma tu mapa'}</p>
            <h1 className="h1">{listo ? 'Tu mapa está listo' : cortado ? 'Se cortó a la mitad' : 'Estoy armando tu temporada'}</h1>
            <p className="sub">
              {listo
                ? 'Cada pieza es un paso de tu temporada: 16 pasos en 4 semanas.'
                : cortado
                  ? 'La IA no contestó a tiempo. Tu ficha está guardada.'
                  : 'Cada pieza es un paso de tu temporada. Tarda unos segundos: puedes esperar aquí o empezar ya.'}
            </p>
          </div>

          <div className={`pz-esc${listo ? ' fin' : ''}`}>
            <svg className="pz-svg" viewBox={vb} role="img" aria-label={`${puestas.length} de 16 piezas del mapa de tu temporada en su lugar`}>
              <defs>
                <MapaArte semanas={k.sem} semAct={1} entregas={entregas} />
                {Array.from({ length: 16 }, (_, i) => (
                  <clipPath key={i} id={`pz-c${i}`}>
                    <path d={pieza(i)} />
                  </clipPath>
                ))}
              </defs>
              {/* la caja negra con el lugar de cada pieza */}
              <rect x="0" y="0" width={ANCHO} height={ALTO} rx="14" className="pz-caja" />
              {Array.from({ length: 16 }, (_, i) => (
                <path key={i} d={pieza(i)} className="pz-hueco" />
              ))}
              {z < 1 && (
                <text x={abajo ? ANCHO / 2 : ANCHO + 200} y={abajo ? ALTO + 34 : ALTO - 10} textAnchor="middle" className="m-cap" opacity={listo ? 0 : 1}>
                  PIEZAS POR ACOMODAR
                </text>
              )}
              {Array.from({ length: 16 }, (_, i) => {
                const r = Math.floor(i / 4), c = i % 4;
                const cx = c * PW + PW / 2, cy = r * PH + PH / 2;
                const b = bandeja(i, abajo);
                const puesta = puestas.includes(i as (typeof ORDEN_PIEZAS)[number]);
                // transform-box: view-box → el origen se da en unidades del lienzo (centro de la celda)
                const estilo = {
                  transformOrigin: `${cx}px ${cy}px`,
                  transform: puesta ? 'translate(0px, 0px) rotate(0deg) scale(1)' : `translate(${b.x - cx}px, ${b.y - cy}px) rotate(${b.r}deg) scale(${b.s})`,
                };
                return (
                  <g key={i} className={`pz${puesta ? ' puesta' : ' suelta'}${puesta && recien.includes(i as (typeof ORDEN_PIEZAS)[number]) && !listo ? ' llega' : ''}`} style={estilo}>
                    <use href="#mapa" clipPath={`url(#pz-c${i})`} />
                    <path d={pieza(i)} className="pz-borde" />
                  </g>
                );
              })}
              {listo && (
                <g className="pz-pins">
                  <g transform={`translate(${NX(0)} ${NY(0) - 34})`}>
                    <rect x="-22" y="-14" width="44" height="24" rx="12" fill="#e3c075" />
                    <text y="3" textAnchor="middle" className="m-pin">Tú</text>
                  </g>
                  <g transform={`translate(${NX(15) - 46} ${NY(15) - 40})`}>
                    <rect x="-44" y="-14" width="88" height="24" rx="12" fill="#fff" />
                    <text y="3" textAnchor="middle" className="m-pin">Tu meta</text>
                  </g>
                </g>
              )}
            </svg>
            <div className="pz-voz">
              <Llama pose={listo ? 'celebra' : cortado ? 'ups' : 'arma'} alto={84} cara oscura />
              <p className="pz-say" aria-live="polite">{cortado ? 'Se me cayeron unas piezas. No perdiste nada.' : VOZ[Math.min(ob, VOZ.length - 1)]}</p>
              {listo && (
                <Boton tam="lg" ico={Gift} className="pz-regalo" onClick={() => ve('premio')}>Recibir mi regalo</Boton>
              )}
            </div>
          </div>
          <div className="pz-izq">
            <div className="card">
              <div className="row wrap" style={{ marginBottom: 6 }}>
                <span className="eb go">{listo ? 'Cómo lo armé' : cortado ? 'Hasta dónde llegué' : 'Cómo lo voy armando'}</span>
                <span className="sp" />
                <span className="cap">{listo ? '16 de 16 piezas · 16 pasos' : `${puestas.length} de 16 piezas`}</span>
              </div>
              <ol className="et4">
                {etapas.map(([t, n], i) => (
                  <li key={t} className={i < ob ? 'ok' : i === ob && !cortado ? 'ya' : ''}>
                    <span className="e-i"><Check size={14} aria-hidden /></span>
                    <span>{t}</span>
                    <span className="n">{i < ob ? n : ''}</span>
                  </li>
                ))}
              </ol>
            </div>
            {listo && (
              <div className="row wrap">
                <Boton ico={RotateCcw} onClick={() => setVez((v) => v + 1)}>Verlo otra vez</Boton>
              </div>
            )}
            {!listo && !cortado && (
              <>
                <div className="premio-t ancho">
                  <span className="pi"><Gift size={18} aria-hidden /></span>
                  <span className="sm">Al terminar el mapa te entrego tu regalo por completar la ficha.</span>
                </div>
                <Tip ico={Lightbulb}>
                  <b>No tienes que esperar aquí.</b> Puedes seguir usando Irremplazables OS: cuando esté listo, «Mi roadmap» se marca en el menú.
                </Tip>
                <div className="row wrap">
                  <Boton
                    ico={Eye}
                    onClick={() => {
                      set({ armado: true, sencillo: false });
                      ve('premio');
                    }}
                  >
                    Empezar mientras se arma
                  </Boton>
                </div>
              </>
            )}
            {cortado && (
              <>
                <div className="aviso mal" role="alert">
                  <span className="tip-i"><CircleAlert size={20} aria-hidden /></span>
                  <p><b>No pasa nada, no perdiste nada.</b> Puedes pedirlo otra vez o entrar a una versión sencilla con las clases en el orden del curso.</p>
                </div>
                <div className="row wrap">
                  <Boton ico={RotateCcw} onClick={() => { set({ caso: 'normal' }); setVez((v) => v + 1); }}>Pedirlo otra vez</Boton>
                  <span className="sp" />
                  <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => { set({ armado: true, sencillo: true }); ve('premio'); }}>Ver la versión sencilla</Boton>
                </div>
              </>
            )}
            <p className="ayuda" style={{ marginTop: 0 }}>
              <Route size={16} aria-hidden />
              <span>Tu mapa es el roadmap de tu camino, «{k.nm}»: el mismo para todos los que van por él, con las clases del Aula de Skool.</span>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
