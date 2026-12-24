// Herramientas · COI (Contexto · Objetivo · Instrucciones): la persona escribe una vez lo que necesita y
// recibe un prompt armado en tres bloques. Gratis, 5 al día desde el 24 dic 2026 (el tope lo manda el servidor). Lo puede copiar o
// guardar en «Míos» de su Biblioteca. Es el COI del Estudio (server/coi_api.py), ahora dentro del OS.
//
// Estados: revisando · sin sesión (401) · no disponible · lista para escribir · armando · resultado
// · error con el texto del servidor · muestra (sin API).
import { ArrowLeft, ArrowRight, BookmarkCheck, Check, Copy, FlaskConical, Library, Lock, Save, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';

import { Llama } from '../components/Llama';
import { Boton, Err, Tip } from '../components/ui';
import { COI_MUESTRA, ESTADO_MUESTRA } from '../data/muestraCoi';
import {
  armar, cargarEstado, CATEGORIAS_MIOS, claveAleatoria, contadorTexto, esEncabezado, faltanTexto, faltaTexto, guardarEnMios, largo, MAX_TEXTO,
  MAX_TITULO, primeraFrase, renuevaDe, textoMostrado, textoTodo, type EstadoUso, type RespuestaCoi,
} from '../lib/coi';
import type { Resultado } from '../lib/pregunta';
import { ve } from '../lib/router';
import { useOS } from '../state/store';

const ENTRAR = `/entrar?volver=${encodeURIComponent('/os/#/herramientas/coi')}`;
const NO_DISPONIBLE = 'COI no está disponible por ahora. Inténtalo en unos minutos.';
const ESPERA_MAX_MS = 45_000;
const COPIADO_MS = 2000;
/** Errores que son del texto: se dicen junto al cuadro, no abajo. */
const DEL_TEXTO = new Set(['vacio', 'muy_largo', 'texto_invalido', 'moderacion']);

const EJEMPLOS = [
  'Un guion para presentar un producto en 30 segundos',
  'Un prompt para resumir un artículo largo en 5 ideas',
  'Ideas de imágenes para una campaña de verano',
  'Investigar a la competencia de mi negocio',
];

interface Cuenta {
  tope: number;
  usos: number;
  quedan: number;
  renueva_en_s: number | null;
}

type Envio =
  | { fase: 'nada' }
  | { fase: 'armando' }
  | { fase: 'lista'; r: RespuestaCoi }
  | { fase: 'error'; texto: string };

type Guardar =
  | { fase: 'cerrado' }
  | { fase: 'abierto'; titulo: string; categoria: string; clave: string; error?: string | undefined; guardando?: boolean }
  | { fase: 'guardado' };

export function Coi() {
  const { avisa } = useOS();
  const [estado, setEstado] = useState<Resultado<EstadoUso> | null>(null);
  const [cuenta, setCuenta] = useState<Cuenta | null>(null);
  const [enCurso, setEnCurso] = useState(false);
  const [txt, setTxt] = useState('');
  const [aviso, setAviso] = useState('');
  const [envio, setEnvio] = useState<Envio>({ fase: 'nada' });
  const [guardar, setGuardar] = useState<Guardar>({ fase: 'cerrado' });
  const [copiado, setCopiado] = useState(false);
  const pedido = useRef<AbortController | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const reloj = useRef<number | undefined>(undefined);

  useEffect(() => {
    const ac = new AbortController();
    cargarEstado(ac.signal)
      .then((r) => {
        setEstado(r);
        const e = r.tipo === 'ok' ? r.datos : r.tipo === 'sin_api' ? ESTADO_MUESTRA : null;
        if (e) {
          setCuenta({ tope: e.tope, usos: e.usos, quedan: e.quedan, renueva_en_s: e.renueva_en_s });
          setEnCurso(e.en_curso);
        }
      })
      .catch(() => undefined); // se canceló al salir de la pantalla
    return () => {
      ac.abort();
      pedido.current?.abort();
      window.clearTimeout(reloj.current);
    };
  }, []);

  useEffect(() => {
    if (envio.fase === 'lista') titulo.current?.focus();
  }, [envio]);

  const muestra = estado?.tipo === 'sin_api';
  const abierta = estado?.tipo === 'ok' || muestra;
  const agotado = !!cuenta && cuenta.quedan <= 0;
  const armando = envio.fase === 'armando';
  const n = largo(txt);

  async function enviar(ev?: FormEvent) {
    ev?.preventDefault();
    if (armando || agotado) return;
    const falta = faltaTexto(txt);
    if (falta) {
      setAviso(falta);
      return;
    }
    setAviso('');
    setGuardar({ fase: 'cerrado' });
    setCopiado(false);
    if (muestra) {
      setEnvio({ fase: 'armando' });
      await new Promise((ok) => setTimeout(ok, 600));
      setCuenta({ tope: COI_MUESTRA.tope, usos: COI_MUESTRA.usos, quedan: COI_MUESTRA.quedan, renueva_en_s: COI_MUESTRA.renueva_en_s });
      setEnvio({ fase: 'lista', r: COI_MUESTRA });
      return;
    }
    pedido.current?.abort();
    const ac = new AbortController();
    pedido.current = ac;
    let tarde = false;
    const corte = window.setTimeout(() => {
      tarde = true;
      ac.abort();
    }, ESPERA_MAX_MS);
    setEnvio({ fase: 'armando' });
    let r: Resultado<RespuestaCoi>;
    try {
      r = await armar(txt.trim(), ac.signal);
    } catch {
      window.clearTimeout(corte);
      if (tarde) setEnvio({ fase: 'error', texto: 'Tardó demasiado en responder. Inténtalo de nuevo en un momento.' });
      return; // si no, se canceló al salir
    }
    window.clearTimeout(corte);
    if (r.tipo === 'ok') {
      setCuenta({ tope: r.datos.tope, usos: r.datos.usos, quedan: r.datos.quedan, renueva_en_s: r.datos.renueva_en_s });
      setEnCurso(false);
      setEnvio({ fase: 'lista', r: r.datos });
    } else if (r.tipo === 'sin_sesion') {
      setEstado(r);
      setEnvio({ fase: 'nada' });
    } else if (r.tipo === 'sin_api') {
      setEnvio({ fase: 'error', texto: NO_DISPONIBLE });
    } else {
      if (r.cuenta) setCuenta({ ...r.cuenta, renueva_en_s: renuevaDe(r.extra) ?? cuenta?.renueva_en_s ?? null });
      if (r.codigo === 'en_curso') setEnCurso(true);
      if (DEL_TEXTO.has(r.codigo)) {
        setAviso(r.texto);
        setEnvio({ fase: 'nada' });
      } else {
        setEnvio({ fase: 'error', texto: r.texto });
      }
    }
  }

  async function copiar(texto: string) {
    try {
      await navigator.clipboard.writeText(texto);
    } catch {
      avisa('No pudimos copiarlo. Selecciona el texto y cópialo a mano.');
      return;
    }
    setCopiado(true);
    window.clearTimeout(reloj.current);
    reloj.current = window.setTimeout(() => setCopiado(false), COPIADO_MS);
  }

  async function guardarlo(r: RespuestaCoi) {
    if (guardar.fase !== 'abierto' || guardar.guardando) return;
    const t = guardar.titulo.trim();
    if (!t) {
      setGuardar({ ...guardar, error: 'Ponle un título a tu prompt.' });
      return;
    }
    if (muestra) {
      setGuardar({ fase: 'guardado' });
      return;
    }
    setGuardar({ ...guardar, guardando: true, error: undefined });
    const g = await guardarEnMios({ titulo: t, prompt: textoTodo(r.coi, r.idioma), categoria: guardar.categoria, clave: guardar.clave });
    if (g.tipo === 'ok') setGuardar({ fase: 'guardado' });
    else setGuardar({ ...guardar, guardando: false, error: g.tipo === 'error' || g.tipo === 'sin_sesion' ? g.texto : NO_DISPONIBLE });
  }

  return (
    <div className="coi">
      <Boton v="ghost" tam="sm" ico={ArrowLeft} onClick={() => ve('herramientas')}>Herramientas</Boton>
      <div className="cab" style={{ marginTop: 12 }}>
        <p className="eb go">Herramientas · Central</p>
        <h1 className="h1">Diseña un prompt con COI</h1>
        <p className="sub">Describe con tus palabras lo que necesitas y te devolvemos un prompt bien armado, en un solo texto: Contexto, Objetivo e Instrucciones.</p>
      </div>

      {muestra && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={FlaskConical}>
            <b>Vista de muestra.</b> No hay API detrás de esta página: el COI que sale es un ejemplo y no gasta nada.
          </Tip>
        </div>
      )}

      {estado === null && <p className="cap" role="status">Revisando…</p>}

      {estado?.tipo === 'sin_sesion' && (
        <div className="card vacio">
          <Llama pose="saluda" alto={170} alt="La llama te saluda" />
          <h2>Entra con tu cuenta</h2>
          <p>Entra con tu cuenta de Irremplazables para armar tu COI.</p>
          <a className="btn primary" href={ENTRAR}>Entrar</a>
        </div>
      )}

      {estado?.tipo === 'error' && (
        <div className="card vacio">
          <Llama pose="trabaja" alto={170} alt="La llama está trabajando" />
          <h2>Todavía no está listo</h2>
          <p>{estado.texto || NO_DISPONIBLE}</p>
        </div>
      )}

      {abierta && (
        <form onSubmit={enviar} noValidate>
          <label className="lbl" htmlFor="coi-texto">Cuéntale qué necesitas</label>
          <div className={`comp${aviso ? ' mal' : ''}`}>
            <textarea
              id="coi-texto" className="ta2 coi-ta" rows={4} value={txt} disabled={agotado}
              placeholder={agotado ? 'Vuelve cuando se renueven tus COI para armar otro.' : 'Escribe aquí. Por ejemplo: «un guion para presentar un producto en 30 segundos».'}
              aria-describedby="coi-cuenta" aria-invalid={!!aviso}
              onChange={(ev) => { setTxt(ev.target.value); if (aviso) setAviso(''); }}
              onKeyDown={(ev) => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) void enviar(); }}
            />
            <div className="comp-pie">
              <span className={`cap${n > MAX_TEXTO ? ' pq-pasa' : ''}`} aria-hidden>{n} / {MAX_TEXTO}</span>
              <span className="sp" />
              <Boton v="primary" type="submit" ico={Sparkles} disabled={armando || agotado || enCurso}>
                {armando ? 'Armando…' : 'Armar COI'}
              </Boton>
            </div>
          </div>
          {aviso && <Err>{aviso}</Err>}

          {!txt && envio.fase !== 'lista' && !agotado && (
            <div className="coi-ej">
              <p className="eb" id="coi-ej">Ejemplos para empezar</p>
              <ul aria-labelledby="coi-ej">
                {EJEMPLOS.map((e) => (
                  <li key={e}>
                    <button type="button" className="bib-chip" onClick={() => setTxt(e)}>{e}</button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {cuenta && (
            <p id="coi-cuenta" className="cap coi-cuenta">
              {contadorTexto(cuenta.quedan, cuenta.tope)}{' '}
              {agotado
                ? (cuenta.renueva_en_s !== null ? `${faltanTexto(cuenta.renueva_en_s)} para que se renueven.` : 'Se renuevan a la medianoche, hora de México.')
                : 'Es gratis.'}
            </p>
          )}
          {enCurso && !armando && (
            <div style={{ marginTop: 12 }}>
              <Tip ico={Sparkles}>Ya estamos armando otro COI para ti, quizá en otra pestaña. Espera a que termine y vuelve a abrir COI.</Tip>
            </div>
          )}
          <p className="cap row coi-priv">
            <Lock size={14} aria-hidden />
            No guardamos lo que escribes ni lo que te responde. Solo se guarda el COI que tú decidas guardar, y solo en tu Biblioteca.
          </p>
        </form>
      )}

      <div aria-live="polite" className="pq-zona">
        {armando && (
          <div className="pq-buscando" role="status">
            <Llama pose="arma" alto={110} alt="" />
            <span className="sub">Armando tu COI… Puede tardar hasta medio minuto.</span>
          </div>
        )}
        {envio.fase === 'error' && (
          <div className="card soft">
            <Err>{envio.texto}</Err>
          </div>
        )}
        {envio.fase === 'lista' && (
          <section className="card coi-res" aria-labelledby="coi-res-t">
            <h2 id="coi-res-t" className="h3" tabIndex={-1} ref={titulo}>Tu COI</h2>
            {!envio.r.coi.estructura_ok && <p className="sm sec">Salió en un solo bloque. Cópialo tal cual.</p>}
            <div className="coi-texto">
              {textoMostrado(envio.r.coi, envio.r.idioma).split('\n').map((l, i) => (esEncabezado(l) ? <b key={i}>{l}{'\n'}</b> : <span key={i}>{l}{'\n'}</span>))}
            </div>
            <div className="row wrap bib-acc">
              <Boton v="primary" ico={copiado ? Check : Copy} onClick={() => void copiar(textoTodo(envio.r.coi, envio.r.idioma))}>{copiado ? 'Copiado' : 'Copiar todo'}</Boton>
              {guardar.fase === 'cerrado' && (
                <Boton ico={Save} onClick={() => setGuardar({ fase: 'abierto', titulo: primeraFrase(envio.r.coi), categoria: CATEGORIAS_MIOS[0]!.clave, clave: claveAleatoria() })}>
                  Guardar en mi Biblioteca
                </Boton>
              )}
              {guardar.fase === 'guardado' && (
                <>
                  <span className="row sm coi-ok"><BookmarkCheck size={18} aria-hidden />Guardado en «Míos»</span>
                  <Boton v="ghost" icoDer={ArrowRight} onClick={() => ve('biblioteca')}>Ver mi Biblioteca</Boton>
                </>
              )}
            </div>
            {guardar.fase === 'abierto' && (
              <form className="coi-guardar" onSubmit={(ev) => { ev.preventDefault(); void guardarlo(envio.r); }} noValidate>
                <label className="bib-campo">
                  <span className="lbl">Título</span>
                  <input className="in" type="text" maxLength={MAX_TITULO} value={guardar.titulo} onChange={(ev) => setGuardar({ ...guardar, titulo: ev.target.value, error: undefined })} />
                </label>
                <label className="bib-campo">
                  <span className="lbl">Categoría</span>
                  <select className="in" value={guardar.categoria} onChange={(ev) => setGuardar({ ...guardar, categoria: ev.target.value })}>
                    {CATEGORIAS_MIOS.map((c) => <option key={c.clave} value={c.clave}>{c.nombre}</option>)}
                  </select>
                </label>
                {guardar.error && <Err>{guardar.error}</Err>}
                <div className="row wrap" style={{ gap: 8 }}>
                  <Boton v="inverse" type="submit" ico={Save} disabled={guardar.guardando}>{guardar.guardando ? 'Guardando…' : 'Guardar'}</Boton>
                  <Boton v="ghost" onClick={() => setGuardar({ fase: 'cerrado' })}>Cancelar</Boton>
                </div>
              </form>
            )}
          </section>
        )}
      </div>

      <div className="row wrap coi-pie">
        <span className="sec">¿Buscas uno que ya esté hecho?</span>
        <Boton v="ghost" ico={Library} icoDer={ArrowRight} onClick={() => ve('biblioteca')}>Mira la Biblioteca de prompts</Boton>
      </div>
    </div>
  );
}
