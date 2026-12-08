// Sección 1 · Entrar: te busca por tu nombre y te reconoce (tal cual el prototipo).
import { ArrowLeft, ArrowRight, ChevronRight, Clock, Gift, Info, Lightbulb, RotateCcw, Route, Search, ShieldCheck, UserPlus, Wrench } from 'lucide-react';
import { useState } from 'react';

import { Ayuda, Avatar, Boton, Err, Logo, Tip } from '../components/ui';
import { MIEMBROS, SKOOL, type Miembro } from '../data/contenido';
import { corto, llano, nombra } from '../lib/ficha';
import { ve, type Ruta } from '../lib/router';
import { useOS } from '../state/store';

const CORREO_OK = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export function Entrar({ ruta }: { ruta: Extract<Ruta, 'entrar' | 'eres' | 'codigo' | 'registro'> }) {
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

  return (
    <div className="puerta">
      <div className="p-izq">
        <Logo />
        <div className="p-form">
          {ruta === 'entrar' && (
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
          )}

          {ruta === 'eres' && (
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
          )}

          {ruta === 'codigo' && (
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
          )}

          {ruta === 'registro' && (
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
          )}
        </div>
        <p className="pie">
          ¿Te atoraste? <a href={SKOOL} target="_blank" rel="noopener noreferrer">Pide ayuda en Skool</a>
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
            <span className="row" style={{ gap: 6 }}><Info size={14} aria-hidden />Sin contraseñas</span>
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
