"""
AnalysisState — shared data contract flowing through the LangGraph pipeline.

每个 node 函数接收完整的 state，只返回它修改的字段（dict）。
LangGraph 会自动合并（merge）返回值到 state 中。

trace 字段使用 Annotated[list, add]，表示追加语义：
每个 node 返回的 trace 列表会被 append 到全局 trace，而非覆盖。
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict


class AnalysisState(TypedDict):
    # ── 输入 ─────────────────────────────────────────────────
    input_type: Literal["local", "onchain"]  # 本地文件 or 链上地址
    input_path: str                           # 文件路径 or 合约地址
    network: Literal["mainnet", "sepolia"]   # 链上分析时使用

    # ── 预处理 ────────────────────────────────────────────────
    target_files: list[str] | None           # 用户指定要分析的文件（可选）
    sol_files: list[dict]                    # [{path, content, size_bytes}, ...]

    # ── 工具扫描结果（Day 2） ──────────────────────────────────
    slither_results: dict                    # Slither JSON 输出
    mythril_results: dict                    # Mythril JSON 输出
    solhint_results: dict                    # Solhint JSON 输出

    # ── LLM 分析结果（Day 4） ─────────────────────────────────
    analysis_order: list[str]               # 文件分析顺序（checkpoint 恢复时保持稳定）
    current_file_index: int                 # 当前阶段正在处理的文件索引（LLM / Gas 复用）
    file_analyses: list[dict]               # 每个文件的 LLM 分析结果

    # ── Gas 分析（Day 5） ─────────────────────────────────────
    gas_analysis: dict                      # Gas 优化建议

    # ── 报告输出（Day 6） ─────────────────────────────────────
    report: str                             # Markdown 格式的完整报告
    summary: dict                           # 摘要信息（severity counts 等）

    # ── 追踪（贯穿全程） ─────────────────────────────────────
    # operator.add 使得每次节点 append 不会覆盖，而是追加
    trace: Annotated[list[dict], operator.add]


def initial_state(
    input_path: str,
    input_type: Literal["local", "onchain"] = "local",
    network: Literal["mainnet", "sepolia"] = "mainnet",
    target_files: list[str] | None = None,
) -> AnalysisState:
    """创建一个空白的初始状态，供 graph.invoke() 使用。"""
    return AnalysisState(
        input_type=input_type,
        input_path=input_path,
        network=network,
        target_files=target_files,
        sol_files=[],
        analysis_order=[],
        current_file_index=0,
        slither_results={},
        mythril_results={},
        solhint_results={},
        file_analyses=[],
        gas_analysis={},
        report="",
        summary={},
        trace=[],
    )
