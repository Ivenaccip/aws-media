// Panel de administrador (Fase 3, docs/os-v4/HANDOFF-ADMIN.md): costos de IA (R1), miembros del export (R2), el
// invitador (R3) y Grabaciones: las lecciones del Aula (OS·69.1) y las clases sueltas (R6). Costos, miembros e invitador SOLO LEEN
// (D-H3). Los números se calculan al abrir (D-H5); «Actualizar» los vuelve a pedir. Grabaciones sí escribe sobre /api/admin/clases:
// subir es gratis, y lo que cuesta (procesar) o es público (el post) espera a que el admin vea el monto o el texto y confirme. Quién entra lo decide el servidor (grupo `admin` de Cognito): esta pantalla no
// esconde nada por su cuenta.
//
// Las secciones van en una barra a la izquierda (en celular, pestañas arriba). Sin
// API detrás (el OS solo con Vite) enseña los datos de muestra, sin aviso: los
// correos son @ejemplo.com. Va fuera de «Tu espacio» (sin Shell): no es una sección
// del miembro.
import { ArrowLeft, Clapperboard, Coins, Inbox, MessageCircleQuestion, MessagesSquare, RefreshCw, Sparkles, TriangleAlert, Users } from 'lucide-react';
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { GraficaDias } from '../components/GraficaDias';
import { Ayuda, Barra, Boton, Err, Insignia, Logo, Pestanas, Tarjeta } from '../components/ui';
import { muestra } from '../data/muestraAdmin';
import { pedir, type FiltroCostos, type Resultado } from '../lib/admin/api';
import { accionDe, cambiarCuenta, CONFIRMA, type Accion } from '../lib/admin/miembros';
import { Comunicacion } from './admin/Comunicacion';
import { Grabaciones } from './admin/Grabaciones';
import { NombreLlama } from './admin/NombreLlama';
import { Preguntas } from './admin/Preguntas';
import {
  dia, dolares, enPeriodo, estadoCuenta, estadoMiembro, estadoSkool, fechaHora, FILTROS, filtrar, mesesRecientes, METRICAS, modo, nombreHerramienta, nombreMes,
  ORIGEN, PERIODOS, porIngreso, resultado, resumir, cifraMetrica, type Filtro, type Metrica, type Periodo,
} from '../lib/admin/formato';
import type { Costos, Datos, Envio, Invitador, Miembros, Persona, Vista } from '../lib/admin/tipos';

/** Las secciones del panel: las tres que leen DynamoDB, Comunicación (StickyHive, solo lectura), Grabaciones, las preguntas a la clase y el nombre de la llama (la votación). */
type Seccion = Vista | 'comunicacion' | 'grabaciones' | 'preguntas' | 'llama';

const PESTANAS: readonly (readonly [Seccion, string])[] = [
  ['costos', 'Costos de IA'],
  ['miembros', 'Miembros'],
  ['invitador', 'Invitador'],
  ['comunicacion', 'Comunicación'],
  ['grabaciones', 'Grabaciones'],
  ['preguntas', 'Preguntas a la clase'],
  ['llama', 'Nombre de la llama'],
];

/**
 * Pide una vista al abrirla y cada vez que cambia el filtro (mes, herramienta) o se
 * pulsa «Actualizar». Mientras llega lo nuevo deja lo anterior a media luz (sin
 * parpadeo ni saltos).
 */
function useVista<V extends Vista>(vista: V, deMuestra: () => Datos[V], filtro: FiltroCostos = {}) {
  const { mes, herramienta } = filtro;
  const [r, setR] = useState<Resultado<Datos[V]> | null>(null);
  const [cargando, setCargando] = useState(true);
  const [vuelta, setVuelta] = useState(0);
  useEffect(() => {
    let vivo = true;
    setCargando(true);
    void pedir(vista, deMuestra(), { ...(mes ? { mes } : {}), ...(herramienta ? { herramienta } : {}) }).then((x) => {
      if (vivo) {
        setR(x);
        setCargando(false);
      }
    });
    return () => {
      vivo = false;
    };
    // `deMuestra` y `filtro` cambian de identidad en cada render: lo que manda es la vista y lo que filtra
  }, [vista, mes, herramienta, vuelta]);
  const otraVez = useCallback(() => setVuelta((n) => n + 1), []);
  return { r, cargando, otraVez };
}

