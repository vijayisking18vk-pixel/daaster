"use client";

import { useEffect, useState, useCallback } from "react";
import { RefreshCw } from "lucide-react";
import { Sidebar } from "./Sidebar";
import { getHealth, HealthResponse } from "@/lib/api";

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const checkHealth = useCallback(async () => {
    setChecking(true);
    try {
      const data = await getHealth();
      setHealth(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backend unreachable");
      setHealth(null);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  return (
    <div className="min-h-screen flex bg-[#111111] text-[#F4F4F5]">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 px-6 border-b border-[#262626] bg-[#111111] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
              Local Workstation
            </span>
          </div>

          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2 text-xs font-mono px-2.5 py-1 border border-[#262626] bg-[#161616]">
              <span
                className={`h-2 w-2 rounded-full ${
                  health ? "bg-emerald-500" : "bg-[#FF86BE]"
                }`}
              />
              <span>
                {health
                  ? `API OK · RAM ${health.memory.available_gb} GB free`
                  : error
                  ? "API Offline"
                  : "Checking..."}
              </span>
            </div>

            <button
              type="button"
              onClick={() => void checkHealth()}
              disabled={checking}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#262626] bg-[#161616] hover:bg-[#1C1C21] text-[#F5F3EF] disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${checking ? "animate-spin" : ""}`} />
              <span>Check Health</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
