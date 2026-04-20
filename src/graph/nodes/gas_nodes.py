from __future__ import annotations

import os
from pathlib import Path

from ..state import AnalysisState
from .common import (
    _build_llm,
    _get_sol_file_by_path,
    _ordered_file_paths,
    _parse_json_response,
    _trace,
)


_MAX_SOURCE_CHARS = 60_000


def prepare_gas_analysis(state: AnalysisState) -> dict:
    """初始化逐文件 Gas 分析状态，支持从 checkpoint 恢复。"""
    order = _ordered_file_paths(state)
    current = state.get("gas_analysis", {}) or {}
    current_index = min(int(current.get("files_analyzed", 0) or 0), len(order))
    if not current:
        current = {
            "optimizations": [],
            "estimated_total_saving": "N/A",
            "files_analyzed": 0,
        }

    return {
        "analysis_order": order,
        "current_file_index": current_index,
        "gas_analysis": current,
        "trace": [_trace(
            "prepare_gas_analysis",
            f"ready to optimize {len(order)} file(s)",
            completed=current_index,
            total=len(order),
        )],
    }


def gas_analyze_file(state: AnalysisState) -> dict:
    """
    Gas 优化分析节点（文件级 checkpoint 版本）。
    """
    from ...prompts.gas_optimization import GAS_OPTIMIZATION_PROMPT

    order = _ordered_file_paths(state)
    index = state.get("current_file_index", 0)
    if not order or index >= len(order):
        return {
            "trace": [_trace("gas_analyze_file", "no files left to optimize")],
        }

    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    llm = _build_llm()
    file_path = order[index]
    sol = _get_sol_file_by_path(state, file_path)
    content = sol.get("content", "")
    file_name = Path(file_path).name

    if len(content) > _MAX_SOURCE_CHARS:
        content = content[:_MAX_SOURCE_CHARS] + "\n\n// ... [truncated]"

    prompt = GAS_OPTIMIZATION_PROMPT.format(
        source_code=content,
        file_name=file_name,
    )

    optimizations: list[dict] = []
    try:
        response = llm.invoke(prompt)
        result = _parse_json_response(response.content)
        optimizations = result.get("optimizations", [])
        for opt in optimizations:
            opt.setdefault("file", file_path)
        print(
            f"[gas_analyze] ⛽ {file_name} — "
            f"{len(optimizations)} optimization(s) "
            f"({index + 1}/{len(order)})"
        )
    except Exception as e:
        print(f"[gas_analyze] ⚠️  {file_name}: {e}")

    existing = state.get("gas_analysis", {}) or {}
    all_optimizations = list(existing.get("optimizations", []))
    all_optimizations.extend(optimizations)
    gas_analysis = {
        "optimizations": all_optimizations,
        "files_analyzed": index + 1,
        "estimated_total_saving": f"Found {len(all_optimizations)} optimization opportunity(ies)",
    }

    return {
        "gas_analysis": gas_analysis,
        "trace": [_trace(
            "gas_analyze_file",
            f"optimized {file_name}",
            file=file_path,
            file_index=index,
            count=len(optimizations),
            model=model,
        )],
        "current_file_index": index + 1,
    }
