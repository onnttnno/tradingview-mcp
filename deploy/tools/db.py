#!/usr/bin/env python3
"""
PostgreSQL helper for OpenClaw hedge fund agents.
Called via: python3 ~/.openclaw/tools/db.py <function> <json_args>

Install: cp deploy/db.py ~/.openclaw/tools/db.py && chmod +x ~/.openclaw/tools/db.py
"""
import logging
import logging.handlers
import os
import pathlib
import sys
import json
import threading
import time
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
import psycopg2.pool
from dotenv import load_dotenv

# ── Logging ────────────────────────────────────────────────────────────────────
_log_dir = pathlib.Path.home() / ".openclaw" / "logs"
_log_dir.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] db: %(message)s",
    handlers=[
        logging.handlers.RotatingFileHandler(
            _log_dir / "db.log", maxBytes=5_000_000, backupCount=3),
        logging.StreamHandler(),
    ],
)
_log = logging.getLogger("db")

# ── .env loading — path configurable via ENV_FILE env var ─────────────────────
_env_path = os.getenv(
    "ENV_FILE",
    str(pathlib.Path.home() / "hedge_fund" / ".env"),
)
load_dotenv(_env_path)

# Path to sector_profile.json — shared with trading.py technical command
_SECTOR_PROFILE_PATH = pathlib.Path.home() / ".openclaw" / "tools" / "config" / "sector_profile.json"

# ── Singleton connection pool (ThreadedConnectionPool — safe for concurrent agents) ──
_pool: psycopg2.pool.ThreadedConnectionPool | None = None
_pool_lock = threading.Lock()


def _get_pool() -> psycopg2.pool.ThreadedConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = psycopg2.pool.ThreadedConnectionPool(
                    minconn=2,
                    maxconn=10,
                    host=os.getenv("DB_HOST", "localhost"),
                    dbname=os.getenv("DB_NAME", "hedgefund"),
                    user=os.getenv("DB_USER", "funduser"),
                    password=os.getenv("DB_PASSWORD"),
                )
                _log.info("DB connection pool created (min=2, max=10)")
    return _pool


@contextmanager
def _conn():
    """Get a connection from the pool; commit on success, rollback on error, return on exit."""
    pool = _get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def _with_retry(fn, retries: int = 3, base_delay: float = 1.0):
    """Run fn() with exponential-backoff retry on OperationalError (transient network drops)."""
    for attempt in range(retries):
        try:
            return fn()
        except psycopg2.OperationalError as exc:
            if attempt == retries - 1:
                _log.error("DB call failed after %d attempts: %s", retries, exc)
                raise
            delay = base_delay * (2 ** attempt)
            _log.warning("DB transient error (attempt %d/%d), retrying in %.1fs: %s",
                         attempt + 1, retries, delay, exc)
            time.sleep(delay)


# ── Audit log schema validation ───────────────────────────────────────────────
_VALID_STATUSES = {"success", "warning", "error"}
_VALID_AGENTS   = {
    "scouter", "screener", "reviewer", "risk",
    "sizer", "momentum", "auditor", "orchestrator",
}


def log_action(agent_id: int, agent_name: str, action: str,
               ticker: str = None, details: dict = None, status: str = "success"):
    # Schema validation — agents see a clear error instead of a silent bad row
    if not isinstance(agent_id, int) or agent_id < 0:
        raise ValueError(f"log_action: agent_id must be a non-negative int, got {agent_id!r}")
    if agent_name not in _VALID_AGENTS:
        raise ValueError(f"log_action: agent_name must be one of {sorted(_VALID_AGENTS)}, got {agent_name!r}")
    if not action or not isinstance(action, str):
        raise ValueError("log_action: action must be a non-empty string")
    if status not in _VALID_STATUSES:
        raise ValueError(f"log_action: status must be one of {_VALID_STATUSES}, got {status!r}")

    def _run():
        with _conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO audit_log (agent_id, agent_name, action, ticker, details, status)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (agent_id, agent_name, action, ticker,
                 psycopg2.extras.Json(details) if details else None, status),
            )
    _with_retry(_run)
    _log.info("audit_log: agent=%s action=%s status=%s ticker=%s", agent_name, action, status, ticker)
    return {"ok": True}


