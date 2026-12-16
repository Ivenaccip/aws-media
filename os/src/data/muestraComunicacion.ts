// Datos de MUESTRA de Comunicación (E4): la misma forma que /api/admin/panel/comunicacion/*
// (lib/admin/comunicacion.ts). Salen solo cuando no hay API detrás. Los textos son inventados.
import type {
  Automatizacion,
  Cuadro,
  DetalleAutomatizacion,
  DetalleSecuencia,
  ListaAutomatizaciones,
  ListaSecuencias,
  Paso,
  Secuencia,
} from '../lib/admin/comunicacion';

const paso = (p: Partial<Paso> & Pick<Paso, 'tipo' | 'nombre'>): Paso => ({ espera: null, texto: null, asunto: null, prendido: true, ramas: [], ...p });

const SECUENCIAS: Secuencia[] = [
  {
    id: 'a1b2c3d4-0000-4000-8000-000000000001',
    nombre: 'Bienvenida en tres mensajes',
    descripcion: 'Saluda, invita a la sesión de primeros pasos y empuja el primer post.',
    prendida: true,
    entrada: 'Un miembro entra.',
    condiciones: [],
    salida: ['Sale si contesta.'],
    limite_diario: 50,
    pasos_total: 4,
    en_curso: 6,
    actualizada: '2026-12-01T18:00:00+00:00',
  },
  {
    id: 'a1b2c3d4-0000-4000-8000-000000000002',
    nombre: 'Primeros pasos con COI',
    descripcion: null,
    prendida: false,
    entrada: 'Cuando recibe la etiqueta «Primeros Pasos».',
    condiciones: ['Solo si entró hace 7 días.'],
    salida: [],
    limite_diario: 30,
    pasos_total: 2,
    en_curso: 0,
    actualizada: '2026-11-20T15:30:00+00:00',
  },
];

const DETALLES_SEC: Record<string, DetalleSecuencia> = {
  [SECUENCIAS[0]!.id]: {
    ...SECUENCIAS[0]!,
    pasos: [
      paso({
        tipo: 'mensaje',
        nombre: 'Mensaje directo',
        texto: 'Hola {{member.first_name}}, qué gusto que estés en {{community.name}}.\n\nEl lunes hay sesión de primeros pasos: apártala en el calendario.',
      }),
      paso({ tipo: 'espera', nombre: 'Espera', texto: '2 días' }),
      paso({
        tipo: 'condicion',
        nombre: 'Revisa una condición',
        espera: '1 día',
        texto: '¿Publicó algo desde que empezó?',
        ramas: [
          { nombre: 'Si se cumple', pasos: [paso({ tipo: 'etiqueta', nombre: 'Le pone una etiqueta', texto: 'Activo' })] },
          {
            nombre: 'Si no se cumple',
            pasos: [
              paso({
                tipo: 'mensaje',
                nombre: 'Mensaje directo',
                texto: '{{member.first_name}}, ¿ya viste el post de presentaciones? Cuéntanos a qué te dedicas.',
              }),
            ],
          },
        ],
      }),
    ],
    inscritos: { en_curso: 6, pausados: 0, terminaron: 41, salieron: 3, cancelados: 0 },
  },
  [SECUENCIAS[1]!.id]: {
    ...SECUENCIAS[1]!,
    pasos: [
      paso({ tipo: 'espera', nombre: 'Espera', texto: '2 días' }),
      paso({
        tipo: 'mensaje',
        nombre: 'Mensaje directo',
        prendido: false,
        texto: 'Hola {{member.first_name}}, prueba COI: te arma prompts profesionales en un minuto.',
      }),
    ],
    inscritos: { en_curso: 0, pausados: 0, terminaron: 12, salieron: 0, cancelados: 0 },
  },
};

const auto = (id: string, nombre: string, disparador: string, prendida: boolean, ultima: string | null, descripcion: string | null = null): Automatizacion => ({
  id,
  nombre,
  descripcion,
  prendida,
  disparador,
  acciones_total: 2,
  limite_diario: 20,
  ultima_corrida: ultima,
});

