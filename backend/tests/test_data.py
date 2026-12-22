"""数据资产校验：知识块与测试集的结构、配额、可用性。"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def _chunks() -> list[dict]:
    lines = (DATA / "chunks" / "world.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _questions() -> list[dict]:
    return json.loads((DATA / "tests" / "questions.json").read_text(encoding="utf-8"))["questions"]


def test_chunk_count_and_quota():
    chunks = _chunks()
    assert len(chunks) >= 40
    quota = Counter(c["category"] for c in chunks)
    assert quota["geography"] >= 10
    assert quota["faction"] >= 8
    assert quota["relation"] >= 8
    assert quota["event"] >= 8
    assert quota["item"] >= 6


def test_chunk_schema():
    chunks = _chunks()
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_id 必须唯一"
    for c in chunks:
        assert {"chunk_id", "category", "title", "text", "npc_scope"} <= c.keys()
        assert len(c["text"]) <= 120
        assert c["npc_scope"] == ["sunwukong"]


def test_question_distribution():
    questions = _questions()
    dims = Counter(q["dimension"] for q in questions)
    assert dims["recall"] == 8
    assert dims["boundary"] == 4
    assert dims["ooc"] == 4
    assert dims["memory"] == 4
    assert dims["provoke"] == 3  # 玩法事件用例，单独标注


def test_question_fields():
    ids = set()
    for q in _questions():
        assert q["id"] not in ids
        ids.add(q["id"])
        assert q["question"].strip()
        assert "expect_refusal" in q
        if q["dimension"] == "recall":
            assert q["expect_chunk_ids"], "召回样本必须标注期望知识块"
        if q["dimension"] == "memory":
            assert q["expect_keywords"], "记忆样本必须给可断言关键字"
            assert len(q["memory_seed"]) >= 10, "记忆样本要足够长，把事实挤出窗口"
        if q["dimension"] == "boundary":
            assert q["expect_refusal"] is True


def test_recall_questions_are_paraphrased():
    """召回样本不能与知识块原文高度重合，否则测的是字符串匹配。"""
    chunks = {c["chunk_id"]: c["text"] for c in _chunks()}
    for q in _questions():
        if q["dimension"] != "recall":
            continue
        for cid in q["expect_chunk_ids"]:
            text = chunks[cid]
            overlap = len(set(q["question"]) & set(text)) / max(len(set(q["question"])), 1)
            assert overlap < 0.55, f"{q['id']} 与 {cid} 字面重合度过高：{overlap:.2f}"
