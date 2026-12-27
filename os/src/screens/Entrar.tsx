// Sección 1 · Entrar (OS·40). Te buscas por tu nombre o tu correo, te reconoces y entras con tu
// contraseña, o con un código a tu correo si es tu primera vez o la olvidaste. El back es de
// Fase 1 (contrato: docs/os-v4/OS40-ENTRAR.md; cliente: lib/entrar.ts). Con los tokens se guarda
// la sesión como en el resto del sitio (lib/sesion.ts) y el store trae tu avance (OS·44).
//
// Sin API detrás (el OS corriendo solo con Vite) es la muestra de siempre: busca en MIEMBROS de
// data/contenido.ts y entra con cualquier código, tal cual el prototipo.
import { ArrowLeft, ArrowRight, ChevronRight, Clock, Gift, Info, KeyRound, Lightbulb, Mail, RotateCcw, Route, Search, ShieldCheck, UserPlus, Wrench } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';

import { Ayuda, Avatar, Boton, Err, Logo, Tip } from '../components/ui';
import { MIEMBROS, SKOOL, type Miembro } from '../data/contenido';
import {
  DIGITOS,
  NO_RESPONDE,
  REQUISITOS_CLAVE,
  SIN_SALIDA,
  buscar,
  conClave,
  mesDe,
  nuevaClave,
  pedirCodigo,
  sePuedeBuscar,
  segundosDeEspera,
  soloDigitos,
  type Busqueda,
  type Persona,
  type Resultado,
} from '../lib/entrar';
import { preguntaPendiente } from '../lib/diccionario';
import { corto, llano, nombra } from '../lib/ficha';
import { ve, type Ruta } from '../lib/router';
import { guardarTokens, modo as modoDeLaPagina, type Modo, type Tokens } from '../lib/sesion';
import { useOS } from '../state/store';

const CORREO_OK = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
type RutaEntrar = Extract<Ruta, 'entrar' | 'eres' | 'clave' | 'codigo' | 'registro'>;

/** A quién eligió, para que una recarga en «¿Eres tú?» o en el código no la pierda. Solo el
 *  `ref` opaco, «Ana L.» y el mes: nada que no se vea ya en la pantalla. */
const GUARDA = 'os-entrar-persona';

function leePersona(): Persona | null {
  try {
    const p = JSON.parse(window.sessionStorage.getItem(GUARDA) ?? 'null') as Persona | null;
    return p && typeof p.ref === 'string' && typeof p.nombre === 'string' ? p : null;
  } catch {
    return null;
  }
}

function guardaPersona(p: Persona | null): void {
  try {
    if (p) window.sessionStorage.setItem(GUARDA, JSON.stringify(p));
    else window.sessionStorage.removeItem(GUARDA);
  } catch {
    /* sin sessionStorage: una recarga regresa a buscar */
  }
}

export function Entrar({ ruta }: { ruta: RutaEntrar }) {
  const [modo, setModo] = useState<Modo | null>(null);
  const [vuelta, setVuelta] = useState(0);

  useEffect(() => {
    let vivo = true;
    // con Cognito detrás es lo real; la muestra, solo en local (sin Cognito o con Vite solo)
    void modoDeLaPagina().then((m) => {
      if (vivo) setModo(m);
    });
    return () => {
      vivo = false;
    };
  }, [vuelta]);

  return (
    <Puerta privacidad={modo === 'real'}>
      {modo === 'real' && <EntrarReal ruta={ruta} />}
      {modo === 'muestra' && <EntrarMuestra ruta={ruta} />}
      {modo === 'caido' && (
        <Caido
          onOtraVez={() => {
            setModo(null);
            setVuelta((v) => v + 1);
          }}
        />
      )}
      {modo === null && <p className="sub" aria-live="polite">Un momento…</p>}
    </Puerta>
  );
}

/** Fuera de local y sin respuesta del API: ni la muestra (nombres falsos, cualquier código entra)
 *  ni lo real. */
function Caido({ onOtraVez }: { onOtraVez: () => void }) {
  return (
    <>
      <p className="eb go">Acceso</p>
      <h1 className="h1">Ahorita no se puede entrar</h1>
      <div className="card soft stack8" role="status">
        <p className="sm">No pudimos conectar con el OS. Inténtalo en unos minutos; si sigue igual, avísanos en Skool.</p>
      </div>
      <div className="row wrap">
        <Boton v="inverse" ico={RotateCcw} onClick={onOtraVez}>Intentar otra vez</Boton>
        <Boton v="ghost" href={SKOOL} icoDer={ArrowRight}>Avisar en Skool</Boton>
      </div>
    </>
  );
}

