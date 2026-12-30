import React, { Suspense, lazy, useEffect } from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import { AuthProvider } from "@/context/AuthContext";
import { SubscriptionProvider } from "@/context/SubscriptionContext";
import { RequireAuth } from "@/components/RequireAuth";
import { RequireAdmin } from "@/components/RequireAdmin";
import { AppShell } from "@/components/AppShell";

import LandingPage from "@/pages/LandingPage";
import LoginPage from "@/pages/LoginPage";
import SignupPage from "@/pages/SignupPage";
import OAuthCallback from "@/pages/OAuthCallback";

// Lazy-load authenticated & heavy secondary routes to slash initial JS bundle
const DashboardPage = lazy(() => import("@/pages/DashboardPage"));
const LiveMarketPage = lazy(() => import("@/pages/LiveMarketPage"));
const CoinPage = lazy(() => import("@/pages/CoinPage"));
const SignalsPage = lazy(() => import("@/pages/SignalsPage"));
const TradeIntelligencePage = lazy(() => import("@/pages/TradeIntelligencePage"));
const SpotTradingPage = lazy(() => import("@/pages/SpotTradingPage"));
const AutoAITraderPage = lazy(() => import("@/pages/AutoAITraderPage"));
const WalletPage = lazy(() => import("@/pages/WalletPage"));
const TradingAccountPage = lazy(() => import("@/pages/TradingAccountPage"));
const BotsPage = lazy(() => import("@/pages/BotsPage"));
const BacktestPage = lazy(() => import("@/pages/BacktestPage"));
const WatchlistsPage = lazy(() => import("@/pages/WatchlistsPage"));
const AlertsPage = lazy(() => import("@/pages/AlertsPage"));
const SettingsPage = lazy(() => import("@/pages/SettingsPage"));
const PricingPage = lazy(() => import("@/pages/PricingPage"));
const BillingSuccessPage = lazy(() => import("@/pages/BillingSuccessPage"));
const BillingCancelPage = lazy(() => import("@/pages/BillingCancelPage"));
const LegalAndCompanyPage = lazy(() => import("@/pages/LegalAndCompanyPage"));
const AdminDashboardPage = lazy(() => import("@/pages/AdminDashboardPage"));

function PageLoader() {
  return (
    <div className="min-h-[45vh] flex items-center justify-center">
      <div className="flex items-center gap-2.5 text-sm text-muted-foreground">
        <span className="h-4 w-4 rounded-full border-2 border-primary border-t-transparent animate-spin" />
        <span>Loading view…</span>
      </div>
    </div>
  );
}

function Shell({ children }) {
  return (
    <RequireAuth>
      <AppShell>
        <Suspense fallback={<PageLoader />}>{children}</Suspense>
      </AppShell>
    </RequireAuth>
  );
}

function App() {
  useEffect(() => {
    // Enforce dark mode as default per design guidelines
    document.documentElement.classList.add("dark");
    document.title = "SignalForge — AI Crypto Trading & Live Market Desk";
  }, []);

  return (
    <AuthProvider>
      <SubscriptionProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/landing" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/signup" element={<SignupPage />} />
            <Route path="/oauth/callback" element={<OAuthCallback />} />
            <Route path="/pricing" element={<Suspense fallback={<PageLoader />}><PricingPage /></Suspense>} />
            <Route path="/billing/success" element={<Suspense fallback={<PageLoader />}><BillingSuccessPage /></Suspense>} />
            <Route path="/billing/cancel" element={<Suspense fallback={<PageLoader />}><BillingCancelPage /></Suspense>} />

            {/* Public Company, Help, Security & Legal Pages */}
            <Route path="/about" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="about" /></Suspense>} />
            <Route path="/contact" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="contact" /></Suspense>} />
            <Route path="/help" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="help" /></Suspense>} />
            <Route path="/privacy" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="privacy" /></Suspense>} />
            <Route path="/terms" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="terms" /></Suspense>} />
            <Route path="/security" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="security" /></Suspense>} />
            <Route path="/risk-disclosure" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="risk" /></Suspense>} />
            <Route path="/refund-policy" element={<Suspense fallback={<PageLoader />}><LegalAndCompanyPage pageKey="refund" /></Suspense>} />

            <Route path="/dashboard" element={<Shell><DashboardPage /></Shell>} />
            <Route path="/live-market" element={<Shell><LiveMarketPage /></Shell>} />
            <Route path="/coin/:symbol" element={<Shell><CoinPage /></Shell>} />
            <Route path="/signals" element={<Shell><SignalsPage /></Shell>} />
            <Route path="/trade-intelligence" element={<Shell><TradeIntelligencePage /></Shell>} />
            <Route path="/spot-trading" element={<Shell><SpotTradingPage /></Shell>} />
            <Route path="/auto-ai-trader" element={<Shell><AutoAITraderPage /></Shell>} />
            <Route path="/wallet" element={<Shell><WalletPage /></Shell>} />
            <Route path="/trading-account" element={<Shell><TradingAccountPage /></Shell>} />
            <Route path="/bots" element={<Shell><BotsPage /></Shell>} />
            <Route path="/backtest" element={<Shell><BacktestPage /></Shell>} />
            <Route path="/trading-activity" element={<Shell><WatchlistsPage /></Shell>} />
            <Route path="/watchlists" element={<Navigate to="/trading-activity" replace />} />
            <Route path="/alerts" element={<Shell><AlertsPage /></Shell>} />
            <Route path="/settings" element={<Shell><SettingsPage /></Shell>} />
            <Route
              path="/admin"
              element={
                <RequireAdmin>
                  <AppShell>
                    <Suspense fallback={<PageLoader />}>
                      <AdminDashboardPage />
                    </Suspense>
                  </AppShell>
                </RequireAdmin>
              }
            />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
        <Toaster richColors position="top-right" theme="dark" />
      </SubscriptionProvider>
    </AuthProvider>
  );
}

export default App;
