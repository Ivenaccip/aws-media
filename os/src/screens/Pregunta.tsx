// Herramientas · «Pregúntale a la clase» (R4 · OS·43.2). La persona escribe su duda y la pantalla
// enseña en qué clase del Aula se explica y en qué minuto. Sin IA: todo sale de la búsqueda.
//
// Estados: revisando · sin sesión (401) · apagada (sin umbrales o sin clave) · lista para preguntar
// · buscando · respuesta (alta, parcial, ninguna) · error con el texto del servidor · muestra (sin API).
import { ArrowLeft, ArrowUpRight, Clock, FlaskConical, Footprints, Send } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type RefObject } from 'react';

import { Llama } from '../components/Llama';
import { Ayuda, Boton, Err, Insignia, Tip } from '../components/ui';
import { ESTADO_MUESTRA, RESPUESTA_MUESTRA } from '../data/muestraPregunta';
import {
  agruparRuta, faltaTexto, hayMas, largo, ligaSegura, limpio, MAX_TEXTO, minuto, pedirEstado, preguntar, textoCuenta, tramo,
  type Cuenta, type EstadoPregunta, type Respuesta, type Resultado,
} from '../lib/pregunta';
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
  const [txt, setTxt] = useState('');
  const [aviso, setAviso] = useState('');
  const [envio, setEnvio] = useState<Envio>({ fase: 'nada' });
  const pedido = useRef<AbortController | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const ac = new AbortController();
    pedirEstado(ac.signal)
      .then((r) => {
        setEstado(r);
        if (r.tipo === 'ok') setCuenta(cuentaDe(r.datos));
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
            <b>Vista de muestra.</b> No hay API detrás de esta página: la respuesta es un ejemplo con clases reales, pero los minutos y los fragmentos son de relleno.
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
              id="pq-texto" className="ta2 pq-ta" rows={3} value={txt}
              placeholder="Ej.: ¿Cómo le doy contexto a Claude para que entienda mi negocio?"
              aria-describedby="pq-cuenta" aria-invalid={!!aviso}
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
          {aviso && <Err>{aviso}</Err>}
          {cuenta && (
            <p id="pq-cuenta" className="cap pq-cuenta">
              {textoCuenta(cuenta)}{!agotada && ' Solo cuentan las preguntas que encuentran una clase.'}
            </p>
          )}
        </form>
      )}

      <div aria-live="polite" className="pq-zona">
        {buscando && (
          <div className="pq-buscando" role="status">
            <Llama pose="busca" alto={110} alt="" />
            <span className="sub">Buscando en las clases…</span>
          </div>
        )}
        {envio.fase === 'error' && (
          <div className="card soft">
            <Err>{envio.texto}</Err>
          </div>
        )}
        {envio.fase === 'lista' && <LaRespuesta r={envio.r} pregunta={envio.pregunta} muestra={envio.muestra} titulo={titulo} />}
      </div>
    </div>
  );
}

function LaRespuesta({ r, pregunta, muestra, titulo }: { r: Respuesta; pregunta: string; muestra: boolean; titulo: RefObject<HTMLHeadingElement | null> }) {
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
