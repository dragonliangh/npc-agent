"""HTTP 入口：uvicorn app.main:app --port 8000"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .config import Settings
from .wiring import build_runtime


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runtime = build_runtime(Settings.load())
    try:
        yield
    finally:
        app.state.runtime.close()


app = FastAPI(title="NPC Agent", version="0.1.0", lifespan=lifespan)

# UnityWebRequest 不走浏览器 CORS，这里开着是为了后续网页调试端
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
