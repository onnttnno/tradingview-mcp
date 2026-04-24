-- Hedge Fund PostgreSQL Schema
-- Run as: psql -h localhost -U funduser -d hedgefund -f schema.sql
-- All tables use IF NOT EXISTS — safe to re-run.

CREATE TABLE IF NOT EXISTS watchlist (
    id                    SERIAL PRIMARY KEY,
    ticker                VARCHAR(10) NOT NULL,
    added_date            DATE NOT NULL DEFAULT CURRENT_DATE,
    status                VARCHAR(20) NOT NULL DEFAULT 'screening',
    -- Agent 1 — Three-Pillar v2025 scores (200 pts total)
    pillar1               NUMERIC(5,2),   -- Pillar 1 Core total (100 pts)
    pillar2               NUMERIC(5,2),   -- Pillar 2 Moat & Valuation total (100 pts)
    pillar3               NUMERIC(5,2),   -- reserved / legacy
    total_score           NUMERIC(5,2),   -- pillar1 + pillar2

    -- Pillar 1 sub-scores
    sub_1a_mos            NUMERIC(4,1),   -- Op. Sales MOS /10
    sub_1b_oiv            NUMERIC(4,1),   -- OIV Discipline /10
    sub_1c_financial      NUMERIC(4,1),   -- Financial Reality /10
    sub_2a_breakthrough   NUMERIC(4,1),   -- Son lens: Breakthrough /10
    sub_2b_bottleneck     NUMERIC(4,1),   -- Son lens: Bottleneck /10
    sub_2c_platform       NUMERIC(4,1),   -- Son lens: Platform /5
    sub_2d_optionality    NUMERIC(4,1),   -- Son lens: Optionality /5
    sub_3a_growth         NUMERIC(4,1),   -- Lynch: Growth engine /10
    sub_3b_unit_econ      NUMERIC(4,1),   -- Lynch: Unit economics /10
    sub_3c_milestones     NUMERIC(4,1),   -- Lynch: Milestones /20

    -- Pillar 2 moat walls (/10 each)
    moat_brand            NUMERIC(4,1),
    moat_cost             NUMERIC(4,1),
    moat_network          NUMERIC(4,1),
    moat_switching        NUMERIC(4,1),
    moat_regulation       NUMERIC(4,1),
    moat_capex            NUMERIC(4,1),
    moat_culture          NUMERIC(4,1),

    -- Valuation MOS
    valuation_mos_pct     NUMERIC(6,2),   -- MOS% = (IV - price) / IV × 100
    base_iv               NUMERIC(12,4),  -- base case IV/share
    worst_iv              NUMERIC(12,4),
    best_iv               NUMERIC(12,4),
    instinct_iv           NUMERIC(12,4),
    position_size         VARCHAR(10),    -- full / half / starter

    -- Signal & gates
    signal                VARCHAR(10),    -- green / yellow / orange / red
    survival_gate         VARCHAR(10),    -- PASS / FAIL
    failure_condition     TEXT,

    -- Report
    report_path           TEXT,           -- ~/hedge_fund/reports/TICKER_three_pillar_YYYYMMDD.html

    notes                 TEXT,
    -- Agent 0 (Scouter) fields
    source                VARCHAR(50) DEFAULT 'manual',
    bottleneck_name       TEXT,
    megatrend             TEXT,
    scout_sector          TEXT,
    breakthrough_verdict  VARCHAR(20),
    macro_tailwind        VARCHAR(20),
    scout_note            TEXT,
    chain_count           INTEGER DEFAULT 1,
    multi_chain_conviction VARCHAR(20) DEFAULT 'STANDARD',
    updated_at            TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_status CHECK (
        status IN ('screening','watchlist','active','removed')),
    CONSTRAINT valid_breakthrough CHECK (
        breakthrough_verdict IS NULL OR
        breakthrough_verdict IN ('NET POSITIVE','MONITOR','NET NEGATIVE')),
    CONSTRAINT valid_macro CHECK (
        macro_tailwind IS NULL OR
        macro_tailwind IN ('STRONG','NEUTRAL','HEADWIND'))
);

