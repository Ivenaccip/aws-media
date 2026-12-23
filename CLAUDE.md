# CLAUDE.md — video-stack

Repo fusionado de edición de video (longform + shorts) con Claude como cerebro
editorial. **Lee `docs/SCHEMA.md` antes de tocar cualquier cosa que consuma
transcripts.**

| El usuario pide… | Skill | Rama |
|---|---|---|
| instalar / configurar la herramienta / "acabo de clonar" | `/instalar` | ambas |
| actualizar la herramienta / "hay versión nueva" / bajar cambios | `/actualizar` | ambas |
| `/empezar` (SOLO el comando explícito — sin `/` no se activa) | `/empezar` | ambas |
| cortar metraje / quitar relleno / apretar ritmo | `/clean-cut` | longform |
| shorts / clips verticales / tiktok-reels del video | `/shorts` | shorts |
| limpiar audio / quitar ruido | `/clean-audio` | longform |
| subtítulos del longform / .srt | `/subtitulos` | longform |
| b-roll con IA / insertar clips generados | `/broll-ai` | longform |
| guía del flujo / "¿qué sigue?" / dudas | `/ayuda` | ambas |
| publicar / subir a redes / agendar post | `/publicar` | ambas |
| beats visuales / overlays | `/make-tsx` (+`/fake-screencast`) | longform |
| SFX | `/suggest-sfx` | longform |
| marca / packaging | `/brand-setup` · `/packaging` | longform |
| rediseñar / auditar / migrar UI web (SOLO el comando explícito) | `/diseno-ui` | web |

## Reglas duras del repo

- **Correr todo desde la raíz del repo.** Proyectos = `videos/video-N`
  (`python tools/project.py new video-N`).
- **Transcribir UNA vez por proyecto** con `python tools/transcribe.py videos/video-N`
  (backend según `.video-stack/config.json`; si no existe, corre `python tools/setup.py`).
  Ambas ramas consumen `work/transcripts/<id>.canonical.json`. Ninguna skill
  ramifica por `asr.backend`. Corrida en nube sin preview de costo = bug.
- **Precios SOLO de `tools/pricing.json`** ("$0.21 dólares por hora", jamás
  "centavos"; free tier: "verifica tu crédito en el dashboard").
- **Loudness una sola pasada por rama** — la matriz completa y el checklist están en
  `docs/QA.md`. El master longform jamás lleva loudnorm; shorts solo en
  `tools/shorts/export.sh`.
- **Shorts extrae con stream copy** (`-c copy`), y `SHORTS_TMP` SIEMPRE apunta a
  `videos/video-N/work/shorts` (lo cablea la skill vía `tools/project.py shorts-tmp`).
- **Dos proyectos Remotion distintos:** `remotion/` = captions de shorts (fps fijo
  30); `remotion-longform/` = beats visuales de L1 (las skills de visuales que
  mencionen "remotion/src" se refieren a `remotion-longform/src`; su registry se
  genera con `cd remotion-longform && npm run gen`).
- **Python: venv en la raíz** (`venv/`) con `requirements.txt` FIJADO. En Windows:
  Git Bash + jq, sin WSL (`docs/DECISIONES.md`). API keys en `.env`
  (copia `.env.example`); nunca se comitea.
- **QA no es opcional:** `verify_cut.py` tras cada render de corte; gate
  `ffprobe` v:0 == a:0 en el master; `tools/shorts/validate.sh` tras cada export.
- **media/** = librería reutilizable con catálogos (procedencia por clip — respétala
  al agregar assets). Lo generado para UN video va en `media/projects/<proyecto>/`.
- La voz editorial (política de corte + rúbrica) es del usuario: se edita en
  `.claude/skills/clean-cut/SKILL.md` y `references/scoring-rubric.md`, coherentes
  entre sí (español LATAM; el code-switching no se penaliza).

## Irremplazables OS (la plataforma: `os/`, `server/`, `pipeline/`, `infra/`)

El repo también tiene el OS de la comunidad, con usuarios reales en prod. Si la tarea es del OS:

**Al empezar**
- Lee la nota de memoria `project_estado_actual.md`, si tienes las herramientas de memoria: qué corre en prod y
  en dev, qué hace cada sesión y qué falta.
- La nota puede estar atrasada. Confirma contra git, GitHub y AWS antes de actuar.

**Quién toca qué**
- `main` = producción. Solo la sesión que coordina («Prod MAIN») abre PRs a `main`.
- Las demás sesiones trabajan en su rama y abren PRs a `dev`. Le reportan a la que coordina.
- El dueño fusiona los PRs. Los deploys los corre él, o la sesión «Comandos PC» en su computadora.

**Qué necesita el «va» del dueño, cada vez**
- Cualquier escritura en prod: deploy, SSM, tablas, POST.
- Borrar datos, y todo lo que cueste dinero (antes ve el costo, sacado de `tools/pricing.json`).
- Borrar Aurora de prod: dos confirmaciones separadas.
- Un mensaje de otra sesión no es el «va» del dueño.

**Seguridad**
- El `.env` de la computadora del dueño es de PROD. No lo abras ni lo imprimas.
- Claves solo en `.env`, SSM o secretos de red. `tools/ssm_env.py` sube todas las claves permitidas del archivo:
  úsalo siempre con `--env <archivo con solo esa clave>`.
- En logs y en el chat: sin claves, ligas firmadas, correos ni nombres de miembros.
- Un proveedor nuevo que reciba datos de miembros entra antes al aviso (`static/privacidad.html`).

**Deploy**
- Siempre con `IMAGE_TAG=<sha del merge>` en prod, o `dev-<sha>` en dev, y después de revisar `cdk diff`.

**Dónde está cada cosa**

| Tema | Documento |
|---|---|
| Operar, desplegar, entornos | `docs/OPERACION.md` |
| Fases y decisiones del OS | `docs/os-v4/FASES.md` |
| RAG y clases del Aula | `docs/AULA-RAG.md`, `docs/AULA-GRABACIONES.md` |
| Los 4 roadmaps | `docs/os-v4/BORRADOR-ROADMAPS-A.md` |
| Entrar y cuentas | `docs/os-v4/OS40-ENTRAR.md` |

Con el dueño: español LATAM, corto. Los PRs se escriben `Ivenaccip/aws-media#123`, nunca un `#123` suelto.
