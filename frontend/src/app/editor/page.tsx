"use client";

import ClientPicker from "@/components/ClientPicker";
import ReferenceReel from "@/components/ReferenceReel";
import MultiSourcePicker from "@/components/MultiSourcePicker";
import MiniStudio from "@/components/MiniStudio";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  Play,
  Pause,
  Scissors,
  CheckCircle2,
  Sparkles,
  Captions,
  Sliders,
  Music as MusicIcon,
  FileText,
  Plus,
  SkipBack,
  SkipForward,
  Upload,
} from "lucide-react";
import {
  API_BASE_URL,
  ClipCandidate,
  getAnalysis,
  getMediaList,
  getMusicList,
  MusicTrack,
  SourceMedia,
  TranscriptSegment,
  startQuickEdit,
  getPictureArea,
  getQuickJob,
  quickFileUrl,
  QuickJob,
} from "@/lib/api";
import { RefPhotos } from "@/components/RefPhotos";
import { ProgressBanner } from "@/components/ProgressBanner";

const TEMPLATES = [
  { id: "cinematic", label: "Cinematic" },
  { id: "mass_moment", label: "Mass Moment" },
  { id: "vintage_archive", label: "Vintage Archive" },
  { id: "emotional", label: "Emotional" },
  { id: "interview", label: "Interview" },
  { id: "documentary", label: "Documentary" },
];

const SUBTITLE_STYLE_NAMES = [
  "Classic White",
  "Bold Yellow",
  "Cinematic White",
  "Red Emphasis",
  "Minimal Clean",
  "Karaoke Highlight",
  "Word-by-Word",
  "Editorial",
  "Vintage Subtitle",
  "Heavy Bold",
  "Two-Colour",
  "Documentary",
];

const COLOR_PRESETS = [
  { id: "cinematic_neutral", label: "Cinematic Neutral", filter: "contrast(1.06) saturate(1.04)" },
  { id: "warm_cinematic", label: "Warm Cinematic", filter: "contrast(1.08) saturate(1.08) sepia(0.12)" },
  { id: "cool_cinematic", label: "Cool Cinematic", filter: "contrast(1.08) saturate(0.95) hue-rotate(-6deg)" },
  { id: "dark_contrast", label: "Dark Contrast", filter: "contrast(1.15) saturate(0.9) brightness(0.95)" },
  { id: "natural_documentary", label: "Natural Documentary", filter: "contrast(1.02) saturate(1.0)" },
];

type InspectorTab = "transcript" | "captions" | "framing" | "audio";

function fmtTime(sec: number): string {
  const s = Math.max(0, sec);
  const m = Math.floor(s / 60);
  const rem = (s % 60).toFixed(1).padStart(4, "0");
  return `${String(m).padStart(2, "0")}:${rem}`;
}

