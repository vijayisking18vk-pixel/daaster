"use client";

import { useEffect, useState } from "react";
import { Save, CheckCircle2, AlertTriangle, Zap } from "lucide-react";
import { getSettings, updateSettings, testGeminiConnection, SettingsResponse } from "@/lib/api";

export default function SettingsPage() {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [geminiModel, setGeminiModel] = useState("");
  const [transcriptionModel, setTranscriptionModel] = useState<"base" | "small">(
    "base"
  );
  const [clipDuration, setClipDuration] = useState(30);
  const [dailyTarget, setDailyTarget] = useState(2);
  const [saving, setSaving] = useState(false);
  const [testingGemini, setTestingGemini] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getSettings()
      .then((data) => {
        setSettings(data);
        setGeminiModel(data.gemini_model);
        setTranscriptionModel(data.transcription_model);
        setClipDuration(data.clip_duration);
        setDailyTarget(data.daily_target);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      });
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const updated = await updateSettings({
        gemini_model: geminiModel,
        transcription_model: transcriptionModel,
        clip_duration: clipDuration,
        daily_target: dailyTarget,
      });
      setSettings(updated);
      setMessage("Settings updated for active backend session.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update settings");
    } finally {
      setSaving(false);
    }
  }

  async function handleTestGemini() {
    setTestingGemini(true);
    setMessage(null);
    setError(null);
    try {
      const res = await testGeminiConnection();
      setMessage(
        `Gemini API connected (${res.model}) — Tokens used: ${res.usage.total_tokens} (prompt ${res.usage.prompt_tokens}, output ${res.usage.output_tokens}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gemini connection test failed");
    } finally {
      setTestingGemini(false);
    }
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Settings
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          API configuration status, local storage directories, and processing
          parameters. Secrets remain exclusively in backend environment files.
        </p>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[#FF86BE]" />
          <span>{error}</span>
        </div>
      )}

      {message && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>{message}</span>
        </div>
      )}

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          API Configuration Status
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
          <StatusPill
            name="Google Gemini"
            configured={Boolean(settings?.gemini_configured)}
          />
          <StatusPill
            name="YouTube Data v3"
            configured={Boolean(settings?.youtube_configured)}
          />
          <StatusPill
            name="Supabase"
            configured={Boolean(settings?.supabase_configured)}
            fallbackLabel="SQLite Fallback"
          />
        </div>
        <div className="pt-1 flex justify-end">
          <button
            type="button"
            disabled={testingGemini || !settings?.gemini_configured}
            onClick={() => void handleTestGemini()}
            className="flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-50 cursor-pointer"
          >
            <Zap className="w-3.5 h-3.5" />
            <span>{testingGemini ? "Testing Gemini..." : "Test Gemini Connection"}</span>
          </button>
        </div>
      </section>

      <form
        onSubmit={handleSave}
        className="p-5 bg-[#161616] border border-[#262626] space-y-4"
      >
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Runtime Processing Configuration
        </h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="block space-y-1.5">
            <span className="text-xs text-[#A1A1AA]">Gemini Model</span>
            <input
              type="text"
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              className="w-full px-3 py-2 text-sm font-mono bg-[#111111] border border-[#262626] text-white focus:outline-none focus:border-[#FF86BE]"
            />
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs text-[#A1A1AA]">
              Faster-Whisper Model (CPU INT8)
            </span>
            <select
              value={transcriptionModel}
              onChange={(e) =>
                setTranscriptionModel(e.target.value as "base" | "small")
              }
              className="w-full px-3 py-2 text-sm font-mono bg-[#111111] border border-[#262626] text-white focus:outline-none focus:border-[#FF86BE]"
            >
              <option value="base">base (recommended for 8 GB RAM)</option>
              <option value="small">small (higher accuracy, more RAM)</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs text-[#A1A1AA]">
              Target Clip Duration (seconds)
            </span>
            <input
              type="number"
              min={15}
              max={60}
              value={clipDuration}
              onChange={(e) => setClipDuration(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm font-mono bg-[#111111] border border-[#262626] text-white focus:outline-none focus:border-[#FF86BE]"
            />
          </label>

          <label className="block space-y-1.5">
            <span className="text-xs text-[#A1A1AA]">
              Daily Production Target
            </span>
            <input
              type="number"
              min={1}
              max={10}
              value={dailyTarget}
              onChange={(e) => setDailyTarget(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm font-mono bg-[#111111] border border-[#262626] text-white focus:outline-none focus:border-[#FF86BE]"
            />
          </label>
        </div>

        <div className="pt-2 flex justify-end">
          <button
            type="submit"
            disabled={saving || !settings}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium disabled:opacity-50 cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{saving ? "Saving..." : "Save Settings"}</span>
          </button>
        </div>
      </form>

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Local Storage Directories
        </h2>
        <div className="space-y-2 text-xs font-mono">
          <DirRow label="Data" value={settings?.data_dir} />
          <DirRow label="Media" value={settings?.media_dir} />
          <DirRow label="Music" value={settings?.music_dir} />
          <DirRow label="Output" value={settings?.output_dir} />
        </div>
      </section>
    </div>
  );
}

function StatusPill({
  name,
  configured,
  fallbackLabel,
}: {
  name: string;
  configured: boolean;
  fallbackLabel?: string;
}) {
  return (
    <div className="p-3 bg-[#111111] border border-[#262626] flex items-center justify-between">
      <span className="text-[#D4D4D8]">{name}</span>
      <span
        className={`text-xs font-mono ${
          configured ? "text-emerald-400" : "text-[#A1A1AA]"
        }`}
      >
        {configured ? "Configured" : fallbackLabel ?? "Missing"}
      </span>
    </div>
  );
}

function DirRow({ label, value }: { label: string; value?: string }) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-[#262626]/60 last:border-b-0">
      <span className="text-[#A1A1AA]">{label}</span>
      <span className="text-[#F5F3EF]">{value ?? "—"}</span>
    </div>
  );
}
