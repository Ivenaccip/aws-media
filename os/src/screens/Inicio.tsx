// Sección 5/6 · Inicio (antes «Mi perfil»; el perfil de verdad, con la foto y
// las medallas, es screens/Perfil.tsx). Encabezado · tu siguiente tarea ·
// tareas por hacer · tus medallas (la que más cerca tienes) · lateral con
// suscripción, próximos premios, invita y gana y sesiones.
import type { LucideIcon } from 'lucide-react';
import {
  ArrowRight, BadgeCheck, Check, ChevronRight, CircleUser, Copy, ExternalLink, Flag, Flame, Gift, LayoutGrid, MessageCircle, Route, Star, Trophy, Video,
} from 'lucide-react';

import { Llama } from '../components/Llama';
import { FormaMedalla, nivelTxt } from '../components/Medalla';
import { TarjetaSesiones } from '../components/Sesiones';
import { Avatar, Barra, Boton, Insignia, Tarjeta } from '../components/ui';
import { BEN, CAL, CAMINOS, OFERTA, PASOS, SKOOL } from '../data/contenido';
import { min } from '../lib/ficha';
import { semanaDe } from '../lib/mapa';
import { faltaTxt, masCerca, medallas } from '../lib/medallas';
import { cuando, HORA, proximas } from '../lib/sesiones';
import { ve } from '../lib/router';
import { pila, planTxt, ritmoTxt, useOS, type Estado } from '../state/store';

interface Mision { k: string; t: string; d: string; ok: boolean; cta: string; url?: string; go?: () => void }

function misiones(e: Estado, avisa: (m: string) => void): Mision[] {
  const h = e.armado ? e.hechos : 0;
  const vis = e.plan === 'visitante';
  const ses = proximas(1)[0];
  const base: Omit<Mision, 'ok'>[] = [
    { k: 'conecta', t: 'Conecta tu cuenta de Skool', d: 'Así vemos tus clases, tus puntos y tu actividad.', cta: 'Conectar', url: SKOOL },
    { k: 'roadmap', t: 'Arma tu roadmap', d: 'La llama arma tu mapa con tu ficha y el Aula.', cta: 'Armarlo', go: () => ve('cuentanos') },
    { k: 'paso1', t: 'Haz tu primera tarea', d: `${PASOS[0]!.t} · ${PASOS[0]!.m} min`, cta: 'Hacerla ahora', go: () => ve('roadmap') },
    { k: 'presenta', t: 'Preséntate en Skool', d: 'En Presentación: quién eres y qué quieres construir.', cta: 'Presentarme', url: SKOOL },
    { k: 'whats', t: 'Únete al canal de WhatsApp', d: 'Ahí avisamos de las sesiones y los retos.', cta: 'Unirme', go: () => avisa('Aquí se abrirá el canal de WhatsApp de Irremplazables.') },
    { k: 'sesion', t: 'Entra a tu primera sesión en vivo', d: ses ? `La próxima: ${ses.t}, ${min(cuando(ses))} a las ${HORA}.` : 'Mira el calendario en Skool.', cta: 'Ver la sesión', url: CAL },
    { k: 'beneficio', t: 'Canjea tu primer beneficio', d: 'Descuentos en las herramientas de tu temporada.', cta: 'Ver beneficios', go: () => ve('beneficios') },
  ];
  const auto: Record<string, boolean> = {
    conecta: !vis, roadmap: e.armado, paso1: e.armado && h >= 1, presenta: e.armado && h >= 2, whats: e.armado && h >= 3, sesion: e.armado && h >= 6, beneficio: e.armado && h >= 10,
  };
  return base.map((m) => ({ ...m, ok: !!auto[m.k] || !!e.misiones[m.k] }));
}

