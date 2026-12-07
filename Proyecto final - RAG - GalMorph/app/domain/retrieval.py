"""Single-pass semantic retrieval through existing ports."""
from contracts.backend_ports import Embedder, RetrievalResult, VectorStore


class RetrievalEngine:
    def __init__(self, embedder: Embedder, store: VectorStore):
        self.embedder = embedder
        self.store = store

    def retrieve(self, query: str, top_k: int) -> RetrievalResult:
        vector = self.embedder.embed_query(query)
        evidence = self.store.search(vector, top_k)
        return RetrievalResult(query, vector, evidence)