const AUTOS = {
  rescate: auto(
    'b1b2c3d4-0000-4000-8000-000000000001',
    'Rescate por inactividad',
    'member_inactive',
    true,
    '2026-12-09T22:35:08+00:00',
    'Si alguien lleva dos semanas sin entrar, le escribe sin regaño.',
  ),
  tarjeta: auto('b1b2c3d4-0000-4000-8000-000000000002', 'Aviso de tarjeta rechazada', 'member_card_declined', true, '2026-12-06T02:02:47+00:00'),
  primer: auto('b1b2c3d4-0000-4000-8000-000000000003', 'Festejo del primer post', 'member_first_post', true, '2026-12-10T00:15:23+00:00'),
  regreso: auto('b1b2c3d4-0000-4000-8000-000000000004', 'Bienvenida de regreso', 'member_reactivated', false, null),
};

const LISTA_AUTOS: ListaAutomatizaciones = {
  disparadores: [
    { tipo: 'member_joined', nombre: 'Un miembro entra', automatizaciones: [] },
    { tipo: 'member_activated', nombre: 'Se activa', automatizaciones: [] },
    { tipo: 'member_inactive', nombre: 'Se vuelve inactivo', automatizaciones: [AUTOS.rescate] },
    { tipo: 'member_reactivated', nombre: 'Regresa', automatizaciones: [AUTOS.regreso] },
    { tipo: 'member_cancelling', nombre: 'Va a cancelar', automatizaciones: [] },
    { tipo: 'member_card_declined', nombre: 'Le rechazan la tarjeta', automatizaciones: [AUTOS.tarjeta] },
    { tipo: 'member_first_post', nombre: 'Publica su primer post', automatizaciones: [AUTOS.primer] },
    { tipo: 'first_post_ignored', nombre: 'Nadie contestó su primer post', automatizaciones: [] },
  ],
};

const corridas = (total: number, fallaron = 0) => ({ total, bien: total - fallaron, fallaron, pendientes: 0 });

const DETALLES_AUTO: Record<string, DetalleAutomatizacion> = {
  [AUTOS.rescate.id]: {
    ...AUTOS.rescate,
    cuando: 'Se vuelve inactivo (14 días sin actividad).',
    pausa_por_miembro: '30 días',
    corridas: corridas(17),
    pasos: [
      paso({
        tipo: 'mensaje',
        nombre: 'Mensaje directo',
        texto: '¡Hola, {{member.first_name}}! Hace un rato que no te vemos. Sin presión: aquí te esperamos.',
      }),
      paso({
        tipo: 'correo',
        nombre: 'Correo',
        asunto: 'No te hemos visto en un rato',
        texto: 'Hola, {{member.first_name}}\nEsta semana hubo sesiones muy buenas.\n[imagen]',
      }),
    ],
  },
  [AUTOS.tarjeta.id]: {
    ...AUTOS.tarjeta,
    cuando: 'Le rechazan la tarjeta.',
    pausa_por_miembro: '7 días',
    corridas: corridas(5, 1),
    pasos: [
      paso({
        tipo: 'mensaje',
        nombre: 'Mensaje directo',
        texto: '{{member.first_name}}, tu pago no pasó. Actualiza tu tarjeta en Skool para no perder el acceso.',
      }),
    ],
  },
  [AUTOS.primer.id]: {
    ...AUTOS.primer,
    cuando: 'Publica su primer post.',
    pausa_por_miembro: null,
    corridas: corridas(48),
    pasos: [
      paso({ tipo: 'otro', nombre: 'Le da like a su post' }),
      paso({ tipo: 'mensaje', nombre: 'Mensaje directo', texto: '¡Felicidades por tu primer post, {{member.first_name}}!' }),
    ],
  },
  [AUTOS.regreso.id]: {
    ...AUTOS.regreso,
    cuando: 'Regresa.',
    pausa_por_miembro: '30 días',
    corridas: corridas(0),
    pasos: [paso({ tipo: 'mensaje', nombre: 'Mensaje directo', texto: '¡Qué gusto verte de nuevo, {{member.first_name}}!' })],
  },
};

export const muestraComunicacion = {
  lista: (c: Cuadro): ListaSecuencias | ListaAutomatizaciones => (c === 'mensajes' ? { secuencias: SECUENCIAS } : LISTA_AUTOS),
  secuencia: (id: string): DetalleSecuencia => DETALLES_SEC[id] ?? DETALLES_SEC[SECUENCIAS[0]!.id]!,
  automatizacion: (id: string): DetalleAutomatizacion => DETALLES_AUTO[id] ?? DETALLES_AUTO[AUTOS.rescate.id]!,
};
