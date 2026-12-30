import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Bell, Send } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { SectionCard, ToggleRow, Spinner } from "./shared";

const EVENT_LABELS = [
  ["buy_signal", "Buy signal generated", "Alert when AI identifies a qualifying BUY setup"],
  ["sell_signal", "Sell signal generated", "Alert when bearish reversal or exit signal fires"],
  ["order_executed", "Order successfully executed", "Confirm filled paper/testnet/live orders"],
  ["order_failed", "Order execution failed", "Notify immediately on rejected or failed orders"],
  ["stop_loss_triggered", "Stop-loss triggered", "Capital protection stop-loss exit hit"],
  ["take_profit_triggered", "Take-profit triggered", "Profit target reached and position closed"],
  ["daily_pnl_report", "Daily profit/loss report", "End-of-day UTC performance summary"],
  ["api_connection_lost", "API connection lost", "Exchange API auth or connectivity failure"],
  ["exchange_restored", "Exchange connection restored", "Exchange link recovered after outage"],
  ["risk_limit_reached", "Risk limit reached", "Daily/weekly drawdown or cap triggered"],
  ["insufficient_balance", "Insufficient balance", "Allocated vault or spot balance depleted"],
];

export default function NotificationsSection({ notifications, onSaved }) {
  const [events, setEvents] = useState(notifications?.events || {});
  const [channels, setChannels] = useState(notifications?.channels || { email: true, telegram: false, browser: true });
  const [emailAddr, setEmailAddr] = useState(notifications?.email_address || "");
  const [tgToken, setTgToken] = useState("");
  const [tgChatId, setTgChatId] = useState(notifications?.telegram_chat_id || "");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (!notifications) return;
    setEvents(notifications.events || {});
    setChannels(notifications.channels || { email: true, telegram: false, browser: true });
    setEmailAddr(notifications.email_address || "");
    setTgChatId(notifications.telegram_chat_id || "");
  }, [notifications]);

  const requestBrowserPermission = async (val) => {
    setChannels((p) => ({ ...p, browser: val }));
    if (val && typeof window !== "undefined" && "Notification" in window) {
      try {
        const perm = await Notification.requestPermission();
        if (perm === "denied") toast.warning("Browser notifications are blocked in browser site settings");
        else if (perm === "granted") toast.success("Browser desktop notifications enabled");
      } catch {}
    }
  };

  const save = async () => {
    setSaving(true);
    try {
      await api.put("/settings/notifications", {
        events,
        channels,
        email_address: emailAddr,
        telegram_bot_token: tgToken,
        telegram_chat_id: tgChatId,
      });
      setTgToken("");
      toast.success("Notification preferences saved");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save notification settings"));
    } finally {
      setSaving(false);
    }
  };

  const sendTest = async () => {
    setTesting(true);
    try {
      const { data } = await api.post("/settings/notifications/test");
      toast.success(`Test alert sent (channels: ${(data.channels_tested || []).join(", ")})`);
      if (data.telegram_status && data.telegram_status !== "sent") {
        toast.info(`Telegram status: ${data.telegram_status}`);
      }
    } catch (err) {
      toast.error(getErrorMessage(err, "Test alert failed"));
    } finally {
      setTesting(false);
    }
  };

  return (
    <SectionCard
      icon={Bell}
      title="Notifications & Alerts"
      description="Configure individual trading/system alert triggers across Email, Telegram, and Browser."
      badge={
        <Badge variant="outline" className="font-mono text-xs">
          {Object.values(events).filter(Boolean).length} / {EVENT_LABELS.length} active
        </Badge>
      }
      testId="settings-notifications-section"
    >
      {/* Channels */}
      <div className="space-y-3">
        <div className="text-xs uppercase tracking-wider text-muted-foreground">Delivery Channels</div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <ToggleRow label="Email" description="Alerts to your account email" checked={channels.email} onCheckedChange={(v) => setChannels((p) => ({ ...p, email: v }))} />
          <ToggleRow label="Telegram Bot" description="Instant bot push messages" checked={channels.telegram} onCheckedChange={(v) => setChannels((p) => ({ ...p, telegram: v }))} />
          <ToggleRow label="Browser Push" description="Desktop notification popup" checked={channels.browser} onCheckedChange={requestBrowserPermission} />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end pt-1">
          <div>
            <Label className="block whitespace-nowrap">Alert Email Override</Label>
            <Input value={emailAddr} onChange={(e) => setEmailAddr(e.target.value)} placeholder="Account email" className="mt-1.5 text-xs" />
          </div>
          <div>
            <Label className="block whitespace-nowrap">Telegram Bot Token</Label>
            <Input
              type="password"
              value={tgToken}
              onChange={(e) => setTgToken(e.target.value)}
              placeholder={notifications?.telegram_bot_token_masked || "BotFather token"}
              className="mt-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <Label className="block whitespace-nowrap">Telegram Chat ID</Label>
            <Input value={tgChatId} onChange={(e) => setTgChatId(e.target.value)} placeholder="e.g. 123456789" className="mt-1.5 font-mono text-xs" />
          </div>
        </div>
      </div>

      {/* Individual event toggles */}
      <div className="space-y-2.5 pt-2 border-t border-border/60">
        <div className="text-xs uppercase tracking-wider text-muted-foreground">Event Triggers</div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {EVENT_LABELS.map(([key, label, desc]) => (
            <ToggleRow
              key={key}
              label={label}
              description={desc}
              checked={Boolean(events[key])}
              onCheckedChange={(v) => setEvents((p) => ({ ...p, [key]: v }))}
              testId={`notif-toggle-${key}`}
            />
          ))}
        </div>
      </div>

      <div className="flex flex-wrap justify-between gap-2 pt-2 border-t border-border/60">
        <Button variant="outline" size="sm" onClick={sendTest} disabled={testing}>
          {testing ? <><Spinner className="mr-1.5" /> Sending…</> : <><Send className="h-3.5 w-3.5 mr-1.5" /> Send Test Alert</>}
        </Button>
        <Button onClick={save} disabled={saving} data-testid="save-notifications-btn">
          {saving ? <><Spinner className="mr-2" /> Saving…</> : "Save Notification Settings"}
        </Button>
      </div>
    </SectionCard>
  );
}
