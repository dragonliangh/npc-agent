from __future__ import annotations

from app.core.cache import CachedRetriever
from app.core.rag import ChunkHit, Retriever


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed(self, texts, *, kind="passage"):
        self.calls += 1
        return [[1.0, 0.0] for _ in texts]


class FakeStore:
    def __init__(self, hits):
        self._hits = hits
        self.queries = 0

    def query(self, embedding, *, n_results, npc_scope):
        self.queries += 1
        return list(self._hits)[:n_results]


def _hits():
    return [
        ChunkHit("g02", "水帘洞在瀑布之后", 0.71, "geography", "水帘洞"),
        ChunkHit("g08", "五行山", 0.55, "geography", "五行山"),
        ChunkHit("i01", "金箍棒", 0.41, "item", "金箍棒"),
        ChunkHit("x99", "低分", 0.10, "item", "低分"),
    ]


def test_retriever_returns_sorted_top_k():
    retriever = Retriever(FakeStore(_hits()), FakeEmbedder(), top_k=3)
    result = retriever.retrieve("水帘洞在哪", "sunwukong")
    assert [h.chunk_id for h in result.hits] == ["g02", "g08", "i01"]
    assert result.max_score == 0.71


def test_cache_second_call_hits(conn):
    embedder = FakeEmbedder()
    store = FakeStore(_hits())
    cached = CachedRetriever(Retriever(store, embedder, top_k=3), conn)

    first = cached.retrieve("水帘洞在哪", "sunwukong")
    second = cached.retrieve("  水帘洞在哪  ", "sunwukong")  # 归一化后同 key

    assert first.cached is False
    assert second.cached is True
    assert store.queries == 1  # 第二次没打向量库
    assert embedder.calls == 1
    assert cached.stats["hits"] == 1
    assert cached.stats["hit_rate"] == 0.5


def test_prompt_block_shape():
    retriever = Retriever(FakeStore(_hits()), FakeEmbedder(), top_k=2)
    block = retriever.retrieve("q", "sunwukong").as_prompt_block()
    assert block.startswith("1. [geography]")
    assert "无相关资料" in Retriever(FakeStore([]), FakeEmbedder()).retrieve("q", "npc").as_prompt_block()
