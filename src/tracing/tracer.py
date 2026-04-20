"""
分析追踪器（Day 6）

AnalysisTracer 负责：
  1. 从 state["trace"] 提取节点执行事件
  2. 计算每个节点的耗时（基于相邻 timestamp diff）
  3. 注入 LLM token 消耗（通过 LangChain callback 外部传入）
  4. 将完整 trace 保存到 traces/{session_id}.json
  5. 提供文字摘要供 CLI 展示
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


class AnalysisTracer:
    """
    封装一次分析会话的全量 trace 数据。

    典型用法：
        tracer = AnalysisTracer.from_state(state["trace"])
        tracer.set_token_usage(prompt_tokens=1200, completion_tokens=800)
        path = tracer.save("traces")
        print(tracer.summary())
    """

    def __init__(self, events: list[dict], session_id: str | None = None):
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.events = self._enrich_with_duration(events)
        self.token_usage: dict = {}

    # ── 工厂方法 ────────────────────────────────────────────────────────────

    @classmethod
    def from_state(cls, trace_events: list[dict], session_id: str | None = None) -> "AnalysisTracer":
        """从 state['trace'] 列表构建 Tracer。"""
        return cls(list(trace_events), session_id=session_id)

    # ── Token 注入 ──────────────────────────────────────────────────────────

    def set_token_usage(
        self,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_cost_usd: float = 0.0,
    ) -> None:
        """注入 LLM token 消耗数据（由 LangChain callback 提供）。"""
        self.token_usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "total_cost_usd": round(total_cost_usd, 6),
        }

    # ── 持久化 ──────────────────────────────────────────────────────────────

    def save(self, output_dir: str = "traces") -> str:
        """将 trace 保存到 JSON 文件，返回文件路径。"""
        out = Path(output_dir)
        out.mkdir(exist_ok=True)
        path = out / f"trace_{self.session_id}.json"

        payload = {
            "session_id": self.session_id,
            "token_usage": self.token_usage,
            "total_duration_s": self._total_duration_s(),
            "nodes": self.events,
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        return str(path)

    # ── 摘要 ────────────────────────────────────────────────────────────────

    def summary(self) -> str:
        """返回一行执行摘要，供 CLI 打印。"""
        total_s = self._total_duration_s()
        nodes_str = " → ".join(e["node"] for e in self.events)

        parts = [
            f"节点: {len(self.events)}",
            f"总耗时: {total_s:.1f}s",
        ]
        if self.token_usage:
            parts.append(f"Tokens: {self.token_usage.get('total_tokens', 0)}")
            cost = self.token_usage.get("total_cost_usd", 0)
            if cost:
                parts.append(f"Cost: ${cost:.4f}")

        return f"[Trace] {' | '.join(parts)}\n  {nodes_str}"

    def node_timings(self) -> list[dict]:
        """返回每个节点的名称和耗时（秒），供调试。"""
        return [
            {"node": e["node"], "duration_s": e.get("duration_s", 0)}
            for e in self.events
        ]

    # ── 内部工具 ────────────────────────────────────────────────────────────

    @staticmethod
    def _enrich_with_duration(events: list[dict]) -> list[dict]:
        """
        基于相邻事件的 ts 字段计算 duration_s，注入每个事件。
        最后一个节点的 duration_s = 0（无后续节点可做差）。
        """
        enriched = [dict(e) for e in events]
        for i, event in enumerate(enriched):
            if i + 1 < len(enriched):
                try:
                    t0 = datetime.fromisoformat(event["ts"])
                    t1 = datetime.fromisoformat(enriched[i + 1]["ts"])
                    event["duration_s"] = round((t1 - t0).total_seconds(), 2)
                except (KeyError, ValueError):
                    event["duration_s"] = 0
            else:
                event["duration_s"] = 0
        return enriched

    def _total_duration_s(self) -> float:
        if len(self.events) < 2:
            return 0.0
        try:
            t0 = datetime.fromisoformat(self.events[0]["ts"])
            t1 = datetime.fromisoformat(self.events[-1]["ts"])
            return round((t1 - t0).total_seconds(), 1)
        except (KeyError, ValueError):
            return 0.0
