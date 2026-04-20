#!/bin/bash
# Smart Contract Analyzer — 一键环境安装脚本
# 用法：bash setup.sh

set -e  # 任意一步失败即停止

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE_DIR"

echo ""
echo "🔧 Smart Contract Analyzer — Environment Setup"
echo "================================================"

# ── 1. 创建 / 确认 .venv ─────────────────────────────────────────────────────
if [ ! -d ".venv" ]; then
  echo "📦 Creating virtual environment..."
  python3 -m venv .venv
else
  echo "✅ .venv already exists"
fi

VENV_PYTHON="$BASE_DIR/.venv/bin/python"
VENV_PIP="$BASE_DIR/.venv/bin/pip"

echo "🐍 Python: $($VENV_PYTHON --version)"

# ── 2. 升级 pip ───────────────────────────────────────────────────────────────
echo ""
echo "📦 Upgrading pip..."
"$VENV_PIP" install --upgrade pip -q

# ── 3. 安装 Python 依赖 ───────────────────────────────────────────────────────
echo ""
echo "📦 Installing Python dependencies..."
"$VENV_PIP" install \
  langgraph \
  langchain-openai \
  langchain-core \
  python-dotenv \
  httpx \
  typer \
  rich \
  slither-analyzer \
  solc-select

echo ""
echo "📦 Installing Mythril (this may take a few minutes)..."
"$VENV_PIP" install mythril

# ── 4. 安装 solc 编译器（Slither 需要） ──────────────────────────────────────
echo ""
echo "🔧 Installing solc 0.8.0 via solc-select..."
"$BASE_DIR/.venv/bin/solc-select" install 0.8.0
"$BASE_DIR/.venv/bin/solc-select" use 0.8.0

# ── 5. 安装 Solhint（Node.js 工具） ──────────────────────────────────────────
echo ""
if command -v npm &>/dev/null; then
  echo "📦 Installing solhint via npm..."
  npm install -g solhint
  # 初始化默认配置（如果还没有）
  if [ ! -f ".solhint.json" ]; then
    echo '{ "extends": "solhint:recommended" }' > .solhint.json
    echo "✅ Created .solhint.json"
  fi
else
  echo "⚠️  npm not found — skipping solhint"
  echo "   Install Node.js from https://nodejs.org then run: npm install -g solhint"
fi

# ── 6. 复制 .env ──────────────────────────────────────────────────────────────
echo ""
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "✅ Created .env from .env.example"
  echo "   ⚠️  Please fill in OPENAI_API_KEY in .env before running Day 4+"
else
  echo "✅ .env already exists"
fi

# ── 7. 验证安装 ───────────────────────────────────────────────────────────────
echo ""
echo "🧪 Verifying tool installation..."

check_tool() {
  local name=$1
  local bin="$BASE_DIR/.venv/bin/$name"
  if [ -f "$bin" ]; then
    echo "  ✅ $name: $($bin --version 2>&1 | head -1)"
  else
    # 也检查 PATH 中的全局安装
    if command -v "$name" &>/dev/null; then
      echo "  ✅ $name (global): $(command -v $name)"
    else
      echo "  ❌ $name: not found"
    fi
  fi
}

check_tool slither
check_tool myth
check_tool solhint

# ── 8. 运行 Hello-World 测试 ──────────────────────────────────────────────────
echo ""
echo "🚀 Running hello-world pipeline test..."
"$VENV_PYTHON" -m src.graph.graph

echo ""
echo "================================================"
echo "✅ Setup complete!"
echo ""
echo "To activate the venv manually:"
echo "  source .venv/bin/activate"
echo ""
echo "To analyze a contract:"
echo "  .venv/bin/python main.py analyze --path test_contracts/VulnerableVault.sol"
echo ""
