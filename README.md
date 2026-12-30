# SignalForge — AI Auto Trading Platform

AI-powered automated cryptocurrency trading, real-time market analysis, risk guardrails, strategy backtesting, portfolio monitoring, and multi-exchange integration platform built with **FastAPI (Python)** and **React**.

## Key Modules
- **Frontend (`frontend/`)**: React + Tailwind + Lightweight Charts (`Dashboard`, `Live Market`, `AI Auto Trader`, `AI Bots`, `Manual Spot Trading`, `Backtesting`, `Trading Activity`, `Alerts & Notifications`, `Wallet & Payments`, `Trading Account / KYC`, `Settings`, `Pricing`, `Admin Console`).
- **Backend (`backend/`)**: FastAPI (`server.py`), 24/7 APScheduler / standalone worker (`worker.py`), quantitative + Trade AI Intelligence engine, double-entry financial ledger, encrypted credential vault, Razorpay/Cashfree/Stripe payment verification, and Supabase/Firebase/MongoDB storage adapters.

## Environment Setup
1. Copy `backend/.env.example` to `backend/.env` and configure production secrets (`JWT_SECRET`, `ENCRYPTION_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, payment gateways, KYC/exchange credentials). Never commit `.env` files.
2. Copy `frontend/.env.example` to `frontend/.env` and set `REACT_APP_BACKEND_URL`.

## Running Tests & Build
```bash
# Backend automated tests
cd backend && pytest tests -n 0

# Frontend production build
cd frontend && npm run build
```

## License
MIT License — see [LICENSE](LICENSE).
