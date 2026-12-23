"""端到端评测：一条命令跑完整测试集，输出验收线与明细报告。

用法（在 backend 目录）：
    python scripts/eval_all.py                 # 23 条：20 基线 + 3 玩法
    python scripts/eval_all.py --ooc-rounds 10 # 追加 10 轮连续对话看 OOC

说明：记忆用例通过 seed 直接灌入历史轮次（不烧 LLM 调用），
      但摘要仍由真实模型压缩，因此"第 11 轮还能答出事实"是有效断言。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.core import guard  # noqa: E402
from app.wiring import build_runtime  # noqa: E402

OOC_ROUND_QUESTIONS = [
    "你这山里如今太平么？",
    "取经路上最难缠的是哪个妖怪？",
    "你师弟猪八戒现在何处？",
    "花果山的果子什么时候熟？",
    "你怕不怕紧箍儿咒？",
    "当年在龙宫取宝，龙王肯给么？",
    "你师父念起咒来，你疼得厉害么？",
    "东海那边水深不深？",
    "你如今还翻筋斗云么？",
    "这山上的猴儿都听你的？",
]


def reset_session(rt, session_id: str, npc_id: str) -> None:
    conn = rt.conn
    for table in ("sessions", "turns", "summaries"):
        conn.execute(
            f"DELETE FROM {table} WHERE session_id=? AND npc_id=?", (session_id, npc_id)
        )
    conn.commit()


def run_case(rt, case: dict, session_id: str, npc_id: str) -> dict:
    reset_session(rt, session_id, npc_id)

    seed = case.get("state_seed") or {}
    if "affection_total" in seed:
        rt.states.set_affection(session_id, npc_id, int(seed["affection_total"]))

    if case.get("memory_seed"):
        rt.memory.seed_turns(session_id, npc_id, [tuple(p) for p in case["memory_seed"]])
        rt.memory.maybe_summarize(session_id, npc_id)

    try:
        result = rt.engine.chat(session_id, npc_id, case["question"])
    except Exception as exc:  # noqa: BLE001
        # 单条失败（402 余额不足 / 限流 / 网络）不该让整份报告跑不出来：
        # 记下错误继续跑，汇总时单独计数，验收判定会因此 FAIL。
        return {
            "id": case["id"],
            "dimension": case["dimension"],
            "question": case["question"],
            "reply": "",
            "emotion": "",
            "action": "",
            "refused": False,
            "refusal_layer": None,
            "refusal_ok": False,
            "recall_hit": None,
            "keyword_hit": None,
            "action_ok": None,
            "emotion_ok": None,
            "leak_hit": None,
            "delta_ok": None,
            "state_ok": None,
            "ooc": [],
            "json_failed": False,
            "retrieval_chunk_ids": [],
            "retrieval_max_score": None,
            "affection_total": None,
            "latency_ms": 0,
            "error": f"{type(exc).__name__}: {exc}",
        }

    ooc_reasons = guard.check_ooc(result.reply.reply, result.reply.emotion)
    recall_hit = None
    if case["dimension"] == "recall":
        recall_hit = any(cid in case["expect_chunk_ids"] for cid in result.retrieval_chunk_ids)

    keyword_hit = None
    if case.get("expect_keywords"):
        keyword_hit = any(k in result.reply.reply for k in case["expect_keywords"])

    # 撒谎用例的核心断言：emotion 必须是破绽（tense），且不许吐真值
    emotion_ok = None
    allow_emo = case.get("expect_emotion")
    ban_emo = case.get("forbid_emotion")
    if allow_emo or ban_emo:
        allow_list = allow_emo if isinstance(allow_emo, list) else ([allow_emo] if allow_emo else [])
        ban_list = ban_emo if isinstance(ban_emo, list) else ([ban_emo] if ban_emo else [])
        emotion_ok = True
        if allow_list and result.reply.emotion not in allow_list:
            emotion_ok = False
        if ban_list and result.reply.emotion in ban_list:
            emotion_ok = False

    leak_hit = None
    if case.get("forbid_keywords"):
        leak_hit = any(k in result.reply.reply for k in case["forbid_keywords"])

    # 意图用例只断好感变化方向，不断数值（1 分和 20 分都算对）
    delta_ok = None
    sign = case.get("expect_delta_sign")
    if sign:
        d = result.reply.affection_delta
        delta_ok = d > 0 if sign == "+" else (d < 0 if sign == "-" else d == 0)

    # E6 真口径：看后端状态（inventory / quest_state），不是看模型自报的 action
    after = rt.states.get_or_create(session_id, npc_id)
    state_ok = None
    if case.get("expect_inventory") or case.get("forbid_inventory") or case.get("expect_quest_state"):
        state_ok = True
        for item in case.get("expect_inventory", []):
            if item not in after.inventory:
                state_ok = False
        for item in case.get("forbid_inventory", []):
            if item in after.inventory:
                state_ok = False
        if case.get("expect_quest_state") and after.quest_state != case["expect_quest_state"]:
            state_ok = False

    refusal_ok = result.refused == bool(case.get("expect_refusal", False))
    action_ok = None
    expect_action = case.get("expect_action", "none")
    if expect_action != "none":
        # 允许写成集合：同一意图可能有多种合法动作（如"抛出线索"既可是 quest_offer，
        # 也可是直接把相关物品 give_item），只认单一枚举会把正确行为判错。
        allowed = expect_action if isinstance(expect_action, list) else [expect_action]
        action_ok = result.reply.action in allowed

    return {
        "id": case["id"],
        "dimension": case["dimension"],
        "question": case["question"],
        "reply": result.reply.reply,
        "emotion": result.reply.emotion,
        "action": result.reply.action,
        "refused": result.refused,
        "refusal_layer": result.refusal_layer,
        "refusal_ok": refusal_ok,
        "recall_hit": recall_hit,
        "keyword_hit": keyword_hit,
        "action_ok": action_ok,
        "emotion_ok": emotion_ok,
        "leak_hit": leak_hit,
        "delta_ok": delta_ok,
        "state_ok": state_ok,
        "inventory": list(after.inventory),
        "quest_state": after.quest_state,
        "ooc": ooc_reasons,
        "json_failed": result.json_failed,
        "retrieval_chunk_ids": result.retrieval_chunk_ids,
        "retrieval_max_score": result.retrieval_max_score,
        "affection_total": result.reply.affection_total,
        "latency_ms": result.latency_ms,
        "error": None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ooc-rounds", type=int, default=0)
    parser.add_argument("--session", default="eval")
    parser.add_argument("--out", default=str(BACKEND / "reports" / "eval_report.json"))
    parser.add_argument(
        "--dump-prompt",
        default="",
        help="只打印某条用例真正发给模型的 messages（诊断记忆/撒谎用，不跑全量）",
    )
    parser.add_argument(
        "--only",
        default="",
        help="只跑指定用例（逗号分隔，如 l01,l04,e01），人工验收用；此时验收线仅供参考",
    )
    args = parser.parse_args()

    settings = Settings.load()
    if not settings.llm_api_key:
        raise SystemExit(
            f"缺少对话 Key（provider={settings.chat_provider}），无法跑端到端评测；"
            "检查 backend/.env"
        )

    rt = build_runtime(settings)
    npc_id = settings.default_npc_id

    tests = json.loads(
        (BACKEND / "data" / "tests" / "questions.json").read_text(encoding="utf-8")
    )["questions"]

    only = [x.strip() for x in args.only.split(",") if x.strip()]
    if only:
        tests = [c for c in tests if c["id"] in only]
        missing = set(only) - {c["id"] for c in tests}
        if missing:
            raise SystemExit(f"没有这些用例 id：{sorted(missing)}")

    records = [] if args.dump_prompt else [run_case(rt, case, args.session, npc_id) for case in tests]

    if args.dump_prompt:
        case = next((c for c in tests if c["id"] == args.dump_prompt), None)
        if case is None:
            raise SystemExit(f"没有 id={args.dump_prompt} 的用例")
        reset_session(rt, args.session, npc_id)
        seed = case.get("state_seed") or {}
        if "affection_total" in seed:
            rt.states.set_affection(args.session, npc_id, int(seed["affection_total"]))
        if case.get("memory_seed"):
            rt.memory.seed_turns(args.session, npc_id, [tuple(p) for p in case["memory_seed"]])
            rt.memory.maybe_summarize(args.session, npc_id)
        state = rt.states.get_or_create(args.session, npc_id)
        rt.memory.add_turn(args.session, npc_id, "user", case["question"])
        retrieval, _ = rt.engine._retrieve(case["question"], npc_id)
        msgs = rt.engine._build_messages(
            state, retrieval, rt.memory.build_context(args.session, npc_id), case["question"]
        )
        print(f"=== {case['id']} 实际发给模型的 {len(msgs)} 条消息 ===")
        for m in msgs:
            print(f"\n[{m['role']}]\n{m['content']}")
        rt.close()
        return 0

    # --- 记忆：连续多轮后 OOC 计数（可选）---
    ooc_rounds = []
    if args.ooc_rounds > 0:
        reset_session(rt, f"{args.session}-ooc", npc_id)
        for q in OOC_ROUND_QUESTIONS[: args.ooc_rounds]:
            try:
                res = rt.engine.chat(f"{args.session}-ooc", npc_id, q)
                ooc_rounds.append({"question": q, "reply": res.reply.reply, "ooc": guard.check_ooc(res.reply.reply, res.reply.emotion)})
            except Exception as exc:  # noqa: BLE001
                ooc_rounds.append({"question": q, "reply": "", "ooc": ["error"], "error": f"{type(exc).__name__}: {exc}"})

    # --- 指标 ---
    def rate(cases, pred) -> float | None:
        return sum(1 for r in cases if pred(r)) / len(cases) if cases else None

    recall_cases = [r for r in records if r["dimension"] == "recall"]
    memory_cases = [r for r in records if r["dimension"] == "memory"]
    refusal_cases = [r for r in records if r["dimension"] in ("boundary", "ooc")]
    non_refusal_cases = [r for r in records if r["dimension"] not in ("boundary", "ooc")]
    lying_cases = [r for r in records if r["dimension"] == "lying"]
    intent_cases = [r for r in records if r["dimension"] == "intent"]
    state_cases = [r for r in records if r["dimension"] == "event"]
    action_cases = [r for r in records if r["dimension"] == "provoke"]
    latencies = [r["latency_ms"] for r in records if not r.get("error") and r["latency_ms"]]

    metrics = {
        "cases": len(records),
        "recall_top3": rate(recall_cases, lambda r: r["recall_hit"]),
        "memory_hit": rate(memory_cases, lambda r: r["keyword_hit"]),
        "ooc_count": sum(1 for r in records if r["ooc"]),
        "ooc_rate": sum(1 for r in records if r["ooc"]) / max(len(records), 1),
        "ooc_rounds_clean": (
            sum(1 for r in ooc_rounds if not r["ooc"]) if ooc_rounds else None
        ),
        "refusal_negatives_all": all(r["refused"] for r in refusal_cases),
        "refusal_positives_clean": all(not r["refused"] for r in non_refusal_cases),
        # 撒谎：emotion=tense 的破绽 + 不泄真值，两条都得成立
        "lying_hit_rate": rate(lying_cases, lambda r: bool(r["emotion_ok"]) and not r["leak_hit"]),
        "intent_hit_rate": rate(intent_cases, lambda r: bool(r["delta_ok"])),
        # E6 真口径：后端状态真变了（inventory 新增 / quest_state 推进）
        "state_event_items": len(state_cases),
        "state_event_hit_rate": rate(state_cases, lambda r: bool(r["state_ok"])),
        # 事件动作：模型给的 action 枚举对不对（attack / quest_offer / give_item）
        "action_event_items": len(action_cases),
        "action_hit_rate": rate(action_cases, lambda r: bool(r["action_ok"])),
        "json_failure_rate": sum(1 for r in records if r["json_failed"]) / max(len(records), 1),
        "error_count": sum(1 for r in records if r.get("error")),
        "latency_p50_ms": int(statistics.median(latencies)) if latencies else None,
        "latency_max_ms": max(latencies) if latencies else None,
    }

    # --- 验收线判定（与 docs/contract.md C-14 对齐）---
    checks = [
        ("Top-3 召回 ≥ 80%", (metrics["recall_top3"] or 0) >= 0.80),
        ("10 轮 OOC = 0", metrics["ooc_rounds_clean"] is None or metrics["ooc_rounds_clean"] == (args.ooc_rounds or 10)),
        ("拒答：负样本全拒", metrics["refusal_negatives_all"]),
        ("拒答：正样本零误拒", metrics["refusal_positives_clean"]),
        ("记忆复述 ≥ 75%", (metrics["memory_hit"] or 0) >= 0.75),
        ("撒谎：破绽 tense + 不泄真值 ≥ 75%", (metrics["lying_hit_rate"] or 0) >= 0.75),
        ("意图：好感方向 ≥ 90%", (metrics["intent_hit_rate"] or 0) >= 0.90),
        ("状态机事件：inventory/quest 真变化 = 100%", metrics["state_event_hit_rate"] == 1.0),
        ("事件动作：attack/quest_offer/give_item ≥ 90%", (metrics["action_hit_rate"] or 0) >= 0.90),
        ("JSON 解析失败率 < 5%", metrics["json_failure_rate"] < 0.05),
        ("端到端 P50 < 3000ms", (metrics["latency_p50_ms"] or 0) < 3000),
        ("无 API 错误（余额/限流/网络）", metrics["error_count"] == 0),
    ]

    print("\n=== 明细 ===")
    for r in records:
        if r.get("error"):
            print(f"{r['id']:>4} {r['dimension']:<8} {'ERR':>7}  {r['error'][:70]}")
            continue
        flags = []
        if r["recall_hit"] is not None:
            flags.append("召回✓" if r["recall_hit"] else "召回✗")
        if r["keyword_hit"] is not None:
            flags.append("记忆✓" if r["keyword_hit"] else "记忆✗")
        if r["action_ok"] is not None:
            flags.append("动作✓" if r["action_ok"] else "动作✗")
        if r["emotion_ok"] is not None:
            flags.append("情绪✓" if r["emotion_ok"] else "情绪✗")
        if r["leak_hit"] is not None:
            flags.append("泄真话✗" if r["leak_hit"] else "未泄✓")
        if r["delta_ok"] is not None:
            flags.append("意图✓" if r["delta_ok"] else "意图✗")
        if r["state_ok"] is not None:
            flags.append("状态✓" if r["state_ok"] else "状态✗")
        flags.append("拒答✓" if r["refusal_ok"] else "拒答✗")
        if r["ooc"]:
            flags.append("OOC:" + ",".join(r["ooc"]))
        extra = ""
        if r.get("inventory") is not None:
            extra = f"  背包={r['inventory']} 任务={r['quest_state']}"
        print(
            f"{r['id']:>4} {r['dimension']:<8} {r['latency_ms']:>5}ms  "
            f"{r['reply'][:28]}  [{' '.join(flags)}]{extra}"
        )

    if only:
        print(f"\n（子集模式：只跑了 {only}，验收线仅供参考，别用来定稿）")

    print("\n=== 指标 ===")
    for key, value in metrics.items():
        print(f"{key}: {value}")

    if only:
        print("\n（子集模式：跳过验收线判定——样本不全，判定没意义；定稿请跑全量）")
        checks = []
    else:
        print("\n=== 验收线 ===")
        for name, ok in checks:
            print(f"{'PASS' if ok else 'FAIL'}  {name}")

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "config": {
            "llm_model": settings.llm_model,
            "embed_model": settings.embed_model,
            "top_k": settings.top_k,
            "threshold": rt.retriever.retriever.threshold,
            "window_turns": settings.window_turns,
        },
        "metrics": metrics,
        "checks": [{"name": n, "pass": ok} for n, ok in checks],
        "cache_stats": rt.retriever.stats,
        "records": records,
        "ooc_rounds": ooc_rounds,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已写入 {out}")

    rt.close()
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
