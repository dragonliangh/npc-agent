"""知识块入库：校验 → 去重 → embedding → Chroma。

用法（在 backend 目录）：
    python scripts/ingest.py --dry-run   # 只校验，不调 API
    python scripts/ingest.py             # 校验 + 入库（需要 SILICONFLOW_API_KEY）
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.infra.db import ChromaChunkStore  # noqa: E402
from app.infra.embedder import SiliconFlowEmbedder  # noqa: E402

REQUIRED = {"chunk_id", "category", "title", "text", "npc_scope"}
CATEGORIES = {"geography", "faction", "relation", "event", "item"}
TEXT_MAX = 120
DUP_THRESHOLD = 0.92


def load_chunks(path: Path) -> list[dict]:
    chunks = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"第 {lineno} 行不是合法 JSON: {exc.msg}")
            item["_line"] = lineno
            chunks.append(item)
    return chunks


def validate(chunks: list[dict]) -> tuple[list[dict], list[str]]:
    """schema / 字数 / id 唯一 / 分类 / scope 校验。返回 (通过, 报告行)。"""
    kept, report = [], []
    seen: set[str] = set()

    for item in chunks:
        missing = REQUIRED - item.keys()
        if missing:
            report.append(f"删 line{item['_line']}: 缺字段 {sorted(missing)}")
            continue
        if item["chunk_id"] in seen:
            report.append(f"删 {item['chunk_id']}: chunk_id 重复")
            continue
        if item["category"] not in CATEGORIES:
            report.append(f"删 {item['chunk_id']}: 未知分类 {item['category']}")
            continue
        if len(item["text"]) > TEXT_MAX:
            report.append(f"删 {item['chunk_id']}: 正文 {len(item['text'])} 字 > {TEXT_MAX}")
            continue
        if not isinstance(item["npc_scope"], list) or not item["npc_scope"]:
            report.append(f"删 {item['chunk_id']}: npc_scope 非法")
            continue
        seen.add(item["chunk_id"])
        kept.append(item)

    return kept, report


def dedupe(chunks: list[dict], vectors: list[list[float]]) -> tuple[list[dict], list[list[float]], list[str]]:
    """相似度 > 0.92 视为重复，保留先出现的一条。"""
    kept_idx: list[int] = []
    report: list[str] = []
    for i, vec in enumerate(vectors):
        duplicate = False
        for j in kept_idx:
            if _cosine(vec, vectors[j]) > DUP_THRESHOLD:
                report.append(
                    f"删 {chunks[i]['chunk_id']}: 与 {chunks[j]['chunk_id']} 相似度 > {DUP_THRESHOLD}"
                )
                duplicate = True
                break
        if not duplicate:
            kept_idx.append(i)
    return [chunks[i] for i in kept_idx], [vectors[i] for i in kept_idx], report


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=str(BACKEND / "data" / "chunks" / "world.jsonl"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--reset", action="store_true", help="先清空集合再入库")
    args = parser.parse_args()

    settings = Settings.load()
    chunks = load_chunks(Path(args.data))
    kept, report = validate(chunks)

    for line in report:
        print(line)

    print(f"\n读入 {len(chunks)} 条，schema 校验后保留 {len(kept)} 条")
    print("分类配额：", dict(Counter(c["category"] for c in kept)))

    if args.dry_run:
        return 0

    if not settings.embed_api_key:
        raise SystemExit("缺少 SILICONFLOW_API_KEY，无法生成 embedding")

    embedder = SiliconFlowEmbedder(
        api_key=settings.embed_api_key,
        base_url=settings.embed_base_url,
        model=settings.embed_model,
    )
    vectors = embedder.embed([c["text"] for c in kept])
    kept, vectors, dup_report = dedupe(kept, vectors)
    for line in dup_report:
        print(line)
    print(f"去重后 {len(kept)} 条")

    store = ChromaChunkStore(settings.chroma_dir)
    if args.reset:
        store.reset()
    store.add(kept, vectors)
    print(f"入库完成，集合内共 {store.count()} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
