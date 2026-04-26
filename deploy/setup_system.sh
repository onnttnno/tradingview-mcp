#!/usr/bin/env bash
# Phase 1 — System setup (MUST run as root)
# Installs: apt packages, PostgreSQL, Redis, creates funduser
#
# Usage:
#   sudo bash deploy/setup_system.sh
#
# After this completes:
#   su - funduser
#   bash ~/tradingview-mcp/deploy/setup_app.sh

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
section() { echo; echo -e "${GREEN}=== $1 ===${NC}"; }
warn()    { echo -e "${RED}WARN: $1${NC}"; }
info()    { echo -e "${YELLOW}INFO: $1${NC}"; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ── Guard: must be root ────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    echo "ERROR: Run as root: sudo bash deploy/setup_system.sh"
    exit 1
fi

# ── Load .env ─────────────────────────────────────────────────────────────────
ENV_FILE=""
for candidate in "$REPO_DIR/.env" "/home/funduser/hedge_fund/.env" ".env"; do
    if [[ -f "$candidate" ]]; then
        ENV_FILE="$(realpath "$candidate")"
        break
    fi
done

if [[ -z "$ENV_FILE" ]]; then
    echo "ERROR: .env not found."
    echo "  Create $REPO_DIR/.env from .env.example and fill in all values, then re-run."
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
    echo "  Edit .env and re-run."
    exit 1
fi
info "All required env vars validated ✓"

# ── 1.2 System update ─────────────────────────────────────────────────────────
section "1.2 System update + timezone"
apt-get update -y && apt-get upgrade -y
timedatectl set-timezone America/New_York

# ── 1.3 Create funduser ───────────────────────────────────────────────────────
section "1.3 Create funduser"
if ! id funduser &>/dev/null; then
    adduser --disabled-password --gecos "" funduser
fi
usermod -aG sudo funduser
rsync --archive --chown=funduser:funduser ~/.ssh /home/funduser/ 2>/dev/null || true

# ── 1.4 System packages ───────────────────────────────────────────────────────
section "1.4 System dependencies"
apt-get install -y python3 python3-pip python3-venv git curl build-essential jq rsync

# Install uv to /usr/local/bin so funduser can use it without PATH changes
if ! command -v uv &>/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | INSTALL_DIR=/usr/local/bin sh
fi
echo "uv: $(uv --version)"

# ── 1.5 PostgreSQL ────────────────────────────────────────────────────────────
section "1.5 PostgreSQL"
apt-get install -y postgresql postgresql-contrib
systemctl enable --now postgresql

sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='hedgefund'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE DATABASE hedgefund;"

sudo -u postgres psql -c "CREATE USER funduser WITH ENCRYPTED PASSWORD '$DB_PASSWORD';" 2>/dev/null || \
    sudo -u postgres psql -c "ALTER USER funduser WITH ENCRYPTED PASSWORD '$DB_PASSWORD';"

sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE hedgefund TO funduser;"
# PostgreSQL 15+ requires explicit schema-level grants
sudo -u postgres psql -d hedgefund -c "GRANT ALL ON SCHEMA public TO funduser;"
sudo -u postgres psql -d hedgefund -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO funduser;"
sudo -u postgres psql -d hedgefund -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO funduser;"
echo "PostgreSQL: hedgefund DB + funduser ready"

# ── 1.6 Redis ─────────────────────────────────────────────────────────────────
section "1.6 Redis"
apt-get install -y redis-server
sed -i "s/^requirepass .*/requirepass $REDIS_PASSWORD/" /etc/redis/redis.conf
grep -q "^requirepass" /etc/redis/redis.conf || \
    echo "requirepass $REDIS_PASSWORD" >> /etc/redis/redis.conf
systemctl enable redis-server
systemctl restart redis-server
redis-cli -a "$REDIS_PASSWORD" ping | grep -q PONG && echo "Redis: OK" || warn "Redis ping failed"

# ── Copy repo to funduser's home ──────────────────────────────────────────────
section "Copy repo to funduser"
FUNDUSER_REPO="/home/funduser/tradingview-mcp"
if [[ "$REPO_DIR" != "$FUNDUSER_REPO" ]]; then
    cp -r "$REPO_DIR" /home/funduser/tradingview-mcp
fi
chown -R funduser:funduser /home/funduser/tradingview-mcp

# Copy full .env to funduser's hedge_fund dir so setup_app.sh can read it
mkdir -p /home/funduser/hedge_fund
cp "$ENV_FILE" /home/funduser/hedge_fund/.env
chmod 600 /home/funduser/hedge_fund/.env
chown -R funduser:funduser /home/funduser/hedge_fund

# Enable linger so funduser can run systemd --user services persistently
loginctl enable-linger funduser
echo "funduser linger enabled ✓"

# ── Done ──────────────────────────────────────────────────────────────────────
section "DONE — system setup complete"
echo ""
echo "Next: run app setup as funduser:"
echo ""
echo "  su - funduser"
echo "  bash ~/tradingview-mcp/deploy/setup_app.sh"
echo ""
