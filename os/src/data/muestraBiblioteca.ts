// La Biblioteca de muestra: sale SOLO cuando no hay API detrás (el OS con Vite solo o un servidor estático),
// como en «Pregúntale». Un error del API nunca se tapa con esto. Los prompts de verdad viven en
// server/biblioteca_casa.json.
import type { Datos } from '../lib/biblioteca';

export const BIBLIOTECA_MUESTRA: Datos = {
  categorias: [
    { clave: 'aprender', nombre: 'Aprender' },
    { clave: 'web', nombre: 'Sitios web' },
    { clave: 'seguridad', nombre: 'Seguridad' },
    { clave: 'imagen', nombre: 'Imagen' },
    { clave: 'video', nombre: 'Video' },
    { clave: 'guion', nombre: 'Guion y texto' },
    { clave: 'investigacion', nombre: 'Investigación' },
  ],
  casa: [
    {
      id: 'casa-muestra-feynman', titulo: 'Feynman: entiende cualquier cosa paso a paso',
      para_que: 'Te explica un flujo, un código, un documento o un tema en orden, y luego te pide explicarlo con tus palabras',
      prompt: '# Feynman: entiende cualquier cosa paso a paso\n\n(Muestra) Eres un tutor paciente que me explica un material paso a paso y en su orden natural, hasta que lo entienda.\n\nSi te gustó este prompt, puedes guardarlo como skill escribiendo: Conviértelo a /feynman',
      categoria: 'aprender', etiquetas: ['aprender', 'n8n', 'explicar'], lleva_a: null, skill: '/feynman',
    },
    {
      id: 'casa-muestra-guion', titulo: 'Guion de 30 segundos para un producto',
      para_que: 'Videos cortos de venta: lo que se dice y lo que se ve',
      prompt: 'Escribe un guion de 30 segundos para presentar [PRODUCTO] a [PÚBLICO]. Estructura: un gancho de 3 segundos con un problema real, la solución en una frase, tres beneficios concretos y un cierre con una invitación clara. Frases cortas, tono cercano, sin tecnicismos.',
      categoria: 'guion', etiquetas: ['ventas', 'guion', 'redes'], lleva_a: null, skill: null,
    },
    {
      id: 'casa-muestra-retrato', titulo: 'Retrato de estudio con luz suave',
      para_que: 'Fotos de perfil o de equipo con aspecto profesional',
      prompt: 'Retrato de estudio de [PERSONA] sonriendo con naturalidad y mirando a la cámara. Luz suave de ventana desde la izquierda, fondo [COLOR] cálido liso, lente de 85 mm. Formato vertical 4:5.',
      categoria: 'imagen', etiquetas: ['retrato', 'perfil', 'equipo'], lleva_a: 'imagen', skill: null,
    },
  ],
  mios: [],
  fijados: [],
};
