"""
Markdown 报告生成器（Day 5）

将 AnalysisState 中的所有结果组装为一份结构化 Markdown 报告：
  1. 报告头
  2. Executive Summary（LLM 风险总览）
  3. LLM 深度安全分析（每文件：确认漏洞 / 额外发现 / 误报）
  4. Gas 优化建议
  5. 工具扫描原始结果（Slither / Mythril / Solhint）
  6. Pipeline Trace
"""

from __future__ import annotations

import datetime
from pathlib import Path


# ── 常量 ──────────────────────────────────────────────────────────────────────

_LLM_SEV_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
_LLM_SEV_EMOJI = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢", "Info": "🔵"}
_PRIORITY_EMOJI = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}

_TOOL_SEV_ORDER = {"High": 0, "Medium": 1, "Low": 2, "Info": 3}
_TOOL_SEV_EMOJI = {"High": "🔴", "Medium": "🟠", "Low": "🟡", "Info": "🔵"}


# ── 公开入口 ──────────────────────────────────────────────────────────────────

def generate_markdown_report(state: dict) -> tuple[str, dict]:
    """
    生成完整 Markdown 报告，同时返回 summary 统计字典。

    Returns:
        (report_md, summary)
    """
    sections: list[str] = []

    sections.append(_header_section(state))

    llm_md, llm_counts = _executive_summary_section(state)
    sections.append(llm_md)

    if state.get("file_analyses"):
        sections.append(_llm_analysis_section(state["file_analyses"]))

    gas = state.get("gas_analysis", {})
    if gas.get("optimizations"):
        sections.append(_gas_section(gas))

    sections.append(_tool_scan_section(state))
    sections.append(_trace_section(state.get("trace", [])))

    report_md = "\n\n---\n\n".join(sections)
    summary = _build_summary(state, llm_counts)
    return report_md, summary


# ── 各节生成函数 ──────────────────────────────────────────────────────────────

def _header_section(state: dict) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    mode = "本地文件" if state.get("input_type") == "local" else "链上合约"
    return "\n".join([
        "# Smart Contract Security Analysis Report",
        "",
        "| | |",
        "|---|---|",
        f"| **分析时间** | {now} |",
        f"| **分析目标** | `{state.get('input_path', 'N/A')}` |",
        f"| **分析模式** | {mode} |",
        f"| **合约文件** | {len(state.get('sol_files', []))} 个 |",
    ])


def _executive_summary_section(state: dict) -> tuple[str, dict]:
    """返回 (markdown, llm_counts)"""
    file_analyses = state.get("file_analyses", [])

    counts: dict[str, int] = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    file_summaries: list[str] = []

    for fa in file_analyses:
        analysis = fa.get("analysis", {})
        if analysis.get("parse_error"):
            continue

        all_findings = (
            analysis.get("confirmed_findings", [])
            + analysis.get("additional_findings", [])
        )
        for finding in all_findings:
            sev = finding.get("severity", "Low")
            if sev in counts:
                counts[sev] += 1

        summary_text = analysis.get("summary", "")
        if summary_text:
            fname = Path(fa["file"]).name
            file_summaries.append(f"> **{fname}**: {summary_text}")

    overall = _determine_overall_risk(counts)
    emoji = _LLM_SEV_EMOJI.get(overall, "")

    lines = [
        "## 风险总览 (Executive Summary)",
        "",
        f"**综合风险评级**: {emoji} **{overall}**",
        "",
        "| 级别 | LLM 确认数 |",
        "|------|-----------|",
        f"| 🔴 Critical | {counts['Critical']} |",
        f"| 🟠 High     | {counts['High']} |",
        f"| 🟡 Medium   | {counts['Medium']} |",
        f"| 🟢 Low      | {counts['Low']} |",
    ]

    if file_summaries:
        lines += ["", "### 分析摘要", ""]
        lines.extend(file_summaries)

    return "\n".join(lines), counts


def _llm_analysis_section(file_analyses: list[dict]) -> str:
    lines = ["## LLM 深度安全分析"]

    for fa in file_analyses:
        file_name = Path(fa["file"]).name
        analysis = fa.get("analysis", {})

        lines += ["", f"### {file_name}"]

        if analysis.get("parse_error"):
            err = analysis.get("error") or analysis.get("raw_response", "")[:200]
            lines += ["", f"> ⚠️ LLM 响应解析失败：{err}", ""]
            continue

        overall_risk = analysis.get("overall_risk", "N/A")
        emoji = _LLM_SEV_EMOJI.get(overall_risk, "")
        lines += [f"**综合风险**: {emoji} {overall_risk}", ""]

        # 合并 confirmed + additional，按严重程度排序
        confirmed = analysis.get("confirmed_findings", [])
        additional = analysis.get("additional_findings", [])
        all_findings = confirmed + additional
        all_findings.sort(
            key=lambda x: _LLM_SEV_ORDER.get(x.get("severity", "Low"), 99)
        )

        if all_findings:
            lines += ["#### 确认漏洞", ""]
            for finding in all_findings:
                lines.extend(_render_finding(finding))
        else:
            lines += ["*未发现确认漏洞。*", ""]

        false_positives = analysis.get("false_positives", [])
        if false_positives:
            lines += ["#### 工具误报 (False Positives)", ""]
            for fp in false_positives:
                original = fp.get("original_finding", "")[:120]
                reason = fp.get("reason", "")
                lines.append(f"- ~~{original}~~")
                if reason:
                    lines.append(f"  - 判断依据：{reason}")
            lines.append("")

    return "\n".join(lines)


