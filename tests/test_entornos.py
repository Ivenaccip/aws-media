"""Los nombres de producción no se mueven, y dev no pisa ninguno.

Decisión del 2026-09-24: dos entornos, y dev con su propio pool de Cognito.
Para llegar ahí, ApiStack y JobsStack reciben un `entorno` (infra/entornos.py)
del que salen todos sus nombres físicos. El default es PROD.

Lo que puede dejar fuera a los usuarios no es un dedazo en dev: es que el stack
VIVO, `aws-media-api`, reciba otro nombre de pool o de dominio. En ese instante
CloudFormation crea un pool nuevo y vacío, el viejo queda huérfano con la gente
dentro y el client_id cambia. No hay rollback. Un `cdk diff` vacío lo comprueba
una vez; estos tests lo comprueban en cada push, también cuando el que teclea el
deploy es otro a las once de la noche.

Tres capas:
  1. Python puro sobre infra/entornos.py: corre en todas partes.
  2. Texto de infra/app.py: importarlo no sintetiza ni habla con AWS.
  3. Síntesis real con `construir()` de infra/app.py, la MISMA composición que
     despliega el dueño (no stacks armados a mano: si alguien escribiera
     `entorno=DEV` en app.py, un test que arma los stacks por su cuenta
     seguiría en verde). Necesita aws_cdk, que no viaja en la imagen; el CI lo
     instala en un paso propio antes del build y exporta EXIGIR_CDK=1 para que
     ahí la falta del CDK sea un fallo y no un skip silencioso.
"""
import importlib
import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
INFRA = RAIZ / "infra"
if str(INFRA) not in sys.path:
    sys.path.insert(0, str(INFRA))

from entornos import DEV, PROD  # noqa: E402

APP = (INFRA / "app.py").read_text(encoding="utf-8")
APP_DEV = (INFRA / "app_dev.py").read_text(encoding="utf-8")
WF_PATH = RAIZ / ".github" / "workflows" / "docker.yml"

# Los ids lógicos de lo que tiene estado en Cognito y Step Functions. Cambiar
# uno (renombrar el construct "Users", meterlo en un sub-construct) crea un
# recurso nuevo aunque el nombre físico siga igual, y un test que solo mire
# nombres no lo ve.
IDS_LOGICOS_API = {
    "Users0A0EEA89": "AWS::Cognito::UserPool",
    "Usersweb57A99F0B": "AWS::Cognito::UserPoolClient",
    "UsersDomainC6632324": "AWS::Cognito::UserPoolDomain",
    "AdminGroup": "AWS::Cognito::UserPoolGroup",
}
IDS_LOGICOS_JOBS = {
    "ProducirSmA0EBD9D0": "AWS::StepFunctions::StateMachine",
}


# ---------------------------------------------------------------------------
# 1. los valores, sin CDK

def test_los_nombres_de_prod_son_los_que_existen_en_la_cuenta():
    """Cada uno es el nombre de algo vivo con datos dentro. Si este test falla
    no se arregla cambiando el test: se para y se lee infra/entornos.py."""
    assert PROD.nombre == "prod"
    assert PROD.pool == "aws-media-users"
    assert PROD.dominio_cognito == "media-ivenaccip"
    assert PROD.ssm_env == "/media-ivenaccip/env"
    assert PROD.ssm_usuarios == "/media-ivenaccip/usuarios"
    assert PROD.maquina_producir == "aws-media-producir"
    assert PROD.api == "aws-media"
    assert PROD.dominio_publico == "https://irremplazables.xyz"
    assert PROD.tablas_os == "aws-media-os"


@pytest.mark.parametrize("campo", [
    "pool", "dominio_cognito", "ssm_env", "ssm_usuarios", "maquina_producir", "api",
    "tablas_os",
])
def test_dev_no_comparte_ningun_nombre_con_prod(campo):
    assert getattr(DEV, campo) != getattr(PROD, campo)


def test_el_prefijo_publico_no_se_cruza_con_los_de_plataforma():
    """Capa 1: el worker público lee SOLO su prefijo. Si uno empezara por
    otro, el permiso de uno alcanzaría las claves del otro."""
    pub = DEV.ssm_publico
    assert pub
    for otro in (DEV.ssm_env, DEV.ssm_usuarios, PROD.ssm_env, PROD.ssm_usuarios):
        assert not pub.startswith(otro) and not otro.startswith(pub), otro
    assert not pub.lstrip("/").lower().startswith("aws")
    assert PROD.ssm_publico is None, "prod lo recibe en RAG·30, con su PR"


@pytest.mark.parametrize("campo", ["ssm_env", "ssm_usuarios"])
def test_los_permisos_de_ssm_de_un_entorno_no_alcanzan_al_otro(campo):
    """IAM concede `parameter<prefijo>*`. Si un prefijo empezara por el otro,
    las Lambdas de dev leerían las claves de producción (o al revés)."""
    d, p = getattr(DEV, campo), getattr(PROD, campo)
    assert not d.startswith(p) and not p.startswith(d)
    assert not d.startswith(PROD.ssm_env) and not d.startswith(PROD.ssm_usuarios)


def test_dev_no_tiene_nombre_publico():
    """Con el de prod, el correo de invitación de dev mandaría a la gente a
    irremplazables.xyz, y sus callbacks de Cognito apuntarían a producción."""
    assert DEV.dominio_publico is None


@pytest.mark.parametrize("e", [PROD, DEV], ids=["prod", "dev"])
def test_prefijos_reservados_de_aws(e):
    """SSM reserva «aws*» y Cognito no admite «aws» en el prefijo del dominio."""
    for prefijo in (e.ssm_env, e.ssm_usuarios):
        assert not prefijo.lstrip("/").lower().startswith("aws")
    # S3 Vectors también reserva «aws*» (visto el 29-sep: «bucket name is reserved»)
    if e.vectores_bucket:
        assert not e.vectores_bucket.lower().startswith("aws"), e.vectores_bucket
    assert "aws" not in e.dominio_cognito.lower()


# ---------------------------------------------------------------------------
# 2. importar infra/app.py no despliega nada

def test_app_solo_sintetiza_bajo_main():
    """Antes, `cdk.App()`, la consulta al ECR y `app.synth()` corrían al
    importar el módulo: no se podía probar la composición sin sintetizarla."""
    guarda = 'if __name__ == "__main__":'
    assert guarda in APP
    principal = APP.split(guarda, 1)[1]
    cabecera = APP.split(guarda, 1)[0]
    for llamada in ("app = cdk.App()", "_digest_de(IMAGE_TAG)", "app.synth()",
                    "construir(app, digest)"):
        assert llamada in principal, f"{llamada} salió de la guarda"
        assert llamada not in cabecera.replace("def _digest_de", ""), (
            f"{llamada} volvió a correr al importar")


def test_la_composicion_de_prod_no_pasa_entorno():
    """El default de los stacks es PROD. Escribir `entorno=` en `construir()`
    es exactamente el disparador que se quiere evitar: dev va en su propia app."""
    cuerpo = APP[APP.index("def construir"):APP.index('if __name__ == "__main__":')]
    codigo = cuerpo.split('"""')[2]   # sin el docstring, que sí lo nombra
    assert "ApiStack(" in codigo and "JobsStack(" in codigo
    assert "entorno=" not in codigo


def test_una_imagen_que_es_un_indice_para_el_deploy_antes_de_cloudformation():
    """Lambda solo acepta un manifiesto. El 8 dic 2026 llegó a ECR un índice (el
    Docker de ubuntu-26.04 le colgó una atestación) y aws-media-jobs-dev falló a
    medio deploy, con rollback. Ahora el synth se para antes y dice por qué."""
    cuerpo = APP[APP.index("def _digest_de"):APP.index("def _avisar_si_no_es_la_mas_nueva")]
    assert "_exigir_un_solo_manifiesto(ref, detalle)" in cuerpo
    for tipo in ("application/vnd.docker.distribution.manifest.list.v2+json",
                 "application/vnd.oci.image.index.v1+json"):
        assert f'"{tipo}"' in cuerpo, f"no reconoce {tipo}"
    principio = cuerpo.index("def _exigir_un_solo_manifiesto")
    assert "raise SystemExit" in cuerpo[principio:], "un índice tiene que PARAR el deploy"


# ---------------------------------------------------------------------------
# 3. síntesis real

@pytest.fixture(scope="module")
def cdk():
    try:
        return importlib.import_module("aws_cdk")
    except ImportError:
        if os.getenv("EXIGIR_CDK"):
            pytest.fail("EXIGIR_CDK=1 y aws_cdk no está instalado: el CI "
                        "tiene que instalar infra/requirements.txt")
        pytest.skip("aws_cdk vive en infra/requirements.txt, no en la imagen")


@pytest.fixture(scope="module")
def prod(cdk, monkeypatch_modulo):
    """Los templates de la composición real de infra/app.py."""
    try:
        import boto3
    except ImportError:   # en el paso del CI no está: no hay nada que vigilar
        boto3 = None
    if boto3 is not None:
        def _prohibido(*a, **k):
            raise AssertionError("construir() no debe hablar con AWS")
        monkeypatch_modulo.setattr(boto3, "client", _prohibido)
    infra_app = importlib.import_module("app")
    app = cdk.App()
    infra_app.construir(app, "sha256:" + "0" * 64)
    ensamblado = app.synth()
    return {s.stack_name: s.template for s in ensamblado.stacks}


@pytest.fixture(scope="module")
def monkeypatch_modulo():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_el_synth_distingue_un_indice_de_una_imagen_simple(cdk):
    infra_app = importlib.import_module("app")
    for tipo in infra_app._INDICES:
        with pytest.raises(SystemExit, match="es un índice"):
            infra_app._exigir_un_solo_manifiesto("dev-abc", {"imageManifestMediaType": tipo})
    for detalle in ({"imageManifestMediaType": "application/vnd.oci.image.manifest.v1+json"},
                    {"imageManifestMediaType": "application/vnd.docker.distribution.manifest.v2+json"},
                    {}):   # ECR no siempre trae el campo: sin él, se deja pasar
        infra_app._exigir_un_solo_manifiesto("dev-abc", detalle)


def _de_tipo(template, tipo):
    return {k: r for k, r in template["Resources"].items() if r["Type"] == tipo}


def _uno(template, tipo):
    rs = _de_tipo(template, tipo)
    assert len(rs) == 1, f"se esperaba un {tipo}, hay {len(rs)}"
    return next(iter(rs.values()))["Properties"]


