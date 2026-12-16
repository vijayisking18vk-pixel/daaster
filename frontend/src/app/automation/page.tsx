"use client";

import { useEffect, useState, useCallback } from "react";
import { Play, Pause, RotateCw } from "lucide-react";
import {
  AutomationStatus,
  getAutomationStatus,
  pauseAutomation,
  resumeAutomation,
  runAutomationNow,
} from "@/lib/api";

export default function AutomationPage() {
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await getAutomationStatus();
      setStatus(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load status");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRunNow() {
    setRunning(true);
    setMsg(null);
    setError(null);
    try {
      const res = await runAutomationNow();
      setMsg(
        res.message ||
          `Run status: ${res.status}${res.output_file ? ` -> ${res.output_file}` : ""}`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Automation run failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="border-b border-[#262626] pb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-white">
            Automation
          </h1>
          <p className="text-sm text-[#A1A1AA] mt-1">
            Sequential daily production (target: 2 videos/day at 10:00 AM and
            6:00 PM via Windows Task Scheduler).
          </p>
        </div>

        <div className="flex items-center gap-2">
          {status?.paused ? (
            <button
              type="button"
              onClick={() => void resumeAutomation().then(load)}
              className="flex items-center gap-1.5 px-3.5 py-2 text-xs border border-emerald-700 text-emerald-300 cursor-pointer"
            >
              <Play className="w-3.5 h-3.5" />
              <span>Resume</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void pauseAutomation().then(load)}
              className="flex items-center gap-1.5 px-3.5 py-2 text-xs border border-[#262626] bg-[#161616] text-[#F5F3EF] cursor-pointer"
            >
              <Pause className="w-3.5 h-3.5" />
              <span>Pause</span>
            </button>
          )}
          <button
            type="button"
            disabled={running}
            onClick={() => void handleRunNow()}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium disabled:opacity-50 cursor-pointer"
          >
            <RotateCw className={`w-3.5 h-3.5 ${running ? "animate-spin" : ""}`} />
            <span>{running ? "Running Cycle..." : "Run Now"}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}
      {msg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard
          label="Daily Production"
          value={
            status
              ? `${status.daily_production_count} / ${status.daily_target}`
              : "—"
          }
        />
        <StatCard
          label="Schedule"
          value={
            status
              ? `${status.schedule_morning} & ${status.schedule_evening}`
              : "—"
          }
        />
        <StatCard
          label="State"
          value={status ? (status.paused ? "Paused" : "Active") : "—"}
        />
        <StatCard label="Last Status" value={status?.last_status ?? "idle"} />
      </div>

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-2">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Windows Task Scheduler Setup
        </h2>
        <p className="text-xs text-[#A1A1AA]">
          Register the 10:00 AM and 6:00 PM sequential production tasks in
          PowerShell:
        </p>
        <pre className="p-3 bg-[#111111] border border-[#262626] text-xs font-mono text-[#F5F3EF] overflow-x-auto">
          powershell -ExecutionPolicy Bypass -File c:\Users\HP\Desktop\DAASTER\config\setup_task_scheduler.ps1
        </pre>
      </section>

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Activity Logs
        </h2>
        <div className="max-h-72 overflow-y-auto space-y-1.5 font-mono text-xs">
          {status?.logs.map((l) => (
            <div
              key={l.id}
              className="p-2 bg-[#111111] border border-[#262626] flex items-start justify-between gap-4"
            >
              <div>
                <span className="text-[#FF86BE]">[{l.module}]</span>{" "}
                <span className="text-[#F5F3EF]">{l.message}</span>
              </div>
              <span className="text-[#71717A] shrink-0">{l.created_at}</span>
            </div>
          ))}
          {(!status || status.logs.length === 0) && (
            <div className="text-[#71717A]">No activity logged yet.</div>
          )}
        </div>
      </section>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="p-4 bg-[#161616] border border-[#262626]">
      <div className="text-xs text-[#A1A1AA]">{label}</div>
      <div className="text-lg font-mono font-semibold text-white mt-1">
        {value}
      </div>
    </div>
  );
}
