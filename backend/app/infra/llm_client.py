"""对话模型客户端（DeepSeek-V3 / deepseek-chat，JSON mode）。

三条硬约束（contract C-09 / C-12）：
1. temperature=0，response_format=json_object —— 结构化输出稳定优先
2. httpx.Client 长连接复用 —— 省 TLS 握手，直接改善 P50
3. 空 content 单独处理 —— DeepSeek JSON mode 的已知坑，重试一次仍空则抛错
"""
from __future__ import annotations

import httpx


class LLMError(RuntimeError):
    """外部模型不可用/返回不合法。调用方决定降级话术。"""


class DeepSeekClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        timeout_s: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        # 长连接复用：整个进程共用一个 Client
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
            raise LLMError(f"http {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> str:
        if not self.available:
            raise LLMError("missing DEEPSEEK_API_KEY")

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "stream": False,
        }

        content = ""
        for attempt in range(2):  # 空 content 重试一次
            data = self._post(payload)
            try:
                content = data["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError):
                content = ""
            if content.strip():
                return content
            if attempt == 0:
                # 补一句含 "json" 字样的提示再试（JSON mode 的格式前提）
                payload = dict(payload)
                payload["messages"] = list(messages) + [
                    {"role": "system", "content": "请输出合法 json 对象，不要空回复。"}
                ]
        raise LLMError("empty content from model")

    def complete(self, prompt: str, *, max_tokens: int = 200) -> str:
        """纯文本补全，用于对话摘要（不要求 JSON）。"""
        if not self.available:
            raise LLMError("missing DEEPSEEK_API_KEY")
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
