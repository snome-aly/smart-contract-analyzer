# Smart Contract Security Analyzer

AI-powered smart contract security analysis platform. Runs Slither, Mythril, and Solhint in parallel, then feeds results to an LLM for consolidated security reporting.

**Live:** https://analysis.snome.xyz/

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         LangGraph Pipeline                       │
│                                                                  │
│  START → input_router → load_local ──┐                         │
│                      └─ fetch_onchain ┘→ tool_scan              │
│                          → llm_analyze → gas_analyze            │
│                          → generate_report → END                │
└─────────────────────────────────────────────────────────────────┘
```

| Layer | Tool | Purpose |
|---|---|---|
| Static Analysis | Slither | Data flow, control flow, vulnerability patterns |
| Symbolic Execution | Mythril | Memory modeling, EVM reachability |
| Linting | Solhint | Style, best practices, security rules |
| AI Synthesis | LLM (configurable) | Prioritized, human-readable report |

### Source Layout

```
src/
├── graph/          LangGraph state machine
│   ├── state.py   AnalysisState TypedDict
│   └── graph.py   build_graph(), pipeline construction
├── tools/          Analysis engine wrappers
│   ├── slither_runner.py
│   ├── mythril_runner.py
│   ├── solhint_runner.py
│   └── etherscan.py   Fetches verified source from Etherscan V2 API
├── prompts/        LLM prompt templates
├── report/         Markdown report generation
└── tracing/        Execution trace + token accounting
```

---

## Quick Start

### Docker (recommended)

```bash
cp .env.example .env   # fill in LLM_API_KEY
docker compose up -d
open http://localhost:8926
```

### Local Development

```bash
bash setup.sh           # installs .venv, Python deps, solc, solhint
source .venv/bin/activate

# Fill in OPENAI_API_KEY (or any LiteLLM-supported key) in .env

# CLI — analyze a local file
python main.py analyze --path test_contracts/VulnerableVault.sol

# CLI — analyze an on-chain contract (requires ETHERSCAN_API_KEY)
python main.py analyze --address 0xdAC17F958D2ee523a2206206994597C13D831ec7 --network mainnet

# CLI — with checkpoint resume
python main.py analyze --path foo.sol --checkpoint
```

---

## Configuration

### LLM Provider

Supports any LiteLLM provider. Set `LLM_MODEL` and the corresponding API key in `.env`:

| Model | Key |
|---|---|
| `deepseek/deepseek-chat` | `DEEPSEEK_API_KEY` |
| `gpt-4o-mini` | `OPENAI_API_KEY` |
| `anthropic/claude-3-5-sonnet-20241022` | `ANTHROPIC_API_KEY` |
| `ollama/llama3` | _(no key needed)_ |

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `LLM_MODEL` | `deepseek/deepseek-chat` | LiteLLM model identifier |
| `OPENAI_API_KEY` | — | Required for LLM analysis |
| `ETHERSCAN_API_KEY` | — | Required for on-chain contract fetching |
| `REDIS_URL` | `redis://redis:6379` | BullMQ job queue |
| `REPORT_DIR` | `/app/reports` | Where reports are written |

---

## Deployment

### Local (Docker Compose)

```bash
docker compose up -d
```

### Cloud (HTTPS with Caddy)

Prerequisites: a domain with an A record pointing to your server.

```bash
# On the server
scp .env your-server:/path/to/
ssh your-server
docker compose -f docker-compose.cloud.yml up -d
```

Caddy automatically provisions TLS certificates.

### Updating the Cloud Deployment

```bash
# 1. Build and push the image (from project root)
docker buildx build -f Dockerfile.web \
  --platform linux/amd64 \
  -t snome/scsa-web:latest \
  --no-cache \
  --build-arg CACHEBUST=$(date +%s) \
  --push .

# 2. On the server
docker pull snome/scsa-web:latest
docker compose -f docker-compose.cloud.yml up -d --force-recreate web
```

---

## Report Output

Each analysis produces a Markdown report saved to `REPORT_DIR` with:

- **Vulnerability findings** — severity (Critical/High/Medium/Low), check name, file/line, description, confidence
- **Risk summary** — overall risk rating, issue counts by severity
- **Gas optimization suggestions** — actionable opportunities to reduce transaction costs
- **AI synthesis** — LLM-generated explanation and prioritization

Reports are downloadable from the web UI or found in the `reports/` directory.

---

## Development

### Pipeline Smoke Test

```bash
source .venv/bin/activate
python -m src.graph.graph
```

### Tech Stack

- **Pipeline orchestration:** LangGraph
- **LLM integration:** LiteLLM (100+ provider support)
- **Job queue:** BullMQ + Redis
- **Frontend:** Next.js 14 + Tailwind CSS
- **Backend API:** FastAPI / Next.js API routes
- **Static analysis:** Slither, Mythril, Solhint