def _render_finding(finding: dict) -> list[str]:
    """将单个 finding 渲染为 Markdown 列表块。"""
    sev = finding.get("severity", "Low")
    emoji = _LLM_SEV_EMOJI.get(sev, "⚪")
    fid = finding.get("id", "?")
    title = finding.get("title", "?")
    category = finding.get("category", "")
    source = finding.get("source", "")

    lines: list[str] = [f"##### {emoji} [{sev}] `{fid}` — {title}"]

    meta_parts = []
    if category:
        meta_parts.append(f"**分类**: {category}")
    if source:
        meta_parts.append(f"**来源**: {source}")
    if meta_parts:
        lines.append("- " + " | ".join(meta_parts))

    if desc := finding.get("description", ""):
        lines.append(f"- **描述**: {desc}")

    if impact := finding.get("impact", ""):
        lines.append(f"- **影响**: {impact}")

    loc = finding.get("location", {})
    if loc:
        loc_file = loc.get("file", "")
        loc_lines = loc.get("lines", [])
        loc_str = loc_file
        if loc_lines:
            loc_str += " L" + "-".join(str(l) for l in loc_lines)
        if loc_str.strip():
            lines.append(f"- **位置**: `{loc_str.strip()}`")

    if fix := finding.get("fix_suggestion", ""):
        lines.append("- **修复建议**:")
        # 如果包含换行（多行代码），用代码块包裹
        if "\n" in fix:
            lines.append("  ```solidity")
            for fix_line in fix.split("\n")[:15]:
                lines.append(f"  {fix_line}")
            lines.append("  ```")
        else:
            lines.append(f"  `{fix}`")

    lines.append("")
    return lines


def _gas_section(gas_analysis: dict) -> str:
    lines = [
        "## Gas 优化建议",
        "",
        f"**预计总节省**: {gas_analysis.get('estimated_total_saving', 'N/A')}",
        "",
    ]

    optimizations = list(gas_analysis.get("optimizations", []))
    _priority_order = {"High": 0, "Medium": 1, "Low": 2}
    optimizations.sort(
        key=lambda x: _priority_order.get(x.get("priority", "Low"), 99)
    )

    for opt in optimizations:
        oid = opt.get("id", "?")
        title = opt.get("title", "?")
        priority = opt.get("priority", "")
        saving = opt.get("estimated_saving", "")
        explanation = opt.get("explanation", "")
        current_code = opt.get("current_code", "")
        optimized_code = opt.get("optimized_code", "")
        loc = opt.get("location", {})

        emoji = _PRIORITY_EMOJI.get(priority, "⚪")
        lines.append(f"### {emoji} `{oid}` — {title}")

        if priority:
            lines.append(f"- **优先级**: {priority}")
        if saving:
            lines.append(f"- **预计节省**: {saving}")
        if loc:
            loc_file = loc.get("file", "")
            loc_lines = loc.get("lines", [])
            loc_str = loc_file
            if loc_lines:
                loc_str += " L" + "-".join(str(l) for l in loc_lines)
            if loc_str.strip():
                lines.append(f"- **位置**: `{loc_str.strip()}`")
        if explanation:
            lines.append(f"- **说明**: {explanation}")

        if current_code:
            lines += ["", "**优化前**:", "```solidity"]
            lines.extend(current_code.split("\n")[:10])
            lines.append("```")

        if optimized_code:
            lines += ["**优化后**:", "```solidity"]
            lines.extend(optimized_code.split("\n")[:10])
            lines += ["```", ""]
        else:
            lines.append("")

    return "\n".join(lines)


