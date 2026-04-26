#!/usr/bin/env bash
# Hedge Fund VPS Setup — Phases 1 & 2 of HedgeFund_VPS_Build_Guide_v2
# Run as root on fresh Ubuntu 24.04:
#   bash setup_vps.sh
# Idempotent — safe to re-run.

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
section() { echo; echo -e "${GREEN}=== $1 ===${NC}"; }
warn()    { echo -e "${RED}WARN: $1${NC}"; }
info()    { echo -e "${YELLOW}INFO: $1${NC}"; }

# ── Load .env file (all secrets must be in .env — copy .env.example and fill in) ─
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ENV_FILE=""
for candidate in ".env" "$SCRIPT_DIR/../.env" "/home/funduser/hedge_fund/.env"; do
    if [[ -f "$candidate" ]]; then
        ENV_FILE="$candidate"
        break
    fi
done

if [[ -n "$ENV_FILE" ]]; then
    set -a; source "$ENV_FILE"; set +a
    info "Loaded env from: $ENV_FILE"
else
    echo "ERROR: .env file not found."
    echo "  Copy .env.example → .env and fill in all CHANGE_ME values, then re-run."
    exit 1
fi

# ── Validate all required env vars before any changes ─────────────────────────
_required=(DB_PASSWORD REDIS_PASSWORD ANTHROPIC_KEY TELEGRAM_TOKEN TELEGRAM_USER_ID GH_EMAIL GH_NAME)
_missing=()
for var in "${_required[@]}"; do
    val="${!var:-}"
    if [[ -z "$val" || "$val" == *CHANGE_ME* || "$val" == *YOUR_* \
       || "$val" == *you@* || "$val" == "CHANGE_ME_Full_Name" ]]; then
        _missing+=("$var")
    fi
