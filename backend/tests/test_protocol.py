from __future__ import annotations

import pytest

from app.core.protocol import ProtocolError, clip_reply, parse, refusal


def test_parse_valid():
    raw = '{"reply":"呔，来者何人？","emotion":"angry","action":"none","affection_delta":-3}'
    reply = parse(raw, affection_total=10)
    assert reply.reply == "呔，来者何人？"
    assert reply.emotion == "angry"
    assert reply.affection_delta == -3
    assert reply.affection_total == 10


def test_parse_fenced_and_noisy():
    fenced = '```json\n{"reply":"罢了。","emotion":"neutral","action":"none"}\n```'
    assert parse(fenced, affection_total=0).reply == "罢了。"

    noisy = '好的，这是结果：{"reply":"走吧。","emotion":"sad"} 完毕'
    assert parse(noisy, affection_total=0).emotion == "sad"


def test_parse_invalid_raises():
    with pytest.raises(ProtocolError):
        parse("", affection_total=0)
    with pytest.raises(ProtocolError):
        parse("俺老孙不识字", affection_total=0)
    with pytest.raises(ProtocolError):
        parse('{"reply":""}', affection_total=0)


def test_enum_normalization_and_delta_clamp():
    raw = '{"reply":"好。","emotion":"ecstatic","action":"dance","affection_delta":99}'
    reply = parse(raw, affection_total=0)
    assert reply.emotion == "neutral"
    assert reply.action == "none"
    assert reply.affection_delta == 20  # 夹到上限


def test_delta_from_string():
    assert parse('{"reply":"好。","affection_delta":"7"}', affection_total=0).affection_delta == 7


def test_clip_reply_60():
    long_text = "俺老孙" + "说" * 100
    clipped = clip_reply(long_text)
    assert len(clipped) <= 60


def test_refusal_is_state_neutral():
    reply = refusal("俺老孙不晓得。", affection_total=42)
    assert reply.action == "none"
    assert reply.affection_delta == 0
    assert reply.emotion == "neutral"
    assert reply.affection_total == 42
