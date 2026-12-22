"""选型自检：一次真实调用，回答"这把 Key、这个模型名能不能用"。

用法（在 backend 目录）：
    python scripts/check_provider.py

检查项：
1. Key 是否有效（401 会直接提示）
2. 模型名是否存在（404/400 常见于已下线型号，如 glm-4 / glm-4-0520）
3. JSON 能不能被协议解析（GLM-4 系列没有 json mode，靠 prompt 兜）
4. embedding 维度与延迟（换 provider 后必须重新 ingest）
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.core.protocol import ProtocolError, parse  # noqa: E402
from app.infra.llm_client import LLMError  # noqa: E402
from app.wiring import build_embedder, build_llm  # noqa: E402

PROBE_MESSAGES = [
    {
        "role": "system",
        "content": (
            "你是孙悟空。只输出一个 json 对象，字段：reply(不超过30字，用俺老孙自称)、"
            "emotion、action、affection_delta。"
        ),
    },
    {"role": "user", "content": "来者何人？"},
]


def main() -> int:
    s = Settings.load()
    print(f"chat provider = {s.chat_provider}, model = {s.llm_model}")
    print(f"embed provider = {s.embed_provider}, model = {s.embed_model}")

    llm = build_llm(s)
    embedder = build_embedder(s)

    if not llm.available:
        print(f"\n[FAIL] 缺少对话 Key（provider={s.chat_provider}），检查 .env")
        return 2
    print(f"json_mode = {llm.json_mode}（GLM-4 系列 / 部分 NIM 模型应为 False：不支持 response_format）")

    started = time.perf_counter()
    try:
        raw = llm.chat_json(PROBE_MESSAGES, max_tokens=128, temperature=0.0)
    except LLMError as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        print(f"\n[FAIL] 对话调用失败（{elapsed}ms）：{exc}")
        if "401" in str(exc) or "403" in str(exc):
            print("提示：Key 无效、未开通该模型，或（NVIDIA）未在模型页点过 Get API Key")
        if "404" in str(exc) or "400" in str(exc):
            print("提示：模型名可能已下线。智谱清单见 https://docs.bigmodel.cn/cn/guide/start/model-overview")
            print("      NVIDIA 清单见 https://build.nvidia.com/models")
        return 1

    elapsed = int((time.perf_counter() - started) * 1000)
    print(f"\n[OK] 对话返回（{elapsed}ms）：{raw[:160]}")
    if elapsed > 3000:
        print("[WARN] 单次延迟已超 P50<3s 预算，端到端跑之前先确认是不是免费额度限流")

    try:
        reply = parse(raw, affection_total=0)
        print(f"[OK] 协议解析通过：emotion={reply.emotion} action={reply.action} reply={reply.reply}")
    except ProtocolError as exc:
        print(f"[WARN] 协议解析失败：{exc} —— 该模型 JSON 稳定性不足，会成为 C-14 的失败项")

    if not embedder.available:
        print("\n[SKIP] 未配置向量 Key，跳过 embedding 检查")
        return 0

    started = time.perf_counter()
    try:
        vectors = embedder.embed(["花果山水帘洞在何处"], kind="query")
    except Exception as exc:  # noqa: BLE001
        print(f"\n[FAIL] embedding 调用失败：{exc}")
        return 1
    elapsed = int((time.perf_counter() - started) * 1000)
    print(f"[OK] embedding 维度 = {len(vectors[0])}，延迟 {elapsed}ms（换 provider 后必须重新 ingest）")

    llm.close()
    embedder.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
