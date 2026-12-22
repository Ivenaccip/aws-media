// Herramientas · Biblioteca de prompts. El diseño es el del lienzo que aprobó el dueño (dic 2026):
// la misión de la medalla Prompts, tus 3 fijados, «De la casa» y «Míos» con buscador y filtros, y a la
// derecha el prompt elegido con sus huecos para llenar, «Copiar prompt» y las ligas a ChatGPT y Claude.
//
// Estados: revisando · sin sesión (401) · error con el texto del servidor · lista · muestra (sin API).
import { ArrowLeft, ArrowRight, Check, Copy, FlaskConical, Pin, PinOff, Puzzle, Search, Trash } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type Ref } from 'react';

import { Llama } from '../components/Llama';
import { Barra, Boton, Err, Insignia, Pestanas, Tip } from '../components/ui';
import { BIBLIOTECA_MUESTRA } from '../data/muestraBiblioteca';
import {
  alternar, borrarMio, caracteres, cargar, chips, etiquetaHueco, fijar, final, huecos, LARGO, ligas, MAX_FIJADOS, nombreDe,
  porCategoria, porTexto, TODAS, trozos, vigentesDe, type Datos, type Prompt,
} from '../lib/biblioteca';
import type { Resultado } from '../lib/pregunta';
import { ve } from '../lib/router';
import { useOS } from '../state/store';

const ENTRAR = `/entrar?volver=${encodeURIComponent('/os/#/herramientas/biblioteca')}`;
const MEDALLA = 3;
const COPIADO_MS = 2000;

type Pestana = 'casa' | 'mios';

