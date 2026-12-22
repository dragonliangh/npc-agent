"""Embedding 客户端：硅基流动 bge-m3（云端 API，本机零算力占用）。

输出做 L2 归一化，这样 Chroma 的 cosine 距离与"相似度 = 1 - 距离"对得上。
"""
from __future__ import annotations

import math

import httpx


class EmbeddingError(RuntimeError):
    pass


class SiliconFlowEmbedder:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.siliconflow.cn/v1",
        model: str = "BAAI/bge-m3",
        timeout_s: float = 30.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.available:
            raise EmbeddingError("missing SILICONFLOW_API_KEY")
        if not texts:
            return []

        try:
            resp = self._client.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": texts, "encoding_format": "float"},
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"network: {exc}") from exc
        if resp.status_code != 200:
            raise EmbeddingError(f"http {resp.status_code}: {resp.text[:200]}")

        data = resp.json()
        try:
            items = sorted(data["data"], key=lambda x: x.get("index", 0))
            vectors = [item["embedding"] for item in items]
        except (KeyError, TypeError) as exc:
            raise EmbeddingError("bad embedding response") from exc

        return [_l2_normalize(vec) for vec in vectors]

    def close(self) -> None:
        self._client.close()


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [v / norm for v in vec]
