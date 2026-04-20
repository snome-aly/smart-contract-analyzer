"""
Mythril 工具封装

Mythril 是符号执行（symbolic execution）工具，通过模拟所有可能的执行路径
来发现运行时漏洞，比 Slither 更深入但也更慢。

主要检测：重入、整数溢出、未检查返回值、可控自毁、访问控制等。
每个漏洞对应一个 SWC（Smart Contract Weakness Classification）编号。

运行方式：
  myth analyze <file.sol> -o json
  myth analyze <file.sol> --solv <solc_version> -o json
  myth analyze <file.sol> -o json --execution-timeout 60  # 限制符号执行时间

注意：
  - Mythril 比 Slither 慢很多（符号执行需要时间），默认采用更偏快扫的配置
    （timeout=120s, execution-timeout=60s, -t 1, max-depth=12, workers=1）
  - 复杂合约可能超时，这是正常现象
  - exit code 0 = 成功（不管有没有 issues）
  - 需要 solc 编译器，推荐用 solc-select 管理版本
  - --execution-timeout 控制 Mythril 内部的符号执行时间限制
  - 通过以下环境变量可以覆盖默认参数：
      MYTHRIL_ENABLED          设为 false 完全跳过 Mythril（默认 true）
      MYTHRIL_TIMEOUT          外层进程超时（秒），默认 120
      MYTHRIL_EXECUTION_TIMEOUT Mythril 内部符号执行超时（秒），默认 60
      MYTHRIL_MAX_TRANSACTIONS 交易深度 -t，默认 1（快速模式）
      MYTHRIL_MAX_DEPTH        符号执行最大深度，默认 12
      MYTHRIL_WORKERS          并发文件数，默认 1
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


_SEVERITY_MAP = {
    "High": "High",
    "Medium": "Medium",
    "Low": "Low",
}


def _detect_solc_version(content: str) -> str | None:
    """
    从 pragma solidity 语句中提取版本号。
    支持：pragma solidity ^0.8.0; pragma solidity =0.6.6;
    """
    match = re.search(
        r"pragma\s+solidity\s+[^0-9]*(\d+\.\d+\.\d+)",
        content,
    )
    return match.group(1) if match else None


def _get_env():
    """获取包含 venv bin 目录的环境变量"""
    env = os.environ.copy()
    env["PATH"] = f"{Path(sys.executable).parent}:{env.get('PATH', '')}"
    return env


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    """读取环境变量中的整数配置，非法值回退到默认值。"""
    raw = os.getenv(name)
    if raw is None:
        return default

    try:
        value = int(raw)
    except ValueError:
        return default
    return max(value, minimum)


def _build_mythril_cmd(
    file_path: str,
    detected_ver: str | None,
    execution_timeout: int,
    max_transactions: int,
    max_depth: int,
) -> list[str]:
    cmd = [
        "myth", "analyze", file_path,
        "-o", "json",
        "--execution-timeout", str(execution_timeout),
        "-t", str(max_transactions),
        "--max-depth", str(max_depth),
    ]
    if detected_ver:
        cmd.extend(["--solv", detected_ver])
    return cmd


def _scan_file(
    file_path: str,
    content: str,
    timeout: int,
    execution_timeout: int,
    max_transactions: int,
    max_depth: int,
    env: dict[str, str],
) -> tuple[str, list[dict], dict | None, list[str]]:
    issues: list[dict] = []
    errors: list[str] = []
    raw_data: dict | None = None

    cmd = _build_mythril_cmd(
        file_path=file_path,
        detected_ver=_detect_solc_version(content),
        execution_timeout=execution_timeout,
        max_transactions=max_transactions,
        max_depth=max_depth,
    )

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )

        output = proc.stdout.strip()
        if not output:
            if proc.returncode != 0 and proc.stderr:
                err_msg = proc.stderr.strip()[:500]
                errors.append(f"{file_path}: {err_msg}")
            return file_path, issues, raw_data, errors

        data = json.loads(output)
        raw_data = data

        for issue in data.get("issues", []):
            severity = _SEVERITY_MAP.get(issue.get("severity", ""), "Info")
            swc = issue.get("swc-id", "")
            title = issue.get("title", "unknown")
            check = f"SWC-{swc}" if swc else title

            issues.append({
                "tool": "mythril",
                "file": issue.get("filename", file_path),
                "line": issue.get("lineno"),
                "severity": severity,
                "check": check,
                "description": issue.get("description", "").strip(),
                "confidence": None,
            })

    except subprocess.TimeoutExpired:
        errors.append(
            f"{file_path}: mythril timed out after {timeout}s "
            f"(execution-timeout={execution_timeout}s, tx-depth={max_transactions})"
        )
    except json.JSONDecodeError as e:
        errors.append(f"{file_path}: failed to parse mythril JSON — {e}")
    except Exception as e:
        errors.append(f"{file_path}: unexpected error — {e}")

    return file_path, issues, raw_data, errors


def run_mythril(
    sol_files: list[dict],
    timeout: int | None = None,
    execution_timeout: int | None = None,
    max_transactions: int | None = None,
    max_depth: int | None = None,
    max_workers: int | None = None,
) -> dict:
    """
    对 sol_files 中的每个文件运行 Mythril 符号执行分析。

    设置 MYTHRIL_ENABLED=false 可完全跳过 Mythril。

    Args:
        sol_files: state["sol_files"] 列表，每项含 {"path": str, "content": str, ...}
        timeout:   外部进程超时；未传时读取 MYTHRIL_TIMEOUT，默认 120s
        execution_timeout: Mythril 内部符号执行超时；默认 60s
        max_transactions: 交易深度（-t）；默认 1，快速模式
        max_depth: 符号执行最大深度（--max-depth）；默认 12
        max_workers: Mythril 并发文件数；默认 1

    Returns:
        {
            "status": "ok" | "skipped" | "not_installed" | "error",
            "issues": [统一格式 issue],
            "raw": {file_path: raw_json},
            "errors": [error_str],
        }
    """
    # MYTHRIL_ENABLED=false 时直接跳过
    if os.getenv("MYTHRIL_ENABLED", "true").strip().lower() in ("false", "0", "no"):
        return {"status": "skipped", "issues": [], "raw": {}, "errors": []}

    if not sol_files:
        return {"status": "ok", "issues": [], "raw": {}, "errors": []}

    env = _get_env()
    timeout = timeout or _env_int("MYTHRIL_TIMEOUT", 120)
    execution_timeout = execution_timeout or _env_int("MYTHRIL_EXECUTION_TIMEOUT", 60)
    max_transactions = max_transactions or _env_int("MYTHRIL_MAX_TRANSACTIONS", 1)
    max_depth = max_depth or _env_int("MYTHRIL_MAX_DEPTH", 12)
    max_workers = max_workers or _env_int("MYTHRIL_WORKERS", 1)
    max_workers = min(max_workers, len(sol_files))

    # ── 检查 myth 是否已安装 ───────────────────────────────────────────────
    try:
        version_proc = subprocess.run(
            ["myth", "version"],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
    except FileNotFoundError:
        return {
            "status": "not_installed",
            "issues": [],
            "raw": {},
            "errors": ["myth not found — run: pip install mythril"],
        }
    except Exception as e:
        return {
            "status": "error",
            "issues": [],
            "raw": {},
            "errors": [f"myth failed to start — {e}"],
        }

    if version_proc.returncode != 0:
        err_msg = (version_proc.stderr or version_proc.stdout or "unknown error").strip()[:500]
        return {
            "status": "error",
            "issues": [],
            "raw": {},
            "errors": [f"myth version failed — {err_msg}"],
        }

    all_issues: list[dict] = []
    raw: dict = {}
    errors: list[str] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(
                _scan_file,
                file_path=sol["path"],
                content=sol.get("content", ""),
                timeout=timeout,
                execution_timeout=execution_timeout,
                max_transactions=max_transactions,
                max_depth=max_depth,
                env=env,
            ): sol["path"]
            for sol in sol_files
        }

        for future in as_completed(futures):
            file_path, file_issues, raw_data, file_errors = future.result()
            all_issues.extend(file_issues)
            errors.extend(file_errors)
            if raw_data is not None:
                raw[file_path] = raw_data

    return {
        "status": "ok",
        "issues": all_issues,
        "raw": raw,
        "errors": errors,
    }
