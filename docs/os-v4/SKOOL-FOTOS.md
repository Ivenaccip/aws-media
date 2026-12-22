# Fotos de Skool en «Encuentra tu lugar»

Estado: **escrito y probado con datos inventados (22 dic 2026). Falta desplegarlo en dev y probarlo con
Skool de verdad.** En prod está apagado (`skool_fotos=False` en `infra/entornos.py`).

Lo pidió el dueño: leer la lista de miembros con una cuenta secundaria que administra la comunidad,
quitar repetidos, copiar cada foto a nuestro S3, unirla por el id de Skool y hacer lo mismo con cada
persona que entra. La foto sale en la pantalla donde la persona busca su nombre.

## Cómo funciona

| Paso | Qué hace | Dónde |
|---|---|---|
| 1. Leer | Lee `/irremplazables/-/members?p=N` (30 por página, pausa de 1.5 s) | `pipeline/skool_lista.py` |
| 2. Quitar repetidos | Por el id de Skool. Si Skool repite la página 1, se detiene y lo marca incompleto | `pipeline/skool_lista.py` |
| 3. Unir | Decide de qué miembro es cada persona | `pipeline/skool_fotos.py` `enlazar` |
| 4. Copiar | Foto cuadrada de 192 px, sin metadatos, a `miembros/<al azar>.jpg` | `pipeline/skool_fotos.py` `aplicar` |
| 5. Enseñar | `buscar` la manda dentro de su respuesta (`foto`) | `server/os_entrar_api.py` |

**Quién entra nuevo:** StickyHive avisa a `POST /api/skool/eventos` (`member_joined`), igual que hoy.
Si el alta es nueva, el API encola y `worker/skool_fotos.py` lee las primeras dos páginas de la lista y
trae esa foto. Si la persona todavía no sale, o hay duda, lo intenta otras dos veces, cada 15 minutos. No hay otra
URL de webhook porque StickyHive solo tiene una para toda la cuenta.

## Cómo se une cada persona

El CSV de Skool no trae ids, y StickyHive no documenta si su `{{member.id}}` es el de Skool. Por eso el
id bueno se guarda aparte, en `skool_uid`. La primera vez se une en este orden:

1. `skool_uid`, si ya se había unido (desde la segunda vez, siempre es este).
2. `skool_id`, si resulta que sí es el de Skool.
3. El correo, si Skool lo manda (casi nunca).
4. El nombre completo **y** el día en que entró, si nadie más coincide.

**El nombre solo nunca alcanza.** En un alta la hora tiene que coincidir con 2 horas de margen; en la
carga completa, con 26, porque el CSV no dice su zona horaria. Quien no queda claro se cuenta como dudoso y sigue con sus iniciales.
Se une a mano:

```bash
python tools/skool_fotos.py importar ~/Downloads/skool-miembros.json --ver-dudosas
```

```bash
python tools/skool_fotos.py unir correo@ejemplo.com ID_DE_SKOOL
```

**Si dos personas quedaron cruzadas:** `soltar` el correo de una, `unir` la otra a su id y luego `unir`
la primera al suyo. `soltar` y `unir` también borran la foto equivocada.

## Encenderlo en dev (lo hace el dueño)

1. Construir la imagen de este commit y desplegar `aws-media-jobs-dev` y `aws-media-api-dev`, con
   `IMAGE_TAG` fijado, como siempre.
2. Subir la sesión de la cuenta secundaria. Se pega a ciegas y va directo a Parameter Store
   (`/media-ivenaccip-dev/skool/auth_token`):

   ```bash
   python tools/skool_fotos.py sesion
   ```

3. Ver si Skool deja leer desde AWS. No guarda fotos:

   ```bash
   python tools/skool_fotos.py probar
   ```

4. Si salió bien, la carga completa (5 a 10 minutos):

   ```bash
   python tools/skool_fotos.py sincronizar
   ```

5. **Si `probar` dice que Skool no deja leer:** con la cuenta secundaria en Chrome, abre la lista de
   miembros, pega `tools/skool_lector.js` en la consola e importa el archivo que baja. Primero ensaya;
   con `--confirmar` escribe:

   ```bash
   python tools/skool_fotos.py importar ~/Downloads/skool-miembros.json --confirmar
   ```

   En ese caso las altas nuevas tampoco traen foto solas: hay que repetir este paso de vez en cuando.

`python tools/skool_fotos.py estado` dice cómo quedó la última corrida.

## Cuando Skool dice que no

| Mensaje | Qué pasó | Qué hacer |
|---|---|---|
| `sesion_vencida` | La cookie venció o se cerró la sesión | Entrar otra vez y correr `sesion` |
| `bloqueado` | Skool no acepta a nuestro servidor (403, 429 o un reto) | El paso 5 |
| `sin_acceso` | La cuenta no ve la lista | Revisar que administre la comunidad |
| `formato` | Skool cambió su página | Ajustar `pipeline/skool_lista.py` |

Con cualquiera de estos, el servicio queda **en pausa**: las altas no vuelven a tocar Skool hasta que
`probar` o `sincronizar` salgan bien (que falle la red no la quita). El servicio no se disfraza de navegador, no cambia de IP y no
resuelve retos.

## Riesgos que el dueño ya conoce

- Las [reglas de Skool](https://help.skool.com/article/179-platform-policy) piden una sola cuenta por
  persona y no extraer datos ni automatizar solicitudes. Pueden suspender la cuenta.
- La cookie `auth_token` abre la cuenta entera. Solo la lee este worker; no pasa por el chat, git ni los
  logs. Si se filtra: cerrar todas las sesiones de esa cuenta en Skool y cambiar su contraseña.

## Antes de prenderlo en prod

El buscador es **público**: quien escriba 3 letras ve hasta 5 caras (60 búsquedas al día por IP). Por eso
prod espera a dos cosas:

1. Que el aviso de privacidad mencione la foto. Propuesta, para que la apruebe el dueño (no se editó
   `static/privacidad.html`):

   > **Foto de perfil.** Copiamos tu foto de perfil de Skool para que te reconozcas al buscar tu nombre
   > en la entrada. La ve quien busque un nombre parecido al tuyo. Si no quieres que aparezca,
   > escríbenos y la borramos.

2. Anunciarlo en la comunidad.

Después: `skool_fotos=True` en `PROD`, ajustar `test_las_fotos_de_skool_estan_apagadas_en_prod`, deploy, y
los pasos de arriba con `--entorno prod` (con su propia sesión).

**Si alguien pide que se quite su foto** (borra todas las versiones del archivo y no se vuelve a traer).
Sirve aunque el servicio esté apagado. Si había una sincronización o importación en marcha, repítelo
cuando termine:

```bash
python tools/skool_fotos.py quitar correo@ejemplo.com
```

## Límites

- La foto se actualiza cuando corre `sincronizar` o `importar`; no hay horario. Si alguien la quitó en
  Skool, deja de salir en esa corrida, y el archivo se queda en S3 (privado) hasta que se corre `quitar`.
- Dos personas con el mismo nombre completo que entraron el mismo día (en un alta, con menos de 2 horas),
  una con fila y la otra solo en la lista de Skool, todavía se pueden confundir. Se arregla con `soltar`
  y `unir`.
- Quien se va de Skool deja de salir en el buscador, pero su foto sigue en S3 hasta que se corre `quitar`.
- Sin datos reales todavía: falta saber si Skool deja leer desde AWS, si entrega la página 2 en adelante
  y cuántas personas se unen solas.
