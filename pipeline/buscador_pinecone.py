"""Motor Pinecone del buscador del Aula. El ÚNICO archivo que importa `pinecone`.

Escrito contra el SDK fijado en requirements.txt (pinecone 10.3.0), que trae dos
formas de índice con embedding integrado: la «legacy» (`create_for_model` +
`upsert_records`) y la vigente, un índice con esquema. Se usa la vigente:

- Índice `aula-v1` en AWS us-east-1 (la región de la infra), con un solo campo
  declarado: `texto`, que Pinecone embebe con `llama-text-embed-v2` al subir y
  con el mismo modelo al buscar. El resto de los campos del registro son
  metadatos filtrables sin declararlos. El modelo no se puede cambiar después:
  un modelo nuevo es `aula-v2` y volver a subir (los transcripts se guardan).
- Namespace `clases`: no hay datos por persona que separar.
- Rerank con `bge-reranker-v2-m3` (multilingüe; el que da el plan gratis) en una
  segunda llamada, porque la búsqueda de documentos no lo trae integrado.

La clave sale de `PINECONE_API_KEY` y decide el proyecto: una por entorno.
"""
from __future__ import annotations

import os
from dataclasses import replace

from pipeline.buscador import Hallazgo

INDICE = "aula-v1"          # el de prod (infra/entornos.py `pinecone_indice`)
INDICE_DEV = "aula-dev"     # el de dev, desde el 21 dic 2026: misma clave, otro índice
NAMESPACE = "clases"
CAMPO = "texto"
MODELO_EMBED = "llama-text-embed-v2"
MODELO_RERANK = "bge-reranker-v2-m3"
DESPLIEGUE = {"deployment_type": "managed", "cloud": "aws", "region": "us-east-1"}
CAMPOS_DEVUELTOS = ["texto", "leccion_id", "inicio_s", "fin_s"]
LOTE_SUBIDA = 50
LOTE_BORRADO = 1000
ESPERA_CREAR_S = 300


class ErrorPinecone(RuntimeError):
    pass


def esquema() -> dict:
    from pinecone.schema_builder import SchemaBuilder
    return SchemaBuilder().add_string_field(CAMPO, embed={"model": MODELO_EMBED}).build()


def indice_del_entorno() -> str:
    """El índice de este entorno: PINECONE_INDICE (el CDK la pone en el API y el worker) o el de prod."""
    return (os.getenv("PINECONE_INDICE") or "").strip() or INDICE


class BuscadorPinecone:
    def __init__(self, clave: str, *, indice: str | None = None, pc=None):
        if pc is None:
            from pinecone import Pinecone
            pc = Pinecone(api_key=clave)
        self.pc = pc
        self.nombre = indice or indice_del_entorno()
        self._idx = None
        self.uso = {"read_units": 0, "embed_tokens": 0, "rerank_units": 0}

    def crear_indice(self):
        """Crea el índice si no existe y espera a que esté listo. Idempotente."""
        if self.pc.indexes.exists(self.nombre):
            return self.pc.indexes.describe(self.nombre)
        return self.pc.indexes.create(name=self.nombre, schema=esquema(), deployment=DESPLIEGUE,
                                      tags={"uso": "aula"}, timeout=ESPERA_CREAR_S)

    def describir(self):
        return self.pc.indexes.describe(self.nombre)

    def _indice(self):
        if self._idx is None:
            self._idx = self.pc.index(name=self.nombre)
        return self._idx

    def subir(self, registros: list[dict]) -> int:
        if not registros:
            return 0
        r = self._indice().documents.batch_upsert(namespace=NAMESPACE, documents=registros,
                                                  batch_size=LOTE_SUBIDA, show_progress=False)
        if r.failed_item_count:
            raise ErrorPinecone(f"{r.failed_item_count} de {r.total_item_count} registros no "
                                f"subieron: {list(r.errors)[:3]}")
        return r.successful_item_count

    def listar_ids(self, prefijo: str) -> list[str]:
        return [d.id for d in self._indice().documents.list(namespace=NAMESPACE, prefix=prefijo)]

    def borrar(self, ids: list[str]) -> None:
        for i in range(0, len(ids), LOTE_BORRADO):
            self._indice().documents.delete(namespace=NAMESPACE, ids=ids[i:i + LOTE_BORRADO])

    def buscar(self, consulta: str, *, lecciones: list[str], k: int = 20,
               rerank: int | None = 8) -> list[Hallazgo]:
        from pinecone.models.documents.score_by import EmbedQuery
        resp = self._indice().documents.search(
            namespace=NAMESPACE, score_by=[EmbedQuery(field=CAMPO, query=consulta)], top_k=k,
            include_fields=CAMPOS_DEVUELTOS, filter={"leccion_id": {"$in": list(lecciones)}})
        if resp.usage is not None:
            self.uso["read_units"] += resp.usage.read_units or 0
            self.uso["embed_tokens"] += resp.usage.embed_total_tokens or 0
        hallazgos = [Hallazgo(d.id, d.get("leccion_id"), float(d.score or 0.0), d.get("inicio_s"),
                              d.get("fin_s"), d.get("texto") or "")
                     for d in resp.matches]
        if not rerank or not hallazgos:
            return hallazgos
        rr = self.pc.inference.rerank(model=MODELO_RERANK, query=consulta,
                                      documents=[h.texto for h in hallazgos],
                                      top_n=min(rerank, len(hallazgos)), return_documents=False)
        if getattr(rr, "usage", None) is not None:
            self.uso["rerank_units"] += rr.usage.rerank_units or 0
        return [replace(hallazgos[x.index], puntaje=float(x.score)) for x in rr.data]