def _tool_scan_section(state: dict) -> str:
    slither = state.get("slither_results", {})
    mythril = state.get("mythril_results", {})
    solhint = state.get("solhint_results", {})

    all_issues: list[dict] = (
        slither.get("issues", [])
        + mythril.get("issues", [])
        + solhint.get("issues", [])
    )
    all_issues.sort(
        key=lambda x: _TOOL_SEV_ORDER.get(x.get("severity", "Info"), 99)
    )

    counts: dict[str, int] = {"High": 0, "Medium": 0, "Low": 0, "Info": 0}
    for issue in all_issues:
        sev = issue.get("severity", "Info")
        counts[sev] = counts.get(sev, 0) + 1

    not_installed = [
        name
        for name, res in [("slither", slither), ("mythril", mythril), ("solhint", solhint)]
        if res.get("status") == "not_installed"
    ]
    all_errors = (
        slither.get("errors", []) + mythril.get("errors", []) + solhint.get("errors", [])
    )

    lines = [
        "## 工具扫描结果 (Tool Scan)",
        "",
        "| Severity | Count |",
        "|----------|-------|",
        f"| 🔴 High   | {counts['High']} |",
        f"| 🟠 Medium | {counts['Medium']} |",
        f"| 🟡 Low    | {counts['Low']} |",
        f"| 🔵 Info   | {counts['Info']} |",
        f"| **Total** | **{len(all_issues)}** |",
        "",
    ]

    if not_installed:
        lines += ["### ⚠️ 工具未安装", ""]
        install_cmds = {
            "slither": "`pip install slither-analyzer`",
            "mythril": "`pip install mythril`",
            "solhint": "`npm install -g solhint`",
        }
        for tool in not_installed:
            lines.append(f"- **{tool}** — {install_cmds.get(tool, tool)}")
        lines.append("")

    if all_errors:
        lines += ["### ⚠️ 扫描错误", ""]
        for err in all_errors:
            lines.append(f"- {err}")
        lines.append("")

    for tool_name, tool_res in [("Slither", slither), ("Mythril", mythril), ("Solhint", solhint)]:
        tool_issues = tool_res.get("issues", [])
        status = tool_res.get("status", "ok")
        status_label = {
            "not_installed": " *(not installed)*",
            "error": " *(error)*",
        }.get(status, "")

        lines += [f"### {tool_name}{status_label}", ""]

        if not tool_issues:
            lines += ["*No issues found.*", ""]
            continue

        for issue in sorted(
            tool_issues,
            key=lambda x: _TOOL_SEV_ORDER.get(x.get("severity", "Info"), 99),
        ):
            sev = issue.get("severity", "Info")
            emoji = _TOOL_SEV_EMOJI.get(sev, "⚪")
            file_short = Path(issue.get("file", "?")).name
            line_info = f":{issue['line']}" if issue.get("line") else ""
            check = issue.get("check", "?")
            desc = issue.get("description", "").split("\n")[0][:120]
            conf = issue.get("confidence")
            conf_label = f" *(confidence: {conf})*" if conf else ""

            lines.append(f"#### {emoji} [{sev}] `{check}`{conf_label}")
            lines.append(f"- **File**: `{file_short}{line_info}`")
            lines.append(f"- **Detail**: {desc}")
            lines.append("")

    return "\n".join(lines)


def _trace_section(trace: list[dict]) -> str:
    lines = ["## Pipeline Trace", ""]
    for entry in trace:
        ts = entry.get("ts", "")
        node = entry.get("node", "?")
        msg = entry.get("msg", "")
        lines.append(f"- `{ts}` **{node}** — {msg}")
    return "\n".join(lines)


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def _determine_overall_risk(counts: dict) -> str:
    for level in ("Critical", "High", "Medium", "Low"):
        if counts.get(level, 0) > 0:
            return level
    return "Info"


def _build_summary(state: dict, llm_counts: dict) -> dict:
    slither = state.get("slither_results", {})
    mythril = state.get("mythril_results", {})
    solhint = state.get("solhint_results", {})

    tool_issues = (
        slither.get("issues", []) + mythril.get("issues", []) + solhint.get("issues", [])
    )
    tool_counts: dict[str, int] = {"High": 0, "Medium": 0, "Low": 0, "Info": 0}
    for issue in tool_issues:
        sev = issue.get("severity", "Info")
        tool_counts[sev] = tool_counts.get(sev, 0) + 1

    not_installed = [
        name
        for name, res in [("slither", slither), ("mythril", mythril), ("solhint", solhint)]
        if res.get("status") == "not_installed"
    ]

    return {
        "target": state.get("input_path", ""),
        "input_type": state.get("input_type", ""),
        "files_count": len(state.get("sol_files", [])),
        "overall_risk": _determine_overall_risk(llm_counts),
        "llm_critical": llm_counts.get("Critical", 0),
        "llm_high": llm_counts.get("High", 0),
        "llm_medium": llm_counts.get("Medium", 0),
        "llm_low": llm_counts.get("Low", 0),
        "llm_total": sum(llm_counts.values()),
        "tool_issues_high": tool_counts["High"],
        "tool_issues_medium": tool_counts["Medium"],
        "tool_issues_low": tool_counts["Low"],
        "tool_issues_info": tool_counts["Info"],
        "tool_issues_total": len(tool_issues),
        "gas_optimizations": len(state.get("gas_analysis", {}).get("optimizations", [])),
        "tools_not_installed": not_installed,
    }
