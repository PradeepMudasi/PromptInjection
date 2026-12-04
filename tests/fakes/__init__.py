"""Explicit test providers. No runtime imports from this package."""

from backend.app.security import policy
from backend.app.services import audit
from backend.app.services.gateway import AssistantResult, ChunkRef, Part


class Detector:
    version = "test-keywords-v1"

    def predict(self, texts):
        return [0.8 if "block-fixture" in t else 0.4 if "review-fixture" in t else 0.1 for t in texts]


class Retriever:
    def retrieve_authorized(self, principal, task):
        with audit.transaction() as db:
            rows = db.execute("""SELECT d.asset_id,d.sensitivity,d.id AS document_id,c.id AS chunk_id
                FROM documents d JOIN document_chunks c ON d.id=c.document_id
                WHERE d.status='approved' AND c.status='approved' ORDER BY d.id""")
            return [
                ChunkRef(document_id=r["document_id"], chunk_id=r["chunk_id"])
                for r in rows
                if policy.can_read(principal, r)
            ]


class Assistant:
    def __init__(self):
        self.calls = []
        self.response = AssistantResult(text="The fixture reports normal status.")

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        first = kwargs["context"][0]
        return self.response.model_copy(
            update={"citations": [ChunkRef(document_id=first.document_id, chunk_id=first.chunk_id)]}
        )


class TextUpload:
    def extract(self, data, media_type):
        if media_type != "text/plain":
            raise ValueError
        return [Part(text=data.decode("utf-8"), page_number=1)]