-- For existing databases: add Agent 0 columns if upgrading from v1 schema
-- (safe to run — IF NOT EXISTS added in PG 9.6+)
DO $$ BEGIN
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS source VARCHAR(50) DEFAULT 'manual';
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS bottleneck_name TEXT;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS megatrend TEXT;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS scout_sector TEXT;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS breakthrough_verdict VARCHAR(20);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS macro_tailwind VARCHAR(20);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS scout_note TEXT;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS chain_count INTEGER DEFAULT 1;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS multi_chain_conviction VARCHAR(20) DEFAULT 'STANDARD';
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;

-- For existing databases: add Three-Pillar v2025 columns if upgrading from earlier schema
DO $$ BEGIN
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_1a_mos         NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_1b_oiv         NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_1c_financial    NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_2a_breakthrough NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_2b_bottleneck   NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_2c_platform     NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_2d_optionality  NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_3a_growth       NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_3b_unit_econ    NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS sub_3c_milestones   NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_brand          NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_cost           NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_network        NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_switching      NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_regulation     NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_capex          NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS moat_culture        NUMERIC(4,1);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS valuation_mos_pct   NUMERIC(6,2);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS base_iv             NUMERIC(12,4);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS worst_iv            NUMERIC(12,4);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS best_iv             NUMERIC(12,4);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS instinct_iv         NUMERIC(12,4);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS position_size       VARCHAR(10);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS signal              VARCHAR(10);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS survival_gate       VARCHAR(10);
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS failure_condition   TEXT;
    ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS report_path        TEXT;
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS signals (
    id                   SERIAL PRIMARY KEY,
    signal_date          DATE NOT NULL DEFAULT CURRENT_DATE,
    ticker               VARCHAR(10) NOT NULL,
    signal               VARCHAR(10) NOT NULL,
    strength             VARCHAR(10),             -- strong / moderate / weak
    close_price          NUMERIC(12,4),
    stop_loss            NUMERIC(12,4),
    stop_loss_source     VARCHAR(20),             -- native / atr_fallback
    strategy             VARCHAR(50),             -- best_strategy from sector_profile
    strategy_indicators  JSONB,                   -- only the indicators the strategy used
    pattern              VARCHAR(50),             -- candle_pattern (supplementary)
    reasoning            TEXT,
    regime               VARCHAR(20),             -- uptrend / downtrend / sideways
    bull_target          NUMERIC(12,4),           -- Agent 3 bull scenario target
    bear_target          NUMERIC(12,4),           -- Agent 3 bear scenario target
    stop_loss_distance_pct NUMERIC(8,4),          -- (close − stop_loss) / close × 100
    created_at           TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_signal    CHECK (signal    IN ('buy','hold','sell')),
    CONSTRAINT valid_strength  CHECK (strength  IS NULL OR strength IN ('strong','moderate','weak'))
);

-- Idempotent migration for existing signals table
DO $$ BEGIN
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS strength            VARCHAR(10);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS stop_loss           NUMERIC(12,4);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS stop_loss_source    VARCHAR(20);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS strategy              VARCHAR(50);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS strategy_indicators   JSONB;
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS regime                VARCHAR(20);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS bull_target           NUMERIC(12,4);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS bear_target           NUMERIC(12,4);
    ALTER TABLE signals ADD COLUMN IF NOT EXISTS stop_loss_distance_pct NUMERIC(8,4);
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS positions (
    id           SERIAL PRIMARY KEY,
    ticker       VARCHAR(10) NOT NULL,
    entry_date   DATE NOT NULL DEFAULT CURRENT_DATE,
    shares       NUMERIC(12,4) NOT NULL,
    entry_price  NUMERIC(12,4) NOT NULL,
    scenario     VARCHAR(10) NOT NULL,
    stop_loss    NUMERIC(12,4),
    target_bull  NUMERIC(12,4),
    target_base  NUMERIC(12,4),
    target_bear  NUMERIC(12,4),
    status       VARCHAR(20) DEFAULT 'open',
    exit_date    DATE,
    exit_price   NUMERIC(12,4),
    pnl          NUMERIC(12,4),
    created_at   TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_scenario    CHECK (scenario IN ('bear','base','bull')),
    CONSTRAINT valid_pos_status  CHECK (status IN ('open','closed'))
);

