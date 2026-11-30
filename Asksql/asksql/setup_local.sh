#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# setup_local.sh — One-time local setup for AskSQL agent
# Run this once from your laptop inside the campaign-ops/asksql/ directory
# ─────────────────────────────────────────────────────────────────────────────

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'
BOLD='\033[1m'; NC='\033[0m'

ok()   { echo -e "${GREEN}✓${NC} $1"; }
warn() { echo -e "${YELLOW}⚠${NC}  $1"; }
err()  { echo -e "${RED}✗${NC} $1"; }

echo -e "\n${BOLD}AskSQL Local Setup${NC}\n"

# ── 1. Python dependency ──────────────────────────────────────────────────────
echo "Installing psycopg2-binary..."
pip install psycopg2-binary requests --break-system-packages -q 2>/dev/null || \
pip install psycopg2-binary requests -q 2>/dev/null
python3 -c "import psycopg2" 2>/dev/null && ok "psycopg2 installed" || err "psycopg2 install failed"

# ── 2. Ollama ─────────────────────────────────────────────────────────────────
if ! command -v ollama &>/dev/null; then
    echo ""
    warn "Ollama not found. Installing..."
    curl -fsSL https://ollama.com/install.sh | sh
fi

if ! curl -sf http://localhost:11434/api/tags &>/dev/null; then
    echo "Starting Ollama..."
    nohup ollama serve > /tmp/ollama.log 2>&1 &
    sleep 3
fi

if curl -sf http://localhost:11434/api/tags &>/dev/null; then
    ok "Ollama running at localhost:11434"
    MODELS=$(curl -sf http://localhost:11434/api/tags | python3 -c \
        "import sys,json; ms=json.load(sys.stdin).get('models',[]); print(', '.join(m['name'] for m in ms))" 2>/dev/null)
    if [ -z "$MODELS" ]; then
        warn "No models. Pulling llama3 and sqlcoder..."
        ollama pull llama3
        ollama pull sqlcoder
    else
        ok "Models: $MODELS"
    fi
else
    warn "Ollama not responding — NL summarization will be skipped (templates still work)"
fi

# ── 3. Shell profile setup ────────────────────────────────────────────────────
PROFILE="$HOME/.zshrc"
[ ! -f "$PROFILE" ] && PROFILE="$HOME/.bashrc"

echo ""
echo -e "${BOLD}Environment variables to add to $PROFILE:${NC}"
echo ""
cat << 'ENVEOF'
# ── AskSQL / Campaign Ops Vault credentials ──────────────────────
export VAULT_ADDR="https://vault-amer.adobe.net"
export VAULT_APP_ROLE_ID="e6a0ff4d-89f3-1278-4020-b15f34b9eaa6"
export VAULT_APP_ROLE_SECRET_ID="9bb97b10-aede-9a94-92ee-bc91d2502a94"
export VAULT_TOKEN="dummy"   # vault.py auto-replaces this on first run

# Path to campaign.conf (needed by ims.py → aci.py)
# Change this to wherever campaign.conf lives on your machine:
export CONF_PATH="/path/to/campaign-ops/conf"
# ─────────────────────────────────────────────────────────────────
ENVEOF

echo ""
read -p "Add these to $PROFILE now? (y/n): " ADD_TO_PROFILE
if [[ "$ADD_TO_PROFILE" == "y" ]]; then
    cat >> "$PROFILE" << 'ENVEOF'

# ── AskSQL / Campaign Ops Vault credentials ──────────────────────
export VAULT_ADDR="https://vault-amer.adobe.net"
export VAULT_APP_ROLE_ID="e6a0ff4d-89f3-1278-4020-b15f34b9eaa6"
export VAULT_APP_ROLE_SECRET_ID="9bb97b10-aede-9a94-92ee-bc91d2502a94"
export VAULT_TOKEN="dummy"
export CONF_PATH="/path/to/campaign-ops/conf"
# ─────────────────────────────────────────────────────────────────
ENVEOF
    ok "Added to $PROFILE — run: source $PROFILE"
fi

# ── 4. Quick verification ─────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}Verifying setup...${NC}"
python3 vault_connect_test.py 2>/dev/null | head -20 || \
    warn "Run: python3 vault_connect_test.py (after setting env vars)"

echo ""
echo -e "${BOLD}Next steps:${NC}"
echo "  1. source $PROFILE"
echo "  2. python3 vault_connect_test.py          ← verify Vault + find DB path"
echo "  3. python3 asksql_local_test.py --list-instances"
echo "  4. python3 asksql_local_test.py --instance <name> --ping-only"
echo "  5. python3 asksql_local_test.py --instance <name> --interactive"
echo ""
