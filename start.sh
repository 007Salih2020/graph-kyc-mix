#!/usr/bin/env bash

set -euo pipefail

PORT="${1:-8503}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/venv"
PYTHON_BIN="$VENV_DIR/bin/python"
PIP_BIN="$VENV_DIR/bin/pip"
MPLCONFIGDIR="$SCRIPT_DIR/.mplconfig"

echo ""
echo "============================================================"
echo "  graph-kyc-mix"
echo "  Mixed KYC + Graph Workspace"
echo "  Port: $PORT"
echo "============================================================"
echo ""

runtime_ready() {
    "$PYTHON_BIN" -c "import fastapi, streamlit, networkx, openai, pandas, numpy" >/dev/null 2>&1
}

find_site_packages() {
    local root="$1"
    find "$root" -maxdepth 2 -type d -name site-packages 2>/dev/null | head -n 1
}

hydrate_from_siblings() {
    local target_site
    local kyc_site
    local graph_site

    target_site="$(find_site_packages "$VENV_DIR/lib")"
    kyc_site="$(find_site_packages "$SCRIPT_DIR/../kyc-autopilot/venv/lib")"
    graph_site="$(find_site_packages "$SCRIPT_DIR/../sentinel-graph-ai/venv/lib")"

    if [ -z "$target_site" ]; then
        return 1
    fi

    if [ -n "$kyc_site" ] && [ -d "$kyc_site" ]; then
        echo "▶ Hydrating runtime from kyc-autopilot venv..."
        rsync -a "$kyc_site/" "$target_site/"
    fi

    if [ -n "$graph_site" ] && [ -d "$graph_site" ]; then
        echo "▶ Hydrating runtime from sentinel-graph-ai venv..."
        rsync -a "$graph_site/" "$target_site/"
    fi
}

clear_all_caches() {
    echo "▶ Clearing caches..."
    find "$SCRIPT_DIR" -type d -name "__pycache__" -not -path "$VENV_DIR/*" -exec rm -rf {} + 2>/dev/null || true
    find "$SCRIPT_DIR" -type f \( -name "*.pyc" -o -name "*.pyo" \) -not -path "$VENV_DIR/*" -delete 2>/dev/null || true
    rm -rf "$SCRIPT_DIR/.pytest_cache" "$SCRIPT_DIR/.ruff_cache" "$SCRIPT_DIR/.mypy_cache" 2>/dev/null || true
    rm -rf "$SCRIPT_DIR/.streamlit/cache" "$SCRIPT_DIR/.streamlit/.cache" 2>/dev/null || true
    rm -rf "$HOME/.streamlit/cache" 2>/dev/null || true
    rm -rf "$MPLCONFIGDIR" 2>/dev/null || true
    mkdir -p "$MPLCONFIGDIR"
}

free_port() {
    local port="$1"
    local pids

    pids="$(lsof -ti tcp:"$port" 2>/dev/null || true)"
    if [ -n "$pids" ]; then
        echo "▶ Port $port is in use. Killing process(es): $pids"
        kill -9 $pids 2>/dev/null || true
        sleep 1
    fi

    pids="$(lsof -ti tcp:"$port" 2>/dev/null || true)"
    if [ -n "$pids" ]; then
        echo "✗ Port $port is still busy after kill attempt: $pids"
        exit 1
    fi

    echo "▶ Port $port is free."
}

if [ ! -d "$VENV_DIR" ]; then
    echo "▶ Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

if [ ! -f "$SCRIPT_DIR/.env" ] && [ -f "$SCRIPT_DIR/.env.example" ]; then
    cp "$SCRIPT_DIR/.env.example" "$SCRIPT_DIR/.env"
    echo "▶ Created .env from .env.example"
fi

echo "▶ Preparing runtime directories..."
mkdir -p "$SCRIPT_DIR/data/output"

echo "▶ Checking runtime dependencies..."
if runtime_ready; then
    echo "▶ Runtime dependencies already available."
else
    hydrate_from_siblings || true
fi

if runtime_ready; then
    echo "▶ Runtime dependency check passed."
else
    echo "▶ Installing project dependencies..."
    "$PIP_BIN" install -r "$SCRIPT_DIR/requirements.txt"
fi

clear_all_caches
free_port "$PORT"

echo "▶ Starting Streamlit..."
echo "▶ URL: http://localhost:$PORT"
echo ""

cd "$SCRIPT_DIR"
export MPLCONFIGDIR
exec "$PYTHON_BIN" -m streamlit run "$SCRIPT_DIR/ui.py" \
    --server.port "$PORT" \
    --server.address localhost \
    --server.headless true \
    --server.runOnSave false \
    --browser.gatherUsageStats false
