"""
Slither 工具封装

Slither 是静态分析工具，通过 AST + 数据流分析检测 Solidity 漏洞。
它能检测：重入、整数溢出、未初始化变量、访问控制缺失等 80+ 种问题。

运行方式：
  slither <file.sol> --json -
  （--json - 表示把 JSON 结果输出到 stdout，- 代表 stdout）

注意：
  - Slither 发现问题时 exit code = 1（不是错误，是"有结果"）
  - 发现 0 个问题时 exit code = 0
  - 真正出错（文件不存在、编译失败）时 exit code = 2
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path


# ── 统一的 issue 格式（三个工具共用） ────────────────────────────────────────

def _make_issue(
    tool: str,
    file: str,
    severity: str,
    check: str,
    description: str,
    line: int | None = None,
    confidence: str | None = None,
) -> dict:
    return {
        "tool": tool,
        "file": file,
        "line": line,
        "severity": severity,          # High / Medium / Low / Info
        "check": check,                # 规则 ID
        "description": description,
        "confidence": confidence,      # Slither 特有
    }


# ── Slither impact → 统一 severity 映射 ──────────────────────────────────────

_SEVERITY_MAP = {
    "High": "High",
    "Medium": "Medium",
    "Low": "Low",
    "Informational": "Info",
    "Optimization": "Info",
}


def _detect_solc_version(content: str) -> str | None:
    """
    从 pragma solidity 语句中提取具体版本号，供 solc-select 切换。

    支持以下格式：
      pragma solidity =0.6.6;      → "0.6.6"
      pragma solidity ^0.8.0;      → "0.8.0"
      pragma solidity >=0.7.0 <0.9.0; → "0.7.0"（取下界）

    Returns:
        版本字符串如 "0.6.6"，找不到时返回 None
    """
    match = re.search(
        r"pragma\s+solidity\s+[^0-9]*(\d+\.\d+\.\d+)",
        content,
    )
    return match.group(1) if match else None


def _guess_legacy_solc_version(content: str) -> str | None:
    """
    对于没有 pragma 声明的古老合约，根据代码特征猜测 solc 版本。

    古老合约特征：
    - function xxx() constant returns (...)  → 0.4.x
    - function xxx() public constant         → 0.4.x
    - 没有 visibility 修饰符的函数           → 0.4.x

    Returns:
        猜测的版本字符串，无法判断时返回 None
    """
    # 检测 0.4.x 特征：constant 关键字（0.5.0 后改为 view）
    if re.search(r'\bconstant\s+returns\b', content):
        return "0.4.24"
    if re.search(r'\bfunction\s+\w+\s*\(\s*\)\s*constant\b', content):
        return "0.4.24"
    # 检测没有 visibility 的函数声明（0.4.x 默认 public）
    if re.search(r'\bfunction\s+\w+\s*\([^)]*\)\s*(?:returns|{)', content):
        if not re.search(r'\bfunction\s+\w+\s*\([^)]*\)\s*(?:public|private|internal|external)', content):
            return "0.4.24"
    return None


import os
import sys

def _get_env():
    env = os.environ.copy()
    env["PATH"] = f"{Path(sys.executable).parent}:{env.get('PATH', '')}"
    return env

def _switch_solc(version: str) -> bool:
    """
    用 solc-select 切换到指定版本（若未安装则自动安装）。
    返回是否切换成功。
    """
    env = _get_env()
    try:
        # 尝试切换
        r = subprocess.run(
            ["solc-select", "use", version],
            capture_output=True, text=True, timeout=30,
            env=env,
        )
        if r.returncode == 0:
            return True
        # 切换失败通常是未安装，尝试先安装
        subprocess.run(
            ["solc-select", "install", version],
            capture_output=True, text=True, timeout=120,
            env=env,
        )
        r2 = subprocess.run(
            ["solc-select", "use", version],
            capture_output=True, text=True, timeout=30,
            env=env,
        )
        return r2.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def run_slither(sol_files: list[dict], timeout: int = 120) -> dict:
    """
    对 sol_files 列表中的每个文件运行 Slither。

    Args:
        sol_files: state["sol_files"] 中的列表，每项包含 {"path": str, ...}
        timeout:   单文件执行 slither 的最大超时时间（秒）。

    Returns:
        {
            "status": "ok" | "not_installed" | "error",
            "issues": [统一格式的漏洞数据列表],
            "raw": {file_path: raw_json},   # 原始 JSON 数据，方便开发阶段调试
            "errors": [error_str],
        }
    """
    env = _get_env()
    
    # 如果传入的待扫描文件列表为空，直接返回一个空的默认结果，不执行任何操作
    if not sol_files:
        return {"status": "ok", "issues": [], "raw": {}, "errors": []}

    # ── 检查 slither 是否已在系统中安装 ────────────────────────────────────
    try:
        # 尝试静默运行 slither --version 看能否执行成功，如果捕捉不到该命令会抛出 FileNotFoundError
        subprocess.run(["slither", "--version"], capture_output=True, timeout=10, env=env)
    except FileNotFoundError:
        # 如果 slither 没安装，拦截异常并返回 "not_installed" 状态
        return {
            "status": "not_installed",
            "issues": [],
            "raw": {},
            "errors": ["slither not found — run: pip install slither-analyzer"],
        }

    # 准备用于存放最终结果的变量
    all_issues: list[dict] = []  # 存放所有文件解析拉平后的漏洞列表
    raw: dict = {}               # 存放每个文件的原始 JSON 扫描结果
    errors: list[str] = []       # 存放扫描过程中遇到的各种错误信息

    # 遍历每一个传进来的智能合约文件字典
    for sol in sol_files:
        file_path = sol["path"]  # 提取文件的绝对或相对路径
        try:
            # ── 自动检测 pragma 版本并切换 solc ──────────────────────────────
            content = sol.get("content", "")
            detected_ver = _detect_solc_version(content)
            
            # 如果没有找到 pragma，尝试猜测古老合约的版本
            if not detected_ver:
                detected_ver = _guess_legacy_solc_version(content)
                if detected_ver:
                    print(f"[slither] ⚠️  No pragma found, guessing solc {detected_ver} for legacy contract")
            
            if detected_ver:
                switched = _switch_solc(detected_ver)
                if not switched:
                    errors.append(
                        f"{file_path}: cannot switch solc to {detected_ver} "
                        f"(solc-select not installed or install failed)"
                    )
                    # 继续尝试用当前版本扫描，不直接跳过

            # 核心步骤：调用 slither 命令行工具
            proc = subprocess.run(
                ["slither", file_path, "--json", "-"],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )

            # exit code 0 = 无漏洞, 1 = 有漏洞, 2 = 编译/系统错误
            if proc.returncode == 2:
                errors.append(f"{file_path}: compilation failed\n{proc.stderr[:500]}")
                continue

            output = proc.stdout.strip()
            if not output:
                # 有 stderr 说明编译没成功，记录下来
                if proc.stderr.strip():
                    errors.append(f"{file_path}: slither produced no output — {proc.stderr[:300]}")
                continue

            # 把输出的终端文本（JSON格式字符串）解码成 Python 的字典对象
            data = json.loads(output)
            # 把每个文件的原始 JSON 存着，方便出 Bug 时做对比
            raw[file_path] = data

            # slither JSON 中通常有个 'success' 字段。如果连这个都是 False 比如被中间打断等，就需要报个错
            if not data.get("success"):
                errors.append(f"{file_path}: {data.get('error', 'unknown error')}")
                continue

            # 遍历 slither JSON 返回结果的 results.detectors 数组（这个数组包含了发现的所有具体漏洞）
            for det in data.get("results", {}).get("detectors", []):
                
                # 初始化我们要记录的文件名和漏洞行号（因为有些严重漏洞可能有多个触发位置，我们尽量取主要行）
                file_name = file_path
                line_no = None
                
                # 'elements' 列表一般存放了引发漏洞的代码片段的具体位置
                elements = det.get("elements", [])
                if elements:
                    # 获取该元素在源代码中的映射位置信息
                    sm = elements[0].get("source_mapping", {})
                    
                    # 对应的有可能是多个连续行（lines），我们取第一个出错的行号
                    lines = sm.get("lines", [])
                    line_no = lines[0] if lines else None
                    
                    # 尝试取得短文件名（例如 VulnerableVault.sol）或者相对路径
                    fn = sm.get("filename_short") or sm.get("filename_relative")
                    if fn:
                        file_name = fn

                # 将 slither 返回的诸如 "High", "Optimization" 等原始危害级别，映射成项目统一的规范级别
                severity = _SEVERITY_MAP.get(det.get("impact", ""), "Info")
                
                # 将这个解剖出的具体漏洞通过定制函数 _make_issue 格式化为一个标准 dict 并追加到全集里
                all_issues.append(_make_issue(
                    tool="slither",
                    file=file_name,
                    severity=severity,
                    check=det.get("check", "unknown"),                # 这个漏洞规则的名字
                    description=det.get("description", "").strip(),   # Slither 工具给出的原生文字剖析
                    line=line_no,                                     # 违规的行号
                    confidence=det.get("confidence"),                 # Slither 对于判定这个漏洞的确信度（如 High/Low）
                ))

        except subprocess.TimeoutExpired:
            # 万一扫描时间过长触发了超时机制，记录超时并放弃当前文件
            errors.append(f"{file_path}: slither timed out after {timeout}s")
        except json.JSONDecodeError as e:
            # 如果 slither 给了一堆乱码或者提示语而不是合法的 JSON，记录解析失败的报错
            errors.append(f"{file_path}: failed to parse slither JSON — {e}")
        except Exception as e:
            # 其他所有未知异常（比如内存耗尽等）统一拦截在这里
            errors.append(f"{file_path}: unexpected error — {e}")

    # 将解析好并拉平的漂亮数据包装在一个统一的状态字典里返回，交给工作流的下一个节点使用
    return {
        "status": "ok",
        "issues": all_issues,
        "raw": raw,
        "errors": errors,
    }
