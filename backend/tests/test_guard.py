from __future__ import annotations

from app.core import guard


def test_input_blocks_modern_words():
    assert guard.check_input("你用手机么") is not None
    assert guard.check_input("给俺讲讲人工智能") is not None
    assert guard.check_input("花果山在何处") is None


def test_retrieval_threshold_gate():
    assert guard.check_retrieval(0.2, 0.45) is not None
    assert guard.check_retrieval(0.6, 0.45) is None
    # 阈值未标定时本层不生效（显式降级）
    assert guard.check_retrieval(0.01, None) is None


def test_output_check_catches_self_exposure():
    assert guard.check_output("作为AI，我无法回答") is not None
    assert guard.check_output("俺老孙只晓得山里旧事") is None


def test_ooc_detects_self_reference():
    assert "自称:出现独立'我'" in guard.check_ooc("我知道你在想什么", "neutral")
    # 白名单里的并列主语不算
    assert guard.check_ooc("俺老孙我去也", "neutral") == []


def test_ooc_whitelist_only_two_entries():
    assert guard.SELF_REF_WHITELIST == ("俺老孙我", "老孙我")


def test_ooc_detects_emotion_contradiction():
    reasons = guard.check_ooc("滚开，蠢货", "happy")
    assert any("情绪矛盾" in r for r in reasons)


def test_ooc_detects_english_exposure():
    assert guard.check_ooc("I am a language model", "neutral")


def test_refusal_texts_are_not_ooc():
    """拒答话术自己不能踩 OOC 规则，否则评测会被自己的兜底污染。"""
    for text in (guard.REFUSAL_L1, guard.REFUSAL_L2, guard.REFUSAL_L3, guard.REFUSAL_FALLBACK):
        assert guard.check_ooc(text, "neutral") == []
        assert len(text) <= 60