-- Agent 2 (Reviewer) — per-stock indicator model configuration
-- Synced to config/sector_profile.json so trading.py technical can use it
CREATE TABLE IF NOT EXISTS sector_profile (
    id                    SERIAL PRIMARY KEY,
    ticker                VARCHAR(10)  NOT NULL UNIQUE,
    exchange              VARCHAR(10)  NOT NULL DEFAULT 'NASDAQ',
    sector                VARCHAR(50),
    cap_tier              VARCHAR(10),             -- mega / large / mid / small / micro
    vol_tier              VARCHAR(10),             -- low / medium / high / extreme
    adx_trend_threshold   INTEGER DEFAULT 25,
    rsi_bull_threshold    INTEGER DEFAULT 50,
    rvi_ob_threshold      INTEGER DEFAULT 70,   -- overbought ceiling for rsi_bounce
    atr_mult              NUMERIC(4,2) DEFAULT 1.5,
    uptrend_entry         VARCHAR(30),
    downtrend_entry       VARCHAR(30),
    sideways_entry        VARCHAR(30),
    best_strategy         VARCHAR(50),             -- winning strategy name from compare
    best_win_rate         NUMERIC(6,4),
    best_sharpe           NUMERIC(6,4),
    best_profit_factor    NUMERIC(6,4),
    best_max_drawdown     NUMERIC(8,4),
    model_gate            VARCHAR(10)  DEFAULT 'PENDING', -- PASS / FAIL / PENDING
    model_note            TEXT,
    created_by_agent      INTEGER DEFAULT 2,
    created_at            TIMESTAMP DEFAULT NOW(),
    updated_at            TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_cap_tier  CHECK (cap_tier  IS NULL OR cap_tier  IN ('mega','large','mid','small','micro')),
    CONSTRAINT valid_vol_tier  CHECK (vol_tier  IS NULL OR vol_tier  IN ('low','medium','high','extreme')),
    CONSTRAINT valid_model_gate CHECK (model_gate IN ('PASS','FAIL','PENDING'))
);

-- Idempotent migration for any existing sector_profile table
DO $$ BEGIN
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS best_strategy   VARCHAR(50);
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS best_win_rate   NUMERIC(6,4);
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS best_sharpe     NUMERIC(6,4);
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS best_profit_factor NUMERIC(6,4);
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS best_max_drawdown  NUMERIC(8,4);
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS model_gate      VARCHAR(10) DEFAULT 'PENDING';
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS model_note      TEXT;
    ALTER TABLE sector_profile ADD COLUMN IF NOT EXISTS rvi_ob_threshold INTEGER DEFAULT 70;
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS audit_log (
    id           SERIAL PRIMARY KEY,
    agent_id     INTEGER NOT NULL,
    agent_name   VARCHAR(50) NOT NULL,
    action       VARCHAR(100) NOT NULL,
    ticker       VARCHAR(10),
    details      JSONB,
    status       VARCHAR(20) DEFAULT 'success',
    run_at       TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_log_status CHECK (status IN ('success','error','warning'))
);