def test_el_rol_de_ci_puede_preguntar_por_un_manifiesto_y_solo_en_su_repo(prod):
    """El Docker de ubuntu-26.04 pregunta por el manifiesto antes de subirlo
    (HEAD /v2/aws-media/manifests/<digest>) y ECR pide ecr:BatchGetImage: sin
    él, el push de CI cayó con 403 (8 dic 2026). Lo único sobre «*» es el token
    de login; todo lo demás, solo sobre el repo aws-media, y nada de borrar."""
    import json

    sobre_repo, sobre_todo = set(), set()
    for p in _de_tipo(prod["aws-media-base"], "AWS::IAM::Policy").values():
        for st in p["Properties"]["PolicyDocument"]["Statement"]:
            acciones = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
            assert st["Effect"] == "Allow"
            if st["Resource"] == "*":
                sobre_todo.update(acciones)
            else:
                recurso = json.dumps(st["Resource"])
                assert recurso.endswith('repository/aws-media"]]}'), recurso
                sobre_repo.update(acciones)
    assert sobre_todo == {"ecr:GetAuthorizationToken"}
    assert {"ecr:BatchGetImage", "ecr:PutImage", "ecr:InitiateLayerUpload",
            "ecr:UploadLayerPart", "ecr:CompleteLayerUpload",
            "ecr:BatchCheckLayerAvailability"} <= sobre_repo
    assert not [a for a in sobre_repo | sobre_todo if "Delete" in a or a.endswith("*")]


def test_construir_arma_los_seis_stacks_de_prod(prod):
    assert set(prod) == {"aws-media-base", "aws-media-db", "aws-media-os", "aws-media-media",
                         "aws-media-jobs", "aws-media-api"}


def test_cognito_de_prod_conserva_sus_nombres(prod):
    api = prod["aws-media-api"]
    assert _uno(api, "AWS::Cognito::UserPool")["UserPoolName"] == "aws-media-users"
    assert _uno(api, "AWS::Cognito::UserPoolDomain")["Domain"] == "media-ivenaccip"
    assert _uno(api, "AWS::Cognito::UserPoolGroup")["GroupName"] == "admin"


def test_los_ids_logicos_con_estado_no_cambian(prod):
    for stack, ids in (("aws-media-api", IDS_LOGICOS_API),
                       ("aws-media-jobs", IDS_LOGICOS_JOBS)):
        recursos = prod[stack]["Resources"]
        for id_logico, tipo in ids.items():
            assert id_logico in recursos, f"{stack}: desapareció {id_logico}"
            assert recursos[id_logico]["Type"] == tipo


def test_el_pool_sigue_con_retain(prod):
    pool = prod["aws-media-api"]["Resources"]["Users0A0EEA89"]
    assert pool["DeletionPolicy"] == "Retain"
    assert pool["UpdateReplacePolicy"] == "Retain"


def test_el_pool_de_prod_lleva_proteccion_de_borrado(prod):
    """RETAIN y DeletionProtection no son lo mismo y los dos hacen falta.

    RETAIN es de CloudFormation: si el stack deja de declarar el pool, el pool
    sobrevive huérfano. DeletionProtection es de Cognito: impide el
    `delete-user-pool` de la consola o de la CLI, que RETAIN no ve pasar.

    Va en el template y no puesta a mano justamente por esto: la propiedad
    puesta desde la consola no viaja en él, así que nadie podía responder si
    sobrevivía al siguiente update del ApiStack. Declarada aquí, la gobierna
    CloudFormation y la respuesta deja de ser una pregunta."""
    pool = prod["aws-media-api"]["Resources"]["Users0A0EEA89"]
    assert pool["Properties"]["DeletionProtection"] == "ACTIVE"


def test_el_pool_de_dev_no_lleva_proteccion_de_borrado(dev):
    """Un entorno de pruebas tiene que poder tirarse. Con ACTIVE, el `cdk
    destroy` del stack de dev falla y hay que ir a apagarla a mano primero."""
    pool = dev["aws-media-api-dev"]["Resources"]["Users0A0EEA89"]
    assert pool["Properties"].get("DeletionProtection", "INACTIVE") == "INACTIVE"


def test_la_maquina_de_producir_conserva_su_nombre(prod):
    sm = _uno(prod["aws-media-jobs"], "AWS::StepFunctions::StateMachine")
    assert sm["StateMachineName"] == "aws-media-producir"


def _env_lambdas(template):
    return [r["Properties"]["Environment"]["Variables"]
            for r in _de_tipo(template, "AWS::Lambda::Function").values()
            if "Environment" in r["Properties"]]


def test_las_lambdas_de_prod_leen_sus_claves_de_siempre(prod):
    """Con otro prefijo no hay reemplazo: hay caída. La Lambda busca sus claves
    donde no están."""
    envs = _env_lambdas(prod["aws-media-api"]) + _env_lambdas(prod["aws-media-jobs"])
    con_ssm = [e for e in envs if "SSM_ENV_PREFIX" in e]
    assert len(con_ssm) == 3, "se esperaban la Lambda del API, el worker y el de Grabaciones"
    for e in con_ssm:
        assert e["SSM_ENV_PREFIX"] == "/media-ivenaccip/env"
        # Grabaciones (21 dic 2026) es del OS: no lee las claves de cada usuario
        if "GRABACIONES_COLA_URL" not in e or "JOBS_QUEUE_URL" in e:
            assert e["SSM_USUARIOS_PREFIX"] == "/media-ivenaccip/usuarios"
    api = [e for e in envs if "COGNITO_DOMINIO" in e]
    assert len(api) == 1
    assert api[0]["COGNITO_DOMINIO"] == "media-ivenaccip.auth.us-east-1.amazoncognito.com"

    contenedor = _uno(prod["aws-media-jobs"], "AWS::ECS::TaskDefinition")
    vars_ = {v["Name"]: v["Value"]
             for v in contenedor["ContainerDefinitions"][0]["Environment"]}
    assert vars_["SSM_ENV_PREFIX"] == "/media-ivenaccip/env"
    assert vars_["SSM_USUARIOS_PREFIX"] == "/media-ivenaccip/usuarios"


def _arns_ssm(template):
    """Las ARNs de SSM de las políticas, aplanando los Fn::Join."""
    out = []
    for pol in _de_tipo(template, "AWS::IAM::Policy").values():
        for st in pol["Properties"]["PolicyDocument"]["Statement"]:
            acciones = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
            if not any(a.startswith("ssm:") for a in acciones):
                continue
            recursos = st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]]
            for r in recursos:
                if isinstance(r, dict) and "Fn::Join" in r:
                    r = "".join(p if isinstance(p, str) else "<ref>"
                                for p in r["Fn::Join"][1])
                out.append((tuple(sorted(acciones)), r))
    return out


def test_los_permisos_de_ssm_de_prod_no_se_mueven(prod):
    api = _arns_ssm(prod["aws-media-api"])
    lectura = [r for a, r in api if "ssm:GetParameter" in a]
    escritura = [r for a, r in api if "ssm:PutParameter" in a]
    assert any(r.endswith(":parameter/media-ivenaccip/env*") for r in lectura)
    assert any(r.endswith(":parameter/media-ivenaccip/usuarios*") for r in lectura)
    assert escritura and all(
        r.endswith(":parameter/media-ivenaccip/usuarios/*/BLOTATO_API_KEY")
        for r in escritura)
    jobs = [r for _, r in _arns_ssm(prod["aws-media-jobs"])]
    assert any(r.endswith(":parameter/media-ivenaccip/env*") for r in jobs)
    assert any(r.endswith(":parameter/media-ivenaccip/usuarios*") for r in jobs)


def test_la_invitacion_y_los_callbacks_de_prod_usan_el_nombre_propio(prod):
    api = prod["aws-media-api"]
    pool = _uno(api, "AWS::Cognito::UserPool")
    cuerpo = pool["AdminCreateUserConfig"]["InviteMessageTemplate"]["EmailMessage"]
    assert '<a href="https://irremplazables.xyz">' in cuerpo
    asunto = pool["AdminCreateUserConfig"]["InviteMessageTemplate"]["EmailSubject"]
    assert not asunto.startswith("[")
    assert asunto == "Tu acceso a Irremplazables"
    cliente = _uno(api, "AWS::Cognito::UserPoolClient")
    assert cliente["CallbackURLs"][0] == "https://irremplazables.xyz/callback.html"
    assert "http://localhost:8011/callback.html" in cliente["CallbackURLs"]
    assert len(cliente["CallbackURLs"]) == 3, "falta el execute-api de las ligas viejas"


# Sin «From» y con el ARN de la DIRECCIÓN, no el del dominio: con el correo
# integrado Cognito rechaza las otras dos formas (medido el 7-oct, ver api.py).
REMITENTE = {
    "EmailSendingAccount": "COGNITO_DEFAULT",
    "SourceArn": "arn:aws:ses:us-east-1:191241816158:identity/hola@irremplazables.xyz",
}


def test_el_pool_de_prod_firma_con_el_dominio_propio_sin_cambiar_de_servicio(prod):
    """El remitente es hola@irremplazables.xyz, pero el envío sigue siendo el
    integrado de Cognito (COGNITO_DEFAULT). DEVELOPER manda por el SES de la
    cuenta, y mientras SES siga en el sandbox eso solo entrega a direcciones
    verificadas: la invitación dejaría de llegarle a todo el mundo sin que
    ningún deploy falle. El día que SES salga del sandbox y esto se cambie, se
    cambia este test a sabiendas."""
    pool = _uno(prod["aws-media-api"], "AWS::Cognito::UserPool")
    assert pool.get("EmailConfiguration") == REMITENTE, (
        "el pool de prod ya no firma como hola@irremplazables.xyz; si es la "
        "vuelta atrás de docs/OPERACION.md, este test se cambia a sabiendas")


def test_la_politica_de_ses_autoriza_al_remitente_del_template(prod, dev):
    """La política vive fuera del CDK (la pone el dueño con la CLI, sobre la
    identidad de la DIRECCIÓN) y sin ella el update del pool falla. Si alguien
    cambia el remitente, este archivo tiene que cambiar con él: aquí se nota
    antes de un deploy."""
    import json
    politica = json.loads((INFRA / "ses-politica-remitente.json").read_text(encoding="utf-8"))
    (regla,) = politica["Statement"]
    assert regla["Effect"] == "Allow"
    assert regla["Principal"] == {"Service": "email.cognito-idp.amazonaws.com"}
    assert {a.lower() for a in regla["Action"]} == {"ses:sendemail", "ses:sendrawemail"}
    for template in (prod["aws-media-api"], dev["aws-media-api-dev"]):
        correo = _uno(template, "AWS::Cognito::UserPool").get("EmailConfiguration")
        if correo is None:      # ese entorno está con el remitente de fábrica
            continue
        assert regla["Resource"] == correo["SourceArn"]
    # Solo los pools de ESTA cuenta, en esta región. No lleva ids de pool a
    # propósito: dev se puede tirar y recrear (nace con otro id) y un id mal
    # tecleado aquí no lo ve ningún test: se vería en un deploy fallido.
    cuenta = regla["Resource"].split(":")[4]
    assert regla["Condition"] == {
        "StringEquals": {"aws:SourceAccount": cuenta},
        "ArnLike": {"aws:SourceArn": f"arn:aws:cognito-idp:us-east-1:{cuenta}:userpool/*"},
    }