done
if [[ ${#_missing[@]} -gt 0 ]]; then
    echo "ERROR: Missing or placeholder values for: ${_missing[*]}"
    echo "  Edit .env, fill in all CHANGE_ME values, and re-run."
    exit 1
fi
info "All required env vars validated ✓"

# Guard: refuse to run as non-root
if [[ $EUID -ne 0 ]]; then
    warn "Run this script as root (sudo bash setup_vps.sh)"
    exit 1
fi

# ── 1.2 System update ─────────────────────────────────────────────────────────
section "1.2 System update + timezone"
apt-get update -y && apt-get upgrade -y
timedatectl set-timezone America/New_York

# ── 1.3 Non-root user ─────────────────────────────────────────────────────────
section "1.3 Non-root user: funduser"
if ! id funduser &>/dev/null; then
    adduser --disabled-password --gecos "" funduser
fi
usermod -aG sudo funduser
rsync --archive --chown=funduser:funduser ~/.ssh /home/funduser/ 2>/dev/null || true

# ── 1.4 System dependencies ───────────────────────────────────────────────────
section "1.4 System dependencies"
apt-get install -y python3 python3-pip python3-venv git curl build-essential jq
if ! command -v uv &>/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | bash
    export PATH="$HOME/.local/bin:$PATH"
fi
echo "uv version: $(uv --version)"

# ── 1.5 PostgreSQL ────────────────────────────────────────────────────────────
section "1.5 PostgreSQL"
apt-get install -y postgresql postgresql-contrib
systemctl enable --now postgresql

sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='hedgefund'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE DATABASE hedgefund;"

sudo -u postgres psql -c "CREATE USER funduser WITH ENCRYPTED PASSWORD '$DB_PASSWORD';" 2>/dev/null || \
    sudo -u postgres psql -c "ALTER USER funduser WITH ENCRYPTED PASSWORD '$DB_PASSWORD';"

sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE hedgefund TO funduser;"
# PostgreSQL 15+ requires explicit schema-level grants (database grant alone is not enough)
sudo -u postgres psql -d hedgefund -c "GRANT ALL ON SCHEMA public TO funduser;"
sudo -u postgres psql -d hedgefund -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO funduser;"
sudo -u postgres psql -d hedgefund -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO funduser;"
echo "PostgreSQL: hedgefund DB ready"

# ── 1.6 Redis ─────────────────────────────────────────────────────────────────
section "1.6 Redis"
apt-get install -y redis-server
# Set password (idempotent: replace any existing requirepass line)
sed -i "s/^requirepass .*/requirepass $REDIS_PASSWORD/" /etc/redis/redis.conf
grep -q "^requirepass" /etc/redis/redis.conf || \
    echo "requirepass $REDIS_PASSWORD" >> /etc/redis/redis.conf
systemctl enable redis-server
systemctl restart redis-server
redis-cli -a "$REDIS_PASSWORD" ping | grep -q PONG && echo "Redis: OK" || warn "Redis ping failed"

# ── 1.7 OpenClaw ──────────────────────────────────────────────────────────────
section "1.7 OpenClaw"
if ! command -v openclaw &>/dev/null; then
    curl -fsSL https://openclaw.ai/install.sh | bash
    export PATH="$HOME/.local/bin:$PATH"
fi

# Run non-interactive onboarding (sets API key + Telegram channel)
openclaw onboard \
    --model claude-sonnet-4-6 \
    --anthropic-key "$ANTHROPIC_KEY" \
    --channel telegram \
    --bot-token "$TELEGRAM_TOKEN" \
    --non-interactive 2>/dev/null || warn "openclaw onboard: manual config may be needed"

openclaw gateway install

# systemctl --user requires a user session bus — unavailable when running as root.
# loginctl enable-linger creates a persistent session for funduser so --user services work.
loginctl enable-linger funduser
sleep 3
FUNDUSER_UID=$(id -u funduser)
XDG_RUNTIME_DIR=/run/user/$FUNDUSER_UID \
    su -l funduser -c "systemctl --user enable --now openclaw-gateway.service" 2>/dev/null \
    || warn "openclaw gateway: run 'systemctl --user enable --now openclaw-gateway.service' after logging in as funduser"

XDG_RUNTIME_DIR=/run/user/$FUNDUSER_UID \
    su -l funduser -c "openclaw status" 2>/dev/null \
    || warn "OpenClaw gateway not yet responding — check openclaw.json"

# ── 1.8 tradingview-mcp ───────────────────────────────────────────────────────
section "1.8 tradingview-mcp"
uv tool install tradingview-mcp-server

SKILL_DIR="$HOME/.openclaw/workspace/skills/tradingview-mcp"
TOOLS_DIR="$HOME/.openclaw/tools"
REPO_TOOLS="$(dirname "$0")/tools"
mkdir -p "$SKILL_DIR" "$TOOLS_DIR"

# Copy SKILL.md from local repo (deploy/agents/SKILL.md)
cp "$(dirname "$0")/agents/SKILL.md" "$SKILL_DIR/SKILL.md" 2>/dev/null || \
    warn "SKILL.md not found in deploy/agents/ — skipping"

# Also copy sector_profile.json so technical command can load it on VPS
cp "$(dirname "$0")/../config/sector_profile.json" "$HOME/hedge_fund/config/sector_profile.json" 2>/dev/null || true

# Generate ~/.openclaw/openclaw.json from template (injects Telegram secrets via jq)
OPENCLAW_JSON="$HOME/.openclaw/openclaw.json"
TEMPLATE="$SCRIPT_DIR/agents/openclaw.json.template"
if [[ -f "$TEMPLATE" ]]; then
    jq --arg token "$TELEGRAM_TOKEN" \
       --argjson uid "$TELEGRAM_USER_ID" \
       '.channels.telegram.botToken = $token | .channels.telegram.allowFrom = [$uid | tostring]' \
       "$TEMPLATE" > "$OPENCLAW_JSON"
    chmod 600 "$OPENCLAW_JSON"
    echo "openclaw.json: generated from template with Telegram secrets injected"
else
    warn "openclaw.json.template not found at $TEMPLATE — skipping"
fi

# ── 1.9 Folder structure + GitHub ────────────────────────────────────────────
section "1.9 Folder structure"
mkdir -p /home/funduser/hedge_fund/{logs,backups,config}

cat > /home/funduser/hedge_fund/.env <<EOF
DB_HOST=localhost
DB_NAME=hedgefund
DB_USER=funduser
DB_PASSWORD=$DB_PASSWORD
EOF
chmod 600 /home/funduser/hedge_fund/.env
chown -R funduser:funduser /home/funduser/hedge_fund

git config --global user.email "$GH_EMAIL"
git config --global user.name "$GH_NAME"

cat > /home/funduser/hedge_fund/.gitignore <<'EOF'
.env
*.key
sessions/
logs/
backups/
EOF

# ── 2.1 PostgreSQL schema ─────────────────────────────────────────────────────
section "2.1 PostgreSQL schema"
SCHEMA="$(dirname "$0")/schema.sql"
if [[ -f "$SCHEMA" ]]; then
    PGPASSWORD="$DB_PASSWORD" psql -h localhost -U funduser -d hedgefund -f "$SCHEMA"
    echo "Schema applied."
else
    warn "schema.sql not found at $SCHEMA — run manually: psql -h localhost -U funduser -d hedgefund -f deploy/schema.sql"
fi

# ── 2.2 deploy/tools → ~/.openclaw/tools ─────────────────────────────────────
section "2.2 agent tools install"
pip3 install psycopg2-binary python-dotenv yfinance pandas pyarrow --break-system-packages -q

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

# ── 2.4 Cron: backup + gateway watchdog ───────────────────────────────────────
section "2.4 Cron jobs"
cat > /home/funduser/hedge_fund/backup.sh <<'EOF'
#!/bin/bash
DIR=~/hedge_fund/backups
mkdir -p "$DIR"
DATE=$(date +%Y%m%d_%H%M)
pg_dump -h localhost -U funduser hedgefund > "$DIR/hf_$DATE.sql"
find "$DIR" -name "*.sql" -mtime +7 -delete
echo "Backup: hf_$DATE.sql"
EOF
chmod +x /home/funduser/hedge_fund/backup.sh

# Install cron jobs — idempotent: remove all OpenClaw entries then re-add
section "2.4 Cron jobs (idempotent)"
LOG_DIR="/home/funduser/hedge_fund/logs"
mkdir -p "$LOG_DIR"

(
  crontab -l 2>/dev/null | grep -v "openclaw\|heartbeat\|backup\.sh\|openclaw-gateway"
  cat <<CRON
# --- OpenClaw / HedgeFund Cron Jobs (managed by setup_vps.sh) ---
0  6  * * *           /home/funduser/hedge_fund/backup.sh >> $LOG_DIR/backup.log 2>&1
*/10 * * * *          systemctl --user is-active openclaw-gateway.service || systemctl --user restart openclaw-gateway.service
15 16 * * 1-5         python3 ~/.openclaw/tools/heartbeat_momentum.py >> $LOG_DIR/momentum.log 2>&1
0  9  * * 1           python3 ~/.openclaw/tools/heartbeat_reviewer.py  >> $LOG_DIR/reviewer.log 2>&1
30 9  * * 1           python3 ~/.openclaw/tools/heartbeat_risk.py      >> $LOG_DIR/risk.log 2>&1
0  9  1-7 1,4,7,10 6  python3 ~/.openclaw/tools/heartbeat_auditor.py  >> $LOG_DIR/auditor.log 2>&1
30 9  * * 1-5         python3 ~/.openclaw/tools/heartbeat_prefetch.py  >> $LOG_DIR/prefetch.log 2>&1
0  8  * * 1           python3 ~/.openclaw/tools/heartbeat_weekly_reflection.py >> $LOG_DIR/weekly_reflection.log 2>&1
CRON
) | crontab -
echo "Cron: backup, gateway watchdog, and 6 agent heartbeats installed ✓"

# ── 3.0  Phase 3: Deploy agent workspaces ─────────────────────────────────────
section "3.0 Deploy 7 agent workspaces"

AGENTS_SRC="$(dirname "$0")/agents"

if [[ ! -d "$AGENTS_SRC" ]]; then
    warn "deploy/agents/ not found — skipping Phase 3 agent deploy"
else
    OPENCLAW_DIR="$HOME/.openclaw"

    # Create workspace folders and copy skills to each sub-agent
    for name in scouter screener reviewer risk sizer momentum auditor; do
        mkdir -p "$OPENCLAW_DIR/workspace-$name/skills"
        cp -r "$OPENCLAW_DIR/workspace/skills/." "$OPENCLAW_DIR/workspace-$name/skills/" 2>/dev/null || true
    done

    # Create reports folder for screener HTML output
    mkdir -p /home/funduser/hedge_fund/reports

    # Copy SOUL.md, HEARTBEAT.md, AGENTS.md, and any references/ for each workspace
    for ws in workspace workspace-scouter workspace-screener workspace-reviewer workspace-risk \
               workspace-sizer workspace-momentum workspace-auditor; do
        SRC="$AGENTS_SRC/$ws"
        DST="$OPENCLAW_DIR/$ws"
        mkdir -p "$DST"
        [[ -f "$SRC/SOUL.md"      ]] && cp "$SRC/SOUL.md"      "$DST/SOUL.md"
        [[ -f "$SRC/HEARTBEAT.md" ]] && cp "$SRC/HEARTBEAT.md" "$DST/HEARTBEAT.md"
        [[ -f "$SRC/AGENTS.md"    ]] && cp "$SRC/AGENTS.md"    "$DST/AGENTS.md"
        # Copy references/ subfolder if present (e.g. screener scoring rubric + output spec)
        if [[ -d "$SRC/references" ]]; then
            mkdir -p "$DST/references"
            cp -r "$SRC/references/." "$DST/references/"
            echo "  references/ copied for $ws"
        fi
    done

    # Merge agents list from template into the generated openclaw.json
    # (channels/tokens were already injected in Phase 1.8 — preserve them)
    TEMPLATE_JSON="$AGENTS_SRC/openclaw.json.template"
    OPENCLAW_JSON="$OPENCLAW_DIR/openclaw.json"
    if [[ -f "$TEMPLATE_JSON" && -f "$OPENCLAW_JSON" ]]; then
        python3 - <<PYEOF
import json
with open("$OPENCLAW_JSON") as f:
    cfg = json.load(f)
with open("$TEMPLATE_JSON") as f:
    tmpl = json.load(f)
# Merge agents list only — channels/tokens already injected by jq in Phase 1.8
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

    # Install shared agent references (error-handling, audit-log-schema, catalyst-deadline-rule)
    if [[ -d "$AGENTS_SRC/references" ]]; then
        mkdir -p "$OPENCLAW_DIR/agents/references"
        cp -r "$AGENTS_SRC/references/." "$OPENCLAW_DIR/agents/references/"
        echo "  shared references/ installed → $OPENCLAW_DIR/agents/references/"
    fi

    echo "Phase 3 complete: 7 workspaces deployed"
    echo "SOUL.md files deployed:"
    ls "$OPENCLAW_DIR"/workspace*/SOUL.md 2>/dev/null | sed 's|.*/.openclaw/||'
fi

# ── Done ──────────────────────────────────────────────────────────────────────
section "DONE — Phases 1, 2 & 3 complete"
echo ""
echo "Restart OpenClaw gateway to load all SOUL.md files:"
echo "  systemctl --user restart openclaw-gateway.service"
echo "  openclaw status"
echo "  openclaw heartbeat list"
echo ""
echo "Verify heartbeats registered:"
echo "  momentum  — 16:15 Mon-Fri ET"
echo "  reviewer  — 09:00 Mon ET"
echo "  risk      — 09:30 Mon ET"
echo "  auditor   — first Monday of Jan/Apr/Jul/Oct at 09:00 ET"
echo ""
echo "Test the full pipeline:"
echo "  python3 ~/.openclaw/tools/trading.py technical NASDAQ:NVDA 1D"
echo "  Send 'Screen NVDA for me' to your Telegram bot"