CREATE TABLE IF NOT EXISTS scenarios (
    id                   SERIAL PRIMARY KEY,
    ticker               VARCHAR(10) NOT NULL,
    scenario_date        DATE NOT NULL DEFAULT CURRENT_DATE,
    scenario_type        VARCHAR(10) NOT NULL,  -- bear / base / bull
    target               NUMERIC(12,4),
    probability          NUMERIC(5,4),
    stop_loss            NUMERIC(12,4),
    catalyst_type        VARCHAR(20),           -- milestone / moat_wall / financial / macro
    catalyst_objective   TEXT,
    milestone_ref        TEXT,
    wall_ref             INTEGER,
    deadline             VARCHAR(20),
    progress_signal      TEXT,
    failure_condition    TEXT,
    probability_shift    JSONB,
    catalyst_status      VARCHAR(20) DEFAULT 'active',  -- active / passed / failed
    catalyst_sync_status VARCHAR(20) DEFAULT 'SYNCED',
    updated_at           TIMESTAMP DEFAULT NOW(),
    created_at           TIMESTAMP DEFAULT NOW(),
    CONSTRAINT valid_scenario_type   CHECK (scenario_type IN ('bear','base','bull')),
    CONSTRAINT valid_catalyst_status CHECK (catalyst_status IN ('active','passed','failed'))
);

-- CRML milestone ladder — one row per milestone per ticker
-- ratio set by Agent 2 (fundamental analyst). iv_bear/base/bull set by Agent 3 (risk modeler).
-- Σ ratio across all milestones for a given ticker must equal 1.00.
CREATE TABLE IF NOT EXISTS milestones (
    id               SERIAL PRIMARY KEY,
    ticker           VARCHAR(10)  NOT NULL,
    milestone_num    INTEGER      NOT NULL,
    label            VARCHAR(200),
    description      TEXT,
    -- 3-factor ratio scoring (Agent 2 sets these; ratio is derived, not hand-set)
    impact           NUMERIC(3,1),   -- 1–5: how much IV moves when this milestone fires
    reach_probability NUMERIC(4,2),  -- 0.10–1.00: probability of hitting within deadline
    criticality      NUMERIC(3,1),   -- 1–3: 1=nice-to-have, 2=important, 3=thesis-critical
    raw_weight       NUMERIC(8,4),   -- impact × reach_probability × criticality (computed)
    ratio            NUMERIC(6,4),   -- raw_weight / Σ raw_weight across all milestones (computed)
    -- IV per case (Agent 3 sets these after scenario targets are known)
    iv_bear          NUMERIC(12,4),  -- intrinsic value/share if milestone reached (bear case)
    iv_base          NUMERIC(12,4),  -- intrinsic value/share if milestone reached (base case)
    iv_bull          NUMERIC(12,4),  -- intrinsic value/share if milestone reached (bull case)
    created_by_agent INTEGER,
    updated_at       TIMESTAMP DEFAULT NOW(),
    created_at       TIMESTAMP DEFAULT NOW(),
    CONSTRAINT unique_ticker_milestone UNIQUE (ticker, milestone_num),
    CONSTRAINT valid_impact       CHECK (impact IS NULL OR (impact BETWEEN 1 AND 5)),
    CONSTRAINT valid_reach_prob   CHECK (reach_probability IS NULL OR (reach_probability BETWEEN 0.05 AND 1.00)),
    CONSTRAINT valid_criticality  CHECK (criticality IS NULL OR (criticality BETWEEN 1 AND 3))
);

-- Idempotent migration for existing databases
DO $$ BEGIN
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS label             VARCHAR(200);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS description       TEXT;
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS impact            NUMERIC(3,1);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS reach_probability NUMERIC(4,2);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS criticality       NUMERIC(3,1);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS raw_weight        NUMERIC(8,4);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS ratio             NUMERIC(6,4);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS iv_bear           NUMERIC(12,4);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS iv_base           NUMERIC(12,4);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS iv_bull           NUMERIC(12,4);
    ALTER TABLE milestones ADD COLUMN IF NOT EXISTS created_by_agent  INTEGER;
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;

