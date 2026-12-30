import React from "react";
import { Link } from "react-router-dom";
import { ShieldAlert, ArrowLeft } from "lucide-react";
import { RequireAuth } from "@/components/RequireAuth";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";

function AdminGate({ children }) {
  const { user } = useAuth();
  if (!user?.is_admin) {
    return (
      <div className="min-h-[70vh] flex items-center justify-center p-6" data-testid="admin-forbidden">
        <div className="max-w-md w-full rounded-2xl border border-[hsl(var(--down))]/40 bg-card p-8 text-center space-y-4">
          <div className="mx-auto h-12 w-12 rounded-xl bg-[hsl(var(--down))]/10 border border-[hsl(var(--down))]/30 flex items-center justify-center">
            <ShieldAlert className="h-6 w-6 text-[hsl(var(--down))]" />
          </div>
          <h1 className="font-display font-semibold text-xl">Administrator Access Denied</h1>
          <p className="text-sm text-muted-foreground leading-relaxed">
            This console is restricted exclusively to the authorized SignalForge owner account. All unauthorized requests are logged and rejected by the server (HTTP 403).
          </p>
          <Link to="/dashboard">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-4 w-4 mr-1.5" /> Return to Dashboard
            </Button>
          </Link>
        </div>
      </div>
    );
  }
  return children;
}

export function RequireAdmin({ children }) {
  return (
    <RequireAuth>
      <AdminGate>{children}</AdminGate>
    </RequireAuth>
  );
}
