"""
Smart Contract Security Analyzer — CLI 入口 (Typer)

用法示例：
  # 分析本地文件
  python main.py analyze --path test_contracts/VulnerableVault.sol

  # 分析链上合约
  python main.py analyze --address 0xdAC17F958D2ee523a2206206994597C13D831ec7 --network mainnet

  # 批量评估（Day 7）
  python main.py eval --dir eval/contracts

  # 查看帮助
  python main.py --help
  python main.py analyze --help
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from enum import Enum
from pathlib import Path
from typing import Annotated, Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

load_dotenv()  # 读取 .env 文件

app = typer.Typer(
    name="analyzer",
    help="🔐 Smart Contract Security Analyzer — powered by LangGraph + LLM",
    rich_markup_mode="rich",
    no_args_is_help=True,
)
console = Console()


def _checkpoint_thread_id(
    *,
    input_type: str,
    input_path: str,
    network: str,
) -> str:
    """为同一分析目标生成稳定的 checkpoint 线程 ID。"""
    normalized_path = input_path if input_type == "local" else input_path.lower()
    payload = f"{input_type}|{normalized_path}|{network}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    prefix = "local" if input_type == "local" else "onchain"
    return f"{prefix}-{digest}"


# ── 枚举类型（Typer 用于 choices 校验） ──────────────────────────────────────

class Network(str, Enum):
    mainnet = "mainnet"
    sepolia = "sepolia"


# ── analyze 子命令 ─────────────────────────────────────────────────────────────

@app.command()
def analyze(
    path: Annotated[
        Optional[Path],
        typer.Option("--path", "-p", help="本地 .sol 文件或目录", metavar="FILE_OR_DIR"),
    ] = None,
    address: Annotated[
        Optional[str],
        typer.Option("--address", "-a", help="链上合约地址 (0x...)", metavar="0x..."),
    ] = None,
    network: Annotated[
        Network,
        typer.Option("--network", "-n", help="链上网络"),
    ] = Network.mainnet,
    checkpoint: Annotated[
        bool,
        typer.Option("--checkpoint", help="启用 SqliteSaver 断点续跑 (Day 6)"),
    ] = False,
    save_json: Annotated[
        bool,
        typer.Option("--json", help="同时保存 JSON 格式的摘要"),
    ] = False,
) -> None:
    """分析单个智能合约（本地文件 或 链上地址）。"""
    from src.graph.graph import build_graph
    from src.graph.state import initial_state

    # ── 互斥参数校验 ───────────────────────────────────────────────────────
    if path is None and address is None:
        console.print("[bold red]❌ 请指定 --path 或 --address 中的一个[/bold red]")
        raise typer.Exit(code=1)
    if path is not None and address is not None:
        console.print("[bold red]❌ --path 和 --address 不能同时使用[/bold red]")
        raise typer.Exit(code=1)

    # ── 构建初始 state ─────────────────────────────────────────────────────
    if path is not None:
        resolved = str(path.resolve())
        state = initial_state(input_path=resolved, input_type="local")
    else:
        state = initial_state(
            input_path=address,
            input_type="onchain",
            network=network.value,
        )

    # ── 运行流水线 ─────────────────────────────────────────────────────────
    console.print(Panel(
        f"[bold cyan]target:[/bold cyan] {state['input_path']}\n"
        f"[bold cyan]type  :[/bold cyan] {state['input_type']}\n"
        f"[bold cyan]network:[/bold cyan] {state['network']}",
        title="🚀 Starting Analysis",
        border_style="cyan",
    ))

    # ── 运行流水线（带 token 计数） ───────────────────────────────────────
    from langchain_community.callbacks import get_openai_callback
    from src.tracing.tracer import AnalysisTracer

    with console.status("[bold green]Running analysis pipeline...[/bold green]"):
        graph = build_graph(use_checkpoint=checkpoint)
        with get_openai_callback() as cb:
            if checkpoint:
                thread_id = _checkpoint_thread_id(
                    input_type=state["input_type"],
                    input_path=state["input_path"],
                    network=state["network"],
                )
                config = {"configurable": {"thread_id": thread_id}}
                snapshot = graph.get_state(config)

                if snapshot.next:
                    next_nodes = ", ".join(snapshot.next)
                    console.print(
                        f"[dim]♻️ Found unfinished analysis for this target. "
                        f"Resuming from: {next_nodes}[/dim]"
                    )
                    result = graph.invoke(None, config)
                else:
                    if snapshot.values and getattr(graph, "checkpointer", None):
                        graph.checkpointer.delete_thread(thread_id)
                    result = graph.invoke(state, config)
            else:
                result = graph.invoke(state)

    # ── 保存报告 ───────────────────────────────────────────────────────────
    report_dir = Path(os.getenv("REPORT_DIR", "reports"))
    report_dir.mkdir(exist_ok=True)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = path.stem if path else state["input_path"][:10]
    report_path = report_dir / f"{stem}_{ts}.md"
    report_path.write_text(result["report"], encoding="utf-8")

    # ── 保存 trace ─────────────────────────────────────────────────────────
    tracer = AnalysisTracer.from_state(result["trace"], session_id=ts)
    tracer.set_token_usage(
        prompt_tokens=cb.prompt_tokens,
        completion_tokens=cb.completion_tokens,
        total_cost_usd=cb.total_cost,
    )
    trace_path = tracer.save("traces")
    console.print(f"\n[dim]{tracer.summary()}[/dim]")

    # ── 打印摘要表格 ───────────────────────────────────────────────────────
    table = Table(title="📊 Analysis Summary", border_style="green")
    table.add_column("Field", style="bold")
    table.add_column("Value")
    for k, v in result["summary"].items():
        table.add_row(str(k), str(v))
    console.print(table)

    console.print(f"\n[bold green]✅ Report saved →[/bold green] {report_path}")
    console.print(f"[dim]📋 Trace saved  → {trace_path}[/dim]")

    # ── 可选：保存 JSON ────────────────────────────────────────────────────
    if save_json:
        json_path = report_dir / f"{stem}_{ts}_summary.json"
        json_path.write_text(json.dumps(result["summary"], indent=2), encoding="utf-8")
        console.print(f"[bold green]📄 JSON summary →[/bold green] {json_path}")


# ── eval 子命令 ────────────────────────────────────────────────────────────────

@app.command()
def eval(
    dataset: Annotated[
        Path,
        typer.Option("--dataset", help="JSONL 评估数据集路径"),
    ] = Path("eval/dataset.jsonl"),
    output_dir: Annotated[
        str,
        typer.Option("--output-dir", help="报告输出目录"),
    ] = "eval/reports",
) -> None:
    """批量评估数据集中的所有合约，输出质量基线报告（Day 7）。"""
    from eval.runner import run_eval

    console.print(Panel(
        f"[bold cyan]dataset:[/bold cyan] {dataset}\n"
        f"[bold cyan]output :[/bold cyan] {output_dir}",
        title="🧪 Eval — Quality Baseline",
        border_style="cyan",
    ))

    with console.status("[bold green]Running eval pipeline...[/bold green]"):
        outcome = run_eval(
            dataset_path=str(dataset),
            output_dir=output_dir,
            verbose=True,
        )

    s = outcome["summary"]
    table = Table(title="📊 Eval Summary", border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Total Cases",   str(s["total_cases"]))
    table.add_row("Passed",        f"{s['passed']} / {s['ok']}")
    table.add_row("Avg Recall",    f"{s['avg_recall']:.1%}")
    table.add_row("Avg Tag Recall", f"{s['avg_tag_recall']:.1%}")
    table.add_row("Severity Match", f"{s['severity_match_rate']:.1%}")
    table.add_row("Neg Pass Rate", f"{s['negative_pass_rate']:.1%}")
    table.add_row("Overall Pass",  f"{s['overall_pass_rate']:.1%}")
    console.print(table)
    console.print(f"\n[bold green]📋 Report saved →[/bold green] {outcome['report_path']}")


# ── 入口 ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app()
