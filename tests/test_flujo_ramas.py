"""Dos ramas: «dev» integra, «main» es lo que corre en AWS.

La regla que este archivo defiende es una sola, y es la que separa lo que se
prueba de lo que ven los testers: hay UN entorno AWS, y la Lambda de producción
consume la etiqueta «latest» del repositorio de ECR. El CI empuja esa etiqueta.
Si el push dejara de colgar de main, un merge a dev — o un PR de cualquiera —
pondría código sin liberar a un «cdk deploy» de distancia de producción.
"""
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
WF_PATH = RAIZ / ".github" / "workflows" / "docker.yml"
DOC_PATH = RAIZ / "docs" / "OPERACION.md"

# Estos tests miran el REPO, no la imagen. La suite corre también dentro del
# contenedor, y .dockerignore excluye .github/ a propósito — el CI no tiene nada
# que hacer en la imagen de producción. Ahí se saltan; donde de verdad importa
# que corran es en el runner, y el propio workflow los corre en su primer paso
# («Reglas del repo»), antes del build, para fallar en segundos y no en minutos.
pytestmark = pytest.mark.skipif(
    not WF_PATH.exists(),
    reason="sin .github/ (dentro del contenedor) — corren en el runner")

WF = WF_PATH.read_text(encoding="utf-8") if WF_PATH.exists() else ""
DOC = DOC_PATH.read_text(encoding="utf-8") if DOC_PATH.exists() else ""

GUARDA = "if: github.ref == 'refs/heads/main'"


def _paso(nombre: str) -> str:
    """El bloque YAML de un paso, hasta el siguiente «- name:»."""
    i = WF.index(f"- name: {nombre}")
    j = WF.find("- name:", i + 10)
    return WF[i:j if j != -1 else len(WF)]


# ---------------------------------------------------------------------------
# la frontera con producción

@pytest.mark.parametrize("paso", [
    "Push a ECR (latest + sha)",
    "Credenciales AWS (OIDC)",
])
def test_solo_main_toca_produccion(paso):
    """dev construye y prueba; publicar es privilegio de main."""
    assert GUARDA in _paso(paso), (
        f"«{paso}» perdió la guarda de main: dev empujaría a la etiqueta que "
        "consume la Lambda de producción")


def test_ninguna_otra_rama_se_cuela_en_la_guarda():
    """Un «|| github.ref == refs/heads/dev» añadido sin pensar rompería todo."""
    assert "refs/heads/" in WF
    ramas = {l.split("refs/heads/")[1].split("'")[0]
             for l in WF.splitlines() if "refs/heads/" in l}
    assert ramas == {"main", "dev"}, f"el CI condiciona pasos a ramas de más: {ramas}"
    assert "||" not in "".join(l for l in WF.splitlines() if "refs/heads/" in l), \
        "una guarda que junta ramas: main y dev publican por pasos separados"


# ---------------------------------------------------------------------------
# el entorno dev publica su propia etiqueta, y solo esa

GUARDA_DEV = "if: github.ref == 'refs/heads/dev'"


def _pasos_de_dev() -> list[str]:
    return [b for b in ("- name:" + x for x in WF.split("- name:")[1:]) if GUARDA_DEV in b]


def test_dev_publica_solo_dev_sha():
    """Ni «latest» ni el sha pelón: son los nombres que consume producción."""
    push = _paso("Push a ECR solo dev-<sha>")
    assert GUARDA_DEV in push
    tags = [l.rsplit("$ECR/aws-media:", 1)[1] for l in push.splitlines() if "$ECR/aws-media:" in l]
    assert tags and all(t.startswith("dev-") for t in tags), tags
    assert "--all-tags" not in push, "--all-tags subiría cualquier otra etiqueta local"
    assert len(_pasos_de_dev()) == 2
    for paso in _pasos_de_dev():
        assert ":latest" not in paso, "dev tocó la etiqueta de producción"


def test_dev_publica_despues_de_validar():
    """La imagen de dev es la misma que pasó la suite y el smoke: va al final."""
    assert WF.index("Push a ECR solo dev-<sha>") > WF.index("Suite de tests dentro del contenedor")
    assert WF.index("Credenciales AWS para dev (OIDC)") > WF.index("Smoke del server")


# ---------------------------------------------------------------------------
# una imagen que Lambda acepte

