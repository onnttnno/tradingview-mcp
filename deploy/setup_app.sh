#!/usr/bin/env bash
# Phase 2 — App setup (MUST run as funduser, NOT root)
# Installs: OpenClaw, tradingview-mcp, pip deps, schema, cron jobs, agent workspaces
#
# Usage (after setup_system.sh completes):
#   su - funduser
#   bash ~/tradingview-mcp/deploy/setup_app.sh
#
# Or called automatically by setup_vps.sh wrapper.

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
section() { echo; echo -e "${GREEN}=== $1 ===${NC}"; }
warn()    { echo -e "${RED}WARN: $1${NC}"; }
info()    { echo -e "${YELLOW}INFO: $1${NC}"; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ── Guard: must NOT be root ───────────────────────────────────────────────────
if [[ $EUID -eq 0 ]]; then
    echo "ERROR: Run as funduser, not root."
    echo "  su - funduser"
    echo "  bash ~/tradingview-mcp/deploy/setup_app.sh"
    exit 1
fi

# ── Load .env ─────────────────────────────────────────────────────────────────
ENV_FILE=""
for candidate in "/home/funduser/hedge_fund/.env" "$REPO_DIR/.env" ".env"; do
    if [[ -f "$candidate" ]]; then
        ENV_FILE="$(realpath "$candidate")"
        break
    fi
done

if [[ -z "$ENV_FILE" ]]; then
    echo "ERROR: .env not found at /home/funduser/hedge_fund/.env or $REPO_DIR/.env"
    echo "  setup_system.sh should have placed it — re-run setup_system.sh as root first."
    exit 1
fi
set -a; source "$ENV_FILE"; set +a
info "Loaded env from: $ENV_FILE"

# ── Validate required vars ─────────────────────────────────────────────────────
_required=(DB_PASSWORD REDIS_PASSWORD ANTHROPIC_KEY TELEGRAM_TOKEN TELEGRAM_USER_ID GH_EMAIL GH_NAME)
_missing=()
for var in "${_required[@]}"; do
    val="${!var:-}"
    if [[ -z "$val" || "$val" == *CHANGE_ME* || "$val" == *YOUR_* || "$val" == *you@* ]]; then
        _missing+=("$var")
    fi
done
if [[ ${#_missing[@]} -gt 0 ]]; then
    echo "ERROR: Missing or placeholder values for: ${_missing[*]}"
    echo "  Edit /home/funduser/hedge_fund/.env and re-run."
    exit 1
fi
info "All required env vars validated ✓"

LOG_DIR="$HOME/hedge_fund/logs"
mkdir -p "$LOG_DIR"

# ── 1.7 OpenClaw ──────────────────────────────────────────────────────────────
section "1.7 OpenClaw"
if ! command -v openclaw &>/dev/null; then
    curl -fsSL https://openclaw.ai/install.sh | bash
    export PATH="$HOME/.local/bin:$PATH"
fi
echo "openclaw: $(openclaw --version 2>/dev/null || echo 'installed')"

openclaw onboard \
    --model claude-sonnet-4-6 \
    --anthropic-key "$ANTHROPIC_KEY" \
    --channel telegram \
    --bot-token "$TELEGRAM_TOKEN" \
    --non-interactive 2>/dev/null \
    || warn "openclaw onboard: manual config may be needed (openclaw.json)"

openclaw gateway install

# linger already enabled by setup_system.sh — systemctl --user works directly as funduser
systemctl --user enable --now openclaw-gateway.service 2>/dev/null \
    || warn "openclaw gateway not started — run: systemctl --user enable --now openclaw-gateway.service"

systemctl --user is-active openclaw-gateway.service \
    && echo "Gateway: running" \
    || warn "Gateway not yet active — check: journalctl --user -u openclaw-gateway.service"

# ── 1.8 tradingview-mcp ───────────────────────────────────────────────────────
section "1.8 tradingview-mcp"
uv tool install tradingview-mcp-server

SKILL_DIR="$HOME/.openclaw/workspace/skills/tradingview-mcp"
TOOLS_DIR="$HOME/.openclaw/tools"
mkdir -p "$SKILL_DIR" "$TOOLS_DIR"

cp "$SCRIPT_DIR/agents/SKILL.md" "$SKILL_DIR/SKILL.md" 2>/dev/null \
    || warn "SKILL.md not found in deploy/agents/ — skipping"

mkdir -p "$HOME/hedge_fund/config"
cp "$REPO_DIR/config/sector_profile.json" "$HOME/hedge_fund/config/sector_profile.json" 2>/dev/null || true

# Generate openclaw.json with Telegram credentials injected
OPENCLAW_JSON="$HOME/.openclaw/openclaw.json"
TEMPLATE="$SCRIPT_DIR/agents/openclaw.json.template"
if [[ -f "$TEMPLATE" ]]; then
    jq --arg token "$TELEGRAM_TOKEN" \
       --argjson uid "$TELEGRAM_USER_ID" \
       '.channels.telegram.botToken = $token | .channels.telegram.allowFrom = [$uid | tostring]' \
       "$TEMPLATE" > "$OPENCLAW_JSON"
    chmod 600 "$OPENCLAW_JSON"
    echo "openclaw.json: generated with Telegram credentials"
else
    warn "openclaw.json.template not found at $TEMPLATE — skipping"
fi

# ── 1.9 Folder structure + git config ─────────────────────────────────────────
section "1.9 Folder structure + git config"
mkdir -p "$HOME/hedge_fund"/{logs,backups,config,reports}

# .env was placed by setup_system.sh — do NOT overwrite it
git config --global user.email "$GH_EMAIL"
git config --global user.name  "$GH_NAME"

cat > "$HOME/hedge_fund/.gitignore" <<'EOF'
.env
*.key
sessions/
logs/
backups/
EOF

echo "Folder structure ready, git config set"

# ── 2.1 PostgreSQL schema ─────────────────────────────────────────────────────
section "2.1 PostgreSQL schema"
SCHEMA="$SCRIPT_DIR/schema.sql"
if [[ -f "$SCHEMA" ]]; then
    PGPASSWORD="$DB_PASSWORD" psql -h localhost -U funduser -d hedgefund -f "$SCHEMA"
    echo "Schema applied."
else
    warn "schema.sql not found at $SCHEMA"
    warn "Run manually: PGPASSWORD='<pw>' psql -h localhost -U funduser -d hedgefund -f deploy/schema.sql"
fi

# ── 2.2 pip deps + copy tools ─────────────────────────────────────────────────
section "2.2 agent tools install"
pip3 install psycopg2-binary python-dotenv yfinance pandas pyarrow --break-system-packages -q

REPO_TOOLS="$SCRIPT_DIR/tools"
if [[ -d "$REPO_TOOLS" ]]; then
    cp -r "$REPO_TOOLS/." "$TOOLS_DIR/"
    chmod +x "$TOOLS_DIR"/*.py
    echo "  installed all tools from deploy/tools/ → $TOOLS_DIR/"
else
    warn "deploy/tools/ not found — tools not installed"
fi

HEDGEDB_SKILL="$HOME/.openclaw/workspace/skills/hedgedb"
mkdir -p "$HEDGEDB_SKILL"
cat > "$HEDGEDB_SKILL/SKILL.md" <<'EOF'
---
name: hedgedb
description: >
  Read and write the hedge fund PostgreSQL database.
  Use for: logging signals, reading watchlist, recording positions, audit trail.
---

# hedgedb tool

## Functions available
- log_action(agent_id, agent_name, action, ticker, details, status)
- get_watchlist(status)             → list of watchlist stocks
- get_recent_signals(days)          → recent signals
- get_open_positions()              → open positions
- upsert_signal(ticker, signal, close_price, rsi, bb_width, pattern, reasoning)
- add_to_watchlist(ticker, pillar1, pillar2, pillar3, notes)

## Usage
python3 ~/.openclaw/tools/db.py <function> <json_args>

## Examples
python3 ~/.openclaw/tools/db.py get_watchlist '{"status": "watchlist"}'
python3 ~/.openclaw/tools/db.py upsert_signal '{"ticker":"NVDA","signal":"buy","close_price":875.4,"rsi":58.2}'
EOF

# ── 2.4 Cron jobs ─────────────────────────────────────────────────────────────
section "2.4 Cron jobs (idempotent)"

cat > "$HOME/hedge_fund/backup.sh" <<'EOF'
#!/bin/bash
DIR=~/hedge_fund/backups
mkdir -p "$DIR"
DATE=$(date +%Y%m%d_%H%M)
pg_dump -h localhost -U funduser hedgefund > "$DIR/hf_$DATE.sql"
find "$DIR" -name "*.sql" -mtime +7 -delete
echo "Backup: hf_$DATE.sql"
EOF
chmod +x "$HOME/hedge_fund/backup.sh"

(
  crontab -l 2>/dev/null | grep -v "openclaw\|heartbeat\|backup\.sh\|openclaw-gateway"
  cat <<CRON
# --- OpenClaw / HedgeFund Cron Jobs (managed by setup_app.sh) ---
0  6  * * *           $HOME/hedge_fund/backup.sh >> $LOG_DIR/backup.log 2>&1
*/10 * * * *          systemctl --user is-active openclaw-gateway.service || systemctl --user restart openclaw-gateway.service
15 16 * * 1-5         python3 $HOME/.openclaw/tools/heartbeat_momentum.py >> $LOG_DIR/momentum.log 2>&1
0  9  * * 1           python3 $HOME/.openclaw/tools/heartbeat_reviewer.py  >> $LOG_DIR/reviewer.log 2>&1
30 9  * * 1           python3 $HOME/.openclaw/tools/heartbeat_risk.py      >> $LOG_DIR/risk.log 2>&1
0  9  1-7 1,4,7,10 6  python3 $HOME/.openclaw/tools/heartbeat_auditor.py  >> $LOG_DIR/auditor.log 2>&1
30 9  * * 1-5         python3 $HOME/.openclaw/tools/heartbeat_prefetch.py  >> $LOG_DIR/prefetch.log 2>&1
0  8  * * 1           python3 $HOME/.openclaw/tools/heartbeat_weekly_reflection.py >> $LOG_DIR/weekly_reflection.log 2>&1
CRON
) | crontab -
echo "Cron: backup, gateway watchdog, and 6 agent heartbeats installed ✓"

# ── 3.0 Deploy 7 agent workspaces ─────────────────────────────────────────────
section "3.0 Deploy 7 agent workspaces"

AGENTS_SRC="$SCRIPT_DIR/agents"

if [[ ! -d "$AGENTS_SRC" ]]; then
    warn "deploy/agents/ not found — skipping Phase 3 agent deploy"
else
    OPENCLAW_DIR="$HOME/.openclaw"

    for name in scouter screener reviewer risk sizer momentum auditor; do
        mkdir -p "$OPENCLAW_DIR/workspace-$name/skills"
        cp -r "$OPENCLAW_DIR/workspace/skills/." "$OPENCLAW_DIR/workspace-$name/skills/" 2>/dev/null || true
    done

    mkdir -p "$HOME/hedge_fund/reports"

    for ws in workspace workspace-scouter workspace-screener workspace-reviewer workspace-risk \
               workspace-sizer workspace-momentum workspace-auditor; do
        SRC="$AGENTS_SRC/$ws"
        DST="$OPENCLAW_DIR/$ws"
        mkdir -p "$DST"
        [[ -f "$SRC/SOUL.md"      ]] && cp "$SRC/SOUL.md"      "$DST/SOUL.md"
        [[ -f "$SRC/HEARTBEAT.md" ]] && cp "$SRC/HEARTBEAT.md" "$DST/HEARTBEAT.md"
        [[ -f "$SRC/AGENTS.md"    ]] && cp "$SRC/AGENTS.md"    "$DST/AGENTS.md"
        if [[ -d "$SRC/references" ]]; then
            mkdir -p "$DST/references"
            cp -r "$SRC/references/." "$DST/references/"
            echo "  references/ copied for $ws"
        fi
    done

    # Merge agents list into openclaw.json (channels already injected above)
    TEMPLATE_JSON="$AGENTS_SRC/openclaw.json.template"
    if [[ -f "$TEMPLATE_JSON" && -f "$OPENCLAW_JSON" ]]; then
        python3 - <<PYEOF
import json
with open("$OPENCLAW_JSON") as f:
    cfg = json.load(f)
with open("$TEMPLATE_JSON") as f:
    tmpl = json.load(f)
cfg.setdefault("agents", {})["list"] = tmpl["agents"]["list"]
cfg.setdefault("bindings", [])
if not cfg["bindings"]:
    cfg["bindings"] = tmpl["bindings"]
with open("$OPENCLAW_JSON", "w") as f:
    json.dump(cfg, f, indent=2)
print("openclaw.json: 7 agents registered")
PYEOF
        chmod 600 "$OPENCLAW_JSON"
    else
        warn "openclaw.json or template not found — skipping agent list merge"
    fi

    if [[ -d "$AGENTS_SRC/references" ]]; then
        mkdir -p "$OPENCLAW_DIR/agents/references"
        cp -r "$AGENTS_SRC/references/." "$OPENCLAW_DIR/agents/references/"
        echo "  shared references/ installed → $OPENCLAW_DIR/agents/references/"
    fi

    echo "Phase 3 complete: 7 workspaces deployed"
    ls "$OPENCLAW_DIR"/workspace*/SOUL.md 2>/dev/null | sed 's|.*/.openclaw/||' || true
fi

# ── Done ──────────────────────────────────────────────────────────────────────
section "DONE — app setup complete"
echo ""
echo "Verify setup:"
echo "  PGPASSWORD='<pw>' psql -h localhost -U funduser -d hedgefund -c '\\dt'"
echo "  crontab -l | grep heartbeat"
echo "  python3 ~/.openclaw/tools/trading.py technical NASDAQ:NVDA 1D"
echo "  redis-cli -a '$REDIS_PASSWORD' ping"
echo ""
echo "Restart gateway to load SOUL.md files:"
echo "  systemctl --user restart openclaw-gateway.service"
echo "  openclaw status"
echo ""