def get_watchlist(status: str = "watchlist") -> list:
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute(
                "SELECT * FROM watchlist WHERE status = %s ORDER BY total_score DESC",
                (status,),
            )
            return [dict(r) for r in cur.fetchall()]
    return _with_retry(_run)


def upsert_signal(ticker: str, signal: str, close_price: float,
                  strength: str = None,
                  stop_loss: float = None, stop_loss_source: str = None,
                  stop_loss_distance_pct: float = None,
                  strategy: str = None, strategy_indicators: dict = None,
                  pattern: str = None, reasoning: str = "",
                  regime: str = None,
                  bull_target: float = None, bear_target: float = None):
    """Write EOD signal. strategy_indicators holds only the fields the best_strategy used."""
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """INSERT INTO signals
                 (ticker, signal, strength, close_price,
                  stop_loss, stop_loss_source, stop_loss_distance_pct,
                  strategy, strategy_indicators,
                  pattern, reasoning, regime, bull_target, bear_target)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (ticker, signal, strength, close_price,
             stop_loss, stop_loss_source, stop_loss_distance_pct, strategy,
             psycopg2.extras.Json(strategy_indicators) if strategy_indicators else None,
             pattern, reasoning, regime, bull_target, bear_target),
        )
    return {"ok": True, "ticker": ticker, "signal": signal, "strategy": strategy}


def add_to_watchlist(ticker: str, pillar1: float, pillar2: float, pillar3: float = 0,
                     notes: str = "",
                     sub_1a_mos: float = None, sub_1b_oiv: float = None,
                     sub_1c_financial: float = None,
                     sub_2a_breakthrough: float = None, sub_2b_bottleneck: float = None,
                     sub_2c_platform: float = None, sub_2d_optionality: float = None,
                     sub_3a_growth: float = None, sub_3b_unit_econ: float = None,
                     sub_3c_milestones: float = None,
                     moat_brand: float = None, moat_cost: float = None,
                     moat_network: float = None, moat_switching: float = None,
                     moat_regulation: float = None, moat_capex: float = None,
                     moat_culture: float = None,
                     valuation_mos_pct: float = None,
                     base_iv: float = None, worst_iv: float = None,
                     best_iv: float = None, instinct_iv: float = None,
                     position_size: str = None,
                     signal: str = None, survival_gate: str = None,
                     failure_condition: str = None, report_path: str = None):
    """Add or promote ticker to watchlist status, persisting all Three-Pillar scores.
    Updates existing 'screening' row from Agent 0; inserts fresh if none exists."""
    total = round(pillar1 + pillar2, 2)
    f = {
        "ticker": ticker.upper(), "pillar1": pillar1, "pillar2": pillar2,
        "pillar3": pillar3, "total_score": total, "notes": notes,
        "sub_1a_mos": sub_1a_mos, "sub_1b_oiv": sub_1b_oiv,
        "sub_1c_financial": sub_1c_financial,
        "sub_2a_breakthrough": sub_2a_breakthrough, "sub_2b_bottleneck": sub_2b_bottleneck,
        "sub_2c_platform": sub_2c_platform, "sub_2d_optionality": sub_2d_optionality,
        "sub_3a_growth": sub_3a_growth, "sub_3b_unit_econ": sub_3b_unit_econ,
        "sub_3c_milestones": sub_3c_milestones,
        "moat_brand": moat_brand, "moat_cost": moat_cost,
        "moat_network": moat_network, "moat_switching": moat_switching,
        "moat_regulation": moat_regulation, "moat_capex": moat_capex,
        "moat_culture": moat_culture,
        "valuation_mos_pct": valuation_mos_pct,
        "base_iv": base_iv, "worst_iv": worst_iv,
        "best_iv": best_iv, "instinct_iv": instinct_iv,
        "position_size": position_size, "signal": signal,
        "survival_gate": survival_gate, "failure_condition": failure_condition,
        "report_path": report_path,
    }
    with _conn() as c, c.cursor() as cur:
        cur.execute("""
            UPDATE watchlist SET
                status='watchlist', pillar1=%(pillar1)s, pillar2=%(pillar2)s,
                pillar3=%(pillar3)s, total_score=%(total_score)s, notes=%(notes)s,
                sub_1a_mos=%(sub_1a_mos)s, sub_1b_oiv=%(sub_1b_oiv)s,
                sub_1c_financial=%(sub_1c_financial)s,
                sub_2a_breakthrough=%(sub_2a_breakthrough)s, sub_2b_bottleneck=%(sub_2b_bottleneck)s,
                sub_2c_platform=%(sub_2c_platform)s, sub_2d_optionality=%(sub_2d_optionality)s,
                sub_3a_growth=%(sub_3a_growth)s, sub_3b_unit_econ=%(sub_3b_unit_econ)s,
                sub_3c_milestones=%(sub_3c_milestones)s,
                moat_brand=%(moat_brand)s, moat_cost=%(moat_cost)s,
                moat_network=%(moat_network)s, moat_switching=%(moat_switching)s,
                moat_regulation=%(moat_regulation)s, moat_capex=%(moat_capex)s,
                moat_culture=%(moat_culture)s,
                valuation_mos_pct=%(valuation_mos_pct)s,
                base_iv=%(base_iv)s, worst_iv=%(worst_iv)s,
                best_iv=%(best_iv)s, instinct_iv=%(instinct_iv)s,
                position_size=%(position_size)s, signal=%(signal)s,
                survival_gate=%(survival_gate)s, failure_condition=%(failure_condition)s,
                report_path=%(report_path)s, updated_at=NOW()
            WHERE ticker=%(ticker)s AND status='screening'
        """, f)
        if cur.rowcount == 0:
            cur.execute("""
                INSERT INTO watchlist (
                    ticker, status, pillar1, pillar2, pillar3, total_score, notes,
                    sub_1a_mos, sub_1b_oiv, sub_1c_financial,
                    sub_2a_breakthrough, sub_2b_bottleneck, sub_2c_platform, sub_2d_optionality,
                    sub_3a_growth, sub_3b_unit_econ, sub_3c_milestones,
                    moat_brand, moat_cost, moat_network, moat_switching,
                    moat_regulation, moat_capex, moat_culture,
                    valuation_mos_pct, base_iv, worst_iv, best_iv, instinct_iv,
                    position_size, signal, survival_gate, failure_condition, report_path)
                VALUES (
                    %(ticker)s, 'watchlist', %(pillar1)s, %(pillar2)s, %(pillar3)s,
                    %(total_score)s, %(notes)s,
                    %(sub_1a_mos)s, %(sub_1b_oiv)s, %(sub_1c_financial)s,
                    %(sub_2a_breakthrough)s, %(sub_2b_bottleneck)s,
                    %(sub_2c_platform)s, %(sub_2d_optionality)s,
                    %(sub_3a_growth)s, %(sub_3b_unit_econ)s, %(sub_3c_milestones)s,
                    %(moat_brand)s, %(moat_cost)s, %(moat_network)s, %(moat_switching)s,
                    %(moat_regulation)s, %(moat_capex)s, %(moat_culture)s,
                    %(valuation_mos_pct)s, %(base_iv)s, %(worst_iv)s,
                    %(best_iv)s, %(instinct_iv)s,
                    %(position_size)s, %(signal)s, %(survival_gate)s,
                    %(failure_condition)s, %(report_path)s)
            """, f)
    return {"ok": True, "ticker": ticker.upper(), "total_score": total}


def scout_pass(ticker: str, chains: list, macro_tailwind: str, scout_note: str,
               chain_count: int = 1, multi_chain_conviction: str = "STANDARD") -> dict:
    """Agent 0 PASS — write to watchlist with bottleneck/megatrend context."""
    chain = chains[0] if chains else {}
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """INSERT INTO watchlist
                 (ticker, status, source, bottleneck_name, megatrend, scout_sector,
                  breakthrough_verdict, macro_tailwind, scout_note,
                  chain_count, multi_chain_conviction)
               VALUES (%s, 'screening', 'agent_0_scouter', %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING""",
            (ticker,
             chain.get("bottleneck_name"),
             chain.get("megatrend"),
             chain.get("sector"),
             chain.get("breakthrough_verdict"),
             macro_tailwind,
             scout_note,
             chain_count,
             multi_chain_conviction),
        )
    return {"ok": True, "ticker": ticker, "action": "scout_pass",
            "chain_count": chain_count, "conviction": multi_chain_conviction}


def scout_reject(ticker: str, reason: str = "USER_REJECTED") -> dict:
    """Agent 0 REJECT — write to audit_log."""
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """INSERT INTO audit_log (agent_id, agent_name, action, ticker, details, status)
               VALUES (0, 'scouter', 'REJECTED', %s, %s, 'success')""",
            (ticker, psycopg2.extras.Json({"reason": reason})),
        )
    return {"ok": True, "ticker": ticker, "action": "scout_reject"}


def get_recent_signals(days: int = 7) -> list:
    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute(
            """SELECT * FROM signals
               WHERE signal_date >= CURRENT_DATE - %s
               ORDER BY signal_date DESC, ticker""",
            (days,),
        )
        return [dict(r) for r in cur.fetchall()]


def get_open_positions() -> list:
    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("SELECT * FROM positions WHERE status = 'open' ORDER BY entry_date DESC")
        return [dict(r) for r in cur.fetchall()]


def upsert_scenario(ticker: str, scenario_type: str,
                    target: float = None, probability: float = None,
                    stop_loss: float = None,
                    catalyst_type: str = None, catalyst_objective: str = None,
                    milestone_ref: str = None, wall_ref: int = None,
                    deadline: str = None, progress_signal: str = None,
                    failure_condition: str = None, probability_shift: dict = None,
                    catalyst_status: str = "active",
                    catalyst_sync_status: str = "SYNCED") -> dict:
    """Write or update one bear/base/bull scenario row for a ticker (Agent 3)."""
    with _conn() as c, c.cursor() as cur:
        cur.execute("""
            INSERT INTO scenarios
                (ticker, scenario_type, target, probability, stop_loss,
                 catalyst_type, catalyst_objective, milestone_ref, wall_ref,
                 deadline, progress_signal, failure_condition, probability_shift,
                 catalyst_status, catalyst_sync_status)
            VALUES
                (%(ticker)s, %(scenario_type)s, %(target)s, %(probability)s, %(stop_loss)s,
                 %(catalyst_type)s, %(catalyst_objective)s, %(milestone_ref)s, %(wall_ref)s,
                 %(deadline)s, %(progress_signal)s, %(failure_condition)s,
                 %(probability_shift)s, %(catalyst_status)s, %(catalyst_sync_status)s)
            ON CONFLICT DO NOTHING
        """, {
            "ticker": ticker.upper(), "scenario_type": scenario_type,
            "target": target, "probability": probability, "stop_loss": stop_loss,
            "catalyst_type": catalyst_type, "catalyst_objective": catalyst_objective,
            "milestone_ref": milestone_ref, "wall_ref": wall_ref,
            "deadline": deadline, "progress_signal": progress_signal,
            "failure_condition": failure_condition,
            "probability_shift": psycopg2.extras.Json(probability_shift) if probability_shift else None,
            "catalyst_status": catalyst_status,
            "catalyst_sync_status": catalyst_sync_status,
        })
        if cur.rowcount == 0:
            cur.execute("""
                UPDATE scenarios SET
                    target=%(target)s, probability=%(probability)s, stop_loss=%(stop_loss)s,
                    catalyst_type=%(catalyst_type)s, catalyst_objective=%(catalyst_objective)s,
                    milestone_ref=%(milestone_ref)s, wall_ref=%(wall_ref)s,
                    deadline=%(deadline)s, progress_signal=%(progress_signal)s,
                    failure_condition=%(failure_condition)s,
                    probability_shift=%(probability_shift)s,
                    catalyst_status=%(catalyst_status)s,
                    catalyst_sync_status=%(catalyst_sync_status)s,
                    updated_at=NOW()
                WHERE ticker=%(ticker)s AND scenario_type=%(scenario_type)s
                  AND scenario_date = CURRENT_DATE
            """, {
                "ticker": ticker.upper(), "scenario_type": scenario_type,
                "target": target, "probability": probability, "stop_loss": stop_loss,
                "catalyst_type": catalyst_type, "catalyst_objective": catalyst_objective,
                "milestone_ref": milestone_ref, "wall_ref": wall_ref,
                "deadline": deadline, "progress_signal": progress_signal,
                "failure_condition": failure_condition,
                "probability_shift": psycopg2.extras.Json(probability_shift) if probability_shift else None,
                "catalyst_status": catalyst_status,
                "catalyst_sync_status": catalyst_sync_status,
            })
    return {"ok": True, "ticker": ticker.upper(), "scenario_type": scenario_type}


def get_scenarios(ticker: str) -> list:
    """Return the most recent bear/base/bull scenario rows for a ticker (Agent 5, Agent 6)."""
    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT DISTINCT ON (scenario_type) *
            FROM scenarios
            WHERE ticker = %s
            ORDER BY scenario_type, scenario_date DESC, id DESC
        """, (ticker.upper(),))
        return [dict(r) for r in cur.fetchall()]


