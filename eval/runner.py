"""
Eval Runner（Day 7）

对 eval/dataset.jsonl 中的每个测试用例运行完整分析流水线，
计算 Recall（漏洞检出率）和 Precision（负例正确率），
输出质量基线报告到 eval/reports/。

用法：
    python main.py eval
    python main.py eval --dataset eval/dataset.jsonl
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path


# ── 核心评估逻辑 ──────────────────────────────────────────────────────────────

_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4, "none": 5}

_TAG_ALIASES = {
    "reentrancy": "reentrancy",
    "重入": "reentrancy",
    "access-control": "access-control",
    "access control": "access-control",
    "access_control": "access-control",
    "访问控制": "access-control",
    "权限": "access-control",
    "tx-origin": "tx-origin",
    "tx.origin": "tx-origin",
    "tx_origin": "tx-origin",
    "unchecked-return": "unchecked-return",
    "unchecked return": "unchecked-return",
    "未检查返回值": "unchecked-return",
    "delegatecall": "delegatecall",
    "selfdestruct": "selfdestruct",
    "self-destruct": "selfdestruct",
    "arithmetic": "arithmetic",
    "overflow": "arithmetic",
    "underflow": "arithmetic",
    "整数溢出": "arithmetic",
    "dos": "dos",
    "denial of service": "dos",
    "oracle": "oracle",
    "signature": "signature",
    "business-logic": "business-logic",
    "business logic": "business-logic",
    "业务逻辑": "business-logic",
    "other": "other",
}


def _extract_detected_keywords(file_analyses: list[dict]) -> str:
    """
    从 LLM 分析结果中提取所有可能匹配的文本（标题、描述、分类、影响），
    统一转为小写，供关键词匹配使用。
    """
    texts: list[str] = []
    for fa in file_analyses:
        analysis = fa.get("analysis", {})
        for finding in (
            analysis.get("confirmed_findings", [])
            + analysis.get("additional_findings", [])
        ):
            texts.extend([
                finding.get("title", ""),
                finding.get("description", ""),
                finding.get("category", ""),
                finding.get("impact", ""),
            ])
        texts.append(analysis.get("summary", ""))

    return " ".join(texts).lower()


def _check_keywords(detected_text: str, keywords: list[str]) -> list[str]:
    """返回在检测文本中找到的关键词列表。"""
    return [kw for kw in keywords if kw.lower() in detected_text]


def _normalize_tag(value: str) -> str:
    raw = value.strip().lower()
    if not raw:
        return ""
    if raw in _TAG_ALIASES:
        return _TAG_ALIASES[raw]
    return raw.replace("_", "-").replace(" ", "-")


def _normalize_swc(value: str) -> str:
    match = re.search(r"swc[-\s]?(\d+)", value, re.IGNORECASE)
    if not match:
        return ""
    return f"SWC-{match.group(1)}"


def _extract_detected_signals(file_analyses: list[dict]) -> dict:
    """从结构化 finding 中提取可用于评估的标签、SWC、严重级别。"""
    tags: set[str] = set()
    swc_ids: set[str] = set()
    severities: list[str] = []
    confirmed_count = 0
    severe_confirmed_count = 0

    for fa in file_analyses:
        analysis = fa.get("analysis", {})
        confirmed = analysis.get("confirmed_findings", [])
        for finding in confirmed:
            confirmed_count += 1

            category = _normalize_tag(str(finding.get("category", "")))
            if category:
                tags.add(category)

            swc_id = _normalize_swc(str(finding.get("swc_id", ""))) or _normalize_swc(
                str(finding.get("category", ""))
            ) or _normalize_swc(str(finding.get("source", "")))
            if swc_id:
                swc_ids.add(swc_id)

            severity = str(finding.get("severity", "none")).lower()
            severities.append(severity)
            if severity in ("critical", "high", "medium"):
                severe_confirmed_count += 1

    return {
        "tags": tags,
        "swc_ids": swc_ids,
        "severities": severities,
        "confirmed_count": confirmed_count,
        "severe_confirmed_count": severe_confirmed_count,
    }


def _severity_distance(expected: str, actual: str) -> int:
    return abs(_SEVERITY_ORDER.get(expected, 99) - _SEVERITY_ORDER.get(actual, 99))


def _best_detected_severity(file_analyses: list[dict]) -> str:
    best = "none"
    for fa in file_analyses:
        for bucket in ("confirmed_findings", "additional_findings"):
            for finding in fa.get("analysis", {}).get(bucket, []):
                severity = str(finding.get("severity", "none")).lower()
                if _SEVERITY_ORDER.get(severity, 99) < _SEVERITY_ORDER.get(best, 99):
                    best = severity
    return best


def _get_overall_risk(file_analyses: list[dict]) -> str:
    """从 file_analyses 中提取最高风险等级。"""
    best = "none"
    for fa in file_analyses:
        risk = fa.get("analysis", {}).get("overall_risk", "none").lower()
        if _SEVERITY_ORDER.get(risk, 99) < _SEVERITY_ORDER.get(best, 99):
            best = risk
    return best


def run_eval(
    dataset_path: str = "eval/dataset.jsonl",
    output_dir: str = "eval/reports",
    verbose: bool = True,
) -> dict:
    """
    运行完整评估集，返回汇总结果。

    Args:
        dataset_path: JSONL 数据集路径
        output_dir:   报告输出目录
        verbose:      是否打印每条用例的进度

    Returns:
        {
            "results": [per-case results],
            "summary": {recall, precision, pass_rate, ...},
            "report_path": str,
        }
    """
    from dotenv import load_dotenv
    load_dotenv()

    from src.graph.graph import build_graph
    from src.graph.state import initial_state

    # ── 加载数据集 ────────────────────────────────────────────────────────────
    dataset_file = Path(dataset_path)
    if not dataset_file.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    cases = []
    with open(dataset_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))

    if verbose:
        print(f"\n📋 Loaded {len(cases)} eval cases from {dataset_path}")
        print("=" * 60)

    graph = build_graph()
    results: list[dict] = []

    for i, case in enumerate(cases):
        case_id = case["id"]
        contract_path = case["contract"]
        expected_tags = sorted({
            _normalize_tag(tag)
            for tag in case.get("expected_tags", [])
            if _normalize_tag(tag)
        })
        expected_swc = sorted({
            _normalize_swc(swc)
            for swc in case.get("expected_swc", [])
            if _normalize_swc(swc)
        })
        expected_kws: list[str] = case.get("expected_findings", [])
        expected_sev = case.get("expected_severity", "none").lower()
        if not expected_swc:
            source_swc = _normalize_swc(str(case.get("source", "")))
            if source_swc:
                expected_swc = [source_swc]

        is_negative = (expected_sev == "none" and not expected_tags and not expected_kws and not expected_swc)

        if verbose:
            print(f"\n[{i+1}/{len(cases)}] {case_id}: {contract_path}")

        # ── 检查合约文件存在 ──────────────────────────────────────────────────
        if not Path(contract_path).exists():
            if verbose:
                print(f"  ⚠️  contract not found, skipping")
            results.append({
                "id": case_id, "status": "skipped", "reason": "contract not found",
                "recall": 0.0, "passed": False,
            })
            continue

        # ── 运行分析流水线 ────────────────────────────────────────────────────
        state = initial_state(input_path=contract_path, input_type="local")
        try:
            result = graph.invoke(state)
        except Exception as e:
            if verbose:
                print(f"  ❌ pipeline error: {e}")
            results.append({
                "id": case_id, "status": "error", "reason": str(e),
                "recall": 0.0, "passed": False,
            })
            continue

        file_analyses = result.get("file_analyses", [])
        overall_risk = _get_overall_risk(file_analyses)
        detected_text = _extract_detected_keywords(file_analyses)
        detected = _extract_detected_signals(file_analyses)
        detected_severity = _best_detected_severity(file_analyses)

        # ── 评分 ──────────────────────────────────────────────────────────────
        if is_negative:
            high_risk = overall_risk in ("critical", "high")
            severe_false_positive = detected["severe_confirmed_count"] > 0
            passed = not high_risk and not severe_false_positive
            recall = 1.0 if passed else 0.0
            tag_recall = 1.0 if passed else 0.0
            matched_tags: list[str] = []
            missing_tags: list[str] = []
            matched_swc: list[str] = []
            missing_swc: list[str] = []
            hit_kws: list[str] = []
            miss_kws: list[str] = []
            severity_ok = True
            false_alarm = overall_risk if (high_risk or severe_false_positive) else None
        else:
            matched_tags = sorted(set(expected_tags) & detected["tags"])
            missing_tags = [tag for tag in expected_tags if tag not in matched_tags]
            matched_swc = sorted(set(expected_swc) & detected["swc_ids"])
            missing_swc = [swc for swc in expected_swc if swc not in matched_swc]
            hit_kws = _check_keywords(detected_text, expected_kws)
            miss_kws = [k for k in expected_kws if k not in hit_kws]

            tag_recall = len(matched_tags) / max(len(expected_tags), 1) if expected_tags else 0.0
            swc_recall = len(matched_swc) / max(len(expected_swc), 1) if expected_swc else 0.0
            keyword_recall = len(hit_kws) / max(len(expected_kws), 1) if expected_kws else 0.0

            if expected_tags:
                recall = tag_recall
            elif expected_swc:
                recall = swc_recall
            else:
                recall = keyword_recall

            severity_ok = expected_sev == "none" or _severity_distance(expected_sev, detected_severity) <= 1
            structured_ok = (
                (not expected_tags or tag_recall == 1.0)
                and (not expected_swc or swc_recall == 1.0)
            )
            fallback_ok = (not expected_tags and not expected_swc and keyword_recall >= 0.5)
            passed = severity_ok and (structured_ok or fallback_ok)
            false_alarm = None

        status_icon = "✅" if passed else "❌"
        if verbose:
            if is_negative:
                print(f"  {status_icon} negative case — overall_risk={overall_risk} ({'OK' if passed else 'FALSE ALARM'})")
            else:
                print(
                    f"  {status_icon} tag_recall={tag_recall:.0%} "
                    f"severity={detected_severity} "
                    f"tags={matched_tags} misses={missing_tags}"
                )

        results.append({
            "id": case_id,
            "status": "ok",
            "is_negative": is_negative,
            "overall_risk": overall_risk,
            "detected_severity": detected_severity,
            "severity_match": severity_ok,
            "recall": recall,
            "tag_recall": tag_recall,
            "passed": passed,
            "expected_tags": expected_tags,
            "matched_tags": matched_tags,
            "missing_tags": missing_tags,
            "expected_swc": expected_swc,
            "matched_swc": matched_swc,
            "missing_swc": missing_swc,
            "hit_keywords": hit_kws,
            "miss_keywords": miss_kws,
            "detected_tags": sorted(detected["tags"]),
            "detected_swc": sorted(detected["swc_ids"]),
            "confirmed_findings": detected["confirmed_count"],
            "false_alarm": false_alarm,
            "notes": case.get("notes", ""),
        })

    # ── 汇总指标 ──────────────────────────────────────────────────────────────
    ok_results = [r for r in results if r["status"] == "ok"]
    positive_results = [r for r in ok_results if not r.get("is_negative")]
    negative_results = [r for r in ok_results if r.get("is_negative")]

    avg_recall = (
        sum(r["recall"] for r in positive_results) / max(len(positive_results), 1)
    )
    avg_tag_recall = (
        sum(r.get("tag_recall", 0.0) for r in positive_results) / max(len(positive_results), 1)
    )
    severity_match_rate = (
        sum(1 for r in positive_results if r.get("severity_match")) / max(len(positive_results), 1)
    )
    pass_rate = sum(1 for r in ok_results if r["passed"]) / max(len(ok_results), 1)
    neg_pass_rate = (
        sum(1 for r in negative_results if r["passed"]) / max(len(negative_results), 1)
    )

    summary = {
        "total_cases": len(cases),
        "ok": len(ok_results),
        "skipped": sum(1 for r in results if r["status"] == "skipped"),
        "errors": sum(1 for r in results if r["status"] == "error"),
        "positive_cases": len(positive_results),
        "negative_cases": len(negative_results),
        "avg_recall": round(avg_recall, 3),
        "avg_tag_recall": round(avg_tag_recall, 3),
        "severity_match_rate": round(severity_match_rate, 3),
        "negative_pass_rate": round(neg_pass_rate, 3),
        "overall_pass_rate": round(pass_rate, 3),
        "passed": sum(1 for r in ok_results if r["passed"]),
    }

    if verbose:
        print("\n" + "=" * 60)
        print("📊 Eval Summary")
        print(f"  Total cases     : {summary['total_cases']}")
        print(f"  Passed          : {summary['passed']}/{summary['ok']}")
        print(f"  Avg Recall      : {summary['avg_recall']:.1%}  (positive cases)")
        print(f"  Avg Tag Recall  : {summary['avg_tag_recall']:.1%}")
        print(f"  Severity Match  : {summary['severity_match_rate']:.1%}")
        print(f"  Neg Pass Rate   : {summary['negative_pass_rate']:.1%}  (negative/clean cases)")
        print(f"  Overall Pass    : {summary['overall_pass_rate']:.1%}")
        print("=" * 60)

    # ── 保存报告 ──────────────────────────────────────────────────────────────
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = Path(output_dir) / f"eval_{ts}.json"
    report_path.write_text(
        json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if verbose:
        print(f"\n📋 Report saved → {report_path}")

    return {"results": results, "summary": summary, "report_path": str(report_path)}