# --- dev: su propia app, infra/app_dev.py (paso 8) --------------------------

# OS·77: ARN de mentira con la forma de los de Aurora, para probar `AuroraPorArn`.
ARN_CLUSTER_DEV = "arn:aws:rds:us-east-1:191241816158:cluster:aws-media-db-dev-db-prueba"
ARN_SECRETO_DEV = "arn:aws:secretsmanager:us-east-1:191241816158:secret:DbSecret-prueba-AbCdEf"


@pytest.fixture(scope="module")
def dev_ensamblado(cdk):
    """La composición real de infra/app_dev.py, sintetizada.

    Armada por su `construir()` y no a mano, por la MISMA razón que la de
    prod: unos stacks montados aquí seguirían en verde aunque `app_dev.py`
    dejara de pasar `entorno=DEV`, que es justo el fallo que importa."""
    app_dev = importlib.import_module("app_dev")
    app = cdk.App()
    app_dev.construir(app, "sha256:" + "1" * 64)
    return app.synth()


@pytest.fixture(scope="module")
def dev(dev_ensamblado):
    """Los templates de dev, por nombre de stack."""
    return {s.stack_name: s.template for s in dev_ensamblado.stacks}


def test_app_dev_arma_los_cuatro_stacks_y_ninguno_mas(dev):
    """`base`, `alertas` y `dominio` no se instancian a propósito: el rol OIDC
    es único y ya existe, las alertas llevan los ids de producción cableados
    (vigilarían prod con nombre de dev) y el dominio es irremplazables.xyz.
    OS·81: la base de dev tampoco, dev ya no tiene Aurora."""
    assert set(dev) == {"aws-media-os-dev", "aws-media-media-dev",
                        "aws-media-jobs-dev", "aws-media-api-dev"}


def test_app_dev_solo_sintetiza_bajo_main():
    """Igual que app.py: importarlo no puede construir ni hablar con AWS, o el
    fixture de arriba sintetizaría dos veces y los tests no podrían importarlo."""
    guarda = 'if __name__ == "__main__":'
    assert guarda in APP_DEV
    cabecera = APP_DEV.split(guarda, 1)[0]
    for llamada in ("app = cdk.App()", "app.synth()", "construir(app, digest)"):
        assert llamada in APP_DEV.split(guarda, 1)[1]
        assert llamada not in cabecera


def test_app_dev_le_pasa_entorno_a_los_cuatro_stacks():
    """El default de los cuatro es PROD. Olvidar un `entorno=DEV` no rompe el
    synth: deja ese stack de dev hablando con los nombres de producción."""
    cuerpo = APP_DEV[APP_DEV.index("def construir"):
                     APP_DEV.index('if __name__ == "__main__":')]
    codigo = cuerpo.split('"""')[2]   # sin el docstring, que también los nombra
    for stack in ("EstadoOsStack(", "MediaStack(", "JobsStack(", "ApiStack("):
        assert stack in codigo, f"falta {stack}"
    assert "DbStack(" not in codigo, "OS·81: dev ya no tiene base"
    assert codigo.count("entorno=DEV") == 4, (
        "los cuatro stacks de dev tienen que recibir entorno=DEV")


def test_app_dev_no_toca_los_stacks_de_una_sola_cuenta():
    for prohibido in ("BaseStack", "AlertasStack", "DominioStack"):
        assert prohibido not in APP_DEV.split('"""')[2], (
            f"{prohibido} es único por cuenta: dev no lo instancia")


def test_dev_usa_sus_propios_nombres(dev):
    api, jobs = dev["aws-media-api-dev"], dev["aws-media-jobs-dev"]
    assert _uno(api, "AWS::Cognito::UserPool")["UserPoolName"] == DEV.pool
    assert _uno(api, "AWS::Cognito::UserPoolDomain")["Domain"] == DEV.dominio_cognito
    assert _uno(jobs, "AWS::StepFunctions::StateMachine")["StateMachineName"] == DEV.maquina_producir
    for e in _env_lambdas(api) + _env_lambdas(jobs):
        if "SSM_ENV_PREFIX" in e and e["SSM_ENV_PREFIX"] != DEV.ssm_publico:
            assert e["SSM_ENV_PREFIX"] == DEV.ssm_env
            # el worker público (RAG·4) no lleva claves por-usuario a propósito
            assert e.get("SSM_USUARIOS_PREFIX", DEV.ssm_usuarios) == DEV.ssm_usuarios
        if "COGNITO_DOMINIO" in e:
            assert e["COGNITO_DOMINIO"].startswith(DEV.dominio_cognito + ".auth.")


def test_nada_de_dev_apunta_a_produccion(dev):
    """El síntoma de un hueco aquí sería «el login de dev funciona»: contra el
    Hosted UI de producción, o invitando a la gente a irremplazables.xyz."""
    import copy
    import json
    for nombre, template in dev.items():
        # La ÚNICA mención permitida: el remitente del correo del pool. Es la
        # única dirección verificada en SES (el dominio no sirve como
        # SourceArn), no una liga: no manda a nadie a producción. Se quita esa
        # propiedad y se revisa todo lo demás.
        template = copy.deepcopy(template)
        for r in template["Resources"].values():
            if r["Type"] == "AWS::Cognito::UserPool":
                quitado = r["Properties"].pop("EmailConfiguration", None)
                assert quitado in (None, REMITENTE), quitado
        texto = json.dumps(template)
        assert "irremplazables.xyz" not in texto, f"{nombre} menciona el dominio de prod"
        for literal in ('"aws-media-users"', '"media-ivenaccip"',
                        '"aws-media-producir"', "/media-ivenaccip/"):
            assert literal not in texto, f"{nombre} contiene {literal}"
    pool = _uno(dev["aws-media-api-dev"], "AWS::Cognito::UserPool")
    assert pool["AdminCreateUserConfig"]["InviteMessageTemplate"]["EmailSubject"].startswith("[dev] ")


# --- y lo que dev hace DISTINTO, no solo con otro nombre --------------------

def _cluster(template):
    cs = [r for r in template["Resources"].values() if r["Type"] == "AWS::RDS::DBCluster"]
    assert len(cs) == 1, f"se esperaba un clúster, hay {len(cs)}"
    return cs[0]


def test_la_aurora_de_prod_no_se_pausa_y_no_se_puede_tirar(prod):
    """Prod conserva su base tal cual (regla del 9 dic: solo se despliega en dev).
    Suelo de 0.5 ACU (un despertar es un 503 dentro del muro de 29 s), protección
    contra borrado y snapshot final. Dev ya no tiene base (OS·81)."""
    p_ = _cluster(prod["aws-media-db"])
    assert p_["Properties"]["ServerlessV2ScalingConfiguration"]["MinCapacity"] == 0.5
    assert "SecondsUntilAutoPause" not in p_["Properties"]["ServerlessV2ScalingConfiguration"]
    assert p_["Properties"].get("DeletionProtection") is True
    assert p_.get("DeletionPolicy") == "Snapshot"


def _importa(template, prefijo: str) -> list[str]:
    """Los `Fn::ImportValue` del template que vienen del stack `prefijo`."""
    vistos = []

    def andar(x):
        if isinstance(x, dict):
            v = x.get("Fn::ImportValue")
            if isinstance(v, str) and v.startswith(prefijo + ":"):
                vistos.append(v)
            for y in x.values():
                andar(y)
        elif isinstance(x, list):
            for y in x:
                andar(y)
    andar(template)
    return vistos


def test_os77_el_api_y_los_jobs_de_dev_no_dependen_de_la_base(dev, dev_ensamblado):
    """OS·77. CloudFormation no borra un stack cuyos exports otro importa: con el
    API o los jobs amarrados a `aws-media-db-dev`, M6 (OS·81) no se puede hacer.
    Ni un import de la base ni una dependencia hacia ella."""
    for nombre in ("aws-media-api-dev", "aws-media-jobs-dev"):
        assert not _importa(dev[nombre], "aws-media-db-dev"), nombre
        pila = next(s for s in dev_ensamblado.stacks if s.stack_name == nombre)
        assert "aws-media-db-dev" not in {d.id for d in pila.dependencies}, nombre


def test_os81_nada_de_dev_recibe_la_base(dev):
    """OS·81: ninguna Lambda ni tarea de Fargate de dev recibe Aurora: ni sus ARN ni
    STATE_BACKEND=postgres. Lo que el OS usa va por OS_BACKEND=dynamo."""
    for nombre, template in dev.items():
        for k, v in _variables(template).items():
            for var in ("DB_CLUSTER_ARN", "DB_SECRET_ARN", "DB_NAME", "STATE_BACKEND"):
                assert var not in v, (nombre, k, var)
            if "OS_TABLAS" in v:
                assert v.get("OS_BACKEND") == "dynamo", (nombre, k)


def test_os81_ningun_rol_de_dev_puede_usar_el_data_api(dev):
    """Sin base no hay permiso: ni rds-data ni leer el secreto del clúster."""
    import json
    for nombre, template in dev.items():
        texto = json.dumps([r for r in template["Resources"].values()
                            if r["Type"] == "AWS::IAM::Policy"])
        assert "rds-data:" not in texto, nombre
        assert "secretsmanager:GetSecretValue" not in texto, nombre


def test_os81_dev_sin_aurora_exige_todo_lo_demas_apagado():
    """`aurora=False` solo vale con la app vieja y los créditos apagados y el OS en
    DynamoDB: si no, algo vivo seguiría leyendo una base que ya no existe."""
    import dataclasses
    assert DEV.aurora is False and PROD.aurora is True
    for cambio in ({"app_vieja": True}, {"creditos": True}, {"os_dynamo": False}):
        with pytest.raises(ValueError):
            dataclasses.replace(DEV, **cambio)


