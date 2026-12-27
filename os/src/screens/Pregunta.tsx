// Herramientas · «Pregúntale a la clase» (R4 · OS·43.2). La persona escribe su duda y la pantalla
// le contesta: desde el 24 dic 2026, una respuesta escrita por una IA que contesta SIEMPRE. Los párrafos
// que salen de las clases llevan sus citas numeradas; los que no (`citas: []`) se marcan «Información
// general». Abajo, «Clases de donde salió» (curso, título, minuto, fragmento y liga), salvo con
// «ninguna», que lleva un aviso arriba y no lista fuentes. `fuera_de_tema`: solo la línea amable del
// back. Si el back no manda `respuesta` ni `fuentes` (el de antes), se enseña la clase y el minuto
// como siempre, sin IA.
//
// Estados: revisando · sin sesión (401) · apagada (sin umbrales o sin clave) · lista para preguntar
// · buscando (hasta ~25 s) · respuesta (alta, parcial, ninguna) · error con el texto del servidor (la
// pregunta se queda escrita) · muestra (sin API, solo en local). Todo se pinta como texto, nunca como
// HTML, y la pregunta no se guarda en el navegador.
import { ArrowLeft, ArrowUpRight, Clock, FlaskConical, Footprints, Info, RotateCcw, Send, ShieldCheck, Sparkles, TriangleAlert } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type RefObject } from 'react';

import { Llama } from '../components/Llama';
import { Ayuda, Boton, Err, Insignia, Tip } from '../components/ui';
import { ESTADO_MUESTRA, RESPUESTA_MUESTRA } from '../data/muestraPregunta';
import {
  agruparRuta, AVISO_NINGUNA, AVISO_PARCIAL, EJEMPLOS, escrita, faltaTexto, GUARDA_TXT, guardaDe, hayMas, largo, ligaSegura, limpio,
  MAX_TEXTO, minuto, pedirEstado, preguntar, SIN_REINTENTO, textoCuenta, textoEspera, tramo, vista,
  type Cuenta, type Escrita, type EstadoPregunta, type Respuesta, type Resultado,
} from '../lib/pregunta';
import { olvidaPregunta, paginaDe, palabrasDe, preguntaDe, preguntaPendiente } from '../lib/diccionario';
import { ve } from '../lib/router';

/** A dónde vuelve después de entrar: /entrar solo acepta rutas de este dominio y no «/»; /os/ lleva al OS en los dos modos. */
const ENTRAR = `/entrar?volver=${encodeURIComponent('/os/#/herramientas/pregunta')}`;
const NO_DISPONIBLE = 'Las preguntas a la clase no están disponibles por ahora. Inténtalo en unos minutos.';

type Envio =
  | { fase: 'nada' }
  | { fase: 'buscando' }
  | { fase: 'lista'; r: Respuesta; pregunta: string; muestra: boolean }
  | { fase: 'error'; codigo: string; texto: string };

const cuentaDe = (c: Cuenta): Cuenta => ({ tope: c.tope, usos: c.usos, quedan: c.quedan });

