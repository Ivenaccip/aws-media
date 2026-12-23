// Sección 3 · La ficha en 3 pasos (reducida con las decisiones del dueño):
// 1 Cuéntanos (texto libre, sin chips: lo que vamos entendiendo solo llena la
// barra) · 2 Esto entendimos (solo 3 preguntas en columnas, sin nada marcado:
// la persona elige) · 3 Camino y ritmo (4 caminos en fila + slider de horas de
// 1 a 12; sin la vista 1×4 del camino elegido). La barra de regalo es la única
// barra de avance y se llena mientras contesta.
import type { LucideIcon } from 'lucide-react';
import {
  ArrowLeft, ArrowRight, ArrowUp, Check, Compass, Gauge, Handshake, Info, Lock, Megaphone, Mic, Sparkles, Sprout, Store, Target,
} from 'lucide-react';
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react';

import { Regalo } from '../components/Regalo';
import { Ayuda, Boton, Err, Insignia, Logo } from '../components/ui';
import { CAMINO_INICIAL, CAMINOS, caminoDe } from '../data/contenido';
import { EJEMPLOS, LLAVES, OPC_BUSCA, OPC_NIVEL, OPC_PARA, afinidad, lee } from '../lib/ficha';
import { eligeCamino, minutosDe, useRoadmap } from '../lib/roadmap';
import { ve, type Ruta } from '../lib/router';
import { desdeTexto, HORAS_MAX, ritmoTxt, useOS } from '../state/store';

type PasoFicha = Extract<Ruta, 'cuentanos' | 'entendimos' | 'camino'>;
const N: Record<PasoFicha, 0 | 1 | 2> = { cuentanos: 0, entendimos: 1, camino: 2 };
const PASOS3: readonly (readonly [string, string])[] = [['1', 'Cuéntanos'], ['2', 'Esto entendimos'], ['3', 'Camino y ritmo']];
export const ICONO_CAMINO: Readonly<Record<string, LucideIcon>> = { 'desde-cero': Sprout, 'mi-negocio': Store, 'vender-ia': Handshake, audiencia: Megaphone };

export function Ficha({ ruta }: { ruta: PasoFicha }) {
  const n = N[ruta];
  return (
    <div className="flujo">
      <header className="f-top">
        <Logo />
        <ol className="pasos3" aria-label="Tu avance en la ficha">
          {PASOS3.map(([k, t], i) => (
            <li key={k} className={i < n ? 'hecho' : i === n ? 'ahora' : ''} aria-current={i === n ? 'step' : undefined}>
              <span className="nn">{i < n ? <Check size={14} aria-hidden /> : k}</span>
              {t}
            </li>
          ))}
        </ol>
      </header>
      <div className="f-body">
        {ruta === 'cuentanos' && <Cuentanos />}
        {ruta === 'entendimos' && <Entendimos />}
        {ruta === 'camino' && <CaminoYRitmo />}
      </div>
    </div>
  );
}

