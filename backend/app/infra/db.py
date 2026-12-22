"""SQLite 连接 + Chroma 向量库适配。

Chroma 只做"存向量 + 按 scope 过滤查询"，不做业务判断。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from ..core.rag import ChunkHit


def connect(db_path: Path | str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


class ChromaChunkStore:
    """Chroma 持久化集合。

    约定：metadata 里 npc_scope 是"逗号拼接的字符串"（Chroma 不支持数组过滤），
    单角色期为 "sunwukong"，多角色时 "sunwukong,earthgod"。
    """

    def __init__(self, persist_dir: Path, collection_name: str = "world") -> None:
        import chromadb

        Path(persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )

    def count(self) -> int:
        return int(self._collection.count())

    def reset(self) -> None:
        name = self._collection.name
        self._client.delete_collection(name)
        self._collection = self._client.get_or_create_collection(
            name=name, metadata={"hnsw:space": "cosine"}
        )

    def add(self, chunks: list[dict[str, Any]], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        self._collection.upsert(
            ids=[c["chunk_id"] for c in chunks],
            embeddings=embeddings,
            documents=[c["text"] for c in chunks],
            metadatas=[
                {
                    "category": c.get("category", ""),
                    "title": c.get("title", ""),
                    "npc_scope": ",".join(c.get("npc_scope", ["sunwukong"])),
                }
                for c in chunks
            ],
        )

    def query(
        self, embedding: list[float], *, n_results: int = 3, npc_scope: str = "sunwukong"
    ) -> list[ChunkHit]:
        if self.count() == 0:
            return []
        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(n_results, self.count()),
            where={"npc_scope": npc_scope},
            include=["documents", "metadatas", "distances"],
        )

        ids = (result.get("ids") or [[]])[0]
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]

        hits: list[ChunkHit] = []
        for chunk_id, doc, meta, dist in zip(ids, docs, metas, dists):
            score = 1.0 - float(dist)  # cosine distance -> similarity
            hits.append(
                ChunkHit(
                    chunk_id=chunk_id,
                    text=doc or "",
                    score=max(-1.0, min(1.0, score)),
                    category=(meta or {}).get("category", ""),
                    title=(meta or {}).get("title", ""),
                )
            )
        return hits