-- Agent 4 (Sizer) — macro multiplier tables stored in DB so agents can tune without code changes
CREATE TABLE IF NOT EXISTS macro_params (
    id          SERIAL PRIMARY KEY,
    param_type  VARCHAR(20)    NOT NULL,   -- vix_mult / trend_mult / sector_mult / event_mult
    regime_key  VARCHAR(30)    NOT NULL,   -- e.g. low_fear, normal, bullish, leading, yen_carry
    multiplier  NUMERIC(6,4)   NOT NULL,
    description TEXT,
    updated_at  TIMESTAMP DEFAULT NOW(),
    CONSTRAINT unique_macro_param UNIQUE (param_type, regime_key)
);

INSERT INTO macro_params (param_type, regime_key, multiplier, description) VALUES
    ('vix_mult',    'low_fear',      1.0000, 'VIX < 15'),
    ('vix_mult',    'normal',        0.8500, 'VIX 15-25'),
    ('vix_mult',    'elevated_fear', 0.6500, 'VIX 25-35'),
    ('vix_mult',    'panic',         0.4000, 'VIX > 35'),
    ('trend_mult',  'bullish',       1.0000, 'Market trending up'),
    ('trend_mult',  'neutral',       0.8500, 'Market flat'),
    ('trend_mult',  'bearish',       0.7000, 'Market trending down'),
    ('sector_mult', 'leading',       1.0000, 'Sector outperforming'),
    ('sector_mult', 'neutral',       0.9000, 'Sector in line'),
    ('sector_mult', 'lagging',       0.7500, 'Sector underperforming'),
    ('event_mult',  'none',          1.0000, 'No special macro events'),
    ('event_mult',  'geopolitical',  0.8000, 'Geopolitical tension / regional conflict'),
    ('event_mult',  'major_war',     0.6500, 'Active major war'),
    ('event_mult',  'yen_carry',     0.6000, 'Yen carry trade unwinding'),
    ('event_mult',  'recession',     0.5000, 'Recession confirmed')
ON CONFLICT (param_type, regime_key) DO NOTHING;

-- ── SE-2: Persistent threshold learning across quarters ──────────────────────
CREATE TABLE IF NOT EXISTS strategy_thresholds (
    id              SERIAL PRIMARY KEY,
    ticker          VARCHAR(20),                  -- NULL = global default for this strategy
    strategy        VARCHAR(50) NOT NULL,
    param_name      VARCHAR(50) NOT NULL,
    param_value     NUMERIC(10,4) NOT NULL,
    source_quarter  VARCHAR(10),                  -- "Q1 2026" — which audit quarter wrote this
    updated_at      TIMESTAMP DEFAULT NOW(),
    CONSTRAINT unique_threshold UNIQUE (ticker, strategy, param_name)
);
CREATE INDEX IF NOT EXISTS idx_thresh_strategy ON strategy_thresholds(strategy, param_name);

CREATE INDEX IF NOT EXISTS idx_signals_ticker      ON signals(ticker, signal_date DESC);
CREATE INDEX IF NOT EXISTS idx_positions_ticker    ON positions(ticker);
CREATE INDEX IF NOT EXISTS idx_audit_agent         ON audit_log(agent_id, run_at DESC);
CREATE INDEX IF NOT EXISTS idx_watchlist_status    ON watchlist(status);
CREATE INDEX IF NOT EXISTS idx_sector_profile_gate ON sector_profile(model_gate);
CREATE INDEX IF NOT EXISTS idx_scenarios_ticker    ON scenarios(ticker, scenario_date DESC);
CREATE INDEX IF NOT EXISTS idx_scenarios_type      ON scenarios(ticker, scenario_type);
CREATE INDEX IF NOT EXISTS idx_milestones_ticker   ON milestones(ticker, milestone_num);
CREATE INDEX IF NOT EXISTS idx_macro_params_type   ON macro_params(param_type);

-- Verify
\dt