export function Inicio() {
  const { e, set, avisa } = useOS();
  const vis = e.plan === 'visitante';
  const arm = e.armado;
  const h = arm ? Math.min(16, e.hechos) : 0;
  const termino = arm && h >= 16;
  const enfria = arm && !termino && e.caso === 'enfria';
  const sigI = Math.min(h, 15);
  const SP = PASOS[sigI]!;
  const sem = semanaDe(h);
  const k = CAMINOS[e.camino] ?? CAMINOS[0]!;
  const ses = proximas(1)[0];
  const benSem = BEN.find((b) => b.sem === SP.s);
  const ms = misiones(e, avisa);
  const listas = ms.filter((m) => m.ok).length;
  const marca = (m: Mision) => set({ misiones: { ...e.misiones, [m.k]: true } });

  const eb = !arm ? 'Inicio' : termino ? 'Inicio · temporada 1 terminada' : `Inicio · semana ${sem} de 4`;
  const sirve: { ico: LucideIcon; t: string; d: string; url?: string; go?: () => void }[] = [
    ses ? { ico: Video, t: `${ses.t} · ${cuando(ses).toLowerCase()}, ${HORA}`, d: ses.tipo === 'cc' ? 'Lleva tu duda a la sesión de soporte' : ses.tipo === 'on' ? 'Para conocer cómo funciona todo' : 'La masterclass del mes', url: ses.url } : { ico: Video, t: 'Calendario de sesiones', d: 'En Skool', url: CAL },
    SP.h ? { ico: LayoutGrid, t: `Abrir ${SP.h}`, d: 'La herramienta de esta tarea', go: () => ve('herramientas') } : { ico: MessageCircle, t: 'Pregúntale a la clase', d: 'Te responde con el minuto exacto', go: () => ve('herramientas') },
    benSem ? { ico: Gift, t: `${benSem.t}: ${benSem.m}`, d: `Tu beneficio de la semana ${SP.s}`, go: () => ve('beneficios') } : { ico: Gift, t: 'Tus beneficios', d: 'Descuentos para lo que construyes', go: () => ve('beneficios') },
  ];

  const meds = medallas(e);
  const encendidas = meds.filter((a) => a.nivel > 0).length;
  const cerca = masCerca(meds);

  // Las semanas completas suben la medalla Constancia (1, 2 y 4 semanas).
  const premios = [
    { falta: 4 - h, t: 'Termina la semana 1', p: 'Medalla Constancia: bronce', ico: Flag },
    { falta: 8 - h, t: 'Termina la semana 2', p: 'Constancia sube a plata y [premio por definir]', ico: Gift },
    { falta: 12 - h, t: 'Termina la semana 3', p: '[Premio por definir]', ico: Flame },
    { falta: 16 - h, t: 'Termina tu temporada', p: 'Constancia sube a oro y tu temporada 2', ico: Trophy },
  ].filter((p) => p.falta > 0).slice(0, 3);

  const slug = e.nombre.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').split(/\s+/).join('-');
  const enlace = `irremplazables.com/r/${slug}`;

  return (
    <>
      <div className="pf-cab">
        <Avatar nombre={e.nombre} tam={72} anillo={e.plan === 'anual'} />
        <div className="sp stack8">
          <p className="eb go">{eb}</p>
          <h1 className="h1">Hola, {pila(e)}</h1>
          <div className="wrapx">
            {arm && <Insignia tam="md" tono="inverse" ico={Route}>{k.nm}</Insignia>}
            {arm && <Insignia tam="md" tono="neutral">{ritmoTxt(e.horas)}</Insignia>}
            <Insignia tam="md" tono="soft" ico={BadgeCheck}>{planTxt(e.plan)}</Insignia>
          </div>
        </div>
        <div className="pf-acc">
          <Boton tam="sm" ico={CircleUser} onClick={() => ve('perfil')}>Mi perfil</Boton>
        </div>
      </div>

      {!arm && (
        <div className="card vacio" style={{ marginBottom: 24 }}>
          <Llama pose="explica" alto={200} alt="La llama levanta el dedo junto a un foco: tiene una idea" />
          <h2>Arma tu roadmap y aquí aparece tu siguiente tarea</h2>
          <p>Cuéntanos qué quieres lograr y en un par de minutos la llama arma tu mapa con las clases de la comunidad.</p>
          <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => ve('cuentanos')}>Armar mi roadmap</Boton>
        </div>
      )}

      {enfria && (
        <div className="vuelve">
          <Llama pose="animo" alto={150} />
          <div className="sp">
            <p className="eb go">Llevas 12 días sin avanzar · tu avance sigue guardado</p>
            <h2 className="h2" style={{ margin: '4px 0 6px' }}>Retoma con 20 minutos</h2>
            <p className="sm sec">Tu siguiente tarea es «{SP.t}». Hoy no tienes que terminarla: con 20 minutos de la clase ya avanzas.</p>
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

      {arm && !termino && !enfria && (
        <section className="sig" aria-label="Tu siguiente tarea">
          <div>
            <p className="eb inv">Tu siguiente tarea · paso {sigI + 1} de 16 · semana {SP.s}</p>
            <h2 className="sig-t">{SP.t}</h2>
            <p className="sig-d">
              {SP.c ? `Clase «${SP.c}» · ${SP.m} min` : SP.ent ? `Entrega de la semana · ${SP.m} min · publícala en Skool` : `Sin clase: la haces con lo que ya sabes · ${SP.m} min`}
            </p>
            <div className="acc">
              <Boton v="primary" tam="lg" icoDer={ArrowRight} onClick={() => ve('roadmap')}>{h === 0 ? 'Empezar mi temporada' : 'Seguir con esta tarea'}</Boton>
              <Boton v="ghost" inv ico={Check} onClick={() => { set({ hechos: h + 1 }); avisa(`¡Bien! Marcaste «${SP.t}».`); }}>Ya la hice</Boton>
            </div>
            {e.sencillo && <p className="cap" style={{ color: 'var(--text-on-inverse-muted)', marginTop: 14 }}>Versión sencilla: las clases van en el orden del curso.</p>}
          </div>
          <div className="sig-s">
            <p className="eb inv">Te sirve para esta tarea</p>
            {sirve.map((x) =>
              x.url ? (
                <a key={x.t} className="sirve" href={x.url} target="_blank" rel="noopener noreferrer">
                  <span className="si"><x.ico size={18} aria-hidden /></span>
                  <span className="sp"><b>{x.t}</b><span className="cap">{x.d}</span></span>
                  <ExternalLink size={14} aria-hidden className="ss-x" />
                </a>
              ) : (
                <button key={x.t} type="button" className="sirve" onClick={x.go}>
                  <span className="si"><x.ico size={18} aria-hidden /></span>
                  <span className="sp"><b>{x.t}</b><span className="cap">{x.d}</span></span>
                  <ChevronRight size={16} aria-hidden className="ss-x" />
                </button>
              ),
            )}
          </div>
        </section>
      )}

      <div className="cols">
        <div className="c-main">
          {listas < ms.length && !termino && (
            <Tarjeta eb="Tareas por hacer" titulo={`${listas} de ${ms.length} listas`}>
              <Barra valor={listas} max={ms.length} etiqueta="Tareas por hacer" />
              <ul className="arr">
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
              <p className="cap" style={{ marginTop: 14 }}>Cuando completes las siete, esta lista se va.</p>
            </Tarjeta>
          )}
          <Tarjeta eb="Tus medallas" titulo={`${encendidas} de ${meds.length} encendidas`} extra={<button type="button" className="tx" onClick={() => ve('perfil')}>Verlas en mi perfil</button>}>
            <ul className="md-fila">
              {meds.map((a) => (
                <li key={a.m.k} title={nivelTxt(a)}>
                  <FormaMedalla a={a} tam={52} />
                  <span className="oculto">{nivelTxt(a)}</span>
                </li>
              ))}
            </ul>
            {cerca && (
              <div className="md-cerca">
                <FormaMedalla a={cerca} tam={44} />
                <div className="sp stack8">
                  <span className="sp"><b>{cerca.m.t}</b><span className="cap">{faltaTxt(cerca)}</span></span>
                  <Barra valor={Math.round(cerca.pct * 100)} max={100} etiqueta={`${cerca.m.t}: avance al siguiente nivel`} />
                </div>
              </div>
            )}
          </Tarjeta>
        </div>

        <div className="c-side">
          <Tarjeta eb="Tu suscripción" titulo={vis ? 'Sin membresía conectada' : planTxt(e.plan)} extra={e.plan === 'anual' ? <Insignia tono="brand" ico={Star}>Anual</Insignia> : undefined}>
            {e.plan === 'anual' && (
              <>
                <p className="sm sec">Vence el [fecha]. Incluye sin anuncios, todos los descuentos y el Club Anual Irremplazable.</p>
                <div style={{ marginTop: 12 }}><button type="button" className="tx" onClick={() => ve('beneficios')}>Ver mis beneficios</button></div>
              </>
            )}
            {e.plan === 'mensual' && (
              <>
                <p className="sm sec">Se renueva el [fecha]. Tienes los beneficios para todos.</p>
                <div className="sube">
                  <b>{OFERTA.titulo} con el plan anual</b>
                  <span className="cap">Abre Blotato, Namecheap y el Club Anual.</span>
                  <Boton v="inverse" tam="sm" icoDer={ArrowRight} onClick={() => ve('beneficios')}>Ver plan anual</Boton>
                </div>
              </>
            )}
            {vis && (
              <>
                <p className="sm sec">Únete a Irremplazables en Skool con el mismo correo y aquí aparece tu plan.</p>
                <div style={{ marginTop: 12 }}><Boton v="inverse" tam="sm" icoDer={ExternalLink} href={SKOOL}>Unirme en Skool</Boton></div>
              </>
            )}
          </Tarjeta>

          {arm && premios.length > 0 && (
            <Tarjeta eb="Tus próximos premios" titulo="Lo que viene si sigues">
              <ul className="premios">
                {premios.map((p) => (
                  <li key={p.t}>
                    <span className="pi"><p.ico size={16} aria-hidden /></span>
                    <span className="sp">
                      <b>{p.p}</b>
                      <span className="cap">{p.t} · te {p.falta === 1 ? 'falta 1 paso' : `faltan ${p.falta} pasos`}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </Tarjeta>
          )}

          <Tarjeta eb="Invita y gana" titulo="Comparte tu enlace">
            <div className="ref">
              <input readOnly value={enlace} aria-label="Tu enlace de invitación" onFocus={(ev) => ev.target.select()} />
              <button
                type="button" className="rb" aria-label="Copiar enlace"
                onClick={() => {
                  void navigator.clipboard?.writeText('https://' + enlace).catch(() => undefined);
                  avisa('Copiamos tu enlace de invitación.');
                }}
              >
                <Copy size={18} aria-hidden />
              </button>
            </div>
            <p className="cap" style={{ marginTop: 10 }}>Por cada persona que se une con tu enlace: [recompensa por definir]. Llevas 0 invitaciones.</p>
          </Tarjeta>

          <TarjetaSesiones />

          <button type="button" className="tx" style={{ alignSelf: 'flex-start' }} onClick={() => ve('recorrido')}>Ver el recorrido otra vez</button>
        </div>
      </div>
    </>
  );
}
