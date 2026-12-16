"use client";

import { useEffect, useState, useCallback } from "react";
import { Download, FolderOpen, Check, X, AlertTriangle } from "lucide-react";
import {
  API_BASE_URL,
  GeneratedClip,
  getGeneratedClips,
  openClipFolder,
  submitClipFeedback,
  updateClipQuality,
} from "@/lib/api";

const FEEDBACK_REASONS = [
  "Excellent",
  "Good",
  "Average",
  "Bad",
  "Wrong moment",
  "Wrong beginning",
  "Wrong ending",
  "Bad subtitles",
  "Bad crop",
  "Bad music",
  "Too many effects",
  "Not cinematic enough",
  "Duplicate content",
];

export default function GeneratedPage() {
  const [clips, setClips] = useState<GeneratedClip[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await getGeneratedClips();
      setClips(res.clips);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load clips");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleQuality(id: number, status: "approved" | "rejected") {
    try {
      await updateClipQuality(id, status);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update quality");
    }
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Generated Videos
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          Review rendered 9:16 watermark-free MP4 exports, captions, and
          metadata before publishing.
        </p>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <div className="space-y-3">
        {clips.map((c) => (
          <div
            key={c.id}
            className="p-5 bg-[#161616] border border-[#262626] space-y-3"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="text-base font-medium text-white">{c.title}</div>
                <div className="text-xs font-mono text-[#A1A1AA] mt-1">
                  {c.resolution ?? "1080x1920"} · {c.duration_seconds ?? "—"}s ·{" "}
                  {c.created_at} ·{" "}
                  <span
                    className={
                      c.quality_status === "approved"
                        ? "text-emerald-400"
                        : c.quality_status === "rejected"
                        ? "text-[#EF4444]"
                        : "text-amber-400"
                    }
                  >
                    {c.quality_status}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <a
                  href={`${API_BASE_URL}/clips/${c.id}/download`}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download MP4</span>
                </a>
                <button
                  type="button"
                  onClick={() => void openClipFolder(c.id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#262626] bg-[#111111] hover:bg-[#1C1C21] text-white cursor-pointer"
                >
                  <FolderOpen className="w-3.5 h-3.5" />
                  <span>Open Folder</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleQuality(c.id, "approved")}
                  className="flex items-center gap-1 px-2.5 py-1.5 text-xs border border-emerald-700 text-emerald-300 cursor-pointer"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>Approve</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleQuality(c.id, "rejected")}
                  className="flex items-center gap-1 px-2.5 py-1.5 text-xs border border-[#262626] text-[#FCA5A5] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                  <span>Reject</span>
                </button>
                <select
                  defaultValue=""
                  onChange={(e) => {
                    if (!e.target.value) return;
                    void submitClipFeedback(c.id, { rating_label: e.target.value }).then(load);
                  }}
                  className="px-2 py-1.5 text-xs bg-[#111111] border border-[#262626] text-[#F5F3EF]"
                >
                  <option value="">Feedback...</option>
                  {FEEDBACK_REASONS.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {c.quality_warning && (
              <div className="p-2.5 border border-amber-700/50 bg-amber-950/30 text-xs text-amber-200 flex items-center gap-2">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                <span>{c.quality_warning}</span>
              </div>
            )}

            {c.captions?.engaging_caption && (
              <div className="p-3 bg-[#111111] border border-[#262626] text-xs space-y-1">
                <div className="text-[#F5F3EF] whitespace-pre-line">
                  {c.captions.engaging_caption}
                </div>
                {c.captions.hashtags && (
                  <div className="font-mono text-[#71717A]">
                    {c.captions.hashtags.join(" ")}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        {clips.length === 0 && (
          <div className="p-6 bg-[#161616] border border-[#262626] text-sm text-[#71717A]">
            No generated clips yet. Use Clip Editor or Automation to render a
            video.
          </div>
        )}
      </div>
    </div>
  );
}
