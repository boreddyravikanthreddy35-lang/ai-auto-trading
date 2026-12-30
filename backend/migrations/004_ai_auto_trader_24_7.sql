-- Migration 004: 24/7 AI Auto Trading Engine & Worker Heartbeat Schema
-- Additive & idempotent: preserves all existing tables, users, wallets, and trading history.
-- Apply in Supabase Dashboard -> SQL Editor -> New Query before running standalone cloud worker.

CREATE TABLE IF NOT EXISTS public.ai_trader_configs (
    user_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'STOPPED',
    execution_mode TEXT NOT NULL DEFAULT 'PAPER',
    exchange_venue TEXT NOT NULL DEFAULT 'binance_testnet',
    selection_mode TEXT NOT NULL DEFAULT 'MANUAL',
    manual_coins JSONB NOT NULL DEFAULT '[]'::JSONB,
    ai_selected_coins JSONB NOT NULL DEFAULT '[]'::JSONB,
    ai_scanner_snapshot JSONB NOT NULL DEFAULT '[]'::JSONB,
    use_trade_intelligence BOOLEAN NOT NULL DEFAULT TRUE,
    use_llm_signals BOOLEAN NOT NULL DEFAULT FALSE,
    display_currency TEXT NOT NULL DEFAULT 'INR',
    scan_interval_seconds INTEGER NOT NULL DEFAULT 60,
    stop_loss_pct DOUBLE PRECISION NOT NULL DEFAULT 2.5,
    take_profit_pct DOUBLE PRECISION NOT NULL DEFAULT 5.0,
    trailing_stop_pct DOUBLE PRECISION NOT NULL DEFAULT 1.5,
    max_drawdown_pct DOUBLE PRECISION NOT NULL DEFAULT 15.0,
    min_entry_score INTEGER NOT NULL DEFAULT 65,
    max_position_pct DOUBLE PRECISION NOT NULL DEFAULT 40.0,
    max_open_positions INTEGER NOT NULL DEFAULT 4,
    pause_exit_monitoring BOOLEAN NOT NULL DEFAULT TRUE,
    stop_exit_monitoring BOOLEAN NOT NULL DEFAULT FALSE,
    last_cycle_at TEXT,
    last_cycle_summary JSONB,
    last_validation JSONB,
    created_at TEXT,
    updated_at TEXT
);

ALTER TABLE public.ai_trader_configs
    ADD COLUMN IF NOT EXISTS last_validation JSONB;

CREATE TABLE IF NOT EXISTS public.ai_trader_vaults (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    allocated_capital_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    invested_capital_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    available_balance_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    profit_vault_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    realized_pnl_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_fees_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    funding_fees_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    peak_equity_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_allocated_deposits_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_withdrawn_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_profit_withdrawn_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    paper_cash_reserved_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    created_at TEXT,
    updated_at TEXT,
    UNIQUE (user_id, mode)
);
CREATE INDEX IF NOT EXISTS idx_ai_vaults_user_mode ON public.ai_trader_vaults (user_id, mode);

CREATE TABLE IF NOT EXISTS public.ai_trader_positions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    exchange_venue TEXT,
    symbol TEXT NOT NULL,
    quantity DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    average_entry_price DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    highest_price DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_invested_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    buy_fee_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    stop_loss DOUBLE PRECISION,
    take_profit DOUBLE PRECISION,
    entry_score INTEGER,
    entry_regime TEXT,
    entry_reason TEXT,
    entry_order_id TEXT,
    exchange_order_id TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN',
    opened_at TEXT,
    closed_at TEXT,
    exit_price DOUBLE PRECISION,
    exit_reason TEXT,
    realized_pnl_usdt DOUBLE PRECISION,
    updated_at TEXT,
    UNIQUE (user_id, mode, symbol)
);
CREATE INDEX IF NOT EXISTS idx_ai_pos_user_mode_status ON public.ai_trader_positions (user_id, mode, status);

CREATE TABLE IF NOT EXISTS public.ai_trader_orders (
    id TEXT PRIMARY KEY,
    client_order_id TEXT,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    requested_quote_usdt DOUBLE PRECISION,
    executed_qty DOUBLE PRECISION,
    executed_price DOUBLE PRECISION,
    fee_usdt DOUBLE PRECISION,
    status TEXT NOT NULL,
    exchange_order_id TEXT,
    error TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_orders_user_created ON public.ai_trader_orders (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.ai_trader_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    type TEXT NOT NULL,
    symbol TEXT,
    quantity DOUBLE PRECISION,
    price DOUBLE PRECISION,
    amount_usdt DOUBLE PRECISION,
    amount_inr DOUBLE PRECISION,
    fee_usdt DOUBLE PRECISION,
    fee_inr DOUBLE PRECISION,
    realized_pnl_usdt DOUBLE PRECISION,
    realized_pnl_inr DOUBLE PRECISION,
    cost_basis_usdt DOUBLE PRECISION,
    principal_returned_usdt DOUBLE PRECISION,
    principal_returned_inr DOUBLE PRECISION,
    profit_to_vault_usdt DOUBLE PRECISION,
    profit_to_vault_inr DOUBLE PRECISION,
    order_id TEXT,
    exchange_order_id TEXT,
    trade_intelligence_score INTEGER,
    reason TEXT,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_tx_user_mode_created ON public.ai_trader_transactions (user_id, mode, created_at DESC);

CREATE TABLE IF NOT EXISTS public.ai_worker_heartbeats (
    id TEXT PRIMARY KEY,
    worker_id TEXT NOT NULL,
    worker_mode TEXT NOT NULL,
    host TEXT,
    pid INTEGER,
    interval_seconds INTEGER NOT NULL DEFAULT 60,
    cycles_completed INTEGER NOT NULL DEFAULT 0,
    active_traders_count INTEGER NOT NULL DEFAULT 0,
    paused_monitored_count INTEGER NOT NULL DEFAULT 0,
    active_bots_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    last_heartbeat_at TEXT NOT NULL,
    last_error TEXT,
    updated_at TEXT
);

-- Row Level Security: protect per-user AI trading state while backend service_role operates freely 24/7
ALTER TABLE public.ai_trader_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_trader_vaults ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_trader_positions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_trader_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_trader_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_worker_heartbeats ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ai_configs_self_select ON public.ai_trader_configs;
CREATE POLICY ai_configs_self_select ON public.ai_trader_configs
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS ai_vaults_self_select ON public.ai_trader_vaults;
CREATE POLICY ai_vaults_self_select ON public.ai_trader_vaults
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS ai_positions_self_select ON public.ai_trader_positions;
CREATE POLICY ai_positions_self_select ON public.ai_trader_positions
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS ai_orders_self_select ON public.ai_trader_orders;
CREATE POLICY ai_orders_self_select ON public.ai_trader_orders
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS ai_tx_self_select ON public.ai_trader_transactions;
CREATE POLICY ai_tx_self_select ON public.ai_trader_transactions
    FOR SELECT USING (auth.uid()::text = user_id);