def _sync_sector_profile_to_json() -> None:
    """Dump all sector_profile rows to the JSON file that trading.py technical reads."""
    _SECTOR_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)

    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("SELECT * FROM sector_profile ORDER BY ticker")
        rows = [dict(r) for r in cur.fetchall()]

    # Load existing JSON (may have hand-coded entries) and merge
    existing: dict = {}
    if _SECTOR_PROFILE_PATH.exists():
        try:
            existing = json.loads(_SECTOR_PROFILE_PATH.read_text())
        except Exception:
            existing = {}

    symbols = existing.get("symbols", {})
    for row in rows:
        ticker = row["ticker"]
        symbols[ticker] = {
            "sector":               row.get("sector"),
            "cap_tier":             row.get("cap_tier"),
            "vol_tier":             row.get("vol_tier"),
            "adx_trend_threshold":  row.get("adx_trend_threshold", 25),
            "rsi_bull_threshold":   row.get("rsi_bull_threshold", 50),
            "rvi_ob_threshold":     row.get("rvi_ob_threshold", 70),
            "atr_mult":             float(row["atr_mult"]) if row.get("atr_mult") else 1.5,
            "uptrend_entry":        row.get("uptrend_entry"),
            "downtrend_entry":      row.get("downtrend_entry"),
            "sideways_entry":       row.get("sideways_entry"),
        }

    existing["symbols"] = symbols
    _SECTOR_PROFILE_PATH.write_text(json.dumps(existing, indent=2))