export default function EditorPage() {
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const [mediaList, setMediaList] = useState<SourceMedia[]>([]);
  const [mediaId, setMediaId] = useState<number | null>(null);
  const [mediaDuration, setMediaDuration] = useState<number>(30);
  const [clips, setClips] = useState<ClipCandidate[]>([]);
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [musicList, setMusicList] = useState<MusicTrack[]>([]);

  const [selectedClipId, setSelectedClipId] = useState<number | null>(null);
  const [title, setTitle] = useState("DAASTER Clip");
  const [startTime, setStartTime] = useState(0);
  const [endTime, setEndTime] = useState(30);
  const [currentTime, setCurrentTime] = useState(0);
  const [playing, setPlaying] = useState(false);

  const [activeTab, setActiveTab] = useState<InspectorTab>("transcript");
  const [templateName, setTemplateName] = useState("cinematic");
  const [colorPreset, setColorPreset] = useState("cinematic_neutral");
  const [aspectRatio, setAspectRatio] = useState("9:16");
  const [cropMode, setCropMode] = useState<"smart_subject" | "manual">("smart_subject");
  const [subtitlePreset, setSubtitlePreset] = useState("Classic White");
  const [cropX, setCropX] = useState(0.5);
  const [musicId, setMusicId] = useState<string>("");
  const [musicVolume, setMusicVolume] = useState(0.12);

  const [subtitleFont, setSubtitleFont] = useState("TAU-Neythal Bold");
  const [subtitleColor, setSubtitleColor] = useState("#FFFFFF");
  const [subtitleHighlight, setSubtitleHighlight] = useState("#FACC15");
  const [subtitleSize, setSubtitleSize] = useState(58);
  const [subtitleMarginV, setSubtitleMarginV] = useState(280);
  const [subtitleMaxChars, setSubtitleMaxChars] = useState(28);

  const [fadeIn, setFadeIn] = useState(true);
  const [fadeOut, setFadeOut] = useState(true);
  const [vignette, setVignette] = useState(true);
  const [filmGrain, setFilmGrain] = useState(false);
  const [autoEditCuts, setAutoEditCuts] = useState(true);

  const [editStyle, setEditStyle] = useState<"mass" | "smooth" | "speech">("mass");
  const [editLength, setEditLength] = useState(30);
  const [withSubs, setWithSubs] = useState(true);
  const [sfxOn, setSfxOn] = useState(true);
  const [refReel, setRefReel] = useState<string | null>(null);
  const [keepWhole, setKeepWhole] = useState(false);
  const [clientId, setClientId] = useState<number | null>(null);
  const [mgMode, setMgMode] = useState<"auto" | "rich" | "off">("auto");
  const [showMulti, setShowMulti] = useState(false);
  const [aiMusic, setAiMusic] = useState<"auto" | "own" | "compose">("auto");
  const [instructions, setInstructions] = useState("");
  const [refIds, setRefIds] = useState<string[]>([]);
  const [pic, setPic] = useState<{ height: number; picture_height: number } | null>(null);
  const [showEdit, setShowEdit] = useState(true);
  const [edits, setEdits] = useState<QuickJob[]>([]);
  const [rendering, setRendering] = useState(false);
  const [renderTaskId, setRenderTaskId] = useState<string | null>(null);
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getMediaList(), getMusicList()])
      .then(([mRes, musRes]) => {
        const approved = mRes.media.filter((m) => m.rights_status === "approved");
        setMediaList(approved);
        setMusicList(musRes.tracks);
        if (approved.length > 0) {
          setMediaId(approved[0].id);
          setMediaDuration(approved[0].duration_seconds || 30);
        }
      })
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load editor")
      );
  }, []);

  useEffect(() => {
    if (!mediaId) return;
    getAnalysis(mediaId)
      .then((res) => {
        setClips(res.clips);
        setSegments(res.transcript?.segments ?? []);
        const dur = res.media.duration_seconds || 30;
        setMediaDuration(dur);
        if (res.clips.length > 0) {
          const c = res.clips[0];
          setSelectedClipId(c.id);
          setTitle(c.title);
          setStartTime(c.start_time);
          setEndTime(c.end_time);
          seekTo(c.start_time);
        } else {
          setSelectedClipId(null);
          setStartTime(0);
          setEndTime(Math.min(30, dur));
        }
      })
      .catch(() => {});
  }, [mediaId]);

  function seekTo(sec: number) {
    const clamped = Math.max(0, Math.min(mediaDuration, sec));
    setCurrentTime(clamped);
    if (videoRef.current) {
      videoRef.current.currentTime = clamped;
    }
  }

  function togglePlay() {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      if (v.currentTime < startTime || v.currentTime >= endTime) {
        v.currentTime = startTime;
      }
      void v.play();
      setPlaying(true);
    } else {
      v.pause();
      setPlaying(false);
    }
  }

  function selectClip(c: ClipCandidate) {
    setSelectedClipId(c.id);
    setTitle(c.title);
    setStartTime(c.start_time);
    setEndTime(c.end_time);
    seekTo(c.start_time);
  }

  function createCustomClip() {
    setSelectedClipId(null);
    const st = Math.max(0, Math.min(currentTime, Math.max(0, mediaDuration - 5)));
    const en = Math.min(mediaDuration, st + 30);
    setTitle("Custom 30s Clip");
    setStartTime(Number(st.toFixed(1)));
    setEndTime(Number(en.toFixed(1)));
  }

  function updateSegmentText(idx: number, newText: string) {
    setSegments((prev) =>
      prev.map((s, i) => (i === idx ? { ...s, text: newText, words: [] } : s))
    );
  }

  useEffect(() => {
    if (!mediaId) return;
    let alive = true;
    getPictureArea(mediaId)
      .then((r) => {
        if (alive) setPic(r);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [mediaId]);

  async function runEdit(style: "mass" | "smooth" | "speech"): Promise<QuickJob | null> {
    if (!mediaId) return null;
    const fmt = aspectRatio === "16:9" ? "landscape" : aspectRatio === "1:1" ? "square" : "vertical";
    const { task_id } = await startQuickEdit(mediaId, {
      style,
      format: fmt,
      target_seconds: editLength,
      start_seconds: startTime,
      end_seconds: endTime,
      subtitles: withSubs,
      ai_music: aiMusic === "auto" ? undefined : aiMusic === "compose",
      sfx: sfxOn,
      motion_graphics: mgMode,
      reference_id: refReel ?? undefined,
      keep_whole: keepWhole,
      client_id: clientId ?? undefined,
      follow_subject: true,
      instructions: instructions.trim() || undefined,
        ref_ids: refIds.length ? refIds : undefined,
      music_id: musicId ? Number(musicId) : undefined,
      subtitle_font: subtitleFont,
      subtitle_color: subtitleColor,
      subtitle_highlight: subtitleHighlight,
      subtitle_size: subtitleSize,
      crop_x: cropX,
    });
    setRenderTaskId(task_id);
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const j = await getQuickJob(task_id);
      if (j.status === "failed") throw new Error(j.error ?? "Render failed");
      if (j.status === "done") return { ...j, style };
    }
  }

  async function handleEditExport() {
    setRendering(true);
    setError(null);
    setResultMsg(null);
    try {
      const j = await runEdit(editStyle);
      if (j) setEdits((prev) => [j, ...prev]);
      setShowEdit(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Render failed");
    } finally {
      setRendering(false);
    }
  }

  async function handleThreeStyles() {
    setRendering(true);
    setError(null);
    setResultMsg(null);
    try {
      for (const st of ["mass", "smooth", "speech"] as const) {
        const j = await runEdit(st);
        if (j) setEdits((prev) => [j, ...prev]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Render failed");
    } finally {
      setRendering(false);
    }
  }

  // Active subtitle segment for live preview
  const activeSeg = segments.find(
    (s) => currentTime >= s.start && currentTime <= s.end
  );
  const activePresetFilter =
    COLOR_PRESETS.find((p) => p.id === colorPreset)?.filter ?? "none";
  const clipDuration = Math.max(0, endTime - startTime);
  const latestEdit = edits[0];
  const barZoom = pic && pic.picture_height ? pic.height / pic.picture_height : 1;
  const frameCls =
    aspectRatio === "16:9" ? "w-[420px] aspect-video" : aspectRatio === "1:1" ? "w-[300px] aspect-square" : "w-[240px] aspect-[9/16]";

  return (
    <div className="space-y-4 max-w-7xl">
      {showMulti && (
        <MultiSourcePicker
          format={aspectRatio === "16:9" ? "landscape" : aspectRatio === "1:1" ? "square" : "vertical"}
          onPicked={async (id) => {
            const r = await getMediaList();
            const ok = r.media.filter((m) => m.rights_status === "approved");
            setMediaList(ok);
            setMediaId(id);
            setMediaDuration(ok.find((m) => m.id === id)?.duration_seconds || 30);
            setShowMulti(false);
          }}
        />
      )}
      {/* Top Bar */}
      <div className="border-b border-[#262626] pb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-medium tracking-tight text-white">
            Clip Editor
          </h1>
          <select
            value={mediaId ?? ""}
            onChange={(e) => setMediaId(Number(e.target.value))}
            className="px-3 py-1.5 text-xs bg-[#161616] border border-[#262626] text-white min-w-[240px]"
          >
            {mediaList.map((m) => (
              <option key={m.id} value={m.id}>
                #{m.id} · {m.file_name} ({m.duration_seconds ?? "?"}s)
              </option>
            ))}
            {mediaList.length === 0 && (
              <option value="">No approved source videos</option>
            )}
          </select>
          <button type="button" onClick={() => setShowMulti((v) => !v)} className="text-xs underline text-[#FF86BE]">
            {showMulti ? "Hide" : "Upload / use several videos"}
          </button>
          <span className="text-xs font-mono px-2.5 py-1 bg-[#161616] border border-[#262626] text-[#FF86BE]">
            Clip: {clipDuration.toFixed(1)}s · 1080×1920
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={editStyle}
            onChange={(e) => setEditStyle(e.target.value as typeof editStyle)}
            className="px-2.5 py-2 text-xs bg-[#161616] border border-[#262626] text-white"
            aria-label="Edit style"
          >
            <option value="mass">Mass Reel (beat cuts + flashes)</option>
            <option value="smooth">Smooth Montage (transitions)</option>
            <option value="speech">Speech (jump-zooms)</option>
          </select>
          {(
            <>
              <label className="flex items-center gap-1 text-xs text-[#A1A1AA]">
                Length
                <input
                  type="number"
                  min={5}
                  max={180}
                  value={editLength}
                  onChange={(e) => setEditLength(Math.max(5, Math.min(180, Number(e.target.value) || 5)))}
                  className="w-16 px-2 py-2 bg-[#161616] border border-[#262626] text-white"
                />
                s
              </label>
              <label className="flex items-center gap-1.5 text-xs text-[#A1A1AA] cursor-pointer">
                <input type="checkbox" checked={withSubs} onChange={(e) => setWithSubs(e.target.checked)} />
                Subtitles
              </label>
              <label className="flex items-center gap-1.5 text-xs text-[#A1A1AA] cursor-pointer" title="ElevenLabs composes original music for the finished edit">
                Music
                <select value={aiMusic} onChange={(e) => setAiMusic(e.target.value as "auto" | "own" | "compose")} className="bg-[#0D0D0D] border border-[#3F3F46] text-white text-xs px-1 py-0.5">
                  <option value="auto">Auto</option>
                  <option value="own">Own sound</option>
                  <option value="compose">ElevenLabs</option>
                </select>
              </label>
              <select
                value={aspectRatio}
                onChange={(e) => setAspectRatio(e.target.value)}
                className="px-2.5 py-2 text-xs bg-[#161616] border border-[#262626] text-white"
                aria-label="Ratio"
              >
                <option value="9:16">9:16 Vertical</option>
                <option value="16:9">16:9 Landscape</option>
                <option value="1:1">1:1 Square</option>
              </select>
            </>
          )}
          <button
            type="button"
            disabled={!mediaId || rendering}
            onClick={() => void handleEditExport()}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-50 cursor-pointer"
          >
            <Scissors className="w-3.5 h-3.5" />
            <span>{rendering ? "Editing…" : "Export Edit"}</span>
          </button>
          <button
            type="button"
            disabled={!mediaId || rendering}
            onClick={() => void handleThreeStyles()}
            className="flex items-center gap-2 px-3 py-2 text-xs border border-[#262626] bg-[#161616] hover:border-[#FF86BE] text-white disabled:opacity-50 cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Make all 3 styles</span>
          </button>
        </div>
      </div>

      <label className="block ">
        <span className="text-sm text-[#D4D4D8]">Instructions for Gemini (optional)</span>
        <textarea
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          rows={3}
          maxLength={2000}
          placeholder="e.g. Make a 45 second landscape edit. Open with his entry, focus on the crowd and close-ups, end on the waving shot. Add subtitles."
          className="mt-1 w-full bg-[#0D0D0D] border border-[#3F3F46] px-3 py-2 text-sm text-white placeholder:text-[#52525B] focus:outline-none focus:border-[#FF86BE]"
        />
        <span className="text-xs text-[#71717A]">Gemini reads this: it can change style, length, ratio, time range and subtitles, and it steers which shots are picked.</span>
      </label>
      <RefPhotos ids={refIds} onChange={setRefIds} />
      <ClientPicker value={clientId} onChange={setClientId} />
      <ReferenceReel value={refReel} onChange={setRefReel} />

        <div className="flex flex-wrap items-center gap-3 text-xs text-[#A1A1AA]">
          <span>Motion graphics</span>
          {(["auto", "rich", "off"] as const).map((v) => (
            <button key={v} type="button" onClick={() => setMgMode(v)}
              className={`px-2 py-1 border ${mgMode === v ? "border-[#FF86BE] text-white" : "border-[#3F3F46]"}`}>
              {v === "auto" ? "Auto" : v === "rich" ? "More (titles, key-word pops, your logo)" : "Off"}
            </button>
          ))}
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={sfxOn} onChange={(e) => setSfxOn(e.target.checked)} />
            ElevenLabs sound effects
          </label>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={keepWhole} onChange={(e) => setKeepWhole(e.target.checked)} />
            Keep landscape clips whole (black bars, like your reels)
          </label>
        </div>

      {error && (
        <div className="p-3 border border-red-500/50 bg-red-950/30 text-sm text-red-200">
          {error}
        </div>
      )}
      <ProgressBanner taskId={renderTaskId} active={rendering} />
      <p className="text-xs text-[#71717A]">
        How it works: pick a Style, Length and Ratio above, then Export Edit. The edit is always exactly that length,
        cut to the beat from the whole video, focused around your selected clip ({startTime.toFixed(1)}s–{endTime.toFixed(1)}s).
        Captions, Framing (crop position) and Music tabs below are used too.
      </p>
      {edits.length > 0 && (
        <div className="border border-[#262626] bg-[#111111] p-4">
          <h2 className="text-sm text-white mb-3">Your edits</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {edits.map((j) =>
              j.file ? (
                <div key={j.file} className="space-y-2">
                  <video src={quickFileUrl(j.file)} controls className="w-full max-h-80 bg-black" />
                  <p className="text-xs text-[#A1A1AA]">
                    {j.style} · {j.format} · {j.duration}s · {j.cuts} cuts{j.subtitles ? " · subtitles" : ""}
                  </p>
                  {j.understood?.text && <p className="text-xs text-[#FF86BE]">Gemini understood: {j.understood.text}</p>}
                  {j.plan && (
                    <div className="text-[11px] text-[#A1A1AA] space-y-0.5">
                      <p className="text-white">Plan: {j.plan.pace} pace · {j.plan.grade} grade · flashes {j.plan.flashes} · music {j.plan.music} · sfx {j.plan.sfx}</p>
                      {j.plan.skills_applied?.map((s) => <p key={s}>• {s}</p>)}
                    </div>
                  )}
                  {j.subtitle_note && <p className="text-xs text-amber-300">{j.subtitle_note}</p>}
                  <a href={quickFileUrl(j.file, true)} className="inline-block text-xs text-[#FF86BE] underline">
                    Download MP4
                  </a>
                </div>
              ) : null
            )}
          </div>
        </div>
      )}
      {resultMsg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300 flex items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            <span>{resultMsg}</span>
          </span>
          <Link
            href="/generated"
            className="text-xs underline text-white hover:text-[#FF86BE]"
          >
            View in Generated Videos →
          </Link>
        </div>
      )}

      {mediaList.length === 0 ? (
        <div className="p-8 bg-[#161616] border border-[#262626] text-center space-y-3">
          <div className="text-sm text-[#A1A1AA]">
            No approved source videos available yet. Upload an authorised video
            and approve its rights in Video Library first.
          </div>
          <Link
            href="/library"
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] text-[#111111]"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Go to Video Library</span>
          </Link>
        </div>
      ) : (
        /* 3-Pane Opus.pro-style Workstation */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* LEFT PANE: AI Clip List */}
          <div className="lg:col-span-3 bg-[#161616] border border-[#262626] p-3 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono uppercase tracking-widest text-[#A1A1AA]">
                Clips ({clips.length})
              </span>
              <button
                type="button"
                onClick={createCustomClip}
                className="flex items-center gap-1 px-2 py-1 text-[11px] border border-[#262626] bg-[#111111] hover:border-[#FF86BE] text-white cursor-pointer"
              >
                <Plus className="w-3 h-3" />
                <span>Custom</span>
              </button>
            </div>

            <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
              {clips.map((c, idx) => {
                const active = selectedClipId === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => selectClip(c)}
                    className={`w-full text-left p-3 border transition-colors cursor-pointer space-y-1.5 ${
                      active
                        ? "bg-[#111111] border-[#FF86BE]"
                        : "bg-[#111111]/60 border-[#262626] hover:border-[#404040]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-mono uppercase text-[#A1A1AA]">
                        Clip #{idx + 1} · {(c.end_time - c.start_time).toFixed(1)}s
                      </span>
                      <span className="px-1.5 py-0.5 text-[10px] font-mono bg-[#FF86BE] text-[#111111] font-medium">
                        {Math.round(c.quality_score * 10)}/100
                      </span>
                    </div>
                    <div className="text-xs font-medium text-white line-clamp-2">
                      {c.title}
                    </div>
                    {c.topic && (
                      <div className="text-[11px] text-[#71717A]">{c.topic}</div>
                    )}
                  </button>
                );
              })}
              {clips.length === 0 && (
                <div className="p-3 text-xs text-[#71717A] border border-[#262626] bg-[#111111]">
                  No AI clips selected yet. Use AI Analysis or click{" "}
                  <strong className="text-white">+ Custom</strong> to set manual
                  timestamps.
                </div>
              )}
            </div>
          </div>

          {/* CENTER PANE: Live 9:16 Vertical Preview + Transport + Timeline */}
          <div className="lg:col-span-4 bg-[#161616] border border-[#262626] p-4 flex flex-col items-center space-y-3">
            <div className="w-full flex items-center justify-between text-[11px] font-mono text-[#A1A1AA]">
              <span>
                {latestEdit && showEdit ? "YOUR EDIT" : `SOURCE · ${aspectRatio} framing`} 
              </span>
              <span className="flex items-center gap-2">
                {latestEdit && (
                  <span className="flex border border-[#262626]">
                    {(["edit", "source"] as const).map((v) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => setShowEdit(v === "edit")}
                        className={`px-2 py-0.5 ${showEdit === (v === "edit") ? "bg-[#FF86BE] text-black" : "text-[#A1A1AA]"}`}
                      >
                        {v === "edit" ? "Edit" : "Source"}
                      </button>
                    ))}
                  </span>
                )}
                Crop X: {Math.round(cropX * 100)}%
              </span>
            </div>
            {latestEdit?.file && showEdit && (
              <video
                key={latestEdit.file}
                src={quickFileUrl(latestEdit.file)}
                controls
                autoPlay
                className={`bg-black border border-[#FF86BE] ${frameCls}`}
              />
            )}

            {/* 9:16 Preview Frame */}
            <div className={`relative bg-black border border-[#262626] overflow-hidden ${frameCls} ${latestEdit && showEdit ? "hidden" : ""}`}>
              {mediaId && (
                <video
                  ref={videoRef}
                  src={`${API_BASE_URL}/media/${mediaId}/stream`}
                  onTimeUpdate={(e) => {
                    const t = e.currentTarget.currentTime;
                    setCurrentTime(t);
                    if (playing && t >= endTime) {
                      e.currentTarget.pause();
                      setPlaying(false);
                    }
                  }}
                  onEnded={() => setPlaying(false)}
                  onLoadedMetadata={(e) => {
                    if (e.currentTarget.duration) {
                      setMediaDuration(e.currentTarget.duration);
                    }
                  }}
                  className="w-full h-full object-cover"
                  style={{
                    objectPosition: `${cropX * 100}% center`,
                    filter: activePresetFilter,
                    // zoom past black bars baked into the source, exactly like the engine crops them
                    transform: barZoom > 1.02 ? `scale(${barZoom})` : undefined,
                  }}
                  playsInline
                />
              )}

              {/* Vignette preview */}
              {vignette && (
                <div
                  className="pointer-events-none absolute inset-0"
                  style={{
                    background:
                      "radial-gradient(circle, transparent 55%, rgba(0,0,0,0.55) 100%)",
                  }}
                />
              )}

              {/* Live Subtitle Safe-Zone Overlay */}
              {activeSeg && (
                <div
                  className="pointer-events-none absolute inset-x-3 text-center leading-snug font-bold drop-shadow-[0_2px_3px_rgba(0,0,0,0.95)]"
                  style={{
                    bottom: `${Math.max(12, Math.min(40, (subtitleMarginV / 1920) * 100))}%`,
                    color: subtitleColor,
                    fontSize: `${Math.max(12, Math.round(subtitleSize / 4.2))}px`,
                    fontFamily: subtitleFont,
                  }}
                >
                  {activeSeg.words && activeSeg.words.length > 0
                    ? activeSeg.words.slice(0, 6).map((w, wi) => {
                        const isCurrent =
                          currentTime >= w.start && currentTime <= w.end;
                        return (
                          <span
                            key={wi}
                            style={{
                              color: isCurrent ? subtitleHighlight : subtitleColor,
                            }}
                          >
                            {w.word}{" "}
                          </span>
                        );
                      })
                    : activeSeg.text}
                </div>
              )}
            </div>

            {/* Transport Controls */}
            <div className="w-full flex items-center justify-between gap-2 pt-1">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => seekTo(currentTime - 2)}
                  className="p-1.5 border border-[#262626] bg-[#111111] text-white cursor-pointer"
                  title="-2s"
                >
                  <SkipBack className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={togglePlay}
                  className="p-2 bg-[#FF86BE] text-[#111111] cursor-pointer"
                  title="Play / Pause"
                >
                  {playing ? (
                    <Pause className="w-3.5 h-3.5" />
                  ) : (
                    <Play className="w-3.5 h-3.5" />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => seekTo(currentTime + 2)}
                  className="p-1.5 border border-[#262626] bg-[#111111] text-white cursor-pointer"
                  title="+2s"
                >
                  <SkipForward className="w-3.5 h-3.5" />
                </button>
              </div>

              <span className="text-xs font-mono text-[#F5F3EF]">
                {fmtTime(currentTime)} / {fmtTime(mediaDuration)}
              </span>
            </div>

            {/* Interactive Timeline Scrubber */}
            <div className="w-full space-y-2">
              <div
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  const ratio = Math.max(
                    0,
                    Math.min(1, (e.clientX - rect.left) / rect.width)
                  );
                  seekTo(ratio * mediaDuration);
                }}
                className="relative h-7 bg-[#111111] border border-[#262626] cursor-pointer"
              >
                {/* Selected Clip Range */}
                <div
                  className="absolute top-0 bottom-0 bg-[#FF86BE]/25 border-x-2 border-[#FF86BE]"
                  style={{
                    left: `${(startTime / Math.max(1, mediaDuration)) * 100}%`,
                    width: `${(clipDuration / Math.max(1, mediaDuration)) * 100}%`,
                  }}
                />
                {/* Playhead */}
                <div
                  className="absolute top-0 bottom-0 w-0.5 bg-white"
                  style={{
                    left: `${(currentTime / Math.max(1, mediaDuration)) * 100}%`,
                  }}
                />
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setStartTime(Number(currentTime.toFixed(1)))}
                    className="px-2 py-1 border border-[#262626] bg-[#111111] text-[11px] text-[#FF86BE] cursor-pointer"
                  >
                    Set In [
                  </button>
                  <input
                    type="number"
                    step="0.1"
                    min={0}
                    value={startTime}
                    onChange={(e) => setStartTime(Number(e.target.value))}
                    className="w-full px-2 py-1 font-mono bg-[#111111] border border-[#262626] text-white"
                  />
                </div>
                <div className="flex items-center gap-1">
                  <input
                    type="number"
                    step="0.1"
                    min={0.5}
                    value={endTime}
                    onChange={(e) => setEndTime(Number(e.target.value))}
                    className="w-full px-2 py-1 font-mono bg-[#111111] border border-[#262626] text-white"
                  />
                  <button
                    type="button"
                    onClick={() => setEndTime(Number(currentTime.toFixed(1)))}
                    className="px-2 py-1 border border-[#262626] bg-[#111111] text-[11px] text-[#FF86BE] cursor-pointer"
                  >
                    Set Out ]
                  </button>
                </div>
              </div>
            </div>

            <MiniStudio
              defaultMediaId={mediaId}
              defaultIn={startTime}
              defaultOut={endTime}
              aspect={aspectRatio === "16:9" ? "16:9" : aspectRatio === "1:1" ? "1:1" : "9:16"}
            />
          </div>

          {/* RIGHT PANE: Tabbed Opus.pro Inspector */}
          <div className="lg:col-span-5 bg-[#161616] border border-[#262626] flex flex-col">
            <div className="grid grid-cols-4 border-b border-[#262626] text-xs">
              {(
                [
                  { id: "transcript", label: "Transcript", icon: FileText },
                  { id: "captions", label: "Captions", icon: Captions },
                  { id: "framing", label: "Grade", icon: Sliders },
                  { id: "audio", label: "Audio", icon: MusicIcon },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
                    className={`flex items-center justify-center gap-1.5 py-2.5 border-b-2 cursor-pointer ${
                      active
                        ? "border-[#FF86BE] text-white bg-[#111111]"
                        : "border-transparent text-[#A1A1AA] hover:text-white"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="p-4 space-y-4 max-h-[540px] overflow-y-auto">
              <label className="block space-y-1">
                <span className="text-[11px] font-mono uppercase text-[#A1A1AA]">
                  Clip Title
                </span>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
                />
              </label>

              {activeTab === "transcript" && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs text-[#A1A1AA]">
                    <span>Click timestamp to seek · Edit text inline</span>
                    <span className="font-mono">{segments.length} segs</span>
                  </div>
                  {segments.map((seg, idx) => (
                    <div
                      key={idx}
                      className={`p-2.5 border text-xs space-y-1 ${
                        currentTime >= seg.start && currentTime <= seg.end
                          ? "border-[#FF86BE] bg-[#111111]"
                          : "border-[#262626] bg-[#111111]/60"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => seekTo(seg.start)}
                        className="font-mono text-[#FF86BE] hover:underline cursor-pointer"
                      >
                        {fmtTime(seg.start)} → {fmtTime(seg.end)}
                      </button>
                      <textarea
                        rows={2}
                        value={seg.text}
                        onChange={(e) => updateSegmentText(idx, e.target.value)}
                        className="w-full bg-transparent text-[#F5F3EF] resize-none focus:outline-none"
                      />
                    </div>
                  ))}
                  {segments.length === 0 && (
                    <div className="p-4 border border-[#262626] bg-[#111111] text-xs text-[#A1A1AA] flex items-center justify-between">
                      <span>No transcript loaded for this source video.</span>
                      <Link
                        href="/analysis"
                        className="inline-flex items-center gap-1 text-[#FF86BE] underline"
                      >
                        <Sparkles className="w-3 h-3" />
                        <span>Transcribe</span>
                      </Link>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "captions" && (
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="space-y-1 col-span-2">
                    <span className="text-[#A1A1AA]">Subtitle Style Preset (12 Styles)</span>
                    <select
                      value={subtitlePreset}
                      onChange={(e) => setSubtitlePreset(e.target.value)}
                      className="w-full px-2.5 py-1.5 bg-[#111111] border border-[#262626] text-white"
                    >
                      {SUBTITLE_STYLE_NAMES.map((s) => (
                        <option key={s} value={s}>
                          {s}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Font</span>
                    <select
                      value={subtitleFont}
                      onChange={(e) => setSubtitleFont(e.target.value)}
                      className="w-full px-2.5 py-1.5 bg-[#111111] border border-[#262626] text-white"
                    >
                      <option value="TAU-Neythal Bold">TAU-Neythal Bold (Tamil)</option><option value="Arial">Arial</option>
                      <option value="Manrope">Manrope</option>
                      <option value="DM Sans">DM Sans</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Font Size</span>
                    <input
                      type="number"
                      min={32}
                      max={96}
                      value={subtitleSize}
                      onChange={(e) => setSubtitleSize(Number(e.target.value))}
                      className="w-full px-2.5 py-1.5 font-mono bg-[#111111] border border-[#262626] text-white"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Main Color</span>
                    <input
                      type="text"
                      value={subtitleColor}
                      onChange={(e) => setSubtitleColor(e.target.value)}
                      className="w-full px-2.5 py-1.5 font-mono bg-[#111111] border border-[#262626] text-white"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Highlight Color</span>
                    <div className="flex gap-1">
                      <input
                        type="text"
                        value={subtitleHighlight}
                        onChange={(e) => setSubtitleHighlight(e.target.value)}
                        className="w-full px-2.5 py-1.5 font-mono bg-[#111111] border border-[#262626] text-white"
                      />
                      <button
                        type="button"
                        onClick={() => setSubtitleHighlight("#FACC15")}
                        className="w-7 border border-[#262626] bg-[#FACC15] cursor-pointer"
                        title="Yellow"
                      />
                      <button
                        type="button"
                        onClick={() => setSubtitleHighlight("#FF86BE")}
                        className="w-7 border border-[#262626] bg-[#FF86BE] cursor-pointer"
                        title="DaaS Pink"
                      />
                    </div>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Safe Bottom Margin (px)</span>
                    <input
                      type="number"
                      min={200}
                      max={600}
                      value={subtitleMarginV}
                      onChange={(e) => setSubtitleMarginV(Number(e.target.value))}
                      className="w-full px-2.5 py-1.5 font-mono bg-[#111111] border border-[#262626] text-white"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A1A1AA]">Max Chars / Line</span>
                    <input
                      type="number"
                      min={14}
                      max={42}
                      value={subtitleMaxChars}
                      onChange={(e) => setSubtitleMaxChars(Number(e.target.value))}
                      className="w-full px-2.5 py-1.5 font-mono bg-[#111111] border border-[#262626] text-white"
                    />
                  </label>
                </div>
              )}

              {activeTab === "framing" && (
                <div className="space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block space-y-1">
                      <span className="text-[#A1A1AA]">Aspect Ratio</span>
                      <select
                        value={aspectRatio}
                        onChange={(e) => setAspectRatio(e.target.value)}
                        className="w-full px-2.5 py-1.5 bg-[#111111] border border-[#262626] text-white"
                      >
                        <option value="9:16">9:16 Vertical</option>
                        <option value="16:9">16:9 Landscape</option>
                        <option value="1:1">1:1 Square</option>
                        <option value="4:5">4:5 Portrait</option>
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#A1A1AA]">Framing Mode</span>
                      <select
                        value={cropMode}
                        onChange={(e) => setCropMode(e.target.value as "smart_subject" | "manual")}
                        className="w-full px-2.5 py-1.5 bg-[#111111] border border-[#262626] text-white"
                      >
                        <option value="smart_subject">Auto Smart Subject (OpenCV)</option>
                        <option value="manual">Manual Locked Crop</option>
                      </select>
                    </label>
                  </div>
                  <label className="block space-y-1">
                    <span className="text-[#A1A1AA]">Template</span>
                    <select
                      value={templateName}
                      onChange={(e) => setTemplateName(e.target.value)}
                      className="w-full px-3 py-1.5 bg-[#111111] border border-[#262626] text-white"
                    >
                      {TEMPLATES.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[#A1A1AA]">Colour Grading Preset</span>
                    <select
                      value={colorPreset}
                      onChange={(e) => setColorPreset(e.target.value)}
                      className="w-full px-3 py-1.5 bg-[#111111] border border-[#262626] text-white"
                    >
                      {COLOR_PRESETS.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[#A1A1AA]">
                      Horizontal Crop Position ({Math.round(cropX * 100)}%)
                    </span>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.02}
                      value={cropX}
                      onChange={(e) => setCropX(Number(e.target.value))}
                      className="w-full accent-[#FF86BE]"
                    />
                  </label>
                  <div className="grid grid-cols-2 gap-2 pt-1">
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={fadeIn}
                        onChange={(e) => setFadeIn(e.target.checked)}
                      />
                      <span>Fade In</span>
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={fadeOut}
                        onChange={(e) => setFadeOut(e.target.checked)}
                      />
                      <span>Fade Out</span>
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={vignette}
                        onChange={(e) => setVignette(e.target.checked)}
                      />
                      <span>Soft Vignette</span>
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={filmGrain}
                        onChange={(e) => setFilmGrain(e.target.checked)}
                      />
                      <span>Subtle Film Grain</span>
                    </label>
                    <label className="flex items-center gap-2 col-span-2">
                      <input
                        type="checkbox"
                        checked={autoEditCuts}
                        onChange={(e) => setAutoEditCuts(e.target.checked)}
                      />
                      <span>Auto Multi-Cut Assembly, Pause Removal &amp; Crossfade Transitions</span>
                    </label>
                  </div>
                </div>
              )}

              {activeTab === "audio" && (
                <div className="space-y-3 text-xs">
                  <label className="block space-y-1">
                    <span className="text-[#A1A1AA]">Licensed Music Track</span>
                    <select
                      value={musicId}
                      onChange={(e) => setMusicId(e.target.value)}
                      className="w-full px-3 py-1.5 bg-[#111111] border border-[#262626] text-white"
                    >
                      <option value="">No background music</option>
                      {musicList.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.title} ({m.category})
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[#A1A1AA]">
                      Music Volume ({Math.round(musicVolume * 100)}% — ducked under speech)
                    </span>
                    <input
                      type="range"
                      min={0.05}
                      max={0.25}
                      step={0.01}
                      value={musicVolume}
                      onChange={(e) => setMusicVolume(Number(e.target.value))}
                      className="w-full accent-[#FF86BE]"
                    />
                  </label>
                  <div className="p-3 bg-[#111111] border border-[#262626] font-mono text-[11px] text-[#A1A1AA] space-y-1">
                    <div>Export: 1080×1920 MP4 (9:16)</div>
                    <div>Codec: H.264 CRF 18 · 30 FPS · yuv420p</div>
                    <div>Audio: AAC 192 kbps · faststart · Watermark-Free</div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* THREE-VERSION COMPARISON SCREEN */}
    </div>
  );
}
