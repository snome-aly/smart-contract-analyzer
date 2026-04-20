"""
构建 LangGraph StateGraph —— Smart Contract Security Analyzer 的主流水线。

流水线结构（Day 1 骨架）：

    START
      ↓
  input_router  ──(conditional)──→  load_local  (input_type == "local")
                                 ↘  fetch_onchain (input_type == "onchain")
                                      ↓
                                  tool_scan
                                      ↓
                              prepare_llm_analysis
                                      ↓
                              llm_analyze_file (loop per file)
                                      ↓
                              prepare_gas_analysis
                                      ↓
                              gas_analyze_file (loop per file)
                                      ↓
                               generate_report
                                      ↓
                                    END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .nodes import (
    fetch_onchain,
    generate_report,
    input_router,
    llm_analyze_file,
    load_local,
    prepare_gas_analysis,
    prepare_llm_analysis,
    route_by_input_type,
    route_gas_progress,
    route_llm_progress,
    tool_scan,
    gas_analyze_file,
)
from .state import AnalysisState, initial_state


def build_graph(use_checkpoint: bool = False):
    """
    构建并编译分析流水线。

    Args:
        use_checkpoint: Day 6 启用 SqliteSaver 断点续跑，Day 1 保持 False。

    Returns:
        编译后的 CompiledGraph，可直接 .invoke() 或 .ainvoke()。
    """
    # ── 1. 创建 StateGraph ──────────────────────────────────────────────────
    builder = StateGraph(AnalysisState)

    # ── 2. 注册所有节点 ─────────────────────────────────────────────────────
    builder.add_node("input_router", input_router)
    builder.add_node("load_local", load_local)
    builder.add_node("fetch_onchain", fetch_onchain)
    builder.add_node("tool_scan", tool_scan)
    builder.add_node("prepare_llm_analysis", prepare_llm_analysis)
    builder.add_node("llm_analyze_file", llm_analyze_file)
    builder.add_node("prepare_gas_analysis", prepare_gas_analysis)
    builder.add_node("gas_analyze_file", gas_analyze_file)
    builder.add_node("generate_report", generate_report)

    # ── 3. 设置入口 ─────────────────────────────────────────────────────────
    builder.set_entry_point("input_router")

    # ── 4. 条件边：input_router → load_local / fetch_onchain ───────────────
    builder.add_conditional_edges(
        "input_router",
        route_by_input_type,
        {
            "load_local": "load_local",
            "fetch_onchain": "fetch_onchain",
        },
    )

    # ── 5. 串行边：两条路径汇合后依次执行 ────────────────────────────────────
    builder.add_edge("load_local", "tool_scan")
    builder.add_edge("fetch_onchain", "tool_scan")
    builder.add_edge("tool_scan", "prepare_llm_analysis")
    builder.add_conditional_edges(
        "prepare_llm_analysis",
        route_llm_progress,
        {
            "llm_analyze_file": "llm_analyze_file",
            "prepare_gas_analysis": "prepare_gas_analysis",
        },
    )
    builder.add_conditional_edges(
        "llm_analyze_file",
        route_llm_progress,
        {
            "llm_analyze_file": "llm_analyze_file",
            "prepare_gas_analysis": "prepare_gas_analysis",
        },
    )
    builder.add_conditional_edges(
        "prepare_gas_analysis",
        route_gas_progress,
        {
            "gas_analyze_file": "gas_analyze_file",
            "generate_report": "generate_report",
        },
    )
    builder.add_conditional_edges(
        "gas_analyze_file",
        route_gas_progress,
        {
            "gas_analyze_file": "gas_analyze_file",
            "generate_report": "generate_report",
        },
    )
    builder.add_edge("generate_report", END)

    # ── 6. 编译 ─────────────────────────────────────────────────────────────
    if use_checkpoint:
        # Day 6：启用 SqliteSaver 实现断点续跑
        try:
            import sqlite3
            from langgraph.checkpoint.sqlite import SqliteSaver
            conn = sqlite3.connect("checkpoints.db", check_same_thread=False)
            checkpointer = SqliteSaver(conn)
            return builder.compile(checkpointer=checkpointer)
        except ImportError:
            print("⚠️  langgraph-checkpoint-sqlite not installed, falling back to no checkpoint")

    return builder.compile()


# ── Hello-world 验证（直接运行此文件时执行） ──────────────────────────────────

if __name__ == "__main__":
    graph = build_graph()

    print("=" * 60)
    print("🧪 Test 1: local file analysis")
    print("=" * 60)
    state1 = initial_state(
        input_path="test_contracts/VulnerableVault.sol",
        input_type="local",
    )
    result1 = graph.invoke(state1)
    print("\n📋 Report preview (first 500 chars):")
    print(result1["report"][:500])
    print("\n📊 Summary:", result1["summary"])
    print(f"🔗 Trace steps: {len(result1['trace'])}")

    print("\n" + "=" * 60)
    print("🧪 Test 2: onchain analysis")
    print("=" * 60)
    state2 = initial_state(
        input_path="0xdAC17F958D2ee523a2206206994597C13D831ec7",
        input_type="onchain",
        network="mainnet",
    )
    result2 = graph.invoke(state2)
    print("\n📊 Summary:", result2["summary"])
    print(f"🔗 Trace steps: {len(result2['trace'])}")

    print("\n✅ Day 1 图跑通！所有节点已注册，流水线正常执行。")
