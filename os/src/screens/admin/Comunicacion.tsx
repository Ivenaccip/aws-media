// Comunicación (E4): dos cuadros, «Mensajes directos a miembros» (las secuencias de StickyHive) y
// «Automatizaciones» (sus workflows, por los disparadores que eligió el dueño). SOLO LECTURA: enseña
// qué hay, si está prendido y qué texto le llega al miembro. Prender, apagar o editar se hace todavía
// en StickyHive. El navegador no le habla a StickyHive: todo pasa por /api/admin/panel/comunicacion.
import { ArrowLeft, ChevronDown, ChevronRight, CircleHelp, Clock, GitBranch, Mail, MessageCircle, RefreshCw, Tag, Zap, type LucideIcon } from 'lucide-react';
import { Fragment, useCallback, useEffect, useState } from 'react';

import { Ayuda, Boton, Err, Insignia, Tarjeta } from '../../components/ui';
import { muestraComunicacion } from '../../data/muestraComunicacion';
import { pedirRuta, type Resultado } from '../../lib/admin/api';
import {
  prendidas,
  resumenSecuencia,
  rutaDetalle,
  rutaLista,
  trozos,
  type Cuadro,
  type DetalleAutomatizacion,
  type DetalleSecuencia,
  type ListaAutomatizaciones,
  type ListaSecuencias,
  type Paso,
  type TipoPaso,
} from '../../lib/admin/comunicacion';
import { fechaHora } from '../../lib/admin/formato';

/** Pide una ruta al montarse y cada vez que cambia `vuelta` («Actualizar»). */
function usePedir<T>(url: string, muestra: () => T, vuelta: number) {
  const [r, setR] = useState<Resultado<T> | null>(null);
  const [cargando, setCargando] = useState(true);
  useEffect(() => {
    let vivo = true;
    setCargando(true);
    void pedirRuta(url, muestra()).then((x) => {
      if (vivo) {
        setR(x);
        setCargando(false);
      }
    });
    return () => {
      vivo = false;
    };
    // `muestra` cambia de identidad en cada render: lo que manda es la ruta
  }, [url, vuelta]);
  return { r, cargando };
}

const ICONO_PASO: Record<TipoPaso, LucideIcon> = {
  mensaje: MessageCircle,
  correo: Mail,
  espera: Clock,
  etiqueta: Tag,
  condicion: GitBranch,
  otro: CircleHelp,
};

/** Un mensaje con sus variables marcadas: «Hola [nombre]». */
function Texto({ texto }: { texto: string }) {
  return (
    <p className="com-msj">
      {trozos(texto).map((t, i) =>
        t.tipo === 'texto' ? (
          <Fragment key={i}>{t.texto}</Fragment>
        ) : (
          <span key={i} className="com-var" title={`Variable de StickyHive: ${t.variable}`}>
            {t.texto}
          </span>
        ),
      )}
    </p>
  );
}

