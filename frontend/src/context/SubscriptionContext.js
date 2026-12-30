import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

const SubscriptionContext = createContext(null);

const DEFAULT_FREE_SUB = {
  plan_id: "free",
  status: "free",
  expires_at: null,
  plan: {
    id: "free",
    name: "Free",
    description: "Get started with core signals",
    limits: {
      signals_per_day: 5,
      max_bots: 0,
      testnet: false,
    },
  },
  usage: {
    signals_today: 0,
    signals_limit: 5,
    active_bots: 0,
    max_bots: 0,
    testnet: false,
  },
};

const TIER_ORDER = { free: 0, pro: 1, elite: 2 };

export function SubscriptionProvider({ children }) {
  const { user } = useAuth();
  const [subscription, setSubscription] = useState(DEFAULT_FREE_SUB);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/payments/subscription");
      setSubscription(data || DEFAULT_FREE_SUB);
    } catch {
      setSubscription(DEFAULT_FREE_SUB);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh, user?.id]);

  return (
    <SubscriptionContext.Provider value={{ subscription: subscription || DEFAULT_FREE_SUB, loading, refresh }}>
      {children}
    </SubscriptionContext.Provider>
  );
}

export function useSubscription() {
  const ctx = useContext(SubscriptionContext);
  if (!ctx) throw new Error("useSubscription must be used within SubscriptionProvider");
  return ctx;
}

export function planTier(planId) {
  return TIER_ORDER[planId] ?? 0;
}

export function hasPlan(subscription, minPlanId) {
  return planTier(subscription?.plan_id) >= planTier(minPlanId);
}