// ── Paso 1 ──
function Cuentanos() {
  const { e, set, avisa } = useOS();
  const [txt, setTxt] = useState(e.texto);
  const [ej, setEj] = useState(0);
  const [dicta, setDicta] = useState(false);
  const [err, setErr] = useState('');
  const vacio = !txt.trim();
  const l = lee(txt);
  const listos = LLAVES.filter((k) => l.f[k]).length;
  const ejemplo = EJEMPLOS[ej] ?? EJEMPLOS[0]!;

  useEffect(() => {
    if (!vacio) return;
    const t = window.setInterval(() => setEj((i) => (i + 1) % EJEMPLOS.length), 7000);
    return () => window.clearInterval(t);
  }, [vacio]);

  const sigue = () => {
    if (vacio) return setErr('Escribe al menos una frase para que podamos leerla.');
    set(desdeTexto(txt));
    ve('entendimos');
  };

  return (
    <>
    <Regalo pasos={0} parcial={listos / 4} />
    <div className="cta-c">
      <p className="eb go">Paso 1 de 3 · unos 2 minutos</p>
      <h1 className="h1">¿Qué quieres lograr con la IA?</h1>
      <p className="sub">Cuéntalo como se lo dirías a alguien de confianza: qué quieres, de dónde partes, cuánto tiempo tienes y qué te frena.</p>
      <div className={`comp${err ? ' mal' : ''}`}>
        <label className="oculto" htmlFor="cta">Qué quieres lograr con la IA</label>
        <textarea
          id="cta" className="ta2" rows={5} value={txt} placeholder={dicta ? 'Te escucho…' : ejemplo[1]}
          onChange={(ev) => { setTxt(ev.target.value); setErr(''); }}
          onKeyDown={(ev) => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) sigue(); }}
        />
        <div className="comp-pie">
          {vacio && (
            <span className="ej-chip">
              <span className="ej-dots" aria-hidden>
                {EJEMPLOS.map((x, i) => <i key={x[0]} className={i === ej ? 'on' : ''} />)}
              </span>
              <span>Ejemplo: <b>{ejemplo[0]}</b></span>
              <button type="button" className="tx" onClick={() => setTxt(ejemplo[1])}>Usar este ejemplo</button>
            </span>
          )}
          <span className="sp" />
          <button
            type="button" className={`rb${dicta ? ' on' : ''}`} aria-pressed={dicta} aria-label={dicta ? 'Dejar de dictar' : 'Dictar con tu voz'}
            onClick={() => { setDicta(!dicta); if (!dicta) avisa('El dictado se conecta con la lógica. Por ahora, escríbelo.'); }}
          >
            <Mic size={20} aria-hidden />
          </button>
          <button type="button" className="rb go" aria-label="Continuar" onClick={sigue}>
            <ArrowUp size={20} aria-hidden />
          </button>
        </div>
      </div>
      {err && <Err>{err}</Err>}
      <Ayuda ico={Lock}>Lo que escribes lo lee la IA de [proveedor]. No pongas datos de otras personas.</Ayuda>
    </div>
    </>
  );
}

// ── Paso 2 ──
function Pregunta({ ico: I, t, ayuda, lista, children }: { ico: LucideIcon; t: string; ayuda: string; lista: boolean; children: ReactNode }) {
  return (
    <section className={`q${lista ? ' lista' : ''}`} aria-label={t}>
      <div className="row q-h">
        <span className="q-i"><I size={20} aria-hidden /></span>
        <span className="sp" />
        <span className={`q-est${lista ? ' ok' : ''}`}>{lista ? <><Check size={14} aria-hidden />Listo</> : 'Por contestar'}</span>
      </div>
      <div>
        <b className="qt">{t}</b>
        <span className="cap">{ayuda}</span>
      </div>
      <div className="ops">{children}</div>
    </section>
  );
}

