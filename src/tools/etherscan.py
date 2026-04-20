"""
Etherscan 工具封装

从 Etherscan 获取已验证合约的 Solidity 源码。

Etherscan API 返回的 SourceCode 有三种格式：
  1. 普通字符串   → 单文件合约，直接就是 .sol 文本
  2. {{...}}      → StandardJSON 格式（双花括号包裹，旧版 API）
  3. {...}        → StandardJSON 格式（单花括号，新版 API）
     StandardJSON 里有 sources 字段，每个 key 是文件名，value 是 {"content": "..."}

这三种格式都要兼容处理，最终统一返回：
    [{"path": "ContractName.sol", "content": "pragma solidity..."}]

支持网络：
  V2 统一端点 https://api.etherscan.io/v2/api，通过 chainid 区分网络
  mainnet  → chainid=1
  sepolia  → chainid=11155111
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import httpx


# Etherscan V2：统一端点 + chainid 参数
_ETHERSCAN_V2_URL = "https://api.etherscan.io/v2/api"

_CHAIN_IDS = {
    "mainnet": 1,
    "sepolia": 11155111,
}


def etherscan_get_source(
    address: str,
    network: str = "mainnet",
    timeout: int = 30,
) -> dict:
    """
    从 Etherscan 获取已验证合约的源码。

    Args:
        address: 合约地址（0x...）
        network: "mainnet" 或 "sepolia"
        timeout: HTTP 超时秒数

    Returns:
        {
            "success": bool,
            "files": [{"path": str, "content": str}],  # 所有 .sol 文件
            "contract_name": str,
            "compiler_version": str,
            "error": str | None,
        }
    """
    api_key = os.getenv("ETHERSCAN_API_KEY", "")
    chain_id = _CHAIN_IDS.get(network, 1)

    if not api_key:
        return {
            "success": False,
            "files": [],
            "contract_name": "",
            "compiler_version": "",
            "error": "ETHERSCAN_API_KEY not set in .env",
        }

    # V2 API：统一端点，chainid 区分网络
    params = {
        "chainid": chain_id,
        "module": "contract",
        "action": "getsourcecode",
        "address": address,
        "apikey": api_key,
    }

    try:
        resp = httpx.get(_ETHERSCAN_V2_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as e:
        return {"success": False, "files": [], "contract_name": "", "compiler_version": "", "error": str(e)}
    except json.JSONDecodeError as e:
        return {"success": False, "files": [], "contract_name": "", "compiler_version": "", "error": f"JSON parse error: {e}"}

    if data.get("status") != "1":
        msg = data.get("result", data.get("message", "unknown error"))
        return {"success": False, "files": [], "contract_name": "", "compiler_version": "", "error": msg}

    result = data["result"][0]
    contract_name = result.get("ContractName", "UnknownContract")
    compiler_version = result.get("CompilerVersion", "")
    source_code = result.get("SourceCode", "")

    # ── 解析 SourceCode 的三种格式 ──────────────────────────────────────────
    files = _parse_source_code(source_code, contract_name)

    if not files:
        return {
            "success": False,
            "files": [],
            "contract_name": contract_name,
            "compiler_version": compiler_version,
            "error": "SourceCode is empty — contract may not be verified on Etherscan",
        }

    return {
        "success": True,
        "files": files,
        "contract_name": contract_name,
        "compiler_version": compiler_version,
        "error": None,
    }


def _parse_source_code(source_code: str, contract_name: str) -> list[dict]:
    """
    自动识别 Etherscan 返回的三种 SourceCode 格式并解析为文件列表。

    Returns:
        [{"path": "FileName.sol", "content": "..."}]
    """
    source_code = source_code.strip()

    if not source_code:
        return []

    # ── 格式 2：双花括号包裹的 StandardJSON（旧版 API）──────────────────────
    # Etherscan 旧版会把 JSON 包在 {{ }} 里，需要先去掉外层花括号
    if source_code.startswith("{{"):
        source_code = source_code[1:-1]  # 去掉外层的一对 { }

    # ── 格式 3 / 格式 2 处理后：StandardJSON ─────────────────────────────────
    if source_code.startswith("{"):
        try:
            json_data = json.loads(source_code)
            sources = json_data.get("sources", {})
            files = []
            for file_path, file_obj in sources.items():
                content = file_obj.get("content", "")
                if content:
                    # 只保留文件名部分，去掉多余的路径前缀（如 @openzeppelin/...）
                    clean_name = Path(file_path).name
                    files.append({"path": clean_name, "content": content})
            return files
        except json.JSONDecodeError:
            pass  # 不是合法 JSON，降级当作普通字符串处理

    # ── 格式 1：普通 Solidity 字符串（单文件合约）───────────────────────────
    return [{"path": f"{contract_name}.sol", "content": source_code}]


def save_sources_to_tmpdir(files: list[dict]) -> str:
    """
    把解析出的源码文件写入本地可见的目录，返回目录路径。
    供 fetch_onchain 节点调用，让 Slither 等工具能读取文件。

    Returns:
        下载目录的绝对路径（str）
    """
    # 改为在当前项目根目录下生成一个可见的文件夹
    # 这样在开发阶段，你可以在电脑上清楚地看到拉取下来的合约长什么样
    base_dir = Path("downloaded_contracts")
    base_dir.mkdir(exist_ok=True)
    
    # 依然利用 tempfile 生成防重复的文件夹名，但指定放在我们自己的 base_dir 下
    tmp_dir = tempfile.mkdtemp(prefix="sca_onchain_", dir=str(base_dir.resolve()))
    
    for f in files:
        dest = Path(tmp_dir) / f["path"]
        # 如果有些复杂的合约带了多层目录结构，自动创建父文件夹
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f["content"], encoding="utf-8")
        
    # 为了方便你在终端一眼看到，强行把路径打印出来
    print(f"👉 [etherscan] 代码已下载到可见目录: {tmp_dir}")
        
    return tmp_dir