export function Pregunta() {
  const [estado, setEstado] = useState<Resultado<EstadoPregunta> | null>(null);
  const [cuenta, setCuenta] = useState<Cuenta | null>(null);
  const [txt, setTxt] = useState(() => preguntaDe(window.location.hash) || preguntaPendiente()); // desde el diccionario llega escrita, no enviada
  const [aviso, setAviso] = useState('');
  const [envio, setEnvio] = useState<Envio>({ fase: 'nada' });
  const pedido = useRef<AbortController | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const caja = useRef<HTMLTextAreaElement>(null);
  const [espera, setEspera] = useState(0);
  /** Lo dice el back (GET /estado y cada respuesta); sin el dato, la pantalla no habla de guardar. */
  const [guarda, setGuarda] = useState(false);

  useEffect(olvidaPregunta, []);

  useEffect(() => {
    const ac = new AbortController();
    pedirEstado(ac.signal)
      .then((r) => {
        setEstado(r);
        if (r.tipo === 'ok') {
          setCuenta(cuentaDe(r.datos));
          setGuarda(guardaDe(r.datos) === true);
        }
        if (r.tipo === 'sin_api') setCuenta(cuentaDe(ESTADO_MUESTRA));
      })
      .catch(() => undefined); // se canceló al salir de la pantalla
    return () => {
      ac.abort();
      pedido.current?.abort();
    };
  }, []);

  // al llegar una respuesta, el foco va a su título (lectores de pantalla y teclado)
  useEffect(() => {
    if (envio.fase === 'lista') titulo.current?.focus();
  }, [envio]);

  // mientras busca, cuenta los segundos para decir en qué va (la respuesta escrita tarda hasta ~25 s)
  const buscandoYa = envio.fase === 'buscando';
  useEffect(() => {
    if (!buscandoYa) return;
    setEspera(0);
    const t = window.setInterval(() => setEspera((n) => n + 1), 1000);
    return () => window.clearInterval(t);
  }, [buscandoYa]);

  const muestra = estado?.tipo === 'sin_api';
  const apagada = (estado?.tipo === 'ok' && !estado.datos.encendida) || estado?.tipo === 'error';
  const abierta = (estado?.tipo === 'ok' && estado.datos.encendida) || muestra;
  const agotada = !!cuenta && cuenta.quedan <= 0;
  const buscando = envio.fase === 'buscando';
  const n = largo(txt);

  async function enviar(ev?: FormEvent) {
    ev?.preventDefault();
    if (buscando || agotada) return;
    const falta = faltaTexto(txt);
    if (falta) {
      setAviso(falta);
      return;
    }
    setAviso('');
    const pregunta = limpio(txt);
    if (muestra) {
      setEnvio({ fase: 'buscando' });
      await new Promise((ok) => setTimeout(ok, 500));
      setCuenta(cuentaDe(RESPUESTA_MUESTRA));
      setEnvio({ fase: 'lista', r: RESPUESTA_MUESTRA, pregunta, muestra: true });
      return;
    }
    pedido.current?.abort();
    const ac = new AbortController();
    pedido.current = ac;
    setEnvio({ fase: 'buscando' });
    let r: Resultado<Respuesta>;
    try {
      r = await preguntar(pregunta, ac.signal);
    } catch {
      return; // se canceló
    }
    if (r.tipo === 'ok') {
      setCuenta(cuentaDe(r.datos));
      const g = guardaDe(r.datos);
      if (g !== undefined) setGuarda(g);
      setEnvio({ fase: 'lista', r: r.datos, pregunta, muestra: false });
    } else if (r.tipo === 'sin_sesion') {
      setEstado(r);
      setEnvio({ fase: 'nada' });
    } else if (r.tipo === 'sin_api') {
      setEnvio({ fase: 'error', codigo: 'sin_api', texto: NO_DISPONIBLE });
    } else {
      if (r.cuenta) setCuenta(cuentaDe(r.cuenta));
      if (r.codigo === 'texto_invalido') {
        setAviso(r.texto);
        setEnvio({ fase: 'nada' });
      } else if (r.codigo === 'tope_diario' && r.cuenta) {
        setEnvio({ fase: 'nada' }); // la cuenta del día ya lo dice y el botón se apaga
      } else {
        setEnvio({ fase: 'error', codigo: r.codigo, texto: r.texto });
      }
    }
  }

  return (
    <div className="pq">
      <Boton v="ghost" tam="sm" ico={ArrowLeft} onClick={() => ve('herramientas')}>Herramientas</Boton>
      <div className="cab" style={{ marginTop: 12 }}>
        <p className="eb go">Herramientas · Central</p>
        <h1 className="h1">Pregúntale a la clase</h1>
        <p className="sub">Escribe tu duda y te decimos en qué clase del Aula se explica y desde qué minuto verla.</p>
      </div>

      {muestra && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={FlaskConical}>
            <b>Vista de muestra.</b> No hay API detrás de esta página: la respuesta es un ejemplo con clases reales, pero el texto, los minutos y los fragmentos son de relleno.
          </Tip>
        </div>
      )}

      {estado === null && <p className="cap" role="status">Revisando…</p>}

      {estado?.tipo === 'sin_sesion' && (
        <div className="card vacio">
          <Llama pose="saluda" alto={170} alt="La llama te saluda" />
          <h2>Entra con tu cuenta</h2>
          <p>{estado.texto === 'Inicia sesión para continuar' ? 'Entra con tu cuenta de Irremplazables para preguntarle a la clase.' : estado.texto}</p>
          <a className="btn primary" href={ENTRAR}>Entrar</a>
        </div>
      )}

      {apagada && (
        <div className="card vacio">
          <Llama pose="trabaja" alto={170} alt="La llama está trabajando" />
          <h2>Todavía no está lista</h2>
          <p>{estado?.tipo === 'error' ? estado.texto : NO_DISPONIBLE}</p>
        </div>
      )}

      {abierta && (
        <form onSubmit={enviar} noValidate>
          <div className={`comp${aviso ? ' mal' : ''}`}>
            <label className="oculto" htmlFor="pq-texto">Tu pregunta para la clase</label>
            <textarea
              id="pq-texto" ref={caja} className="ta2 pq-ta" rows={3} value={txt}
              placeholder="Ej.: ¿Cómo le doy contexto a Claude para que entienda mi negocio?"
              aria-describedby={guarda ? 'pq-guarda pq-cuenta' : 'pq-cuenta'} aria-invalid={!!aviso}
              onChange={(ev) => { setTxt(ev.target.value); if (aviso) setAviso(''); }}
              onKeyDown={(ev) => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) void enviar(); }}
            />
            <div className="comp-pie">
              <span className={`cap${n > MAX_TEXTO ? ' pq-pasa' : ''}`} aria-hidden>{n} / {MAX_TEXTO}</span>
              <span className="sp" />
              <Boton v="primary" type="submit" ico={Send} disabled={buscando || agotada}>
                {buscando ? 'Buscando…' : 'Preguntar'}
              </Boton>
            </div>
          </div>
          {guarda && (
            <p id="pq-guarda" className="pq-guarda">
              <ShieldCheck size={16} aria-hidden />
              <span>{GUARDA_TXT}</span>
            </p>
          )}
          {aviso && <Err>{aviso}</Err>}
          <div className="pq-ej" role="group" aria-label="Preguntas de ejemplo">
            <span className="cap">Prueba con:</span>
            {EJEMPLOS.map((q) => (
              <button
                key={q} type="button" className="pq-ej-b" disabled={buscando}
                onClick={() => { setTxt(q); setAviso(''); caja.current?.focus(); }}
              >
                {q}
              </button>
            ))}
          </div>
          {cuenta && (
            <p id="pq-cuenta" className="cap pq-cuenta">
              {textoCuenta(cuenta)}{!agotada && ' Si algo falla, esa pregunta no cuenta.'}
            </p>
          )}
        </form>
      )}

      <div aria-live="polite" className="pq-zona">
        {buscando && (
          <div className="pq-buscando" role="status">
            <Llama pose="busca" alto={110} alt="" />
            <div className="stack8">
              <span className="sub">{textoEspera(espera)}</span>
              <span className="cap">Puede tardar hasta unos 25 segundos.</span>
            </div>
          </div>
        )}
        {envio.fase === 'error' && (
          <div className="card soft stack8">
            <Err>{envio.texto}</Err>
            <p className="cap">Tu pregunta sigue arriba, tal como la escribiste.</p>
            {!agotada && !SIN_REINTENTO.has(envio.codigo) && (
              <div>
                <Boton tam="sm" ico={RotateCcw} onClick={() => void enviar()}>Intentar otra vez</Boton>
              </div>
            )}
          </div>
        )}
        {envio.fase === 'lista' && <LaRespuesta r={envio.r} pregunta={envio.pregunta} muestra={envio.muestra} titulo={titulo} />}
      </div>
    </div>
  );
}