/** La fila de arriba de cada sección: lo que la filtra (mes, herramienta) a la izquierda, «Actualizar» a la derecha. */
function Acciones({ otraVez, cargando, children }: { otraVez: () => void; cargando: boolean; children?: ReactNode }) {
  return (
    <div className="adm-acciones">
      {children}
      <span className="sp" />
      <Boton tam="sm" v="ghost" ico={RefreshCw} onClick={otraVez} aria-busy={cargando}>Actualizar</Boton>
    </div>
  );
}

function Estado<T>({ r, cargando, otraVez, children }: { r: Resultado<T> | null; cargando: boolean; otraVez: () => void; children: (d: T) => ReactNode }) {
  if (!r) return <p className="sub" role="status">Leyendo…</p>;
  if (r.tipo === 'error') {
    return (
      <div className="adm-vacio">
        <Err>{r.motivo}</Err>
        <Boton tam="sm" ico={RefreshCw} onClick={otraVez}>Intentar otra vez</Boton>
      </div>
    );
  }
  return <div className={cargando ? 'adm-cargando' : undefined} aria-busy={cargando}>{children(r.datos)}</div>;
}

function Cifra({ eb, valor, nota, children }: { eb: string; valor: ReactNode; nota?: ReactNode; children?: ReactNode }) {
  return (
    <div className="adm-cifra">
      <span className="eb">{eb}</span>
      <b>{valor}</b>
      {children}
      {nota && <span className="sm sec">{nota}</span>}
    </div>
  );
}

// ─────────────────────────────────────────── R1 · costos de IA

function VistaCostos() {
  const meses = useMemo(() => mesesRecientes(new Date(), 12), []);
  const [mes, setMes] = useState(meses[0]!);
  // '' = todas. Las opciones las da el servidor (las que hoy anotan + las del mes);
  // se guardan las últimas para que el selector no se vacíe mientras carga o si falla.
  const [herramienta, setHerramienta] = useState('');
  const [opciones, setOpciones] = useState<readonly string[]>([]);
  const { r, cargando, otraVez } = useVista('costos', () => muestra.costos(mes, new Date(), herramienta), { mes, herramienta });
  useEffect(() => {
    if (r && r.tipo !== 'error' && Array.isArray(r.datos.opciones)) setOpciones(r.datos.opciones);
  }, [r]);
  const lista = herramienta && !opciones.includes(herramienta) ? [...opciones, herramienta] : opciones;
  return (
    <>
      <Acciones otraVez={otraVez} cargando={cargando}>
        <select className="in adm-mes" aria-label="Mes" value={mes} onChange={(ev) => setMes(ev.target.value)}>
          {meses.map((m) => <option key={m} value={m}>{nombreMes(m)}</option>)}
        </select>
        <select className="in adm-mes" aria-label="Herramienta" value={herramienta} onChange={(ev) => setHerramienta(ev.target.value)}>
          <option value="">Todas las herramientas</option>
          {lista.map((h) => <option key={h} value={h}>{nombreHerramienta(h)}</option>)}
        </select>
      </Acciones>
      <Estado r={r} cargando={cargando} otraVez={otraVez}>{(d: Costos) => <Costo d={d} />}</Estado>
    </>
  );
}

const ORDEN_METRICAS: readonly Metrica[] = ['usd', 'llamadas', 'miembros', 'sin_precio'];

