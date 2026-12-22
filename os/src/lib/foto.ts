// La foto de un miembro llega dentro de la respuesta del buscador (server/os_entrar_api.py), como
// JPEG en base64. Solo se acepta eso: ni ligas de fuera ni otro formato (un SVG puede traer código).
const JPEG = /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/;

/** La foto lista para `<img src>`, o null para que se vean sus iniciales. */
export function fotoValida(foto: unknown): string | null {
  return typeof foto === 'string' && JPEG.test(foto) ? foto : null;
}
