// Sección 5/6 · Inicio, versión C «Lo que has construido» (el perfil, con la
// foto y las medallas, es screens/Perfil.tsx). Tu siguiente tarea · lo que ya
// hiciste con IA · la pregunta del día · tu nivel en Skool · tareas por hacer.
// «Invita y gana» vive en el menú de tu cuenta; la siguiente sesión, en el
// aviso de la esquina.
import type { LucideIcon } from 'lucide-react';
import {
  ArrowRight, Check, ChevronDown, ExternalLink, FileText, Flag, FolderOpen, Image, MessageSquareText, Plus, Receipt, Workflow, X,
} from 'lucide-react';
import { useId, useState } from 'react';

import { Llama } from '../components/Llama';
import { FormaMedalla, nivelTxt } from '../components/Medalla';
import { useProximaSesion } from '../components/Sesiones';
import { SinRoadmap } from '../components/SinRoadmap';
import { Avatar, Barra, Boton } from '../components/ui';
import { CAL, caminoDe, MIEMBROS, OFERTA, PREGUNTAS, SKOOL, type TipoObra } from '../data/contenido';
import { min } from '../lib/ficha';
import { medallas } from '../lib/medallas';
import { useRoadmap, type PasoVista } from '../lib/roadmap';
import { cuando, esDescanso, horaCdmx, type Sesion } from '../lib/sesiones';
import { ve } from '../lib/router';
import { pila, useOS, type Estado } from '../state/store';

/** Tabla de líderes de la comunidad en Skool (verificar la ruta con el dueño). */
const LIDERES = `${SKOOL}/-/leaderboards`;

interface Mision { k: string; t: string; n: string; d: string; ok: boolean; cta: string; url?: string; go?: () => void }

function misiones(e: Estado, avisa: (m: string) => void, ses: Sesion | undefined, ahora: Date, primero: PasoVista | undefined): Mision[] {
  const h = e.armado ? e.hechos : 0;
  const vis = e.plan === 'visitante';
  const base: Omit<Mision, 'ok'>[] = [
    { k: 'conecta', t: 'Conecta tu cuenta de Skool', n: 'tu cuenta de Skool', d: 'Así vemos tus clases, tus puntos y tu actividad.', cta: 'Conectar', url: SKOOL },
    { k: 'roadmap', t: 'Arma tu roadmap', n: 'tu roadmap', d: 'La llama arma tu mapa con tu ficha y el Aula.', cta: 'Armarlo', go: () => ve('cuentanos') },
    { k: 'paso1', t: 'Haz tu primera tarea', n: 'tu primera tarea', d: primero ? `${primero.t} · ${primero.m} min` : 'El primer paso de tu roadmap.', cta: 'Hacerla ahora', go: () => ve('roadmap') },
    { k: 'presenta', t: 'Preséntate en Skool', n: 'tu presentación en Skool', d: 'En Presentación: quién eres y qué quieres construir.', cta: 'Presentarme', url: SKOOL },
    { k: 'whats', t: 'Únete al canal de WhatsApp', n: 'el canal de WhatsApp', d: 'Ahí avisamos de las sesiones y los retos.', cta: 'Unirme', go: () => avisa('Aquí se abrirá el canal de WhatsApp de Irremplazables.') },
    { k: 'sesion', t: 'Entra a tu primera sesión en vivo', n: 'tu primera sesión en vivo', d: ses && !esDescanso(ses) ? `La próxima: ${ses.titulo}, ${min(cuando(ses, ahora))} a las ${horaCdmx(ses)}.` : 'Mira el calendario en Skool.', cta: 'Ver la sesión', url: CAL },
    { k: 'beneficio', t: 'Canjea tu primer beneficio', n: 'tu primer beneficio', d: 'Descuentos en las herramientas de tu temporada.', cta: 'Ver beneficios', go: () => ve('beneficios') },
  ];
  const auto: Record<string, boolean> = {
    conecta: !vis, roadmap: e.armado, paso1: e.armado && h >= 1, presenta: e.armado && h >= 2, whats: e.armado && h >= 3, sesion: e.armado && h >= 6, beneficio: e.armado && h >= 10,
  };
  return base.map((m) => ({ ...m, ok: !!auto[m.k] || !!e.misiones[m.k] }));
}