def test_el_build_no_le_cuelga_atestaciones_a_la_imagen():
    """Con ubuntu-26.04 BuildKit le agrega a la imagen una atestación de origen y
    a ECR llega un índice (manifest list) en vez de un manifiesto. Lambda lo
    rechaza a medio deploy: «The image manifest, config or layer media type ...
    is not supported» (aws-media-jobs-dev, 8 dic 2026, con rollback)."""
    build = _paso("Build de la imagen")
    assert "--provenance=false" in build, "sin esto, BuildKit arma un índice"
    assert "--sbom=false" in build, "un SBOM también se cuelga como atestación"


@pytest.mark.parametrize("paso", ["Push a ECR (latest + sha)", "Push a ECR solo dev-<sha>"])
def test_el_push_comprueba_que_ecr_no_recibio_un_indice(paso):
    """Si otra actualización del runner vuelve a armar un índice, que se caiga
    la CI, y no el deploy de alguien después."""
    push = _paso(paso)
    assert "imagetools inspect --raw" in push
    assert push.index("imagetools inspect") > push.index("docker push")
    for tipo in ("manifest.list", "image.index"):
        assert tipo in push, f"la comprobación no reconoce un {tipo}"
    assert "exit 1" in push


# ---------------------------------------------------------------------------
# pero dev y los PRs sí se validan

def test_dev_y_los_prs_corren_la_suite():
    """De nada sirve integrar en dev si nadie la prueba."""
    assert "branches: [main, dev]" in WF, "dev no dispara el CI"
    assert "\n  pull_request:\n" in WF, "los PRs no disparan el CI"


@pytest.mark.parametrize("paso", [
    "Build de la imagen",
    "Suite de tests dentro del contenedor",
    "Smoke del server (sin .env, MEDIA_ROOT vacío)",
])
def test_la_validacion_corre_en_todas_las_ramas(paso):
    assert GUARDA not in _paso(paso), (
        f"«{paso}» quedó condicionado a main: dev dejaría de validarse")


# ---------------------------------------------------------------------------
# y está escrito donde el dueño lo busca

def test_el_runbook_explica_las_dos_ramas():
    assert "## Ramas" in DOC
    for pieza in ("`main`", "`dev`", "cdk deploy"):
        assert pieza in DOC.split("## Ramas")[1].split("## Deploy")[0], \
            f"la sección Ramas no menciona {pieza}"


def test_el_runbook_avisa_de_que_el_entorno_es_uno_solo():
    """El malentendido caro sería creer que dev es un lugar seguro en la nube."""
    seccion = DOC.split("## Ramas")[1].split("## Deploy")[0]
    assert "UN entorno AWS" in seccion


def test_las_reglas_del_repo_corren_fuera_del_contenedor():
    """Si este paso desaparece, los tests de arriba se saltan en TODAS partes:
    dentro del contenedor por falta de .github/, y en ningún otro lado porque
    nadie los corre. El skip dejaría de ser inofensivo y pasaría a ser un hueco."""
    paso = _paso("Reglas del repo")
    assert "test_flujo_ramas.py" in paso
    assert "--noconftest" in paso, (
        "sin --noconftest el runner tendría que instalar todas las deps del "
        "proyecto: tests/conftest.py importa pipeline.config")
    assert GUARDA not in paso, "las reglas del repo también valen en dev y en los PRs"


# ---------------------------------------------------------------------------
# una entrega = una imagen

def _concurrency() -> str:
    i = WF.index("\nconcurrency:")
    j = WF.index("\njobs:", i)
    return WF[i:j]


def test_los_push_a_dev_de_un_lote_dejan_una_sola_imagen():
    """El dueño fusiona juntos los PRs de una entrega. Sin este grupo cada fusión
    publica su propia imagen de ~1.7 GB en el repo de ECR que comparte con
    prod, y la imagen de prod caduca cuando hay 30 más nuevas."""
    bloque = _concurrency()
    assert "cancel-in-progress: true" in bloque
    grupo = bloque.split("group:", 1)[1].splitlines()[0]
    assert "github.event_name == 'push'" in grupo
    assert "github.ref_name == 'dev'" in grupo


def test_main_y_los_prs_nunca_se_cancelan():
    """Todo lo que no sea un push a dev cae en un grupo propio por corrida: un
    push a main (la imagen de prod) jamás se cancela por otro."""
    grupo = _concurrency().split("group:", 1)[1].splitlines()[0]
    assert grupo.rstrip().endswith("|| github.run_id }}"), grupo
    assert "main" not in grupo