def upsert_sector_profile(ticker: str, exchange: str = "NASDAQ",
                          sector: str = None, cap_tier: str = None,
                          vol_tier: str = None, adx_trend_threshold: int = 25,
                          rsi_bull_threshold: int = 50, rvi_ob_threshold: int = 70,
                          atr_mult: float = 1.5,
                          uptrend_entry: str = None, downtrend_entry: str = None,
                          sideways_entry: str = None, best_strategy: str = None,
                          best_win_rate: float = None, best_sharpe: float = None,
                          best_profit_factor: float = None, best_max_drawdown: float = None,
                          model_gate: str = "PENDING", model_note: str = None) -> dict:
    """Create or update the indicator model profile for a ticker.
    After writing to DB, syncs the JSON file so trading.py technical picks it up."""
    with _conn() as c, c.cursor() as cur:
        cur.execute("""
            INSERT INTO sector_profile
                (ticker, exchange, sector, cap_tier, vol_tier,
                 adx_trend_threshold, rsi_bull_threshold, rvi_ob_threshold, atr_mult,
                 uptrend_entry, downtrend_entry, sideways_entry,
                 best_strategy, best_win_rate, best_sharpe, best_profit_factor,
                 best_max_drawdown, model_gate, model_note)
            VALUES
                (%(ticker)s, %(exchange)s, %(sector)s, %(cap_tier)s, %(vol_tier)s,
                 %(adx_trend_threshold)s, %(rsi_bull_threshold)s, %(rvi_ob_threshold)s, %(atr_mult)s,
                 %(uptrend_entry)s, %(downtrend_entry)s, %(sideways_entry)s,
                 %(best_strategy)s, %(best_win_rate)s, %(best_sharpe)s, %(best_profit_factor)s,
                 %(best_max_drawdown)s, %(model_gate)s, %(model_note)s)
            ON CONFLICT (ticker) DO UPDATE SET
                exchange              = EXCLUDED.exchange,
                sector                = COALESCE(EXCLUDED.sector,              sector_profile.sector),
                cap_tier              = COALESCE(EXCLUDED.cap_tier,            sector_profile.cap_tier),
                vol_tier              = COALESCE(EXCLUDED.vol_tier,            sector_profile.vol_tier),
                adx_trend_threshold   = EXCLUDED.adx_trend_threshold,
                rsi_bull_threshold    = EXCLUDED.rsi_bull_threshold,
                rvi_ob_threshold      = EXCLUDED.rvi_ob_threshold,
                atr_mult              = EXCLUDED.atr_mult,
                uptrend_entry         = COALESCE(EXCLUDED.uptrend_entry,   sector_profile.uptrend_entry),
                downtrend_entry       = COALESCE(EXCLUDED.downtrend_entry, sector_profile.downtrend_entry),
                sideways_entry        = COALESCE(EXCLUDED.sideways_entry,  sector_profile.sideways_entry),
                best_strategy         = COALESCE(EXCLUDED.best_strategy,   sector_profile.best_strategy),
                best_win_rate         = COALESCE(EXCLUDED.best_win_rate,   sector_profile.best_win_rate),
                best_sharpe           = COALESCE(EXCLUDED.best_sharpe,     sector_profile.best_sharpe),
                best_profit_factor    = COALESCE(EXCLUDED.best_profit_factor, sector_profile.best_profit_factor),
                best_max_drawdown     = COALESCE(EXCLUDED.best_max_drawdown,  sector_profile.best_max_drawdown),
                model_gate            = EXCLUDED.model_gate,
                model_note            = COALESCE(EXCLUDED.model_note, sector_profile.model_note),
                updated_at            = NOW()
        """, {
            "ticker": ticker.upper(), "exchange": exchange.upper(),
            "sector": sector, "cap_tier": cap_tier, "vol_tier": vol_tier,
            "adx_trend_threshold": adx_trend_threshold,
            "rsi_bull_threshold": rsi_bull_threshold, "rvi_ob_threshold": rvi_ob_threshold,
            "atr_mult": atr_mult,
            "uptrend_entry": uptrend_entry, "downtrend_entry": downtrend_entry,
            "sideways_entry": sideways_entry, "best_strategy": best_strategy,
            "best_win_rate": best_win_rate, "best_sharpe": best_sharpe,
            "best_profit_factor": best_profit_factor,
            "best_max_drawdown": best_max_drawdown,
            "model_gate": model_gate, "model_note": model_note,
        })

    _sync_sector_profile_to_json()
    return {"ok": True, "ticker": ticker.upper(), "model_gate": model_gate}


