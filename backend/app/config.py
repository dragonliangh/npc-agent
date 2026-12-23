"""集中配置。只做“读环境变量 + 路径常量”，不掺业务逻辑。

约定：core/ 里的模块不 import 本文件，配置由调用方（cli.py / main.py / scripts）
注入，保证内核与传输层、部署方式解耦。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass
class Settings:
    # --- 路径 ---
    data_dir: Path = BACKEND_DIR / "data"
    db_path: Path = BACKEND_DIR / "data" / "npc_agent.db"
    chroma_dir: Path = BACKEND_DIR / "data" / "chroma"
    calibration_path: Path = BACKEND_DIR / "data" / "calibration.json"

    # --- 对话模型（provider: deepseek / zhipu）---
    chat_provider: str = "deepseek"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_json_mode: bool | None = None  # None=按 provider 预设；True/False=强制
    llm_timeout_s: float = 60.0

    # --- 向量模型（provider: siliconflow / zhipu）---
    embed_provider: str = "siliconflow"
    embed_api_key: str = ""
    embed_base_url: str = "https://api.siliconflow.cn/v1"
    embed_model: str = "BAAI/bge-m3"

    # --- 检索 ---
    top_k: int = 3
    # None 表示尚未标定：拒答第二层自动降级为“只按第三层输出校验”，
    # 并在 /health 与日志里显式提示“阈值未标定”。见 docs/contract.md C-07。
    similarity_threshold: float | None = None

    # --- 记忆 ---
    window_turns: int = 6          # 最近 6 轮原文进 prompt
    summary_max_chars: int = 100   # 摘要硬上限，直接决定 prompt 长度
    summary_trigger_overflow: int = 2  # 超出窗口 2 轮才压一次，避免每轮都调摘要

    # --- 输出与延迟约束（P50 < 3s 的实现约束，见 contract C-09）---
    # 回复字数直接决定解码时间：实测 60 字 P50 2950ms，45 字 P50 2466ms，
    # 31 条用例质量无差异，故默认 45（可用 NPC_REPLY_MAX_CHARS 覆盖）。
    reply_max_chars: int = 45
    # reply 硬限 60 字 + 3 个枚举字段，实测输出 JSON 在 90 token 以内；
    # 256 会白等模型"想写长"，压到 180 留余量又不拖延迟（见 docs/contract.md C-09）。
    max_tokens: int = 180
    temperature: float = 0.0

    # --- 玩法参数（docs/gameplay.md）---
    affection_min: int = -100
    affection_max: int = 100
    lie_threshold: int = 30      # 好感度 < 30 时允许撒谎/敷衍
    hostile_threshold: int = -30  # 好感度 <= -30 触发 attack

    # --- 角色 ---
    default_npc_id: str = "sunwukong"
    characters_dir: Path = BACKEND_DIR / "data" / "characters"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()

        # 对话 provider：deepseek（默认）/ siliconflow / zhipu（GLM）/ nvidia（NIM）
        s.chat_provider = _env("CHAT_PROVIDER", "deepseek").lower()
        if s.chat_provider == "zhipu":
            s.llm_api_key = _env("ZHIPU_API_KEY")
            s.llm_base_url = _env("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
            s.llm_model = _env("ZHIPU_MODEL", "glm-4.7")
        elif s.chat_provider == "siliconflow":
            s.llm_api_key = _env("SILICONFLOW_API_KEY")
            s.llm_base_url = _env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1")
            s.llm_model = _env("SILICONFLOW_CHAT_MODEL", "deepseek-ai/DeepSeek-V3")
        elif s.chat_provider == "nvidia":
            s.llm_api_key = _env("NVIDIA_API_KEY")
            s.llm_base_url = _env("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
            s.llm_model = _env("NVIDIA_MODEL", "deepseek-ai/deepseek-v3.1")
        else:
            s.llm_api_key = _env("DEEPSEEK_API_KEY")
            s.llm_base_url = _env("DEEPSEEK_BASE_URL", s.llm_base_url)
            s.llm_model = _env("DEEPSEEK_MODEL", s.llm_model)

        json_mode = _env("NPC_JSON_MODE", "auto").lower()
        s.llm_json_mode = None if json_mode == "auto" else json_mode in ("1", "on", "true")

        # 向量 provider：siliconflow（bge-m3）/ zhipu（embedding-3）/ nvidia（nv-embedqa）
        s.embed_provider = _env("EMBED_PROVIDER", "siliconflow").lower()
        if s.embed_provider == "zhipu":
            s.embed_api_key = _env("ZHIPU_API_KEY")
            s.embed_base_url = _env("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
            s.embed_model = _env("EMBEDDING_MODEL", "embedding-3")
        elif s.embed_provider == "nvidia":
            s.embed_api_key = _env("NVIDIA_API_KEY")
            s.embed_base_url = _env("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
            s.embed_model = _env("EMBEDDING_MODEL", "nvidia/llama-3.2-nv-embedqa-1b-v2")
        else:
            s.embed_api_key = _env("SILICONFLOW_API_KEY")
            s.embed_base_url = _env("SILICONFLOW_BASE_URL", s.embed_base_url)
            s.embed_model = _env("EMBEDDING_MODEL", s.embed_model)

        s.top_k = int(_env("NPC_TOP_K", str(s.top_k)))
        # 延迟开关：回复字数是解码时间的主导项（平台调度底噪实测 ~1.1s，
        # 其余基本随输出长度线性增长），所以暴露成环境变量便于 A/B。
        s.reply_max_chars = int(_env("NPC_REPLY_MAX_CHARS", str(s.reply_max_chars)))
        s.max_tokens = int(_env("NPC_MAX_TOKENS", str(s.max_tokens)))
        if os.getenv("NPC_DATA_DIR"):
            s.data_dir = Path(os.environ["NPC_DATA_DIR"])
            s.db_path = s.data_dir / "npc_agent.db"
            s.chroma_dir = s.data_dir / "chroma"
            s.calibration_path = s.data_dir / "calibration.json"
        return s


def settings_for_tests(tmp_dir: Path) -> Settings:
    """测试/离线跑用：把落盘路径指向临时目录，避免污染真实数据。"""
    return Settings(
        data_dir=tmp_dir,
        db_path=tmp_dir / "npc_agent.db",
        chroma_dir=tmp_dir / "chroma",
        calibration_path=tmp_dir / "calibration.json",
    )
