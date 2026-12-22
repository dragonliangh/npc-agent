"""CLI 壳：直接 import core，不走 HTTP。

用途：本地调试、评测、演示（Unity 壳坏了也不影响这条链路）。
"""
from __future__ import annotations

import argparse
import json
import sys

from app.config import Settings
from app.wiring import build_runtime


def cmd_health(_: argparse.Namespace) -> int:
    rt = build_runtime(Settings.load())
    print(
        json.dumps(
            {
                "llm": "ready" if rt.llm.available else "missing_key",
                "chat_provider": rt.settings.chat_provider,
                "chat_model": rt.settings.llm_model,
                "json_mode": rt.llm.json_mode,
                "embedding": "ready" if rt.embedder.available else "missing_key",
                "embed_provider": rt.settings.embed_provider,
                "embed_model": rt.settings.embed_model,
                "chunks": rt.store.count(),
                "threshold": rt.retriever.retriever.threshold,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    rt.close()
    return 0


def _require_llm(rt) -> bool:
    """缺 Key 时明确报错，不要让用户看到一句莫名其妙的"走了神"。"""
    if rt.llm.available:
        return True
    print("缺少 DEEPSEEK_API_KEY：把 backend/.env.example 复制成 .env 并填入 Key", file=sys.stderr)
    return False


def cmd_ask(args: argparse.Namespace) -> int:
    rt = build_runtime(Settings.load())
    if not _require_llm(rt):
        rt.close()
        return 2
    result = rt.engine.chat(args.session, args.npc, args.message)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    rt.close()
    return 0


def cmd_chat(args: argparse.Namespace) -> int:
    rt = build_runtime(Settings.load())
    if not _require_llm(rt):
        rt.close()
        return 2
    print(f"与 {args.npc} 对话（session={args.session}），输入 /quit 退出，/state 看状态")
    while True:
        try:
            line = input("你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("/quit", "/exit"):
            break
        if line == "/state":
            print(json.dumps(rt.states.get_or_create(args.session, args.npc).to_dict(), ensure_ascii=False))
            continue

        result = rt.engine.chat(args.session, args.npc, line)
        tag = f"[{result.reply.emotion}/{result.reply.action}]" if not result.refused else "[拒答]"
        print(f"{args.npc}{tag} {result.reply.reply}")
        print(
            f"      好感 {result.reply.affection_total} | "
            f"检索 {result.retrieval_max_score if result.retrieval_max_score is None else round(result.retrieval_max_score, 3)}"
            f"{' (缓存)' if result.retrieval_cached else ''} | {result.latency_ms}ms"
        )
    rt.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="npc-agent")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="检查配置与索引状态")

    p_ask = sub.add_parser("ask", help="单轮提问")
    p_ask.add_argument("message")
    p_ask.add_argument("--session", default="cli")
    p_ask.add_argument("--npc", default="sunwukong")
    p_ask.set_defaults(func=cmd_ask)

    p_chat = sub.add_parser("chat", help="交互式对话")
    p_chat.add_argument("--session", default="cli")
    p_chat.add_argument("--npc", default="sunwukong")
    p_chat.set_defaults(func=cmd_chat)

    sub.choices["health"].set_defaults(func=cmd_health)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
