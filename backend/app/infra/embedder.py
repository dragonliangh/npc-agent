"""Embedding 客户端：OpenAI 兼容协议 + provider 预设。

- siliconflow：bge-m3（默认，中文效果好）
- zhipu：embedding-3（同 GLM Key，中文可用，2048 维）
- nvidia：nv-embedqa 系列（**英文语料为主**，中文检索会明显掉点，不建议做中文知识库）

NVIDIA 的 embedqa 模型强制区分 passage / query（官方警告：用错会大幅掉召回），
所以 embed() 带 kind 参数；OpenAI 兼容层用 `input_type` 字段传。
换 provider 必须重新 ingest —— 维度不同，旧索引作废。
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
    input_type_required: bool = False
    truncate: str | None = None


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
    "nvidia": EmbedPreset(
        name="nvidia",
        base_url="https://integrate.api.nvidia.com/v1",
        default_model="nvidia/llama-3.2-nv-embedqa-1b-v2",
        send_encoding_format=True,
        batch_size=16,
        input_type_required=True,
        truncate="END",              # 超长按尾部截断，避免整批 400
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

    def embed(self, texts: list[str], *, kind: str = "passage") -> list[list[float]]:
        """kind: passage=建索引用，query=检索时用。只有 NVIDIA 预设真正消费它。"""
        if not self.available:
            raise EmbeddingError(f"missing API key for {self.provider}")
        if not texts:
            return []

        vectors: list[list[float]] = []
        size = self._preset.batch_size
        for start in range(0, len(texts), size):
            vectors.extend(self._embed_batch(texts[start : start + size], kind))
        if len(vectors) != len(texts):
            raise EmbeddingError(f"向量数量不符：{len(vectors)} != {len(texts)}")
        return vectors

    def _embed_batch(self, batch: list[str], kind: str) -> list[list[float]]:
        payload: dict = {"model": self.model, "input": batch}
        if self._preset.send_encoding_format:
            payload["encoding_format"] = "float"
        if self._preset.input_type_required:
            payload["input_type"] = "query" if kind == "query" else "passage"
        if self._preset.truncate:
            payload["truncate"] = self._preset.truncate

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
