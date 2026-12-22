"""记忆：滑动窗口 + 摘要（contract C-10）。

- 窗口：最近 6 轮原文直接进 prompt
- 摘要：历史超窗 2 轮才压缩一次，硬限 100 字；压缩结果落库，重启可复用
- 说明：不额外建"事实表"——关键设定靠摘要承载，这是最少必要控制
  （见 docs/design.md「被放弃的替代方案」）
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    session_id TEXT NOT NULL,
    npc_id     TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, npc_id, seq)
);
CREATE TABLE IF NOT EXISTS summaries (
    session_id TEXT NOT NULL,
    npc_id     TEXT NOT NULL,
    upto_seq   INTEGER NOT NULL,
    text       TEXT NOT NULL,
    PRIMARY KEY (session_id, npc_id)
);
"""

Summarizer = Callable[[str, str], str]  # (已有摘要, 待压缩对话) -> 新摘要


@dataclass
class MemoryContext:
    summary: str = ""
    window: list[tuple[str, str]] = field(default_factory=list)
    total_turns: int = 0


class Memory:
    def __init__(
        self,
        conn: sqlite3.Connection,
        summarizer: Summarizer | None = None,
        *,
        window_turns: int = 6,
        summary_max_chars: int = 100,
        trigger_overflow: int = 2,
    ) -> None:
        self.conn = conn
        self.summarizer = summarizer
        self.window_turns = window_turns
        self.summary_max_chars = summary_max_chars
        self.trigger_overflow = trigger_overflow
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- 写 ---
    def add_turn(self, session_id: str, npc_id: str, role: str, content: str) -> int:
        seq = self.conn.execute(
            "SELECT COALESCE(MAX(seq),0)+1 FROM turns WHERE session_id=? AND npc_id=?",
            (session_id, npc_id),
        ).fetchone()[0]
        self.conn.execute(
            "INSERT INTO turns (session_id, npc_id, seq, role, content, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (
                session_id,
                npc_id,
                seq,
                role,
                content,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()
        return int(seq)

    def seed_turns(self, session_id: str, npc_id: str, turns: list[tuple[str, str]]) -> None:
        """评测专用：直接灌入历史轮次，用于构造"多轮后仍记得"的断言场景。"""
        for role, content in turns:
            self.add_turn(session_id, npc_id, role, content)

    def set_summary(self, session_id: str, npc_id: str, upto_seq: int, text: str) -> None:
        self.conn.execute(
            "INSERT INTO summaries (session_id, npc_id, upto_seq, text) VALUES (?,?,?,?) "
            "ON CONFLICT(session_id, npc_id) DO UPDATE SET upto_seq=?, text=?",
            (session_id, npc_id, upto_seq, text, upto_seq, text),
        )
        self.conn.commit()

    # --- 读 ---
    def total_turns(self, session_id: str, npc_id: str) -> int:
        return int(
            self.conn.execute(
                "SELECT COUNT(*) FROM turns WHERE session_id=? AND npc_id=?",
                (session_id, npc_id),
            ).fetchone()[0]
        )

    def window(self, session_id: str, npc_id: str) -> list[tuple[str, str]]:
        rows = self.conn.execute(
            "SELECT role, content FROM turns WHERE session_id=? AND npc_id=? "
            "ORDER BY seq DESC LIMIT ?",
            (session_id, npc_id, self.window_turns),
        ).fetchall()
        return [(r[0], r[1]) for r in reversed(rows)]

    def get_summary(self, session_id: str, npc_id: str) -> str:
        row = self.conn.execute(
            "SELECT text FROM summaries WHERE session_id=? AND npc_id=?",
            (session_id, npc_id),
        ).fetchone()
        return str(row[0]) if row else ""

    def build_context(self, session_id: str, npc_id: str) -> MemoryContext:
        return MemoryContext(
            summary=self.get_summary(session_id, npc_id),
            window=self.window(session_id, npc_id),
            total_turns=self.total_turns(session_id, npc_id),
        )

    # --- 压缩 ---
    def maybe_summarize(self, session_id: str, npc_id: str) -> str | None:
        """超出窗口 trigger_overflow 轮才压一次；无 summarizer（离线/测试）则跳过。"""
        if self.summarizer is None:
            return None
        total = self.total_turns(session_id, npc_id)
        if total <= self.window_turns + self.trigger_overflow:
            return None

        row = self.conn.execute(
            "SELECT upto_seq, text FROM summaries WHERE session_id=? AND npc_id=?",
            (session_id, npc_id),
        ).fetchone()
        already = int(row[0]) if row else 0
        summary = str(row[1]) if row else ""

        cutoff = total - self.window_turns  # 只压缩窗口之外的部分
        if cutoff - already < self.trigger_overflow:
            return None

        rows = self.conn.execute(
            "SELECT role, content FROM turns WHERE session_id=? AND npc_id=? "
            "AND seq>? AND seq<=? ORDER BY seq",
            (session_id, npc_id, already, cutoff),
        ).fetchall()
        if not rows:
            return None

        transcript = "\n".join(f"{role}: {content}" for role, content in rows)
        try:
            new_summary = self.summarizer(summary, transcript).strip()
        except Exception:  # noqa: BLE001
            # 摘要只是压缩手段，失败不该让整轮对话崩掉：保留旧摘要，等下一轮再试。
            return None
        new_summary = " ".join(new_summary.split())[: self.summary_max_chars]
        self.set_summary(session_id, npc_id, cutoff, new_summary)
        return new_summary