def test_os81_la_base_llega_si_y_solo_si_el_entorno_la_tiene(cdk):
    from stacks.aurora import AuroraPorArn, exigir_coherencia, variables
    a = AuroraPorArn(ARN_CLUSTER_DEV, ARN_SECRETO_DEV)
    exigir_coherencia(None, True, "x")
    exigir_coherencia(a, False, "x")
    with pytest.raises(ValueError):
        exigir_coherencia(None, False, "x")    # prod sin base: deploy en verde y app sin base
    with pytest.raises(ValueError):
        exigir_coherencia(a, True, "x")        # dev amarrado otra vez a una base
    assert variables(None) == {}
    assert variables(a) == {"STATE_BACKEND": "postgres", "DB_CLUSTER_ARN": ARN_CLUSTER_DEV,
                            "DB_SECRET_ARN": ARN_SECRETO_DEV, "DB_NAME": "media"}


def test_os81_la_base_de_prod_conserva_sus_dos_exports(prod):
    """Los exports de OS·77 siguen fijos en prod, con los nombres de siempre."""
    exports = {o["Export"]["Name"] for o in prod["aws-media-db"].get("Outputs", {}).values()
               if "Export" in o}
    assert exports == {"aws-media-db:ExportsOutputRefDb5D02A0A92EB6BABB",
                       "aws-media-db:ExportsOutputRefDbSecretAttachment7AED447C36A58A6F"}


def test_os77_prod_sigue_amarrado_a_su_base(prod):
    """La regla del 9 dic: solo se despliega en dev. Prod sigue recibiendo
    `db.cluster` y su template no cambia con OS·77."""
    assert _importa(prod["aws-media-api"], "aws-media-db")
    assert _importa(prod["aws-media-jobs"], "aws-media-db")
    assert "cluster=db.cluster" in APP and "cluster_db=db.cluster" in APP


def test_os77_arn_que_no_son_de_aurora_paran_el_synth(cdk):
    from stacks.aurora import AuroraPorArn
    with pytest.raises(ValueError):
        AuroraPorArn("", ARN_SECRETO_DEV)
    with pytest.raises(ValueError):
        AuroraPorArn(ARN_CLUSTER_DEV, "arn:aws:s3:::otra-cosa")


def _variables(template):
    """{id lógico: variables} de cada Lambda y de cada contenedor de Fargate."""
    out = {}
    for k, r in template["Resources"].items():
        if r["Type"] == "AWS::Lambda::Function":
            out[k] = r["Properties"].get("Environment", {}).get("Variables", {})
        elif r["Type"] == "AWS::ECS::TaskDefinition":
            for c in r["Properties"]["ContainerDefinitions"]:
                out[k] = {v["Name"]: v["Value"] for v in c.get("Environment", [])}
    return out


def test_os75_76_la_app_vieja_solo_se_apaga_en_dev(dev, prod):
    """OS·75/76: APP_VIEJA=apagada en el API, el worker, Fargate y el worker
    público de dev. El invitador es del OS y no la lleva. Prod no la lleva en
    ningún lado (regla del 9 dic: solo se despliega en dev)."""
    assert DEV.app_vieja is False and PROD.app_vieja is True
    for nombre in ("aws-media-api", "aws-media-jobs"):
        for k, v in _variables(prod[nombre]).items():
            assert "APP_VIEJA" not in v, (nombre, k)
    api = _variables(dev["aws-media-api-dev"])
    jobs = _variables(dev["aws-media-jobs-dev"])
    apagadas = {k for d in (api, jobs) for k, v in d.items() if v.get("APP_VIEJA") == "apagada"}
    for prefijo in ("Api", "Worker", "ProducirTd", "WorkerPublico"):
        assert any(k.startswith(prefijo) for k in apagadas), prefijo
    assert not any(k.startswith("Invitador") for k in apagadas)



def test_os45_los_creditos_solo_se_apagan_en_dev(dev, prod):
    """OS·45: CREDITOS=apagados y el monedero en "off" en el API, el worker y Fargate de dev, y
    CREDITOS=apagados en el invitador (el alta ya no abona cortesía). Nadie en dev queda con el
    monedero en Postgres. Prod no cambia en ningún lado (regla del 9 dic)."""
    assert DEV.creditos is False and PROD.creditos is True
    for nombre in ("aws-media-api", "aws-media-jobs"):
        for k, v in _variables(prod[nombre]).items():
            assert "CREDITOS" not in v, (nombre, k)
            assert v.get("CREDITOS_BACKEND") in (None, "postgres"), (nombre, k)
    api = _variables(dev["aws-media-api-dev"])
    jobs = _variables(dev["aws-media-jobs-dev"])
    todas = {**api, **jobs}
    apagadas = {k for k, v in todas.items() if v.get("CREDITOS") == "apagados"}
    for prefijo in ("Api", "Worker", "ProducirTd", "Invitador"):
        assert any(k.startswith(prefijo) for k in apagadas), prefijo
    for k, v in todas.items():
        assert v.get("CREDITOS_BACKEND") in (None, "off"), (k, v.get("CREDITOS_BACKEND"))

def test_os48_el_os_es_la_principal_en_dev_y_prod(dev, prod):
    """OS·48: OS_PRINCIPAL=1 solo en la Lambda del API, que es la que sirve las páginas; ni el
    invitador ni los jobs la llevan. Dev desde el 11 dic 2026; prod desde el 18 dic, cuando el dueño
    lo pidió después del deploy de OS·40."""
    assert DEV.os_principal is True and PROD.os_principal is True
    for plantillas, api, jobs in ((prod, "aws-media-api", "aws-media-jobs"),
                                  (dev, "aws-media-api-dev", "aws-media-jobs-dev")):
        con = {(n, k) for n in (api, jobs)
               for k, v in _variables(plantillas[n]).items() if "OS_PRINCIPAL" in v}
        assert con and all(n == api and k.startswith("Api") for n, k in con), con
        assert all(_variables(plantillas[n])[k]["OS_PRINCIPAL"] == "1" for n, k in con)


def _relojes(template):
    return {k: r["Properties"].get("ScheduleExpression")
            for k, r in template["Resources"].items()
            if r["Type"] == "AWS::Events::Rule"}


def test_dev_no_hereda_ningun_reloj(dev, prod):
    """El sync de costes lee Langfuse, y dev NO comparte ese proyecto a
    propósito (`tools/ssm_env.py` se niega a subirle esas claves).

    El de MIX tampoco (2-oct): cada disparo consulta la base y despertaba cada
    hora el Aurora de dev (suelo 0, auto-pausa), que es gasto sin nadie usando
    dev. En dev MIX se prueba disparando el worker a mano."""
    d = _relojes(dev["aws-media-jobs-dev"])
    assert not any(k.startswith("SyncCostes") for k in d), (
        "el reloj de costes de Langfuse no pinta nada en dev")
    assert not any(k.startswith("MixReloj") for k in d), (
        "el reloj de MIX despierta cada hora el Aurora de dev")

    p_ = _relojes(prod["aws-media-jobs"])
    assert any(k.startswith("SyncCostes") for k in p_), (
        "prod SÍ lo necesita: es la base del dashboard admin")
    assert any(k.startswith("MixReloj") for k in p_), (
        "prod SÍ lo necesita: publica las campañas de MIX")


# ---------------------------------------------------------------------------
# y el CI de verdad los corre

@pytest.mark.skipif(not WF_PATH.exists(),
                    reason="sin .github/ (dentro del contenedor) — corre en el runner")
def test_el_ci_corre_la_sintesis_antes_del_build():
    """Dentro del contenedor no hay aws_cdk y la capa 3 se salta. Sin este
    paso, la red solo existiría en la máquina de quien se acuerde de correrla."""
    wf = WF_PATH.read_text(encoding="utf-8")
    i = wf.index("- name: Nombres de producción (CDK)")
    j = wf.find("- name:", i + 10)
    paso = wf[i:j]
    assert "infra/requirements.txt" in paso
    assert "tests/test_entornos.py" in paso
    assert "EXIGIR_CDK" in paso
    assert "--noconftest" in paso
    assert "github.ref" not in paso, "tiene que correr en dev y en los PRs"
    assert i < wf.index("- name: Build de la imagen")


def test_solo_dev_manda_a_las_pantallas_nuevas(prod, dev):
    """UI_ETAPA_MINIMA sube todas las pantallas a `todos` (server/migracion.py).
    En prod no puede existir: las etapas de producción las decide PANTALLAS,
    una por una y en su deploy."""
    for template in list(prod.values()):
        for env in _env_lambdas(template):
            assert "UI_ETAPA_MINIMA" not in env
    api = [e for e in _env_lambdas(dev["aws-media-api-dev"]) if "COGNITO_DOMINIO" in e]
    assert len(api) == 1
    assert api[0]["UI_ETAPA_MINIMA"] == "todos"
    for template in (dev["aws-media-jobs-dev"],):
        for env in _env_lambdas(template):
            assert "UI_ETAPA_MINIMA" not in env, "solo la Lambda del API sirve pantallas"



# --- RAG·4: la tubería pública de /automatiza, solo en dev -------------------

def _worker_publico(template):
    fns = [(k, r) for k, r in _de_tipo(template, "AWS::Lambda::Function").items()
           if r["Properties"].get("ImageConfig", {}).get("Command") == ["worker.publico.handler"]]
    return fns


def test_publico_apagado_en_prod_y_encendido_en_dev():
    assert PROD.publico is False, "prod se enciende en RAG·30, con su PR, no de paso"
    assert DEV.publico is True


def _sin_decidir_del_aviso() -> tuple:
    """SIN_DECIDIR de server/aviso.py, leído del texto y sin importarlo: este
    archivo corre también en el paso del CI que solo instala el CDK (con
    --noconftest), y ahí no tiene por qué depender de lo que importe server/."""
    import ast
    arbol = ast.parse((RAIZ / "server" / "aviso.py").read_text(encoding="utf-8"))
    for nodo in arbol.body:
        if (isinstance(nodo, ast.Assign) and len(nodo.targets) == 1
                and getattr(nodo.targets[0], "id", None) == "SIN_DECIDIR"):
            valor = ast.literal_eval(nodo.value)     # tiene que ser un literal
            assert isinstance(valor, tuple) and all(isinstance(c, str) for c in valor)
            return valor
    raise AssertionError("server/aviso.py ya no declara SIN_DECIDIR: sin esa "
                         "tupla nada frena el encendido de /automatiza en prod")


