"""
Solhint 工具封装

Solhint 是 Solidity 的 linter（风格 + 最佳实践检查），基于 Node.js。
它检测的不是运行时漏洞，而是：
  - 编码规范（命名、可见性声明）
  - 安全最佳实践（avoid-call-value、no-inline-assembly 等）
  - Gas 优化提示

与 Slither/Mythril 互补：三工具组合覆盖面更全。

运行方式：
  solhint <file.sol> --formatter json

安装：
  npm install -g solhint
  # 初始化配置（项目根目录）
  solhint --init

JSON 输出格式（新版 solhint，扁平数组）：
  [
    { "line": 16, "column": 1, "severity": "Warning", "message": "...",
      "ruleId": "use-natspec", "filePath": "VulnerableVault.sol" },
    ...
    { "conclusion": "43 problem/s (43 warning/s)" }   ← 最后一项是摘要，需跳过
  ]

旧版 solhint 使用按文件分组的嵌套格式（已兼容处理）：
  [{ "filePath": "...", "messages": [{ "line", "severity"(数字), "message", "ruleId" }] }]

severity 映射：
  新版字符串: "Warning" → "Low",  "Error" → "Medium"
  旧版数字:   1 → "Low",          2 → "Medium"
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile


# 新版 solhint：severity 是字符串
_SEVERITY_STR_MAP = {
    "warning": "Low",
    "error": "Medium",
}

# 旧版 solhint：severity 是数字
_SEVERITY_INT_MAP = {
    1: "Low",    # warning
    2: "Medium", # error
}


def _find_solhint_config() -> str | None:
    """向上查找最近的 .solhint.json 配置文件。"""
    import sys
    current = os.path.dirname(os.path.abspath(__file__))
    for _ in range(10):
        candidate = os.path.join(current, ".solhint.json")
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def run_solhint(sol_files: list[dict], timeout: int = 60) -> dict:
    """
    对 sol_files 中的每个文件运行 Solhint linting。

    Args:
        sol_files: state["sol_files"] 列表
        timeout:   超时秒数（Solhint 很快，默认 60s）

    Returns:
        {
            "status": "ok" | "not_installed" | "error",
            "issues": [统一格式 issue],
            "raw": {file_path: raw_json},
            "errors": [error_str],
        }
    """
    if not sol_files:
        return {"status": "ok", "issues": [], "raw": {}, "errors": []}

    # ── 检查 solhint 是否已安装 ────────────────────────────────────────────
    try:
        subprocess.run(["solhint", "--version"], capture_output=True, timeout=10)
    except FileNotFoundError:
        return {
            "status": "not_installed",
            "issues": [],
            "raw": {},
            "errors": ["solhint not found — run: npm install -g solhint"],
        }

    all_issues: list[dict] = []
    raw: dict = {}
    errors: list[str] = []

    # 把所有文件一次性传给 solhint（比逐个运行快）
    file_paths = [sol["path"] for sol in sol_files]

    # ── 使用临时文件接收输出，避免 64KB pipe buffer 截断 ─────────────────────
    # 大型合约（如 UniswapV2Router02）solhint 会产生大量 warning，
    # 直接 capture stdout 会在 macOS 64KB pipe 处截断，导致 JSON 解析失败。
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".json")
    os.close(tmp_fd)

    try:
        cmd = ["solhint", "--formatter", "json"]
        config_path = _find_solhint_config()
        if config_path:
            cmd += ["--config", config_path]
        cmd += file_paths

        with open(tmp_path, "w") as out_f:
            proc = subprocess.run(
                cmd,
                stdout=out_f,          # 直接写文件，绕过 pipe buffer 限制
                stderr=subprocess.PIPE,
                timeout=timeout,
            )

        output = open(tmp_path, encoding="utf-8", errors="replace").read()

        # 截取第一个 '[' 之后的内容，跳过 solhint 可能输出的非 JSON 前缀
        json_start = output.find("[")
        if json_start >= 0:
            output = output[json_start:].strip()
        else:
            output = output.strip()

        if not output:
            if proc.returncode not in (0, 1):
                stderr_text = proc.stderr.decode("utf-8", errors="replace").strip() if proc.stderr else ""
                if stderr_text:
                    errors.append(f"solhint error: {stderr_text[:300]}")
            return {"status": "ok", "issues": [], "raw": {}, "errors": errors}

        # solhint --formatter json 输出是一个 JSON 数组
        data = json.loads(output)

        # ── 自动识别新旧两种格式 ──────────────────────────────────────────
        # 新格式：每个元素是一条 issue，直接带 filePath + severity(字符串)
        # 旧格式：每个元素是一个文件，带 messages 数组 + severity(数字)
        # 判断依据：第一个非 conclusion 元素是否有 "messages" 字段
        first = next((item for item in data if "conclusion" not in item), None)
        is_legacy_format = first is not None and "messages" in first

        if is_legacy_format:
            # 旧版：按文件分组
            for file_result in data:
                if "conclusion" in file_result:
                    continue
                fp = file_result.get("filePath", "")
                raw[fp] = file_result
                for msg in file_result.get("messages", []):
                    sev_raw = msg.get("severity", 1)
                    severity = _SEVERITY_INT_MAP.get(sev_raw, "Low")
                    all_issues.append({
                        "tool": "solhint",
                        "file": fp,
                        "line": msg.get("line"),
                        "severity": severity,
                        "check": msg.get("ruleId", "unknown"),
                        "description": msg.get("message", "").strip(),
                        "confidence": None,
                    })
        else:
            # 新版：扁平数组，每条 issue 直接带 filePath
            for item in data:
                # 跳过最后的 {"conclusion": "..."} 汇总项
                if "conclusion" in item:
                    continue
                fp = item.get("filePath", "")
                raw.setdefault(fp, []).append(item)
                sev_raw = str(item.get("severity", "warning")).lower()
                severity = _SEVERITY_STR_MAP.get(sev_raw, "Low")
                all_issues.append({
                    "tool": "solhint",
                    "file": fp,
                    "line": item.get("line"),
                    "severity": severity,
                    "check": item.get("ruleId", "unknown"),
                    "description": item.get("message", "").strip(),
                    "confidence": None,
                })

    except subprocess.TimeoutExpired:
        errors.append(f"solhint timed out after {timeout}s")
    except json.JSONDecodeError as e:
        errors.append(f"failed to parse solhint JSON — {e}")
    except Exception as e:
        errors.append(f"unexpected error — {e}")
    finally:
        # 清理临时文件
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    return {
        "status": "ok",
        "issues": all_issues,
        "raw": raw,
        "errors": errors,
    }
