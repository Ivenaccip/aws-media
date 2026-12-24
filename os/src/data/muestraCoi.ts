// COI de muestra: sale SOLO cuando no hay API detrás (el OS con Vite solo o un servidor estático), como en
// «Pregúntale». Un error del API nunca se tapa con esto.
import type { EstadoUso, RespuestaCoi } from '../lib/coi';

export const ESTADO_MUESTRA: EstadoUso = { tope: 5, usos: 0, quedan: 5, renueva_en_s: 8 * 3600, se_renueva: '', en_curso: false, gratis: true };

export const COI_MUESTRA: RespuestaCoi = {
  coi: {
    contexto: 'Tengo una tienda en línea de café de especialidad y vendo bolsas de 250 g a personas de 25 a 40 años que trabajan desde casa.',
    objetivo: 'Escribir un guion de 30 segundos para presentar el café nuevo de la temporada en Instagram.',
    instrucciones: '- Empieza con un gancho de 3 segundos sobre la primera taza del día.\n- Nombra tres notas de sabor en palabras sencillas.\n- Cierra con una invitación a comprar desde el enlace del perfil.\n- Frases cortas, tono cercano, sin tecnicismos.',
    completo: '',
    estructura_ok: true,
  },
  idioma: 'es',
  tope: 5,
  usos: 1,
  quedan: 4,
  renueva_en_s: 8 * 3600,
  se_renueva: '',
};