def test_prod_no_enciende_lo_publico_con_datos_del_aviso_sin_decidir():
    """CANDADO del encendido. El aviso de privacidad de /automatiza todavía
    dice en prosa que sus plazos y su proveedor de envío no están decididos
    (server/aviso.py, SIN_DECIDIR). Con eso se puede probar en dev; no se le
    puede abrir a internet en producción. Este test no se arregla relajándolo
    ni vaciando la tupla: se arregla cuando el dueño decide, se escribe el dato
    en DATOS, se saca de SIN_DECIDIR y sube AVISO_VERSION. (Que la tupla diga
    lo mismo que el texto lo vigila tests/test_rag_paginas.py.)"""
    sin_decidir = _sin_decidir_del_aviso()
    assert not (PROD.publico and sin_decidir), (
        "PROD.publico está encendido y el aviso todavía tiene datos del dueño "
        f"sin decidir: {sin_decidir}")


def test_prod_no_crea_nada_publico(prod):
    import json
    for nombre, template in prod.items():
        assert not _worker_publico(template), f"{nombre} tiene worker público"
        texto = json.dumps(template)
        assert "PUBLICO_QUEUE_URL" not in texto and "ColaPublicaUrl" not in texto


def test_dev_tiene_cola_y_worker_publicos_propios(dev):
    jobs = dev["aws-media-jobs-dev"]
    (id_worker, worker), = _worker_publico(jobs)
    assert worker["Properties"]["Timeout"] == 300
    colas = _de_tipo(jobs, "AWS::SQS::Queue")
    publica = next(k for k in colas if k.startswith("Publico") and "Dlq" not in k)
    # la cola pública no reentrega antes de que el worker corte
    assert colas[publica]["Properties"]["VisibilityTimeout"] > 300
    # y el worker consume SOLO la cola pública
    fuentes = [r["Properties"] for r in _de_tipo(jobs, "AWS::Lambda::EventSourceMapping").values()
               if r["Properties"]["FunctionName"] == {"Ref": id_worker}]
    assert len(fuentes) == 1
    assert fuentes[0]["EventSourceArn"] == {"Fn::GetAtt": [publica, "Arn"]}
    assert fuentes[0]["ScalingConfig"]["MaximumConcurrency"] == 2


def test_worker_publico_sin_claves_por_usuario_ni_cola_de_pago(dev):
    import json
    jobs = dev["aws-media-jobs-dev"]
    (id_worker, worker), = _worker_publico(jobs)
    env = worker["Properties"]["Environment"]["Variables"]
    for prohibida in ("SSM_USUARIOS_PREFIX", "JOBS_QUEUE_URL", "CREDITOS_BACKEND"):
        assert prohibida not in env, prohibida
    rol = worker["Properties"]["Role"]["Fn::GetAtt"][0]
    politicas = [r for r in _de_tipo(jobs, "AWS::IAM::Policy").values()
                 if {"Ref": rol} in r["Properties"]["Roles"]]
    texto = json.dumps(politicas)
    assert DEV.ssm_usuarios not in texto
    assert "sqs:SendMessage" not in texto
    assert "s3:DeleteObject" not in texto
    assert "automatiza/*" in texto


def test_worker_publico_carga_solo_su_prefijo_de_ssm(dev):
    """Capa 1 (29-sep): el worker que atiende a internet NO puede leer las
    claves de plataforma. Si alguien lo vuelve a apuntar a /env, falla aquí."""
    import json
    worker, politicas = _politicas_worker_publico(dev["aws-media-jobs-dev"])
    env = worker["Properties"]["Environment"]["Variables"]
    assert env["SSM_ENV_PREFIX"] == DEV.ssm_publico
    sentencias = [s for p in politicas for s in p["Properties"]["PolicyDocument"]["Statement"]
                  if "ssm:" in json.dumps(s["Action"])]
    (s,) = sentencias
    assert s["Action"] == "ssm:GetParametersByPath"
    recursos = s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]
    assert all(isinstance(r, str) for r in recursos), recursos
    assert sorted(r.split(":parameter", 1)[1] for r in recursos) == [
        DEV.ssm_publico, DEV.ssm_publico + "/*"]
    texto = json.dumps(politicas)
    assert DEV.ssm_env not in texto and "/env" not in texto
    assert DEV.ssm_usuarios not in texto


def _politicas_worker_publico(jobs):
    (_, worker), = _worker_publico(jobs)
    rol = worker["Properties"]["Role"]["Fn::GetAtt"][0]
    return worker, [r for r in _de_tipo(jobs, "AWS::IAM::Policy").values()
                    if {"Ref": rol} in r["Properties"]["Roles"]]


def test_worker_publico_solo_lee_su_indice_vectorial(dev):
    """RAG·17: el worker que atiende a internet consulta el índice del RAG y
    no puede escribirlo ni borrarlo, ni alcanzar otro índice."""
    import json
    worker, politicas = _politicas_worker_publico(dev["aws-media-jobs-dev"])
    env = worker["Properties"]["Environment"]["Variables"]
    assert env["VECTORES_BUCKET"] == DEV.vectores_bucket
    assert env["VECTORES_INDICE"] == DEV.vectores_indice
    sentencias = [s for p in politicas for s in p["Properties"]["PolicyDocument"]["Statement"]
                  if "s3vectors" in json.dumps(s["Action"])]
    assert len(sentencias) == 1
    (s,) = sentencias
    assert sorted(s["Action"]) == ["s3vectors:GetVectors", "s3vectors:QueryVectors"]
    recurso = json.dumps(s["Resource"])
    assert f"bucket/{DEV.vectores_bucket}/index/{DEV.vectores_indice}" in recurso
    assert "*" not in recurso
    assert env["EMBEDDINGS"] == DEV.embeddings


def test_worker_publico_solo_invoca_titan(dev, prod):
    """Respaldo temporal (30-sep): Bedrock solo para invocar el modelo de
    embeddings Titan V2, y solo donde el entorno lo usa."""
    import json
    _, politicas = _politicas_worker_publico(dev["aws-media-jobs-dev"])
    bedrock = [s for p in politicas for s in p["Properties"]["PolicyDocument"]["Statement"]
               if "bedrock" in json.dumps(s["Action"])]
    assert len(bedrock) == (1 if DEV.embeddings == "titan" else 0)
    for s in bedrock:
        assert s["Action"] == "bedrock:InvokeModel"
        assert "foundation-model/amazon.titan-embed-text-v2:0" in json.dumps(s["Resource"])
        assert "*" not in json.dumps(s["Resource"])
    for stack in prod.values():
        assert "bedrock:" not in json.dumps(stack)


def test_nadie_mas_toca_s3_vectors(dev, prod):
    """Ni el API, ni el worker de pago, ni nada de prod (su RAG llega en RAG·30)."""
    import json
    for nombre, template in {**dev, **prod}.items():
        texto = json.dumps(template)
        if nombre == "aws-media-jobs-dev":
            continue
        assert "s3vectors" not in texto and "VECTORES_" not in texto, nombre


def test_api_de_dev_encola_en_la_publica(dev):
    import json
    api = dev["aws-media-api-dev"]
    envs = [e for e in _env_lambdas(api) if "PUBLICO_QUEUE_URL" in e]
    assert len(envs) == 1
    assert envs[0]["PUBLICO_QUEUE_URL"] != envs[0]["JOBS_QUEUE_URL"]
    assert "sqs:SendMessage" in json.dumps(_de_tipo(api, "AWS::IAM::Policy"))


def test_armado_real_encendido_a_la_vez_en_api_y_worker(dev, prod):
    """RAG·21 (1-oct): ARMADO_REAL=1 en las dos Lambdas o en ninguna: no puede
    haber armado real sin moderación. La moderación lee SOLO la clave de
    OpenAI de /publico/ (capa 1), nunca la de plataforma."""
    import json
    api = dev["aws-media-api-dev"]
    (env_api,) = [e for e in _env_lambdas(api) if "PUBLICO_QUEUE_URL" in e]
    worker, _ = _politicas_worker_publico(dev["aws-media-jobs-dev"])
    env_worker = worker["Properties"]["Environment"]["Variables"]
    assert env_api["ARMADO_REAL"] == env_worker["ARMADO_REAL"] == "1"
    assert env_worker["RAG_MODELO"] == DEV.rag_modelo
    param = f"{DEV.ssm_publico}/OPENAI_API_KEY"
    assert env_api["SSM_OPENAI_PUBLICO"] == param
    sentencias = [st for pol in _de_tipo(api, "AWS::IAM::Policy").values()
                  for st in pol["Properties"]["PolicyDocument"]["Statement"]
                  if DEV.ssm_publico in json.dumps(st["Resource"])]
    (st,) = sentencias
    assert st["Action"] == "ssm:GetParameter"
    assert json.dumps(st["Resource"]).endswith(f'parameter{param}"') or \
        f"parameter{param}" in json.dumps(st["Resource"])
    assert "*" not in json.dumps(st["Resource"])
    for template in prod.values():
        texto = json.dumps(template)
        assert "ARMADO_REAL" not in texto and "SSM_OPENAI_PUBLICO" not in texto


# --- RAG·7: throttling de etapa, solo dev ------------------------------------

def _etapas(template):
    return list(_de_tipo(template, "AWS::ApiGatewayV2::Stage").values())


def test_prod_sin_throttling_ni_ruta_publica(prod):
    """Lo único con ruta y límite propios en prod es la página /acceso (Fase 2)."""
    api = prod["aws-media-api"]
    for etapa in _etapas(api):
        assert "DefaultRouteSettings" not in etapa["Properties"]
        assert list(etapa["Properties"]["RouteSettings"]) == ["POST /api/acceso/{proxy+}"]
    claves = [r["Properties"]["RouteKey"] for r in _de_tipo(api, "AWS::ApiGatewayV2::Route").values()]
    assert sorted(claves) == ["$default", "POST /api/acceso/{proxy+}"]


def test_dev_throttling_de_etapa_y_ruta_publica_estrecha(dev):
    api = dev["aws-media-api-dev"]
    rutas = _de_tipo(api, "AWS::ApiGatewayV2::Route")
    publica = {k: r for k, r in rutas.items()
               if r["Properties"]["RouteKey"] == "ANY /api/publico/{proxy+}"}
    (id_ruta, ruta), = publica.items()
    # misma Lambda que $default: la ruta existe solo para poder frenarla aparte
    default = next(r for r in rutas.values() if r["Properties"]["RouteKey"] == "$default")
    assert ruta["Properties"]["Target"] == default["Properties"]["Target"]
    (etapa,) = [r for r in _etapas(api)]
    tasa, rafaga = DEV.throttle_etapa
    assert etapa["Properties"]["DefaultRouteSettings"] == {
        "ThrottlingRateLimit": tasa, "ThrottlingBurstLimit": rafaga}
    tasa, rafaga = DEV.throttle_publico
    assert etapa["Properties"]["RouteSettings"]["ANY /api/publico/{proxy+}"] == {
        "ThrottlingRateLimit": tasa, "ThrottlingBurstLimit": rafaga}
    # la etapa nombra la ruta por su clave: tiene que crearse después
    assert id_ruta in etapa.get("DependsOn", [])


