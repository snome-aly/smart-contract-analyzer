from __future__ import annotations

from pathlib import Path

from ..state import AnalysisState
from .common import _trace


def input_router(state: AnalysisState) -> dict:
    """
    入口路由节点。
    - 打印基本信息
    - 记录 trace
    - 不做实际文件加载（由后续节点完成）
    """
    print(f"\n[input_router] type={state['input_type']}  path={state['input_path']}")
    return {
        "trace": [_trace(
            "input_router",
            "received input",
            input_type=state["input_type"],
            input_path=state["input_path"],
        )],
    }


def load_local(state: AnalysisState) -> dict:
    """
    本地文件加载节点。
    支持单文件和目录递归扫描，输出统一的 sol_files 结构。
    """
    input_path = Path(state["input_path"])
    target_files: list[str] | None = state.get("target_files")
    candidates: list[Path] = []

    if input_path.is_file():
        candidates = [input_path]
    elif input_path.is_dir():
        candidates = sorted(input_path.rglob("*.sol"))
    else:
        print(f"[load_local] ⚠️  path not found: {input_path}")
        return {
            "sol_files": [],
            "trace": [_trace("load_local", "path not found", path=str(input_path))],
        }

    if target_files:
        target_set = set(target_files)
        candidates = [p for p in candidates if p.name in target_set or str(p) in target_set]

    sol_files: list[dict] = []
    for p in candidates:
        try:
            content = p.read_text(encoding="utf-8", errors="replace")
            sol_files.append({
                "path": str(p),
                "content": content,
                "size_bytes": p.stat().st_size,
            })
        except OSError as e:
            print(f"[load_local] ⚠️  cannot read {p}: {e}")

    print(f"[load_local] 📂 loaded {len(sol_files)} .sol file(s) from {input_path}")
    return {
        "sol_files": sol_files,
        "trace": [_trace("load_local", f"loaded {len(sol_files)} file(s)",
                         path=str(input_path), count=len(sol_files))],
    }


def fetch_onchain(state: AnalysisState) -> dict:
    """
    链上合约拉取节点（Day 3 实现）。
    """
    from ...tools.etherscan import etherscan_get_source, save_sources_to_tmpdir

    address = state["input_path"]
    network = state.get("network", "mainnet")

    print(f"[fetch_onchain] 🔗 fetching {address} on {network} ...")
    result = etherscan_get_source(address, network)

    if not result["success"]:
        print(f"[fetch_onchain] ❌ {result['error']}")
        return {
            "sol_files": [],
            "trace": [_trace("fetch_onchain", f"fetch failed: {result['error']}",
                             address=address, network=network)],
        }

    files = result["files"]
    contract_name = result["contract_name"]
    compiler_version = result["compiler_version"]

    print(f"[fetch_onchain] ✅ {contract_name} — {len(files)} file(s), compiler {compiler_version}")

    tmp_dir = save_sources_to_tmpdir(files)
    sol_files = []
    for f in files:
        content = f["content"]
        sol_files.append({
            "path": str(Path(tmp_dir) / f["path"]),
            "content": content,
            "size_bytes": len(content.encode("utf-8")),
        })

    return {
        "sol_files": sol_files,
        "trace": [_trace(
            "fetch_onchain",
            f"fetched {len(sol_files)} file(s) for {contract_name}",
            address=address,
            network=network,
            contract_name=contract_name,
            compiler_version=compiler_version,
            tmp_dir=tmp_dir,
        )],
    }
