-- Migration 005: Strategy Backtesting & Presets Extended Config Schema
-- Additive & idempotent: preserves all existing backtest_runs & strategy_presets rows.

CREATE TABLE IF NOT EXISTS public.strategy_preset_configs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    config JSONB NOT NULL DEFAULT '{}'::JSONB,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_preset_cfg_user ON public.strategy_preset_configs (user_id);

CREATE TABLE IF NOT EXISTS public.backtest_runs (
    id           TEXT PRIMARY KEY,
    user_id      TEXT,
    symbol       TEXT,
    interval     TEXT,
    candle_limit INTEGER,
    strategy     TEXT,
    initial_cash FLOAT8,
    fee_rate     FLOAT8,
    kline_source TEXT,
    result       JSONB,
    created_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_backtest_runs_user ON public.backtest_runs (user_id, created_at DESC);

ALTER TABLE public.strategy_preset_configs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS preset_cfg_self_select ON public.strategy_preset_configs;
CREATE POLICY preset_cfg_self_select ON public.strategy_preset_configs
    FOR SELECT USING (auth.uid()::text = user_id);
