"use client";

import { useEffect, useState, useCallback } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  HardDrive,
  RefreshCw,
} from "lucide-react";
import {
  getHealth,
  getOverview,
  HealthResponse,
  OverviewResponse,
} from "@/lib/api";

export default function DashboardPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [h, o] = await Promise.all([getHealth(), getOverview()]);
      setHealth(h);
      setOverview(o);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to connect to backend"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const metrics = [
    {
      label: "Discovered Candidates",
      value: overview ? String(overview.discovered_candidates) : "—",
    },
    {
      label: "Approved Sources",
      value: overview ? String(overview.approved_sources) : "—",
    },
    {
      label: "Videos Analysed",
      value: overview ? String(overview.videos_analysed) : "—",
    },
    {
      label: "Clips Generated",
      value: overview ? String(overview.clips_generated) : "—",
    },
    {
      label: "Daily Production",
      value: overview
        ? `${overview.daily_production_count} / ${overview.daily_target}`
        : "—",
    },
    {
      label: "Processing Queue",
      value: overview ? String(overview.queued_jobs) : "—",
    },
    {
      label: "Failed Jobs",
      value: overview ? String(overview.failed_jobs) : "—",
      accent: (overview?.failed_jobs ?? 0) > 0,
    },
  ];

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="flex items-center justify-between border-b border-[#262626] pb-4">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-white">
            Production Overview
          </h1>
          <p className="text-sm text-[#A1A1AA] mt-1">
            Real-time pipeline metrics and local workstation diagnostics.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadData()}
          disabled={loading}
          className="flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>Refresh Status</span>
        </button>
      </div>

      {error && (
        <div className="p-4 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5] flex items-center gap-3">
          <AlertTriangle className="w-4 h-4 shrink-0 text-[#FF86BE]" />
          <span>
            Backend connection error: {error}. Ensure FastAPI is running on{" "}
            <code className="font-mono">http://localhost:8000</code>.
          </span>
        </div>
      )}

      <section>
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A] mb-3">
          Pipeline Metrics
        </h2>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
          {metrics.map((m) => (
            <div
              key={m.label}
              className="p-4 bg-[#161616] border border-[#262626]"
            >
              <div className="text-xs text-[#A1A1AA]">{m.label}</div>
              <div
                className={`text-2xl font-mono font-semibold mt-2 ${
                  m.accent ? "text-[#EF4444]" : "text-white"
                }`}
              >
                {m.value}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-5 bg-[#161616] border border-[#262626] space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-white flex items-center gap-2">
              <Cpu className="w-4 h-4 text-[#FF86BE]" />
              <span>System &amp; Tooling</span>
            </h2>
            <span className="text-xs font-mono text-[#71717A]">
              {health?.service ?? "Offline"}
            </span>
          </div>

          <div className="space-y-2.5 text-sm">
            <StatusRow
              label="System Memory"
              value={
                health
                  ? `${health.memory.available_gb} GB free / ${health.memory.total_gb} GB (${health.memory.used_percent}% used)`
                  : "Unavailable"
              }
              ok={Boolean(health)}
            />
            <StatusRow
              label="FFmpeg"
              value={
                health?.tools.ffmpeg_installed
                  ? "Installed"
                  : "Not found on PATH (required for Phase 5)"
              }
              ok={Boolean(health?.tools.ffmpeg_installed)}
            />
            <StatusRow
              label="FFprobe"
              value={
                health?.tools.ffprobe_installed
                  ? "Installed"
                  : "Not found on PATH (required for Phase 3)"
              }
              ok={Boolean(health?.tools.ffprobe_installed)}
            />
            <StatusRow
              label="Local Directories"
              value={health?.directories_ready ? "Ready" : "Pending"}
              ok={Boolean(health?.directories_ready)}
            />
          </div>
        </div>

        <div className="p-5 bg-[#161616] border border-[#262626] space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-white flex items-center gap-2">
              <Database className="w-4 h-4 text-[#FF86BE]" />
              <span>Integrations &amp; Storage</span>
            </h2>
            <span className="text-xs font-mono text-[#71717A]">
              {health?.config.database_mode ?? "—"}
            </span>
          </div>

          <div className="space-y-2.5 text-sm">
            <StatusRow
              label="Google Gemini API"
              value={
                health?.config.gemini_configured
                  ? "Key configured (backend)"
                  : "Not configured"
              }
              ok={Boolean(health?.config.gemini_configured)}
            />
            <StatusRow
              label="YouTube Data API v3"
              value={
                health?.config.youtube_configured
                  ? "Key configured (backend)"
                  : "Not configured"
              }
              ok={Boolean(health?.config.youtube_configured)}
            />
            <StatusRow
              label="Supabase PostgreSQL"
              value={
                health?.config.supabase_configured
                  ? "Connected"
                  : "SQLite local fallback active"
              }
              ok={true}
            />
            <StatusRow
              label="Concurrency Limit"
              value="1 job at a time (8 GB RAM safe mode)"
              ok={true}
            />
          </div>
        </div>
      </section>

      <section className="p-4 bg-[#111111] border border-[#262626] flex items-center justify-between text-xs text-[#A1A1AA]">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-[#FF86BE]" />
          <span>
            Phase 1 Foundation active. Discovery, Library, Analysis, Editor, and
            Automation modules will be enabled sequentially.
          </span>
        </div>
        <div className="flex items-center gap-1.5 font-mono text-[#71717A]">
          <HardDrive className="w-3.5 h-3.5" />
          <span>Local-first</span>
        </div>
      </section>
    </div>
  );
}

function StatusRow({
  label,
  value,
  ok,
}: {
  label: string;
  value: string;
  ok: boolean;
}) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-[#262626]/60 last:border-b-0">
      <span className="text-[#A1A1AA]">{label}</span>
      <span className="flex items-center gap-2 font-mono text-xs text-[#F5F3EF]">
        <CheckCircle2
          className={`w-3.5 h-3.5 ${
            ok ? "text-emerald-500" : "text-amber-500"
          }`}
        />
        <span>{value}</span>
      </span>
    </div>
  );
}