# --- Fase 2: el invitador (worker/invitador.py) ------------------------------

def _invitador(template):
    fns = [(k, r) for k, r in _de_tipo(template, "AWS::Lambda::Function").items()
           if r["Properties"].get("ImageConfig", {}).get("Command") == ["worker.invitador.handler"]]
    assert len(fns) == 1, f"se esperaba una Lambda del invitador, hay {len(fns)}"
    return fns[0]


def _sentencias_de(template, id_fn):
    rol = template["Resources"][id_fn]["Properties"]["Role"]["Fn::GetAtt"][0]
    return [st for pol in _de_tipo(template, "AWS::IAM::Policy").values()
            if {"Ref": rol} in pol["Properties"]["Roles"]
            for st in pol["Properties"]["PolicyDocument"]["Statement"]]


def _acciones(st):
    return st["Action"] if isinstance(st["Action"], list) else [st["Action"]]


def test_el_reloj_del_invitador_solo_existe_en_prod(prod, dev):
    """16:00 UTC (10:00 hora centro), con el Input literal que el handler
    entiende, y SIN reintento de EventBridge: un segundo disparo a media corrida
    recorrería la lista otra vez. En dev no hay reloj: se dispara a mano."""
    api = prod["aws-media-api"]
    id_fn, _ = _invitador(api)
    reglas = [r["Properties"] for r in _de_tipo(api, "AWS::Events::Rule").values()]
    (regla,) = [r for r in reglas
                if r["Targets"][0]["Arn"] == {"Fn::GetAtt": [id_fn, "Arn"]}]
    assert regla["ScheduleExpression"] == "cron(0 16 * * ? *)"
    (objetivo,) = regla["Targets"]
    assert objetivo["Input"] == '{"tipo":"invitador"}'
    assert objetivo["RetryPolicy"]["MaximumRetryAttempts"] == 0
    assert not _de_tipo(dev["aws-media-api-dev"], "AWS::Events::Rule"), (
        "el invitador de dev se dispara a mano: un reloj ahí despertaría el Aurora de dev")


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_el_invitador_no_reintenta_y_corre_de_uno_en_uno(prod, dev, cual):
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    id_fn, fn = _invitador(api)
    assert fn["Properties"]["ReservedConcurrentExecutions"] == 1, (
        "dos corridas a la vez leerían el mismo cupo libre")
    assert fn["Properties"]["Timeout"] == 300
    configs = [r["Properties"] for r in _de_tipo(api, "AWS::Lambda::EventInvokeConfig").values()
               if r["Properties"]["FunctionName"] == {"Ref": id_fn}]
    assert len(configs) == 1 and configs[0]["MaximumRetryAttempts"] == 0, (
        "un reintento asíncrono de la Lambda mandaría la tanda otra vez")
    # si la corrida truena, el evento llega al buzón de alertas: un día sin
    # resumen no puede confundirse con un día en «apagado»
    assert configs[0]["DestinationConfig"]["OnFailure"]["Destination"] == (
        "arn:aws:sns:us-east-1:191241816158:aws-media-alertas")


def test_los_permisos_del_invitador_son_los_justos(prod, dev):
    """Crear y leer usuarios de SU pool; del pool hermano (solo prod cuenta el de
    dev) nada más listar; publicar en el tópico de alertas; la base por Data API.
    Nada de SSM: el invitador no necesita ninguna clave de API."""
    import json
    for nombre, api in (("prod", prod["aws-media-api"]), ("dev", dev["aws-media-api-dev"])):
        id_fn, fn = _invitador(api)
        sentencias = _sentencias_de(api, id_fn)
        texto = json.dumps(sentencias)
        assert "ssm:" not in texto and "s3:" not in texto and "sqs:" not in texto, nombre
        cognito_ = [s for s in sentencias if any(a.startswith("cognito-idp:") for a in _acciones(s))]
        propio = [s for s in cognito_ if s["Resource"] == {"Fn::GetAtt": ["Users0A0EEA89", "Arn"]}]
        assert len(propio) == 1 and sorted(_acciones(propio[0])) == [
            "cognito-idp:AdminCreateUser", "cognito-idp:AdminGetUser", "cognito-idp:ListUsers"]
        hermano = [s for s in cognito_ if s not in propio]
        if nombre == "prod":
            (s,) = hermano
            assert _acciones(s) == ["cognito-idp:ListUsers"]
            assert s["Resource"].endswith(f":userpool/{PROD.pool_cuota_compartida}")
        else:
            assert not hermano, "dev no lee la lista de usuarios de producción"
        # una sola: la del resumen y la que pide el destino de fallo son la misma
        (sns,) = [s for s in sentencias if any(a.startswith("sns:") for a in _acciones(s))]
        assert _acciones(sns) == ["sns:Publish"]
        assert sns["Resource"] == "arn:aws:sns:us-east-1:191241816158:aws-media-alertas"
        # la base por Data API solo donde hay base (OS·81: dev ya no tiene)
        con_data_api = any("rds-data:ExecuteStatement" in _acciones(s) for s in sentencias)
        assert con_data_api == (nombre == "prod"), nombre
        env = fn["Properties"]["Environment"]["Variables"]
        assert "SSM_ENV_PREFIX" not in env and "COGNITO_DOMINIO" not in env
        assert env["INVITADOR_TOPICO"] == sns["Resource"]
        assert env["COGNITO_POOL_ID"] == {"Ref": "Users0A0EEA89"}


def test_fuera_de_prod_el_invitador_solo_escribe_a_la_lista_blanca(prod, dev):
    (_, fn_p), (_, fn_d) = _invitador(prod["aws-media-api"]), _invitador(dev["aws-media-api-dev"])
    env_p = fn_p["Properties"]["Environment"]["Variables"]
    env_d = fn_d["Properties"]["Environment"]["Variables"]
    assert env_p["INVITADOR_ES_PROD"] == "1" and env_p["INVITADOR_PERMITIDOS"] == ""
    assert env_p["INVITADOR_POOL_HERMANO"] == PROD.pool_cuota_compartida
    assert env_d["INVITADOR_ES_PROD"] == "0"
    assert env_d["INVITADOR_PERMITIDOS"] == ",".join(DEV.invitador_permitidos)
    assert DEV.invitador_permitidos, "sin lista blanca, el modo activo de dev no prueba nada"
    assert "INVITADOR_POOL_HERMANO" not in env_d
    assert PROD.pool_cuota_compartida and PROD.pool_cuota_compartida.startswith("us-east-1_")
    assert DEV.pool_cuota_compartida is None


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_la_invitacion_sirve_tambien_de_recordatorio(prod, dev, cual):
    """Con COGNITO_DEFAULT no hay texto por paso: el recordatorio es un RESEND
    con la MISMA plantilla. Tiene que decir que la clave dura 7 días y que la de
    este correo reemplaza a la anterior, o quien recibe el R2 intenta con la
    del R1 y no entra."""
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    plantilla = _uno(api, "AWS::Cognito::UserPool")["AdminCreateUserConfig"]["InviteMessageTemplate"]
    prefijo = "" if cual == "prod" else "[dev] "
    assert plantilla["EmailSubject"] == prefijo + "Tu acceso a Irremplazables"
    cuerpo = plantilla["EmailMessage"]
    if isinstance(cuerpo, dict):   # dev: la liga es el execute-api de su stack (Fn::Join)
        cuerpo = "".join(p if isinstance(p, str) else "<ref>" for p in cuerpo["Fn::Join"][1])
    for pedazo in ("{username}", "{####}", "cambiar la contraseña", "dura 7 días",
                   "reemplaza a la anterior", "primera carga", "Si se te vence, pide otra aquí:",
                   "/acceso</a>"):
        assert pedazo in cuerpo, pedazo
    assert "demo" not in cuerpo.lower()
    if cual == "prod":
        assert '<a href="https://irremplazables.xyz/acceso">' in cuerpo


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_el_codigo_para_resetear_sale_en_espanol(prod, dev, cual):
    """«¿Olvidaste tu contraseña?» usa la plantilla de código de verificación; la
    de fábrica dice, en inglés, que el código es de una cuenta nueva."""
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    plantilla = _uno(api, "AWS::Cognito::UserPool")["VerificationMessageTemplate"]
    prefijo = "" if cual == "prod" else "[dev] "
    assert plantilla["DefaultEmailOption"] == "CONFIRM_WITH_CODE"
    assert plantilla["EmailSubject"] == prefijo + "Tu código de Irremplazables"
    assert "{####}" in plantilla["EmailMessage"]
    assert "contraseña sigue igual" in plantilla["EmailMessage"]
    assert "new account" not in plantilla["EmailMessage"]


# --- Fase 2: la página /acceso (server/acceso.py) ----------------------------

def _la_api(template):
    fns = [(k, r) for k, r in _de_tipo(template, "AWS::Lambda::Function").items()
           if r["Properties"].get("ImageConfig", {}).get("Command") == ["server.lambda_handler.handler"]]
    assert len(fns) == 1
    return fns[0]


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_la_api_solo_toca_cognito_en_su_pool_para_el_resend_y_suspender(prod, dev, cual):
    """Tres permisos de Cognito y nada más: el RESEND de /acceso; desde las bajas de Skool
    (16 dic 2026), suspender y reactivar desde el panel (server/miembros_admin_api.py); y desde
    OS·40 (17 dic 2026), poner la contraseña y entrar con ella (server/os_entrar_api.py). Los
    tres, solo sobre SU pool."""
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    id_fn, _ = _la_api(api)
    sts = [s for s in _sentencias_de(api, id_fn)
           if any(a.startswith("cognito-idp:") for a in _acciones(s))]
    assert sorted(sorted(_acciones(s)) for s in sts) == [
        ["cognito-idp:AdminCreateUser", "cognito-idp:AdminGetUser"],
        ["cognito-idp:AdminDisableUser", "cognito-idp:AdminEnableUser",
         "cognito-idp:AdminUserGlobalSignOut"],
        ["cognito-idp:AdminInitiateAuth", "cognito-idp:AdminSetUserPassword"],
    ]
    for st in sts:
        assert st["Resource"] == {"Fn::GetAtt": ["Users0A0EEA89", "Arn"]}, (
            "solo SU pool; un cambio de id lógico aquí sería un reemplazo del pool")


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_os40_el_cliente_web_entra_con_contrasena_sin_perder_el_hosted_ui(prod, dev, cual):
    """OS·40 entra con AdminInitiateAuth (ADMIN_USER_PASSWORD_AUTH). Fijar los flujos del cliente
    quita los de fábrica que no se nombren: SRP (el Hosted UI) y refresh se quedan. El cliente es
    el MISMO (id lógico): cambiar sus flujos no lo reemplaza y el id que guarda el OS sigue igual."""
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    clientes = _de_tipo(api, "AWS::Cognito::UserPoolClient")
    assert list(clientes) == ["Usersweb57A99F0B"]
    props = clientes["Usersweb57A99F0B"]["Properties"]
    assert sorted(props["ExplicitAuthFlows"]) == [
        "ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_CUSTOM_AUTH", "ALLOW_REFRESH_TOKEN_AUTH",
        "ALLOW_USER_SRP_AUTH"]
    assert "ALLOW_USER_PASSWORD_AUTH" not in props["ExplicitAuthFlows"], (
        "la contraseña solo la ve el servidor, nunca un cliente público directo a Cognito")
    assert "GenerateSecret" not in props or props["GenerateSecret"] is False


