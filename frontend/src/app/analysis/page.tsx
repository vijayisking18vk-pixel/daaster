"use client";

import { useEffect, useState, useCallback } from "react";
import { Sparkles, Mic, Check, X, Cpu } from "lucide-react";
import {
  ClipCandidate,
  getAnalysis,
  getMediaList,
  runFullVideoAnalysis,
  selectClipsWithMode,
  SourceMedia,
  transcribeMedia,
  TranscriptSegment,
  updateClipCandidate,
} from "@/lib/api";
import { ProgressBanner } from "@/components/ProgressBanner";

export default function AnalysisPage() {
  const [mediaList, setMediaList] = useState<SourceMedia[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [language, setLanguage] = useState<string | null>(null);
  const [clips, setClips] = useState<ClipCandidate[]>([]);
  const [durationMode, setDurationMode] = useState("variable_ai");
  const [understandingMsg, setUnderstandingMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAnalysis = useCallback(async (id: number) => {
    try {
      const res = await getAnalysis(id);
      setSegments(res.transcript?.segments ?? []);
      setLanguage(res.transcript?.language ?? null);
      setClips(res.clips);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analysis");
    }
  }, []);

  useEffect(() => {
    getMediaList()
      .then((res) => {
        const approved = res.media.filter((m) => m.rights_status === "approved");
        setMediaList(approved);
        if (approved.length > 0) {
          setSelectedId(approved[0].id);
          void loadAnalysis(approved[0].id);
        }
      })
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load media")
      );
  }, [loadAnalysis]);

  async function handleTranscribe() {
    if (!selectedId) return;
    const tid = `tr_${Date.now()}`;
    setActiveTaskId(tid);
    setBusy("Transcribing audio (Faster-Whisper CPU INT8)...");
    setError(null);
    try {
      await transcribeMedia(selectedId, undefined, tid);
      await loadAnalysis(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transcription failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleFullUnderstand() {
    if (!selectedId) return;
    setBusy("Running full-video scene, audio & frame understanding...");
    setError(null);
    try {
      const res = await runFullVideoAnalysis(selectedId);
      setUnderstandingMsg(res.context_summary);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Full video understanding failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleSelectClips() {
    if (!selectedId) return;
    const tid = `hl_${Date.now()}`;
    setActiveTaskId(tid);
    setBusy("Analysing full video & transcript with Google Gemini...");
    setError(null);
    try {
      await selectClipsWithMode(selectedId, durationMode, tid);
      await loadAnalysis(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gemini analysis failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleClipUpdate(
    clipId: number,
    patch: Partial<{ start_time: number; end_time: number; status: string }>
  ) {
    if (!selectedId) return;
    try {
      await updateClipCandidate(clipId, patch);
      await loadAnalysis(selectedId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update clip");
    }
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          AI Analysis
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          CPU INT8 Faster-Whisper transcription and Google Gemini content-driven
          moment selection (8–60s).
        </p>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}
      <ProgressBanner taskId={activeTaskId} active={Boolean(busy)} />

      <div className="p-4 bg-[#161616] border border-[#262626] flex flex-wrap items-center justify-between gap-4">
        <select
          value={selectedId ?? ""}
          onChange={(e) => {
            const id = Number(e.target.value);
            setSelectedId(id);
            void loadAnalysis(id);
          }}
          className="px-3 py-2 text-sm bg-[#111111] border border-[#262626] text-white min-w-[260px]"
        >
          {mediaList.map((m) => (
            <option key={m.id} value={m.id}>
              #{m.id} · {m.file_name} ({m.duration_seconds ?? "?"}s)
            </option>
          ))}
          {mediaList.length === 0 && <option value="">No approved media</option>}
        </select>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={durationMode}
            onChange={(e) => setDurationMode(e.target.value)}
            className="px-2.5 py-2 text-xs bg-[#111111] border border-[#262626] text-white"
          >
            <option value="variable_ai">AI Content-Driven (8–60s)</option>
            <option value="preferred_30">27–33s (Preferred)</option>
            <option value="exact_30">~30s (Strict)</option>
            <option value="20_30">20–30s</option>
            <option value="30_45">30–45s</option>
          </select>
          <button
            type="button"
            disabled={!selectedId || Boolean(busy)}
            onClick={() => void handleTranscribe()}
            className="flex items-center gap-2 px-3.5 py-2 text-xs border border-[#262626] bg-[#111111] hover:bg-[#1C1C21] text-white disabled:opacity-50 cursor-pointer"
          >
            <Mic className="w-3.5 h-3.5" />
            <span>Transcribe</span>
          </button>
          <button
            type="button"
            disabled={!selectedId || Boolean(busy)}
            onClick={() => void handleFullUnderstand()}
            className="flex items-center gap-2 px-3.5 py-2 text-xs border border-[#262626] bg-[#111111] hover:bg-[#1C1C21] text-white disabled:opacity-50 cursor-pointer"
          >
            <Cpu className="w-3.5 h-3.5" />
            <span>Full Video Analysis</span>
          </button>
          <button
            type="button"
            disabled={!selectedId || segments.length === 0 || Boolean(busy)}
            onClick={() => void handleSelectClips()}
            className="flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-50 cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Detect Highlights</span>
          </button>
        </div>
      </div>
      {understandingMsg && (
        <div className="p-3 border border-[#262626] bg-[#161616] text-xs font-mono text-[#F5F3EF]">
          {understandingMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="p-4 bg-[#161616] border border-[#262626] space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
              Transcript {language ? `(${language})` : ""}
            </h2>
            <span className="text-xs font-mono text-[#71717A]">
              {segments.length} segments
            </span>
          </div>
          <div className="max-h-96 overflow-y-auto space-y-2 pr-1">
            {segments.map((s, i) => (
              <div
                key={i}
                className="p-2.5 bg-[#111111] border border-[#262626] text-xs space-y-1"
              >
                <div className="font-mono text-[#71717A]">
                  {s.start.toFixed(2)}s → {s.end.toFixed(2)}s
                </div>
                <div className="text-[#F5F3EF]">{s.text}</div>
              </div>
            ))}
            {segments.length === 0 && (
              <div className="text-sm text-[#71717A]">
                No transcript yet. Click Transcribe Audio.
              </div>
            )}
          </div>
        </section>

        <section className="p-4 bg-[#161616] border border-[#262626] space-y-3">
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
            Gemini Recommended Moments ({clips.length})
          </h2>
          <div className="max-h-96 overflow-y-auto space-y-3 pr-1">
            {clips.map((c) => (
              <div
                key={c.id}
                className="p-3 bg-[#111111] border border-[#262626] space-y-2 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white">{c.title}</span>
                  <span className="font-mono text-amber-400">
                    Score {c.quality_score}/10
                  </span>
                </div>
                <div className="text-[#A1A1AA]">{c.reason_for_selection}</div>
                <div className="p-2 bg-[#161616] border border-[#262626] text-[#D4D4D8] italic">
                  &ldquo;{c.transcript_excerpt}&rdquo;
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-2 font-mono">
                    <span>Start:</span>
                    <input
                      type="number"
                      step="0.5"
                      defaultValue={c.start_time}
                      onBlur={(e) =>
                        void handleClipUpdate(c.id, {
                          start_time: Number(e.target.value),
                        })
                      }
                      className="w-20 px-2 py-1 bg-[#161616] border border-[#262626] text-white"
                    />
                    <span>End:</span>
                    <input
                      type="number"
                      step="0.5"
                      defaultValue={c.end_time}
                      onBlur={(e) =>
                        void handleClipUpdate(c.id, {
                          end_time: Number(e.target.value),
                        })
                      }
                      className="w-20 px-2 py-1 bg-[#161616] border border-[#262626] text-white"
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleClipUpdate(c.id, { status: "approved" })}
                      className={`px-2 py-1 border cursor-pointer ${
                        c.status === "approved"
                          ? "border-emerald-600 bg-emerald-950/40 text-emerald-300"
                          : "border-[#262626] text-[#A1A1AA]"
                      }`}
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleClipUpdate(c.id, { status: "rejected" })}
                      className={`px-2 py-1 border cursor-pointer ${
                        c.status === "rejected"
                          ? "border-[#FF86BE] bg-[#FF86BE]/20 text-[#FCA5A5]"
                          : "border-[#262626] text-[#A1A1AA]"
                      }`}
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
            {clips.length === 0 && (
              <div className="text-sm text-[#71717A]">
                No clip candidates yet. Run Select Clips with Gemini after
                transcription.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