type Titulo = RefObject<HTMLHeadingElement | null>;

function LaRespuesta({ r, pregunta, muestra, titulo }: { r: Respuesta; pregunta: string; muestra: boolean; titulo: Titulo }) {
  const v = vista(r);
  const e = escrita(r);
  if (v === 'fuera_de_tema') return <FueraDeTema lineas={e?.parrafos.map((p) => p.texto) ?? []} pregunta={pregunta} titulo={titulo} />;
  if (v === 'escrita' && e) return <RespuestaEscrita r={r} e={e} pregunta={pregunta} muestra={muestra} titulo={titulo} />;
  return <LaClase r={r} pregunta={pregunta} muestra={muestra} titulo={titulo} />;
}

/** La pregunta no es de las clases: solo la línea amable que manda el back, sin aviso ni fuentes. */
function FueraDeTema({ lineas, pregunta, titulo }: { lineas: string[]; pregunta: string; titulo: Titulo }) {
  const [primera, ...resto] = lineas.length ? lineas : ['Esa pregunta no es de las clases del Aula. Pregúntame algo de lo que estás aprendiendo.'];
  return (
    <section className="pq-res" aria-label="Respuesta">
      <p className="cap pq-tu">Tu pregunta: «{pregunta}»</p>
      <div className="card pq-fuera">
        <Llama pose="explica" alto={110} alt="" />
        <div className="stack8">
          <h2 ref={titulo} tabIndex={-1} className="pq-fuera-t">{primera}</h2>
          {resto.map((t, i) => <p key={i}>{t}</p>)}
        </div>
      </div>
    </section>
  );
}

