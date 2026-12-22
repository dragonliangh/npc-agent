"""Embedding 客户端：OpenAI 兼容协议 + provider 预设。

- siliconflow：bge-m3（默认）
- zhipu：embedding-3（默认 2048 维；同一把 GLM Key 就能跑全套）

注意：换 embedding provider 必须重新 ingest —— 向量维度不同，旧索引作废。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import httpx


class EmbeddingError(RuntimeError):
    pass


@dataclass(frozen=True)
class EmbedPreset:
    name: str
    base_url: str
    default_model: str
    send_encoding_format: bool
    batch_size: int


EMBED_PRESETS: dict[str, EmbedPreset] = {
    "siliconflow": EmbedPreset(
        name="siliconflow",
        base_url="https://api.siliconflow.cn/v1",
        default_model="BAAI/bge-m3",
        send_encoding_format=True,
        batch_size=32,
    ),
    "zhipu": EmbedPreset(
        name="zhipu",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="embedding-3",
        send_encoding_format=False,  # 智谱不认这个字段，别多传
        batch_size=32,               # 官方上限 64，保守取 32
    ),
}


class EmbeddingClient:
    def __init__(
        self,
        api_key: str,
        *,
        provider: str = "siliconflow",
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        if provider not in EMBED_PRESETS:
            raise ValueError(f"未知 embedding provider: {provider}")
        preset = EMBED_PRESETS[provider]
        self.provider = preset.name
        self.api_key = api_key
        self.base_url = (base_url or preset.base_url).rstrip("/")
        self.model = model or preset.default_model
        self._preset = preset
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.available:
            raise EmbeddingError(f"missing API key for {self.provider}")
        if not texts:
            return []

        vectors: list[list[float]] = []
        size = self._preset.batch_size
        for start in range(0, len(texts), size):
            vectors.extend(self._embed_batch(texts[start : start + size]))
        if len(vectors) != len(texts):
            raise EmbeddingError(f"向量数量不符：{len(vectors)} != {len(texts)}")
        return vectors

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        payload: dict = {"model": self.model, "input": batch}
        if self._preset.send_encoding_format:
            payload["encoding_format"] = "float"

        try:
            resp = self._client.post(f"{self.base_url}/embeddings", json=payload)
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"network: {exc}") from exc
        if resp.status_code != 200:
            raise EmbeddingError(f"http {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        try:
            items = data["data"]
            items = sorted(items, key=lambda x: x.get("index", 0))
            return [_l2_normalize(item["embedding"]) for item in items]
        except (KeyError, TypeError) as exc:
            raise EmbeddingError("bad embedding response") from exc

    def close(self) -> None:
        self._client.close()


SiliconFlowEmbedder = EmbeddingClient


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [v / norm for v in vec]