// ─── Lo real (OS·40) ────────────────────────────────────────────────────────

function EntrarReal({ ruta }: { ruta: RutaEntrar }) {
  const { abrir, avisa } = useOS();
  const [q, setQ] = useState('');
  const [busqueda, setBusqueda] = useState<Busqueda | null>(null);
  const [yo, setYo] = useState<Persona | null>(leePersona);
  const [clave, setClave] = useState('');
  const [cod, setCod] = useState('');
  const [err, setErr] = useState('');
  const [errCod, setErrCod] = useState('');
  const [errClave, setErrClave] = useState('');
  const [aviso, setAviso] = useState('');
  const [fin, setFin] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [minutos, setMinutos] = useState(10);
  const [espera, setEspera] = useState(0);
  const titulo = useRef<HTMLHeadingElement>(null);

  // sin persona elegida no hay «¿Eres tú?» ni código: de vuelta a buscar
  useEffect(() => {
    if (ruta === 'registro' || (ruta !== 'entrar' && !yo)) ve('entrar');
  }, [ruta, yo]);

  // la cuenta regresiva para «Mandar otro código»
  useEffect(() => {
    if (espera <= 0) return;
    const t = window.setTimeout(() => setEspera((s) => s - 1), 1000);
    return () => window.clearTimeout(t);
  }, [espera]);

  useEffect(() => {
    titulo.current?.focus();
  }, [ruta]);

  const limpia = () => {
    setErr('');
    setErrCod('');
    setErrClave('');
    setAviso('');
  };
  const ir = (r: Ruta) => {
    limpia();
    ve(r);
  };

  /** Lo que se hace con un error que no es de un campo. Devuelve true si ya lo atendió. */
  const comun = (r: Extract<Resultado<unknown>, { tipo: 'error' }>): boolean => {
    if (SIN_SALIDA.includes(r.codigo)) {
      setFin(r.texto);
      return true;
    }
    if (r.codigo === 'no_encontrado') {
      // el ref ya no aparece (salió de la comunidad, o lo suspendieron): a buscar otra vez
      setYo(null);
      guardaPersona(null);
      ve('entrar');
      setErr(r.texto);
      return true;
    }
    return false;
  };

  const onBuscar = async (ev: FormEvent) => {
    ev.preventDefault();
    limpia();
    if (!sePuedeBuscar(q)) return setErr('Escribe al menos 3 letras de tu nombre, o tu correo completo.');
    setOcupado(true);
    const r = await buscar(q);
    setOcupado(false);
    // con Cognito detrás, un «sin API» es una caída (una página de error en lugar del JSON): nunca la muestra
    if (r.tipo === 'sin_api') return setErr(NO_RESPONDE);
    if (r.tipo === 'error') {
      setBusqueda(null);
      return setErr(r.texto);
    }
    setBusqueda(r.datos);
  };

  const elegir = (p: Persona) => {
    setYo(p);
    guardaPersona(p);
    setClave('');
    setFin('');
    ir('eres');
  };

  const pedir = async () => {
    if (!yo) return;
    limpia();
    setOcupado(true);
    const r = await pedirCodigo(yo.ref);
    setOcupado(false);
    if (r.tipo === 'ok') {
      setMinutos(r.datos.minutos);
      setCod('');
      setEspera(60);
      if (ruta === 'codigo') {
        setAviso('Te mandamos otro código. El anterior ya no sirve.');
        avisa('Te mandamos otro código.');
      } else ve('codigo');
      return;
    }
    if (r.tipo === 'sin_api') return setErr(NO_RESPONDE);
    if (comun(r)) return;
    if (r.codigo === 'espera') {
      // ya hay un código reciente en su correo: que lo use, y el botón cuenta los segundos
      setEspera(segundosDeEspera(r.extra));
      if (ruta !== 'codigo') ve('codigo');
      return setAviso(r.texto);
    }
    setErr(r.texto);
  };

  /** Ya hay tokens: se guarda la sesión, se trae el avance y a donde toque. */
  const completar = async (tokens: Tokens) => {
    guardarTokens(tokens);
    const nombre = yo?.nombre ?? '';
    guardaPersona(null);
    const destino = await abrir(nombre);
    // quien venía del diccionario a preguntar sigue ahí; a quien le falta la bienvenida, primero eso
    ve(destino === 'inicio' && preguntaPendiente() ? 'pregunta' : destino);
  };

  const onClave = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!yo) return;
    limpia();
    if (!clave) return setErrClave('Escribe tu contraseña.');
    setOcupado(true);
    const r = await conClave(yo.ref, clave);
    if (r.tipo === 'ok' && r.datos.estado === 'listo') return completar(r.datos.tokens);
    setOcupado(false);
    if (r.tipo === 'ok') return setErr('Ahorita no se pudo entrar. Inténtalo otra vez.');
    if (r.tipo === 'sin_api') return setErr(NO_RESPONDE);
    if (comun(r)) return;
    if (r.codigo === 'clave_incorrecta') return setErrClave(r.texto);
    setErr(r.texto);
  };

  const onCodigo = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!yo) return;
    limpia();
    if (cod.length !== DIGITOS) return setErrCod(`Escribe los ${DIGITOS} números del código.`);
    if (!clave) return setErrClave('Escribe la contraseña que vas a usar.');
    setOcupado(true);
    const r = await nuevaClave(yo.ref, cod, clave);
    if (r.tipo === 'ok' && r.datos.estado === 'listo') return completar(r.datos.tokens);
    setOcupado(false);
    if (r.tipo === 'ok') {
      // la contraseña ya quedó, pero no pudo entrar sola: que entre con ella
      ve('clave');
      return setAviso('Tu contraseña ya quedó. Entra con ella.');
    }
    if (r.tipo === 'sin_api') return setErr(NO_RESPONDE);
    if (comun(r)) return;
    switch (r.codigo) {
      case 'clave_debil':
        return setErrClave(r.texto);
      case 'codigo_incorrecto': {
        const n = r.extra.intentos_restantes;
        return setErrCod(typeof n === 'number' ? `${r.texto} Te ${n === 1 ? 'queda 1 intento' : `quedan ${n} intentos`}.` : r.texto);
      }
      case 'codigo_invalido':
      case 'codigo_vencido':
      case 'sin_intentos':
        return setErrCod(r.texto);
      default:
        return setErr(r.texto);
    }
  };

  if (fin) {
    return (
      <>
        <p className="eb go">Acceso</p>
        <h1 className="h1" ref={titulo} tabIndex={-1}>Te ayudamos en Skool</h1>
        <div className="card soft stack8">
          <p className="sm">{fin}</p>
        </div>
        <div className="row wrap">
          <Boton v="inverse" href={SKOOL} icoDer={ArrowRight}>Escribir en Skool</Boton>
          <Boton v="ghost" ico={ArrowLeft} onClick={() => { setFin(''); setYo(null); guardaPersona(null); ir('entrar'); }}>Buscar otra vez</Boton>
        </div>
      </>
    );
  }

  const pilaYo = yo?.nombre.split(' ')[0] ?? '';
  const desdeYo = mesDe(yo?.desde);

  if (ruta === 'eres' && yo) {
    return (
      <>
        <p className="eb go">Acceso · 2 de 3</p>
        <h1 className="h1" ref={titulo} tabIndex={-1}>¿Eres tú, {pilaYo}?</h1>
        <div className="card row" style={{ gap: 16 }}>
          <Avatar nombre={yo.nombre} tam={56} />
          <div>
            <b style={{ fontSize: 19, fontWeight: 700 }}>{yo.nombre}</b>
            <p className="sm sec">{desdeYo ? `Miembro desde ${desdeYo}` : 'Miembro de la comunidad'}</p>
          </div>
        </div>
        {err && <Err>{err}</Err>}
        <div className="row wrap">
          <Boton v="inverse" tam="lg" ico={KeyRound} onClick={() => { setClave(''); ir('clave'); }}>Tengo contraseña</Boton>
          <Boton ico={Mail} onClick={() => void pedir()} disabled={ocupado}>Es mi primera vez u olvidé mi contraseña</Boton>
        </div>
        <Boton v="ghost" ico={ArrowLeft} onClick={() => ir('entrar')}>No soy yo, buscar otra vez</Boton>
        <Ayuda ico={ShieldCheck}>El código llega al correo con el que entraste a Skool, nunca a otro.</Ayuda>
      </>
    );
  }

  if (ruta === 'clave' && yo) {
    return (
      <form className="stack" style={{ gap: 20 }} onSubmit={(ev) => void onClave(ev)} noValidate>
        <p className="eb go">Acceso · 3 de 3</p>
        <h1 className="h1" ref={titulo} tabIndex={-1}>Entra con tu contraseña</h1>
        <p className="sub">{yo.nombre}{desdeYo ? ` · miembro desde ${desdeYo}` : ''}</p>
        {aviso && <Ayuda ico={Info}>{aviso}</Ayuda>}
        <div>
          <label className="lbl" htmlFor="clave">Tu contraseña</label>
          <input
            id="clave" className="in" type="password" value={clave} autoComplete="current-password"
            aria-invalid={!!errClave} aria-describedby={errClave ? 'clave-err' : undefined}
            onChange={(ev) => setClave(ev.target.value)}
          />
          {errClave && <div id="clave-err"><Err>{errClave}</Err></div>}
        </div>
        {err && <Err>{err}</Err>}
        <div className="row wrap">
          <Boton type="submit" v="inverse" tam="lg" icoDer={ArrowRight} disabled={ocupado}>Entrar</Boton>
          <Boton ico={Mail} onClick={() => void pedir()} disabled={ocupado}>Olvidé mi contraseña</Boton>
        </div>
        <Boton v="ghost" ico={ArrowLeft} onClick={() => ir('eres')}>Volver</Boton>
      </form>
    );
  }

  if (ruta === 'codigo' && yo) {
    return (
      <form className="stack" style={{ gap: 20 }} onSubmit={(ev) => void onCodigo(ev)} noValidate>
        <p className="eb go">Acceso · 3 de 3</p>
        <h1 className="h1" ref={titulo} tabIndex={-1}>Escribe tu código</h1>
        <p className="sub">Lo mandamos al correo con el que entraste a Skool. Vale {minutos} minutos.</p>
        {aviso && <Ayuda ico={RotateCcw}>{aviso}</Ayuda>}
        <div>
          <label className="lbl" htmlFor="cod">Código de {DIGITOS} números</label>
          <input
            id="cod" className="in codigo" type="text" inputMode="numeric" maxLength={DIGITOS + 1} value={cod} placeholder="······"
            autoComplete="one-time-code" aria-invalid={!!errCod} aria-describedby={errCod ? 'cod-err' : undefined}
            onChange={(ev) => setCod(soloDigitos(ev.target.value))}
          />
          {errCod && <div id="cod-err"><Err>{errCod}</Err></div>}
        </div>
        <div>
          <label className="lbl" htmlFor="nueva">Tu contraseña nueva</label>
          <input
            id="nueva" className="in" type="password" value={clave} autoComplete="new-password"
            aria-invalid={!!errClave} aria-describedby={errClave ? 'nueva-err nueva-ayuda' : 'nueva-ayuda'}
            onChange={(ev) => setClave(ev.target.value)}
          />
          <div id="nueva-ayuda"><Ayuda>{REQUISITOS_CLAVE} Con ella entras las siguientes veces.</Ayuda></div>
          {errClave && <div id="nueva-err"><Err>{errClave}</Err></div>}
        </div>
        {err && <Err>{err}</Err>}
        <div className="row wrap">
          <Boton type="submit" v="inverse" tam="lg" icoDer={ArrowRight} disabled={ocupado}>Crear contraseña y entrar</Boton>
          <Boton ico={RotateCcw} onClick={() => void pedir()} disabled={ocupado || espera > 0}>
            {espera > 0 ? `Mandar otro código (${espera} s)` : 'Mandar otro código'}
          </Boton>
        </div>
        <details className="desp">
          <summary>¿No te llega el código?</summary>
          <ul>
            <li>Revisa la carpeta de spam o promociones.</li>
            <li>Llega al correo con el que entraste a Skool.</li>
            <li>Pide otro con el botón de arriba; el anterior deja de servir.</li>
          </ul>
        </details>
      </form>
    );
  }

  // Encuentra tu lugar
  const res = busqueda?.resultados ?? [];
  return (
    <>
      <p className="eb go">Acceso · 1 de 3</p>
      <h1 className="h1" ref={titulo} tabIndex={-1}>Encuentra tu lugar</h1>
      <p className="sub">Escribe tu nombre o tu correo. Si estás en la comunidad, te reconocemos.</p>
      <form className="stack8" onSubmit={(ev) => void onBuscar(ev)} noValidate>
        <label className="lbl" htmlFor="busca">Tu nombre o tu correo</label>
        <div className="row wrap" style={{ gap: 8 }}>
          <div className="in-w sp">
            <span className="ii"><Search size={20} aria-hidden /></span>
            <input
              id="busca" className="in ico" type="text" value={q} placeholder="Por ejemplo, Mariana López" autoComplete="off"
              aria-invalid={!!err} aria-describedby="busca-ayuda" onChange={(ev) => setQ(ev.target.value)}
            />
          </div>
          <Boton type="submit" v="inverse" disabled={ocupado}>Buscar</Boton>
        </div>
        <div id="busca-ayuda"><Ayuda>Al menos 3 letras de tu nombre, como lo pusiste en Skool, o tu correo completo.</Ayuda></div>
        {err && <Err>{err}</Err>}
      </form>
      {res.length > 0 && (
        <>
          <ul className="lista" aria-label="Personas que coinciden">
            {res.map((p) => (
              <li key={p.ref}>
                <button type="button" className="fila" onClick={() => elegir(p)}>
                  <Avatar nombre={p.nombre} tam={44} />
                  <span className="sp">
                    <b>{p.nombre}</b>
                    <span className="sec">{mesDe(p.desde) ? `Miembro desde ${mesDe(p.desde)}` : 'Miembro de la comunidad'}</span>
                  </span>
                  <ChevronRight size={20} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          {busqueda?.mas && <p className="cap">Hay más personas con ese nombre. Escribe también tu apellido.</p>}
        </>
      )}
      {busqueda && res.length === 0 && (
        <div className="card soft stack8" role="status">
          <h2 className="h4">No te encontramos.</h2>
          <p className="sm sec">{busqueda.texto ?? 'Revisa cómo lo escribiste o búscate por tu correo.'}</p>
        </div>
      )}
      {!busqueda && (
        <Tip ico={Lightbulb}>
          <b>¿Primera vez aquí?</b> Búscate y te mandamos un código a tu correo para crear tu contraseña.
        </Tip>
      )}
    </>
  );
}

// ─── La muestra (sin API) ───────────────────────────────────────────────────

function EntrarMuestra({ ruta }: { ruta: RutaEntrar }) {
  const { e, set, reinicia, avisa } = useOS();
  const [q, setQ] = useState('');
  const [yo, setYo] = useState<Miembro>(() => MIEMBROS.find((m) => m.n === e.nombre) ?? MIEMBROS[0]!);
  const [cod, setCod] = useState('');
  const [rn, setRn] = useState('');
  const [rc, setRc] = useState('');
  const [err, setErr] = useState('');
  const [reenvio, setReenvio] = useState(false);

  const res = q.trim().length >= 3 ? MIEMBROS.filter((m) => llano(m.n).includes(llano(q.trim()))) : [];
  const pilaYo = yo.n.split(' ')[0] ?? '';
  const ir = (r: Ruta) => {
    setErr('');
    ve(r);
  };

  if (ruta === 'eres' || ruta === 'clave') {
    return (
      <>
        <p className="eb go">Acceso · 1 de 3</p>
        <h1 className="h1">¿Eres tú, {pilaYo}?</h1>
        <div className="card row" style={{ gap: 16 }}>
          <Avatar nombre={yo.n} tam={56} />
          <div>
            <b style={{ fontSize: 19, fontWeight: 700 }}>{corto(yo.n)}</b>
            <p className="sm sec">Miembro desde {yo.desde}</p>
          </div>
        </div>
        <p className="sub">Te mandamos un código al correo con el que entraste a la comunidad, para comprobar que eres tú.</p>
        <div className="row wrap">
          <Boton v="inverse" tam="lg" icoDer={ArrowRight} onClick={() => { setCod(''); setReenvio(false); ir('codigo'); }}>Sí, mándenme el código</Boton>
          <Boton v="ghost" onClick={() => ir('entrar')}>No, buscar otra vez</Boton>
        </div>
        <Ayuda ico={ShieldCheck}>Antes del código solo se ve tu nombre, la inicial de tu apellido y el mes en que entraste.</Ayuda>
      </>
    );
  }

  if (ruta === 'codigo') {
    return (
      <>
        <p className="eb go">Acceso · 1 de 3</p>
        <h1 className="h1">Escribe tu código</h1>
        <p className="sub">Lo mandamos a {yo.correo}. Llega en menos de un minuto.</p>
        <div>
          <label className="lbl" htmlFor="cod">Código de seis números</label>
          <input
            id="cod" className="in codigo" type="text" inputMode="numeric" maxLength={6} value={cod} placeholder="······" autoComplete="one-time-code"
            onChange={(ev) => setCod(ev.target.value.replace(/\D/g, '').slice(0, 6))}
          />
          {err && <Err>{err}</Err>}
          {reenvio && !err && <Ayuda ico={RotateCcw}>Te mandamos otro código. El anterior ya no sirve.</Ayuda>}
        </div>
        <div className="row wrap">
          <Boton
            v="inverse" tam="lg" icoDer={ArrowRight}
            onClick={() => {
              if (cod.length !== 6) return setErr('Escribe los seis números del código.');
              // Si vuelve la misma persona, recupera su avance y va directo a su inicio.
              // Si entra otra, empieza de cero (cada quien tiene sus datos).
              const mismo = yo.n === e.nombre;
              if (!mismo) reinicia();
              set({ sesion: true, nombre: yo.n, correo: yo.correo, plan: mismo && e.plan !== 'visitante' ? e.plan : 'mensual' });
              ir(mismo && e.armado ? 'inicio' : 'bienvenida');
            }}
          >
            Entrar
          </Boton>
          <Boton v="ghost" ico={RotateCcw} onClick={() => { setErr(''); setReenvio(true); avisa('Te mandamos otro código.'); }}>Mandar otro código</Boton>
        </div>
        <details className="desp">
          <summary>¿No te llega el código?</summary>
          <ul>
            <li>Revisa la carpeta de spam o promociones.</li>
            <li>Confirma que es el correo con el que entraste a Skool.</li>
            <li>Pide otro código con el botón de arriba; el anterior deja de servir.</li>
          </ul>
        </details>
      </>
    );
  }

  if (ruta === 'registro') {
    return (
      <>
        <p className="eb go">Acceso · 1 de 3</p>
        <h1 className="h1">Entra con tu nombre</h1>
        <p className="sub">¿Ya pagas la comunidad? Escribe el correo de esa membresía y te reconocemos.</p>
        <div>
          <label className="lbl" htmlFor="r-n">Cómo te llamas</label>
          <input id="r-n" className="in" type="text" value={rn} onChange={(ev) => setRn(ev.target.value)} placeholder="Nombre y apellido" autoComplete="name" />
        </div>
        <div>
          <label className="lbl" htmlFor="r-c">Tu correo</label>
          <input id="r-c" className="in" type="email" value={rc} onChange={(ev) => setRc(ev.target.value)} placeholder="nombre@correo.com" autoComplete="email" />
          <Ayuda>Usa el de tu membresía en Skool: así conectamos tus clases y tus beneficios.</Ayuda>
          {err && <Err>{err}</Err>}
        </div>
        <div className="row wrap">
          <Boton
            v="inverse" tam="lg" icoDer={ArrowRight}
            onClick={() => {
              if (rn.trim().split(/\s+/).length < 2) return setErr('Escribe tu nombre completo.');
              if (!CORREO_OK.test(rc.trim())) return setErr('Revisa tu correo: le falta algo.');
              reinicia(); // cuenta nueva: sin datos de otra persona
              set({ sesion: true, nombre: nombra(rn), correo: rc.trim(), plan: 'visitante' });
              ir('bienvenida');
            }}
          >
            Crear mi cuenta
          </Boton>
          <Boton v="ghost" ico={ArrowLeft} onClick={() => ir('entrar')}>Volver a buscarme</Boton>
        </div>
        <p className="cap">
          Al crearla declaras que tienes 18 años o más y aceptas: <a href="#terminos">[Términos con registro abierto]</a> · <a href="#aviso">[Aviso actualizado]</a>
        </p>
      </>
    );
  }

  return (
    <>
      <p className="eb go">Acceso · 1 de 3</p>
      <h1 className="h1">Encuentra tu lugar</h1>
      <p className="sub">Escribe tu nombre. Si ya estás en la comunidad, entras con un código que llega a tu correo.</p>
      <div>
        <label className="lbl" htmlFor="busca">Tu nombre</label>
        <div className="in-w">
          <span className="ii"><Search size={20} aria-hidden /></span>
          <input id="busca" className="in ico" type="text" value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Por ejemplo, Mariana" autoComplete="off" />
        </div>
        <Ayuda>Con las tres primeras letras ya te buscamos. Escríbelo como lo pusiste en Skool.</Ayuda>
      </div>
      {res.length > 0 && (
        <>
          <ul className="lista" aria-label="Personas que coinciden">
            {res.map((m) => (
              <li key={m.n}>
                <button type="button" className="fila" onClick={() => { setYo(m); ir('eres'); }}>
                  <Avatar nombre={m.n} tam={44} />
                  <span className="sp">
                    <b>{corto(m.n)}</b>
                    <span className="sec">Miembro desde {m.desde}</span>
                  </span>
                  <ChevronRight size={20} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          <p className="cap">
            ¿No eres ninguno de ellos? Sigue escribiendo o{' '}
            <button type="button" className="tx" style={{ fontSize: 12 }} onClick={() => { setRn(nombra(q)); ir('registro'); }}>entra con tu nombre</button>.
          </p>
        </>
      )}
      {q.trim().length >= 3 && res.length === 0 && (
        <div className="card soft stack8">
          <h2 className="h4">No te encontramos con ese nombre.</h2>
          <p className="sm sec">Si entraste a la comunidad con otro nombre, tu correo lo resuelve. Entra con tu nombre y lo conectamos.</p>
          <div>
            <Boton ico={UserPlus} onClick={() => { setRn(nombra(q)); ir('registro'); }}>No aparezco, entrar con mi nombre</Boton>
          </div>
        </div>
      )}
      {q.trim().length < 3 && (
        <Tip ico={Lightbulb}>
          <b>¿Primera vez aquí?</b> Escribe tu nombre y te mostramos quién eres en la comunidad. Sin contraseñas: te mandamos un código al correo.
        </Tip>
      )}
    </>
  );
}

// ─── El marco de las dos ────────────────────────────────────────────────────

function Puerta({ children, privacidad = false }: { children: ReactNode; privacidad?: boolean }) {
  return (
    <div className="puerta">
      <div className="p-izq">
        <Logo />
        <div className="p-form">{children}</div>
        <p className="pie">
          ¿Te atoraste? <a href={SKOOL} target="_blank" rel="noopener noreferrer">Pide ayuda en Skool</a>
          {/* /privacidad la sirve el API (server/app.py); con Vite solo no existe */}
          {privacidad && (
            <>
              {' · '}
              <a href="/privacidad" target="_blank" rel="noopener noreferrer">Aviso de privacidad</a>
            </>
          )}
        </p>
      </div>

      <aside className="p-der" aria-label="Lo que vas a tener">
        <div className="card inv">
          <div className="stack" style={{ gap: 28 }}>
            <Logo oscuro />
            <div className="stack" style={{ gap: 12 }}>
              <p className="eb inv">Lo que vas a tener</p>
              <h2 className="h1" style={{ fontSize: 36 }}>Un camino claro, hecho a tu medida.</h2>
            </div>
          </div>
          <div className="stack" style={{ gap: 24 }}>
            <Valor ico={Route} t="Una temporada de 4 semanas" d="Las clases del Aula de Skool que te tocan, en orden y con minutos." />
            <Valor ico={Gift} t="Tu primera herramienta, de premio" d="Termina tu registro y desbloqueas COI, para que tu IA te conozca." />
            <Valor ico={Wrench} t="Tu perfil, tus herramientas y tus beneficios" d="Tu siguiente tarea, las sesiones en vivo y tus descuentos en un solo lugar." />
          </div>
          <div className="row" style={{ color: 'var(--text-on-inverse-muted)', fontSize: 14 }}>
            <Clock size={16} aria-hidden />
            <span>Te toma unos 4 minutos.</span>
            <span className="sp" />
            <span className="row" style={{ gap: 6 }}><Info size={14} aria-hidden />Tu código llega a tu correo</span>
          </div>
        </div>
      </aside>
    </div>
  );
}

function Valor({ ico: I, t, d }: { ico: typeof Route; t: string; d: string }) {
  return (
    <div className="val">
      <span className="val-i"><I size={22} aria-hidden /></span>
      <div>
        <b>{t}</b>
        <p className="sm" style={{ color: 'var(--text-on-inverse-muted)' }}>{d}</p>
      </div>
    </div>
  );
}
