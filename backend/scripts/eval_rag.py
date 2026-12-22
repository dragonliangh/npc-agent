"""Top-3 召回评测（不需要对话模型，只花 embedding 的钱）。

用法：python scripts/eval_rag.py
验收：8 条召回样本中 ≥ 80% 的 Top-3 命中预期知识块。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.core.rag import Retriever  # noqa: E402
from app.infra.db import ChromaChunkStore  # noqa: E402
from app.infra.embedder import SiliconFlowEmbedder  # noqa: E402

ACCEPT = 0.80


def main() -> int:
    settings = Settings.load()
    if not settings.embed_api_key:
        raise SystemExit("缺少 SILICONFLOW_API_KEY")

    tests = json.loads(
        (BACKEND / "data" / "tests" / "questions.json").read_text(encoding="utf-8")
    )["questions"]
    positives = [q for q in tests if q["dimension"] == "recall"]

    embedder = SiliconFlowEmbedder(
        api_key=settings.embed_api_key,
        base_url=settings.embed_base_url,
        model=settings.embed_model,
    )
    store = ChromaChunkStore(settings.chroma_dir)
    if store.count() == 0:
        raise SystemExit("向量库为空，请先运行 scripts/ingest.py")

    retriever = Retriever(store, embedder, top_k=settings.top_k)

    hits = 0
    for q in positives:
        result = retriever.retrieve(q["question"], settings.default_npc_id)
        got = [h.chunk_id for h in result.hits]
        ok = any(cid in q["expect_chunk_ids"] for cid in got)
        hits += int(ok)
        print(
            f"{'✓' if ok else '✗'} {q['id']} 期望{q['expect_chunk_ids']} 实得{got} "
            f"score={result.hits[0].score if result.hits else None}"
        )

    recall = hits / len(positives) if positives else 0
    print(f"\nTop-3 召回率 = {recall:.1%}（{hits}/{len(positives)}），验收线 {ACCEPT:.0%}")
    embedder.close()
    return 0 if recall >= ACCEPT else 1


if __name__ == "__main__":
    raise SystemExit(main())