def upsert_milestone(ticker: str, milestone_num: int,
                     label: str = None, description: str = None,
                     impact: float = None, reach_probability: float = None,
                     criticality: float = None, raw_weight: float = None,
                     ratio: float = None,
                     iv_bear: float = None, iv_base: float = None, iv_bull: float = None,
                     created_by_agent: int = None) -> dict:
    """Create or update one CRML milestone row.
    Agent 2 writes label/description/impact/reach_probability/criticality/raw_weight/ratio.
    Agent 3 writes iv_bear/iv_base/iv_bull.
    COALESCE keeps existing values when caller passes None."""
    with _conn() as c, c.cursor() as cur:
        cur.execute("""
            INSERT INTO milestones
                (ticker, milestone_num, label, description,
                 impact, reach_probability, criticality, raw_weight, ratio,
                 iv_bear, iv_base, iv_bull, created_by_agent)
            VALUES
                (%(ticker)s, %(milestone_num)s, %(label)s, %(description)s,
                 %(impact)s, %(reach_probability)s, %(criticality)s, %(raw_weight)s, %(ratio)s,
                 %(iv_bear)s, %(iv_base)s, %(iv_bull)s, %(created_by_agent)s)
            ON CONFLICT (ticker, milestone_num) DO UPDATE SET
                label             = COALESCE(EXCLUDED.label,             milestones.label),
                description       = COALESCE(EXCLUDED.description,       milestones.description),
                impact            = COALESCE(EXCLUDED.impact,            milestones.impact),
                reach_probability = COALESCE(EXCLUDED.reach_probability, milestones.reach_probability),
                criticality       = COALESCE(EXCLUDED.criticality,       milestones.criticality),
                raw_weight        = COALESCE(EXCLUDED.raw_weight,        milestones.raw_weight),
                ratio             = COALESCE(EXCLUDED.ratio,             milestones.ratio),
                iv_bear           = COALESCE(EXCLUDED.iv_bear,           milestones.iv_bear),
                iv_base           = COALESCE(EXCLUDED.iv_base,           milestones.iv_base),
                iv_bull           = COALESCE(EXCLUDED.iv_bull,           milestones.iv_bull),
                created_by_agent  = COALESCE(EXCLUDED.created_by_agent,  milestones.created_by_agent),
                updated_at        = NOW()
        """, {
            "ticker": ticker.upper(), "milestone_num": milestone_num,
            "label": label, "description": description,
            "impact": impact, "reach_probability": reach_probability,
            "criticality": criticality, "raw_weight": raw_weight, "ratio": ratio,
            "iv_bear": iv_bear, "iv_base": iv_base, "iv_bull": iv_bull,
            "created_by_agent": created_by_agent,
        })
    return {"ok": True, "ticker": ticker.upper(), "milestone_num": milestone_num}


