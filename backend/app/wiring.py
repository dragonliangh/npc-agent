"""装配层：把 config 里的设置拼成可用对象。

cli / HTTP / 评测脚本共用同一套装配，避免"评测跑的"和"服务跑的"是两份逻辑。
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .core.cache import CachedRetriever
from .core.dialogue import DialogueEngine
from .core.memory import Memory
from .core.persona import load_character
from .core.rag import Retriever
from .core.state import WorldStateStore
from .infra.db import ChromaChunkStore, connect
from .infra.embedder import EmbeddingClient
from .infra.llm_client import ChatClient


@dataclass
class Runtime:
    settings: Settings
    conn: sqlite3.Connection
    states: WorldStateStore
    memory: Memory
    llm: ChatClient
    embedder: EmbeddingClient
    store: ChromaChunkStore
    retriever: CachedRetriever
    engine: DialogueEngine

    def close(self) -> None:
        self.llm.close()
        self.embedder.close()
        self.conn.close()


def build_llm(settings: Settings) -> ChatClient:
    return ChatClient(
        api_key=settings.llm_api_key,
        provider=settings.chat_provider,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        json_mode=settings.llm_json_mode,
        timeout_s=settings.llm_timeout_s,
    )


def build_embedder(settings: Settings) -> EmbeddingClient:
    return EmbeddingClient(
        api_key=settings.embed_api_key,
        provider=settings.embed_provider,
        base_url=settings.embed_base_url,
        model=settings.embed_model,
    )


def load_threshold(settings: Settings) -> float | None:
    path = Path(settings.calibration_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        value = data.get("threshold")
        return float(value) if value is not None else None
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _make_summarizer(llm: ChatClient, max_chars: int):
    def summarize(previous: str, transcript: str) -> str:
        prompt = (
            "你在做游戏 NPC 的记忆压缩，产物会被放进系统提示，供 NPC 之后回答玩家提问。"
            f"把下面内容压成不超过{max_chars}字的中文要点，用分号分隔。\n"
            "必须逐字保住这几类硬信息：\n"
            "1) NPC 亲口说过的数字（年龄、年份、数量）——原样保留，如“一千年”“四万七千”；\n"
            "2) 物件及其位置、称谓（如“绣花针大小藏在左耳”“石匣里的字条”“孙行者”）；\n"
            "3) 地名、人物关系、玩家答应过或反复问过的事。\n"
            "规则：不许改写这些词、不许省略、不许编造；寒暄、天气、客套话可以丢；"
            "已有摘要里的事实与新增对话冲突时，以新增对话为准。只输出要点本身。\n"
            f"已有摘要：{previous or '无'}\n新增对话：\n{transcript}"
        )
        return llm.complete(prompt, max_tokens=220)

    return summarize


def build_runtime(settings: Settings | None = None, *, with_llm: bool = True) -> Runtime:
    settings = settings or Settings.load()

    conn = connect(settings.db_path)
    states = WorldStateStore(
        conn,
        affection_min=settings.affection_min,
        affection_max=settings.affection_max,
        hostile_threshold=settings.hostile_threshold,
    )

    llm = build_llm(settings)
    embedder = build_embedder(settings)

    memory = Memory(
        conn,
        summarizer=_make_summarizer(llm, settings.summary_max_chars) if with_llm else None,
        window_turns=settings.window_turns,
        summary_max_chars=settings.summary_max_chars,
        trigger_overflow=settings.summary_trigger_overflow,
    )

    store = ChromaChunkStore(settings.chroma_dir)
    retriever = Retriever(
        store,
        embedder,
        top_k=settings.top_k,
        threshold=load_threshold(settings),
    )
    cached = CachedRetriever(retriever, conn)

    character_path = Path(settings.characters_dir) / f"{settings.default_npc_id}.json"
    character = load_character(character_path)

    engine = DialogueEngine(
        character=character,
        retriever=cached,
        memory=memory,
        states=states,
        llm=llm,
        reply_max_chars=settings.reply_max_chars,
        max_tokens=settings.max_tokens,
        temperature=settings.temperature,
        lie_threshold=settings.lie_threshold,
    )

    return Runtime(
        settings=settings,
        conn=conn,
        states=states,
        memory=memory,
        llm=llm,
        embedder=embedder,
        store=store,
        retriever=cached,
        engine=engine,
    )