function RespuestaEscrita({ r, e, pregunta, muestra, titulo }: { r: Respuesta; e: Escrita; pregunta: string; muestra: boolean; titulo: Titulo }) {
  const [on, setOn] = useState<number | null>(null);
  const porN = new Map(e.fuentes.map((f) => [f.n, f]));
  const cob = r.cobertura;
  const palabras = palabrasDe(r.palabras);
  // con «ninguna» no se listan fuentes: tampoco se pintan citas que lleven a ellas
  const conFuentes = cob !== 'ninguna' && e.fuentes.length > 0;
  const hayGeneral = cob !== 'ninguna' && e.parrafos.some((p) => !p.citas.length);
  useEffect(() => {
    if (on === null) return;
    const t = window.setTimeout(() => setOn(null), 2400);
    return () => window.clearTimeout(t);
  }, [on]);
  // tocar una cita lleva a su fuente (y el foco va ahí, para el teclado y los lectores de pantalla)
  const ir = (n: number) => {
    const el = document.getElementById(`pq-f-${n}`);
    if (!el) return;
    const quieto = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ block: 'center', behavior: quieto ? 'auto' : 'smooth' });
    el.focus({ preventScroll: true });
    setOn(n);
  };

  return (
    <section className="pq-res" aria-label="Respuesta">
      <p className="cap pq-tu">Tu pregunta: «{pregunta}»{muestra && ' · respuesta de muestra'}</p>

      <article className="card out pq-mejor">
        {cob === 'ninguna' && (
          <p className="pq-aviso fuerte">
            <TriangleAlert size={18} aria-hidden />
            <span>{AVISO_NINGUNA}</span>
          </p>
        )}
        {cob === 'parcial' && (
          <p className="pq-aviso">
            <Info size={18} aria-hidden />
            <span>{AVISO_PARCIAL}</span>
          </p>
        )}
        {cob === 'alta' && (
          <div className="row wrap" style={{ gap: 8 }}>
            <Insignia tono="success">Lo explican tus clases</Insignia>
          </div>
        )}
        <h2 ref={titulo} tabIndex={-1} className="h3">Tu respuesta</h2>
        {e.parrafos.length > 0 ? (
          <div className="pq-txt">
            {e.parrafos.map((p, i) => (
              <p key={i} className={cob !== 'ninguna' && !p.citas.length ? 'gen' : undefined}>
                {p.texto}
                {conFuentes && p.citas.map((n) => {
                  const f = porN.get(n);
                  return (
                    <button key={n} type="button" className="pq-n" onClick={() => ir(n)} aria-label={`Fuente ${n}${f ? `: ${f.titulo}` : ''}`}>
                      {n}
                    </button>
                  );
                })}
                {cob !== 'ninguna' && !p.citas.length && <span className="pq-gen">Información general</span>}
              </p>
            ))}
          </div>
        ) : (
          <p className="sub">
            {conFuentes
              ? 'No pudimos escribir la respuesta esta vez. Estas son las clases que hablan de tu pregunta.'
              : 'No pudimos escribir la respuesta esta vez. Inténtalo de nuevo en un momento.'}
          </p>
        )}
        {hayGeneral && conFuentes && (
          <p className="cap">Los números te llevan a la clase de donde salió cada parte. Lo marcado «Información general» no viene en tus clases.</p>
        )}
        {cob !== 'ninguna' && (
          <p className="pq-ia">
            <Sparkles size={16} aria-hidden />
            <span>La respuesta la escribe una IA con lo que dicen las clases. Si es algo importante, revisa la clase.</span>
          </p>
        )}
      </article>

      {conFuentes && (
        <section className="grupo" aria-labelledby="pq-f-t">
          <h2 className="h3" id="pq-f-t">Clases de donde salió</h2>
          <ol className="pq-fuentes">
            {e.fuentes.map((f) => {
              const liga = ligaSegura(f.url);
              const desde = minuto(f.inicio_s);
              return (
                <li key={f.n} id={`pq-f-${f.n}`} tabIndex={-1} className={`card pq-f${on === f.n ? ' on' : ''}`}>
                  <span className="pq-fn" aria-hidden>{f.n}</span>
                  <div className="pq-f-c">
                    <span className="oculto">Fuente {f.n}: </span>
                    {f.curso && <p className="eb">{f.curso}</p>}
                    <b className="pq-lec">{f.titulo}</b>
                    {desde && (
                      <p className="pq-min">
                        <Clock size={16} aria-hidden />
                        <span>Míralo desde el <b>{desde}</b></span>
                      </p>
                    )}
                    {f.fragmento && <blockquote className="pq-cita">«{f.fragmento}»</blockquote>}
                    {liga ? (
                      <a className="tx pq-ver" href={liga} target="_blank" rel="noopener noreferrer">
                        Ver la clase<ArrowUpRight size={14} aria-hidden />
                      </a>
                    ) : (
                      <span className="cap">La liga de esta clase todavía no está lista.</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
          <Ayuda>Al abrir la clase, adelanta el video al minuto que te marcamos.</Ayuda>
        </section>
      )}

      {palabras.length > 0 && (
        <section className="grupo" aria-labelledby="pq-p-t">
          <h2 className="h3" id="pq-p-t">Palabras de esta respuesta</h2>
          <ul className="pq-pal">
            {palabras.map((p) => (
              <li key={p.id}>
                <a href={paginaDe(p)} target="_blank" rel="noopener noreferrer">
                  <b>{p.nombre}<ArrowUpRight size={14} aria-hidden /></b>
                  <span className="cap">{p.significado}</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

/** La vista de antes (sin respuesta escrita): la clase que lo explica y desde qué minuto. */
function LaClase({ r, pregunta, muestra, titulo }: { r: Respuesta; pregunta: string; muestra: boolean; titulo: Titulo }) {
  if (r.cobertura === 'ninguna' || !r.mejor) {
    return (
      <div className="card vacio">
        <Llama pose="ups" alto={160} alt="La llama no lo encontró" />
        <h2 ref={titulo} tabIndex={-1}>No encontramos esto en las clases</h2>
        <p>Prueba con otras palabras, o pregunta por el tema de una clase. Esta pregunta no cuenta para tu tope del día.</p>
      </div>
    );
  }
  const m = r.mejor;
  const parada = r.ruta.find((p) => p.leccion_id === m.leccion_id);
  const alta = r.cobertura === 'alta';
  const desde = minuto(m.inicio_s);
  const liga = ligaSegura(m.url);
  const mas = hayMas(r);
  const antesLiga = r.antes ? ligaSegura(r.antes.url) : null;

  return (
    <section className="pq-res" aria-label="Respuesta">
      <p className="cap pq-tu">Tu pregunta: «{pregunta}»{muestra && ' · respuesta de muestra'}</p>

      <article className="card out pq-mejor">
        <div className="row wrap" style={{ gap: 8 }}>
          {alta ? <Insignia tono="success">Lo explica esta clase</Insignia> : <Insignia tono="warning">Lo más cercano que encontramos</Insignia>}
          {parada && <span className="cap">{parada.curso} · lección {parada.orden}</span>}
        </div>
        <h2 ref={titulo} tabIndex={-1} className="h3">{m.titulo}</h2>
        {desde && (
          <p className="pq-min">
            <Clock size={16} aria-hidden />
            <span>Míralo desde el <b>{desde}</b></span>
          </p>
        )}
        {m.fragmento && <blockquote className="pq-cita">«{m.fragmento}»</blockquote>}
        <div className="pie2">
          {liga ? (
            <Boton v="primary" href={liga} icoDer={ArrowUpRight}>Ver la clase</Boton>
          ) : (
            <span className="cap">La liga de esta clase todavía no está lista.</span>
          )}
        </div>
        {!alta && <Ayuda>{mas ? 'No es una respuesta exacta. Revisa también las otras clases de abajo.' : 'No es una respuesta exacta: puede que la clase lo toque solo de pasada.'}</Ayuda>}
      </article>

      {r.antes && (
        <Tip ico={Footprints}>
          {parada ? `Antes de la lección ${parada.orden} conviene ver: ` : 'Antes de esta clase conviene ver: '}
          {antesLiga ? (
            <a className="tx" href={antesLiga} target="_blank" rel="noopener noreferrer">Lección {r.antes.orden} · {r.antes.titulo}</a>
          ) : (
            <b>Lección {r.antes.orden} · {r.antes.titulo}</b>
          )}
        </Tip>
      )}

      {mas === 'ruta' && (
        <section className="grupo">
          <div className="row wrap">
            <h2 className="h3">Todo lo que encontramos</h2>
            <span className="cap">en el orden del Aula</span>
          </div>
          {agruparRuta(r.ruta).map((g, i) => (
            <div key={`${g.curso}-${i}`} className="card pq-curso">
              <p className="eb">{g.familia ? `${g.familia} · ${g.curso}` : g.curso}</p>
              <ol className="pq-paradas">
                {g.paradas.map((p) => {
                  const pl = ligaSegura(p.url);
                  const es = p.leccion_id === m.leccion_id;
                  return (
                    <li key={p.leccion_id} className={es ? 'on' : undefined}>
                      <div className="row wrap" style={{ gap: 8 }}>
                        <b className="pq-lec">Lección {p.orden} · {p.titulo}</b>
                        {es && <Insignia tono="brand">La respuesta</Insignia>}
                        <span className="sp" />
                        {pl && (
                          <a className="tx pq-ver" href={pl} target="_blank" rel="noopener noreferrer">
                            Ver clase<ArrowUpRight size={14} aria-hidden />
                          </a>
                        )}
                      </div>
                      {p.tramos.length > 0 && (
                        <ul className="pq-tramos">
                          {p.tramos.map((t, j) => (
                            <li key={j}>
                              <span className="pq-t">{tramo(t) ?? 'Texto de la lección'}</span>
                              <span className="sm sec">«{t.fragmento}»</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </li>
                  );
                })}
              </ol>
            </div>
          ))}
        </section>
      )}

      {mas === 'otras' && (
        <section className="grupo">
          <h2 className="h3">También se habla en</h2>
          <div className="card pq-curso">
            <ul className="pq-paradas">
              {r.otras.map((o) => {
                const ol = ligaSegura(o.url);
                const om = minuto(o.inicio_s);
                return (
                  <li key={o.leccion_id}>
                    <div className="row wrap" style={{ gap: 8 }}>
                      <b className="pq-lec">{o.titulo}</b>
                      {om && <span className="pq-t">{om}</span>}
                      <span className="sp" />
                      {ol && (
                        <a className="tx pq-ver" href={ol} target="_blank" rel="noopener noreferrer">
                          Ver clase<ArrowUpRight size={14} aria-hidden />
                        </a>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </section>
      )}

      <Ayuda>Las respuestas salen de lo que se dice en las clases, sin IA. Al abrir la clase, adelanta el video al minuto que te marcamos.</Ayuda>
    </section>
  );
}
