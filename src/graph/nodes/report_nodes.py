from __future__ import annotations

from ..state import AnalysisState
from .common import _trace


def generate_report(state: AnalysisState) -> dict:
    """
    报告生成节点。
    """
    from ...report.generator import generate_markdown_report

    print("[generate_report] 📝 generating report")

    report_md, summary = generate_markdown_report(state)
    total_issues = summary["tool_issues_total"]
    not_installed = summary["tools_not_installed"]

    print(
        f"[generate_report] ✅ overall_risk={summary['overall_risk']}, "
        f"llm_findings={summary['llm_total']}, "
        f"tool_issues={total_issues}, "
        f"gas_opts={summary['gas_optimizations']}"
    )

    return {
        "report": report_md,
        "summary": summary,
        "trace": [_trace(
            "generate_report",
            "report generated",
            overall_risk=summary["overall_risk"],
            llm_total=summary["llm_total"],
            tool_issues=total_issues,
            gas_optimizations=summary["gas_optimizations"],
            not_installed=not_installed,
        )],
    }
