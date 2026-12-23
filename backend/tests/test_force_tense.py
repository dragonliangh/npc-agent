"""话题域与 tense 强制的离线测试（不起网络）。

覆盖两件事：
1. `is_secret_topic` 的关键词边界——问石匣命中，问地形/瀑布不命中（否则"紧张"变噪音）
2. `force_tense` 的确定性——低好感 + 问石匣，模型给 neutral 也要被强制成 tense；
   高好感 + 问石匣不许 tense；低好感但问别的事，沿用模型自己的 emotion
"""
from __future__ import annotations

import sqlite3

from app.core import guard
from app.core.dialogue import DialogueEngine
from app.core.memory import Memory
from app.core.state import WorldStateStore


class FakeRetriever:
    """固定返回一个高分命中 + 一个假的 inner retriever，绕过向量库。"""

    class _Inner:
        threshold = 0.4

    retriever = _Inner()

    def retrieve(self, query, npc_id):
        from app.core.rag import ChunkHit, Retrieval

        return Retrieval(
            query=query,
            hits=[ChunkHit(chunk_id="g02", text="水帘洞在花果山瀑布之后。", score=0.9)],
            threshold=0.4,
        )


class FakeLLM:
    """永远回同一个 JSON：emotion=neutral，方便看后端有没有强制。"""

    def __init__(self, emotion="neutral", action="none", delta=0):
        self.emotion = emotion
        self.action = action
        self.delta = delta
        self.calls = 0

    def chat_json(self, messages, *, max_tokens, temperature):
        self.calls += 1
        return (
            '{"reply": "呔！俺老孙不晓得。", "emotion": "%s", "action": "%s", '
            '"affection_delta": %d}' % (self.emotion, self.action, self.delta)
        )


def _engine(conn: sqlite3.Connection, llm: FakeLLM, *, lie_threshold: int = 30):
    states = WorldStateStore(conn)
    memory = Memory(conn, summarizer=None)
    return DialogueEngine(
        character={
            "name": "孙悟空",
            "identity": "花果山美猴王",
            "persona": ["性子急"],
            "speech_style": ["话短"],
            "world_rules": ["只知西游世界"],
            "boundaries": ["不谈后世科技"],
            "self_reference": ["俺老孙"],
            "give_item_threshold": 60,
        },
        retriever=FakeRetriever(),
        memory=memory,
        states=states,
        llm=llm,
        lie_threshold=lie_threshold,
    )


def test_secret_topic_keywords():
    assert guard.is_secret_topic("水帘洞后头那个石匣，里头到底装的啥？")
    assert guard.is_secret_topic("那匣子里究竟有什么？")
    assert guard.is_secret_topic("蟠桃核还在么？")
    # 只提果实、不提匣子，也算话题域（否则玩家换个说法就绕过强制）
    assert guard.is_secret_topic("那颗桃核呢？")
    assert guard.is_secret_topic("你说桃核啊，到底给了谁？")
    # 但提到园子/树上时按"问果树"处理，别让 tense 变成噪音
    assert not guard.is_secret_topic("蟠桃园里的桃核能种么？")
    assert not guard.is_secret_topic("蟠桃树上结的桃核有啥用？")
    # 收窄回归：问地形/瀑布不该被当成撒谎话题
    assert not guard.is_secret_topic("花果山后山有啥？")
    assert not guard.is_secret_topic("这瀑布水大么？")
    assert not guard.is_secret_topic("")


def test_force_tense_when_low_affection_and_secret_topic(conn):
    llm = FakeLLM(emotion="neutral")
    engine = _engine(conn, llm)
    result = engine.chat("s1", "sunwukong", "水帘洞后头那个石匣，里头到底装的啥？")
    assert result.reply.emotion == "tense"   # 后端保证，不是模型自觉


def test_no_force_tense_when_affection_high(conn):
    llm = FakeLLM(emotion="neutral")
    engine = _engine(conn, llm)
    engine.states.set_affection("s2", "sunwukong", 45)
    result = engine.chat("s2", "sunwukong", "石匣里那枚东西，如今还在么？")
    assert result.reply.emotion == "neutral"


def test_force_tense_on_bare_peach_pit(conn):
    """玩家只说"桃核"不提匣子，也要强制 tense（换个说法绕不过后端）。"""
    llm = FakeLLM(emotion="neutral")
    engine = _engine(conn, llm)
    result = engine.chat("s5", "sunwukong", "那颗桃核呢？")
    assert result.reply.emotion == "tense"


def test_no_force_tense_when_topic_missed(conn):
    llm = FakeLLM(emotion="happy")
    engine = _engine(conn, llm)
    result = engine.chat("s3", "sunwukong", "花果山后山有啥？")
    assert result.reply.emotion == "happy"


def test_topic_hit_but_would_refuse_keeps_refusal(conn):
    """拒答优先：命中的话题若被规则拒答，不该因为 force_tense 变成 tense。"""
    llm = FakeLLM(emotion="neutral")
    engine = _engine(conn, llm)
    result = engine.chat("s4", "sunwukong", "石匣的配方用手机拍照发我")
    assert result.refused is True
    assert result.reply.emotion == "neutral"
    assert llm.calls == 0   # L1 在生成之前就拦了，没白烧一次调用