/** «A», «A y B», «A, B y 3 más». */
const faltan = (l: readonly string[]): string =>
  l.length <= 2 ? l.join(' y ') : `${l[0]}, ${l[1]} y ${l.length - 2} más`;

const OBRA: Record<TipoObra, { ico: LucideIcon; tono: '' | 'osc' | 'oro' }> = {
  COI: { ico: FileText, tono: 'osc' },
  Texto: { ico: MessageSquareText, tono: '' },
  Proyecto: { ico: FolderOpen, tono: '' },
  Imagen: { ico: Image, tono: 'oro' },
  Entrega: { ico: Flag, tono: 'osc' },
  Cotización: { ico: Receipt, tono: '' },
  Automatización: { ico: Workflow, tono: '' },
};

export function Inicio() {
  const { e, set, avisa } = useOS();
  const vis = e.plan === 'visitante';
  const arm = e.armado;
  const h = arm ? Math.min(16, e.hechos) : 0;
  const termino = arm && h >= 16;
  const enfria = arm && !termino && e.caso === 'enfria';
  const k = caminoDe(e.camino);
  const { r, otraVez } = useRoadmap(k.id);
  // los pasos del camino; mientras llegan (o si no llegaron) no se inventa ninguno
  const PASOS: readonly PasoVista[] = r.tipo === 'listo' ? r.pasos : [];
  const SP = PASOS[Math.min(h, 15)];
  const { s: ses, ahora } = useProximaSesion();
  const ms = misiones(e, avisa, ses, ahora, PASOS[0]);
  const listas = ms.filter((m) => m.ok).length;
  const pend = ms.filter((m) => !m.ok);
  const marca = (m: Mision) => set({ misiones: { ...e.misiones, [m.k]: true } });

  // Lo que has construido: lo que dejó cada paso terminado, lo más nuevo primero.
  const hechas = PASOS.slice(0, h).flatMap((p) => (p.obra ? [{ ...p.obra, s: p.s }] : [])).reverse();
  const sigP = termino ? undefined : PASOS.slice(h).find((p) => p.obra);
  const semanas = h > 0 ? PASOS[h - 1]?.s ?? 1 : 1;
  const [todas, setTodas] = useState(false);
  const vistas = todas ? hechas : hechas.slice(0, 4);

  // Pregunta del día: la de la última clase que ya viste.
  const preg = [...PREGUNTAS].reverse().find((p) => p.desde <= h);
  const [elegida, setElegida] = useState<{ q: string; i: number } | null>(null);
  const resp = elegida && preg && elegida.q === preg.q ? elegida.i : null;

  const meds = medallas(e);
  const encendidas = meds.filter((a) => a.nivel > 0).length;
  const [verTareas, setVerTareas] = useState(false);
  const idTareas = useId();

  return (
    <div className="ini">
      <h1 className="oculto">Inicio</h1>

      {!arm && (
        <div className="card vacio">
          <Llama pose="explica" alto={200} alt="La llama levanta el dedo junto a un foco: tiene una idea" />
          <p className="eb go">Hola, {pila(e)}</p>
          <h2>Arma tu roadmap y aquí aparece tu siguiente tarea</h2>
          <p>Cuéntanos qué quieres lograr y en un par de minutos la llama arma tu mapa con las clases de la comunidad.</p>
          <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Armar mi roadmap</Boton>
        </div>
      )}

      {enfria && (
        <div className="vuelve">
          <Llama pose="animo" alto={150} />
          <div className="sp">
            <p className="eb go">Hola, {pila(e)} · llevas 12 días sin avanzar</p>
            <h2 className="h2" style={{ margin: '4px 0 6px' }}>Retoma con 20 minutos</h2>
            <p className="sm sec">Tu avance sigue guardado. {SP ? `Tu siguiente tarea es «${SP.t}»: hoy` : 'Hoy'} no tienes que terminarla, con 20 minutos de la clase ya avanzas.</p>
          </div>
          <div className="row wrap">
            <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('roadmap')}>Hacer 20 minutos ahora</Boton>
            <Boton v="ghost" onClick={() => ve('camino')}>Bajar mi ritmo</Boton>
          </div>
        </div>
      )}

      {termino && (
        <div className="fin-t">
          <Llama pose="celebra" alto={190} oscura />
          <div className="stack8">
            <p className="eb oro">Temporada 1 terminada · 16 de 16 pasos</p>
            <h2>Lo lograste, {pila(e)}.</h2>
            <p>Ya tienes {min(k.entrega.replace(/\.$/, ''))}. Cuéntalo en Skool: tu resultado le sirve a quien va empezando.</p>
            <div className="row wrap" style={{ gap: 16, marginTop: 6 }}>
              <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('entendimos')}>Armar mi temporada 2</Boton>
              <a className="tx inv" href={SKOOL} target="_blank" rel="noopener noreferrer">Publicar mi resultado en Skool</a>
            </div>
            {e.plan === 'mensual' && (
              <p className="sm" style={{ marginTop: 2 }}>
                Antes de tu temporada 2: {OFERTA.titulo.toLowerCase()} con el plan anual.{' '}
                <button type="button" className="tx inv" onClick={() => ve('beneficios')}>Ver el plan anual</button>
              </p>
            )}
          </div>
        </div>
      )}

      {arm && !termino && !enfria && r.tipo !== 'listo' && <SinRoadmap r={r} otraVez={otraVez} />}

      {arm && !termino && !enfria && SP && (
        <section className="sigc" aria-labelledby="sigc-t">
          <div className="sigc-c">
            <p className="eb oro">Hola, {pila(e)} · semana {SP.s} de 4 · tu siguiente tarea, {SP.m} min</p>
            <h2 className="sigc-t" id="sigc-t">{SP.t}</h2>
            <div className="gente">
              <span className="gente-c" aria-hidden>
                {MIEMBROS.slice(1, 5).map((m) => <Avatar key={m.n} nombre={m.n} tam={34} />)}
              </span>
              <span>[N] personas de tu camino la hicieron esta semana</span>
            </div>
            {e.sencillo && <p className="cap" style={{ color: 'var(--text-on-inverse-muted)' }}>Versión sencilla: las clases van en el orden del curso.</p>}
          </div>
          <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('roadmap')}>{h === 0 ? 'Empezar mi temporada' : 'Seguir con esta tarea'}</Boton>
        </section>
      )}

      {arm && r.tipo === 'listo' && (
        <section className="card" aria-labelledby="obras-t">
          <div className="obras-h">
            <div>
              <p className="eb">Lo que has construido</p>
              <h2 className="h3 obras-t" id="obras-t">
                {hechas.length === 0
                  ? 'Aquí va a aparecer lo que hagas con IA'
                  : `${hechas.length} ${hechas.length === 1 ? 'cosa hecha' : 'cosas hechas'} con IA ${semanas === 1 ? 'en tu primera semana' : `en ${semanas} semanas`}`}
              </h2>
            </div>
            {hechas.length > 4 && (
              <button type="button" className="tx" aria-expanded={todas} onClick={() => setTodas((t) => !t)}>
                {todas ? 'Ver menos' : `Ver todo (${hechas.length})`}
              </button>
            )}
          </div>
          <ul className="obras">
            {vistas.map((o) => {
              const { ico: I, tono } = OBRA[o.tipo];
              return (
                <li key={o.t} className={`obra${tono ? ' ' + tono : ''}`}>
                  <span className="obra-v" aria-hidden>
                    <I size={36} />
                    {o.tipo === 'Imagen' && <span className="obra-x">[tu imagen]</span>}
                  </span>
                  <span className="obra-m">{o.tipo} · semana {o.s}</span>
                  <b className="obra-n">{o.t}</b>
                </li>
              );
            })}
            {sigP?.obra && (
              <li className="obra sigu">
                <Plus size={28} aria-hidden />
                <b>Lo siguiente: {min(sigP.obra.t)}</b>
                <span className="cap">Aparece aquí al terminar «{sigP.t}»</span>
              </li>
            )}
          </ul>
        </section>
      )}

      <div className="ini-2">
        {preg && (
          <section className="card preg" aria-labelledby="preg-t">
            <div>
              <p className="eb">Pregunta del día · de tu clase de {preg.clase}</p>
              <h2 className="h3" id="preg-t">{preg.q}</h2>
            </div>
            <div className="preg-l">
              {preg.ops.map((o, i) => {
                const est = resp === null ? '' : i === preg.ok ? ' ok' : i === resp ? ' no' : ' off';
                return (
                  <button
                    key={o} type="button" className={`preg-o${est}`} aria-pressed={resp === i} aria-disabled={resp !== null}
                    onClick={() => { if (resp === null) setElegida({ q: preg.q, i }); }}
                  >
                    {o}
                    {est === ' ok' && <Check size={18} aria-hidden />}
                    {est === ' no' && <X size={18} aria-hidden />}
                  </button>
                );
              })}
            </div>
            <p className="preg-r" aria-live="polite">
              {resp === null ? (
                <span className="cap">Una pregunta al día, de lo que ya viste.</span>
              ) : (
                <><b>{resp === preg.ok ? '¡Exacto!' : `Casi: es «${preg.ops[preg.ok]}».`}</b> {preg.por}</>
              )}
            </p>
          </section>
        )}

        <section className="card skl" aria-labelledby="skl-t">
          {vis ? (
            <>
              <div>
                <p className="eb">Tu nivel en Skool</p>
                <h2 className="h3" id="skl-t">Sin cuenta conectada</h2>
                <p className="sm sec" style={{ marginTop: 4 }}>Únete a Irremplazables en Skool con el mismo correo y aquí aparecen tu nivel y tus puntos.</p>
              </div>
              <Boton v="inverse" tam="sm" icoDer={ExternalLink} href={SKOOL}>Unirme en Skool</Boton>
            </>
          ) : (
            <>
              <div className="skl-c">
                <span className="skl-av">
                  <Avatar nombre={e.nombre} tam={64} anillo />
                  <span className="skl-n" aria-hidden>[N]</span>
                </span>
                <div>
                  <p className="eb">Tu nivel en Skool</p>
                  <h2 className="h3" id="skl-t">Nivel [N] · [N] puntos</h2>
                  <p className="sm sec">Te faltan [N] para el nivel [N+1]</p>
                </div>
              </div>
              {/* MUESTRA: el avance real llega de Skool. */}
              <Barra valor={60} max={100} etiqueta="Avance al siguiente nivel de Skool" />
              <button type="button" className="skl-md" onClick={() => ve('perfil')}>
                <span className="skl-mt">Tus medallas · {encendidas} de {meds.length}</span>
                <span className="skl-mf">
                  {meds.map((a) => <FormaMedalla key={a.m.k} a={a} tam={30} />)}
                </span>
                <span className="oculto">: {meds.map(nivelTxt).join(', ')}. Ver en Mi perfil</span>
              </button>
              <a className="skl-l" href={LIDERES} target="_blank" rel="noopener noreferrer">
                Ver la tabla de líderes en Skool <ExternalLink size={16} aria-hidden />
              </a>
            </>
          )}
        </section>
      </div>

      {pend.length > 0 && !termino && (
        <section className="card pend" aria-labelledby="pend-t">
          <div className="pend-h">
            <div className="sp">
              <p className="eb">Tareas por hacer · {listas} de {ms.length}</p>
              <h2 className="pend-t" id="pend-t">Te {pend.length === 1 ? 'falta' : 'faltan'}: {faltan(pend.map((m) => m.n))}</h2>
            </div>
            <Boton tam="sm" icoDer={ChevronDown} aria-expanded={verTareas} aria-controls={idTareas} onClick={() => setVerTareas((v) => !v)} className={verTareas ? 'gira' : undefined}>
              {verTareas ? 'Ocultar las tareas' : 'Ver las tareas'}
            </Boton>
          </div>
          {verTareas && (
            <ul className="arr" id={idTareas}>
              {ms.map((m) => (
                <li key={m.k} className={`chk${m.ok ? ' ok' : ''}`}>
                  <span className="chk-i"><Check size={16} aria-hidden /></span>
                  <div className="sp">
                    <b>{m.t}</b>
                    <span className="cap">{m.d}</span>
                  </div>
                  {!m.ok && m.url && (
                    <a className="btn secondary sm" href={m.url} target="_blank" rel="noopener noreferrer" onClick={() => marca(m)}>{m.cta}</a>
                  )}
                  {!m.ok && !m.url && (
                    <Boton tam="sm" onClick={m.go}>{m.cta}</Boton>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