def get_milestones(ticker: str) -> list:
    """Return all CRML milestone rows for a ticker ordered by milestone_num (Agent 2, Agent 3, Agent 6)."""
    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT * FROM milestones
            WHERE ticker = %s
            ORDER BY milestone_num ASC
        """, (ticker.upper(),))
        return [dict(r) for r in cur.fetchall()]


def get_sector_profile(ticker: str) -> dict:
    """Return sector_profile row for a ticker, or empty dict if not found."""
    with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("SELECT * FROM sector_profile WHERE ticker = %s", (ticker.upper(),))
        row = cur.fetchone()
        return dict(row) if row else {}


def get_macro_params(param_type: str = None) -> list:
    """Return macro multiplier rows from macro_params table. Used by macro_multiplier.py."""
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            if param_type:
                cur.execute(
                    "SELECT param_type, regime_key, multiplier FROM macro_params"
                    " WHERE param_type = %s ORDER BY param_type, regime_key",
                    (param_type,),
                )
            else:
                cur.execute(
                    "SELECT param_type, regime_key, multiplier FROM macro_params"
                    " ORDER BY param_type, regime_key"
                )
            return [dict(r) for r in cur.fetchall()]
    return _with_retry(_run)


def get_all_sector_profiles() -> dict:
    """Return all sector_profile rows as {ticker: profile_dict} in ONE query.
    Use in heartbeat scripts to avoid N per-stock round trips."""
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute("SELECT * FROM sector_profile ORDER BY ticker")
            return {row["ticker"]: dict(row) for row in cur.fetchall()}
    return _with_retry(_run)


def get_all_scenarios() -> dict:
    """Return all latest bear/base/bull rows as {ticker: [rows]} in ONE query.
    Use in heartbeat scripts to avoid N per-stock round trips."""
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute("""
                SELECT DISTINCT ON (ticker, scenario_type) *
                FROM scenarios
                ORDER BY ticker, scenario_type, scenario_date DESC, id DESC
            """)
            result: dict = {}
            for row in cur.fetchall():
                result.setdefault(row["ticker"], []).append(dict(row))
            return result
    return _with_retry(_run)


# ── SE-2: Persistent threshold learning ────────────────────────────────────────

def upsert_strategy_threshold(ticker, strategy: str, param_name: str,
                               param_value: float, source_quarter: str = None):
    """Persist a learned threshold delta so it survives across quarters (SE-2)."""
    def _run():
        with _conn() as c, c.cursor() as cur:
            cur.execute("""
                INSERT INTO strategy_thresholds (ticker, strategy, param_name, param_value, source_quarter)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (ticker, strategy, param_name)
                DO UPDATE SET param_value=%s, source_quarter=%s, updated_at=NOW()
            """, (ticker, strategy, param_name, param_value, source_quarter,
                  param_value, source_quarter))
    _with_retry(_run)


def get_strategy_thresholds(ticker=None, strategy: str = None) -> dict:
    """Return {param_name: value} merged: global defaults overridden by ticker-specific rows."""
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute("""
                SELECT param_name, param_value FROM strategy_thresholds
                WHERE (ticker IS NULL OR ticker = %s)
                  AND (strategy IS NULL OR strategy = %s)
                ORDER BY ticker NULLS FIRST
            """, (ticker, strategy))
            result = {}
            for row in cur.fetchall():
                result[row["param_name"]] = float(row["param_value"])
            return result
    return _with_retry(_run) or {}


# ── SE-4: Reflexion — per-ticker recent accuracy ────────────────────────────────

def get_ticker_recent_accuracy(ticker: str, strategy: str, n: int = 10) -> dict:
    """Return agent's own recent directional accuracy for a ticker+strategy pair.

    Uses price_history table for post-signal outcome evaluation. Gracefully
    returns {recent_accuracy: None} if the table doesn't exist yet.
    """
    def _run():
        with _conn() as c, c.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            try:
                cur.execute("""
                    SELECT s.signal, s.close_price, s.signal_date,
                           (SELECT ph.price FROM price_history ph
                            WHERE ph.ticker = s.ticker
                              AND ph.date BETWEEN s.signal_date + INTERVAL '5 days'
                                              AND s.signal_date + INTERVAL '12 days'
                            ORDER BY ph.date LIMIT 1) AS later_price
                    FROM signals s
                    WHERE s.ticker = %s AND s.strategy = %s
                      AND s.signal IN ('buy','sell')
                    ORDER BY s.signal_date DESC
                    LIMIT %s
                """, (ticker, strategy, n))
            except psycopg2.errors.UndefinedTable:
                return {"ticker": ticker, "strategy": strategy, "recent_accuracy": None,
                        "signals_evaluated": 0, "signals_checked": 0}

            rows = cur.fetchall()
            correct = evaluated = 0
            for r in rows:
                if r["later_price"] and r["close_price"]:
                    moved_up   = float(r["later_price"]) > float(r["close_price"]) * 1.02
                    moved_down = float(r["later_price"]) < float(r["close_price"]) * 0.98
                    if (r["signal"] == "buy" and moved_up) or (r["signal"] == "sell" and moved_down):
                        correct += 1
                    if moved_up or moved_down:
                        evaluated += 1

            return {
                "ticker": ticker, "strategy": strategy,
                "recent_accuracy": round(correct / evaluated, 3) if evaluated else None,
                "signals_evaluated": evaluated,
                "signals_checked": len(rows),
            }
    return _with_retry(_run) or {"ticker": ticker, "strategy": strategy,
                                  "recent_accuracy": None, "signals_evaluated": 0, "signals_checked": 0}


# ── CLI entrypoint ─────────────────────────────────────────────────────────────

FUNCTIONS = {
    "log_action": log_action,
    "get_watchlist": get_watchlist,
    "upsert_signal": upsert_signal,
    "add_to_watchlist": add_to_watchlist,
    "scout_pass": scout_pass,
    "scout_reject": scout_reject,
    "get_recent_signals": get_recent_signals,
    "get_open_positions": get_open_positions,
    "upsert_scenario": upsert_scenario,
    "get_scenarios": get_scenarios,
    "upsert_sector_profile": upsert_sector_profile,
    "get_sector_profile": get_sector_profile,
    "upsert_milestone": upsert_milestone,
    "get_milestones": get_milestones,
    "get_macro_params": get_macro_params,
    "get_all_sector_profiles": get_all_sector_profiles,
    "get_all_scenarios": get_all_scenarios,
    "upsert_strategy_threshold": upsert_strategy_threshold,
    "get_strategy_thresholds": get_strategy_thresholds,
    "get_ticker_recent_accuracy": get_ticker_recent_accuracy,
}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: db.py <function> [json_args]")
        print("Functions:", ", ".join(FUNCTIONS.keys()))
        sys.exit(1)

    fn_name = sys.argv[1]
    kwargs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}

    if fn_name not in FUNCTIONS:
        print(json.dumps({"error": f"Unknown function: {fn_name}"}))
        sys.exit(1)

    try:
        result = FUNCTIONS[fn_name](**kwargs)
        print(json.dumps(result, indent=2, default=str))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)
