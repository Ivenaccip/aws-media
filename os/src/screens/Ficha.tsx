// Sección 3 · La ficha en 3 pasos (reducida con las decisiones del dueño):
// 1 Cuéntanos (igual al prototipo) · 2 Esto entendimos (solo 3 preguntas, sin
// nada marcado: la persona elige) · 3 Camino y ritmo (vista 1×4 + 4 caminos en
// fila + slider de horas de 1 a 12). La barra de regalo es la única barra de
// avance y se llena mientras contesta.
import type { LucideIcon } from 'lucide-react';
import {
  ArrowLeft, ArrowRight, ArrowUp, Check, Clock, Compass, Flag, Gauge, Handshake, Lock, Megaphone, Mic, Pencil, Sparkles, Sprout, Store, Target,
} from 'lucide-react';
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react';

import { Regalo } from '../components/Regalo';
import { Ayuda, Boton, Err, Insignia, Logo } from '../components/ui';
import { CAMINOS, MIN_TEMPORADA, SEMF } from '../data/contenido';
import { EJEMPLOS, LAB, LLAVES, OPC_BUSCA, OPC_NIVEL, OPC_PARA, afinidad, lee } from '../lib/ficha';
import { ve, type Ruta } from '../lib/router';
import { desdeTexto, HORAS_MAX, ritmoTxt, useOS } from '../state/store';

type PasoFicha = Extract<Ruta, 'cuentanos' | 'entendimos' | 'camino'>;
const N: Record<PasoFicha, 0 | 1 | 2> = { cuentanos: 0, entendimos: 1, camino: 2 };
const PASOS3: readonly (readonly [string, string])[] = [['1', 'Cuéntanos'], ['2', 'Esto entendimos'], ['3', 'Camino y ritmo']];
export const ICONO_CAMINO: readonly LucideIcon[] = [Sprout, Store, Handshake, Megaphone];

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
      <p className="eb" style={{ marginTop: 16 }}>Lo que vamos entendiendo</p>
      <ul className="d4">
        {LLAVES.map((k) => (
          <li key={k} className={l.f[k] ? 'ok' : ''}>
            <span className="chk-i"><Check size={16} aria-hidden /></span>
            <span>
              <span>{LAB[k][1]}</span>
              {l.f[k] && <span className="vv">{l.f[k]}</span>}
            </span>
          </li>
        ))}
      </ul>
      <p className="cap">Cada cosa que nos cuentas llena un poco tu barra de regalo. No tienes que cubrir las cuatro: en el siguiente paso te hacemos tres preguntas rápidas.</p>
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
        <span className="sp">
          <b className="qt">{t}</b>
          <span className="cap">{ayuda}</span>
        </span>
        <span className={`q-est${lista ? ' ok' : ''}`}>{lista ? <><Check size={14} aria-hidden />Listo</> : 'Por contestar'}</span>
      </div>
      <div className="ops">{children}</div>
    </section>
  );
}

