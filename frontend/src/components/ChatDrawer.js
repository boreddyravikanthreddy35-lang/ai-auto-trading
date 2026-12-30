import React, { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Send, MessageCircle, Sparkles, Trash2, Copy, Globe2 } from "lucide-react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger, SheetDescription,
} from "@/components/ui/sheet";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";

const DEFAULT_SIGNAL_QUESTIONS = [
  "Why did you choose this action? Explain clearly.",
  "What if the market drops 5% — what should I do?",
  "Explain this signal like I'm a beginner.",
  "Analyze bull case vs bear case and biggest risk.",
];

const DEFAULT_MARKET_QUESTIONS = [
  "What's today's crypto market & how is it growing?",
  "Which coins lead today and why?",
  "Compare BTC vs ETH vs SOL risk right now.",
  "Should I enter now or wait? Give a step-by-step plan.",
];

const FALLBACK_MODELS = [
  { key: "gemini", display_name: "Gemini 2.5 Pro", mode_label: "LIVE LLM" },
  { key: "gemini_flash", display_name: "Gemini 2.5 Flash", mode_label: "LIVE LLM" },
  { key: "gemini_next", display_name: "Gemini 3.1 Pro", mode_label: "LIVE LLM" },
  { key: "gemma_quant", display_name: "Gemma 4 31B", mode_label: "LIVE LLM" },
  { key: "claude", display_name: "Claude Sonnet 4.5", mode_label: "FALLBACK → GEMINI" },
  { key: "openai", display_name: "GPT-4.1", mode_label: "FALLBACK → GEMINI" },
  { key: "deepseek", display_name: "DeepSeek R1", mode_label: "FALLBACK → GEMINI" },
  { key: "quant_analyst", display_name: "Offline Quick Analyst", mode_label: "OFFLINE" },
];

