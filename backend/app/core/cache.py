"""缓存层：只缓存"检索结果"，不缓存最终回复（contract C-11）。

理由：自由对话里精确匹配回复的命中率接近零，缓存回复会造出评测集自嗨的假收益；
而同一句话的 embedding + Top-K 是确定性产物，缓存它既省时又省 embedding 调用费。
摘要缓存由 memory 的 summaries 表天然承担，不重复造。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from .rag import ChunkHit, Retrieval, Retriever

SCHEMA = """
CREATE TABLE IF NOT EXISTS retrieval_cache (
    cache_key  TEXT PRIMARY KEY,
    npc_id     TEXT NOT NULL,
    query      TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _normalize(query: str) -> str:
    return " ".join((query or "").split()).lower()


def _key(npc_id: str, query: str) -> str:
    raw = f"{npc_id}|{_normalize(query)}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


class CachedRetriever:
    def __init__(self, retriever: Retriever, conn: sqlite3.Connection) -> None:
        self.retriever = retriever
        self.conn = conn
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self.hits = 0
        self.misses = 0

    def retrieve(self, query: str, npc_id: str) -> Retrieval:
        key = _key(npc_id, query)
        row = self.conn.execute(
            "SELECT payload FROM retrieval_cache WHERE cache_key=?", (key,)
        ).fetchone()
        if row is not None:
            self.hits += 1
            payload = json.loads(row[0])
            hits = [ChunkHit(**item) for item in payload["hits"]]
            return Retrieval(
                query=query,
                hits=hits,
                threshold=self.retriever.threshold,
                cached=True,
            )

        self.misses += 1
        result = self.retriever.retrieve(query, npc_id)
        payload = json.dumps(
            {"hits": [hit.__dict__ for hit in result.hits]}, ensure_ascii=False
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO retrieval_cache (cache_key, npc_id, query, payload, created_at) "
            "VALUES (?,?,?,?,?)",
            (
                key,
                npc_id,
                query,
                payload,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()
        return result

    @property
    def stats(self) -> dict[str, int]:
        total = self.hits + self.misses
        rate = (self.hits / total) if total else 0.0
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(rate, 3),
        }

    def clear(self) -> None:
        self.conn.execute("DELETE FROM retrieval_cache")
        self.conn.commit()
