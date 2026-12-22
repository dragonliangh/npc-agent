"""对话模型客户端：OpenAI 兼容协议 + provider 预设。

支持：
- deepseek（deepseek-chat，JSON mode 可用）
- siliconflow（硅基流动，同一把 Key 还能跑 bge-m3 向量）
- zhipu（GLM 系列，/api/paas/v4，GLM-4 系列不支持 response_format）
- nvidia（NVIDIA NIM，JSON mode 只保证"合法 JSON"，可为空）

差异处理（这就是 provider 预设存在的理由）：
1. GLM-4 系列没有 `response_format=json_object`（文档：仅 GLM-5.3 及以上支持）
   → 预设里关掉 JSON mode，靠 prompt + protocol 的容错解析
   → 若服务端仍因 response_format 报 400，自动去掉该字段重试一次
2. temperature 两家都允许 0
3. 空 content 都要重试（JSON mode 的共性坑）
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from ..core.errors import ModelUnavailable


class LLMError(ModelUnavailable):
    """外部模型不可用/返回不合法。调用方决定降级话术。"""


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    default_model: str
    supports_json_mode: bool


PRESETS: dict[str, ProviderPreset] = {
    "deepseek": ProviderPreset(
        name="deepseek",
        base_url="https://api.deepseek.com",
        default_model="deepseek-chat",
        supports_json_mode=True,
    ),
    "siliconflow": ProviderPreset(
        name="siliconflow",
        base_url="https://api.siliconflow.cn/v1",
        default_model="deepseek-ai/DeepSeek-V3",
        # 硅基流动对部分模型支持 response_format=json_object；不支持的会回 400，
        # 客户端会自动摘掉该字段重试一次并把 json_mode 置 False。
        supports_json_mode=True,
    ),
    "zhipu": ProviderPreset(
        name="zhipu",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="glm-4.7",
        supports_json_mode=False,
    ),
    "nvidia": ProviderPreset(
        name="nvidia",
        base_url="https://integrate.api.nvidia.com/v1",
        default_model="deepseek-ai/deepseek-v3.1",
        # NIM 支持 response_format=json_object，但官方自己说它只保证"任意合法 JSON（可为空）"，
        # 不保证 schema；仍开启，因为配合 protocol 的容错 + 空内容重试更稳。
        supports_json_mode=True,
    ),
}


class ChatClient:
    def __init__(
        self,
        api_key: str,
        *,
        provider: str = "deepseek",
        base_url: str | None = None,
        model: str | None = None,
        json_mode: bool | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        if provider not in PRESETS:
            raise ValueError(f"未知 provider: {provider}")
        preset = PRESETS[provider]
        self.provider = preset.name
        self.api_key = api_key
        self.base_url = (base_url or preset.base_url).rstrip("/")
        self.model = model or preset.default_model
        self.json_mode = preset.supports_json_mode if json_mode is None else json_mode
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _post(self, payload: dict) -> dict:
        try:
            resp = self._client.post(f"{self.base_url}/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"network: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"http {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def _base_payload(self, messages: list[dict[str, str]], max_tokens: int, temperature: float) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> str:
        if not self.available:
            raise LLMError(f"missing API key for {self.provider}")

        payload = self._base_payload(messages, max_tokens, temperature)
        content = ""

        for attempt in range(3):
            try:
                data = self._post(payload)
            except LLMError as exc:
                # 服务端不认 response_format：摘掉再试一次（GLM-4 系列的常见情况）
                if self.json_mode and "response_format" in str(exc):
                    self.json_mode = False
                    payload.pop("response_format", None)
                    continue
                raise

            try:
                content = data["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError):
                content = ""

            if content.strip():
                return content

            if attempt == 0:
                payload = dict(payload)
                payload["messages"] = list(messages) + [
                    {"role": "system", "content": "请输出合法 json 对象，不要空回复。"}
                ]

        raise LLMError("empty content from model")

    def complete(self, prompt: str, *, max_tokens: int = 200) -> str:
        """纯文本补全，用于对话摘要（不要求 JSON）。"""
        if not self.available:
            raise LLMError(f"missing API key for {self.provider}")
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.0,
            "stream": False,
        }
        data = self._post(payload)
        try:
            return (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError) as exc:
            raise LLMError("bad response shape") from exc

    def close(self) -> None:
        self._client.close()


# 兼容旧名字：wiring 早期版本与文档里用的是 DeepSeekClient
DeepSeekClient = ChatClient
