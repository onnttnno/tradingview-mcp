#!/usr/bin/env bash
# VPS Setup — thin wrapper calling both phases.
#
# Run as root:
#   sudo bash deploy/setup_vps.sh
#
# This calls:
#   Phase 1 (root):    deploy/setup_system.sh  — apt, PostgreSQL, Redis, funduser
#   Phase 2 (funduser): deploy/setup_app.sh    — OpenClaw, schema, cron, workspaces
#
# To run phases separately:
#   sudo bash deploy/setup_system.sh
#   su - funduser
#   bash ~/tradingview-mcp/deploy/setup_app.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ $EUID -ne 0 ]]; then
    echo "ERROR: Run as root: sudo bash deploy/setup_vps.sh"
    exit 1
fi

echo ""
echo "======================================================"
echo " Phase 1: System setup (root)"
echo "======================================================"
bash "$SCRIPT_DIR/setup_system.sh"

echo ""
echo "======================================================"
echo " Phase 2: App setup (funduser)"
echo "======================================================"
FUNDUSER_REPO="/home/funduser/tradingview-mcp"
su - funduser -c "bash $FUNDUSER_REPO/deploy/setup_app.sh"
