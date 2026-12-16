// «Pregúntale a la clase» · MUESTRA. Sale SOLO cuando no hay API detrás (el OS corriendo solo
// con Vite o en un servidor estático) y la pantalla lo dice. Los títulos y las ligas son los del
// catálogo; los minutos y los fragmentos NO son de la clase: son de relleno, para ver el diseño.
import type { EstadoPregunta, Respuesta } from '../lib/pregunta';

export const ESTADO_MUESTRA: EstadoPregunta = { tope: 20, usos: 2, quedan: 18, encendida: true };

const FRAG = 'Fragmento de muestra: aquí sale, palabra por palabra, lo que se dice en la clase en ese minuto.';

export const RESPUESTA_MUESTRA: Respuesta = {
  cobertura: 'alta',
  mejor: {
    leccion_id: 'prompting-04',
    titulo: 'Role prompting',
    url: 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=225967920d104de8a81a77bc2d8d671b',
    inicio_s: 95,
    fragmento: FRAG,
  },
  otras: [
    { leccion_id: 'prompting-05', titulo: 'Shot prompting', url: 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=3d01892105f943bb83e2001c1c147029', inicio_s: 40 },
  ],
  ruta: [
    {
      leccion_id: 'prompting-03', familia: 'Academia de Fundamentos', curso: 'Prompting', orden: 3, titulo: 'Estructuras de prompting',
      url: 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=1eceb87616cd4f2085dc76c56ce866b4',
      tramos: [{ inicio_s: 300, fin_s: 372, fragmento: FRAG }],
    },
    {
      leccion_id: 'prompting-04', familia: 'Academia de Fundamentos', curso: 'Prompting', orden: 4, titulo: 'Role prompting',
      url: 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=225967920d104de8a81a77bc2d8d671b',
      tramos: [{ inicio_s: 95, fin_s: 160, fragmento: FRAG }, { inicio_s: 410, fin_s: 455, fragmento: FRAG }],
    },
    {
      leccion_id: 'prompting-05', familia: 'Academia de Fundamentos', curso: 'Prompting', orden: 5, titulo: 'Shot prompting',
      url: 'https://www.skool.com/irremplazables/classroom/00fb9fa3?md=3d01892105f943bb83e2001c1c147029',
      tramos: [{ inicio_s: 40, fin_s: 40, fragmento: FRAG }],
    },
  ],
  antes: null,
  tope: 20,
  usos: 3,
  quedan: 17,
};
