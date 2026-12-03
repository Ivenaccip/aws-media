import { Escenarios } from './components/Escenarios';
import { Recorrido } from './components/Recorrido';
import { Shell } from './components/Shell';
import { useRuta } from './lib/router';
import { Beneficios } from './screens/Beneficios';
import { Bienvenida, Premio } from './screens/Bienvenida';
import { Entrar } from './screens/Entrar';
import { Ficha } from './screens/Ficha';
import { Herramientas } from './screens/Herramientas';
import { Miembros } from './screens/Miembros';
import { Perfil } from './screens/Perfil';
import { Roadmap } from './screens/Roadmap';
import { Rompecabezas } from './screens/Rompecabezas';
import { useOS } from './state/store';

function Pantalla() {
  const r = useRuta();
  const vista = (() => {
    switch (r) {
      case 'entrar':
      case 'eres':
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
      case 'perfil':
        return <Shell activa="perfil"><Perfil /></Shell>;
      case 'roadmap':
        return <Shell activa="roadmap"><Roadmap /></Shell>;
      case 'herramientas':
        return <Shell activa="herramientas"><Herramientas /></Shell>;
      case 'beneficios':
        return <Shell activa="beneficios"><Beneficios /></Shell>;
      case 'miembros':
        return <Shell activa="miembros"><Miembros /></Shell>;
    }
  })();
  return (
    <>
      {vista}
      <Escenarios ruta={r} />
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
