from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from ..state import AnalysisState
from .common import _trace


def tool_scan(state: AnalysisState) -> dict:
    """
    并发运行 Slither / Mythril / Solhint。
    """
    from ...tools.mythril_runner import run_mythril
    from ...tools.slither_runner import run_slither
    from ...tools.solhint_runner import run_solhint

    sol_files = state["sol_files"]
    print(f"[tool_scan] 🔍 scanning {len(sol_files)} file(s) with Slither + Mythril + Solhint")

    if not sol_files:
        empty = {"status": "ok", "issues": [], "raw": {}, "errors": []}
        return {
            "slither_results": empty,
            "mythril_results": empty,
            "solhint_results": empty,
            "trace": [_trace("tool_scan", "no files to scan")],
        }

    tasks = {
        "slither": lambda: run_slither(sol_files),
        "mythril": lambda: run_mythril(sol_files),
        "solhint": lambda: run_solhint(sol_files),
    }
    results: dict[str, dict] = {}

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(fn): name for name, fn in tasks.items()}
        for future in as_completed(futures):
            name = futures[future]
            try:
                results[name] = future.result()
            except Exception as e:
                results[name] = {
                    "status": "error",
                    "issues": [],
                    "raw": {},
                    "errors": [str(e)],
                }

    total_issues = sum(len(r.get("issues", [])) for r in results.values())
    installed = [name for name, r in results.items() if r["status"] not in ("not_installed", "skipped")]
    not_installed = [name for name, r in results.items() if r["status"] == "not_installed"]
    skipped = [name for name, r in results.items() if r["status"] == "skipped"]

    print(f"[tool_scan] ✅ done — {total_issues} issue(s) found "
          f"(tools: {', '.join(installed) or 'none'}"
          + (f", skipped: {', '.join(skipped)}" if skipped else "")
          + (f", not installed: {', '.join(not_installed)}" if not_installed else "")
          + ")")

    return {
        "slither_results": results["slither"],
        "mythril_results": results["mythril"],
        "solhint_results": results["solhint"],
        "trace": [_trace(
            "tool_scan",
            f"{total_issues} issue(s) found across {len(sol_files)} file(s)",
            total_issues=total_issues,
            slither_issues=len(results["slither"].get("issues", [])),
            mythril_issues=len(results["mythril"].get("issues", [])),
            solhint_issues=len(results["solhint"].get("issues", [])),
            not_installed=not_installed,
        )],
    }
