# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

AI-powered smart contract security analyzer using LangGraph. Runs Slither, Mythril, and Solhint in parallel, then feeds results to an LLM for consolidated security reporting.

## Setup

```bash
bash setup.sh          # creates .venv, installs Python deps, solc, solhint; copies .env.example → .env
source .venv/bin/activate
# Fill in OPENAI_API_KEY (and optionally ETHERSCAN_API_KEY) in .env
```

## Commands

```bash
# Analyze a local Solidity file
python main.py analyze --path test_contracts/VulnerableVault.sol

# Analyze an on-chain contract (requires ETHERSCAN_API_KEY in .env)
python main.py analyze --address 0xdAC17F958D2ee523a2206206994597C13D831ec7 --network mainnet

# Options
python main.py analyze --path foo.sol --checkpoint   # enable SqliteSaver resume (saves to checkpoints.db)
python main.py analyze --path foo.sol --json         # also save JSON summary

# Batch eval (placeholder, not yet implemented)
python main.py eval --dir eval/contracts

# Run hello-world pipeline smoke test
python -m src.graph.graph

# Run tests
pytest
pytest tests/test_foo.py::test_bar   # single test
```

## Architecture

### LangGraph Pipeline (`src/graph/`)

```
START → input_router → load_local ──┐
                    └─ fetch_onchain ┘→ tool_scan → llm_analyze → gas_analyze → generate_report → END
```

- **`state.py`** — `AnalysisState` TypedDict is the single shared data contract. Nodes receive the full state and return only the fields they modify; LangGraph merges them. The `trace` field uses `Annotated[list, operator.add]` for append-only semantics.
- **`graph.py`** — Builds and compiles the `StateGraph`. Pass `use_checkpoint=True` to enable `SqliteSaver` for resumable runs.
- **`nodes.py`** — All node functions. `tool_scan` runs three tools concurrently via `ThreadPoolExecutor`. `llm_analyze` and `gas_analyze` are currently placeholders (Day 4/5 to implement).

### Tool Runners (`src/tools/`)

Each runner returns a uniform dict: `{status, issues, raw, errors}` where `issues` is a list of `{tool, file, line, severity, check, description, confidence}`.

- **`slither_runner.py`** — Auto-detects `pragma solidity` version and calls `solc-select` to switch before scanning. Exit code 1 = issues found (not an error); exit code 2 = compilation failure.
- **`mythril_runner.py`** — Symbolic execution via `myth analyze`.
- **`solhint_runner.py`** — Style/best-practice linting via `solhint`.
- **`etherscan.py`** — Fetches verified source from Etherscan V2 API (`/v2/api` with `chainid`). Handles three SourceCode formats (plain string, `{{...}}` wrapped StandardJSON, `{...}` StandardJSON). Downloads to `downloaded_contracts/` (visible directory, not temp).

### Environment Variables (`.env`)

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Required for LLM analysis (Day 4+) |
| `LLM_MODEL` | Model name, default `gpt-4o-mini` |
| `ETHERSCAN_API_KEY` | Required for on-chain contract fetching |
| `REDIS_URL` | For BullMQ task queue (Day 9) |
| `REPORT_DIR` | Output directory for reports, default `reports/` |

### Output

Reports are saved as `{stem}_{timestamp}.md` in `REPORT_DIR`. Optional JSON summary with `--json` flag.