function Entendimos() {
  const { e, set } = useOS();
  const togglePara = (o: string) => set({ para: e.para.includes(o) ? e.para.filter((x) => x !== o) : [...e.para, o] });
  const listas = [e.para.length > 0, e.nivel !== '', e.busca !== ''];
  const faltan = listas.filter((x) => !x).length;

  return (
    <>
      <Regalo pasos={1} parcial={(3 - faltan) / 3} />
      <div className="cab">
        <p className="eb go">Paso 2 de 3 · tres preguntas rápidas</p>
        <h1 className="h1">Esto entendimos</h1>
        <p className="sub">Elige en cada pregunta lo que más se parezca a tu caso.</p>
      </div>

      <div className="q3">
        <Pregunta ico={Compass} t="¿Para qué quieres la IA?" ayuda="Puedes elegir varias." lista={listas[0]!}>
          {OPC_PARA.map((o) => (
            <button key={o} type="button" className={`op${e.para.includes(o) ? ' on' : ''}`} aria-pressed={e.para.includes(o)} onClick={() => togglePara(o)}>
              {e.para.includes(o) && <Check size={14} aria-hidden />}
              {o}
            </button>
          ))}
        </Pregunta>
        <Pregunta ico={Gauge} t="Tu nivel con la IA" ayuda="Elige una." lista={listas[1]!}>
          {OPC_NIVEL.map((o) => (
            <button key={o} type="button" className={`op${e.nivel === o ? ' on' : ''}`} aria-pressed={e.nivel === o} onClick={() => set({ nivel: o })}>
              {e.nivel === o && <Check size={14} aria-hidden />}
              {o}
            </button>
          ))}
        </Pregunta>
        <Pregunta ico={Target} t="¿Qué buscas conseguir?" ayuda="Elige una." lista={listas[2]!}>
          {OPC_BUSCA.map((o) => (
            <button key={o} type="button" className={`op${e.busca === o ? ' on' : ''}`} aria-pressed={e.busca === o} onClick={() => set({ busca: o })}>
              {e.busca === o && <Check size={14} aria-hidden />}
              {o}
            </button>
          ))}
        </Pregunta>
      </div>

      {faltan > 0 && (
        <p className="falta-n" role="status">
          {faltan === 1 ? 'Te falta una pregunta para elegir tu camino.' : `Te faltan ${faltan} preguntas para elegir tu camino.`}
        </p>
      )}
      <div className="fbar">
        <Boton v="ghost" ico={ArrowLeft} onClick={() => ve('cuentanos')}>Volver a contarlo</Boton>
        <span className="sp" />
        <Boton
          v="inverse" tam="lg" icoDer={ArrowRight} disabled={faltan > 0}
          onClick={() => {
            // quien ya tiene roadmap se queda en su camino (cambiarlo vuelve sus pasos a 0): ve el
            // recomendado marcado y decide en el paso 3
            if (!e.armado) set({ camino: CAMINOS[afinidad(e).rec]?.id ?? CAMINO_INICIAL });
            ve('camino');
          }}
        >
          Elegir mi camino
        </Boton>
      </div>
    </>
  );
}

// ── Paso 3 ──
const HORAS = Array.from({ length: HORAS_MAX }, (_, i) => i + 1);
/** Posición de una hora sobre el control (1 h = 0 %, tope = 100 %). */
const pos = (h: number): string => ((h - 1) / (HORAS_MAX - 1)) * 100 + '%';