function Entendimos() {
  const { e, set } = useOS();
  const l = lee(e.texto || EJEMPLOS[0]![1]);
  const togglePara = (o: string) => set({ para: e.para.includes(o) ? e.para.filter((x) => x !== o) : [...e.para, o] });
  const listas = [e.para.length > 0, e.nivel !== '', e.busca !== ''];
  const faltan = listas.filter((x) => !x).length;

  return (
    <>
      <Regalo pasos={1} parcial={(3 - faltan) / 3} />
      <div className="cab">
        <p className="eb go">Paso 2 de 3 · tres preguntas rápidas</p>
        <h1 className="h1">Esto entendimos</h1>
        <p className="sub">Arriba está lo que nos contaste. Ahora elige en cada pregunta lo que más se parezca a tu caso.</p>
      </div>

      <div className="dijiste">
        <div className="row wrap" style={{ gap: 10 }}>
          <span className="eb">De lo que escribiste</span>
          <span className="sp" />
          <button type="button" className="tx" onClick={() => ve('cuentanos')}><Pencil size={14} aria-hidden style={{ display: 'inline', marginRight: 6, verticalAlign: -2 }} />Cambiar lo que escribí</button>
        </div>
        <ul className="dij4">
          {LLAVES.map((k) => (
            <li key={k} className={l.f[k] ? '' : 'falta'}>
              <span className="cap">{LAB[k][1]}</span>
              <b>{l.f[k] || 'No lo dijiste: no pasa nada'}</b>
            </li>
          ))}
        </ul>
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
            set({ camino: afinidad(e).rec });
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
  const k = CAMINOS[e.camino] ?? CAMINOS[0]!;
  const KI = ICONO_CAMINO[e.camino] ?? Sprout;
  const dijo = lee(e.texto).horas;
  const semanas = Math.max(4, Math.ceil(MIN_TEMPORADA / 60 / e.horas));
  const porSemana = Math.round((e.horas * 60) / 4);
  const ritmoNota =
    semanas > 4
      ? `Con ${ritmoTxt(e.horas)} tu temporada se estira a unas ${semanas} semanas. Con 3 horas la terminas en 4.`
      : `Con ${ritmoTxt(e.horas)} terminas tu temporada en 4 semanas: unos ${porSemana} minutos por paso.`;

  return (
    <>
      <Regalo pasos={2} />
      <div className="cab">
        <p className="eb go">Paso 3 de 3 · camino y ritmo</p>
        <h1 className="h1">Elige tu camino</h1>
        <p className="sub">Con tu ficha te recomendamos uno. Tú decides, y puedes cambiarlo después desde tu perfil sin perder lo avanzado.</p>
      </div>

      {/* Vista 1×4 del camino elegido */}
      <section className="vista4" aria-label={`Tu camino elegido: ${k.nm}`}>
        <div className="v4-cab">
          <span className="v4-i"><KI size={26} aria-hidden /></span>
          <div className="sp">
            <p className="eb oro">Camino elegido · perfil «{k.perfil}»</p>
            <h2 className="v4-t">{k.nm}</h2>
            <p className="sm" style={{ color: 'var(--text-on-inverse-muted)' }}>{k.desc}</p>
          </div>
          <div className="wrapx v4-tags">
            <Insignia tono="glass" ico={Clock}>{ritmoTxt(e.horas)}</Insignia>
            <Insignia tono="glass" ico={Target}>Aula: {k.aula}</Insignia>
          </div>
        </div>
        <ol className="v4-sem">
          {k.sem.map((t, i) => (
            <li key={t}>
              <span className="v4-n">{i + 1}</span>
              <span className="eb inv">Semana {i + 1} · {SEMF[i]}</span>
              <b>{t}</b>
              <span className="cap" style={{ color: 'var(--text-on-inverse-muted)' }}>4 pasos · 1 entrega</span>
              {i === 3 && <span className="v4-fin"><Flag size={14} aria-hidden />Entrega final</span>}
            </li>
          ))}
        </ol>
        <p className="v4-ent">
          <Flag size={16} aria-hidden />
          <span><b>Al terminar:</b> {k.entrega}</span>
        </p>
      </section>

      {/* Los 4 caminos en una fila */}
      <p className="eb" style={{ margin: '28px 0 12px' }}>Los cuatro caminos</p>
      <div className="gr4" role="radiogroup" aria-label="Caminos">
        {CAMINOS.map((c, i) => {
          const I = ICONO_CAMINO[i] ?? Sprout;
          const sel = i === e.camino;
          const rec = i === af.rec;
          return (
            <button key={c.nm} type="button" className={`cam${sel ? ' sel' : ''}${rec ? ' rec' : ''}`} role="radio" aria-checked={sel} onClick={() => set({ camino: i })}>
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
            <p className="cap">{ritmoNota}</p>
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
        <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('armando')}>Armar mi temporada</Boton>
      </div>
      <Ayuda>Caminos, aulas y afinidad de muestra. Los reales salen del catálogo del Aula de Skool.</Ayuda>
    </>
  );
}
