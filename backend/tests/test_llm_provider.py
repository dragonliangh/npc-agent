"""provider 预设与降级路径：不联网，靠替换 _post 验证请求体。"""
from __future__ import annotations

import pytest

from app.infra.embedder import EMBED_PRESETS, EmbeddingClient
from app.infra.llm_client import PRESETS, ChatClient, LLMError


def test_presets():
    assert PRESETS["deepseek"].supports_json_mode is True
    assert PRESETS["zhipu"].supports_json_mode is False  # GLM-4 系列不支持 response_format
    assert EMBED_PRESETS["zhipu"].send_encoding_format is False


def test_zhipu_client_defaults():
    client = ChatClient(api_key="k", provider="zhipu")
    assert client.base_url == "https://open.bigmodel.cn/api/paas/v4"
    assert client.json_mode is False
    assert client.model.startswith("glm-")


def test_payload_omits_response_format_without_json_mode():
    client = ChatClient(api_key="k", provider="zhipu")
    captured = {}

    def fake_post(payload):
        captured.update(payload)
        return {"choices": [{"message": {"content": '{"reply":"呔"}'}}]}

    client._post = fake_post
    raw = client.chat_json([{"role": "user", "content": "hi"}])
    assert "response_format" not in captured
    assert raw == '{"reply":"呔"}'


def test_drops_response_format_on_400_and_retries():
    client = ChatClient(api_key="k", provider="deepseek", json_mode=True)
    calls = []

    def fake_post(payload):
        calls.append(dict(payload))
        if len(calls) == 1:
            raise LLMError("http 400: response_format not supported")
        return {"choices": [{"message": {"content": '{"reply":"好"}'}}]}

    client._post = fake_post
    raw = client.chat_json([{"role": "user", "content": "hi"}])
    assert raw == '{"reply":"好"}'
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]
    assert client.json_mode is False  # 已降级，后续请求不再带


def test_empty_content_retries_once():
    client = ChatClient(api_key="k", provider="zhipu")
    replies = iter([{"choices": [{"message": {"content": ""}}]},
                    {"choices": [{"message": {"content": '{"reply":"来了"}'}}]}])

    client._post = lambda payload: next(replies)
    assert client.chat_json([{"role": "user", "content": "hi"}]) == '{"reply":"来了"}'


def test_missing_key_raises():
    client = ChatClient(api_key="", provider="zhipu")
    with pytest.raises(LLMError):
        client.chat_json([{"role": "user", "content": "hi"}])


def test_embed_batch_payload_zhipu_has_no_encoding_format():
    embedder = EmbeddingClient(api_key="k", provider="zhipu")
    captured = {}

    class FakeResp:
        status_code = 200

        @staticmethod
        def json():
            return {"data": [{"index": 0, "embedding": [3.0, 4.0]}]}

    class FakeHttp:
        @staticmethod
        def post(url, json):
            captured.update(json)
            captured["_url"] = url
            return FakeResp()

    embedder._client = FakeHttp()
    vectors = embedder.embed(["水帘洞"])
    assert "encoding_format" not in captured
    assert captured["_url"].endswith("/embeddings")
    # L2 归一化
    assert vectors[0] == pytest.approx([0.6, 0.8])