function Costo({ d }: { d: Costos }) {
  const [metrica, setMetrica] = useState<Metrica>('usd');
  const herramientas = Object.entries(d.herramientas);
  const totales: Record<Metrica, number> = {
    usd: d.total.usd, llamadas: d.total.llamadas, miembros: d.total.miembros, sin_precio: d.total.sin_precio,
  };
  const sola = d.herramienta ? nombreHerramienta(d.herramienta) : null;
  const titulo = `${METRICAS[metrica].grafica} · ${nombreMes(d.mes)}${sola ? ` · ${sola}` : ''}`;
  return (
    <>
      <div className="adm-cifras" role="group" aria-label="Qué ver día a día">
        {ORDEN_METRICAS.map((m) => (
          <button key={m} type="button" className={`adm-cifra adm-elige${m === metrica ? ' on' : ''}`} aria-pressed={m === metrica} onClick={() => setMetrica(m)}>
            <span className="eb">{m === 'usd' ? `Gasto de ${nombreMes(d.mes)}` : METRICAS[m].cifra}</span>
            <b>{cifraMetrica(m, totales[m])}</b>
          </button>
        ))}
      </div>
      {d.total.sin_precio > 0 && (
        <Ayuda ico={TriangleAlert}>
          Hubo {d.total.sin_precio === 1 ? 'una llamada' : `${d.total.sin_precio} llamadas`} a un modelo sin tarifa en <span className="mono">tools/pricing.json</span>: sus
          dólares no están en el total. Agrega su tarifa para que cuenten desde la siguiente llamada.
        </Ayuda>
      )}
      {d.total.llamadas === 0 ? (
        <Tarjeta className="adm-t">
          <p className="sub">No hay llamadas{sola ? ` de ${sola}` : ''} anotadas en {nombreMes(d.mes)}.</p>
        </Tarjeta>
      ) : (
        <>
          <div className="adm-graf">
            <Tarjeta
              className="adm-t" titulo={METRICAS[metrica].grafica}
              extra={<span className="adm-total"><span className="eb">Total del mes</span><b>{dolares(d.total.usd)}</b></span>}
            >
              <GraficaDias dias={d.dias} metrica={metrica} titulo={titulo} />
              {d.sin_dia.llamadas > 0 && (
                <p className="sm sec adm-sin-dia">
                  {d.sin_dia.llamadas === 1 ? 'Una llamada' : `${d.sin_dia.llamadas} llamadas`} ({dolares(d.sin_dia.usd)}) son de antes de que se
                  anotara el día: cuentan en el total, no en la gráfica.
                </p>
              )}
            </Tarjeta>
            <Tarjeta className="adm-t" titulo="Costo por miembro">
              <ul className="adm-personas">
                {d.por_persona.map((p) => <PersonaCosto key={p.usuario} p={p} />)}
              </ul>
            </Tarjeta>
          </div>
          {/* con una herramienta elegida, la tabla sería una fila igual a las cifras */}
          {!d.herramienta && <Tarjeta className="adm-t" eb="Por herramienta" titulo="Qué herramienta gasta">
            <div className="adm-tabla-w">
              <table className="adm-tabla">
                <thead><tr><th>Herramienta</th><th className="num">Gasto</th><th className="num">Llamadas</th><th className="num">Sin tarifa</th><th className="num">Miembros</th></tr></thead>
                <tbody>
                  {herramientas.map(([h, g]) => (
                    <tr key={h}>
                      <td>{nombreHerramienta(h)}</td>
                      <td className="num">{dolares(g.usd)}</td>
                      <td className="num">{g.llamadas}</td>
                      <td className="num">{g.sin_precio}</td>
                      <td className="num">{g.miembros}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Tarjeta>}
        </>
      )}
      <Ayuda>
        Hoy solo COI llama a un modelo. La Biblioteca de prompts no usa IA (guardar o copiar un prompt no cuesta), así que sale en
        ceros. Cada herramienta nueva que llame a un modelo suma aquí cuando anote su costo.
      </Ayuda>
    </>
  );
}

/** Nombre, correo y lo que gastó en el mes (todas sus herramientas). */
function PersonaCosto({ p }: { p: Persona }) {
  const nombre = p.sin_usuario ? 'Sin usuario' : p.nombre ?? p.correo ?? 'Sin fila en miembros';
  const correo = p.sin_usuario ? 'llamadas sin sesión' : p.correo ?? p.usuario;
  return (
    <li>
      <span className="quien">
        <b>{nombre}</b>
        <span className="sm sec">{correo}</span>
      </span>
      <span className="cuanto">{dolares(p.usd)}</span>
    </li>
  );
}

// ─────────────────────────────────────────── R2 · miembros

/** La lista se enseña de 10 en 10 (lo pidió el dueño). */
const PAGINA = 10;

function VistaMiembros() {
  const [periodo, setPeriodo] = useState<Periodo>('total');
  const { r, cargando, otraVez } = useVista('miembros', () => muestra.miembros());
  return (
    <>
      <Acciones otraVez={otraVez} cargando={cargando}>
        <select className="in adm-mes" aria-label="Periodo de ingreso" value={periodo} onChange={(ev) => setPeriodo(ev.target.value as Periodo)}>
          {PERIODOS.map(([p, t]) => <option key={p} value={p}>{t}</option>)}
        </select>
      </Acciones>
      <Estado r={r} cargando={cargando} otraVez={otraVez}>{(d: Miembros) => <ListaMiembros d={d} periodo={periodo} otraVez={otraVez} />}</Estado>
    </>
  );
}

function ListaMiembros({ d, periodo, otraVez }: { d: Miembros; periodo: Periodo; otraVez: () => void }) {
  const [filtro, setFiltro] = useState<Filtro>('todos');
  const [busca, setBusca] = useState('');
  const [cuantos, setCuantos] = useState(PAGINA);
  // suspender o reactivar: una a la vez, con su confirmación debajo de la fila
  const [confirma, setConfirma] = useState<{ correo: string; nombre: string; accion: Accion } | null>(null);
  const [trabajando, setTrabajando] = useState(false);
  // lo que salió bien va arriba de la lista (la fila puede cambiar de filtro); lo que falló, en la confirmación
  const [aviso, setAviso] = useState<string | null>(null);
  const [falla, setFalla] = useState<string | null>(null);
  const abrir = (c: { correo: string; nombre: string; accion: Accion } | null) => {
    setAviso(null);
    setFalla(null);
    setConfirma(c);
  };
  const cambiar = async () => {
    if (!confirma) return;
    setTrabajando(true);
    setFalla(null);
    try {
      const r = await cambiarCuenta(confirma.accion, confirma.correo);
      const texto = CONFIRMA[confirma.accion].listo(confirma.nombre);
      setAviso(r.anotado ? texto : `${texto} No tiene fila en el export, así que la lista no lo marca.`);
      setConfirma(null);
      otraVez();
    } catch (e) {
      setFalla(e instanceof Error ? e.message : 'No se pudo. Inténtalo en unos minutos.');
    } finally {
      setTrabajando(false);
    }
  };
  // «hoy» es el de cuando llegaron los datos: «Actualizar» lo mueve
  const ahora = useMemo(() => new Date(), [d]);
  // el periodo filtra por fecha de ingreso; las cifras se cuentan sobre el periodo
  const delPeriodo = useMemo(() => porIngreso(d.miembros.filter((m) => enPeriodo(m.ingreso, periodo, ahora))), [d.miembros, periodo, ahora]);
  const lista = useMemo(() => filtrar(delPeriodo, filtro, busca), [delPeriodo, filtro, busca]);
  useEffect(() => setCuantos(PAGINA), [periodo]);
  const s = resumir(delPeriodo);
  const vistos = Math.min(cuantos, lista.length);
  return (
    <>
      <div className="adm-cifras cinco">
        <Cifra eb="En el export" valor={s.en_export} nota={d.vigente_desde ? `carga del ${fechaHora(d.vigente_desde)}` : 'todavía no hay carga'} />
        <Cifra eb="Sin cuenta" valor={s.sin_cuenta} nota="del export, sin entrar al OS" />
        <Cifra eb="Nunca invitados" valor={s.nunca_invitados} nota="sin cuenta y sin ningún correo" />
        <Cifra eb="Por revisar" valor={s.revisar} nota="el bot no los toca" />
        <Cifra eb="Bajas por revisar" valor={s.bajas} nota="salieron de Skool y aún pueden entrar" />
      </div>
      <div className="adm-filtros">
        <Pestanas items={FILTROS} valor={filtro} cambia={(f) => { setFiltro(f); setCuantos(PAGINA); }} etiqueta="Filtrar miembros" />
        <input className="in adm-busca" type="search" value={busca} placeholder="Busca por nombre o correo" aria-label="Buscar miembro"
          onChange={(ev) => { setBusca(ev.target.value); setCuantos(PAGINA); }} />
      </div>
      <Tarjeta className="adm-t" eb={`${lista.length} de ${s.total}`} titulo="Miembros">
        {aviso && <p className="sm adm-aviso" role="status">{aviso}</p>}
        {lista.length === 0 ? <p className="sub">{s.total === 0 ? 'Nadie ingresó en ese periodo.' : 'Nadie con ese filtro.'}</p> : (
          <div className="adm-tabla-w">
            <table className="adm-tabla">
              <thead><tr><th>Miembro</th><th>Plan</th><th>Ingreso</th><th>Export</th><th>Cuenta</th><th>Último correo</th><th className="num">Enviados</th></tr></thead>
              <tbody>
                {lista.slice(0, cuantos).map((m) => {
                  const e = estadoMiembro(m);
                  const sk = estadoSkool(m.skool, d.vigente_desde);
                  const c = estadoCuenta(m);
                  const accion = accionDe(m);
                  const abierta = confirma?.correo === m.correo;
                  return (
                    <Fragment key={m.correo}>
                      <tr className={abierta ? 'adm-fila-abierta' : undefined}>
                        <td><b>{m.nombre || m.correo}</b><span className="sm sec adm-sub">{m.correo}</span></td>
                        <td>{m.plan ?? '—'}{m.precio ? <span className="sm sec adm-sub">{m.precio}</span> : null}</td>
                        <td className="nw">{dia(m.ingreso)}</td>
                        <td>
                          <span className="adm-insignias">
                            <Insignia tono={e.tono}>{e.texto}</Insignia>
                            {sk && <Insignia tono={sk.tono}>{sk.texto}</Insignia>}
                          </span>
                        </td>
                        <td>
                          <span className="adm-insignias">
                            <Insignia tono={c.tono}>{c.texto}</Insignia>
                            {accion && !abierta && (
                              <Boton tam="sm" v={accion === 'suspender' ? 'secondary' : 'ghost'} disabled={trabajando}
                                onClick={() => abrir({ correo: m.correo, nombre: m.nombre || m.correo, accion })}>
                                {CONFIRMA[accion].boton}…
                              </Boton>
                            )}
                          </span>
                        </td>
                        <td><UltimoEnvio e={m.ultima} /></td>
                        <td className="num">{m.enviados}</td>
                      </tr>
                      {abierta && confirma && (
                        <tr className="adm-fila-confirma">
                          <td colSpan={7}>
                            <ConfirmarCuenta accion={confirma.accion} nombre={confirma.nombre} trabajando={trabajando} falla={falla}
                              alConfirmar={() => void cambiar()} alCancelar={() => abrir(null)} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {lista.length > 0 && (
          <div className="adm-pagina">
            <span className="sm sec" role="status">Ves {vistos} de {lista.length}</span>
            {lista.length > cuantos && (
              <Boton tam="sm" onClick={() => setCuantos((n) => n + PAGINA)}>Cargar {Math.min(PAGINA, lista.length - cuantos)} más</Boton>
            )}
          </div>
        )}
      </Tarjeta>
      <Ayuda>
        «Bajas por revisar» son quienes tienen cuenta y salieron de Skool: StickyHive avisó que se fueron, o el export vigente
        ya no los trae. Nadie se suspende solo: tú lo decides con «Suspender». Pasos, ficha, medallas y estados como
        «Enfriándose» llegan con el back del avance del miembro (Fase 1): todavía nadie los escribe.
      </Ayuda>
    </>
  );
}

/** «¿Suspender la cuenta de Ana?», debajo de su fila: el foco entra al botón de confirmar al abrirse. */
function ConfirmarCuenta({ accion, nombre, trabajando, falla, alConfirmar, alCancelar }: { accion: Accion; nombre: string; trabajando: boolean; falla: string | null; alConfirmar: () => void; alCancelar: () => void }) {
  const si = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    si.current?.focus();
  }, []);
  const t = CONFIRMA[accion];
  return (
    <div className="adm-confirma" role="alertdialog" aria-labelledby="adm-confirma-t" aria-describedby="adm-confirma-d">
      <b id="adm-confirma-t">{t.pregunta(nombre)}</b>
      <p id="adm-confirma-d" className="sm sec">{t.explica}</p>
      {falla && <Err>{falla}</Err>}
      <div className="adm-confirma-acc">
        <button ref={si} type="button" className="btn inverse sm" disabled={trabajando} aria-busy={trabajando} onClick={alConfirmar}>
          {trabajando ? t.enCurso : t.boton}
        </button>
        <button type="button" className="btn ghost sm" disabled={trabajando} onClick={alCancelar}>Cancelar</button>
      </div>
    </div>
  );
}

function UltimoEnvio({ e }: { e: Envio | null }) {
  if (!e) return <span className="sec">Ninguno</span>;
  const r = resultado(e.resultado);
  return (
    <span className="adm-envio">
      <b>{e.nombre_paso}</b>
      <Insignia tono={r.tono}>{r.texto}</Insignia>
      <span className="sm sec">{fechaHora(e.creado)} · {ORIGEN[e.origen] ?? e.origen}</span>
    </span>
  );
}

// ─────────────────────────────────────────── R3 · invitador

function VistaInvitador() {
  const { r, cargando, otraVez } = useVista('invitador', muestra.invitador);
  return (
    <>
      <Acciones otraVez={otraVez} cargando={cargando} />
      <Estado r={r} cargando={cargando} otraVez={otraVez}>{(d: Invitador) => <Invitacion d={d} />}</Estado>
    </>
  );
}

const RESULTADOS = ['enviado', 'enviando', 'fallo', 'ensayo'] as const;

function Invitacion({ d }: { d: Invitador }) {
  const i = d.interruptor;
  const m = modo(i.modo);
  return (
    <>
      {d.avisos.map((a) => <Err key={a}>{a}</Err>)}
      {d.atorados.length > 0 && (
        <Err>
          {d.atorados.length} envío(s) del bot se quedaron «enviándose» (la Lambda murió entre anotar y confirmar). No se
          reintentan solos: revisa en Cognito si el correo salió.
        </Err>
      )}
      <div className="adm-cifras">
        <Cifra eb="Modo" valor={<Insignia tono={m.tono} tam="md">{m.texto}</Insignia>} nota={i.nunca_puesto ? 'nunca se puso' : `desde ${fechaHora(i.creado)}`} />
        <Cifra eb="Tope del día" valor={i.tope} nota={`${i.frecuencia}${i.nota ? ` · «${i.nota}»` : ''}`} />
        <Cifra eb="Salieron hoy" valor={`${d.cupo.envios_hoy} de ${d.cupo.tope}`} nota={`al bot le quedan ${d.cupo.libre_bot} (deja ${d.cupo.reserva_pagina} a la página)`}>
          <Barra valor={d.cupo.envios_hoy} max={Math.max(d.cupo.tope, 1)} etiqueta="Cupo de hoy" />
        </Cifra>
        <Cifra eb="Siguiente salida" valor={fechaHora(d.reloj.siguiente_salida)} nota={d.reloj.toca ? 'le toca correr' : `no le toca: próxima ${fechaHora(d.reloj.proxima_corrida)}`} />
      </div>
      <Ayuda>
        El día de Cognito empezó el {fechaHora(d.cupo.corte)} (hora centro). «Salieron hoy» cuenta los envíos con fila del OS; el
        bot además mira las cuentas del pool.
      </Ayuda>

      <div className="gr2 adm-gr">
        <Tarjeta className="adm-t" eb="Desde el corte de hoy" titulo="Envíos por origen">
          <div className="adm-tabla-w">
            <table className="adm-tabla">
              <thead><tr><th>Origen</th>{RESULTADOS.map((x) => <th key={x} className="num">{resultado(x).texto.split(' ·')[0]}</th>)}</tr></thead>
              <tbody>
                {Object.entries(d.hoy).map(([o, por]) => (
                  <tr key={o}>
                    <td>{ORIGEN[o as Envio['origen']] ?? o}</td>
                    {RESULTADOS.map((x) => <td key={x} className="num">{por[x] ?? 0}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Tarjeta>
        <Tarjeta className="adm-t" eb="Solo por consola" titulo="Lo que haría el bot hoy">
          <Ayuda ico={TriangleAlert}>{d.bot.motivo}</Ayuda>
          <p className="sm sec" style={{ marginTop: 10 }}>
            Última corrida con envíos: {d.reloj.ultima_corrida ? fechaHora(d.reloj.ultima_corrida) : 'ninguna todavía'}.
          </p>
        </Tarjeta>
      </div>

      <div className="gr2 adm-gr">
        <Tarjeta className="adm-t" eb={`${d.revisar.length}`} titulo="Esperan aprobar o excluir">
          {d.revisar.length === 0 ? <p className="sub">Nadie en «revisar».</p> : (
            <ul className="adm-lista">
              {d.revisar.map((x) => (
                <li key={x.correo}><b>{x.nombre || x.correo}</b><span className="sm sec">{x.correo} · {x.plan ?? 'sin plan'}</span></li>
              ))}
            </ul>
          )}
          <Ayuda>Se aprueban o excluyen con <span className="mono">tools/invitaciones.py aprobar</span> o <span className="mono">excluir</span>.</Ayuda>
        </Tarjeta>
        <Tarjeta className="adm-t" eb="Últimos 14 días" titulo="Altas que llegaron">
          {d.altas.length === 0 ? <p className="sub">Ninguna alta nueva.</p> : (
            <ul className="adm-lista">
              {d.altas.map((x) => (
                <li key={x.correo}>
                  <b>{x.nombre || x.correo}</b>
                  <span className="sm sec">{x.correo} · {x.plan ?? 'sin plan'} · {fechaHora(x.creado)}{x.tiene_cuenta ? ' · ya tiene cuenta' : ''}</span>
                </li>
              ))}
            </ul>
          )}
          <Ayuda>Hoy llegan con el CSV de Skool. Cuando se conecte Zapier, las altas de pago llegarán por ahí.</Ayuda>
        </Tarjeta>
      </div>

      <div className="gr2 adm-gr">
        <Tarjeta className="adm-t" eb="Interruptor" titulo="Historial de cambios">
          {d.historial.length === 0 ? <p className="sub">Nunca se movió.</p> : (
            <ul className="adm-lista">
              {d.historial.map((h) => (
                <li key={h.creado ?? h.modo}>
                  <b>{modo(h.modo).texto.split(' ·')[0]} · tope {h.tope} · {h.frecuencia}</b>
                  <span className="sm sec">{fechaHora(h.creado)}{h.nota ? ` · «${h.nota}»` : ''}</span>
                </li>
              ))}
            </ul>
          )}
        </Tarjeta>
        <Tarjeta className="adm-t" eb="CSV de Skool" titulo="Cargas del export">
          {d.cargas.length === 0 ? <p className="sub">Todavía no hay ninguna carga.</p> : (
            <ul className="adm-lista">
              {d.cargas.map((c, n) => (
                <li key={c.visto_en}>
                  <b>{c.filas ?? '?'} miembros{n === 0 ? ' · vigente' : ''}</b>
                  <span className="sm sec">del {fechaHora(c.visto_en)}</span>
                </li>
              ))}
            </ul>
          )}
        </Tarjeta>
      </div>

      <Tarjeta className="adm-t" eb={`Los ${d.recientes.length} más nuevos`} titulo="Envíos recientes">
        {d.recientes.length === 0 ? <p className="sub">Todavía no sale ningún correo.</p> : (
          <div className="adm-tabla-w">
            <table className="adm-tabla">
              <thead><tr><th>Cuándo</th><th>Correo</th><th>Paso</th><th>Origen</th><th>Resultado</th></tr></thead>
              <tbody>
                {d.recientes.map((e) => {
                  const r = resultado(e.resultado);
                  return (
                    <tr key={e.id}>
                      <td className="nw">{fechaHora(e.creado)}</td>
                      <td>{e.correo}</td>
                      <td>{e.nombre_paso}</td>
                      <td>{ORIGEN[e.origen] ?? e.origen}</td>
                      <td><Insignia tono={r.tono}>{r.texto}</Insignia></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Tarjeta>
      <Ayuda>
        Este panel solo mira. Cambiar el modo, el tope o la frecuencia sigue siendo con <span className="mono">tools/invitaciones.py modo</span>.
      </Ayuda>
    </>
  );
}

// ─────────────────────────────────────────── la pantalla

const ICONO: Record<Seccion, typeof Coins> = {
  costos: Coins, miembros: Users, invitador: Inbox, comunicacion: MessagesSquare, grabaciones: Clapperboard, preguntas: MessageCircleQuestion, llama: Sparkles,
};

const volver = () => {
  window.location.hash = '#/inicio';
};

export function Admin() {
  const [vista, setVista] = useState<Seccion>('costos');
  // Grabaciones se queda montada (oculta) una vez abierta: una subida en curso o un formulario a medias no se pierden al cambiar de sección
  const [grabacionesAbierta, setGrabacionesAbierta] = useState(false);
  const elegir = (v: Seccion) => {
    if (v === 'grabaciones') setGrabacionesAbierta(true);
    setVista(v);
  };
  return (
    <div className="shell adm">
      <nav className="side adm-side" aria-label="Secciones del panel">
        <a className="side-marca" href="#/inicio" aria-label="Ir al inicio del OS"><Logo /></a>
        <span className="adm-rol"><Insignia tono="inverse">Administrador</Insignia></span>
        {PESTANAS.map(([v, t]) => {
          const I = ICONO[v];
          const on = v === vista;
          return (
            <button key={v} type="button" className={`ni${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined} onClick={() => elegir(v)}>
              <I size={20} aria-hidden />
              <span className="sp">{t}</span>
            </button>
          );
        })}
        <div className="side-pie">
          <button type="button" className="ni" onClick={volver}>
            <ArrowLeft size={20} aria-hidden />
            <span className="sp">Volver al OS</span>
          </button>
        </div>
      </nav>
      <div className="cuerpo">
        <header className="adm-top">
          <Logo />
          <Insignia tono="inverse">Administrador</Insignia>
          <span className="sp" />
          <Boton tam="sm" v="ghost" ico={ArrowLeft} aria-label="Volver al OS" onClick={volver} />
        </header>
        <main className="adm-main" id="contenido">
          <div className="wrap-c">
            <div className="cab">
              <h1 className="h1">Panel</h1>
              <p className="sub">El gasto en IA, los miembros del export de Skool, el invitador, la comunicación con la comunidad, las grabaciones del Aula, lo que preguntan a la clase y la votación del nombre de la llama. Se calcula cada vez que lo abres.</p>
            </div>
            <div className="adm-secciones">
              <Pestanas items={PESTANAS} valor={vista} cambia={elegir} etiqueta="Secciones del panel" />
            </div>
            {vista === 'costos' && <VistaCostos />}
            {vista === 'miembros' && <VistaMiembros />}
            {vista === 'invitador' && <VistaInvitador />}
            {vista === 'comunicacion' && <Comunicacion />}
            {vista === 'preguntas' && <Preguntas />}
            {vista === 'llama' && <NombreLlama />}
            {grabacionesAbierta && (
              <div hidden={vista !== 'grabaciones'}>
                <Grabaciones />
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
