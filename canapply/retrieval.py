"""Find the most useful chunks with keyword search, meaning search, or both."""
import hashlib
import re
from typing import Literal

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from rank_bm25 import BM25Plus

from .jobs import Chunk

Method = Literal["keyword", "vector", "hybrid"]
RRF_K = 60  # The usual constant for reciprocal rank fusion.
POOL = 20  # How many results each search gives to the fusion step.
STOPWORDS = set("""
a an and are at be can do does for from how i in is it my of on or the there this to what
when where which who will with you your
""".split())


def tokenize(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOPWORDS]


class Retriever:
    def __init__(self, chunks: list[Chunk], db_path: str | None = None, embedder=None):
        self.chunks = {chunk.id: chunk for chunk in chunks}
        self._ids = list(self.chunks)
        self._tokens = [tokenize(chunk.search_text) for chunk in chunks]
        self._bm25 = BM25Plus(self._tokens)

        # The collection name changes when the posts change, so old vectors are never reused.
        content = "\n".join(f"{chunk.id}|{chunk.search_text}" for chunk in chunks)
        name = "jobs-" + hashlib.sha256(content.encode()).hexdigest()[:16]
        client = chromadb.PersistentClient(db_path) if db_path else chromadb.EphemeralClient()
        self._vectors = client.get_or_create_collection(
            name, embedding_function=embedder or DefaultEmbeddingFunction(),
            configuration={"hnsw": {"space": "cosine"}})
        if self._vectors.count() != len(chunks):
            self._vectors.upsert(ids=self._ids, documents=[chunk.search_text for chunk in chunks],
                                 metadatas=[{"job_id": chunk.job_id} for chunk in chunks])

    def _keyword(self, question: str, job_id: str | None) -> list[str]:
        words = tokenize(question)
        scores = self._bm25.get_scores(words)
        found = [(score, chunk_id) for score, chunk_id, tokens in zip(scores, self._ids, self._tokens)
                 if set(words) & set(tokens) and (job_id is None or self.chunks[chunk_id].job_id == job_id)]
        return [chunk_id for _, chunk_id in sorted(found, key=lambda item: -item[0])[:POOL]]

    def _vector(self, question: str, job_id: str | None) -> list[str]:
        where = {"job_id": job_id} if job_id else None
        count = min(POOL, len(self._ids))
        return self._vectors.query(query_texts=[question], n_results=count, where=where)["ids"][0]

    def search(self, question: str, k: int = 4, job_id: str | None = None, method: Method = "vector") -> list[Chunk]:
        rankings = []
        if method in ("keyword", "hybrid"):
            rankings.append(self._keyword(question, job_id))
        if method in ("vector", "hybrid"):
            rankings.append(self._vector(question, job_id))
        scores: dict[str, float] = {}
        for ranking in rankings:
            for rank, chunk_id in enumerate(ranking, start=1):
                scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RRF_K + rank)
        return [self.chunks[chunk_id] for chunk_id in sorted(scores, key=scores.get, reverse=True)[:k]]
