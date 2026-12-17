"use client";

import { useEffect, useRef, useState } from "react";
import {
  Check,
  CloudDownload,
  ExternalLink,
  Eye,
  Film,
  Loader2,
  Music,
  Play,
  Plus,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  browseDrive,
  deleteMedia,
  drivePreviewStreamUrl,
  extractAudioFromMedia,
  getBgJob,
  getTaskProgress,
  importDrive,
  isDriveUrl,
  mediaStreamUrl,
  uploadMediaWithProgress,
  type DriveFile,
  type SourceMedia,
} from "@/lib/api";

export interface MediaDeckPreviewProps {
  library: SourceMedia[];
  pickedIds: number[];
  previewMedia: SourceMedia | null;
  onSelectPreview: (m: SourceMedia | null) => void;
  onTogglePick: (m: SourceMedia) => void;
  onRemovePick: (id: number) => void;
  onClearPicks: () => void;
  onReloadLibrary: () => Promise<SourceMedia[] | undefined>;
  onAudioExtracted?: (trackTitle: string, trackId: number) => void;
  onAnalyzeAndEditDrive?: (url: string, opts: { fileIds?: string[]; maxVideos: number }) => void;
  driveEditBusy?: boolean;
}

export default function MediaDeckPreview({
  library,
  pickedIds,
  previewMedia,
  onSelectPreview,
  onTogglePick,
  onRemovePick,
  onClearPicks,
  onReloadLibrary,
  onAudioExtracted,
  onAnalyzeAndEditDrive,
  driveEditBusy = false,
}: MediaDeckPreviewProps) {
  const [deckTab, setDeckTab] = useState<"loaded" | "drive" | "upload">("loaded");
  const [driveMaxVideos, setDriveMaxVideos] = useState(8);

  // Local multi-upload state (with pre-upload preview)
  const [localFiles, setLocalFiles] = useState<File[]>([]);
  const [localPreviewIdx, setLocalPreviewIdx] = useState(0);
  const [localPreviewUrl, setLocalPreviewUrl] = useState<string | null>(null);
  const [rightsOk, setRightsOk] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<string | null>(null);

  // Google Drive pre-download browser & preview state
  const [driveUrl, setDriveUrl] = useState("");
  const [driveRightsOk, setDriveRightsOk] = useState(true);
  const [driveFiles, setDriveFiles] = useState<DriveFile[]>([]);
  const [drivePick, setDrivePick] = useState<string[]>([]);
  const [driveBusy, setDriveBusy] = useState(false);
  const [driveMsg, setDriveMsg] = useState<string | null>(null);
  const [drivePreview, setDrivePreview] = useState<DriveFile | null>(null);
  const [useDriveIframe, setUseDriveIframe] = useState(false);

  // Playlist mode when previewing multiple loaded videos sequentially
  const [sequencePlay, setSequencePlay] = useState(false);
  const previewVideoRef = useRef<HTMLVideoElement | null>(null);

  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const f = localFiles[localPreviewIdx] ?? localFiles[0];
    if (!f) {
      setLocalPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(f);
    setLocalPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [localFiles, localPreviewIdx]);

  const activePreview =
    previewMedia ??
    (pickedIds.length > 0 ? library.find((m) => m.id === pickedIds[0]) ?? null : library[0] ?? null);

  async function runDriveTask(start: () => Promise<{ task_id: string }>) {
    setDriveBusy(true);
    setErr(null);
    setDriveMsg("Starting...");
    try {
      const { task_id } = await start();
      for (;;) {
        await new Promise((r) => setTimeout(r, 2000));
        const [p, j] = await Promise.all([getTaskProgress(task_id).catch(() => null), getBgJob(task_id)]);
        if (p) setDriveMsg(`${p.step} · ${p.percent}%${p.detail ? ` · ${p.detail}` : ""}`);
        if (j.status === "failed") throw new Error(j.error ?? "Drive operation failed");
        if (j.status === "done") {
          if (j.files) {
            setDriveFiles(j.files);
            const notDownloaded = j.files.filter((f) => !f.already_downloaded);
            setDrivePick(notDownloaded.slice(0, 5).map((f) => f.id));
            const alreadyCnt = j.files.filter((f) => f.already_downloaded).length;
            setDriveMsg(
              `Found ${j.files.length} Drive video(s): ${alreadyCnt} already downloaded, ${notDownloaded.length} available to download. Preview any video before downloading!`
            );
            return;
          }
          await onReloadLibrary();
          setDriveFiles((prev) =>
            prev.map((f) => (drivePick.includes(f.id) ? { ...f, already_downloaded: true } : f))
          );
          setDriveMsg(`Downloaded ${j.imported ?? 0} video(s) into your library. Click "+ Add" on Loaded tab to use them.`);
          setDeckTab("loaded");
          return;
        }
      }
    } catch (e) {
      setDriveMsg(null);
      setErr(e instanceof Error ? e.message : "Drive task failed");
    } finally {
      setDriveBusy(false);
    }
  }

  async function handleLocalUpload() {
    if (!localFiles.length || !rightsOk) return;
    setUploading(true);
    setErr(null);
    const added: SourceMedia[] = [];
    const failed: string[] = [];
    try {
      for (let i = 0; i < localFiles.length; i++) {
        const f = localFiles[i];
        setUploadProgress(`Uploading ${i + 1}/${localFiles.length}: ${f.name} (0%)`);
        const fd = new FormData();
        fd.append("file", f);
        fd.append("permission_confirmed", "true");
        try {
          const res = await uploadMediaWithProgress(fd, (pct) =>
            setUploadProgress(`Uploading ${i + 1}/${localFiles.length}: ${f.name} (${pct}%)`)
          );
          added.push(res);
        } catch (e) {
          failed.push(`${f.name}: ${e instanceof Error ? e.message : "Upload failed"}`);
        }
      }
      setLocalFiles([]);
      setLocalPreviewIdx(0);
      await onReloadLibrary();
      if (added.length > 0) {
        onSelectPreview(added[added.length - 1]);
        for (const a of added) {
          if (!pickedIds.includes(a.id)) onTogglePick(a);
        }
        setMsg(`Loaded & selected ${added.length} video(s) individually into your edit!`);
        setDeckTab("loaded");
      }
      if (failed.length > 0) setErr(failed.join("; "));
    } finally {
      setUploadProgress(null);
      setUploading(false);
    }
  }

  const alreadyInDriveCount = driveFiles.filter((f) => f.already_downloaded).length;
  const toDownloadCount = driveFiles.filter((f) => !f.already_downloaded).length;

  return (
    <div className="border border-[#262626] bg-[#111111] p-4 space-y-4">
      {/* Top Status Bar: Clear visibility of Downloaded/Loaded vs Drive-to-Download */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#262626] pb-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="px-2.5 py-1 bg-[#161616] border border-[#262626] text-white font-medium">
            Downloaded &amp; Loaded: <strong className="text-[#FF86BE]">{library.length}</strong>
          </span>
          <span className="px-2.5 py-1 bg-[#161616] border border-[#FF86BE]/60 text-white font-medium">
            Selected for This Edit: <strong className="text-[#FF86BE]">{pickedIds.length}</strong>
          </span>
          {driveFiles.length > 0 && (
            <span className="px-2.5 py-1 bg-[#161616] border border-amber-500/40 text-amber-300 font-medium">
              Going to Download (Drive): <strong>{drivePick.length}</strong> / {toDownloadCount} new ({alreadyInDriveCount} already downloaded)
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => setDeckTab("loaded")}
            className={`px-3 py-1.5 border cursor-pointer flex items-center gap-1.5 ${
              deckTab === "loaded" ? "bg-[#FF86BE] text-black border-[#FF86BE] font-semibold" : "bg-[#161616] text-[#D4D4D8] border-[#262626]"
            }`}
          >
            <Film className="w-3.5 h-3.5" /> Downloaded Library ({library.length})
          </button>
          <button
            type="button"
            onClick={() => setDeckTab("drive")}
            className={`px-3 py-1.5 border cursor-pointer flex items-center gap-1.5 ${
              deckTab === "drive" ? "bg-[#FF86BE] text-black border-[#FF86BE] font-semibold" : "bg-[#161616] text-[#D4D4D8] border-[#262626]"
            }`}
          >
            <CloudDownload className="w-3.5 h-3.5" /> Google Drive Preview &amp; Download
          </button>
          <button
            type="button"
            onClick={() => setDeckTab("upload")}
            className={`px-3 py-1.5 border cursor-pointer flex items-center gap-1.5 ${
              deckTab === "upload" ? "bg-[#FF86BE] text-black border-[#FF86BE] font-semibold" : "bg-[#161616] text-[#D4D4D8] border-[#262626]"
            }`}
          >
            <Upload className="w-3.5 h-3.5" /> Upload Videos from PC
          </button>
        </div>
      </div>

      {err && <div className="p-2.5 border border-red-500/50 bg-red-950/30 text-xs text-red-200">{err}</div>}
      {msg && <div className="p-2.5 border border-emerald-500/40 bg-emerald-950/20 text-xs text-emerald-300">{msg}</div>}

      {/* Selected Queue Strip (#1, #2, #3...) with Click-to-Preview */}
      {pickedIds.length > 0 && (
        <div className="p-2.5 border border-[#FF86BE]/60 bg-[#1F1218]/60 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-white font-medium">
              Currently Loaded in This Edit ({pickedIds.length} clip{pickedIds.length > 1 ? "s" : ""}, click any to preview):
            </span>
            <div className="flex items-center gap-3">
              {pickedIds.length > 1 && (
                <button
                  type="button"
                  onClick={() => {
                    const first = library.find((m) => m.id === pickedIds[0]);
                    if (first) {
                      onSelectPreview(first);
                      setSequencePlay(true);
                      setTimeout(() => void previewVideoRef.current?.play().catch(() => undefined), 150);
                    }
                  }}
                  className="text-[#FF86BE] hover:underline flex items-center gap-1 cursor-pointer font-semibold"
                >
                  <Play className="w-3 h-3" /> Play All (#1 → #{pickedIds.length})
                </button>
              )}
              <button type="button" onClick={onClearPicks} className="text-[#A1A1AA] hover:text-white underline cursor-pointer">
                Clear selected
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {pickedIds.map((id, i) => {
              const m = library.find((x) => x.id === id);
              if (!m) return null;
              return (
                <div
                  key={id}
                  className={`flex items-center gap-1.5 px-2 py-1 border text-xs ${
                    activePreview?.id === id ? "border-[#FF86BE] bg-[#161616] text-white" : "border-[#3F3F46] bg-[#0D0D0D] text-[#D4D4D8]"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setSequencePlay(false);
                      onSelectPreview(m);
                    }}
                    className="cursor-pointer hover:text-white flex items-center gap-1"
                  >
                    <span className="font-mono text-[#FF86BE]">#{i + 1}</span>
                    <span>{m.file_name}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onRemovePick(id)}
                    className="text-[#A1A1AA] hover:text-red-400 cursor-pointer"
                    title="Remove from edit"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB 1: DOWNLOADED & LOADED LIBRARY + LIVE PREVIEW SCREEN */}
      {deckTab === "loaded" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left: Video Library Cards with + Add & Play Preview */}
          <div className="lg:col-span-7 space-y-2">
            <div className="text-[11px] uppercase tracking-wider text-[#A1A1AA]">
              Click any video to preview · Click <strong className="text-[#FF86BE]">+ Add</strong> to add multiple clips without combining
            </div>
            {library.length === 0 ? (
              <div className="p-6 border border-[#262626] bg-[#0D0D0D] text-xs text-[#A1A1AA] text-center space-y-2">
                <p>No videos downloaded/uploaded yet.</p>
                <div className="flex justify-center gap-2">
                  <button type="button" onClick={() => setDeckTab("upload")} className="px-3 py-1.5 bg-[#FF86BE] text-black font-semibold cursor-pointer">
                    Upload from PC
                  </button>
                  <button type="button" onClick={() => setDeckTab("drive")} className="px-3 py-1.5 border border-[#3F3F46] text-white cursor-pointer">
                    Load from Google Drive
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 max-h-[380px] overflow-y-auto pr-1">
                {library.map((m) => {
                  const order = pickedIds.indexOf(m.id);
                  const isPicked = order >= 0;
                  const isPrev = activePreview?.id === m.id;
                  return (
                    <div
                      key={m.id}
                      onClick={() => {
                        setSequencePlay(false);
                        onSelectPreview(m);
                      }}
                      className={`border-2 bg-[#0D0D0D] overflow-hidden cursor-pointer transition-colors ${
                        isPrev || isPicked ? "border-[#FF86BE]" : "border-[#262626] hover:border-[#52525B]"
                      }`}
                    >
                      <div className="relative aspect-video bg-black">
                        <video
                          src={`${mediaStreamUrl(m.id)}#t=${Math.min(5, (m.duration_seconds ?? 10) / 2)}`}
                          preload="metadata"
                          muted
                          playsInline
                          className="w-full h-full object-cover"
                        />
                        <span className="absolute top-1 left-1 px-1.5 py-0.5 text-[10px] font-mono bg-emerald-950/90 text-emerald-300 border border-emerald-500/40">
                          DOWNLOADED
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectPreview(m);
                            onTogglePick(m);
                          }}
                          className={`absolute top-1 right-1 px-2 py-0.5 text-[11px] font-bold flex items-center gap-0.5 cursor-pointer ${
                            isPicked ? "bg-[#FF86BE] text-black" : "bg-black/85 text-white border border-[#52525B] hover:border-[#FF86BE]"
                          }`}
                        >
                          {isPicked ? (
                            <>
                              <Check className="w-3 h-3" /> #{order + 1}
                            </>
                          ) : (
                            <>
                              <Plus className="w-3 h-3" /> Add
                            </>
                          )}
                        </button>
                        {m.duration_seconds ? (
                          <span className="absolute bottom-1 right-1 px-1.5 py-0.5 text-[10px] font-mono bg-black/80 text-white">
                            {m.duration_seconds.toFixed(1)}s
                          </span>
                        ) : null}
                      </div>
                      <div className={`px-2 py-1.5 text-[11px] truncate ${isPrev ? "bg-[#1F1218] text-white" : "text-[#D4D4D8]"}`}>
                        #{m.id} · {m.file_name}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Dedicated Live Preview Monitor for Loaded Video */}
          <div className="lg:col-span-5 border border-[#262626] bg-[#0D0D0D] p-3 space-y-2.5 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-1.5 text-xs">
              <span className="text-[#FF86BE] font-semibold flex items-center gap-1.5">
                <Eye className="w-3.5 h-3.5 shrink-0" />
                {sequencePlay ? "Playing Multi-Video Sequence" : "Downloaded Video Preview"}
              </span>
              {activePreview && (
                <span className="text-[11px] font-mono text-[#A1A1AA] truncate">
                  #{activePreview.id} · {activePreview.width ?? "?"}×{activePreview.height ?? "?"} · {activePreview.has_audio ? "Audio OK" : "No Audio"}
                </span>
              )}
            </div>

            {activePreview ? (
              <>
                <video
                  ref={previewVideoRef}
                  key={activePreview.id}
                  src={mediaStreamUrl(activePreview.id)}
                  controls
                  playsInline
                  onEnded={() => {
                    if (!sequencePlay || pickedIds.length < 2) return;
                    const idx = pickedIds.indexOf(activePreview.id);
                    const nextId = pickedIds[idx + 1];
                    if (nextId !== undefined) {
                      const nxt = library.find((m) => m.id === nextId);
                      if (nxt) {
                        onSelectPreview(nxt);
                        setTimeout(() => void previewVideoRef.current?.play().catch(() => undefined), 150);
                      }
                    } else {
                      setSequencePlay(false);
                    }
                  }}
                  className="w-full max-h-64 bg-black border border-[#262626]"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-white truncate font-medium flex-1">{activePreview.file_name}</div>
                  <div className="flex items-center gap-1 text-[11px] shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        const v = previewVideoRef.current;
                        if (v) v.currentTime = Math.max(0, v.currentTime - 10);
                      }}
                      className="px-2 py-0.5 border border-[#3F3F46] bg-[#161616] text-white hover:border-[#FF86BE] cursor-pointer"
                    >
                      -10s
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const v = previewVideoRef.current;
                        if (v) v.currentTime = Math.min(v.duration || 9999, v.currentTime + 10);
                      }}
                      className="px-2 py-0.5 border border-[#3F3F46] bg-[#161616] text-white hover:border-[#FF86BE] cursor-pointer"
                    >
                      +10s
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => onTogglePick(activePreview)}
                    className={`px-3 py-1.5 font-semibold cursor-pointer flex items-center gap-1 ${
                      pickedIds.includes(activePreview.id)
                        ? "bg-white text-black"
                        : "bg-[#FF86BE] text-black"
                    }`}
                  >
                    {pickedIds.includes(activePreview.id) ? (
                      <>
                        <Check className="w-3.5 h-3.5" /> Selected (#{pickedIds.indexOf(activePreview.id) + 1})
                      </>
                    ) : (
                      <>
                        <Plus className="w-3.5 h-3.5" /> Add to Edit
                      </>
                    )}
                  </button>
                  {activePreview.has_audio ? (
                    <button
                      type="button"
                      onClick={() => {
                        setMsg("Extracting clean audio track...");
                        void extractAudioFromMedia(activePreview.id)
                          .then((t) => {
                            setMsg(`Extracted audio saved: "${t.title}"`);
                            onAudioExtracted?.(t.title, t.id);
                          })
                          .catch((e) => setErr(e instanceof Error ? e.message : "Extraction failed"));
                      }}
                      className="px-2.5 py-1.5 border border-[#262626] bg-[#161616] text-white hover:border-[#FF86BE] cursor-pointer flex items-center gap-1"
                    >
                      <Music className="w-3.5 h-3.5 text-[#FF86BE]" /> Extract Audio
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      if (!confirm(`Delete "${activePreview.file_name}" from library?`)) return;
                      void deleteMedia(activePreview.id)
                        .then(async () => {
                          onRemovePick(activePreview.id);
                          onSelectPreview(null);
                          await onReloadLibrary();
                        })
                        .catch((e) => setErr(e instanceof Error ? e.message : "Delete failed"));
                    }}
                    className="px-2.5 py-1.5 border border-red-500/40 text-red-300 hover:bg-red-500/10 cursor-pointer flex items-center gap-1 ml-auto"
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Delete
                  </button>
                </div>
              </>
            ) : (
              <div className="h-48 flex items-center justify-center text-xs text-[#71717A] border border-dashed border-[#262626]">
                Select or upload a video to preview it here.
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: PREVIEW BEFORE DOWNLOAD (GOOGLE DRIVE) */}
      {deckTab === "drive" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              value={driveUrl}
              onChange={(e) => setDriveUrl(e.target.value)}
              placeholder="Paste Google Drive folder or file link (shared as 'Anyone with the link')"
              className="flex-1 min-w-[260px] px-3 py-2 text-xs bg-[#0D0D0D] border border-[#3F3F46] text-white focus:outline-none focus:border-[#FF86BE]"
            />
            <button
              type="button"
              disabled={driveBusy || driveEditBusy || !isDriveUrl(driveUrl.trim())}
              onClick={() => void runDriveTask(() => browseDrive(driveUrl.trim()))}
              className="px-3.5 py-2 text-xs border border-[#3F3F46] bg-[#161616] text-white hover:border-[#FF86BE] disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
            >
              {driveBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Eye className="w-3.5 h-3.5" />}
              Preview What&apos;s in Drive
            </button>
            {onAnalyzeAndEditDrive && (
              <button
                type="button"
                disabled={driveBusy || driveEditBusy || !driveRightsOk || !isDriveUrl(driveUrl.trim())}
                onClick={() => onAnalyzeAndEditDrive(driveUrl.trim(), { maxVideos: driveMaxVideos })}
                className="px-4 py-2 text-xs font-semibold bg-[#FF86BE] hover:bg-[#ff6eb1] text-black disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
                title="Gemini analyzes every video in this Drive folder/file, downloads the best clips, and creates an AI edit"
              >
                {driveEditBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Film className="w-3.5 h-3.5" />}
                Analyze Entire Drive &amp; Make Edit
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <label className="flex items-center gap-2 text-[#D4D4D8]">
              <input type="checkbox" checked={driveRightsOk} onChange={(e) => setDriveRightsOk(e.target.checked)} />
              <span>These Drive videos are mine, or I have permission to edit them.</span>
            </label>
            {onAnalyzeAndEditDrive && (
              <label className="flex items-center gap-2 text-[#A1A1AA]">
                <span>Folder scope:</span>
                <select
                  value={driveMaxVideos}
                  onChange={(e) => setDriveMaxVideos(Number(e.target.value))}
                  className="px-2 py-1 bg-[#0D0D0D] border border-[#3F3F46] text-white"
                >
                  <option value={5}>Top 5 Gemini picks</option>
                  <option value={8}>Top 8 Gemini picks</option>
                  <option value={15}>Top 15 / Entire folder</option>
                  <option value={20}>All (up to 20 videos)</option>
                </select>
              </label>
            )}
          </div>
          {driveMsg && <p className="text-xs text-[#FF86BE] font-mono">{driveMsg}</p>}

          {/* Pre-download Video Running Preview Screen */}
          {drivePreview && (
            <div className="border border-[#FF86BE] bg-[#0D0D0D] p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="px-2 py-0.5 bg-amber-500/20 text-amber-300 font-mono text-[10px] shrink-0">
                    {drivePreview.already_downloaded ? "ALREADY DOWNLOADED ✓" : "GOING TO DOWNLOAD (STREAM PREVIEW)"}
                  </span>
                  <span className="text-white font-semibold truncate">{drivePreview.name}</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setUseDriveIframe((v) => !v)}
                    className="px-2 py-1 border border-[#3F3F46] text-[#A1A1AA] hover:text-white cursor-pointer"
                  >
                    {useDriveIframe ? "Switch to Direct Video Player" : "Fallback: Drive Embed Player"}
                  </button>
                  <a
                    href={`https://drive.google.com/file/d/${drivePreview.id}/view`}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2 py-1 border border-[#3F3F46] text-[#FF86BE] flex items-center gap-1"
                  >
                    Open in Drive <ExternalLink className="w-3 h-3" />
                  </a>
                  <button
                    type="button"
                    onClick={() => setDrivePreview(null)}
                    className="text-[#A1A1AA] hover:text-white cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {drivePreview.already_downloaded && drivePreview.media_id ? (
                <video
                  key={`local-${drivePreview.media_id}`}
                  src={mediaStreamUrl(drivePreview.media_id)}
                  controls
                  autoPlay
                  playsInline
                  className="w-full max-h-80 bg-black border border-[#262626]"
                />
              ) : useDriveIframe ? (
                <iframe
                  src={`https://drive.google.com/file/d/${drivePreview.id}/preview`}
                  className="w-full aspect-video max-h-80 border border-[#262626]"
                  allow="autoplay"
                  title="Drive embed preview"
                />
              ) : (
                <video
                  key={`drv-${drivePreview.id}`}
                  src={drivePreviewStreamUrl(drivePreview.id)}
                  controls
                  autoPlay
                  playsInline
                  onError={() => setUseDriveIframe(true)}
                  className="w-full max-h-80 bg-black border border-[#262626]"
                />
              )}

              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="text-[#71717A]">
                  {drivePreview.already_downloaded
                    ? "This video is already saved on your PC — no duplicate download needed."
                    : "Streaming directly from Google Drive so you can watch it run properly BEFORE downloading."}
                </span>
                {!drivePreview.already_downloaded && (
                  <button
                    type="button"
                    onClick={() =>
                      setDrivePick((p) => (p.includes(drivePreview.id) ? p.filter((x) => x !== drivePreview.id) : [...p, drivePreview.id]))
                    }
                    className="px-3 py-1.5 bg-[#FF86BE] text-black font-semibold cursor-pointer"
                  >
                    {drivePick.includes(drivePreview.id) ? "Selected to Download ✓" : "Mark to Download"}
                  </button>
                )}
              </div>
            </div>
          )}

          {driveFiles.length > 0 && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5 max-h-[380px] overflow-y-auto pr-1">
                {driveFiles.map((f) => {
                  const picked = drivePick.includes(f.id);
                  return (
                    <div
                      key={f.id}
                      className={`border bg-[#0D0D0D] overflow-hidden ${
                        picked ? "border-[#FF86BE]" : f.already_downloaded ? "border-emerald-500/40" : "border-[#262626]"
                      }`}
                    >
                      <div className="relative aspect-video bg-[#111]">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src={f.thumb} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover" />
                        <span
                          className={`absolute top-1 left-1 px-1.5 py-0.5 text-[10px] font-mono ${
                            f.already_downloaded
                              ? "bg-emerald-950/90 text-emerald-300 border border-emerald-500/40"
                              : "bg-amber-950/90 text-amber-300 border border-amber-500/40"
                          }`}
                        >
                          {f.already_downloaded ? "DOWNLOADED ✓" : "NOT DOWNLOADED"}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setUseDriveIframe(false);
                            setDrivePreview(f);
                          }}
                          className="absolute bottom-1 right-1 px-2 py-0.5 bg-black/85 text-white text-[11px] border border-[#FF86BE] hover:bg-[#FF86BE] hover:text-black cursor-pointer flex items-center gap-1"
                        >
                          <Play className="w-3 h-3" /> Preview
                        </button>
                      </div>
                      <div className="p-2 space-y-1.5 text-[11px]">
                        <div className="text-white truncate font-medium" title={f.name}>
                          {f.name}
                        </div>
                        {f.score ? <div className="text-[#FF86BE]">Score {f.score} · {f.style}</div> : null}
                        {f.already_downloaded && f.media_id ? (
                          <button
                            type="button"
                            onClick={() => {
                              const m = library.find((x) => x.id === f.media_id);
                              if (m) {
                                onSelectPreview(m);
                                if (!pickedIds.includes(m.id)) onTogglePick(m);
                                setDeckTab("loaded");
                              }
                            }}
                            className="w-full py-1 border border-emerald-500/50 text-emerald-300 hover:bg-emerald-500/10 cursor-pointer"
                          >
                            Use Already Downloaded
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setDrivePick((p) => (picked ? p.filter((x) => x !== f.id) : [...p, f.id]))}
                            className={`w-full py-1 border cursor-pointer ${
                              picked ? "bg-[#FF86BE] text-black border-[#FF86BE] font-semibold" : "bg-[#161616] text-[#D4D4D8] border-[#3F3F46]"
                            }`}
                          >
                            {picked ? "Queued to Download ✓" : "+ Queue for Download"}
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setDrivePick(driveFiles.filter((f) => !f.already_downloaded).map((f) => f.id))}
                  className="px-3 py-1.5 border border-[#3F3F46] text-white cursor-pointer"
                >
                  Select All New ({toDownloadCount})
                </button>
                <button type="button" onClick={() => setDrivePick([])} className="px-3 py-1.5 border border-[#3F3F46] text-[#A1A1AA] cursor-pointer">
                  Clear
                </button>
                <button
                  type="button"
                  disabled={driveBusy || driveEditBusy || !drivePick.length || !driveRightsOk}
                  onClick={() => void runDriveTask(() => importDrive(driveUrl.trim(), drivePick))}
                  className="px-4 py-1.5 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black font-semibold disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
                >
                  <CloudDownload className="w-3.5 h-3.5" />
                  Download {drivePick.length} Selected
                </button>
                {onAnalyzeAndEditDrive && (
                  <button
                    type="button"
                    disabled={driveBusy || driveEditBusy || !drivePick.length || !driveRightsOk}
                    onClick={() => onAnalyzeAndEditDrive(driveUrl.trim(), { fileIds: drivePick, maxVideos: drivePick.length })}
                    className="px-4 py-1.5 bg-[#FF86BE] text-black font-semibold disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
                  >
                    {driveEditBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Film className="w-3.5 h-3.5" />}
                    AI Edit {drivePick.length} Ticked Drive Video{drivePick.length === 1 ? "" : "s"}
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: LOCAL PC MULTI-FILE UPLOAD WITH PRE-UPLOAD PREVIEW */}
      {deckTab === "upload" && (
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="file"
              accept=".mp4,.mov,.mkv,.webm,.m4v,.avi,video/*"
              multiple
              onChange={(e) => {
                const picked = Array.from(e.target.files ?? []);
                if (picked.length) setLocalFiles((prev) => [...prev, ...picked]);
                e.currentTarget.value = "";
              }}
              className="text-xs text-[#A1A1AA] file:mr-3 file:px-3 file:py-1.5 file:border-0 file:bg-[#27272A] file:text-white"
            />
            <label className="px-3 py-1.5 border border-[#3F3F46] text-white cursor-pointer inline-flex items-center gap-1.5">
              <Upload className="w-3.5 h-3.5" /> Add Whole Folder
              <input
                type="file"
                multiple
                className="hidden"
                {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
                onChange={(e) => {
                  const vids = Array.from(e.target.files ?? []).filter((f) => /\.(mp4|mov|mkv|webm|m4v|avi)$/i.test(f.name));
                  if (vids.length) setLocalFiles((prev) => [...prev, ...vids]);
                  e.currentTarget.value = "";
                }}
              />
            </label>
          </div>

          {localFiles.length > 0 && (
            <div className="p-3 border border-[#262626] bg-[#0D0D0D] space-y-2">
              <div className="flex items-center justify-between text-[#A1A1AA]">
                <span>{localFiles.length} queued — click any file to watch it before uploading</span>
                <button type="button" onClick={() => setLocalFiles([])} className="underline text-[#FF86BE] cursor-pointer">
                  Clear
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {localFiles.map((f, idx) => (
                  <button
                    key={`${f.name}-${idx}`}
                    type="button"
                    onClick={() => setLocalPreviewIdx(idx)}
                    className={`px-2 py-1 border cursor-pointer ${
                      idx === localPreviewIdx ? "border-[#FF86BE] bg-[#1F1218] text-white" : "border-[#262626] text-[#A1A1AA]"
                    }`}
                  >
                    {f.name} ({(f.size / (1024 * 1024)).toFixed(1)} MB)
                  </button>
                ))}
              </div>
              {localPreviewUrl && (
                <video key={localPreviewUrl} src={localPreviewUrl} controls className="w-full max-h-60 bg-black border border-[#262626]" />
              )}
            </div>
          )}

          <label className="flex items-center gap-2 text-[#D4D4D8]">
            <input type="checkbox" checked={rightsOk} onChange={(e) => setRightsOk(e.target.checked)} />
            <span>I confirm I own or have permission to edit these videos.</span>
          </label>
          {uploadProgress && <p className="font-mono text-[#FF86BE]">{uploadProgress}</p>}
          <button
            type="button"
            disabled={!localFiles.length || !rightsOk || uploading}
            onClick={() => void handleLocalUpload()}
            className="px-4 py-2 bg-[#FF86BE] text-black font-semibold disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
          >
            {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
            Upload {localFiles.length || ""} Video{localFiles.length === 1 ? "" : "s"} Individually
          </button>
        </div>
      )}
    </div>
  );
}
