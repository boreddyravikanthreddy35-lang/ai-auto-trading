-- =============================================================================
-- SignalForge Enterprise Autonomous Crypto Trading Schema (PostgreSQL / Supabase)
-- Idempotent migration: creates missing tables, indexes, and Row Level Security
-- policies WITHOUT dropping or modifying any existing user trading data.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Exchange Connections (non-secret metadata)
CREATE TABLE IF NOT EXISTS public.exchange_connections (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  exchange_id TEXT NOT NULL,
  display_name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'spot',
  enabled BOOLEAN NOT NULL DEFAULT FALSE,
  status TEXT NOT NULL DEFAULT 'not_configured',
  permissions JSONB DEFAULT '{}'::jsonb,
  last_synced_at TIMESTAMPTZ,
  last_latency_ms NUMERIC(10, 2),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (user_id, exchange_id)
);

-- 2. Encrypted API Credentials (Fernet AEAD ciphertext only — NEVER plaintext)
CREATE TABLE IF NOT EXISTS public.encrypted_api_credentials (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  exchange_id TEXT NOT NULL,
  api_key_enc TEXT NOT NULL,
  api_secret_enc TEXT NOT NULL,
  passphrase_enc TEXT,
  withdrawals_disabled_confirmed BOOLEAN NOT NULL DEFAULT TRUE,
  ip_whitelist TEXT[] DEFAULT '{}',
  expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (user_id, exchange_id)
);

-- 3. Trading Configurations (per-user Paper/Live prefs)
CREATE TABLE IF NOT EXISTS public.trading_configurations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL UNIQUE,
  execution_mode TEXT NOT NULL DEFAULT 'PAPER' CHECK (execution_mode IN ('PAPER', 'LIVE')),
  selection_mode TEXT NOT NULL DEFAULT 'MANUAL' CHECK (selection_mode IN ('MANUAL', 'AUTO')),
  manual_coins TEXT[] DEFAULT '{}',
  scan_interval_seconds INT NOT NULL DEFAULT 60,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Trading Strategies
CREATE TABLE IF NOT EXISTS public.trading_strategies (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  name TEXT NOT NULL,
  strategy_type TEXT NOT NULL,
  params JSONB DEFAULT '{}'::jsonb,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Market Data Snapshots
CREATE TABLE IF NOT EXISTS public.market_data (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  symbol TEXT NOT NULL,
  exchange_feed TEXT NOT NULL,
  price NUMERIC(24, 10) NOT NULL,
  volume_24h NUMERIC(24, 4),
  change_24h_pct NUMERIC(10, 4),
  captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Technical Indicators
CREATE TABLE IF NOT EXISTS public.technical_indicators (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,
  payload JSONB NOT NULL,
  computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. AI Signals (6-tier outputs + explanation)
CREATE TABLE IF NOT EXISTS public.ai_signals (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT,
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,
  direction TEXT NOT NULL,
  confidence NUMERIC(6, 2),
  strategy_name TEXT,
  explanation TEXT,
  indicators JSONB DEFAULT '{}'::jsonb,
  expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Trade Rejections Audit History
CREATE TABLE IF NOT EXISTS public.trade_rejections (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  symbol TEXT NOT NULL,
  timeframe TEXT DEFAULT '1h',
  source TEXT,
  direction TEXT,
  current_price NUMERIC(24, 10),
  ai_confidence NUMERIC(6, 2),
  trade_quality_score INT,
  min_required_score INT DEFAULT 75,
  market_regime TEXT,
  selected_strategy TEXT,
  risk_assessment TEXT,
  primary_rejection_code TEXT,
  primary_rejection_reason TEXT,
  failed_conditions JSONB DEFAULT '[]'::jsonb,
  successful_conditions JSONB DEFAULT '[]'::jsonb,
  required_improvements JSONB DEFAULT '[]'::jsonb,
  rejection_severity TEXT,
  final_decision TEXT,
  statuses JSONB DEFAULT '{}'::jsonb,
  reevaluation_status TEXT DEFAULT 'PENDING',
  reevaluated_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Order Executions (immutable fill receipts)
CREATE TABLE IF NOT EXISTS public.order_executions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
  exchange_order_id TEXT,
  symbol TEXT NOT NULL,
  side TEXT NOT NULL,
  filled_qty NUMERIC(24, 10) NOT NULL,
  avg_price NUMERIC(24, 10) NOT NULL,
  fee NUMERIC(24, 10) DEFAULT 0,
  executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. Portfolio Snapshots (Paper vs Live isolated)
CREATE TABLE IF NOT EXISTS public.portfolio_snapshots (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('PAPER', 'LIVE')),
  total_balance_usdt NUMERIC(24, 6) DEFAULT 0,
  allocated_usdt NUMERIC(24, 6) DEFAULT 0,
  available_usdt NUMERIC(24, 6) DEFAULT 0,
  invested_usdt NUMERIC(24, 6) DEFAULT 0,
  realized_pnl_usdt NUMERIC(24, 6) DEFAULT 0,
  unrealized_pnl_usdt NUMERIC(24, 6) DEFAULT 0,
  captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 11. Risk Settings
CREATE TABLE IF NOT EXISTS public.risk_settings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL UNIQUE,
  max_allocation_usdt NUMERIC(24, 6),
  max_per_trade_usdt NUMERIC(24, 6),
  max_daily_loss_pct NUMERIC(6, 2) DEFAULT 5.0,
  max_exposure_pct NUMERIC(6, 2) DEFAULT 100.0,
  max_open_positions INT DEFAULT 5,
  max_slippage_pct NUMERIC(6, 2) DEFAULT 1.0,
  consecutive_loss_limit INT DEFAULT 5,
  emergency_stop_active BOOLEAN DEFAULT FALSE,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. Trading Logs & System Events
CREATE TABLE IF NOT EXISTS public.trading_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT NOT NULL,
  mode TEXT,
  level TEXT NOT NULL DEFAULT 'INFO',
  message TEXT NOT NULL,
  meta JSONB DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.system_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id TEXT,
  event_type TEXT NOT NULL,
  severity TEXT NOT NULL DEFAULT 'INFO',
  message TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for fast user-isolated queries
CREATE INDEX IF NOT EXISTS idx_trade_rejections_user_time ON public.trade_rejections (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_order_executions_user_mode ON public.order_executions (user_id, mode, executed_at DESC);
CREATE INDEX IF NOT EXISTS idx_portfolio_snapshots_user_mode ON public.portfolio_snapshots (user_id, mode, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_system_events_user_time ON public.system_events (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_market_data_symbol_time ON public.market_data (symbol, captured_at DESC);

-- Enable Row Level Security (user-level isolation)
DO $$
DECLARE
  tbl TEXT;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'exchange_connections', 'encrypted_api_credentials', 'trading_configurations',
    'trading_strategies', 'ai_signals', 'trade_rejections', 'order_executions',
    'portfolio_snapshots', 'risk_settings', 'trading_logs', 'system_events'
  ]
  LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
    EXECUTE format('DROP POLICY IF EXISTS %I_owner_policy ON public.%I;', tbl, tbl);
    EXECUTE format(
      'CREATE POLICY %I_owner_policy ON public.%I USING (user_id = auth.uid()::text) WITH CHECK (user_id = auth.uid()::text);',
      tbl, tbl
    );
  END LOOP;
END $$;
