import { useEffect } from 'react';

import { Escenarios } from './components/Escenarios';
import { Recorrido } from './components/Recorrido';
import { Shell } from './components/Shell';
import { ConVotoLlama } from './components/VotoLlama';
import { guardaPregunta } from './lib/diccionario';
import { PUERTA, SIN_SESION_DEMO, useRuta, ve } from './lib/router';
import { Admin } from './screens/Admin';
import { Beneficios } from './screens/Beneficios';
import { Biblioteca } from './screens/Biblioteca';
import { Bienvenida, Premio } from './screens/Bienvenida';
import { Coi } from './screens/Coi';
import { Entrar } from './screens/Entrar';
import { Ficha } from './screens/Ficha';
import { Herramientas } from './screens/Herramientas';
import { Inicio } from './screens/Inicio';
import { Miembros } from './screens/Miembros';
import { Perfil } from './screens/Perfil';
import { Pregunta } from './screens/Pregunta';
import { Roadmap } from './screens/Roadmap';
import { Rompecabezas } from './screens/Rompecabezas';
import { useOS } from './state/store';

function Pantalla() {
  const r = useRuta();
  const { e } = useOS();
  // Sin sesión solo se ven las pantallas de acceso (atrás no te regresa adentro).
  // El panel de administrador no depende de la sesión de la demo.
  const fuera = !e.sesion && !PUERTA.includes(r) && !SIN_SESION_DEMO.includes(r);
  useEffect(() => {
    if (!fuera) return;
    guardaPregunta(window.location.hash);
    ve('entrar');
  }, [fuera]);

  const vista = (() => {
    if (fuera) return <Entrar ruta="entrar" />;
    switch (r) {
      case 'entrar':
      case 'eres':
      case 'clave':
      case 'codigo':
      case 'registro':
        return <Entrar ruta={r} />;
      case 'bienvenida':
        return <Bienvenida />;
      case 'recorrido':
        return <Recorrido />;
      case 'cuentanos':
      case 'entendimos':
      case 'camino':
        return <Ficha ruta={r} />;
      case 'premio':
        return <Premio />;
      case 'armando':
        return <Rompecabezas />;
      case 'inicio':
        // la ventana del nombre de la llama solo vive aquí (nunca sobre el regalo ni el recorrido)
        return <ConVotoLlama><Shell activa="inicio"><Inicio /></Shell></ConVotoLlama>;
      case 'perfil':
        return <Shell activa="perfil"><Perfil /></Shell>;
      case 'roadmap':
        return <Shell activa="roadmap"><Roadmap /></Shell>;
      case 'herramientas':
        return <Shell activa="herramientas"><Herramientas /></Shell>;
      case 'pregunta':
        return <Shell activa="herramientas"><Pregunta /></Shell>;
      case 'coi':
        return <Shell activa="herramientas"><Coi /></Shell>;
      case 'biblioteca':
        return <Shell activa="herramientas"><Biblioteca /></Shell>;
      case 'beneficios':
        return <Shell activa="beneficios"><Beneficios /></Shell>;
      case 'miembros':
        return <Shell activa="miembros"><Miembros /></Shell>;
      case 'admin':
        return <Admin />;
    }
  })();
  return (
    <>
      {vista}
      {/* el panel de administrador no usa la sesión de la demo: su botón le tapaba la barra */}
      {!SIN_SESION_DEMO.includes(r) && <Escenarios ruta={r} />}
    </>
  );
}

function Tost() {
  const { tost } = useOS();
  return tost ? <div className="tost" role="status">{tost}</div> : null;
}

export function App() {
  return (
    <div className="app">
      <Pantalla />
      <Tost />
    </div>
  );
}
