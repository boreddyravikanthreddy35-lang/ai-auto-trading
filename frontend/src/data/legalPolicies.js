export const POLICY_VERSION = "2026-12-21";

export const DOC_NAV = [
  { key: "terms", path: "/terms", group: "Legal", title: "Terms of Service" },
  { key: "privacy", path: "/privacy", group: "Legal", title: "Privacy Policy" },
  { key: "security", path: "/security", group: "Legal", title: "Security Policy" },
  { key: "risk", path: "/risk-disclosure", group: "Legal", title: "Risk Disclosure" },
  { key: "refund", path: "/refund-policy", group: "Legal", title: "Refund Policy" },
  { key: "about", path: "/about", group: "Company", title: "About SignalForge" },
  { key: "help", path: "/help", group: "Company", title: "Help Center" },
  { key: "contact", path: "/contact", group: "Company", title: "Contact" },
];

export const POLICY_DOCS = {
  terms: {
    eyebrow: "Legal Agreement · v" + POLICY_VERSION,
    title: "Terms of Service",
    subtitle:
      "Binding terms governing your access to SignalForge market analytics, backtesting, AI signals, paper trading, and automated trading software.",
    callout: {
      tone: "warning",
      title: "Important: Zero Responsibility for Trading Profit or Loss",
      text: "SignalForge is a software analytics and automation tool — NOT a registered financial advisor, broker, exchange, or fund custodian. SignalForge, its creators, and affiliates accept ZERO responsibility or liability for any trading losses, missed profits, liquidations, slippage, fees, taxes, API failures, exchange outages, or financial decisions made using manual, AI-assisted, or automated workflows.",
    },
    sections: [
      {
        heading: "1. Acceptance of Terms",
        paragraphs: [
          "By registering an account, signing in with Google or email, or accessing any SignalForge dashboard feature, you confirm that you are at least 18 years old (or the age of majority in your jurisdiction) and agree to be bound by these Terms of Service, our Privacy Policy, Security Policy, and Risk Disclosure.",
          "If you do not agree with these terms — including the limitation of liability for trading profits and losses — you must not register or use automated or live trading features.",
        ],
      },
      {
        heading: "2. Software-Only Nature — No Financial Advice",
        paragraphs: [
          "All charts (SignalForge Pulse & Pro), technical indicators (RSI, MACD, EMA, SMA, Bollinger Bands, ATR), dual-LLM signals, 5-agent evaluations, Trade AI Intelligence readouts, and backtests are provided strictly for informational and software-automation purposes.",
          "Nothing on SignalForge constitutes investment advice, legal advice, tax advice, or a solicitation to buy, sell, or hold any cryptocurrency or digital asset. AI confidence scores are analytical outputs only and do not predict or guarantee future returns.",
        ],
      },
      {
        heading: "3. No Liability for Profit, Loss, or Market Execution",
        paragraphs: [
          "Cryptocurrency trading operates 24/7 under extreme volatility. You explicitly acknowledge and agree that SignalForge is NOT responsible for:",
        ],
        bullets: [
          "Any realized or unrealized financial losses, principal depletion, missed profits, or opportunity costs from manual trades, AI signals, bots, or automated trading rules.",
          "Unexpected order fills, slippage, spread widening, exchange fee changes, partial fills, or rejected orders on third-party exchanges.",
          "Third-party exchange downtime, API rate limits, maintenance windows, internet interruptions, delayed price feeds, or inaccurate external market data.",
          "Losses caused by user-configured parameters, stop-loss/take-profit levels, allocated budgets, strategy choices, or leaving live execution enabled during volatile events.",
          "Erroneous, contradictory, delayed, or unavailable outputs from third-party AI model providers or technical indicator pipelines.",
        ],
      },
      {
        heading: "4. Paper Trading vs. Live Exchange Execution",
        paragraphs: [
          "SignalForge provides a simulated Paper Trading terminal ($10,000 virtual balance) and an isolated AI Auto Trader Paper Sandbox so users can test rules without risking real money. Simulated results do not reflect real-world liquidity, fees, or slippage.",
          "Live exchange trading is strictly opt-in. Before enabling live mode, you must supply your own exchange API keys with withdrawals permanently disabled, configure backend risk limits, and verify your local laws and tax obligations.",
        ],
      },
      {
        heading: "5. User Responsibilities & Acceptable Use",
        bullets: [
          "Maintain strong account passwords, enable optional Two-Factor Authentication (2FA), and never share login tokens or API secrets with anyone.",
          "Use SignalForge in compliance with all applicable laws, exchange terms of service, and digital-asset tax reporting rules in your country.",
          "Do not attempt to exploit bugs, bypass rate limits, reverse-engineer private endpoints, scrape data abusively, or interfere with other users' sessions.",
        ],
      },
      {
        heading: "6. Subscriptions, Modifications & Termination",
        paragraphs: [
          "Paid tiers (Pro and Elite) bill monthly via Razorpay, Cashfree, or Stripe. Feature availability, plan quotas, and third-party API integrations may evolve over time. We may suspend accounts engaged in abuse, fraud, or policy violations. You may delete your account anytime from Settings → Profile & Account.",
        ],
      },
    ],
  },

  privacy: {
    eyebrow: "Data Protection & Privacy · v" + POLICY_VERSION,
    title: "Privacy Policy",
    subtitle:
      "How SignalForge collects, protects, stores, and handles your account details, encrypted exchange credentials, trading preferences, and activity logs.",
    callout: {
      tone: "warning",
      title: "AI Trading, Market Risk & Zero Responsibility for Your Amount",
      text: "We never sell your personal data and never expose API secrets to the browser. SignalForge is an AI-powered software platform and cryptocurrency trading is strictly subject to market risk. SignalForge is NOT responsible for your amount, capital, deposits, funds, trades, profits, or losses — all trading decisions and outcomes remain 100% your sole responsibility.",
    },
    sections: [
      {
        heading: "1. Information We Collect",
        bullets: [
          "Account Profile: Name, email address, authentication provider (email, Google, or Firebase), optional profile avatar, and account creation timestamp.",
          "Policy Acceptance Records: Policy version accepted, acceptance timestamp, source (signup or post-login gate), IP address, and browser user-agent as an audit trail.",
          "Security & Session Data: Active JWT session metadata, login success/failure history, optional TOTP 2FA configuration (encrypted), and hashed backup codes.",
          "Trading & Workspace Preferences: Watchlists, price alerts, paper trades, backtests, AI Auto Trader configurations, risk limits, notification preferences, and billing/invoice records.",
          "Exchange API Credentials (Optional): API key, secret, and passphrase encrypted at rest on the backend using Fernet AEAD. Only masked previews (last characters) are returned to the UI.",
          "Support Inquiries: Name, email, category, subject, and message submitted through the Contact page.",
        ],
      },
      {
        heading: "2. How We Use Your Data",
        bullets: [
          "Authenticate your account, enforce session revocation, and verify policy acceptance.",
          "Deliver real-time charts, AI signals, backtests, paper trading balances, and user-configured automated trading workflows.",
          "Verify payments via Razorpay, Cashfree, and Stripe cryptographic webhook signatures before updating plan access or wallet ledgers.",
          "Record security audit events, troubleshoot exchange connection tests, and respond to support tickets.",
        ],
      },
      {
        heading: "3. Connected Services & External Feeds",
        paragraphs: [
          "To power requested features, SignalForge communicates with external market-data feeds, optional user-linked exchange API connectors, AI analytics engines, authentication services, and verified payment processors.",
          "SignalForge never sends your exchange API secret to AI providers or payment processors. Payment card/UPI details are processed directly by the payment processor and are not stored on SignalForge servers.",
        ],
      },
      {
        heading: "4. Security Safeguards, AI Disclaimer & Zero Responsibility for Funds",
        paragraphs: [
          "We implement password hashing, server-side JWT revocation, optional TOTP 2FA, symmetric AEAD encryption for stored API secrets, and independent pre-trade risk guardrails. However, no internet-connected system can guarantee 100% immunity from outages, external failures, or credential theft.",
          "IMPORTANT: SignalForge operates entirely through AI-driven models, automated indicators, and software rules. Cryptocurrency trading is inherently volatile and subject to substantial market risk. We are NOT responsible for your amount, principal, wallet balance, trading executions, profits, or losses. By registering and using SignalForge, you accept full personal financial responsibility for every action taken in both simulated and live environments.",
        ],
      },
      {
        heading: "5. Data Retention & Account Deletion",
        paragraphs: [
          "Account preferences, encrypted keys, sessions, alerts, watchlists, bots, AI trader configs/positions, and policy acceptance logs are retained while your account is active so your workspace operates consistently. You can permanently delete your account and associated workspace records anytime inside Settings → Profile & Account → Delete Account.",
          "Note that certain payment gateway transaction records may be retained by Razorpay, Cashfree, or Stripe independently under financial and tax regulations.",
        ],
      },
      {
        heading: "6. Contact & Policy Updates",
        paragraphs: [
          "Material changes to our Privacy Policy increment the policy version number. When the policy version updates, all users will be prompted to review and accept the revised policy upon their next login.",
        ],
      },
    ],
  },

  security: {
    eyebrow: "Trading System Security · v" + POLICY_VERSION,
    title: "Security Policy",
    subtitle:
      "Implemented technical safeguards and mandatory user security rules for SignalForge accounts, encrypted exchange keys, payments, and automated trading.",
    callout: {
      tone: "info",
      title: "Trade-Only & Non-Custodial Rule",
      text: "Every exchange API key connected to SignalForge MUST have withdrawal permissions permanently disabled. SignalForge never requests withdrawal permissions and never takes custody of exchange funds.",
    },
    sections: [
      {
        heading: "1. Account & Session Protection",
        bullets: [
          "Passwords are salted and hashed with bcrypt — plaintext passwords are never stored or logged.",
          "Optional RFC 6238 TOTP Two-Factor Authentication (2FA) works with Google Authenticator, Authy, and 1Password, with 8 single-use hashed backup codes.",
          "Active sessions are tracked server-side with IP and browser metadata, supporting individual session revocation and Sign Out from All Devices (token version increment).",
        ],
      },
      {
        heading: "2. Exchange API Credential Protection",
        bullets: [
          "API keys, secrets, and passphrases are encrypted at rest using Fernet AEAD symmetric encryption on the backend.",
          "Raw API secrets are NEVER returned to frontend responses, browser localStorage, or console logs — only masked identifiers appear after saving.",
          "Users must restrict API keys to Spot/Testnet trade permissions only, disable withdrawals, and configure IP whitelists where supported by their exchange.",
          "We do not claim 'bank-grade' immunity — always monitor your exchange account directly and rotate API keys periodically.",
        ],
      },
      {
        heading: "3. Automated Trading Guardrails & Emergency Stop",
        bullets: [
          "Isolated Capital Vault: The AI Auto Trader enforces strict user-allocated capital ceilings and cannot spend funds outside the allocated budget.",
          "Pre-Trade Risk Validation: Backend validates per-trade caps, daily/weekly loss limits, max open positions, stop-loss, take-profit, and trailing stops prior to execution.",
          "Emergency Stop / Kill Switch: Immediately halts new automated order generation while keeping existing open positions visible so users stay in explicit control.",
          "Honest Live Execution: SignalForge never fakes or simulates a successful live fill if an exchange call fails or rejects.",
        ],
      },
      {
        heading: "4. Payment Gateway Verification",
        paragraphs: [
          "Razorpay, Cashfree, and Stripe transactions are verified server-side via HMAC-SHA256 webhook signatures and provider status verification before plan upgrades or wallet ledger credits are recorded.",
        ],
      },
      {
        heading: "5. Security Responsibility & Zero Trading Liability",
        paragraphs: [
          "While SignalForge actively secures credentials and enforces risk controls, users are responsible for securing their own devices, email accounts, 2FA backup codes, and exchange permissions. SignalForge is not responsible for losses resulting from compromised user passwords, phishing, misconfigured exchange permissions, or market/trading outcomes (profits or losses).",
        ],
      },
      {
        heading: "6. Reporting a Security Issue",
        paragraphs: [
          "If you discover a vulnerability or suspicious login event, revoke all sessions immediately via Settings → Security & Privacy, rotate your exchange API keys at the exchange, and submit a report under Category: Security on the Contact page.",
        ],
      },
    ],
  },

  risk: {
    eyebrow: "Mandatory Risk Disclosure · v" + POLICY_VERSION,
    title: "Cryptocurrency Risk Disclosure",
    subtitle:
      "Read this carefully before using live market signals, automated trading bots, or connecting any live exchange API account.",
    callout: {
      tone: "warning",
      title: "High Risk of Capital Loss — Profits Are Never Guaranteed",
      text: "Digital asset prices can swing sharply and unpredictably in minutes. You can lose some or all of the capital you allocate to trading. SignalForge assumes NO responsibility for profits, losses, or financial outcomes.",
    },
    sections: [
      {
        heading: "1. Market & Volatility Risk",
        paragraphs: [
          "Cryptocurrencies trade globally 24/7 with no market-close halts or traditional circuit breakers. Flash crashes, liquidity gaps, macro news, regulatory changes, and exchange insolvencies can cause rapid losses beyond stop-loss targets.",
        ],
      },
      {
        heading: "2. AI Signals & Backtesting Limitations",
        paragraphs: [
          "AI-generated trade analyses (Claude, Gemini, quantitative indicators) and historical backtests are backward-looking and probabilistic. Past backtest performance, win rates, or analytical confidence scores do NOT indicate or guarantee future profitability.",
        ],
      },
      {
        heading: "3. Automation & Technical Execution Risk",
        paragraphs: [
          "Automated systems can execute unintended trades during sudden price spikes, API outages, stale feed delays, slippage, or misconfigured parameters. Always start in Paper Trading / Sandbox mode and never trade funds you cannot afford to lose.",
        ],
      },
      {
        heading: "4. Regulatory & Tax Responsibility",
        paragraphs: [
          "Cryptocurrency laws, GST/TDS/VDA taxes (such as India's tax rules), and exchange restrictions vary by jurisdiction. SignalForge does not provide tax or regulatory compliance advice; you are solely responsible for verifying legality and filing taxes in your jurisdiction.",
        ],
      },
      {
        heading: "5. Independent Verification",
        paragraphs: [
          "Before acting on any signal or enabling live automated execution, consult an independent qualified financial advisor if needed and confirm your exchange balances, open orders, and API permissions directly on your exchange.",
        ],
      },
    ],
  },

  refund: {
    eyebrow: "Billing & Cancellations · v" + POLICY_VERSION,
    title: "Refund & Billing Policy",
    subtitle:
      "Clear terms for Free, Pro, and Elite monthly subscriptions, wallet deposits, cancellations, and invoice support.",
    callout: {
      tone: "info",
      title: "Current Billing Cadence",
      text: "Paid plans (Pro $19/mo or ₹1,672/mo; Elite $49/mo or ₹4,312/mo) are billed monthly via Razorpay (INR), Cashfree (INR), or Stripe (USD). Annual discounted plans are not yet active.",
    },
    sections: [
      {
        heading: "1. Subscription Cancellation",
        paragraphs: [
          "You may cancel or downgrade your subscription before your next monthly renewal date inside Settings → Billing & Gateways. Access to your active paid tier continues through the remainder of the current billing period.",
        ],
      },
      {
        heading: "2. Refund Eligibility",
        bullets: [
          "Duplicate Charges: Verified duplicate charges for the same billing period are eligible for a full refund back to the original payment method.",
          "Billing Errors: Verified gateway settlement errors where payment succeeded without activating plan access will be resolved via activation or full refund.",
          "Partial-Period Usage: Monthly subscription fees for activated billing periods are generally non-refundable once AI signal quotas or bot features have been consumed, except where required by applicable consumer law.",
        ],
      },
      {
        heading: "3. Wallet Deposits & Trading Losses",
        paragraphs: [
          "Subscription refunds never cover trading losses or market outcomes on third-party exchanges. Unused platform wallet balances remain subject to payment gateway settlement rules and verification checks.",
        ],
      },
      {
        heading: "4. How to Request Billing Support",
        paragraphs: [
          "Open Settings → Billing & Gateways to download your invoice and note the invoice ID or payment reference. Submit a request via Contact with Category: Billing. Never send card numbers, CVVs, UPI PINs, or exchange API secrets.",
        ],
      },
    ],
  },

  about: {
    eyebrow: "About SignalForge",
    title: "Built for Disciplined, Transparent Crypto Analytics",
    subtitle:
      "SignalForge brings together live Global (USDT) & India (INR) market feeds, SignalForge Pulse & Pro charting, dual-LLM trade intelligence, strategy backtesting, and strict risk-guarded automation in one workspace.",
    callout: {
      tone: "info",
      title: "Our Engineering Philosophy",
      text: "We focus on real exchange data, honest risk disclosures, non-custodial trade-only API design, and isolated paper sandboxes — never hype, fake balances, or profit promises.",
    },
    sections: [
      {
        heading: "What SignalForge Provides Today",
        bullets: [
          "SignalForge Pulse & Pro Charts: Real-time baseline area curves, OHLC candlesticks, bars, 24h range indicators, and % momentum bar comparisons across 1,000+ Global USDT and India INR pairs.",
          "Dual-LLM Signal Desk & 5-Agent Risk Engine: Technical indicators paired with structured Claude & Gemini analysis and automated Trend, Liquidity, Volume, Sentiment, and Risk guardrails.",
          "Isolated AI Auto Trader & Paper Trading: Practice with a simulated $10,000 account and strict capital-capped sandbox vaults before opting into live Binance Spot/Testnet execution.",
          "Enterprise Settings & Security: Fernet-encrypted API credential management, multi-exchange connection testers (Binance Spot/Testnet/Futures, Bybit, OKX, KuCoin), TOTP 2FA, session controls, Emergency Kill Switch, and CSV/PDF reports.",
        ],
      },
      {
        heading: "What SignalForge Is Not",
        paragraphs: [
          "SignalForge is software — not a bank, custodian, registered investment advisor, broker, or exchange. You control your own capital, risk parameters, and final trading decisions, and SignalForge does not guarantee profits or accept liability for trading losses.",
        ],
      },
    ],
  },

  help: {
    eyebrow: "Help Center & Documentation",
    title: "Guides, Setup Checklists & Common Questions",
    subtitle:
      "Quick step-by-step help for live charts, paper trading, safe exchange API setup, risk guardrails, security, and billing.",
    guides: [
      {
        category: "Getting Started",
        title: "Create an account & start with zero risk",
        steps: [
          "Sign up with email or Google and review/accept the Terms of Service, Privacy Policy, Security Policy, and Risk Disclosure.",
          "Launch Paper Trading ($10,000 virtual balance) or the AI Auto Trader Paper Sandbox from the sidebar.",
          "Explore SignalForge Pulse Area and Pro Candlestick charts across Global (USDT) and India (INR) pairs.",
        ],
      },
      {
        category: "Exchange APIs",
        title: "Safely connect an exchange account",
        steps: [
          "Create a dedicated API key on your exchange (Binance Spot/Testnet/Futures, Bybit, OKX, or KuCoin).",
          "Keep WITHDRAWAL permissions permanently OFF. Enable read + spot trade only.",
          "Add your key inside Settings → Exchange APIs, run Test Connection, and confirm the masked key displays cleanly.",
        ],
      },
      {
        category: "Risk & Safety",
        title: "Configure limits & Emergency Stop",
        steps: [
          "Set maximum investment per trade, daily/weekly loss caps, stop-loss, take-profit, and max open positions in Settings → Risk Management.",
          "Keep Trading Mode on Paper Trading until your backtests and sandbox results are reviewed.",
          "Use the red Emergency Stop / Kill Switch anytime to immediately halt new automated orders.",
        ],
      },
      {
        category: "Billing & Invoices",
        title: "Manage subscriptions & payment gateways",
        steps: [
          "Visit Pricing or Settings → Billing & Gateways to compare Free, Pro, and Elite monthly plans.",
          "Complete checkout via Razorpay (INR), Cashfree (INR), or Stripe (USD).",
          "Download invoices and track renewal dates directly inside Billing & Gateways.",
        ],
      },
      {
        category: "Account Security",
        title: "Enable 2FA & manage active sessions",
        steps: [
          "Open Settings → Security & Privacy to enable RFC 6238 TOTP Two-Factor Authentication and save your 8 backup codes offline.",
          "Review Login Activity periodically and revoke unfamiliar sessions immediately.",
          "Use Sign Out from All Devices if you suspect credential exposure.",
        ],
      },
    ],
  },
};
