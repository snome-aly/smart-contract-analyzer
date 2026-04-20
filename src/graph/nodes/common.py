from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from typing import Any

from ..state import AnalysisState


def _trace(node: str, msg: str, **extra: Any) -> dict:
    """构造一条 trace 记录，统一格式。"""
    return {
        "node": node,
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "msg": msg,
        **extra,
    }


_REASONING_MODELS = {
    # OpenAI o-series
    "o1", "o1-mini", "o1-preview", "o3-mini",
    # DeepSeek reasoner (litellm prefix format)
    "deepseek/deepseek-reasoner",
    # bare name (legacy)
    "deepseek-reasoner",
}


def _build_llm():
    """
    使用 LiteLLM 构建 LLM 实例，支持 100+ 厂商（OpenAI、Anthropic、DeepSeek、Groq、Ollama 等）。

    环境变量：
      LLM_MODEL — LiteLLM 格式的模型名称，默认 gpt-4o-mini
                  示例：
                    gpt-4o                              (OpenAI，需要 OPENAI_API_KEY)
                    deepseek/deepseek-chat              (DeepSeek，需要 DEEPSEEK_API_KEY)
                    anthropic/claude-3-5-sonnet-20241022 (Anthropic，需要 ANTHROPIC_API_KEY)
                    groq/llama-3.1-70b-versatile        (Groq，需要 GROQ_API_KEY)
                    ollama/llama3                       (本地 Ollama，无需 key)
    """
    from langchain_litellm import ChatLiteLLM

    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    kwargs: dict = {"model": model}
    if model not in _REASONING_MODELS:
        kwargs["temperature"] = 0

    return ChatLiteLLM(**kwargs)


def _format_findings(tool_result: dict, file_path: str) -> str:
    """
    将单个工具的 issues 列表格式化为易读文本，只保留与 file_path 相关的条目。
    供 Prompt 模板中的 {slither_findings} 等占位符使用。
    """
    if not tool_result or tool_result.get("status") == "not_installed":
        return "工具未安装，跳过。"

    issues = tool_result.get("issues", [])
    file_name = Path(file_path).name
    relevant = [
        i for i in issues
        if Path(i.get("file", "")).name == file_name or i.get("file") == file_path
    ]

    if not relevant:
        return "未发现问题。"

    lines = []
    for issue in relevant:
        line_info = f" (line {issue['line']})" if issue.get("line") else ""
        conf_info = f" [confidence: {issue['confidence']}]" if issue.get("confidence") else ""
        desc = issue.get("description", "")[:200]
        lines.append(
            f"- [{issue['severity']}] {issue['check']}{line_info}{conf_info}: {desc}"
        )
    return "\n".join(lines)


def _parse_json_response(text: str) -> dict:
    """
    从 LLM 输出中提取 JSON，容错处理以下情况：
      1. 纯 JSON（理想情况）
      2. Markdown 代码块包裹的 JSON（```json ... ```）
      3. 文本中间夹杂 JSON 块
    """
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass

    return {"parse_error": True, "raw_response": text[:2000]}


def _ordered_file_paths(state: AnalysisState) -> list[str]:
    order = list(state.get("analysis_order", []))
    if order:
        return order
    return [sol["path"] for sol in state.get("sol_files", [])]


def _get_sol_file_by_path(state: AnalysisState, file_path: str) -> dict:
    for sol in state.get("sol_files", []):
        if sol["path"] == file_path:
            return sol
    raise KeyError(f"sol file not found: {file_path}")
