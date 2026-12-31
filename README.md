<div align="center">

# AI Signal Forge — AI Auto Trading Platform

**Institutional-Style Cryptocurrency Market Terminal, Multi-Model AI Signal Engine & Capital-Isolated Automated Trading Desk**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110.1-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19.0.0-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![TailwindCSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)](https://supabase.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

*AI Signal Forge unifies real-time international (USDT) and national (INR) crypto market streams, multi-agent AI trade validation, chronological strategy backtesting, double-entry financial ledger accounting, and autonomous background trading execution inside one full-stack workspace.*

</div>

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
  - [Core Trading & AI Intelligence](#core-trading--ai-intelligence)
  - [Analytics, Risk & Portfolio Management](#analytics-risk--portfolio-management)
  - [Wallet, KYC Compliance & Administration](#wallet-kyc-compliance--administration)
  - [Integration Status Legend](#integration-status-legend)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Project Folder Structure](#project-folder-structure)
- [Screenshots & UI Preview](#screenshots--ui-preview)
- [Installation & Setup](#installation--setup)
- [Environment Variables](#environment-variables)
- [Testing & Build](#testing--build)
- [Security & Risk Management](#security--risk-management)
- [Trading Disclaimer](#trading-disclaimer)
- [Future Roadmap](#future-roadmap)
- [Contribution Guidelines](#contribution-guidelines)
- [License](#license)
- [Developer & Contact](#developer--contact)

---

## Project Overview

**AI Signal Forge** (`SignalForge`) solves a common limitation of retail trading prototypes: weak separation between simulated balances and real capital, opaque black-box trade decisions, missing pre-trade risk enforcement, and fragile frontend-only execution loops.

The platform is architected with strict environment boundaries (**Paper Sandbox**, **Exchange Testnet**, and **KYC-Gated Live Execution**):
- **Capital-Isolated AI Execution:** The AI Auto Trader can only deploy explicitly allocated capital from a dedicated vault (`allocated_capital`), enforces user-defined Stop-Loss, Take-Profit, Trailing Stop, max position size, and max open positions (`1–15`), and never accesses unallocated wallet funds.
- **Transparent Decision Audit:** Every signal runs through a technical/quant scoring layer and a 5-Agent Decision Engine (`Trend`, `Liquidity`, `Volume`, `Sentiment`, `Risk`) plus a Trade Rejection Intelligence system that records exact rule failures and counterfactual scenarios instead of forcing low-quality entries.
- **Double-Entry Financial Accounting:** Wallet balances, AI capital allocations, separated profit vaults, fee records, and withdrawal reservations are backed by immutable ledger entries with reconciliation audits.
- **Independent 24/7 Execution:** Scheduled bot runs, alert monitoring, and AI Auto Trader cycles execute asynchronously via APScheduler either in-process (`server.py`) or as a standalone background worker (`worker.py`) that continues running after browser sessions close.

---

## Key Features

### Core Trading & AI Intelligence
- **AI-Powered Automated Trading (`/auto-ai-trader`)** `[Paper Active | Live Exchange Gated]`
  - Supports **Option A (Manual Selection)** and **Option B (AI Auto-Select)** across international USDT and India INR pairs.
  - Strict isolated capital budgeting, immediate SL/TP synchronization on open trades when rules are saved, optional AI bearish early-exit guard (disabled by default), and live `"Why no new BUY right now"` diagnostics.
- **Manual Spot Trading (`/spot-trading`)** `[Paper Active | Testnet & Live Exchange Gated]`
  - Supports `MARKET`, `LIMIT`, and `STOP_LIMIT` orders with dedicated order book depth, holdings breakdown, order cancellation, and strict separation between `PAPER`, `TESTNET`, and `LIVE` ledgers.
- **AI Trading Bots (`/bots`)** `[Implemented]`
  - Custom interval bots (`1m` to `1d`) powered by `gemini` / `claude` pipelines with run-now triggers, pause/resume controls, consecutive-failure circuit breakers, performance charts, and global/per-bot emergency stop.
- **Real-Time Market Analysis (`/live-market`, `/coin/:symbol`)** `[Live Public Exchange Feeds]`
  - Multi-exchange spot aggregation (Binance, Bybit, Kraken, KuCoin, CoinDCX INR + CoinGecko metadata) covering 1,000+ tracked pairs, WebSocket live ticker status monitoring, candlestick/line/area charts, and `SMA`, `EMA`, `RSI`, `MACD`, `Bollinger Bands`, `Volume`, and `VWAP` indicators.
- **Multi-Model AI Signals & Trade Intelligence (`/signals`, `/trade-intelligence`)** `[Quant ML Active | External LLMs Key-Dependent]`
  - Direct REST clients for Gemini (`2.5 Pro`, `2.5 Flash`, `3.1 Pro Preview`, `Gemma 4 31B`), Anthropic (`Claude Sonnet 4.5`), OpenAI (`GPT-4.1`), and DeepSeek (`Reasoner`), paired with a local NumPy walk-forward Quant ML Ensemble (`quant_ml`), continuous outcome calibration, and conversational AI Chat Analyst drawer.

### Analytics, Risk & Portfolio Management
- **Trading Dashboard (`/dashboard`)** `[Implemented]`
  - Overview cards (Total Market Cap, 24h Volume, BTC/ETH Dominance, Fear & Greed proxy, Market Cap Change), interactive chart terminal, gainers/losers sidebar, and searchable coin market table.
- **Trading Activity, Watchlists & Transaction History (`/trading-activity`, `/watchlists`)** `[Implemented]`
  - Custom multi-coin watchlists with live prices, separated Active Trades table, execution & order lifecycle history (`CREATED -> VALIDATED -> SUBMITTED -> OPEN -> FILLED / CANCELLED`), cumulative P&L charts, and CSV/PDF export.
- **Profit & Loss Tracking** `[Implemented]`
  - Realized, unrealized, daily (UTC), and gross/net P&L computed strictly from persisted trade/order records, with separated Profit Vault tracking.
- **Risk Management** `[Implemented]`
  - Per-user Risk Guardrails enforced server-side (`stop_loss_pct`, `take_profit_pct`, `trailing_stop_pct`, `min_entry_score`, `max_position_pct`, `max_open_positions`, daily/weekly max loss caps, maximum exposure checks, and global Emergency Kill Switch).
- **Strategy Backtesting (`/backtest`)** `[Virtual Historical Simulation]`
  - Chronological bar-by-bar simulator across 7 strategies (`SMA Crossover`, `EMA Crossover`, `RSI`, `MACD`, `Bollinger Bands`, `Breakout`, `AI Signal Ensemble`) modeling fees, slippage, intra-bar SL/TP, equity & drawdown curves, cancellation hooks, saved user presets, and CSV/PDF export.
- **Alerts & Notifications (`/alerts` + Topbar Bell Popover)** `[Implemented]`
  - Live WebSocket (`/api/notifications/ws`) notification feed covering BUY/SELL/HOLD/WAIT decisions, skipped trades, order fills/failures, SL/TP triggers, system alerts, price threshold rules, read filters, mark-all-read, and CSV export.

### Wallet, KYC Compliance & Administration
- **Wallet & Payment Gateways (`/wallet`)** `[Ledger Implemented | Gateways Credential-Gated]`
  - Double-entry wallet accounting (`available`, `locked`, `allocated`), AI Capital Allocation authorization ledger, withdrawal destination allowlists, payout beneficiary management (`UPI` / `BANK`), and Razorpay / Cashfree / Stripe order & webhook verification.
- **Trading Account & KYC Onboarding (`/trading-account`)** `[Provider Configuration Required for Live]`
  - Step-by-step onboarding (`Email`, `Mobile OTP`, `DigiLocker OAuth 2.0 + PKCE`, `PAN`, `Selfie & Liveness`, `Compliance Review`, `Exchange Connection`, `Trading Activation`) plus downloadable account statements. Fail-closed design locks real-money live trading until approved production KYC and exchange verification succeed.
- **Profile, Settings & Subscriptions (`/settings`, `/pricing`)** `[Implemented]`
  - Multi-section enterprise settings (Profile, Billing & Invoices, Encrypted Exchange APIs, Trading Mode, Risk Management, AI Config, Notification Preferences, TOTP 2FA & Active Sessions, Performance Reports) with `Free`, `Pro`, and `Elite` plan quota enforcement.
- **Admin Console (`/admin`)** `[Owner RBAC Restricted]`
  - Server-enforced Super Admin portal for user lifecycle management, KYC document inspection & compliance review, policy acceptance audit logs, global emergency bot pause, revenue/payment oversight, system health, and admin broadcast alerts.

### Integration Status Legend

| Subsystem | Current Environment State | Behavior Without External Keys |
|---|---|---|
| **Paper Sandbox & Backtesting** | Fully Operational (Live Market Feeds) | Uses live exchange OHLCV/ticker feeds with simulated order fills & isolated virtual balances |
| **Live Exchange Trading (Binance, Bybit, OKX, KuCoin, CoinDCX)** | Supported Adapter Architecture | Blocked until user completes KYC and connects encrypted exchange API keys |
| **Payment Gateways (Razorpay, Cashfree, Stripe)** | Razorpay Test Mode verified; Cashfree/Stripe ready | Unconfigured gateways report `configured: false` and reject checkout (`HTTP 503`) |
| **On-Chain Custody Deposits** | Architecture Implemented | Fail-closed (`HTTP 503 Provider Configuration Required`); simulated deposits disabled (`HTTP 410`) |
| **DigiLocker / PAN / Liveness / SMS OTP** | OAuth PKCE & Provider Adapters Built | Fail-closed until production provider credentials are configured; sandbox DigiLocker never unlocks live trading |
| **Cloud LLMs (Gemini, Claude, OpenAI, DeepSeek)** | Live REST Clients Ready | Falls back cleanly to deterministic `quant_ml` / quantitative scoring when LLM keys are absent or rate-limited |

---

## Technology Stack

| Layer | Technologies Used |
|---|---|
| **Frontend** | React 19, React Router DOM 7, Craco 7, Tailwind CSS 3.4, Radix UI (`@radix-ui/*`), Lucide React, Recharts 3, Lightweight Charts 5, Axios, Sonner |
| **Backend API** | Python 3.11+, FastAPI 0.110.1, Uvicorn, Pydantic 2, HTTPX, NumPy, Pandas |
| **Databases & Persistence** | Supabase (PostgreSQL primary REST adapter + SQL migrations), optional Firebase Firestore (`firebase-admin`) / MongoDB (`motor` + `pymongo`), local JSON fallback snapshot for offline dev |
| **Authentication & Security** | PyJWT (HS256), Bcrypt, `cryptography` (Fernet AEAD encryption + TOTP 2FA HMAC-SHA1), Google OAuth ID token verification, server-side session revocation & RBAC |
| **AI & Quantitative ML** | Direct HTTPX integrations (Google Gemini, Anthropic Claude, OpenAI, DeepSeek), custom Walk-Forward Quant ML (`numpy`), 5-Agent Decision Engine, Trade Rejection Intelligence |
| **Market & Exchange APIs** | Binance Spot/Testnet/Futures REST & WebSocket, Bybit V5, OKX V5, KuCoin V2, CoinDCX Public/Exchange APIs, Kraken Public, CoinGecko |
| **Payments** | Razorpay Orders/Checkout + HMAC-SHA256 verification, Cashfree PG (`2023-08-01`), Stripe Checkout & Signed Webhooks |
| **Background Workers** | APScheduler (`AsyncIOScheduler`), standalone `backend/worker.py` loop (`WORKER_MODE=worker`), Windows watchdog script (`start_24h.ps1`) |
| **Containerization & Hosting** | Docker (`backend/Dockerfile`), `Procfile`, Render static SPA `_redirects` routing |

---

## System Architecture

```mermaid
flowchart TD
    User["User Browser (React 19 + Lightweight Charts)"] -->|REST HTTPS + JWT / WebSockets| API["FastAPI Gateway (backend/server.py)"]

    subgraph Backend["Backend Services (backend/services)"]
        Auth["Auth, RBAC & Session Guard"]
        AT["AI Auto Trader Engine & Risk Guardrails"]
        TI["5-Agent Decision, Quant ML & Rejection Engine"]
        Spot["Manual Spot, Bots & Backtest Engine"]
        Ledger["Double-Entry Financial Ledger & Reconciliation"]
        Vault["Fernet Encrypted Key Vault & 2FA"]
    end

    API --> Auth
    API --> AT
    API --> TI
    API --> Spot
    API --> Ledger
    API --> Vault

    Worker["24/7 Scheduler / Standalone Worker (worker.py + scheduler.py)"] -->|Periodic 60s Scans, Bots & Alerts| AT
    Worker --> Spot

    AT --> DB[("Supabase PostgreSQL / MongoDB / Firestore")]
    Ledger --> DB
    Auth --> DB

    AT -->|Live OHLCV & Orders| Exchanges["Binance, CoinDCX, Bybit, OKX, KuCoin, Kraken, CoinGecko"]
    TI -->|Optional Signal Queries| LLMs["Gemini, Claude, OpenAI, DeepSeek REST APIs"]
    API -->|Orders & Webhooks| Payments["Razorpay, Cashfree, Stripe"]
    API -->|OAuth 2.0 PKCE & OTP| Compliance["DigiLocker, KYC Providers, SMS Gateways (Twilio / MSG91 / Fast2SMS)"]
```

---

## Project Folder Structure

Actual tracked layout in the repository (`trading-ai-bot/`):

```text
.
├── .gitignore
├── LICENSE                                  # MIT License
├── README.md
├── backend_test.py                          # Legacy standalone API test script
├── design_guidelines.md                     # UI & theme specification
├── plan.md                                  # Architecture & development plan
├── start.bat                                # Windows one-click launcher
├── start_24h.ps1                            # Windows 24/7 backend watchdog + frontend launcher
├── test_result.md                           # Historical QA summary
├── backend/
│   ├── Dockerfile                           # Dual-mode image (WORKER_MODE=api | worker)
│   ├── Procfile                             # Process definitions (web & worker)
│   ├── pytest.ini                           # Pytest configuration (-n 2 --dist loadscope)
│   ├── requirements.txt                     # Cloud / production Python dependencies
│   ├── requirements-local.txt               # Local development extras (e.g. Firebase Admin)
│   ├── server.py                            # FastAPI entrypoint, CORS, routers & scheduler startup
│   ├── worker.py                            # Standalone 24/7 background trading & alert worker
│   ├── supabase_schema.sql                  # Base PostgreSQL schema
│   ├── supabase_enterprise_migration.sql    # Enterprise tables & ledger extensions
│   ├── apply_schema.py / run_schema.py / run_schema_direct.py
│   ├── fix_backtest_table.py
│   ├── test_core.py / test_financial_invariants.py
│   ├── migrations/
│   │   ├── 001_production_wallet_schema.sql
│   │   ├── 002_production_invariants_and_custody.sql
│   │   ├── 003_digilocker_kyc_compliance.sql
│   │   ├── 004_ai_auto_trader_24_7.sql
│   │   ├── 005_backtest_presets_upgrade.sql
│   │   └── 006_watchlist_trading_dashboard.sql
│   ├── api/                                 # 28 modular FastAPI routers (/api/*)
│   │   ├── admin_api.py, ai.py, ai_decisions_api.py, auth_routes.py
│   │   ├── auto_trader.py, backtest.py, bots.py, chat.py
│   │   ├── continuous_trader.py, custody_api.py, enterprise_api.py, market.py
│   │   ├── notifications.py, orders_api.py, paper.py, payments.py
│   │   ├── portfolio_manager.py, presets.py, razorpay_api.py, reconciliation_api.py
│   │   ├── settings.py, spot.py, support_api.py, trading_account_api.py
│   │   └── trading_dashboard.py, wallet.py, watch.py, withdrawal_api.py
│   ├── services/                            # Domain logic, exchanges, ML, ledger & security
│   │   ├── admin_auth.py, ai_signals.py, ai_trading_engine.py, auth.py
│   │   ├── autonomous_portfolio.py, backtest.py, binance_client.py, bot_runner.py
│   │   ├── chat_analyst.py, continuous_trader.py, crypto_vault.py, custody_service.py
│   │   ├── digilocker_kyc_service.py, entitlements.py, exchange_adapters.py, execution_service.py
│   │   ├── firebase_db.py, idempotency_service.py, indicators.py, ledger_service.py
│   │   ├── market_data.py, notifications.py, order_service.py, payment_gateway.py
│   │   ├── plans.py, position_service.py, reconciliation_service.py, rejection_service.py
│   │   ├── risk_engine.py, scheduler.py, signal_learning.py, sms_service.py
│   │   ├── spot_service.py, supabase_db.py, trade_intelligence.py, trading_account_service.py
│   │   └── trading_watchlist_service.py, user_settings_service.py, wallet_service.py, withdrawal_service.py
│   └── tests/                               # 25 automated pytest suites
│       ├── test_5_agents.py ... test_security_qa_audit.py ... test_wallet_financial_infra.py
└── frontend/
    ├── .npmrc
    ├── components.json
    ├── craco.config.js
    ├── jsconfig.json
    ├── package.json & package-lock.json
    ├── postcss.config.js & tailwind.config.js
    ├── plugins/health-check/                # Dev health endpoints & webpack plugin
    ├── public/                              # _redirects & index.html
    └── src/
        ├── App.js / App.css / index.js / index.css
        ├── components/
        │   ├── account/, admin/, bots/, enterprise/, intelligence/
        │   ├── landing/, live/, settings/, ui/, wallet/, watchlist/
        │   └── AppShell.js, BackButton.js, Charts.js, ChatDrawer.js, CoinSelector.js,
        │       DashboardMarketStats.js, LiveMarketPanel.js, NotificationCenter.js,
        │       PolicyAcceptanceGate.js, RequireAdmin.js, RequireAuth.js, SignalCard.js
        ├── context/                         # AuthContext.js, SubscriptionContext.js
        ├── data/                            # legalPolicies.js
        ├── hooks/                           # useCoinCatalog.js, useLiveMarket.js
        ├── lib/                             # api.js, format.js, notificationsShared.js, paymentSdk.js, utils.js
        └── pages/                           # All route views (Dashboard, AutoAITrader, Bots, SpotTrading, etc.)
```

---

## Screenshots & UI Preview

> **Note:** No static screenshot image binaries are currently committed inside this repository (`docs/screenshots/` has not been added yet). Below are the verified application routes rendered in dark fintech mode (`#090C10` / cyan primary accent) once the local servers are running:

| View | Route | Status | Preview Placeholder |
|---|---|---|---|
| **Dashboard (Market Terminal)** | `/dashboard` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/dashboard.png` not yet committed]* |
| **AI Auto Trading Desk** | `/auto-ai-trader` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/auto-ai-trader.png` not yet committed]* |
| **AI Trading Bots** | `/bots` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/bots.png` not yet committed]* |
| **Trading Activity & Watchlists** | `/trading-activity` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/trading-activity.png` not yet committed]* |
| **Strategy Backtesting** | `/backtest` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/backtest.png` not yet committed]* |
| **Wallet & Payment Gateways** | `/wallet` | Live UI Implemented | *[Screenshot placeholder — `docs/screenshots/wallet.png` not yet committed]* |
| **Super Admin Console** | `/admin` | Owner-Gated UI Implemented | *[Screenshot placeholder — `docs/screenshots/admin.png` not yet committed]* |

---

## Installation & Setup

### Prerequisites
- **Python** `3.11+`
- **Node.js** `18+` / **npm** (or `yarn` as declared in `frontend/package.json`)
- A **Supabase** PostgreSQL project (recommended primary DB via `USE_SUPABASE=true`), or **MongoDB** / **Firebase Firestore**

### 1. Clone the Repository
```bash
git clone https://github.com/boreddyravikanthreddy35-lang/ai-auto-trading.git
cd ai-auto-trading
```

### 2. Configure Backend & Install Dependencies
```bash
cd backend
python -m venv .venv

# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
# Optional for local Firebase setups:
# pip install -r requirements-local.txt
```

### 3. Configure Frontend & Install Dependencies
```bash
cd ../frontend
npm install
```

### 4. Configure Environment Variables
Return to the repository root and copy the example templates (never commit `.env` files to Git):
```bash
cd ..

# Backend
cp backend/.env.example backend/.env

# Frontend
cp frontend/.env.example frontend/.env
```
Populate `backend/.env` with strong unique secrets (`JWT_SECRET`, `ENCRYPTION_KEY`) and database credentials before starting.

### 5. Run the Application

**Option A — Combined Local Development (API + In-Process Scheduler):**
```bash
# Terminal 1: Backend API + APScheduler (http://localhost:8000)
cd backend
uvicorn server:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2: React Frontend (http://localhost:3000)
cd frontend
npm start
```

**Option B — Split API + Dedicated 24/7 Background Worker (Recommended for Cloud/Render):**
```bash
# Process 1: HTTP API Server only
WORKER_MODE=api uvicorn server:app --host 0.0.0.0 --port 8000

# Process 2: Standalone 24/7 Trading Engine & Scheduler
WORKER_MODE=worker python worker.py
```

**Option C — Windows Convenience Launchers:**
- Double-click `start.bat` for local interactive dev startup, or run `./start_24h.ps1` for the Windows 24/7 watchdog loop.

---

## Environment Variables

Refer to [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example) for exact local templates. Never store live secrets in version control.

### Backend (`backend/.env`)

| Variable | Purpose | Required For |
|---|---|---|
| `USE_SUPABASE`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Primary PostgreSQL REST client | Cloud & recommended persistence |
| `USE_FIREBASE`, `FIREBASE_PROJECT_ID`, `FIREBASE_CREDENTIALS_*` | Optional Firestore backend | Firebase-only setups |
| `MONGO_URL`, `DB_NAME` | Fallback MongoDB connection (`motor`) | Local MongoDB setups |
| `JWT_SECRET` | HS256 JWT signing secret (**must replace default in production**) | Auth tokens & session security |
| `ENCRYPTION_KEY` | 32-byte URL-safe base64 Fernet key for exchange keys & TOTP secrets | Exchange credential & 2FA vault |
| `ADMIN_EMAILS` | Comma-separated Super Admin allowlist | Owner `/admin` console RBAC |
| `WORKER_MODE`, `SIGNALFORGE_CLOUD_HOSTED` | Controls `combined` / `api` / `worker` scheduler ownership & cloud warnings | Split web + worker deployments |
| `CORS_ORIGINS` | Allowed frontend origins | Cross-origin browser security |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY` | External AI signal/analyst providers | Live LLM signals (`quant_ml` runs locally without keys) |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | INR payment checkout & signed webhook verification | Razorpay billing & wallet top-ups |
| `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_WEBHOOK_SECRET`, `CASHFREE_ENV` | Cashfree PG (`TEST` or `PROD`) | Cashfree INR checkouts |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe Checkout sessions & webhooks | International USD checkouts |
| `INR_PER_USDT` | Display conversion rate baseline (`88.0` fallback) | Multi-currency portfolio display |
| `DIGILOCKER_CLIENT_ID`, `DIGILOCKER_CLIENT_SECRET`, `DIGILOCKER_REDIRECT_URI`, `DIGILOCKER_ENVIRONMENT` | Official DigiLocker OAuth 2.0 + PKCE verification | Live KYC identity verification |
| `KYC_PROVIDER_NAME`, `KYC_PROVIDER_API_KEY`, `KYC_PROVIDER_WEBHOOK_SECRET` | Authorized third-party PAN / liveness provider | Production compliance gating |
| `TWILIO_*` / `MSG91_*` / `FAST2SMS_API_KEY` | Pluggable SMS OTP delivery | Live mobile OTP verification |
| `CUSTODY_PROVIDER`, `CUSTODY_API_KEY`, `CUSTODY_WEBHOOK_SECRET` | External MPC/custody wallet provider | On-chain crypto deposit addresses |

### Frontend (`frontend/.env`)

| Variable | Purpose | Example |
|---|---|---|
| `REACT_APP_BACKEND_URL` | FastAPI backend base URL | `http://localhost:8000` |
| `REACT_APP_FIREBASE_ENABLED` | Toggle optional client Firebase auth | `false` |
| `REACT_APP_FIREBASE_CLIENT_ID` | Optional client Firebase config ID | *(empty by default)* |

---

## Testing & Build

All verification steps below reflect commands actually executed against the current codebase:

### 1. Backend Automated Test Suite (`98 passed, 0 failed`)
Note: `backend/pytest.ini` configures `-n 2 --dist loadscope` for xdist, while `-n 0` runs serially against shared async fixtures without cross-worker races:
```bash
cd backend
pytest tests -n 0 --tb=short -q
```

### 2. Backend Syntax & Static Quality Checks
```bash
cd backend
python -m compileall -q api services server.py worker.py
flake8 api services server.py worker.py --select=E9,F63,F7,F82 --show-source
```
*(Observed result: `0` syntax or undefined-name errors.)*

### 3. Frontend Production Build
```bash
cd frontend
npm run build
```
*(Observed result: `craco build` compiled cleanly with zero errors.)*

### 4. Notes on Testing Scope
- Running `npx eslint src --quiet` standalone fails under ESLint 9 because the project uses Create React App / Craco's internal ESLint 8 pipeline (no standalone `eslint.config.js` is present).
- There is currently no `.github/workflows/` CI pipeline configured in the repository.
- Legacy root test scripts (`backend_test.py`, `backend/test_core.py`, `backend/test_financial_invariants.py`) are superseded by the modular `backend/tests/test_*.py` suite (`98 passed`).
- Real-money exchange execution and unconfigured third-party KYC/custody/payment webhooks require external production credentials and were not executed against live funds.

---

## Security & Risk Management

### Implemented Controls
- **Authentication & Session Revocation:** Bcrypt password hashing, HS256 JWTs carrying per-user `token_version` and session ID (`sid`) revocation checks, Google ID token verification via `google-auth` / Google `tokeninfo` (unsigned JWTs strictly rejected), and suspension enforcement across all auth entrypoints.
- **Role-Based Access Control (RBAC) & Step-Up Verification:** Server-side `require_admin` email allowlist with audit logging (`admin_audit_logs`) and explicit `CONFIRM` + TOTP 2FA verification on high-risk admin mutations and financial reconciliation (`/api/reconciliation/*`).
- **Endpoint Isolation:** Ownership enforcement (`user["id"]`) on wallet, ledger, order lifecycle/cancellation, AI decisions, signal history, spot trading, and Auto Trader endpoints.
- **Cryptographic Vault & Secret Protection:** Exchange API keys, TOTP secrets, and sensitive KYC identifiers (e.g., PAN) are encrypted at rest with Fernet AEAD (`crypto_vault.py`) and never returned in plaintext to the frontend. `.gitignore` excludes `.env*`, `.venv/`, `node_modules/`, `db_local_backup.json*`, `*.tmp`, and `*.key`.
- **Fail-Closed Trading & Financial Guardrails:** Double-entry ledger invariants, withdrawal allowlists & rate limits, idempotency keys, server-side SL/TP/trailing stops, capital budget lock, max open positions cap, and live-mode compliance blocking until KYC + explicit user confirmation succeed.

### Operational Hardening Required Before Live Production Deployment
- Replace default development `JWT_SECRET` and set a strong dedicated `ENCRYPTION_KEY` in production environment variables before cloud launch (`server.py` logs a `CRITICAL` warning when `SIGNALFORGE_CLOUD_HOSTED=true` detects the default placeholder secret).
- Configure live payment webhook secrets, production DigiLocker / KYC provider APIs, and restrict `CORS_ORIGINS` to your exact production frontend domain instead of `*`.

---

## Trading Disclaimer

> **IMPORTANT FINANCIAL RISK DISCLOSURE:**
> Cryptocurrency markets are highly volatile and carry substantial risk of partial or total capital loss. Automated trading bots, quantitative indicators, AI signals, and historical backtests are analytical tools only and **never guarantee future performance or profitability**.
>
> **Current Execution Status:** Out of the box, SignalForge operates in **Paper Trading Sandbox mode** (simulated execution priced against live exchange feeds) and supports **Binance Testnet** where network-accessible. Live real-money exchange trading is intentionally restricted until verified KYC approval, encrypted exchange API credentials, and explicit user authorization are configured. Never trade with capital you cannot afford to lose.

---

## Future Roadmap

- [ ] Add GitHub Actions CI workflow (`.github/workflows/ci.yml`) running `pytest tests -n 0` and `craco build` automatically on pull requests
- [ ] Complete production onboarding & webhook validation for DigiLocker production OAuth, third-party PAN/liveness KYC, Cashfree, Stripe, and on-chain MPC custody providers
- [ ] Commit live dark-mode terminal screenshots under `docs/screenshots/` for all 7 core views
- [ ] Migrate FastAPI `@app.on_event("startup" / "shutdown")` handlers in `backend/server.py` to modern ASGI `lifespan` context handlers
- [ ] Add standalone ESLint flat config (`eslint.config.js`) for direct CLI linting outside Craco
- [ ] Decommission legacy unmounted files (`backend/api/portfolio_manager.py`, `backend/test_core.py`, `backend_test.py`) after final archival review

---

## Contribution Guidelines

Contributions, bug reports, and security disclosures are welcome:
1. Fork the repository and create a feature branch from `main` (`git checkout -b fix/your-topic`).
2. Keep frontend and backend changes modular and scoped; avoid breaking existing Paper/Live isolation or ledger invariants.
3. Never commit `.env`, API credentials, or `db_local_backup.json*` snapshots.
4. Add or update automated tests under `backend/tests/` and verify:
   - `cd backend && pytest tests -n 0`
   - `cd frontend && npm run build`
5. Open a Pull Request describing the problem solved, tests run, and any new environment variables required.

---

## License

This project is licensed under the **MIT License** — see [`LICENSE`](LICENSE) for full text (`Copyright (c) 2026 Boreddy Naga Ravikanth Reddy`).

---

## Developer & Contact 

- **Developer:** Boreddy Naga Ravikanth Reddy
- **Contact details:**boreddyravikanthreddy35@gmail.com,(or)boreddyravikanthreddy@gmail.com
- **GitHub Profile:** [@boreddyravikanthreddy35-lang](https://github.com/boreddyravikanthreddy35-lang)
- **Repository:** [boreddyravikanthreddy35-lang/ai-auto-trading](https://github.com/boreddyravikanthreddy35-lang/ai-auto-trading)
- **Issues & Support:** Open an issue in the [GitHub Issues tracker](https://github.com/boreddyravikanthreddy35-lang/ai-auto-trading/issues)