export function Biblioteca() {
  const { avisa } = useOS();
  const [res, setRes] = useState<Resultado<Datos> | null>(null);
  const [datos, setDatos] = useState<Datos | null>(null);
  const [fijados, setFijados] = useState<string[]>([]);
  const [ocupado, setOcupado] = useState(false);
  const [tab, setTab] = useState<Pestana>('casa');
  const [cat, setCat] = useState(TODAS);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState<string | null>(null);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [copiado, setCopiado] = useState(false);
  const [abierto, setAbierto] = useState(false);
  const [borrando, setBorrando] = useState<string | null>(null);
  const detalle = useRef<HTMLElement>(null);
  const reloj = useRef<number | undefined>(undefined);

  useEffect(() => {
    const ac = new AbortController();
    cargar(ac.signal)
      .then((r) => {
        setRes(r);
        const d = r.tipo === 'ok' ? r.datos : r.tipo === 'sin_api' ? BIBLIOTECA_MUESTRA : null;
        if (d) {
          setDatos(d);
          setFijados(d.fijados);
        }
      })
      .catch(() => undefined); // se canceló al salir de la pantalla
    return () => {
      ac.abort();
      window.clearTimeout(reloj.current);
    };
  }, []);

  const muestra = res?.tipo === 'sin_api';
  const todos = useMemo(() => (datos ? [...datos.casa, ...datos.mios] : []), [datos]);
  const base = datos ? (tab === 'casa' ? datos.casa : datos.mios) : [];
  const porQ = porTexto(base, q);
  const lista = porCategoria(porQ, cat);
  const elegido = lista.find((p) => p.id === sel) ?? lista[0] ?? null;

  function elegir(p: Prompt, pestana?: Pestana) {
    if (pestana && pestana !== tab) {
      setTab(pestana);
      setCat(TODAS);
      setQ('');
    }
    setSel(p.id);
    setVals({});
    setCopiado(false);
    setAbierto(false);
    setBorrando(null);
    if (window.matchMedia?.('(max-width: 899px)').matches) {
      window.setTimeout(() => detalle.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0);
    }
  }

  function cambiaTab(t: Pestana) {
    setTab(t);
    setCat(TODAS);
    setQ('');
    setSel(null);
    setVals({});
    setAbierto(false);
    setBorrando(null);
  }

  async function tocarFijado(id: string) {
    if (ocupado) return;
    const nueva = alternar(fijados, id);
    if (!nueva) {
      avisa(`Ya tienes ${MAX_FIJADOS} fijados. Quita uno para fijar otro.`);
      return;
    }
    const antes = fijados;
    setFijados(nueva);
    if (muestra) return;
    setOcupado(true);
    const r = await fijar(nueva, antes);
    setOcupado(false);
    if (r.tipo === 'ok') {
      setFijados(r.datos.fijados);
    } else if (r.tipo === 'error' && r.codigo === 'cambiaron') {
      setFijados(vigentesDe(r.extra) ?? antes);
      avisa(r.texto);
    } else {
      setFijados(antes);
      avisa(r.tipo === 'error' || r.tipo === 'sin_sesion' ? r.texto : 'No pudimos guardar tus fijados. Inténtalo en unos minutos.');
    }
  }

  async function borrar(p: Prompt) {
    if (!datos) return;
    if (!muestra) {
      const r = await borrarMio(p.id);
      if (r.tipo !== 'ok') {
        avisa(r.tipo === 'error' || r.tipo === 'sin_sesion' ? r.texto : 'No pudimos borrarlo. Inténtalo en unos minutos.');
        return;
      }
    }
    setDatos({ ...datos, mios: datos.mios.filter((m) => m.id !== p.id) });
    setFijados((f) => f.filter((x) => x !== p.id));
    setBorrando(null);
    setSel(null);
    avisa('Lo borramos de «Míos».');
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

  return (
    <div className="bib">
      <Boton v="ghost" tam="sm" ico={ArrowLeft} onClick={() => ve('herramientas')}>Herramientas</Boton>
      <div className="cab" style={{ marginTop: 12 }}>
        <p className="eb go">Herramientas · Central</p>
        <h1 className="h1">Biblioteca de prompts</h1>
        <p className="sub">Prompts listos para copiar, usar y fijar. Llena los huecos y llévalo a tu IA.</p>
      </div>

      {muestra && (
        <div style={{ marginBottom: 16 }}>
          <Tip ico={FlaskConical}>
            <b>Vista de muestra.</b> No hay API detrás de esta página: los prompts son un ejemplo y lo que fijes no se guarda.
          </Tip>
        </div>
      )}

      {res === null && <p className="cap" role="status">Revisando…</p>}

      {res?.tipo === 'sin_sesion' && (
        <div className="card vacio">
          <Llama pose="saluda" alto={170} alt="La llama te saluda" />
          <h2>Entra con tu cuenta</h2>
          <p>Entra con tu cuenta de Irremplazables para ver tu Biblioteca.</p>
          <a className="btn primary" href={ENTRAR}>Entrar</a>
        </div>
      )}

      {res?.tipo === 'error' && (
        <div className="card vacio">
          <Llama pose="trabaja" alto={170} alt="La llama está trabajando" />
          <h2>La Biblioteca no abrió</h2>
          <Err>{res.texto}</Err>
        </div>
      )}

      {datos && (
        <>
          <section className="card bib-mision" aria-label="Misión">
            <Llama pose="explica" alto={140} alt="La llama te explica" />
            <div className="bib-mision-t">
              <div className="row" style={{ gap: 8 }}>
                <Insignia tono="brand">Misión</Insignia>
                <span className="eb">Medalla Prompts</span>
              </div>
              <h2 className="h3">Guarda {MEDALLA} prompts en tu biblioteca</h2>
              <p className="sm sec">Arma un prompt en COI y guárdalo: aparece en «Míos». Con el tercero ganas la medalla Prompts.</p>
              <div className="bib-barra">
                <Barra valor={Math.min(datos.mios.length, MEDALLA)} max={MEDALLA} etiqueta="Prompts guardados para la medalla" />
                <span className="cap">{Math.min(datos.mios.length, MEDALLA)} de {MEDALLA} guardados</span>
              </div>
            </div>
            <Boton v="inverse" icoDer={ArrowRight} onClick={() => ve('coi')}>Armar uno en COI</Boton>
          </section>

          <section className="bib-fijos" aria-label="Tus fijados">
            <span className="eb">Tus fijados · {fijados.length} de {MAX_FIJADOS}</span>
            <div className="bib-slots">
              {Array.from({ length: MAX_FIJADOS }, (_, i) => {
                const p = todos.find((x) => x.id === fijados[i]);
                if (!p) {
                  return (
                    <div key={i} className="bib-slot vacio-s">
                      <PinOff size={20} aria-hidden />
                      <span>Fija un prompt que uses seguido y queda aquí arriba.</span>
                    </div>
                  );
                }
                const deLaCasa = datos.casa.some((x) => x.id === p.id);
                return (
                  <div key={p.id} className="bib-slot">
                    <div className="rowt" style={{ gap: 8 }}>
                      <Pin size={16} className="bib-pin" aria-hidden />
                      <b>{p.titulo}</b>
                    </div>
                    <div className="row" style={{ gap: 8, marginTop: 'auto' }}>
                      <span className="sm sec sp">{nombreDe(datos.categorias, p.categoria)}</span>
                      <Boton tam="sm" onClick={() => elegir(p, deLaCasa ? 'casa' : 'mios')}>Abrir</Boton>
                      <Boton v="ghost" tam="sm" disabled={ocupado} onClick={() => void tocarFijado(p.id)}>Quitar</Boton>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <div className="row wrap bib-barra-h">
            <Pestanas
              items={[['casa', `De la casa · ${datos.casa.length}`], ['mios', `Míos · ${datos.mios.length}`]] as const}
              valor={tab} cambia={cambiaTab} etiqueta="Qué prompts ver"
            />
            {base.length > 0 && (
              <div className="in-w chico bib-q">
                <span className="ii"><Search size={20} aria-hidden /></span>
                <label className="oculto" htmlFor="bq">Buscar un prompt</label>
                <input id="bq" className="in ico" type="text" value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Busca por tema, uso o palabra" autoComplete="off" />
              </div>
            )}
          </div>

          {base.length > 0 && (
            <div className="wrapx bib-chips" role="group" aria-label="Categoría">
              {chips(porQ, datos.categorias, cat).map((c) => (
                <button key={c.clave} type="button" className="bib-chip" aria-pressed={cat === c.clave} onClick={() => setCat(c.clave)}>
                  {c.nombre} <span>{c.n}</span>
                </button>
              ))}
            </div>
          )}

          {tab === 'mios' && datos.mios.length === 0 && (
            <div className="card vacio">
              <Llama pose="senala" alto={160} alt="La llama señala a COI" />
              <h2>Todavía no guardas prompts tuyos.</h2>
              <p>Arma uno en COI y guárdalo: aparece aquí y cuenta para tu medalla Prompts.</p>
              <Boton v="primary" icoDer={ArrowRight} onClick={() => ve('coi')}>Abrir COI</Boton>
            </div>
          )}

          {base.length > 0 && (
            <div className="bib-cuerpo">
              <div className="bib-lista">
                {lista.map((p) => {
                  const on = elegido?.id === p.id;
                  return (
                    <button key={p.id} type="button" className={`bib-fila${on ? ' on' : ''}`} aria-current={on || undefined} onClick={() => elegir(p)}>
                      <span className="sp">
                        <b>{p.titulo}</b>
                        {p.para_que && <span className="sm sec">{p.para_que}</span>}
                        <span className="cap">{[nombreDe(datos.categorias, p.categoria), p.etiquetas.join(', ')].filter(Boolean).join(' · ')}</span>
                      </span>
                      {fijados.includes(p.id) && <Pin size={16} className="bib-pin" aria-label="Fijado" />}
                    </button>
                  );
                })}
                {lista.length === 0 && <p className="bib-nada">Nada coincide con tu búsqueda. Prueba otra palabra o vuelve a Todas.</p>}
              </div>

              {elegido && (
                <Detalle
                  ref={detalle}
                  p={elegido}
                  cat={nombreDe(datos.categorias, elegido.categoria)}
                  vals={vals}
                  setVal={(h, v) => { setVals((x) => ({ ...x, [h]: v })); setCopiado(false); }}
                  fijado={fijados.includes(elegido.id)}
                  lleno={fijados.length >= MAX_FIJADOS}
                  ocupado={ocupado}
                  onFijar={() => void tocarFijado(elegido.id)}
                  copiado={copiado}
                  onCopiar={(t) => void copiar(t)}
                  abierto={abierto}
                  onAbrir={() => setAbierto((a) => !a)}
                  mio={tab === 'mios'}
                  borrando={borrando === elegido.id}
                  onBorrar={() => (borrando === elegido.id ? void borrar(elegido) : setBorrando(elegido.id))}
                  onNoBorrar={() => setBorrando(null)}
                />
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

interface DetalleProps {
  ref: Ref<HTMLElement>;
  p: Prompt;
  cat: string;
  vals: Record<string, string>;
  setVal: (hueco: string, valor: string) => void;
  fijado: boolean;
  lleno: boolean;
  ocupado: boolean;
  onFijar: () => void;
  copiado: boolean;
  onCopiar: (texto: string) => void;
  abierto: boolean;
  onAbrir: () => void;
  mio: boolean;
  borrando: boolean;
  onBorrar: () => void;
  onNoBorrar: () => void;
}

function Detalle({ ref, p, cat, vals, setVal, fijado, lleno, ocupado, onFijar, copiado, onCopiar, abierto, onAbrir, mio, borrando, onBorrar, onNoBorrar }: DetalleProps) {
  const hs = huecos(p);
  const texto = final(p, vals);
  const largo = texto.length > LARGO;
  const liga = ligas(texto);
  const fijarTxt = fijado ? 'Quitar de fijados' : lleno ? `Ya tienes ${MAX_FIJADOS} fijados` : 'Fijar este prompt';
  return (
    <article ref={ref} className="card bib-det" aria-label={p.titulo}>
      <div className="rowt">
        <div className="sp">
          <span className="eb">{cat}</span>
          <h2 className="bib-det-t">{p.titulo}</h2>
          {p.para_que && <p className="sec">{p.para_que.replace(/[.\s]+$/, '')}.</p>}
          {p.skill && (
            <p className="sm sec row bib-skill">
              <Puzzle size={16} aria-hidden />
              <span>Al terminar te ofrece guardarlo como skill: <b>{p.skill}</b></span>
            </p>
          )}
        </div>
        <button
          type="button" className={`bib-fijar${fijado ? ' on' : ''}`} aria-pressed={fijado} aria-label={fijarTxt} title={fijarTxt}
          disabled={ocupado || (!fijado && lleno)} onClick={onFijar}
        >
          <Pin size={18} aria-hidden />
        </button>
      </div>

      {hs.length > 0 && (
        <div className="bib-huecos">
          <span className="eb">Llena los huecos</span>
          <div className="bib-campos">
            {hs.map((h) => (
              <label key={h} className="bib-campo">
                <span className="lbl">{etiquetaHueco(h)}</span>
                <input className="in" type="text" value={vals[h] ?? ''} placeholder="Escribe aquí" onChange={(ev) => setVal(h, ev.target.value)} />
              </label>
            ))}
          </div>
        </div>
      )}

      <div>
        <div className={`bib-texto${largo && !abierto ? ' corto' : ''}${largo && abierto ? ' abierto' : ''}`}>
          {trozos(p, vals).map((t, i) => (t.hueco === null ? <span key={i}>{t.txt}</span> : <mark key={i} className={t.hueco ? 'lleno' : ''}>{t.txt}</mark>))}
        </div>
        {largo && (
          <div className="row bib-ver">
            <button type="button" className="lnk" onClick={onAbrir} aria-expanded={abierto}>{abierto ? 'Ver menos' : 'Ver el prompt completo'}</button>
            <span className="cap">{caracteres(texto)}</span>
          </div>
        )}
      </div>

      <div className="row wrap bib-acc">
        <Boton v="primary" ico={copiado ? Check : Copy} onClick={() => onCopiar(texto)}>{copiado ? 'Copiado' : 'Copiar prompt'}</Boton>
        {liga ? (
          <>
            <a className="btn ghost" href={liga.chatgpt} target="_blank" rel="noopener noreferrer">Abrir en ChatGPT</a>
            <a className="btn ghost" href={liga.claude} target="_blank" rel="noopener noreferrer">Abrir en Claude</a>
          </>
        ) : (
          <span className="sm sec">Es largo: cópialo y pégalo en un chat nuevo de tu IA.</span>
        )}
        {mio && (
          <span className="row bib-borrar">
            {borrando && <Boton v="ghost" tam="sm" onClick={onNoBorrar}>Cancelar</Boton>}
            <Boton v={borrando ? 'secondary' : 'ghost'} tam="sm" ico={Trash} onClick={onBorrar}>{borrando ? 'Sí, borrarlo' : 'Borrar'}</Boton>
          </span>
        )}
      </div>
      {hs.length > 0 && <p className="cap">Se copia con lo que llenaste. Si dejas un hueco vacío, se queda entre corchetes para que lo completes en tu IA.</p>}
    </article>
  );
}