// Clean markdown-lite renderer (bold, bullets, line breaks — no raw `**` clutter)
function FormattedText({ text }) {
  const lines = String(text || "").split("\n");
  const renderInline = (str) => {
    const parts = str.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((p, idx) => {
      if (p.startsWith("**") && p.endsWith("**")) {
        return <strong key={idx} className="text-foreground font-semibold">{p.slice(2, -2)}</strong>;
      }
      if (p.startsWith("`") && p.endsWith("`")) {
        return <code key={idx} className="font-mono text-[12px] bg-background/70 px-1 py-0.5 rounded">{p.slice(1, -1)}</code>;
      }
      return <React.Fragment key={idx}>{p}</React.Fragment>;
    });
  };
  return (
    <div className="space-y-1.5 leading-relaxed">
      {lines.map((rawLine, i) => {
        const line = rawLine.trim();
        if (!line) return <div key={i} className="h-1" />;
        if (line.startsWith("### ") || line.startsWith("## ")) {
          return <div key={i} className="font-semibold text-primary text-xs uppercase tracking-wider pt-1">{renderInline(line.replace(/^#+\s*/, ""))}</div>;
        }
        if (line.startsWith("- ") || line.startsWith("* ") || line.startsWith("• ")) {
          return (
            <div key={i} className="flex items-start gap-2 pl-1">
              <span className="text-primary mt-0.5 shrink-0">•</span>
              <span>{renderInline(line.replace(/^[-*•]\s+/, ""))}</span>
            </div>
          );
        }
        return <p key={i}>{renderInline(line)}</p>;
      })}
    </div>
  );
}

export function ChatDrawer({
  signalId = "market",
  mode,
  defaultOpen = false,
  triggerLabel = "Ask AI Analyst",
  triggerVariant = "outline",
}) {
  const isMarket = mode === "market" || !signalId || signalId === "market" || signalId === "global-market";
  const effectiveId = isMarket ? "global-market" : signalId;

  const [open, setOpen] = useState(defaultOpen);
  const [models, setModels] = useState(FALLBACK_MODELS);
  const [model, setModel] = useState("gemini");
  const [messages, setMessages] = useState([]);
  const [followUps, setFollowUps] = useState(isMarket ? DEFAULT_MARKET_QUESTIONS : DEFAULT_SIGNAL_QUESTIONS);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const listRef = useRef(null);

  const loadModelsAndHistory = async () => {
    try {
      const [mRes, hRes] = await Promise.all([
        api.get("/chat/models"),
        api.get(isMarket ? "/chat/market" : `/chat/${effectiveId}`),
      ]);
      if (Array.isArray(mRes.data?.models) && mRes.data.models.length) {
        setModels(mRes.data.models);
      }
      const hist = hRes.data?.conversation?.messages || [];
      setMessages(hist);
      const lastAst = [...hist].reverse().find((m) => m.role === "assistant" && m.suggested_questions?.length);
      if (lastAst) setFollowUps(lastAst.suggested_questions);
    } catch {
      /* unauthenticated / fresh conversation */
    }
  };

  useEffect(() => {
    if (open) loadModelsAndHistory();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, effectiveId]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [messages, busy]);

  const send = async (text) => {
    const content = (text ?? input).trim();
    if (!content || busy) return;
    setBusy(true);
    setMessages((m) => [...m, { role: "user", content, created_at: new Date().toISOString() }]);
    setInput("");
    try {
      const url = isMarket ? "/chat/market/message" : `/chat/${effectiveId}/message`;
      const { data } = await api.post(url, { signal_id: effectiveId, model, message: content });
      setMessages(data.messages || []);
      if (Array.isArray(data.suggested_questions) && data.suggested_questions.length) {
        setFollowUps(data.suggested_questions);
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "AI Analyst chat failed — please sign in if prompted");
    } finally {
      setBusy(false);
    }
  };

  const clearChat = async () => {
    try {
      await api.delete(`/chat/${isMarket ? "market" : effectiveId}`);
      setMessages([]);
      setFollowUps(isMarket ? DEFAULT_MARKET_QUESTIONS : DEFAULT_SIGNAL_QUESTIONS);
      toast.success("Conversation cleared");
    } catch {
      setMessages([]);
    }
  };

  const copyMsg = (txt) => {
    try {
      navigator.clipboard.writeText(txt);
      toast.success("Copied reply");
    } catch { /* no-op */ }
  };

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant={triggerVariant} size="sm" data-testid="chat-open-button">
          <MessageCircle className="h-4 w-4 mr-2" /> {triggerLabel}
        </Button>
      </SheetTrigger>
      <SheetContent
        side="right"
        className="w-full sm:max-w-lg h-dvh max-h-dvh flex flex-col p-0 overflow-hidden bg-card"
        data-testid="chat-drawer"
      >
        <SheetHeader className="px-5 py-4 border-b border-border shrink-0 space-y-2 text-left">
          <div className="flex items-center justify-between pr-6">
            <SheetTitle className="flex items-center gap-2 font-display text-base">
              <Sparkles className="h-4 w-4 text-primary" />
              <span>AI Analyst</span>
              <Badge variant="outline" className="text-[9px] font-mono border-primary/40 text-primary">
                <Globe2 className="h-2.5 w-2.5 mr-1" /> {isMarket ? "LIVE MARKET" : "SIGNAL + MARKET"}
              </Badge>
            </SheetTitle>
            {messages.length > 0 ? (
              <Button variant="ghost" size="sm" className="h-7 px-2 text-xs text-muted-foreground" onClick={clearChat} title="Clear chat">
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            ) : null}
          </div>
          <SheetDescription className="text-xs">
            Ask any trading doubt, today&apos;s market growth, bull vs bear view, risk sizing, or beginner explanations — grounded in live market data.
          </SheetDescription>
          <div className="flex items-center gap-2 pt-0.5">
            <span className="text-xs text-muted-foreground shrink-0">Model:</span>
            <Select value={model} onValueChange={setModel}>
              <SelectTrigger className="h-8 text-xs flex-1" data-testid="chat-model-select"><SelectValue /></SelectTrigger>
              <SelectContent>
                {models.map((m) => (
                  <SelectItem key={m.key} value={m.key} className="text-xs">
                    {m.display_name} [{m.mode_label}]
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {model === "quant_analyst" ? (
            <div className="text-[11px] text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10 border border-[hsl(var(--warning))]/30 rounded px-2.5 py-1.5">
              Offline Quick Analyst gives preset lookups only. Switch to <strong>Gemini 2.5 Pro</strong> or <strong>Gemini 2.5 Flash</strong> for full live AI conversations.
            </div>
          ) : null}
        </SheetHeader>

        {/* Scrollable Message Thread */}
        <div ref={listRef} className="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-4" data-testid="chat-messages">
          {messages.length === 0 ? (
            <div className="space-y-3 text-sm text-muted-foreground">
              <p className="text-xs leading-relaxed">
                Ask anything naturally — like chatting with an experienced trading mentor. Try a quick starter:
              </p>
              <div className="flex flex-wrap gap-1.5">
                {followUps.map((q) => (
                  <button
                    type="button"
                    key={q}
                    onClick={() => send(q)}
                    className="px-3 py-1.5 rounded-full text-xs border border-border bg-background/50 hover:border-primary/50 hover:text-foreground text-muted-foreground text-left transition-colors"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <AnimatePresence initial={false}>
              {messages.map((m, i) => (
                <motion.div
                  key={i}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.16 }}
                  className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-sm ${
                      m.role === "user"
                        ? "bg-primary text-primary-foreground rounded-br-sm"
                        : "bg-muted/70 border border-border/60 rounded-bl-sm"
                    }`}
                  >
                    {m.role === "assistant" ? (
                      <div className="flex items-center justify-between gap-2 mb-1.5">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-primary">
                            {m.model_display || m.model || "AI Analyst"}
                          </span>
                          {m.model_mode ? (
                            <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-background/70 text-muted-foreground">
                              {m.model_mode === "LIVE_LLM" ? "LIVE" : "DESK"}
                            </span>
                          ) : null}
                          {m.live_market_included ? (
                            <span className="text-[9px] font-mono text-[hsl(var(--up))]">+ Live Market</span>
                          ) : null}
                        </div>
                        <button
                          type="button"
                          onClick={() => copyMsg(m.content)}
                          className="text-muted-foreground hover:text-foreground"
                          aria-label="Copy reply"
                        >
                          <Copy className="h-3 w-3" />
                        </button>
                      </div>
                    ) : null}
                    {m.role === "assistant" ? (
                      <FormattedText text={m.content} />
                    ) : (
                      <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>
                    )}
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>
          )}
          {busy ? (
            <div className="flex justify-start">
              <div className="bg-muted/70 border border-border/60 rounded-2xl rounded-bl-sm px-3.5 py-2.5 flex items-center gap-2 text-xs text-muted-foreground">
                <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse" />
                <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse [animation-delay:150ms]" />
                <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse [animation-delay:300ms]" />
                <span className="ml-1">Analyzing live market &amp; reasoning…</span>
              </div>
            </div>
          ) : null}

          {/* Follow-up suggestion chips after replies */}
          {messages.length > 0 && !busy && followUps.length > 0 ? (
            <div className="pt-2 space-y-1.5">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Ask a follow-up</div>
              <div className="flex flex-wrap gap-1.5">
                {followUps.map((q) => (
                  <button
                    type="button"
                    key={q}
                    onClick={() => send(q)}
                    className="px-2.5 py-1 rounded-full text-[11px] border border-primary/30 bg-primary/5 hover:bg-primary/15 text-foreground/90 text-left transition-colors"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        {/* Pinned Composer */}
        <div className="border-t border-border p-3 flex items-end gap-2 shrink-0 bg-background/60">
          <Textarea
            data-testid="chat-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            placeholder={
              isMarket
                ? "Ask about today's market, coin comparisons, doubts…"
                : "Ask why BUY/HOLD/SELL, entry timing, risk, alternatives…"
            }
            className="min-h-[44px] max-h-36 resize-none text-sm"
            rows={1}
          />
          <Button size="icon" onClick={() => send()} disabled={busy || !input.trim()} data-testid="chat-send-button">
            <Send className="h-4 w-4" />
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}
