from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
load_dotenv()

QUEUE_NAME = "contract-analysis"
CANCEL_KEY_PREFIX = "scsa:cancel:"


class JobCancelledError(Exception):
    pass

# LangGraph 节点 → (进度%, 描述文字, frontend step id)
# 注意：prepare_* 节点完成时，对应的"主步骤"尚未开始；
# 用独立的 step id 让前端保持正确的 active 状态。
_NODE_PROGRESS = {
    "input_router":          (8,  "Routing input",                        "routing"),
    "load_local":            (15, "Loading contract file",                "loading"),
    "fetch_onchain":         (15, "Fetching contract from Etherscan",     "loading"),
    "tool_scan":             (55, "Static analysis complete",             "tool_scan"),
    "prepare_llm_analysis":  (57, "Starting LLM security analysis",      "pre_llm"),
    "llm_analyze_file":      (75, "LLM security analysis complete",      "llm_analyze"),
    "prepare_gas_analysis":  (77, "Starting gas optimization analysis",  "pre_gas"),
    "gas_analyze_file":      (88, "Gas optimization complete",           "gas_analyze"),
    "generate_report":       (93, "Report generation complete",          "reporting"),
}


async def _update_progress(
    job, *, status: str, progress: int, current_step: str, current_node: str = ""
) -> None:
    await job.updateProgress({
        "status": status,
        "progress": progress,
        "currentStep": current_step,
        "currentNode": current_node,
        "updatedAt": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z",
    })


async def _is_cancelled(redis_client, job_id: str) -> bool:
    """Check whether the user has requested cancellation for this job."""
    try:
        return await redis_client.exists(f"{CANCEL_KEY_PREFIX}{job_id}") > 0
    except Exception:
        return False


async def _invoke_graph_streaming(graph, initial_state, invoke_kwargs: dict, job, redis_client) -> dict:
    """
    在后台线程中运行 graph.stream()，每个节点完成后向主协程推送进度更新。
    每个节点完成后检查 Redis 取消标志；检测到时抛出 JobCancelledError。
    返回值与 graph.invoke() 相同（最终完整 state）。
    """
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()

    def _do_stream() -> None:
        last_state = None
        prev_trace_len = 0
        try:
            for snapshot in graph.stream(
                initial_state,
                **invoke_kwargs,
                stream_mode="values",
            ):
                last_state = snapshot
                trace = snapshot.get("trace", [])
                for entry in trace[prev_trace_len:]:
                    node_name = entry.get("node", "")
                    if node_name:
                        asyncio.run_coroutine_threadsafe(
                            q.put(("node", node_name)), loop
                        )
                prev_trace_len = len(trace)
            asyncio.run_coroutine_threadsafe(q.put(("done", last_state)), loop)
        except Exception as exc:
            asyncio.run_coroutine_threadsafe(q.put(("error", exc)), loop)

    t = threading.Thread(target=_do_stream, daemon=True)
    t.start()

    final_result = None
    while True:
        item = await q.get()
        kind = item[0]
        if kind == "node":
            node_name = item[1]
            # Check for user cancellation before reporting this node
            if await _is_cancelled(redis_client, str(job.id)):
                raise JobCancelledError(f"Cancelled after node: {node_name}")
            info = _NODE_PROGRESS.get(node_name)
            if info:
                pct, desc, node_id = info
                await _update_progress(
                    job,
                    status="analyzing",
                    progress=pct,
                    current_step=desc,
                    current_node=node_id,
                )
        elif kind == "done":
            final_result = item[1]
            break
        elif kind == "error":
            raise item[1]

    t.join()
    return final_result


def _checkpoint_thread_id(*, input_type: str, input_value: str, network: str) -> str:
    """为同一分析目标生成稳定的 checkpoint 线程 ID。"""
    normalized = input_value.lower() if input_type in {"onchain", "git"} else input_value
    digest = hashlib.sha256(f"{input_type}|{normalized}|{network}".encode("utf-8")).hexdigest()[:16]
    return f"{input_type}-{digest}"


def _delete_checkpoint(graph, thread_id: str) -> None:
    """删除指定线程的 checkpoint，忽略任何错误。"""
    try:
        checkpointer = getattr(graph, "checkpointer", None)
        if checkpointer and thread_id:
            checkpointer.delete_thread(thread_id)
            print(f"[cancel] ✅ checkpoint deleted for thread {thread_id}")
    except Exception as e:
        print(f"[cancel] ⚠️  failed to delete checkpoint: {e}")


