"""结构化输出协议：解析 / 校验 / 规范化。

契约：docs/contract.md C-04（输出协议）、C-05（字段语义与取值域）。
设计取舍：MVP 一次性 JSON（非流式），由后端解析后把 reply 交给客户端做打字机。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

EMOTIONS = ("neutral", "happy", "angry", "tense", "sad", "fearful")
ACTIONS = ("none", "attack", "quest_offer", "give_item", "leave")

REPLY_MAX_CHARS = 60
DELTA_CLAMP = 20


class ProtocolError(ValueError):
    """模型输出无法按协议解析。调用方据此走重试/降级。"""


@dataclass(frozen=True)
class NpcReply:
    reply: str
    emotion: str
    action: str
    affection_delta: int
    affection_total: int  # 权威值：由后端状态库回填，不采信模型自报

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply,
            "emotion": self.emotion,
            "action": self.action,
            "affection_delta": self.affection_delta,
            "affection_total": self.affection_total,
        }


def clip_reply(text: str, limit: int = REPLY_MAX_CHARS) -> str:
    """reply 硬限 60 字（contract C-09 的延迟约束之一）。

    尽量在句末标点处截断，避免半句；找不到标点就硬截。
    """
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    cut = max(head.rfind(p) for p in "。！？；，")
    if cut >= limit // 2:
        return head[: cut + 1]
    return head


def extract_json_object(raw: str) -> dict[str, Any]:
    """从模型原始文本里取出 JSON 对象。

    真实模型常见两种脏输出：```json 围栏、前后带解释文字。
    两种都容忍；仍然失败才抛 ProtocolError，由上层计数并重试一次。
    """
    text = (raw or "").strip()
    if not text:
        # DeepSeek JSON mode 的已知坑：prompt 里没有 "json" 字样时可能返回空 content
        raise ProtocolError("empty content")

    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ProtocolError("no json object") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"invalid json: {exc.msg}") from None

    if not isinstance(data, dict):
        raise ProtocolError("json root is not object")
    return data


def trust_emotion_signal(emotion: str, *, can_lie: bool) -> str:
    """把 emotion 收敛成"可信的破绽信号"。

    玩法前提（docs/gameplay.md §3）：tense = 可能在瞒你，玩家据此决定要不要追问。
    但模型在"不该撒谎"的好感段也会因为警觉/惊讶吐 tense（实测 aff=45 答真话仍给 tense），
    这时它是误报，会把玩家训练成"真话也不敢信"。所以：不许撒谎时出现的 tense 降级为 neutral，
    让 tense 只在允许撒谎的区间出现，信号才单向可信。
    """
    if emotion == "tense" and not can_lie:
        return "neutral"
    return emotion


def parse(raw: str, *, affection_total: int, limit: int = REPLY_MAX_CHARS) -> NpcReply:
    """把模型输出变成 NpcReply。非法枚举值归一化，非法 reply 视为协议失败。

    limit 由调用方注入（config.reply_max_chars），不再偷偷用模块常量，
    否则改了配置也不生效——这条是 C-09 延迟约束的实际开关。
    """
    data = extract_json_object(raw)

    reply = str(data.get("reply") or "").strip()
    if not reply:
        raise ProtocolError("reply missing")

    emotion = str(data.get("emotion") or "neutral").strip().lower()
    action = str(data.get("action") or "none").strip().lower()

    raw_delta = data.get("affection_delta", 0)
    # 模型偶尔把 delta 写成字符串或小数，容错后再夹紧到 [-20, 20]
    try:
        delta = int(round(float(raw_delta)))
    except (TypeError, ValueError):
        delta = 0
    delta = max(-DELTA_CLAMP, min(DELTA_CLAMP, delta))

    return NpcReply(
        reply=clip_reply(reply, limit),
        emotion=emotion if emotion in EMOTIONS else "neutral",
        action=action if action in ACTIONS else "none",
        affection_delta=delta,
        affection_total=affection_total,
    )


def refusal(text: str, *, affection_total: int) -> NpcReply:
    """拒答/降级统一出口：固定 neutral + none + 0 好感变化，避免玩法状态被拒答污染。"""
    return NpcReply(
        reply=clip_reply(text),
        emotion="neutral",
        action="none",
        affection_delta=0,
        affection_total=affection_total,
    )
