-- Migration 006: Watchlists & Trading Dashboard additive indexes and metadata notes.
-- Run safely in Supabase SQL editor; idempotent and preserves all existing data.

-- Preserve trade origin & opening timestamp on manual/bot positions and trades (if tables exist)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'positions') THEN
        ALTER TABLE positions ADD COLUMN IF NOT EXISTS trade_origin TEXT;
        ALTER TABLE positions ADD COLUMN IF NOT EXISTS opened_at TIMESTAMPTZ;
        CREATE INDEX IF NOT EXISTS idx_positions_user_env ON positions (user_id, environment);
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'trades') THEN
        ALTER TABLE trades ADD COLUMN IF NOT EXISTS trade_origin TEXT;
        CREATE INDEX IF NOT EXISTS idx_trades_user_created ON trades (user_id, created_at DESC);
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'spot_orders') THEN
        ALTER TABLE spot_orders ADD COLUMN IF NOT EXISTS trade_origin TEXT;
        CREATE INDEX IF NOT EXISTS idx_spot_orders_user_mode ON spot_orders (user_id, mode, created_at DESC);
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'watchlists') THEN
        CREATE INDEX IF NOT EXISTS idx_watchlists_user ON watchlists (user_id);
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'alerts') THEN
        CREATE INDEX IF NOT EXISTS idx_alerts_user_symbol ON alerts (user_id, symbol);
    END IF;
END $$;