def _prepare_git_repo(job_id: str, repo_url: str) -> str:
    parsed = urlparse(repo_url)
    allow_any_git_url = os.getenv("ALLOW_ANY_GIT_URL") == "true"
    if not allow_any_git_url and not (
        parsed.scheme == "https"
        and parsed.netloc.lower() == "github.com"
        and parsed.path.count("/") >= 2
    ):
        raise ValueError("Only public GitHub HTTPS repository URLs are allowed by default")

    repo_root = Path("/tmp/repos")
    repo_root.mkdir(parents=True, exist_ok=True)
    repo_dir = repo_root / str(job_id)

    if repo_dir.exists():
        shutil.rmtree(repo_dir)

    subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, str(repo_dir)],
        check=True,
        timeout=120,
    )

    if os.getenv("ALLOW_REPO_INSTALLS") == "true":
        if (repo_dir / "package.json").exists():
            subprocess.run(["npm", "install", "--ignore-scripts"], cwd=repo_dir, timeout=120, check=False)
        elif (repo_dir / "foundry.toml").exists():
            subprocess.run(["forge", "install"], cwd=repo_dir, timeout=120, check=False)

    return str(repo_dir)


async def process_analysis(job, token) -> dict:
    import redis.asyncio as aioredis
    from src.graph.graph import build_graph
    from src.graph.state import initial_state
    from src.tracing.tracer import AnalysisTracer

    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")
    redis_client = aioredis.from_url(redis_url, decode_responses=True)

    data = job.data or {}
    input_type = data.get("inputType", "local")
    input_value = data.get("inputValue", "")
    network = data.get("network", "mainnet")
    use_checkpoint = bool(data.get("checkpoint", True))
    checkpoint_input_type = input_type
    checkpoint_input_value = input_value
    thread_id: str | None = None

    if not input_value:
        raise ValueError("inputValue is required")

    if input_type == "git":
        await _update_progress(
            job,
            status="cloning",
            progress=5,
            current_step=f"Cloning repository: {input_value}",
            current_node="",
        )
        input_value = _prepare_git_repo(str(job.id), input_value)
        input_type = "local"

    await _update_progress(
        job,
        status="analyzing",
        progress=5,
        current_step="Starting analysis pipeline",
        current_node="",
    )

    graph = build_graph(use_checkpoint=use_checkpoint)
    if input_type == "local":
        state = initial_state(input_path=input_value, input_type="local")
    elif input_type == "onchain":
        state = initial_state(input_path=input_value, input_type="onchain", network=network)
    else:
        raise ValueError(f"unsupported inputType: {input_type}")

    invoke_kwargs: dict = {}
    if use_checkpoint:
        thread_id = _checkpoint_thread_id(
            input_type=checkpoint_input_type,
            input_value=checkpoint_input_value,
            network=network,
        )
        config = {"configurable": {"thread_id": thread_id}}
        invoke_kwargs["config"] = config
        snapshot = graph.get_state(config)

        if snapshot.next:
            await _update_progress(
                job,
                status="resuming",
                progress=10,
                current_step=f"Resuming checkpoint from: {', '.join(snapshot.next)}",
                current_node="",
            )
            try:
                result = await _invoke_graph_streaming(graph, None, invoke_kwargs, job, redis_client)
            except JobCancelledError:
                _delete_checkpoint(graph, thread_id)
                await redis_client.delete(f"{CANCEL_KEY_PREFIX}{job.id}")
                raise
        else:
            if snapshot.values and getattr(graph, "checkpointer", None):
                graph.checkpointer.delete_thread(thread_id)
            try:
                result = await _invoke_graph_streaming(graph, state, invoke_kwargs, job, redis_client)
            except JobCancelledError:
                _delete_checkpoint(graph, thread_id)
                await redis_client.delete(f"{CANCEL_KEY_PREFIX}{job.id}")
                raise
    else:
        try:
            result = await _invoke_graph_streaming(graph, state, {}, job, redis_client)
        except JobCancelledError:
            await redis_client.delete(f"{CANCEL_KEY_PREFIX}{job.id}")
            raise

    report_dir = Path(os.getenv("REPORT_DIR", "/app/reports"))
    report_dir.mkdir(parents=True, exist_ok=True)

    report_path = report_dir / f"{job.id}.md"
    report_path.write_text(result["report"], encoding="utf-8")

    summary_path = report_dir / f"{job.id}.summary.json"
    summary_path.write_text(
        json.dumps(result.get("summary", {}), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    trace_dir = Path(os.getenv("TRACE_DIR", "/app/traces"))
    tracer = AnalysisTracer.from_state(result.get("trace", []), session_id=str(job.id))
    trace_path = tracer.save(str(trace_dir))

    await _update_progress(
        job,
        status="completed",
        progress=100,
        current_step="Analysis complete",
        current_node="reporting",
    )

    return {
        "reportUrl": f"/api/report/{job.id}",
        "reportPath": str(report_path),
        "summaryPath": str(summary_path),
        "tracePath": trace_path,
        "summary": result.get("summary", {}),
    }


async def main() -> None:
    from bullmq import Worker

    worker = Worker(
        QUEUE_NAME,
        process_analysis,
        {
            "connection": os.getenv("REDIS_URL", "redis://localhost:6379"),
            "concurrency": int(os.getenv("WORKER_CONCURRENCY", "2")),
        },
    )
    print(f"Engine worker listening on queue: {QUEUE_NAME}")

    try:
        while True:
            await asyncio.sleep(1)
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(main())
