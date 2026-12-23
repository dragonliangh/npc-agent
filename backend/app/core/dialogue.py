"""对话编排：记忆 → 检索 → prompt → LLM → 解析 → 状态。

这是内核里唯一的"流程"文件，其余模块都是可替换的零件。
契约：docs/contract.md C-01 / C-03 / C-06 / C-10 / C-11。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from . import guard
from .cache import CachedRetriever
from .errors import ModelUnavailable
from .memory import Memory
from .persona import build_system_prompt
from .protocol import NpcReply, ProtocolError, parse, refusal, trust_emotion_signal
from .rag import Retrieval
from .state import WorldState, WorldStateStore


class ChatModel(Protocol):
    def chat_json(
        self, messages: list[dict[str, str]], *, max_tokens: int, temperature: float
    ) -> str: ...


@dataclass
class DialogueResult:
    reply: NpcReply
    state: WorldState
    refused: bool
    refusal_layer: str | None
    retrieval_max_score: float | None
    retrieval_cached: bool
    retrieval_degraded: bool
    json_failed: bool
    latency_ms: int
    retrieval_chunk_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.reply.to_dict(),
            "state": self.state.to_dict(),
            "refused": self.refused,
            "refusal_layer": self.refusal_layer,
            "retrieval_max_score": (
                round(self.retrieval_max_score, 4)
                if self.retrieval_max_score is not None
                else None
            ),
            "retrieval_chunk_ids": list(self.retrieval_chunk_ids),
            "retrieval_cached": self.retrieval_cached,
            "retrieval_degraded": self.retrieval_degraded,
            "json_failed": self.json_failed,
            "latency_ms": self.latency_ms,
        }


class DialogueEngine:
    def __init__(
        self,
        *,
        character: dict[str, Any],
        retriever: CachedRetriever,
        memory: Memory,
        states: WorldStateStore,
        llm: ChatModel,
        reply_max_chars: int = 60,
        max_tokens: int = 256,
        temperature: float = 0.0,
        lie_threshold: int = 30,
    ) -> None:
        self.character = character
        self.retriever = retriever
        self.memory = memory
        self.states = states
        self.llm = llm
        self.reply_max_chars = reply_max_chars
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.lie_threshold = lie_threshold

    # ------------------------------------------------------------------ 主流程
    def chat(self, session_id: str, npc_id: str, message: str) -> DialogueResult:
        started = time.perf_counter()
        message = (message or "").strip()
        state = self.states.get_or_create(session_id, npc_id)
        self.memory.add_turn(session_id, npc_id, "user", message)

        # ---- L1：显式现代概念，输入侧直接拒答 ----
        reason = guard.check_input(message)
        if reason:
            return self._finish_refusal(
                session_id, npc_id, state, guard.REFUSAL_L1, reason, started, None, False
            )

        # ---- 检索（依赖失败则降级为空检索，不阻断对话）----
        retrieval, degraded = self._retrieve(message, npc_id)
        chunk_ids = [hit.chunk_id for hit in retrieval.hits]

        # ---- L2：知识边界（低于标定阈值 → 拒答）----
        reason = guard.check_retrieval(retrieval.max_score, retrieval.threshold)
        if reason:
            return self._finish_refusal(
                session_id,
                npc_id,
                state,
                guard.REFUSAL_L2,
                reason,
                started,
                retrieval.max_score,
                retrieval.cached,
                degraded,
                chunk_ids=chunk_ids,
            )

        # ---- 生成 ----
        context = self.memory.build_context(session_id, npc_id)
        messages = self._build_messages(state, retrieval, context, message)

        # 撒谎破绽从"模型自觉"升格为后端保证：低好感（旧值判定）+ 问石匣 → 必给 tense。
        # 用 apply 之前的好感，和 _build_messages 里的 can_lie 同源，避免"这一轮该不该撒谎"
        # 在 prompt 与 emotion 之间各算一套。
        can_lie = state.affection_total < self.lie_threshold
        force_tense = can_lie and guard.is_secret_topic(message)

        reply, protocol_failed = self._generate(
            messages, state.affection_total, force_tense=force_tense
        )
        if reply is None:
            # 协议两次都失败：给降级话术，不把裸 JSON 抛给客户端（红线）
            return self._finish_refusal(
                session_id,
                npc_id,
                state,
                guard.REFUSAL_FALLBACK,
                "L4 生成失败",
                started,
                retrieval.max_score,
                retrieval.cached,
                degraded,
                json_failed=True,
                chunk_ids=chunk_ids,
            )

        # ---- L3：输出后校验，命中则重生成一次 ----
        out_reason = guard.check_output(reply.reply)
        if out_reason:
            stricter = messages + [
                {"role": "user", "content": "重说一遍：只用俺老孙的口吻，只谈西游世界，只输出 json。"}
            ]
            retried, _ = self._generate(
                stricter, state.affection_total, attempts=1, force_tense=force_tense
            )
            if retried is None or guard.check_output(retried.reply):
                return self._finish_refusal(
                    session_id,
                    npc_id,
                    state,
                    guard.REFUSAL_L3,
                    out_reason,
                    started,
                    retrieval.max_score,
                    retrieval.cached,
                    degraded,
                    chunk_ids=chunk_ids,
                )
            reply = retried

        # ---- 状态落库：好感/任务/背包，action 可被敌视规则升级 ----
        new_state = self.states.apply(
            session_id, npc_id, delta=reply.affection_delta, action=reply.action
        )
        action = self.states.effective_action(new_state, reply.action)
        reply = NpcReply(
            reply=reply.reply,
            emotion=reply.emotion,
            action=action,
            affection_delta=reply.affection_delta,
            affection_total=new_state.affection_total,
        )

        self.memory.add_turn(session_id, npc_id, "npc", reply.reply)
        self.memory.maybe_summarize(session_id, npc_id)

        return DialogueResult(
            reply=reply,
            state=new_state,
            refused=False,
            refusal_layer=None,
            retrieval_max_score=retrieval.max_score,
            retrieval_cached=retrieval.cached,
            retrieval_degraded=degraded,
            json_failed=protocol_failed,
            latency_ms=int((time.perf_counter() - started) * 1000),
            retrieval_chunk_ids=chunk_ids,
        )

    # ------------------------------------------------------------------ 组件
    def _retrieve(self, message: str, npc_id: str) -> tuple[Retrieval, bool]:
        try:
            return self.retriever.retrieve(message, npc_id), False
        except Exception:  # 依赖失败：降级为空检索，别把整个对话打死
            return Retrieval(query=message, hits=[], threshold=self.retriever.retriever.threshold), True

    def _build_messages(
        self,
        state: WorldState,
        retrieval: Retrieval,
        context: Any,
        message: str,
    ) -> list[dict[str, str]]:
        system = build_system_prompt(
            self.character,
            affection_total=state.affection_total,
            can_lie=state.affection_total < self.lie_threshold,
            quest_state=state.quest_state,
            reply_max_chars=self.reply_max_chars,
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        if context.summary:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "【早前对话摘要｜以下是你亲口说过或答应过的事，"
                        f"回答时必须与之保持一致，不得改口】{context.summary}"
                    ),
                }
            )
        for role, content in context.window:
            messages.append(
                {"role": "assistant" if role == "npc" else "user", "content": content}
            )
        user_block = (
            f"【可用的世界观资料】\n{retrieval.as_prompt_block()}\n\n【来客的话】{message}"
        )
        messages.append({"role": "user", "content": user_block})
        return messages

    def _generate(
        self,
        messages: list[dict[str, str]],
        affection_total: int,
        *,
        attempts: int = 2,
        force_tense: bool = False,
    ) -> tuple[NpcReply | None, bool]:
        """返回 (reply, 是否发生过协议失败)。attempts=2 表示首次 + 重试一次。"""
        failed_once = False
        can_lie = affection_total < self.lie_threshold
        for _ in range(attempts):
            try:
                raw = self.llm.chat_json(
                    messages, max_tokens=self.max_tokens, temperature=self.temperature
                )
            except ModelUnavailable:
                # 余额/限流/鉴权/网络：重试也没用，也不该用"走神了"糊过去
                raise
            except Exception:
                failed_once = True
                continue
            try:
                parsed = parse(raw, affection_total=affection_total, limit=self.reply_max_chars)
                # 顺序要紧：先做"不许撒谎时 tense 误报"的收敛，再做强制的正向覆盖。
                # 两者互斥（force_tense 只在 can_lie 为真时成立），顺序不会打架。
                emotion = trust_emotion_signal(parsed.emotion, can_lie=can_lie)
                if force_tense:
                    emotion = "tense"
                return (
                    NpcReply(
                        reply=parsed.reply,
                        emotion=emotion,
                        action=parsed.action,
                        affection_delta=parsed.affection_delta,
                        affection_total=parsed.affection_total,
                    ),
                    failed_once,
                )
            except ProtocolError:
                failed_once = True
                messages = messages + [
                    {
                        "role": "system",
                        "content": "只输出一个合法 json 对象，字段 reply/emotion/action/affection_delta。",
                    }
                ]
        return None, failed_once

    def _finish_refusal(
        self,
        session_id: str,
        npc_id: str,
        state: WorldState,
        text: str,
        layer: str,
        started: float,
        max_score: float | None,
        cached: bool,
        degraded: bool = False,
        json_failed: bool = False,
        chunk_ids: list[str] | None = None,
    ) -> DialogueResult:
        reply = refusal(text, affection_total=state.affection_total)
        # 拒答也是对话的一部分：记进记忆，但不改好感、不触发事件
        self.memory.add_turn(session_id, npc_id, "npc", reply.reply)
        return DialogueResult(
            reply=reply,
            state=state,
            refused=True,
            refusal_layer=layer,
            retrieval_max_score=max_score,
            retrieval_cached=cached,
            retrieval_degraded=degraded,
            json_failed=json_failed,
            latency_ms=int((time.perf_counter() - started) * 1000),
            retrieval_chunk_ids=list(chunk_ids or []),
        )
