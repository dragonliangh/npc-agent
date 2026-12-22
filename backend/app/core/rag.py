"""RAG 检索：bge-m3 向量 + Chroma（纯 CPU），Top-3。

core 只依赖 Protocol（Embedder / ChunkStore），真实实现在 infra/，测试可注入 Fake。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str], *, kind: str = "passage") -> list[list[float]]: ...


class ChunkStore(Protocol):
    def query(
        self, embedding: list[float], *, n_results: int, npc_scope: str
    ) -> list["ChunkHit"]: ...


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: str
    text: str
    score: float  # 余弦相似度，1 - distance，越大越相关
    category: str = ""
    title: str = ""


@dataclass
class Retrieval:
    query: str
    hits: list[ChunkHit] = field(default_factory=list)
    threshold: float | None = None
    cached: bool = False

    @property
    def max_score(self) -> float | None:
        return self.hits[0].score if self.hits else None

    def as_prompt_block(self) -> str:
        """检索结果进 prompt 的形态：只给编号 + 正文，控制 token 体积。"""
        if not self.hits:
            return "（无相关资料）"
        lines = []
        for i, hit in enumerate(self.hits, 1):
            lines.append(f"{i}. [{hit.category}] {hit.text}")
        return "\n".join(lines)


class Retriever:
    def __init__(
        self,
        store: ChunkStore,
        embedder: Embedder,
        *,
        top_k: int = 3,
        threshold: float | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.top_k = top_k
        self.threshold = threshold

    def retrieve(self, query: str, npc_id: str) -> Retrieval:
        vector = self.embedder.embed([query], kind="query")[0]
        hits = self.store.query(vector, n_results=self.top_k, npc_scope=npc_id)
        hits.sort(key=lambda h: h.score, reverse=True)
        return Retrieval(query=query, hits=hits[: self.top_k], threshold=self.threshold)
