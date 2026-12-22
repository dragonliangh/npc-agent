"""路由。异常语义见 docs/contract.md C-13（异常场景表）。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core.errors import ModelUnavailable

router = APIRouter()

MAX_MESSAGE_CHARS = 500


class ChatRequest(BaseModel):
    session_id: str = Field(default="demo", min_length=1, max_length=64)
    npc_id: str = Field(default="sunwukong", min_length=1, max_length=32)
    message: str


class ChatResponse(BaseModel):
    reply: str
    emotion: str
    action: str
    affection_delta: int
    affection_total: int
    state: dict
    refused: bool
    refusal_layer: str | None
    retrieval_max_score: float | None
    retrieval_cached: bool
    retrieval_degraded: bool
    json_failed: bool
    latency_ms: int


@router.get("/health")
def health(request: Request) -> dict:
    runtime = request.app.state.runtime
    return {
        "status": "ok",
        "llm": "ready" if runtime.llm.available else "missing_key",
        "chat_provider": runtime.llm.provider,
        "chat_model": runtime.llm.model,
        "json_mode": runtime.llm.json_mode,
        "embedding": "ready" if runtime.embedder.available else "missing_key",
        "embed_provider": runtime.embedder.provider,
        "embed_model": runtime.embedder.model,
        "chunks": runtime.store.count(),
        "threshold": runtime.retriever.retriever.threshold,
        "top_k": runtime.retriever.retriever.top_k,
    }


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, request: Request) -> ChatResponse:
    runtime = request.app.state.runtime

    message = (req.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail={"error": "empty_message"})
    if len(message) > MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=400, detail={"error": "message_too_long"})

    if not runtime.llm.available:
        # 依赖缺失是环境问题，不是角色问题：明确报错，不假装在对话
        raise HTTPException(status_code=503, detail={"error": "llm_unavailable"})

    try:
        result = runtime.engine.chat(req.session_id, req.npc_id, message)
    except ModelUnavailable as exc:
        # 余额不足 / 限流 / 鉴权失败：别用"走神了"掩盖，明确告诉调用方可以重试
        raise HTTPException(
            status_code=503,
            detail={"error": "llm_unavailable", "reason": str(exc)[:160]},
        )
    return ChatResponse(**result.to_dict())


@router.get("/state/{session_id}")
def get_state(session_id: str, request: Request, npc_id: str = "sunwukong") -> dict:
    runtime = request.app.state.runtime
    return runtime.states.get_or_create(session_id, npc_id).to_dict()


@router.post("/reset/{session_id}")
def reset(session_id: str, request: Request, npc_id: str = "sunwukong") -> dict:
    runtime = request.app.state.runtime
    conn = runtime.conn
    conn.execute("DELETE FROM sessions WHERE session_id=? AND npc_id=?", (session_id, npc_id))
    conn.execute("DELETE FROM turns WHERE session_id=? AND npc_id=?", (session_id, npc_id))
    conn.execute("DELETE FROM summaries WHERE session_id=? AND npc_id=?", (session_id, npc_id))
    conn.commit()
    return {"reset": True, "session_id": session_id}