function CaminoYRitmo() {
  const { e, set } = useOS();
  const af = afinidad(e.nivel ? e : { para: ['Para mi negocio'], nivel: 'La uso a veces', busca: 'Ahorrar tiempo en mi trabajo' });
  const dijo = lee(e.texto).horas;
  // el camino y los pasos con los que llegó: si elige otro, sus pasos vuelven a 0; si regresa, los recupera
  const [antes] = useState(() => ({ camino: e.camino, hechos: e.armado ? e.hechos : 0 }));
  const { r } = useRoadmap(caminoDe(e.camino).id);
  // los minutos del roadmap de ese camino; mientras llega, no se inventa la cuenta
  const total = r.tipo === 'listo' ? minutosDe(r.pasos) : 0;
  const semanas = total ? Math.max(4, Math.ceil(total / 60 / e.horas)) : 0;
  const horasPara4 = Math.ceil(total / 60 / 4);
  const porSemana = Math.round((e.horas * 60) / 4);
  const ritmoNota = !total
    ? ''
    : semanas > 4
      ? `Con ${ritmoTxt(e.horas)} tu temporada se estira a unas ${semanas} semanas. Con ${horasPara4} ${horasPara4 === 1 ? 'hora' : 'horas'} la terminas en 4.`
      : `Con ${ritmoTxt(e.horas)} terminas tu temporada en 4 semanas: unos ${porSemana} minutos por paso.`;

  return (
    <>
      <Regalo pasos={2} />
      <div className="cab">
        <p className="eb go">Paso 3 de 3 · camino y ritmo</p>
        <h1 className="h1">Elige tu camino</h1>
        <p className="sub">Con tu ficha te recomendamos uno. Tú decides, y puedes cambiarlo después; si lo cambias, tus pasos hechos vuelven a 0.</p>
      </div>

      {antes.hechos > 0 && (
        <div className="aviso" role="note">
          <span className="tip-i"><Info size={20} aria-hidden /></span>
          <p>
            Llevas <b>{antes.hechos} {antes.hechos === 1 ? 'paso hecho' : 'pasos hechos'}</b> en «{caminoDe(antes.camino).nm}».
            {e.camino === antes.camino ? ' Si eliges otro camino, vuelven a 0.' : ' En este camino empiezas en 0; si vuelves a elegir el tuyo aquí, los recuperas.'}
          </p>
        </div>
      )}

      {/* Los 4 caminos en una fila */}
      <p className="eb" style={{ margin: '4px 0 12px' }}>Los cuatro caminos</p>
      <div className="gr4" role="radiogroup" aria-label="Caminos">
        {CAMINOS.map((c, i) => {
          const I = ICONO_CAMINO[c.id] ?? Sprout;
          const sel = c.id === e.camino;
          const rec = i === af.rec;
          return (
            <button key={c.nm} type="button" className={`cam${sel ? ' sel' : ''}${rec ? ' rec' : ''}`} role="radio" aria-checked={sel} onClick={() => set(eligeCamino(antes, c.id))}>
              <span className="ill" aria-hidden>
                <svg className="ill-t" viewBox="0 0 240 120" preserveAspectRatio="none">
                  <path d="M-10 92 C 40 40, 90 40, 120 70 S 200 110, 250 40" fill="none" stroke="currentColor" strokeWidth="3" strokeDasharray="2 10" strokeLinecap="round" />
                </svg>
                <span className="ill-i"><I size={34} /></span>
              </span>
              {rec && <span className="rec-b"><Insignia tono="brand" ico={Sparkles}>Recomendado</Insignia></span>}
              {sel && <span className="chk2"><Check size={16} aria-hidden /></span>}
              <b className="nm">{c.nm}</b>
              <span className="sm sec">{c.corto}</span>
              <span className="cap">Para: {c.perfil}</span>
              <span className="afin">
                <span className="bar"><i style={{ width: (af.pct[i] ?? 0) + '%' }} /></span>
                <span>{af.pct[i]} %</span>
              </span>
            </button>
          );
        })}
      </div>

      {/* Horas a la semana: control deslizable */}
      <section className="card ritmo" aria-labelledby="h-horas">
        <div className="rowt wrap" style={{ gap: 24 }}>
          <div className="sp" style={{ minWidth: 260 }}>
            <p className="eb" id="h-horas">¿Cuántas horas a la semana le puedes dedicar?</p>
            <p className="ritmo-v"><b className="num">{e.horas}</b> {e.horas === 1 ? 'hora' : 'horas'} a la semana</p>
            {ritmoNota && <p className="cap">{ritmoNota}</p>}
          </div>
          {dijo > 0 && (
            <div className="dijo">
              <span className="cap">Lo que dijiste</span>
              <b>{Math.round(dijo * 10) / 10} h</b>
              {Math.round(dijo) !== e.horas && (
                <button type="button" className="tx" onClick={() => set({ horas: Math.max(1, Math.min(HORAS_MAX, Math.round(dijo))) })}>Usar esto</button>
              )}
            </div>
          )}
        </div>
        <div className="slider">
          <input
            type="range" min={1} max={HORAS_MAX} step={1} value={e.horas} aria-label="Horas a la semana" aria-valuetext={ritmoTxt(e.horas)}
            style={{ '--p': pos(e.horas) } as CSSProperties}
            onChange={(ev) => set({ horas: Number(ev.target.value) })}
          />
          {/* una raya por hora: las que ya cubre el control se pintan */}
          <div className="slider-r" aria-hidden>
            {HORAS.map((h) => (
              <i key={h} className={`${h % 3 === 0 ? 'may' : ''}${h <= e.horas ? ' on' : ''}`} style={{ left: pos(h) }} />
            ))}
          </div>
          <div className="slider-m" aria-hidden>
            {HORAS.filter((h) => h % 3 === 0).map((h) => (
              <span key={h} className={h <= e.horas ? 'on' : ''} style={{ left: pos(h) }}>{h} h</span>
            ))}
          </div>
        </div>
      </section>

      <div className="fbar">
        <Boton ico={ArrowLeft} onClick={() => ve('entendimos')}>Volver a Esto entendimos</Boton>
        <span className="sp" />
        <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('armando')}>Armar mi ruta personalizada</Boton>
      </div>
      <Ayuda>La afinidad es de muestra. Los cursos y las semanas de cada camino ya son los del Aula de Skool.</Ayuda>
    </>
  );
}
