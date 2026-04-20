from __future__ import annotations

from ..state import AnalysisState
from .common import _ordered_file_paths


def route_by_input_type(state: AnalysisState) -> str:
    """
    根据 input_type 决定走 load_local 还是 fetch_onchain。
    """
    if state["input_type"] == "local":
        return "load_local"
    return "fetch_onchain"


def route_llm_progress(state: AnalysisState) -> str:
    """根据当前文件索引决定继续 LLM 分析还是进入 Gas 阶段。"""
    if state.get("current_file_index", 0) < len(_ordered_file_paths(state)):
        return "llm_analyze_file"
    return "prepare_gas_analysis"


def route_gas_progress(state: AnalysisState) -> str:
    """根据当前文件索引决定继续 Gas 分析还是生成报告。"""
    if state.get("current_file_index", 0) < len(_ordered_file_paths(state)):
        return "gas_analyze_file"
    return "generate_report"