def test_os40_el_codigo_solo_le_llega_a_todos_en_prod(prod, dev):
    """Fuera de prod el código de entrar solo sale a la lista blanca del invitador; sin ninguna
    de las dos variables no sale a nadie (pipeline/entrar.py `a_quien`)."""
    _, fn_p = _la_api(prod["aws-media-api"])
    _, fn_d = _la_api(dev["aws-media-api-dev"])
    env_p = fn_p["Properties"]["Environment"]["Variables"]
    env_d = fn_d["Properties"]["Environment"]["Variables"]
    assert env_p["ENTRAR_A_TODOS"] == "1" and "ENTRAR_PERMITIDOS" not in env_p
    assert "ENTRAR_A_TODOS" not in env_d
    assert env_d["ENTRAR_PERMITIDOS"] == ",".join(DEV.invitador_permitidos)
    assert DEV.invitador_permitidos


def _referencias(valor):
    """Los ids lógicos que nombra un trozo de plantilla (Ref y Fn::GetAtt)."""
    if isinstance(valor, dict):
        for k, v in valor.items():
            if k == "Ref" and isinstance(v, str):
                yield v
            elif k == "Fn::GetAtt":
                yield v[0] if isinstance(v, list) else v.split(".")[0]
            else:
                yield from _referencias(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from _referencias(v)


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_el_permiso_de_la_api_no_arma_un_ciclo(prod, dev, cual):
    """El pool se crea DESPUÉS de la Lambda en el código y la Lambda lleva su id en
    el entorno: el permiso va después y sobre el ARN. CloudFormation rechaza un ciclo
    hasta el deploy; aquí se ve antes."""
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    recursos = api["Resources"]
    grafo = {k: {d for d in set(_referencias(r)) | set(r.get("DependsOn", [])) if d in recursos}
             for k, r in recursos.items()}
    visto, en_curso = set(), set()

    def recorre(n):
        assert n not in en_curso, f"ciclo en la plantilla, pasa por {n}"
        if n in visto:
            return
        en_curso.add(n)
        for d in grafo[n]:
            recorre(d)
        en_curso.discard(n)
        visto.add(n)
    for n in grafo:
        recorre(n)
    # y el pool no depende de nada de la API: nada de esto lo reemplaza
    id_fn, _ = _la_api(api)
    assert id_fn not in grafo["Users0A0EEA89"]


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_acceso_tiene_su_throttling_tambien_en_prod(prod, dev, cual):
    """route_settings solo se asignaba con e.publico, y en prod e.publico es falso.
    Lo que pase del límite recibe 429 de API Gateway sin tocar la Lambda ni la base."""
    api, entorno = (prod["aws-media-api"], PROD) if cual == "prod" else (dev["aws-media-api-dev"], DEV)
    assert entorno.throttle_acceso == (1, 3)
    clave = "POST /api/acceso/{proxy+}"
    rutas = _de_tipo(api, "AWS::ApiGatewayV2::Route")
    (id_ruta, ruta), = {k: r for k, r in rutas.items() if r["Properties"]["RouteKey"] == clave}.items()
    default = next(r for r in rutas.values() if r["Properties"]["RouteKey"] == "$default")
    assert ruta["Properties"]["Target"] == default["Properties"]["Target"], "misma Lambda"
    (etapa,) = _etapas(api)
    assert etapa["Properties"]["RouteSettings"][clave] == {
        "ThrottlingRateLimit": 1, "ThrottlingBurstLimit": 3}
    assert id_ruta in etapa["DependsOn"], "la etapa nombra la ruta por su clave"


def test_acceso_no_pisa_el_throttling_publico_de_dev(dev):
    api = dev["aws-media-api-dev"]
    (etapa,) = _etapas(api)
    assert set(etapa["Properties"]["RouteSettings"]) == {
        "ANY /api/publico/{proxy+}", "POST /api/acceso/{proxy+}"}
    rutas = _de_tipo(api, "AWS::ApiGatewayV2::Route")
    for k, r in rutas.items():
        if r["Properties"]["RouteKey"] != "$default":
            assert k in etapa["DependsOn"], r["Properties"]["RouteKey"]



# ---------------------------------------------------------------------------
# Migración a DynamoDB (M1): las 5 tablas del OS (docs/os-v4/MIGRACION-DYNAMO.md)

def _tablas(template):
    return {r["Properties"]["TableName"]: r for r in _de_tipo(template, "AWS::DynamoDB::Table").values()}


def _llaves_de_tablas_py():
    """Lo que `pipeline/dynamo/tablas.py` dice (el mismo archivo con el que las pruebas
    crean las tablas en el DynamoDB falso)."""
    sys.path.insert(0, str(RAIZ))
    from pipeline.dynamo import tablas
    return tablas


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_las_cinco_tablas_con_las_llaves_e_indices_de_tablas_py(prod, dev, cual):
    template = prod["aws-media-os"] if cual == "prod" else dev["aws-media-os-dev"]
    e = PROD if cual == "prod" else DEV
    tablas = _llaves_de_tablas_py()
    reales = _tablas(template)
    assert set(reales) == {f"{e.tablas_os}-{n}" for n in tablas.TABLAS}
    for nombre, definicion in tablas.TABLAS.items():
        props = reales[f"{e.tablas_os}-{nombre}"]["Properties"]
        esperado = tablas.definicion_create_table(e.tablas_os, nombre)
        assert props["KeySchema"] == esperado["KeySchema"], nombre
        assert sorted(props["AttributeDefinitions"], key=lambda a: a["AttributeName"]) == \
            esperado["AttributeDefinitions"], nombre
        indices = {g["IndexName"]: g["KeySchema"] for g in props.get("GlobalSecondaryIndexes", [])}
        assert indices == {g["IndexName"]: g["KeySchema"]
                           for g in esperado.get("GlobalSecondaryIndexes", [])}, nombre
        assert props["BillingMode"] == "PAY_PER_REQUEST", "bajo demanda: sin piso"
        assert props["TableClass"] == "STANDARD"
        assert props["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": True}
        if definicion["ttl"]:
            assert props["TimeToLiveSpecification"] == {"AttributeName": definicion["ttl"],
                                                        "Enabled": True}
        else:
            assert "TimeToLiveSpecification" not in props


def test_las_tablas_de_prod_no_se_borran_y_las_de_dev_si(prod, dev):
    for t in _tablas(prod["aws-media-os"]).values():
        assert t["Properties"]["DeletionProtectionEnabled"] is True
        assert t["DeletionPolicy"] == "Retain" and t["UpdateReplacePolicy"] == "Retain"
    for t in _tablas(dev["aws-media-os-dev"]).values():
        assert t["Properties"].get("DeletionProtectionEnabled") in (None, False)
        assert t["DeletionPolicy"] == "Delete"


def test_el_stack_de_tablas_no_se_amarra_a_otros_stacks(prod, dev):
    """Sin exports ni imports: el API recibe el prefijo y los permisos por nombre, así
    que este stack se despliega o se tira sin arrastrar a nadie."""
    import json
    for template in (prod["aws-media-os"], dev["aws-media-os-dev"]):
        assert "Fn::ImportValue" not in json.dumps(template)
        assert all("Export" not in o for o in template.get("Outputs", {}).values())
    for nombre, template in {**prod, **dev}.items():
        texto = json.dumps(template)
        assert '"aws-media-os:' not in texto and '"aws-media-os-dev:' not in texto, (
            f"{nombre} importa algo del stack de tablas")


@pytest.mark.parametrize("cual", ["prod", "dev"])
def test_la_api_y_el_invitador_alcanzan_solo_las_tablas_de_su_entorno(prod, dev, cual):
    import json
    api = prod["aws-media-api"] if cual == "prod" else dev["aws-media-api-dev"]
    propio, ajeno = (PROD, DEV) if cual == "prod" else (DEV, PROD)
    tablas = _llaves_de_tablas_py()
    for id_fn, fn in (_la_api(api), _invitador(api)):
        env = fn["Properties"]["Environment"]["Variables"]
        assert env["OS_TABLAS"] == propio.tablas_os
        (st,) = [s for s in _sentencias_de(api, id_fn)
                 if any(a.startswith("dynamodb:") for a in _acciones(s))]
        assert not any(a in _acciones(st) for a in (
            "dynamodb:DeleteTable", "dynamodb:CreateTable", "dynamodb:UpdateTable", "dynamodb:*"))
        recursos = st["Resource"]
        esperados = []
        for n in tablas.TABLAS:
            base = f"arn:aws:dynamodb:us-east-1:191241816158:table/{propio.tablas_os}-{n}"
            esperados += [base, f"{base}/index/*"]
        assert sorted(recursos) == sorted(esperados)
        texto = json.dumps(recursos)
        assert "*:table/" not in texto and f"table/{propio.tablas_os}-*" not in texto, (
            "nada de comodín en el prefijo: el de prod alcanzaría las de dev")
        assert f"table/{ajeno.tablas_os}-" not in texto.replace(f"table/{propio.tablas_os}-", "")


def test_el_cambio_a_dynamo_esta_encendido_en_dev_y_en_prod(prod, dev):
    """M4 (dev) y M5 (prod) son cambiar `os_dynamo` a True con su deploy. Dev cambió el 7 dic
    2026 (su copia cuadró); prod el 16 dic (M5, OS·72). El deploy de prod va DESPUÉS de su
    copia: encenderlo antes deja a todos con el estado vacío. Cada entorno, sus tablas."""
    assert DEV.os_dynamo is True
    assert PROD.os_dynamo is True
    for template, prefijo in ((dev["aws-media-api-dev"], "aws-media-os-dev"),
                              (prod["aws-media-api"], "aws-media-os")):
        for _, fn in (_la_api(template), _invitador(template)):
            variables = fn["Properties"]["Environment"]["Variables"]
            assert variables["OS_BACKEND"] == "dynamo"
            assert variables["OS_TABLAS"] == prefijo


def test_m5_en_prod_solo_mueve_el_os(prod):
    """M5 mueve lo del OS y nada más: en prod el editor, los créditos y MIX siguen en Aurora.
    El API y el invitador conservan la base (STATE_BACKEND=postgres, sus ARN) y los créditos
    (CREDITOS_BACKEND=postgres), y en jobs solo el worker de Grabaciones (del OS, encendido en
    prod el 21 dic 2026) recibe OS_BACKEND."""
    assert PROD.aurora and PROD.app_vieja and PROD.creditos
    for _, fn in (_la_api(prod["aws-media-api"]), _invitador(prod["aws-media-api"])):
        variables = fn["Properties"]["Environment"]["Variables"]
        assert variables["STATE_BACKEND"] == "postgres"
        assert "DB_CLUSTER_ARN" in variables and "DB_SECRET_ARN" in variables
        assert variables.get("APP_VIEJA") != "apagada" and variables.get("CREDITOS") != "apagados"
    for k, v in _variables(prod["aws-media-jobs"]).items():
        if not k.startswith(("WorkerGrabaciones", "WorkerSkoolFotos")):
            assert "OS_BACKEND" not in v, k


# --- G3 · Grabaciones: cola y worker propios (dev, y prod desde el 21 dic 2026) ---

def _worker_grabaciones(template):
    return [(k, r) for k, r in _de_tipo(template, "AWS::Lambda::Function").items()
            if r["Properties"].get("ImageConfig", {}).get("Command") == ["worker.grabaciones.handler"]]


def test_grabaciones_en_dev_y_en_prod():
    assert PROD.grabaciones is True and PROD.os_dynamo and PROD.tablas_os
    assert DEV.grabaciones is True and DEV.os_dynamo and DEV.tablas_os


def test_prod_tiene_cola_y_worker_de_grabaciones_con_lo_suyo(prod):
    """El worker de prod lee y escribe SOLO lo de prod: sus tablas, sus claves y su índice."""
    import json
    jobs = prod["aws-media-jobs"]
    (_, worker), = _worker_grabaciones(jobs)
    env = worker["Properties"]["Environment"]["Variables"]
    assert env["OS_TABLAS"] == PROD.tablas_os and env["SSM_ENV_PREFIX"] == PROD.ssm_env
    assert env["PINECONE_INDICE"] == "aula-v1"
    assert "APP_VIEJA" not in env and "DB_CLUSTER_ARN" not in env
    rol = worker["Properties"]["Role"]["Fn::GetAtt"][0]
    texto = json.dumps([r for r in _de_tipo(jobs, "AWS::IAM::Policy").values()
                        if {"Ref": rol} in r["Properties"]["Roles"]])
    assert ":table/aws-media-os-" in texto and "aws-media-os-dev" not in texto
    assert DEV.ssm_env not in texto and "rds-data" not in texto
    for nombre in ("aws-media-db", "aws-media-media", "aws-media-os"):
        assert not _worker_grabaciones(prod[nombre]), nombre


def test_dev_tiene_cola_y_worker_de_grabaciones(dev):
    jobs = dev["aws-media-jobs-dev"]
    (id_worker, worker), = _worker_grabaciones(jobs)
    props = worker["Properties"]
    assert props["Timeout"] == 900 and props["EphemeralStorage"]["Size"] == 10240
    env = props["Environment"]["Variables"]
    assert env["OS_BACKEND"] == "dynamo" and env["OS_TABLAS"] == DEV.tablas_os
    assert env["SSM_ENV_PREFIX"] == DEV.ssm_env
    assert env["PINECONE_INDICE"] == "aula-dev"
    assert "APP_VIEJA" not in env, "es del OS: no toca la app vieja"
    for ajena in ("DB_CLUSTER_ARN", "SSM_USUARIOS_PREFIX", "JOBS_QUEUE_URL", "CREDITOS_BACKEND"):
        assert ajena not in env, ajena
    colas = _de_tipo(jobs, "AWS::SQS::Queue")
    cola = next(k for k in colas if k.startswith("Grabaciones") and "Dlq" not in k)
    assert colas[cola]["Properties"]["VisibilityTimeout"] > 900, "no reentrega antes del corte"
    assert env["GRABACIONES_COLA_URL"] == {"Ref": cola}
    fuentes = [r["Properties"] for r in _de_tipo(jobs, "AWS::Lambda::EventSourceMapping").values()
               if r["Properties"]["FunctionName"] == {"Ref": id_worker}]
    assert len(fuentes) == 1 and fuentes[0]["EventSourceArn"] == {"Fn::GetAtt": [cola, "Arn"]}
    assert fuentes[0]["ScalingConfig"]["MaximumConcurrency"] == 2


def test_worker_de_grabaciones_con_los_permisos_justos(dev):
    import json
    jobs = dev["aws-media-jobs-dev"]
    (_, worker), = _worker_grabaciones(jobs)
    rol = worker["Properties"]["Role"]["Fn::GetAtt"][0]
    texto = json.dumps([r for r in _de_tipo(jobs, "AWS::IAM::Policy").values()
                        if {"Ref": rol} in r["Properties"]["Roles"]])
    assert "clases/*" in texto and "s3:DeleteObject" not in texto
    assert DEV.ssm_usuarios not in texto and "rds-data" not in texto
    assert DEV.ssm_env in texto
    assert "aws-media-os-dev" in texto and ":table/aws-media-os-clases" not in texto


def test_solo_el_api_recibe_la_cola_de_grabaciones(dev, prod):
    for api in (_variables(dev["aws-media-api-dev"]), _variables(prod["aws-media-api"])):
        con_cola = [k for k, v in api.items() if "GRABACIONES_COLA_URL" in v]
        assert con_cola and all(k.startswith("Api") for k in con_cola)


def test_dev_y_prod_usan_indices_de_pinecone_distintos(dev, prod):
    """Misma clave de Pinecone en los dos (21 dic 2026): el índice es lo que los separa."""
    from pipeline import buscador_pinecone as bp
    assert PROD.pinecone_indice == bp.INDICE and DEV.pinecone_indice == bp.INDICE_DEV
    assert bp.INDICE != bp.INDICE_DEV
    for template, indice in ((prod["aws-media-api"], bp.INDICE), (dev["aws-media-api-dev"], bp.INDICE_DEV)):
        apis = [v for k, v in _variables(template).items() if k.startswith("Api")]
        assert apis and all(v["PINECONE_INDICE"] == indice for v in apis)


# --- Fotos de Skool: cola y worker propios, solo en dev (docs/os-v4/SKOOL-FOTOS.md) ---

def _worker_fotos(template):
    return [(k, r) for k, r in _de_tipo(template, "AWS::Lambda::Function").items()
            if r["Properties"].get("ImageConfig", {}).get("Command") == ["worker.skool_fotos.handler"]]


def test_las_fotos_de_skool_estan_apagadas_en_prod(prod):
    """El buscador es público: prod espera al aviso de privacidad. Encenderlo rompe este test."""
    import json
    assert PROD.skool_fotos is False and DEV.skool_fotos is True
    for nombre, template in prod.items():
        assert not _worker_fotos(template), nombre
        texto = json.dumps(template)
        for rastro in ("SKOOL_FOTOS_COLA_URL", "FOTOS_BUSCADOR", "SkoolFotos", "/media-ivenaccip/skool"):
            assert rastro not in texto, (nombre, rastro)


def test_dev_tiene_el_servicio_de_fotos_con_los_permisos_justos(dev):
    import json
    jobs = dev["aws-media-jobs-dev"]
    (id_worker, worker), = _worker_fotos(jobs)
    env = worker["Properties"]["Environment"]["Variables"]
    assert env["OS_TABLAS"] == DEV.tablas_os and env["OS_BACKEND"] == "dynamo"
    assert env["SSM_SKOOL_SESION"] == "/media-ivenaccip-dev/skool/auth_token"
    assert "SSM_ENV_PREFIX" not in env, "no carga las claves de la plataforma"
    rol = worker["Properties"]["Role"]["Fn::GetAtt"][0]
    texto = json.dumps([r for r in _de_tipo(jobs, "AWS::IAM::Policy").values()
                        if {"Ref": rol} in r["Properties"]["Roles"]])
    assert "miembros/*" in texto and "/media-ivenaccip-dev/skool/auth_token" in texto
    assert "aws-media-os-dev-miembros" in texto and "aws-media-os-dev-sistema" in texto
    for ajeno in (DEV.ssm_env, DEV.ssm_usuarios, "clases", "actividad", "s3:DeleteObject",
                  "s3:GetObject", "DeleteItem", "rds-data"):
        assert ajeno not in texto, ajeno
    fuentes = [r["Properties"] for r in _de_tipo(jobs, "AWS::Lambda::EventSourceMapping").values()
               if r["Properties"]["FunctionName"] == {"Ref": id_worker}]
    assert len(fuentes) == 1 and fuentes[0]["ScalingConfig"]["MaximumConcurrency"] == 2


def test_nadie_mas_puede_leer_la_sesion_de_skool(dev):
    import json
    dueños = []
    for nombre, template in dev.items():
        for clave, politica in _de_tipo(template, "AWS::IAM::Policy").items():
            if "/skool/auth_token" in json.dumps(politica):
                dueños.append((nombre, clave))
    assert len(dueños) == 1 and dueños[0][1].startswith("WorkerSkoolFotos")


def test_solo_el_api_encola_fotos_y_las_ensena(dev):
    con = {k: v for k, v in _variables(dev["aws-media-api-dev"]).items() if "SKOOL_FOTOS_COLA_URL" in v}
    assert con and all(k.startswith("Api") and v["FOTOS_BUSCADOR"] == "1" for k, v in con.items())


def test_fotos_sin_donde_guardar_la_sesion_no_se_arma():
    import dataclasses
    with pytest.raises(ValueError, match="skool_fotos"):
        dataclasses.replace(DEV, ssm_skool=None)