function Pasos({ pasos }: { pasos: Paso[] }) {
  if (!pasos.length) return <p className="sub">No tiene pasos.</p>;
  return (
    <ol className="com-pasos">
      {pasos.map((p, i) => {
        const I = ICONO_PASO[p.tipo];
        const esEspera = p.tipo === 'espera';
        return (
          <li key={i} className={`com-paso${p.prendido ? '' : ' apagado'}`}>
            {p.espera && (
              <span className="com-espera">
                <Clock size={14} aria-hidden /> Espera {p.espera}
              </span>
            )}
            <div className="com-paso-c">
              <span className="com-ico" aria-hidden>
                <I size={16} />
              </span>
              <div className="com-paso-t">
                <div className="com-paso-n">
                  <b>{esEspera ? `Espera ${p.texto ?? ''}`.trim() : p.nombre}</b>
                  {!p.prendido && <Insignia tono="warning">Apagado</Insignia>}
                </div>
                {p.asunto && <p className="com-asunto">Asunto: {p.asunto}</p>}
                {!esEspera && p.texto && (p.tipo === 'mensaje' || p.tipo === 'correo' ? <Texto texto={p.texto} /> : <p className="sub">{p.texto}</p>)}
                {p.ramas.map((r, j) => (
                  <div key={j} className="com-rama">
                    <span className="eb">{r.nombre}</span>
                    <Pasos pasos={r.pasos} />
                  </div>
                ))}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const num = (x: number | null | undefined) => (typeof x === 'number' ? x : 0);

function DetalleDeSecuencia({ id, vuelta }: { id: string; vuelta: number }) {
  const { r, cargando } = usePedir<DetalleSecuencia>(rutaDetalle('mensajes', id), () => muestraComunicacion.secuencia(id), vuelta);
  if (!r) return <p className="sub">Leyendo los mensajes…</p>;
  if (r.tipo === 'error') return <Err>{r.motivo}</Err>;
  const d = r.datos;
  const i = d.inscritos;
  return (
    <div className={`com-detalle${cargando ? ' adm-cargando' : ''}`}>
      <Pasos pasos={d.pasos} />
      <p className="sub">
        {num(i.terminaron)} terminaron · {num(i.en_curso)} en curso
        {num(i.salieron) ? ` · ${num(i.salieron)} salieron` : ''}
        {num(i.cancelados) ? ` · ${num(i.cancelados)} cancelados` : ''}
        {num(i.pausados) ? ` · ${num(i.pausados)} en pausa` : ''}
      </p>
    </div>
  );
}

function DetalleDeAutomatizacion({ id, vuelta }: { id: string; vuelta: number }) {
  const { r, cargando } = usePedir<DetalleAutomatizacion>(rutaDetalle('automatizaciones', id), () => muestraComunicacion.automatizacion(id), vuelta);
  if (!r) return <p className="sub">Leyendo qué hace…</p>;
  if (r.tipo === 'error') return <Err>{r.motivo}</Err>;
  const d = r.datos;
  const c = d.corridas;
  return (
    <div className={`com-detalle${cargando ? ' adm-cargando' : ''}`}>
      <p className="sub">
        <b>Cuándo:</b> {d.cuando}
        {d.pausa_por_miembro ? ` No le vuelve a escribir al mismo miembro en ${d.pausa_por_miembro}.` : ''}
      </p>
      <Pasos pasos={d.pasos} />
      <p className="sub">
        {num(c.total) === 0
          ? 'Todavía no ha corrido.'
          : `Corrió ${num(c.total)} ${num(c.total) === 1 ? 'vez' : 'veces'}: ${num(c.bien)} bien${num(c.fallaron) ? `, ${num(c.fallaron)} fallaron` : ''}${num(c.pendientes) ? `, ${num(c.pendientes)} pendientes` : ''}.`}
      </p>
    </div>
  );
}

function Estado({ prendida }: { prendida: boolean }) {
  return prendida ? <Insignia tono="success">Prendida</Insignia> : <Insignia>Apagada</Insignia>;
}

function Abrir({ abierto, cambia, texto }: { abierto: boolean; cambia: () => void; texto: string }) {
  return (
    <Boton tam="sm" v="ghost" ico={abierto ? ChevronDown : ChevronRight} aria-expanded={abierto} onClick={cambia}>
      {abierto ? 'Ocultar' : texto}
    </Boton>
  );
}

function Mensajes({ vuelta }: { vuelta: number }) {
  const { r, cargando } = usePedir<ListaSecuencias>(rutaLista('mensajes'), () => muestraComunicacion.lista('mensajes') as ListaSecuencias, vuelta);
  const [abierta, setAbierta] = useState<string | null>(null);
  if (!r) return <p className="sub">Leyendo StickyHive…</p>;
  if (r.tipo === 'error') return <Err>{r.motivo}</Err>;
  const lista = r.datos.secuencias;
  const on = lista.filter((s) => s.prendida).length;
  return (
    <div className={cargando ? 'adm-cargando' : undefined}>
      <p className="sub com-resumen">
        {lista.length === 0
          ? 'No hay secuencias en StickyHive.'
          : `${lista.length} ${lista.length === 1 ? 'secuencia' : 'secuencias'}, ${on} ${on === 1 ? 'prendida' : 'prendidas'}.`}
      </p>
      {lista.map((s) => {
        const abierto = abierta === s.id;
        return (
          <Tarjeta key={s.id} className="adm-t com-item" titulo={s.nombre} extra={<Estado prendida={s.prendida} />}>
            {s.descripcion && <p className="sub">{s.descripcion}</p>}
            <dl className="com-dl">
              <dt>Entra</dt>
              <dd>{[s.entrada, ...s.condiciones].join(' ')}</dd>
              <dt>Sale</dt>
              <dd>{s.salida.length ? s.salida.join(' ') : 'Al terminar los pasos.'}</dd>
            </dl>
            <div className="com-pie">
              <span className="sub">{resumenSecuencia(s)}</span>
              <Abrir abierto={abierto} cambia={() => setAbierta(abierto ? null : s.id)} texto="Ver los mensajes" />
            </div>
            {abierto && <DetalleDeSecuencia id={s.id} vuelta={vuelta} />}
          </Tarjeta>
        );
      })}
    </div>
  );
}

function Automatizaciones({ vuelta }: { vuelta: number }) {
  const { r, cargando } = usePedir<ListaAutomatizaciones>(
    rutaLista('automatizaciones'),
    () => muestraComunicacion.lista('automatizaciones') as ListaAutomatizaciones,
    vuelta,
  );
  const [abierta, setAbierta] = useState<string | null>(null);
  if (!r) return <p className="sub">Leyendo StickyHive…</p>;
  if (r.tipo === 'error') return <Err>{r.motivo}</Err>;
  const grupos = r.datos.disparadores;
  const cuenta = prendidas(grupos);
  return (
    <div className={cargando ? 'adm-cargando' : undefined}>
      <p className="sub com-resumen">
        {cuenta.total === 0
          ? 'No hay automatizaciones para estos momentos en StickyHive.'
          : `${cuenta.total} ${cuenta.total === 1 ? 'automatización' : 'automatizaciones'}, ${cuenta.prendidas} ${cuenta.prendidas === 1 ? 'prendida' : 'prendidas'}.`}
      </p>
      {grupos.map((g) => (
        <Tarjeta key={g.tipo} className="adm-t com-item" eb="Cuándo se dispara" titulo={g.nombre}>
          {g.automatizaciones.length === 0 ? (
            <p className="sub">No hay ninguna automatización para este momento.</p>
          ) : (
            <ul className="com-autos">
              {g.automatizaciones.map((a) => {
                const abierto = abierta === a.id;
                return (
                  <li key={a.id}>
                    <div className="com-auto-c">
                      <div className="com-auto-t">
                        <div className="com-paso-n">
                          <b>{a.nombre}</b>
                          <Estado prendida={a.prendida} />
                        </div>
                        {a.descripcion && <p className="sub">{a.descripcion}</p>}
                        <span className="sub">{a.ultima_corrida ? `Última vez: ${fechaHora(a.ultima_corrida)}` : 'Nunca ha corrido.'}</span>
                      </div>
                      <Abrir abierto={abierto} cambia={() => setAbierta(abierto ? null : a.id)} texto="Ver qué hace" />
                    </div>
                    {abierto && <DetalleDeAutomatizacion id={a.id} vuelta={vuelta} />}
                  </li>
                );
              })}
            </ul>
          )}
        </Tarjeta>
      ))}
    </div>
  );
}

const CUADROS: readonly { c: Cuadro; ico: LucideIcon; titulo: string; texto: string }[] = [
  {
    c: 'mensajes',
    ico: MessageCircle,
    titulo: 'Mensajes directos a miembros',
    texto: 'Las secuencias de StickyHive: una serie de mensajes, con sus tiempos, que le llega a cada miembro inscrito.',
  },
  {
    c: 'automatizaciones',
    ico: Zap,
    titulo: 'Automatizaciones',
    texto: 'Lo que pasa solo cuando un miembro entra, se activa, se vuelve inactivo, regresa, va a cancelar, le rechazan la tarjeta o publica su primer post.',
  },
];

export function Comunicacion() {
  const [cuadro, setCuadro] = useState<Cuadro | null>(null);
  const [vuelta, setVuelta] = useState(0);
  const otraVez = useCallback(() => setVuelta((n) => n + 1), []);
  if (!cuadro) {
    return (
      <>
        <div className="com-cuadros">
          {CUADROS.map(({ c, ico: I, titulo, texto }) => (
            <button key={c} type="button" className="com-cuadro" onClick={() => setCuadro(c)}>
              <span className="com-cuadro-i" aria-hidden>
                <I size={22} />
              </span>
              <b>{titulo}</b>
              <span className="sub">{texto}</span>
              <span className="com-ir">
                Ver <ChevronRight size={16} aria-hidden />
              </span>
            </button>
          ))}
        </div>
        <Ayuda>Por ahora Comunicación solo muestra lo que hay en StickyHive. Prender, apagar o cambiar un texto todavía se hace en StickyHive.</Ayuda>
      </>
    );
  }
  const actual = CUADROS.find((x) => x.c === cuadro)!;
  return (
    <>
      <div className="adm-acciones">
        <Boton tam="sm" v="ghost" ico={ArrowLeft} onClick={() => setCuadro(null)}>
          Comunicación
        </Boton>
        <h2 className="com-h">{actual.titulo}</h2>
        <span className="sp" />
        <Boton tam="sm" ico={RefreshCw} onClick={otraVez}>
          Actualizar
        </Boton>
      </div>
      {cuadro === 'mensajes' ? <Mensajes vuelta={vuelta} /> : <Automatizaciones vuelta={vuelta} />}
      <Ayuda>
        Solo se lee: nada de aquí prende, apaga ni manda mensajes. Las variables como <span className="com-var">nombre</span> las llena StickyHive con los datos
        de cada miembro.
      </Ayuda>
    </>
  );
}
