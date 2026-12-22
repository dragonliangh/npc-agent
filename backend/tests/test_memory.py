from __future__ import annotations

from app.core.memory import Memory


def _fake_summarizer(previous: str, transcript: str) -> str:
    # 故意返回超长文本，验证摘要被硬截到 100 字
    return (previous + transcript.replace("\n", " ")) * 3


def test_window_keeps_last_n(conn):
    memory = Memory(conn, window_turns=6)
    for i in range(10):
        memory.add_turn("s1", "sunwukong", "user", f"问题{i}")
    window = memory.window("s1", "sunwukong")
    assert len(window) == 6
    assert window[-1] == ("user", "问题9")


def test_summary_not_triggered_below_overflow(conn):
    memory = Memory(conn, summarizer=_fake_summarizer, window_turns=6, trigger_overflow=2)
    for i in range(7):
        memory.add_turn("s1", "sunwukong", "user", f"问题{i}")
    assert memory.maybe_summarize("s1", "sunwukong") is None


def test_summary_triggered_and_capped(conn):
    memory = Memory(conn, summarizer=_fake_summarizer, window_turns=6, trigger_overflow=2, summary_max_chars=100)
    memory.add_turn("s1", "sunwukong", "user", "俺老孙后山有棵千年桃树")
    for i in range(10):
        memory.add_turn("s1", "sunwukong", "user", f"闲话{i}")
    summary = memory.maybe_summarize("s1", "sunwukong")
    assert summary is not None
    assert len(summary) <= 100
    assert memory.get_summary("s1", "sunwukong") == summary


def test_no_summarizer_is_noop(conn):
    memory = Memory(conn, summarizer=None, window_turns=2, trigger_overflow=1)
    for i in range(6):
        memory.add_turn("s1", "sunwukong", "user", f"t{i}")
    assert memory.maybe_summarize("s1", "sunwukong") is None


def test_seed_turns_and_context(conn):
    memory = Memory(conn, window_turns=2)
    memory.seed_turns("s1", "sunwukong", [("user", "a"), ("npc", "b"), ("user", "c")])
    ctx = memory.build_context("s1", "sunwukong")
    assert ctx.total_turns == 3
    assert ctx.window == [("npc", "b"), ("user", "c")]


def test_summarizer_failure_keeps_old_summary(conn):
    """摘要调用失败（余额/限流）不该把整轮对话打崩，旧摘要保留、返回 None。"""
    from app.core.errors import ModelUnavailable

    def boom(previous: str, transcript: str) -> str:
        raise ModelUnavailable("http 402: balance insufficient")

    memory = Memory(conn, summarizer=boom, window_turns=2, trigger_overflow=1)
    for i in range(6):
        memory.add_turn("s1", "sunwukong", "user", f"t{i}")
    assert memory.maybe_summarize("s1", "sunwukong") is None
    assert memory.get_summary("s1", "sunwukong") in (None, "")
