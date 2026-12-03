# Ilustraciones de la llama

Los archivos de esta carpeta se cargan solos: `src/components/Llama.tsx` busca
`llama-<pose>` (.webp, .png o .svg). Si falta alguno, se dibuja el marcador.
Para reemplazar una ilustración, guarda la nueva con el mismo nombre.

Origen: carpeta de Drive del dueño (3 dic 2026). Recortadas al borde, limpias de
velo y exportadas a WebP de 960 px de alto (≈130 KB cada una; los PNG
originales pesaban ≈1.7 MB).

## Cuerpo (ilustración completa)

| Archivo | Qué hace la llama | Dónde sale |
|---|---|---|
| `llama-saluda.webp` | Brazos abiertos, ojos cerrados de gusto | Bienvenida |
| `llama-senala.webp` | Libro en una mano y puntero en la otra | Recorrido (solo la cara) |
| `llama-arma.webp` | Señala una tabla con palomitas | Rompecabezas mientras arma (solo la cara) |
| `llama-celebra.webp` | Puños arriba con confeti | Ventana del regalo · mapa listo · temporada terminada |
| `llama-explica.webp` | Dedo arriba junto a un foco | Mi perfil sin roadmap |
| `llama-agenda.webp` | Calendario con un día marcado, pulgar arriba | Mi roadmap sin roadmap |
| `llama-busca.webp` | Lupa | Herramientas sin resultados |
| `llama-trabaja.webp` | Laptop y seña de «todo bien» | Miembros (muy pronto) |
| `llama-animo.webp` | Puño arriba, decidida | Mi perfil cuando se enfría (12 días sin avanzar) |
| `llama-ups.webp` | Se rasca la cabeza, apenada | Cuando la IA no contesta (solo la cara) |

## Caras (círculos chicos)

Cabeza y hombros en un cuadrado de 320 px. Si una pose no tiene su cara, se usa
`llama-cara.webp`.

| Archivo | De qué ilustración sale |
|---|---|
| `llama-cara.webp` | La llama de cuerpo completo (sonrisa, dedo arriba) |
| `llama-cara-senala.webp` | `senala` |
| `llama-cara-arma.webp` | `arma` |
| `llama-cara-celebra.webp` | `celebra` |
| `llama-cara-ups.webp` | `ups` |

## Ilustraciones de la carpeta que todavía no se usan

Sirven para pantallas que aún no existen:

- Llama con audífonos, laptop y globo de pregunta → ayuda o soporte.
- Llama con señal de advertencia → avisos importantes (pagos, cambios).
- Llama asustada con laptop y alerta → errores graves (no carga, sin conexión).
- Llama con foco en la mano → otra versión de «idea».
- Llama de cuerpo completo (fondo blanco y transparente) → pantallas de entrada o
  404.
- Hoja de expresiones y vista de 4 lados → referencia de estilo, no se usan en
  pantalla.

## Si agregas una nueva

PNG o WebP con **fondo transparente**, la llama sola (sin texto ni marco), con el
mismo estilo y grosor de línea. Para agregar una pose nueva, añade su nombre al
tipo `Pose` en `Llama.tsx`.
