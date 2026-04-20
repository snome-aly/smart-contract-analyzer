from __future__ import annotations

import os
from pathlib import Path

from ..state import AnalysisState
from .common import (
    _build_llm,
    _format_findings,
    _get_sol_file_by_path,
    _ordered_file_paths,
    _parse_json_response,
    _trace,
)


_MAX_SOURCE_CHARS = 60_000


def prepare_llm_analysis(state: AnalysisState) -> dict:
    """初始化逐文件 LLM 分析状态，支持从 checkpoint 恢复。"""
    order = _ordered_file_paths(state)
    current_index = min(len(state.get("file_analyses", [])), len(order))
    return {
        "analysis_order": order,
        "current_file_index": current_index,
        "trace": [_trace(
            "prepare_llm_analysis",
            f"ready to analyze {len(order)} file(s)",
            completed=current_index,
            total=len(order),
        )],
    }


def llm_analyze_file(state: AnalysisState) -> dict:
    """
    LLM 安全分析节点（文件级 checkpoint 版本）。
    """
    from ...prompts.security_analysis import SECURITY_ANALYSIS_PROMPT

    order = _ordered_file_paths(state)
    index = state.get("current_file_index", 0)
    if not order or index >= len(order):
        return {
            "trace": [_trace("llm_analyze_file", "no files left to analyze")],
        }

    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    llm = _build_llm()
    file_path = order[index]
    sol = _get_sol_file_by_path(state, file_path)
    content = sol.get("content", "")

    if len(content) > _MAX_SOURCE_CHARS:
        content = content[:_MAX_SOURCE_CHARS] + "\n\n// ... [truncated for LLM context limit]"

    prompt = SECURITY_ANALYSIS_PROMPT.format(
        source_code=content,
        slither_findings=_format_findings(state.get("slither_results", {}), file_path),
        mythril_findings=_format_findings(state.get("mythril_results", {}), file_path),
        solhint_findings=_format_findings(state.get("solhint_results", {}), file_path),
    )

    try:
        response = llm.invoke(prompt)
        analysis = _parse_json_response(response.content)
    except Exception as e:
        print(f"[llm_analyze] ⚠️  {Path(file_path).name}: {e}")
        analysis = {"error": str(e), "parse_error": True}

    finding_count = len(analysis.get("confirmed_findings", [])) + len(
        analysis.get("additional_findings", [])
    )
    print(
        f"[llm_analyze] ✅ {Path(file_path).name} — "
        f"overall_risk={analysis.get('overall_risk', 'N/A')}, "
        f"{finding_count} finding(s) "
        f"({index + 1}/{len(order)})"
    )

    file_analyses = list(state.get("file_analyses", []))
    file_analyses = [fa for fa in file_analyses if fa.get("file") != file_path]
    file_analyses.append({"file": file_path, "analysis": analysis})

    return {
        "file_analyses": file_analyses,
        "trace": [_trace(
            "llm_analyze_file",
            f"analyzed {Path(file_path).name}",
            file=file_path,
            file_index=index,
            files_analyzed=len(file_analyses),
            model=model,
            finding_count=finding_count,
        )],
        "current_file_index": index + 1,
    }
