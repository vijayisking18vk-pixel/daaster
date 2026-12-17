"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Download,
  Loader2,
  Music as MusicIcon,
  Scissors,
  SlidersHorizontal,
  Sparkles,
  Upload,
  Volume2,
  VolumeX,
} from "lucide-react";
import ClientPicker from "@/components/ClientPicker";
import ReferenceReel from "@/components/ReferenceReel";
import MediaDeckPreview from "@/components/MediaDeckPreview";
import CapCutStudio, { type InitialStudioClip } from "@/components/CapCutStudio";
import EditFeedback from "@/components/EditFeedback";
import { RefPhotos } from "@/components/RefPhotos";
import { ProgressBanner } from "@/components/ProgressBanner";
import {
  extractAudioFromMedia,
  getMediaList,
  getMusicList,
  getQuickJob,
  quickFileUrl,
  startDriveAutoEdit,
  startQuickEdit,
  uploadAudioFile,
  type MusicTrack,
  type QuickJob,
  type SourceMedia,
} from "@/lib/api";

export default function EditorPage() {
  const [mediaList, setMediaList] = useState<SourceMedia[]>([]);
  const [musicList, setMusicList] = useState<MusicTrack[]>([]);
  const [previewMedia, setPreviewMedia] = useState<SourceMedia | null>(null);
  const [pickedIds, setPickedIds] = useState<number[]>([]);

  // Gemini AI Editor controls
  const [instructions, setInstructions] = useState("");
  const [chatHistory, setChatHistory] = useState<{ role: string; content: string }[]>([]);
  const [refIds, setRefIds] = useState<string[]>([]);
  const [editStyle, setEditStyle] = useState<"mass" | "smooth" | "speech">("mass");
  const [editLength, setEditLength] = useState(30);
  const [aspectRatio, setAspectRatio] = useState<"9:16" | "16:9" | "1:1">("9:16");
  const [withSubs, setWithSubs] = useState(false);
  const [mgMode, setMgMode] = useState<"off" | "auto" | "rich">("off");
  const [sfxOn, setSfxOn] = useState(false);
  const [keepWhole, setKeepWhole] = useState(false);
  const [clientId, setClientId] = useState<number | null>(null);
  const [refReel, setRefReel] = useState<string | null>(null);

  // Audio controls
  const [aiMusic, setAiMusic] = useState<"own" | "auto" | "compose">("own");
  const [musicId, setMusicId] = useState<string>("");
  const [musicVolume, setMusicVolume] = useState(0.35);
  const [removeOriginalAudio, setRemoveOriginalAudio] = useState(false);

  // Rendering & post-AI tweak studio state
  const [rendering, setRendering] = useState(false);
  const [renderTaskId, setRenderTaskId] = useState<string | null>(null);
  const [edits, setEdits] = useState<QuickJob[]>([]);
  const [activeEditIdx, setActiveEditIdx] = useState(0);
  const [manualTweak, setManualTweak] = useState(false);
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reloadLibrary = useCallback(async () => {
    const res = await getMediaList();
    const ok = res.media.filter((m) => m.rights_status === "approved");
    setMediaList(ok);
    return ok;
  }, []);

  useEffect(() => {
    Promise.all([reloadLibrary(), getMusicList()])
      .then(([ok, mus]) => {
        setMusicList(mus.tracks);
        if (ok && ok.length > 0) {
          setPreviewMedia(ok[0]);
          setPickedIds([ok[0].id]);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load media"));
  }, [reloadLibrary]);

  const effectiveIds = pickedIds.length > 0 ? pickedIds : previewMedia ? [previewMedia.id] : [];
  const latestEdit = edits[activeEditIdx] ?? edits[0] ?? null;

  async function runAiEdit(style: "mass" | "smooth" | "speech"): Promise<QuickJob | null> {
    if (!effectiveIds.length) return null;
    const primaryId = effectiveIds[0];
    const fmt = aspectRatio === "16:9" ? "landscape" : aspectRatio === "1:1" ? "square" : "vertical";
    const { task_id } = await startQuickEdit(primaryId, {
      style,
      format: fmt,
      target_seconds: editLength,
      start_seconds: 0,
      subtitles: withSubs,
      ai_music: aiMusic === "auto" ? undefined : aiMusic === "compose",
      sfx: sfxOn,
      motion_graphics: mgMode,
      reference_id: refReel ?? undefined,
      keep_whole: keepWhole,
      client_id: clientId ?? undefined,
      follow_subject: true,
      media_ids: effectiveIds,
      remove_original_audio: removeOriginalAudio,
      music_volume: musicVolume,
      music_id: musicId ? Number(musicId) : undefined,
      instructions: instructions.trim() || undefined,
      history: chatHistory.length ? chatHistory : undefined,
      ref_ids: refIds.length ? refIds : undefined,
    });
    if (instructions.trim()) {
      setChatHistory((h) => [...h.slice(-6), { role: "user", content: instructions.trim() }]);
    }
    setRenderTaskId(task_id);
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const j = await getQuickJob(task_id);
      if (j.status === "failed") throw new Error(j.error ?? "AI Edit failed");
      if (j.status === "done") {
        if (j.understood?.text) {
          setChatHistory((h) => [...h.slice(-6), { role: "assistant", content: j.understood!.text }]);
        }
        return { ...j, style };
      }
    }
  }

  async function handleSendToAi() {
    if (!effectiveIds.length) return;
    setRendering(true);
    setError(null);
    setResultMsg(null);
    try {
      const j = await runAiEdit(editStyle);
      if (j) {
        setEdits((prev) => [j, ...prev]);
        setActiveEditIdx(0);
        setResultMsg(
          `Gemini AI edited ${effectiveIds.length} video${effectiveIds.length > 1 ? "s" : ""} (${j.cuts ?? 0} cuts, ${j.duration ?? 0}s). Loaded into CapCut Tweak Studio below!`
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI edit failed");
    } finally {
      setRendering(false);
    }
  }

  async function handleDriveAnalyzeAndEdit(url: string, opts: { fileIds?: string[]; maxVideos: number }) {
    setRendering(true);
    setError(null);
    setResultMsg("Starting Gemini Drive folder analysis...");
    try {
      const fmt = aspectRatio === "16:9" ? "landscape" : aspectRatio === "1:1" ? "square" : "vertical";
      const { task_id } = await startDriveAutoEdit({
        url,
        permission_confirmed: true,
        file_ids: opts.fileIds,
        max_videos: opts.maxVideos,
        style: editStyle,
        format: fmt,
        target_seconds: editLength,
        start_seconds: 0,
        subtitles: withSubs,
        ai_music: aiMusic === "auto" ? undefined : aiMusic === "compose",
        sfx: sfxOn,
        motion_graphics: mgMode,
        reference_id: refReel ?? undefined,
        keep_whole: keepWhole,
        client_id: clientId ?? undefined,
        follow_subject: true,
        remove_original_audio: removeOriginalAudio,
        music_volume: musicVolume,
        music_id: musicId ? Number(musicId) : undefined,
        instructions: instructions.trim() || undefined,
        history: chatHistory.length ? chatHistory : undefined,
        ref_ids: refIds.length ? refIds : undefined,
      });
      setRenderTaskId(task_id);
      for (;;) {
        await new Promise((r) => setTimeout(r, 2000));
        const j = await getQuickJob(task_id);
        if (j.status === "failed") throw new Error(j.error ?? "Drive AI Edit failed");
        if (j.status === "done") {
          const ok = await reloadLibrary();
          if (j.media_ids?.length) {
            setPickedIds(j.media_ids);
            const first = ok?.find((m) => m.id === j.media_ids![0]);
            if (first) setPreviewMedia(first);
          }
          setEdits((prev) => [{ ...j, style: j.style ?? editStyle }, ...prev]);
          setActiveEditIdx(0);
          setResultMsg(
            `Analyzed ${j.drive_analyzed_count ?? 1} Drive video(s) and edited ${j.media_ids?.length ?? 1} clip(s) (${j.cuts ?? 0} cuts, ${j.duration ?? 0}s). Loaded into CapCut Tweak Studio below!`
          );
          break;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Drive AI Edit failed");
    } finally {
      setRendering(false);
    }
  }

  async function handleAllThreeStyles() {
    if (!effectiveIds.length) return;
    setRendering(true);
    setError(null);
    setResultMsg(null);
    try {
      const made: QuickJob[] = [];
      for (const st of ["mass", "smooth", "speech"] as const) {
        const j = await runAiEdit(st);
        if (j) made.push(j);
      }
      if (made.length > 0) {
        setEdits((prev) => [...made, ...prev]);
        setActiveEditIdx(0);
        setResultMsg(`Created ${made.length} AI style versions across ${effectiveIds.length} video(s). Click any version below to tweak in CapCut Studio.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI edit failed");
    } finally {
      setRendering(false);
    }
  }

  const tweakClips: InitialStudioClip[] = (() => {
    const primaryId = effectiveIds[0] ?? 0;
    const segs = latestEdit?.edl?.segments ?? [];
    if (segs.length > 0) {
      return segs.map((s) => ({
        media_id: s.media_id ?? primaryId,
        in: s.source_in,
        out: s.source_out,
      }));
    }
    return effectiveIds.map((id) => {
      const m = mediaList.find((x) => x.id === id);
      return { media_id: id, in: 0, out: Math.max(1, m?.duration_seconds ?? 15) };
    });
  })();

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-12">
      <header className="border-b border-[#262626] pb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-white">Cinematic AI Editor</h1>
          <p className="text-xs text-[#A1A1AA] mt-1">
            Step 1: Preview &amp; pick 1 or multiple videos (+ Add) → Step 2: Send to Gemini AI Engine → Step 3: Tweak the AI edit in CapCut Studio below.
          </p>
        </div>
        <div className="text-xs font-mono px-3 py-1.5 border border-[#FF86BE]/60 bg-[#1F1218] text-white">
          Selected for AI: <strong className="text-[#FF86BE]">{effectiveIds.length}</strong> video{effectiveIds.length === 1 ? "" : "s"}
        </div>
      </header>

      {/* STEP 1: LOADED VIDEOS + DRIVE PREVIEW BEFORE DOWNLOAD + MULTI-VIDEO PICKER */}
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#FF86BE]">
            Step 1 · Select &amp; Preview Videos (Natural Ratio · Scrub &amp; Skip Freely)
          </h2>
        </div>
        <MediaDeckPreview
          library={mediaList}
          pickedIds={pickedIds}
          previewMedia={previewMedia}
          onSelectPreview={(m) => setPreviewMedia(m)}
          onTogglePick={(m) =>
            setPickedIds((prev) => (prev.includes(m.id) ? prev.filter((x) => x !== m.id) : [...prev, m.id]))
          }
          onRemovePick={(id) => setPickedIds((prev) => prev.filter((x) => x !== id))}
          onClearPicks={() => setPickedIds([])}
          onReloadLibrary={reloadLibrary}
          onAudioExtracted={async (trackTitle, tid) => {
            const u = await getMusicList();
            setMusicList(u.tracks);
            setMusicId(String(tid));
            setResultMsg(`Extracted audio "${trackTitle}" and selected it for mixing!`);
          }}
          onAnalyzeAndEditDrive={(url, opts) => void handleDriveAnalyzeAndEdit(url, opts)}
          driveEditBusy={rendering}
        />
      </section>

      {/* STEP 2: SEND SELECTED VIDEOS TO GEMINI AI VIDEO ENGINE */}
      <section className="border border-[#262626] bg-[#141414] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#262626] pb-3">
          <div>
            <h2 className="text-xs font-mono uppercase tracking-widest text-[#FF86BE]">
              Step 2 · Send to Gemini AI Video Editor
            </h2>
            <p className="text-xs text-[#A1A1AA] mt-0.5">
              {effectiveIds.length === 0
                ? "Pick at least 1 video above."
                : `Gemini will analyze all ${effectiveIds.length} selected video(s), pick shots, cut to your instructions, and keep each clip's matched original sound.`}
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 text-xs">
            {effectiveIds.map((id, i) => {
              const m = mediaList.find((x) => x.id === id);
              return (
                <span key={id} className="px-2 py-1 border border-[#3F3F46] bg-[#0D0D0D] text-white">
                  <span className="text-[#FF86BE] font-mono mr-1">#{i + 1}</span>
                  {m?.file_name ?? `Video ${id}`}
                </span>
              );
            })}
          </div>
        </div>

        <label className="block space-y-1">
          <span className="text-sm text-[#D4D4D8]">Instructions for Gemini AI (optional)</span>
          <textarea
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            rows={3}
            maxLength={2000}
            placeholder="e.g. Open with his car entry from clip 1, cut fast crowd shots from clip 2, end on his wave. Keep original sound."
            className="w-full bg-[#0D0D0D] border border-[#3F3F46] px-3 py-2 text-sm text-white placeholder:text-[#52525B] focus:outline-none focus:border-[#FF86BE]"
          />
        </label>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <label className="space-y-1">
            <span className="text-[#A1A1AA]">Style</span>
            <select
              value={editStyle}
              onChange={(e) => setEditStyle(e.target.value as typeof editStyle)}
              className="w-full px-3 py-2 bg-[#0D0D0D] border border-[#262626] text-white"
            >
              <option value="mass">Mass Reel (beat cuts + flashes)</option>
              <option value="smooth">Smooth Montage (transitions)</option>
              <option value="speech">Speech / Dialogue</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[#A1A1AA]">Target Length (seconds)</span>
            <input
              type="number"
              min={5}
              max={180}
              value={editLength}
              onChange={(e) => setEditLength(Math.max(5, Math.min(180, Number(e.target.value) || 5)))}
              className="w-full px-3 py-2 bg-[#0D0D0D] border border-[#262626] text-white"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[#A1A1AA]">Output Format</span>
            <select
              value={aspectRatio}
              onChange={(e) => setAspectRatio(e.target.value as typeof aspectRatio)}
              className="w-full px-3 py-2 bg-[#0D0D0D] border border-[#262626] text-white"
            >
              <option value="9:16">9:16 Vertical</option>
              <option value="16:9">16:9 Landscape</option>
              <option value="1:1">1:1 Square</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[#A1A1AA]">Motion Graphics</span>
            <select
              value={mgMode}
              onChange={(e) => setMgMode(e.target.value as typeof mgMode)}
              className="w-full px-3 py-2 bg-[#0D0D0D] border border-[#262626] text-white"
            >
              <option value="off">Off (recommended)</option>
              <option value="auto">Auto</option>
              <option value="rich">Rich (titles + pops)</option>
            </select>
          </label>
        </div>

        {/* Audio, Extracted Tracks & Original Sound Preservation */}
        <div className="p-3 border border-[#262626] bg-[#0D0D0D] space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-white cursor-pointer">
              <input
                type="checkbox"
                checked={removeOriginalAudio}
                onChange={(e) => setRemoveOriginalAudio(e.target.checked)}
              />
              {removeOriginalAudio ? <VolumeX className="w-4 h-4 text-red-400" /> : <Volume2 className="w-4 h-4 text-emerald-400" />}
              <span>
                {removeOriginalAudio
                  ? "Original clip sound REMOVED (muted)"
                  : "Keeping each cut clip's original synced sound (default)"}
              </span>
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-1.5 text-[#D4D4D8] cursor-pointer">
                <input type="checkbox" checked={withSubs} onChange={(e) => setWithSubs(e.target.checked)} />
                Subtitles
              </label>
              <label className="flex items-center gap-1.5 text-[#D4D4D8] cursor-pointer">
                <input type="checkbox" checked={sfxOn} onChange={(e) => setSfxOn(e.target.checked)} />
                Sound Effects
              </label>
              <label className="flex items-center gap-1.5 text-[#D4D4D8] cursor-pointer">
                <input type="checkbox" checked={keepWhole} onChange={(e) => setKeepWhole(e.target.checked)} />
                Keep Landscape Whole
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={musicId}
              onChange={(e) => setMusicId(e.target.value)}
              className="flex-1 min-w-[200px] px-2.5 py-1.5 bg-[#161616] border border-[#262626] text-white"
            >
              <option value="">No extra extracted audio / music track</option>
              {musicList.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title} ({m.category})
                </option>
              ))}
            </select>
            {previewMedia?.has_audio ? (
              <button
                type="button"
                onClick={() => {
                  setResultMsg("Extracting audio track...");
                  void extractAudioFromMedia(previewMedia.id)
                    .then(async (t) => {
                      const updated = await getMusicList();
                      setMusicList(updated.tracks);
                      setMusicId(String(t.id));
                      setResultMsg(`Extracted audio "${t.title}" and selected it!`);
                    })
                    .catch((err) => setError(err instanceof Error ? err.message : "Extraction failed"));
                }}
                className="px-3 py-1.5 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black cursor-pointer flex items-center gap-1"
              >
                <MusicIcon className="w-3.5 h-3.5" /> Extract Audio from #{previewMedia.id}
              </button>
            ) : null}
            <label
              className="px-3 py-1.5 border border-[#3F3F46] hover:border-[#FF86BE] text-white cursor-pointer flex items-center gap-1"
              title="Upload a separate audio/music file (.mp3, .wav, .aac, .m4a, .ogg, .flac)"
            >
              <Upload className="w-3.5 h-3.5 text-[#FF86BE]" /> Upload Audio File
              <input
                type="file"
                accept=".mp3,.wav,.aac,.m4a,.ogg,.flac,audio/*"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (!file) return;
                  setError(null);
                  setResultMsg(`Uploading audio "${file.name}"...`);
                  void uploadAudioFile(file)
                    .then(async (t) => {
                      const updated = await getMusicList();
                      setMusicList(updated.tracks);
                      setMusicId(String(t.id));
                      setResultMsg(`Uploaded "${t.title}" and locked audio beat/highs detection to it!`);
                    })
                    .catch((err) => setError(err instanceof Error ? err.message : "Audio upload failed"));
                }}
              />
            </label>
            <select
              value={aiMusic}
              onChange={(e) => setAiMusic(e.target.value as typeof aiMusic)}
              className="px-2.5 py-1.5 bg-[#161616] border border-[#262626] text-white"
              title="ElevenLabs music option"
            >
              <option value="own">Audio: Own / Selected Track</option>
              <option value="auto">Audio: Let Gemini Decide</option>
              <option value="compose">Audio: Compose with ElevenLabs</option>
            </select>
          </div>
          {musicId && (
            <label className="block space-y-1">
              <span className="text-[#A1A1AA]">Added Audio Mix Volume ({Math.round(musicVolume * 100)}%)</span>
              <input
                type="range"
                min={0.05}
                max={1.2}
                step={0.05}
                value={musicVolume}
                onChange={(e) => setMusicVolume(Number(e.target.value))}
                className="w-full accent-[#FF86BE]"
              />
            </label>
          )}
        </div>

        <details className="border border-[#262626] bg-[#0D0D0D] p-3 text-xs">
          <summary className="cursor-pointer text-[#D4D4D8]">Optional: Reference Photos, Client Brand &amp; Style Reference Reel</summary>
          <div className="mt-3 space-y-4">
            <RefPhotos ids={refIds} onChange={setRefIds} />
            <ClientPicker value={clientId} onChange={setClientId} />
            <ReferenceReel value={refReel} onChange={setRefReel} />
          </div>
        </details>

        {error && <div className="p-3 border border-red-500/50 bg-red-950/30 text-sm text-red-200">{error}</div>}
        {resultMsg && <div className="p-3 border border-emerald-500/40 bg-emerald-950/20 text-sm text-emerald-300">{resultMsg}</div>}
        <ProgressBanner taskId={renderTaskId} active={rendering} />

        <div className="flex flex-wrap gap-3 pt-1">
          <button
            type="button"
            disabled={!effectiveIds.length || rendering}
            onClick={() => void handleSendToAi()}
            className="flex-1 min-w-[260px] flex items-center justify-center gap-2 px-5 py-3 text-sm font-semibold bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-45 cursor-pointer"
          >
            {rendering ? <Loader2 className="w-4 h-4 animate-spin" /> : <Scissors className="w-4 h-4" />}
            <span>
              {rendering
                ? "Gemini AI is analyzing & editing…"
                : `Send ${effectiveIds.length} Video${effectiveIds.length === 1 ? "" : "s"} to Gemini AI Editor`}
            </span>
          </button>
          <button
            type="button"
            disabled={!effectiveIds.length || rendering}
            onClick={() => void handleAllThreeStyles()}
            className="flex items-center gap-2 px-4 py-3 text-xs border border-[#3F3F46] bg-[#161616] hover:border-[#FF86BE] text-white disabled:opacity-45 cursor-pointer"
          >
            <Sparkles className="w-4 h-4 text-[#FF86BE]" />
            <span>Make All 3 Styles</span>
          </button>
        </div>

        {!latestEdit && !manualTweak && effectiveIds.length > 0 && (
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setManualTweak(true)}
              className="text-xs text-[#A1A1AA] hover:text-[#FF86BE] underline cursor-pointer"
            >
              Skip AI and open CapCut Tweak Studio manually
            </button>
          </div>
        )}
      </section>

      {/* STEP 3: APPEARS AFTER GEMINI AI EDITS — AI RESULT + CAPCUT TWEAK STUDIO BELOW */}
      {edits.length > 0 && (
        <section className="border border-[#FF86BE]/50 bg-[#111111] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">
              Step 3A · Gemini AI Result ({edits.length} edit{edits.length > 1 ? "s" : ""})
            </h2>
            {edits.length > 1 && (
              <div className="flex flex-wrap gap-1.5 text-xs">
                {edits.map((ed, idx) => (
                  <button
                    key={ed.file ?? idx}
                    type="button"
                    onClick={() => setActiveEditIdx(idx)}
                    className={`px-2.5 py-1 border cursor-pointer ${
                      idx === activeEditIdx ? "bg-[#FF86BE] text-black border-[#FF86BE] font-semibold" : "bg-[#161616] text-white border-[#3F3F46]"
                    }`}
                  >
                    #{idx + 1} · {ed.style} ({ed.duration}s)
                  </button>
                ))}
              </div>
            )}
          </div>

          {latestEdit?.file && (
            <div className="space-y-3">
              <video key={latestEdit.file} src={quickFileUrl(latestEdit.file)} controls autoPlay className="w-full max-h-[65vh] bg-black border border-[#262626]" />
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#A1A1AA]">
                <span>
                  {latestEdit.style} · {latestEdit.format} · {latestEdit.duration}s · {latestEdit.cuts} cuts
                  {latestEdit.subtitles ? " · subtitles" : ""}
                  {latestEdit.audio_sync?.highs_detected
                    ? ` · ${latestEdit.audio_sync.bpm} BPM · ${latestEdit.audio_sync.cuts_synced_to_highs}/${latestEdit.audio_sync.highs_detected} cuts synced to audio highs`
                    : ""}
                </span>
                <a href={quickFileUrl(latestEdit.file, true)} download className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-white text-black font-semibold">
                  <Download className="w-3.5 h-3.5" /> Download AI Edit MP4
                </a>
              </div>
              {latestEdit.understood?.text && <p className="text-xs text-[#FF86BE]">Gemini understood: {latestEdit.understood.text}</p>}
              {latestEdit.plan && (
                <div className="text-xs text-[#A1A1AA] border border-[#262626] bg-[#0D0D0D] p-3 space-y-1">
                  <p className="text-white">
                    Plan: {latestEdit.plan.pace} pace · {latestEdit.plan.grade} grade · flashes {latestEdit.plan.flashes} · music {latestEdit.plan.music}
                    {latestEdit.plan.gemini_heard_audio ? " · Gemini heard audio" : ""}
                  </p>
                  {latestEdit.plan.audio_sync_strategy && (
                    <p className="text-[#FF86BE]">Audio sync: {latestEdit.plan.audio_sync_strategy}</p>
                  )}
                  {latestEdit.plan.skills_applied?.map((s) => (
                    <p key={s}>• {s}</p>
                  ))}
                </div>
              )}
              <EditFeedback key={`fb_${latestEdit.file}`} job={latestEdit} />
            </div>
          )}
        </section>
      )}

      {(Boolean(latestEdit?.file) || manualTweak) && (
        <section className="space-y-2 pt-2">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-mono uppercase tracking-widest text-[#FF86BE] flex items-center gap-1.5">
              <SlidersHorizontal className="w-3.5 h-3.5" /> Step 3B · Tweak AI Edit in CapCut Studio
            </h2>
            {!latestEdit && (
              <button
                type="button"
                onClick={() => setManualTweak(false)}
                className="text-xs text-[#A1A1AA] underline cursor-pointer"
              >
                Hide Manual Studio
              </button>
            )}
          </div>
          <CapCutStudio
            embedded
            title="Post-AI Tweak Studio (CapCut Timeline)"
            initialRatio={aspectRatio}
            initialMusicId={musicId ? Number(musicId) : null}
            initialRemoveOriginalAudio={removeOriginalAudio}
            syncToken={latestEdit?.file ?? `manual_${mediaList.length}_${effectiveIds.join(",")}`}
            initialClips={tweakClips}
          />
        </section>
      )}
    </div>
  );
}
