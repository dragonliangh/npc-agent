"""阈值标定：用测试集的正/负样本找出"该召回"与"该拒答"的分界。

方法（写进 contract C-07）：
  正样本 = 8 条召回问题（应命中知识库）
  负样本 = 4 条边界问题（知识库未覆盖，应拒答）
  对每个候选阈值 t，算 TPR(t) 与 TNR(t)，取 balanced accuracy 最大者；
  并列时取"最大负样本分"与"最小正样本分"的中点。

输出：data/calibration.json（含样本分布，便于复查）。
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.core.rag import Retriever  # noqa: E402
from app.infra.db import ChromaChunkStore  # noqa: E402
from app.infra.embedder import SiliconFlowEmbedder  # noqa: E402


def top1_scores(retriever: Retriever, questions: list[dict], npc_id: str) -> list[float | None]:
    scores: list[float | None] = []
    for q in questions:
        result = retriever.retrieve(q["question"], npc_id)
        scores.append(result.max_score)
    return scores


def main() -> int:
    settings = Settings.load()
    if not settings.embed_api_key:
        raise SystemExit("缺少 SILICONFLOW_API_KEY")

    tests = json.loads(
        (BACKEND / "data" / "tests" / "questions.json").read_text(encoding="utf-8")
    )["questions"]
    positives = [q for q in tests if q["dimension"] == "recall"]
    negatives = [q for q in tests if q["dimension"] == "boundary"]

    embedder = SiliconFlowEmbedder(
        api_key=settings.embed_api_key,
        base_url=settings.embed_base_url,
        model=settings.embed_model,
    )
    store = ChromaChunkStore(settings.chroma_dir)
    if store.count() == 0:
        raise SystemExit("向量库为空，请先运行 scripts/ingest.py")

    retriever = Retriever(store, embedder, top_k=settings.top_k, threshold=None)

    pos = [s for s in top1_scores(retriever, positives, settings.default_npc_id) if s is not None]
    neg = [s for s in top1_scores(retriever, negatives, settings.default_npc_id) if s is not None]

    print("正样本 Top-1 相似度：", [round(s, 4) for s in pos])
    print("负样本 Top-1 相似度：", [round(s, 4) for s in neg])

    candidates = sorted(set([round(x, 3) for x in pos + neg]))
    best_t, best_score = None, -1.0
    for t in candidates:
        tpr = sum(1 for s in pos if s >= t) / len(pos) if pos else 0
        tnr = sum(1 for s in neg if s < t) / len(neg) if neg else 0
        score = tpr + tnr
        if score > best_score:
            best_t, best_score = t, score

    if best_t is None:
        raise SystemExit("样本不足，无法标定")

    midpoint = (max(neg) + min(pos)) / 2 if neg and pos else best_t
    threshold = round((best_t + midpoint) / 2, 3)

    tpr = sum(1 for s in pos if s >= threshold) / len(pos) if pos else 0
    tnr = sum(1 for s in neg if s < threshold) / len(neg) if neg else 0

    payload = {
        "threshold": threshold,
        "method": "balanced_accuracy_sweep + midpoint_tiebreak",
        "calibrated_on": str(date.today()),
        "positives": len(pos),
        "negatives": len(neg),
        "tpr": round(tpr, 3),
        "tnr": round(tnr, 3),
        "scores": {
            "positive": [round(s, 4) for s in pos],
            "negative": [round(s, 4) for s in neg],
        },
        "note": "阈值由本脚本产出，不得手改；重跑即可复现",
    }
    out = Path(settings.calibration_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n标定阈值 = {threshold}（TPR={tpr:.2%}, TNR={tnr:.2%}）")
    print(f"已写入 {out}")
    embedder.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
