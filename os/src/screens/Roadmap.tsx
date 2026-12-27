// Sección 5 · Mi roadmap: solo las semanas 1 a 4, muy visual. Sin el detalle
// de cada paso, sin «5 respuestas listas» y sin «Ya lo construyeron». Los pasos son
// los del roadmap de tu camino (opción A, lib/roadmap.ts); las semanas van sin fechas.
import { ArrowRight, Check, Clock, Flag, Gift, Info, PlayCircle, RotateCcw, Route, Target } from 'lucide-react';
import { useState } from 'react';

import { Llama } from '../components/Llama';
import { SinRoadmap } from '../components/SinRoadmap';
import { Ayuda, Barra, Boton, Insignia } from '../components/ui';
import { caminoDe, HERR } from '../data/contenido';
import { lee } from '../lib/ficha';
import { paginaDe } from '../lib/diccionario';
import { ALTO, ANCHO, NX, NY, semanaDe, trazo } from '../lib/mapa';
import { semanaTxt, useRoadmap } from '../lib/roadmap';
import { ve } from '../lib/router';
import { pila, ritmoTxt, useOS } from '../state/store';

export function Roadmap() {
  const { e, set, avisa } = useOS();
  const [sel, setSel] = useState<number | null>(null);
  const k = caminoDe(e.camino);
  const { r, otraVez } = useRoadmap(k.id);

  if (!e.armado) {
    return (
      <div className="card vacio">
        <Llama pose="agenda" alto={220} alt="La llama te muestra tu temporada en un calendario" />
        <h2>Todavía no tienes roadmap</h2>
        <p>Cuéntanos qué quieres lograr y en un par de minutos te armamos el camino con las clases de la comunidad.</p>
        <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Armar mi roadmap</Boton>
      </div>
    );
  }

  const h = Math.min(16, e.hechos);
  const fin = h >= 16;
  const semAct = semanaDe(h);
  const meta = lee(e.texto).f.meta;
  const elegido = sel ?? Math.min(h, 15);

  const cab = (
    <div className="cab">
      <p className="eb go">Mi roadmap · temporada 1 · {fin ? 'terminada' : `semana ${semAct} de 4`}</p>
      <h1 className="h1">Tu camino, {pila(e)}</h1>
      <div className="wrapx" style={{ marginTop: 4 }}>
        <Insignia tam="md" tono="inverse" ico={Route}>{k.nm}</Insignia>
        <Insignia tam="md" tono="neutral" ico={Clock}>{ritmoTxt(e.horas)}</Insignia>
        {meta && <Insignia tam="md" tono="soft" ico={Target}>{meta}</Insignia>}
      </div>
    </div>
  );

  if (r.tipo !== 'listo') {
    return (
      <>
        {cab}
        <SinRoadmap r={r} otraVez={otraVez} />
      </>
    );
  }

  const PASOS = r.pasos;
  const marcaHasta = (i: number) => {
    set({ hechos: i + 1 });
    avisa(i + 1 >= 16 ? '¡Terminaste tu temporada 1!' : `Marcaste «${PASOS[i]!.t}».`);
  };

  return (
    <>
      {cab}

      {e.sencillo && (
        <div className="aviso">
          <span className="tip-i"><Info size={20} aria-hidden /></span>
          <p><b>Esta es la versión sencilla.</b> Aquí van las clases en el orden del curso, sin lo que nos contaste.</p>
          <Boton tam="sm" ico={RotateCcw} onClick={() => { set({ caso: 'normal' }); ve('armando'); }}>Pedirlo otra vez</Boton>
        </div>
      )}

      <div className="prog">
        <div className="sp"><Barra valor={h} max={16} etiqueta="Pasos hechos" /></div>
        <span className="sm"><b>{h}</b> <span className="sec">de 16 pasos · {fin ? 'temporada terminada' : `semana ${semAct} de 4`}</span></span>
      </div>

      <div className="tab-w">
        <div className="tab-r" role="group" aria-label="Tu temporada de 16 pasos en 4 semanas">
          <div className="cols4" aria-hidden>
            {k.sem.map((t, i) => {
              const w = i + 1;
              const hs = PASOS.filter((p, j) => p.s === w && j < h).length;
              const ya = w === semAct && !fin;
              return (
                <div key={t} className={`semc${ya ? ' ya' : ''}`}>
                  <p className={`eb${ya ? ' oro' : ' inv'}`}>{semanaTxt(w)}{ya ? ' · ahora' : ''}</p>
                  <b>{t}</b>
                  <span className="cap">{hs === 4 ? 'Semana lista' : `${hs} de 4 pasos`}</span>
                </div>
              );
            })}
          </div>
          <svg className="camino" viewBox={`0 0 ${ANCHO} ${ALTO}`} preserveAspectRatio="none" aria-hidden>
            <path d={trazo(15)} fill="none" stroke="rgba(255,255,255,.28)" strokeWidth="3" strokeDasharray="1 10" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            <path d={trazo(h)} fill="none" stroke="#b8822f" strokeWidth="4" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          </svg>
          {PASOS.map((p, i) => {
            const hecho = i < h;
            const actual = i === h && !fin;
            const cls = ['nodo', p.ent ? 'ent' : '', hecho ? 'hecho' : '', actual ? 'actual' : '', i === elegido ? 'sel' : ''].filter(Boolean).join(' ');
            return (
              <button
                key={i} type="button" className={cls} style={{ left: (NX(i) / ANCHO) * 100 + '%', top: (NY(i) / ALTO) * 100 + '%' }}
                aria-label={`Paso ${i + 1}: ${p.t}${hecho ? ' (hecho)' : actual ? ' (vas aquí)' : ''}`} title={`Paso ${i + 1}: ${p.t}`}
                onClick={() => setSel(i)}
              >
                {hecho ? <Check size={18} aria-hidden /> : p.ent ? <Flag size={18} aria-hidden /> : i + 1}
              </button>
            );
          })}
          {!fin && (
            <div className="yo-pin" style={{ left: (NX(h) / ANCHO) * 100 + '%', top: (NY(h) / ALTO) * 100 + '%' }}>
              <span className="lbl2">Vas aquí, {pila(e)}</span>
            </div>
          )}
        </div>
      </div>
      <div className="leyenda">
        <span><i className="h" />Hecho</span>
        <span><i className="a" />Vas aquí</span>
        <span><i />Pendiente</span>
        <span><i className="e" />Entrega de la semana</span>
        <span className="sp" />
        <span>Toca una bolita para ver su semana.</span>
      </div>

      <div className="semanas">
        {k.sem.map((t, i) => {
          const w = i + 1;
          const pasos = PASOS.map((p, j) => ({ p, j })).filter((x) => x.p.s === w);
          const ya = w === semAct && !fin;
          const lista = pasos.every((x) => x.j < h);
          return (
            <section key={t} className={`sem${ya ? ' ya' : ''}${lista ? ' lista' : ''}`} aria-label={`Semana ${w}: ${t}`}>
              <div className="sem-h">
                <span className="sem-n">{lista ? <Check size={18} aria-hidden /> : w}</span>
                <div className="sp">
                  <p className={`eb${ya ? ' go' : ''}`}>{semanaTxt(w)}{ya ? ' · ahora' : ''}</p>
                  <b>{t}</b>
                </div>
              </div>
              <ol className="sem-p">
                {pasos.map(({ p, j }) => {
                  const hecho = j < h;
                  const actual = j === h && !fin;
                  return (
                    <li key={j} className={`${hecho ? 'hecho' : ''}${actual ? ' actual' : ''}${j === elegido ? ' sel' : ''}${p.ent ? ' ent' : ''}`}>
                      <button type="button" className="sp-chk" aria-label={hecho ? `Paso ${j + 1} hecho` : `Marcar el paso ${j + 1} como hecho`} aria-pressed={hecho} onClick={() => marcaHasta(hecho ? j - 1 : j)}>
                        {hecho ? <Check size={14} aria-hidden /> : p.ent ? <Flag size={13} aria-hidden /> : null}
                      </button>
                      <div className="sp">
                        <b>{p.t}</b>
                        <span className="cap">
                          {p.ent ? 'Entrega de la semana' : p.clase ?? 'Tarea sin clase'} · {p.m} min
                        </span>
                        <div className="sem-a">
                          {p.liga && (
                            <a className="lk-c" href={p.liga} target="_blank" rel="noopener noreferrer" aria-label={`Ver la clase del paso ${j + 1} (se abre en Skool)`}>
                              <PlayCircle size={14} aria-hidden />Ver clase
                            </a>
                          )}
                          {p.h && (
                            <button type="button" className="lk-c" onClick={() => ve(HERR.find((x) => x.t === p.h)?.abre ?? 'herramientas')}>
                              {p.premio ? <Gift size={14} aria-hidden /> : null}Abrir {p.h}
                            </button>
                          )}
                          {actual && <span className="bdg sm brand">Vas aquí</span>}
                        </div>
                        {p.palabras && (
                          <p className="cap sem-pal">
                            Palabras de esta clase:{' '}
                            {p.palabras.map((x, i) => (
                              <span key={x.id}>
                                {i > 0 && ', '}
                                <a href={paginaDe(x)} target="_blank" rel="noopener noreferrer" title={x.significado}>{x.nombre}</a>
                              </span>
                            ))}
                          </p>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ol>
            </section>
          );
        })}
      </div>

      <Ayuda>
        {r.muestra
          ? 'Los pasos y las entregas son los de una repostería de muestra: así se ve sin el API, solo en local.'
          : `Tu roadmap es el de tu camino, «${k.nm}»: el mismo para todos los que van por él. Si cambias de camino, tus pasos hechos vuelven a 0.`}
      </Ayuda>
    </>
  );
}
