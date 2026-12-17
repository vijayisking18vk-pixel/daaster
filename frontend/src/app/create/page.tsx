"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import CaptionReview from "@/components/CaptionReview";
import EditFeedback from "@/components/EditFeedback";
import ClientPicker from "@/components/ClientPicker";
import ReferenceReel from "@/components/ReferenceReel";
import PreferencesPanel from "@/components/PreferencesPanel";
import MediaDeckPreview from "@/components/MediaDeckPreview";
import CapCutStudio, { type InitialStudioClip } from "@/components/CapCutStudio";
import { Search, Wand2, Download, ExternalLink, CheckCircle2, Loader2, RotateCcw, FileText, Trophy, Music, Upload, Volume2, VolumeX, SlidersHorizontal } from "lucide-react";
import {
  DiscoveryCandidate,
  SourceMedia,
  MusicTrack,
  getDiscoveredVideos,
  getMediaList,
  getMusicList,
  getQuickJob,
  getTaskProgress,
  getEditingGuides,
  mediaStreamUrl,
  drivePreviewStreamUrl,
  uploadEditingGuide,
  extractAudioFromMedia,
  uploadAudioFile,
  importQuickLinks,
  LinkItem,
  QuickJob,
  quickFileUrl,
  searchDiscovery,
  startDriveAutoEdit,
  startQuickEdit,
  importDrive,
  browseDrive,
  type DriveFile,
  rankLibrary,
  getRankings,
  getBgJob,
  isDriveUrl,
  VideoRanking,
} from "@/lib/api";
import { RefPhotos } from "@/components/RefPhotos";

type Format = "vertical" | "landscape" | "square";
type Style = "mass" | "smooth" | "speech";
const STYLES: { key: Style; label: string; hint: string }[] = [
  { key: "mass", label: "Mass Reel", hint: "Hard cuts on the beat · white flashes · punch-ins · payoff hold (your .md guide)" },
  { key: "smooth", label: "Smooth Montage", hint: "Beat-synced cuts with smooth transitions" },
  { key: "speech", label: "Speech / Dialogue", hint: "Best spoken part · jump-zooms on each sentence · best with subtitles" },
];
const LENGTHS = [15, 30, 34, 60];
const toSec = (v: string): number | undefined => {
  const t = v.trim();
  if (!t) return undefined;
  const parts = t.split(":").map(Number);
  if (parts.some((n) => Number.isNaN(n))) return undefined;
  return parts.length === 2 ? parts[0] * 60 + parts[1] : parts[0];
};
const FORMATS: { key: Format; label: string; hint: string }[] = [
  { key: "vertical", label: "Vertical", hint: "Reels · Shorts · TikTok" },
  { key: "landscape", label: "Wide", hint: "YouTube" },
  { key: "square", label: "Square", hint: "Feed posts" },
];

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: React.ReactNode }) {
  return (
    <section className="border border-[#262626] bg-[#141414] p-6">
      <div className="flex items-center gap-3 mb-4">
        <span
          className={`w-8 h-8 flex items-center justify-center text-sm font-semibold ${
            done ? "bg-[#FF86BE] text-black" : "border border-[#3F3F46] text-[#A1A1AA]"
          }`}
        >
          {done ? <CheckCircle2 className="w-4 h-4" /> : n}
        </span>
        <h2 className="text-lg text-white">{title}</h2>
      </div>
      {children}
    </section>
  );
}

const btn = "inline-flex items-center justify-center gap-2 px-5 py-3 text-sm font-medium transition-colors disabled:opacity-40";
const primary = `${btn} bg-[#FF86BE] text-black hover:bg-[#ff9fcb]`;
const ghost = `${btn} border border-[#3F3F46] text-[#E4E4E7] hover:bg-[#1C1C1C]`;

export default function QuickCreatePage() {
  // Step 1 - find
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<DiscoveryCandidate[]>([]);
  const [docUrl, setDocUrl] = useState("");
  const [pasted, setPasted] = useState("");
  const [links, setLinks] = useState<LinkItem[]>([]);
  const [importing, setImporting] = useState(false);
  const [driveOk, setDriveOk] = useState(false);
  const [rankings, setRankings] = useState<VideoRanking[]>([]);
  const [bgMsg, setBgMsg] = useState<string | null>(null);
  const [bgBusy, setBgBusy] = useState(false);
  // Step 2 - video
  const [library, setLibrary] = useState<SourceMedia[]>([]);
  const [selected, setSelected] = useState<SourceMedia | null>(null);
  const [sfxOn, setSfxOn] = useState(false);
  const [refReel, setRefReel] = useState<string | null>(null);
  const [keepWhole, setKeepWhole] = useState(false);
  const [clientId, setClientId] = useState<number | null>(null);
  const [mgMode, setMgMode] = useState<"auto" | "rich" | "off">("off");
  const [multiIds, setMultiIds] = useState<number[]>([]);
  const [extractMsg, setExtractMsg] = useState<string | null>(null);
  const [chatHistory, setChatHistory] = useState<{ role: string; content: string }[]>([]);
  // Step 3 - make
  const [length, setLength] = useState(30);
  const [fromT, setFromT] = useState("");
  const [toT, setToT] = useState("");
  const [subs, setSubs] = useState(false);
  const [karaoke, setKaraoke] = useState(false);
  const [threeVersions, setThreeVersions] = useState(false);
  const [follow, setFollow] = useState(true);
  const [vIdx, setVIdx] = useState(0);
  const [aiMusic, setAiMusic] = useState<boolean | undefined>(undefined);
  const [musicList, setMusicList] = useState<MusicTrack[]>([]);
  const [musicId, setMusicId] = useState<number | null>(null);
  const [musicVol, setMusicVol] = useState<number>(0.35);
  const [removeOriginalAudio, setRemoveOriginalAudio] = useState(false);
  const [showTweakStudio, setShowTweakStudio] = useState(false);
  const [instructions, setInstructions] = useState("");
  const [refIds, setRefIds] = useState<string[]>([]);
  const [format, setFormat] = useState<Format>("vertical");
  const [style, setStyle] = useState<Style>("mass");
  const [guides, setGuides] = useState<{ name: string; chars: number }[]>([]);
  const [guideMsg, setGuideMsg] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ step: string; percent: number } | null>(null);
  const [job, setJob] = useState<QuickJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const poll = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadLibrary = useCallback(async (): Promise<SourceMedia[] | undefined> => {
    try {
      const res = await getMediaList();
      const lib = res.media.filter((m) => m.permission_confirmed);
      setLibrary(lib);
      return lib;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load your videos");
    }
  }, []);

  useEffect(() => {
    let alive = true;
    getEditingGuides()
      .then((res) => {
        if (alive) setGuides(res.guides);
      })
      .catch(() => undefined);
    getRankings()
      .then((res) => {
        if (alive) setRankings(res.rankings);
      })
      .catch(() => undefined);
    getMediaList()
      .then((res) => {
        if (alive) setLibrary(res.media.filter((m) => m.permission_confirmed));
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : "Could not load your videos");
      });
    getMusicList()
      .then((res) => {
        if (alive) setMusicList(res.tracks);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
      if (poll.current) clearInterval(poll.current);
    };
  }, []);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      await searchDiscovery({ query: query.trim(), max_results: 12 });
      const res = await getDiscoveredVideos({ q: query.trim(), sort_by: "highest_ranked" });
      setResults(res.videos.slice(0, 12));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed");
    } finally {
      setSearching(false);
    }
  }

  const [driveFiles, setDriveFiles] = useState<DriveFile[]>([]);
  const [drivePreview, setDrivePreview] = useState<DriveFile | null>(null);
  const [drivePick, setDrivePick] = useState<string[]>([]);

  async function runBg(start: () => Promise<{ task_id: string }>) {
    setBgBusy(true);
    setError(null);
    setBgMsg("Starting…");
    try {
      const { task_id } = await start();
      for (;;) {
        await new Promise((r) => setTimeout(r, 3000));
        const [p, j] = await Promise.all([getTaskProgress(task_id).catch(() => null), getBgJob(task_id)]);
        if (p) setBgMsg(`${p.step} · ${p.percent}%${p.detail ? ` · ${p.detail}` : ""}`);
        if (j.status === "failed") throw new Error(j.error ?? "Failed");
        if (j.status === "done") {
          if (j.media_id) {
            const lib = await loadLibrary();
            const made = lib?.find((m) => m.id === j.media_id);
            if (made) setSelected(made);
            setMultiIds([]);
            setBgMsg("Combined into one video. It's selected - now make your clip in step 3.");
            return;
          }
          if (j.files) {
            setDriveFiles(j.files);
            setDrivePick(j.files.slice(0, 5).map((f) => f.id));
            setBgMsg(`Found ${j.files.length} videos. Nothing downloaded yet: Gemini's top picks are ticked. Change the picks, then import.`);
            return;
          }
          if (j.rankings) setRankings((await getRankings()).rankings);
          await loadLibrary();
          setBgMsg(
            j.imported !== undefined
              ? `Imported ${j.imported} videos from Drive and ranked them. Best ones are first in step 2.`
              : `Ranked ${j.rankings?.length ?? 0} videos. Best ones are first in step 2.`
          );
          return;
        }
      }
    } catch (err) {
      setBgMsg(null);
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBgBusy(false);
    }
  }

  async function handleLinks(e: React.FormEvent) {
    e.preventDefault();
    if (!docUrl.trim() && !pasted.trim()) return;
    if (isDriveUrl(docUrl.trim())) {
      setDriveFiles([]);
      await runBg(() => browseDrive(docUrl.trim()));
      return;
    }
    setImporting(true);
    setError(null);
    try {
      const res = await importQuickLinks({
        google_doc_url: docUrl.trim() || undefined,
        text: pasted.trim() || undefined,
      });
      setLinks(res.items);
      if (res.total === 0) setError("No video links found.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read links");
    } finally {
      setImporting(false);
    }
  }

  async function handleGuide(f: File | undefined) {
    if (!f) return;
    setGuideMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const res = await uploadEditingGuide(fd);
      setGuideMsg(`Added ${res.saved}`);
      setGuides((await getEditingGuides()).guides);
    } catch (err) {
      setGuideMsg(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function pollQuickTask(task_id: string) {
    let misses = 0;
    let lastKey = "";
    let lastChange = Date.now();
    const stop = (msg: string) => {
      if (poll.current) clearInterval(poll.current);
      setProgress(null);
      setError(msg);
    };
    if (poll.current) clearInterval(poll.current);
    poll.current = setInterval(async () => {
      if (Date.now() - lastChange > 10 * 60 * 1000) {
        stop("No progress for 10 minutes, so this edit was stopped. Press Make my clip again.");
        return;
      }
      try {
        const [p, j] = await Promise.all([getTaskProgress(task_id).catch(() => null), getQuickJob(task_id)]);
        misses = 0;
        if (p) {
          setProgress({ step: p.step, percent: p.percent });
          const key = `${p.step}|${p.percent}|${p.detail}`;
          if (key !== lastKey) {
            lastKey = key;
            lastChange = Date.now();
          }
        }
        if (j.status !== "running") {
          if (poll.current) clearInterval(poll.current);
          setProgress(null);
          if (j.status === "failed") setError(j.error ?? "Something went wrong");
          else {
            setJob(j);
            const lib = await loadLibrary();
            if (j.media_ids?.length) {
              setMultiIds(j.media_ids);
              const first = lib?.find((m) => m.id === j.media_ids![0]);
              if (first) setSelected(first);
            }
            if (j.understood?.text) {
              setChatHistory((h) => [...h.slice(-6), { role: "assistant", content: j.understood!.text }]);
            }
          }
        }
      } catch (err) {
        misses += 1;
        const lost = err instanceof Error && /not found/i.test(err.message);
        if (lost || misses >= 20) {
          stop(
            lost
              ? "This edit was lost because the server restarted. Press Make my clip again."
              : "Can't reach the DAASTER server. Check it is running, then press Make my clip again."
          );
        }
      }
    }, 1500);
  }

  async function handleDriveAnalyzeAndEdit(url: string, opts: { fileIds?: string[]; maxVideos: number }) {
    setError(null);
    setJob(null);
    setProgress({ step: "Analyzing Drive folder", percent: 3 });
    try {
      const { task_id } = await startDriveAutoEdit({
        url,
        permission_confirmed: true,
        file_ids: opts.fileIds,
        max_videos: opts.maxVideos,
        target_seconds: length,
        format,
        style,
        subtitles: subs,
        subtitle_karaoke: karaoke,
        versions: threeVersions,
        follow_subject: follow,
        sfx: sfxOn,
        motion_graphics: mgMode,
        reference_id: refReel ?? undefined,
        keep_whole: keepWhole,
        client_id: clientId ?? undefined,
        ai_music: aiMusic,
        music_id: musicId ?? undefined,
        music_volume: musicVol,
        remove_original_audio: removeOriginalAudio,
        instructions: instructions.trim() || undefined,
        history: chatHistory.length ? chatHistory : undefined,
        ref_ids: refIds.length ? refIds : undefined,
        start_seconds: 0,
      });
      await pollQuickTask(task_id);
    } catch (e) {
      setProgress(null);
      setError(e instanceof Error ? e.message : "Could not start Drive analysis");
    }
  }

  async function handleMake() {
    const picked = multiIds.length > 0 ? multiIds : selected ? [selected.id] : [];
    const primaryId = picked[0];
    if (!primaryId) return;
    setError(null);
    setJob(null);
    setProgress({ step: "Starting", percent: 2 });
    try {
      const { task_id } = await startQuickEdit(primaryId, {
        target_seconds: length,
        format,
        style,
        subtitles: subs,
        subtitle_karaoke: karaoke,
        versions: threeVersions,
        follow_subject: follow,
        sfx: sfxOn,
        motion_graphics: mgMode,
        reference_id: refReel ?? undefined,
        keep_whole: keepWhole,
        client_id: clientId ?? undefined,
        ai_music: aiMusic,
        music_id: musicId ?? undefined,
        music_volume: musicVol,
        remove_original_audio: removeOriginalAudio,
        media_ids: picked,
        instructions: instructions.trim() || undefined,
        history: chatHistory.length ? chatHistory : undefined,
        ref_ids: refIds.length ? refIds : undefined,
        start_seconds: toSec(fromT) ?? 0,
        end_seconds: toSec(toT),
      });
      if (instructions.trim()) {
        setChatHistory((h) => [...h.slice(-6), { role: "user", content: instructions.trim() }]);
      }
      await pollQuickTask(task_id);
    } catch (e) {
      setProgress(null);
      setError(e instanceof Error ? e.message : "Could not start");
    }
  }

  const busy = progress !== null;

  const shown = job?.versions ? job.versions[Math.min(vIdx, job.versions.length - 1)] : job;

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <header>
        <h1 className="text-3xl text-white">Quick Create</h1>
        <p className="text-[#A1A1AA] mt-1">
          Pick a video, press one button, get a clip cut to the beat with transitions.
        </p>
      </header>

      {error && <div className="border border-red-900 bg-red-950/40 text-red-300 px-4 py-3 text-sm">{error}</div>}

      <Step n={1} title="Find a video (optional)" done={results.length > 0}>
        <form onSubmit={handleSearch} className="flex gap-3">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type a topic, e.g. Vijay speech 2024"
            className="flex-1 bg-[#0D0D0D] border border-[#3F3F46] px-4 py-3 text-white placeholder:text-[#52525B] focus:outline-none focus:border-[#FF86BE]"
          />
          <button className={primary} disabled={searching || !query.trim()}>
            {searching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
            Search
          </button>
        </form>
        {results.length > 0 && (
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mt-4">
            {results.map((v) => (
              <a
                key={v.id}
                href={v.original_url}
                target="_blank"
                rel="noreferrer"
                className="group border border-[#262626] hover:border-[#FF86BE] bg-[#0D0D0D]"
              >
                {v.thumbnail_url && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={v.thumbnail_url} alt="" className="w-full aspect-video object-cover" />
                )}
                <div className="p-2">
                  <p className="text-xs text-white line-clamp-2">{v.title}</p>
                  <p className="text-[11px] text-[#71717A] mt-1 flex items-center gap-1">
                    {v.uploader_name} <ExternalLink className="w-3 h-3" />
                  </p>
                </div>
              </a>
            ))}
          </div>
        )}
        <form onSubmit={handleLinks} className="mt-6 border-t border-[#262626] pt-5 space-y-3">
          <p className="text-sm text-[#D4D4D8] flex items-center gap-2">
            <FileText className="w-4 h-4" /> Or bring your videos from Google Drive, links from a Google Doc, or paste YouTube links
          </p>
          <input
            value={docUrl}
            onChange={(e) => setDocUrl(e.target.value)}
            placeholder="Google Drive folder/file link, or Google Doc link (shared as 'Anyone with the link')"
            className="w-full bg-[#0D0D0D] border border-[#3F3F46] px-4 py-3 text-white placeholder:text-[#52525B] focus:outline-none focus:border-[#FF86BE]"
          />
          {isDriveUrl(docUrl.trim()) && (
            <label className="flex items-start gap-2 text-sm text-[#D4D4D8]">
              <input type="checkbox" checked={driveOk} onChange={(e) => setDriveOk(e.target.checked)} className="mt-1" />
              These Drive videos are mine, or I have the rights to edit them.
            </label>
          )}
          <textarea
            value={pasted}
            onChange={(e) => setPasted(e.target.value)}
            rows={3}
            placeholder="Paste YouTube links, one per line"
            className="w-full bg-[#0D0D0D] border border-[#3F3F46] px-4 py-3 text-white placeholder:text-[#52525B] focus:outline-none focus:border-[#FF86BE]"
          />
          <button className={ghost} disabled={importing || bgBusy || (!docUrl.trim() && !pasted.trim())}>
            {importing || bgBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileText className="w-4 h-4" />}
            {isDriveUrl(docUrl.trim()) ? "Show what's in this Drive" : "Get links"}
          </button>
          {bgMsg && <p className="text-sm text-[#FF86BE]">{bgMsg}</p>}
          {drivePreview && (
            <div className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4" onClick={() => setDrivePreview(null)}>
              <div className="bg-[#0D0D0D] border border-[#FF86BE] w-full max-w-3xl p-3 space-y-2" onClick={(e) => e.stopPropagation()}>
                <div className="flex items-center justify-between text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`px-2 py-0.5 text-[10px] font-mono ${drivePreview.already_downloaded ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>
                      {drivePreview.already_downloaded ? "ALREADY DOWNLOADED ✓" : "GOING TO DOWNLOAD (STREAM PREVIEW)"}
                    </span>
                    <span className="text-white truncate">{drivePreview.name}</span>
                  </div>
                  <div className="flex gap-3 text-xs shrink-0">
                    <button className="underline text-[#FF86BE]" onClick={() => {
                      setDrivePick((p) => (p.includes(drivePreview.id) ? p : [...p, drivePreview.id]));
                      setDrivePreview(null);
                    }}>{drivePick.includes(drivePreview.id) ? "Selected ✓" : "Select to Download"}</button>
                    <button className="underline text-[#A1A1AA]" onClick={() => setDrivePreview(null)}>Close</button>
                  </div>
                </div>
                {drivePreview.already_downloaded && drivePreview.media_id ? (
                  <video src={mediaStreamUrl(drivePreview.media_id)} controls autoPlay playsInline className="w-full max-h-[65vh] bg-black" />
                ) : (
                  <video src={drivePreviewStreamUrl(drivePreview.id)} controls autoPlay playsInline className="w-full max-h-[65vh] bg-black" />
                )}
                <p className="text-[11px] text-[#71717A]">
                  {drivePreview.already_downloaded ? "Playing downloaded copy on your PC." : "Playing live from Google Drive — nothing downloaded until you click Import."}
                </p>
              </div>
            </div>
          )}
          {driveFiles.length > 0 && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 max-h-[480px] overflow-y-auto">
                {driveFiles.map((f) => {
                  const on = drivePick.includes(f.id);
                  const folder = (f as DriveFile & { folder?: string }).folder;
                  return (
                    <div key={f.id} className="contents">
                    <div className="relative">
                    <button
                      type="button"
                      key={f.id}
                      onClick={() => setDrivePick((p) => (on ? p.filter((x) => x !== f.id) : [...p, f.id]))}
                      className={`text-left border ${on ? "border-[#FF86BE]" : "border-[#262626]"} bg-[#0D0D0D]`}
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={f.thumb} alt="" referrerPolicy="no-referrer" className="w-full aspect-video object-cover bg-[#111]" />
                      <div className="p-2 text-[11px] space-y-0.5">
                        <p className="text-white truncate">{on ? "✓ " : ""}{f.name}</p>
                        {!!f.score && <p className="text-[#FF86BE]">{f.score} · {f.style}</p>}
                        {f.note && <p className="text-[#A1A1AA] truncate">{f.note}</p>}
                        {folder && <p className="text-[#71717A] truncate">📁 {folder}</p>}
                      </div>
                    </button>
                    <button type="button" onClick={() => setDrivePreview(f)}
                      className="absolute top-1 right-1 bg-black/70 text-white text-[11px] px-2 py-0.5 border border-[#3F3F46]">
                      ▶ Preview
                    </button>
                    </div>
                    </div>
                  );
                })}
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={ghost} onClick={() => setDrivePick(driveFiles.map((f) => f.id))}>Select all</button>
                <button type="button" className={ghost} onClick={() => setDrivePick([])}>Clear</button>
                <button
                  type="button"
                  className={ghost}
                  disabled={bgBusy || !drivePick.length}
                  onClick={() => {
                    if (!driveOk) {
                      setError("Tick the box to confirm these Drive videos are yours (or you have rights to edit them).");
                      return;
                    }
                    void runBg(() => importDrive(docUrl.trim(), drivePick)).then(() => setDriveFiles([]));
                  }}
                >
                  Import {drivePick.length} selected
                </button>
              </div>
            </div>
          )}
          {links.length > 0 && (
            <ul className="space-y-1">
              {links.map((l) => (
                <li key={l.url} className="flex items-center justify-between gap-3 text-sm border border-[#262626] bg-[#0D0D0D] px-3 py-2">
                  <span className="truncate text-[#E4E4E7]">{l.url}</span>
                  <a href={l.url} target="_blank" rel="noreferrer" className="shrink-0 text-[#FF86BE] flex items-center gap-1">
                    {l.platform} <ExternalLink className="w-3 h-3" />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </form>
        <p className="text-xs text-[#71717A] mt-3">
          Search only finds videos. Use ones you own or have permission to use, then add the file in step 2.
        </p>
      </Step>

      <Step n={2} title="Loaded videos, Drive previews & multi-video selection (+ to add)" done={!!selected || multiIds.length > 0}>
        {library.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 mb-4">
            <button type="button" className={ghost} disabled={bgBusy} onClick={() => void runBg(rankLibrary)}>
              {bgBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trophy className="w-4 h-4" />}
              Find my best videos to edit
            </button>
            <span className="text-xs text-[#71717A]">
              {rankings.length ? `Gemini ranked ${rankings.length} videos, best first.` : "Gemini studies every video and ranks them."}
            </span>
          </div>
        )}
        <MediaDeckPreview
          library={[...library].sort(
            (a, b) =>
              (rankings.find((r) => r.media_id === b.id)?.score ?? -1) -
              (rankings.find((r) => r.media_id === a.id)?.score ?? -1)
          )}
          pickedIds={multiIds}
          previewMedia={selected}
          onSelectPreview={(m) => {
            setSelected(m);
            const rk = m ? rankings.find((r) => r.media_id === m.id) : null;
            if (rk) setStyle(rk.best_style);
          }}
          onTogglePick={(m) =>
            setMultiIds((ids) => (ids.includes(m.id) ? ids.filter((x) => x !== m.id) : [...ids, m.id]))
          }
          onRemovePick={(id) => setMultiIds((ids) => ids.filter((x) => x !== id))}
          onClearPicks={() => setMultiIds([])}
          onReloadLibrary={loadLibrary}
          onAudioExtracted={async (trackTitle, tid) => {
            const updated = await getMusicList();
            setMusicList(updated.tracks);
            setMusicId(tid);
            setExtractMsg(`Extracted "${trackTitle}" and selected!`);
          }}
          onAnalyzeAndEditDrive={(url, opts) => void handleDriveAnalyzeAndEdit(url, opts)}
          driveEditBusy={busy}
        />
        {extractMsg && <p className="text-xs text-[#FF86BE] mt-2">{extractMsg}</p>}
        {selected && <div className="mt-3"><CaptionReview key={`cr${selected.id}`} mediaId={selected.id} /></div>}
      </Step>

      <Step n={3} title="Make the clip" done={!!job}>
        <label className="block mb-6">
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
        <div className="border border-[#262626] bg-[#0D0D0D] px-4 py-3 mb-6 flex flex-wrap items-center gap-3 text-sm">
          <span className="text-[#71717A]">AI follows:</span>
          {guides.length === 0 && <span className="text-[#A1A1AA]">no editing guide</span>}
          {guides.map((g) => (
            <span key={g.name} className="text-[#FF86BE] flex items-center gap-1">
              <FileText className="w-3.5 h-3.5" /> {g.name}
            </span>
          ))}
          <label className="ml-auto cursor-pointer text-[#A1A1AA] hover:text-white underline underline-offset-4">
            Add guide (.md or .zip kit)
            <input type="file" accept=".md,.zip" className="hidden" onChange={(e) => void handleGuide(e.target.files?.[0])} />
          </label>
          {guideMsg && <span className="w-full text-xs text-[#A1A1AA]">{guideMsg}</span>}
        </div>
        <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Style</p>
        <div className="grid md:grid-cols-2 gap-2 mb-6">
          {STYLES.map((s) => (
            <button
              key={s.key}
              onClick={() => setStyle(s.key)}
              className={`text-left px-4 py-3 border ${
                style === s.key ? "border-[#FF86BE] bg-[#1F1218]" : "border-[#262626] bg-[#0D0D0D] hover:border-[#52525B]"
              }`}
            >
              <span className="block text-sm text-white">{s.label}</span>
              <span className="block text-xs text-[#71717A] mt-0.5">{s.hint}</span>
            </button>
          ))}
        </div>
        <div className="grid md:grid-cols-2 gap-6">
          <div>
            <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Length (exact)</p>
            <div className="flex flex-wrap items-center gap-2">
              {LENGTHS.map((l) => (
                <button key={l} onClick={() => setLength(l)} className={length === l ? primary : ghost}>
                  {l}s
                </button>
              ))}
              <input
                type="number"
                min={5}
                max={180}
                value={length}
                onChange={(e) => setLength(Math.max(5, Math.min(180, Number(e.target.value) || 5)))}
                className="w-20 bg-[#0D0D0D] border border-[#3F3F46] px-3 py-3 text-white text-sm"
                aria-label="Custom length in seconds"
              />
              <span className="text-xs text-[#71717A]">sec</span>
            </div>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Shape</p>
            <div className="flex gap-2">
              {FORMATS.map((f) => (
                <button key={f.key} onClick={() => setFormat(f.key)} title={f.hint} className={format === f.key ? primary : ghost}>
                  {f.label}
                </button>
              ))}
            </div>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Use only this part of the video (optional)</p>
            <div className="flex items-center gap-2">
              <input
                value={fromT}
                onChange={(e) => setFromT(e.target.value)}
                placeholder="from 0:00"
                className="w-28 bg-[#0D0D0D] border border-[#3F3F46] px-3 py-3 text-white text-sm placeholder:text-[#52525B]"
              />
              <span className="text-[#71717A]">to</span>
              <input
                value={toT}
                onChange={(e) => setToT(e.target.value)}
                placeholder={selected?.duration_seconds ? `end ${Math.floor(selected.duration_seconds / 60)}:${String(Math.round(selected.duration_seconds % 60)).padStart(2, "0")}` : "end"}
                className="w-28 bg-[#0D0D0D] border border-[#3F3F46] px-3 py-3 text-white text-sm placeholder:text-[#52525B]"
              />
            </div>
            <p className="text-xs text-[#71717A] mt-1">Type minutes:seconds, e.g. 1:20. Leave empty for the whole video.</p>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Subtitles</p>
            <div className="flex gap-2">
              <button onClick={() => setSubs(false)} className={!subs ? primary : ghost}>Off</button>
              <button onClick={() => setSubs(true)} className={subs ? primary : ghost}>On</button>
            </div>
            <p className="text-xs text-[#71717A] mt-1">Transcribed automatically the first time, then reused.</p>
            {subs && (
              <label className="text-xs text-[#A1A1AA] flex items-center gap-1 mt-1">
                <input type="checkbox" checked={karaoke} onChange={(e) => setKaraoke(e.target.checked)} />
                Colour every word as it is spoken (off = only key words)
              </label>
            )}
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Audio, Extracted Tracks &amp; Music</p>
            <div className="flex flex-wrap gap-2 mb-2">
              <button onClick={() => setAiMusic(undefined)} className={aiMusic === undefined ? primary : ghost}>Auto</button>
              <button onClick={() => setAiMusic(false)} className={aiMusic === false ? primary : ghost}>Clip sound only</button>
              <button onClick={() => setAiMusic(true)} className={aiMusic === true ? primary : ghost}>ElevenLabs</button>
            </div>
            <div className="space-y-2 border border-[#262626] bg-[#0D0D0D] p-3 text-xs">
              <label className="flex items-center gap-2 text-[#F5F3EF] cursor-pointer">
                <input
                  type="checkbox"
                  checked={removeOriginalAudio}
                  onChange={(e) => setRemoveOriginalAudio(e.target.checked)}
                />
                {removeOriginalAudio ? <VolumeX className="w-3.5 h-3.5 text-red-400" /> : <Volume2 className="w-3.5 h-3.5 text-emerald-400" />}
                <span>Remove original clip sound (unchecked = keep each cut clip&apos;s own sound)</span>
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={musicId ?? ""}
                  onChange={(e) => setMusicId(e.target.value ? Number(e.target.value) : null)}
                  className="flex-1 min-w-[180px] px-2.5 py-1.5 bg-[#161616] border border-[#262626] text-white"
                >
                  <option value="">No extracted audio / music overlay</option>
                  {musicList.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title} ({t.category})
                    </option>
                  ))}
                </select>
                {selected?.has_audio && (
                  <button
                    type="button"
                    onClick={() => {
                      setExtractMsg("Extracting audio...");
                      void extractAudioFromMedia(selected.id)
                        .then(async (t) => {
                          const updated = await getMusicList();
                          setMusicList(updated.tracks);
                          setMusicId(t.id);
                          setExtractMsg(`Extracted "${t.title}" and selected!`);
                        })
                        .catch((err) => setExtractMsg(err instanceof Error ? err.message : "Extraction failed"));
                    }}
                    className="px-2.5 py-1.5 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black cursor-pointer flex items-center gap-1"
                  >
                    <Music className="w-3 h-3" /> Extract Audio
                  </button>
                )}
                <label
                  className="px-2.5 py-1.5 border border-[#3F3F46] hover:border-[#FF86BE] text-white cursor-pointer flex items-center gap-1"
                  title="Upload a separate audio/music file (.mp3, .wav, .aac, .m4a, .ogg, .flac)"
                >
                  <Upload className="w-3 h-3 text-[#FF86BE]" /> Upload Audio File
                  <input
                    type="file"
                    accept=".mp3,.wav,.aac,.m4a,.ogg,.flac,audio/*"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (!file) return;
                      setExtractMsg(`Uploading audio "${file.name}"...`);
                      void uploadAudioFile(file)
                        .then(async (t) => {
                          const updated = await getMusicList();
                          setMusicList(updated.tracks);
                          setMusicId(t.id);
                          setExtractMsg(`Uploaded "${t.title}" and selected for audio-high beat sync!`);
                        })
                        .catch((err) => setExtractMsg(err instanceof Error ? err.message : "Audio upload failed"));
                    }}
                  />
                </label>
              </div>
              {musicId && (
                <label className="block space-y-1">
                  <span className="text-[#A1A1AA]">Added Audio Volume: {Math.round(musicVol * 100)}%</span>
                  <input
                    type="range"
                    min={0.05}
                    max={1.2}
                    step={0.05}
                    value={musicVol}
                    onChange={(e) => setMusicVol(Number(e.target.value))}
                    className="w-full accent-[#FF86BE]"
                  />
                </label>
              )}
            </div>
          </div>
        </div>

        <div className="mt-6">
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
        </div>
        <div className="mt-6"><ClientPicker value={clientId} onChange={setClientId} /></div>
        <div className="mt-6"><ReferenceReel value={refReel} onChange={setRefReel} /></div>
        <div className="mt-6"><PreferencesPanel /></div>
        <label className="flex items-center gap-2 mt-3 text-sm text-[#D4D4D8]">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          Keep the speaker in frame: the crop follows his face when a wide video is made vertical
        </label>
        <label className="flex items-center gap-2 mt-2 text-sm text-[#D4D4D8]">
          <input type="checkbox" checked={threeVersions} onChange={(e) => setThreeVersions(e.target.checked)} />
          Make 3 versions to compare: Cinematic, High-impact, Documentary (same moment, about 3x the time)
        </label>
        <button onClick={handleMake} disabled={(!selected && multiIds.length === 0) || busy} className={`${primary} w-full mt-6 py-4 text-base`}>
          {busy ? <Loader2 className="w-5 h-5 animate-spin" /> : <Wand2 className="w-5 h-5" />}
          {busy
            ? "Gemini AI is editing…"
            : multiIds.length > 1
              ? `Send ${multiIds.length} Videos to Gemini AI Editor`
              : selected || multiIds.length === 1
                ? "Send Video to Gemini AI Editor"
                : "Choose 1 or more videos first"}
        </button>

        {progress && (
          <div className="mt-4">
            <div className="h-2 bg-[#27272A]">
              <div className="h-2 bg-[#FF86BE] transition-all" style={{ width: `${progress.percent}%` }} />
            </div>
            <p className="text-sm text-[#A1A1AA] mt-2">{progress.step}…</p>
          </div>
        )}

        {job?.file && shown && (
          <div className="mt-6 space-y-4">
            {job.versions && (
              <div className="grid grid-cols-3 gap-2">
                {job.versions.map((v, k) => (
                  <button key={v.file} onClick={() => setVIdx(k)}
                    className={`text-left border p-2 text-xs ${k === vIdx ? "border-white" : "border-[#3F3F46] opacity-80"}`}>
                    <p className="text-white text-sm">{v.label}</p>
                    <p className="text-[#A1A1AA]">{v.duration}s · {v.cuts} cuts · QC {v.qc?.status ?? "-"}</p>
                    <p className="text-[#71717A] mt-1">{v.why}</p>
                  </button>
                ))}
              </div>
            )}
            <video
              key={shown.file}
              src={quickFileUrl(shown.file ?? "")}
              controls
              autoPlay
              className={`bg-black mx-auto ${shown.format === "vertical" ? "max-h-[70vh]" : "w-full"}`}
            />
            <p className="text-sm text-[#A1A1AA] text-center">
              {shown.duration}s (asked {shown.requested?.seconds}s) · {shown.cuts} cuts{shown.flashes ? ` · ${shown.flashes} flashes` : ""}{shown.bpm ? ` · ${shown.bpm} BPM` : ""}{shown.audio_sync?.highs_detected ? ` · ${shown.audio_sync.cuts_synced_to_highs}/${shown.audio_sync.highs_detected} cuts locked to audio highs` : ""}{shown.subtitles ? " · subtitles" : ""}
            </p>
            {shown.ai_music_note && <p className="text-xs text-[#A1A1AA] text-center">{shown.ai_music_note}</p>}
            {!!shown.warnings?.length && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200 space-y-1">
                {shown.warnings.map((w, i) => <p key={i}>⚠ {w}</p>)}
              </div>
            )}
            {shown.reframe?.mode === "follow speaker" && (
              <p className="text-xs text-[#A1A1AA] text-center">
                Framing follows the speaker: {shown.reframe.parts.filter(p => p.mode === "hold").length} steady, {shown.reframe.parts.filter(p => p.mode === "pan").length} smooth pans, {shown.reframe.low_confidence ?? 0} centred (face not clear)
              </p>
            )}
            <EditFeedback key={`fb${shown.file}`} job={shown} />
            {shown.qc && (
              <details open={shown.qc.status !== "PASS"} className={`rounded-lg border p-3 text-xs text-[#A1A1AA] ${shown.qc.status === "PASS" ? "border-emerald-500/40" : shown.qc.status === "WARN" ? "border-amber-500/40" : "border-red-500/60"}`}>
                <summary className="cursor-pointer text-white">
                  Quality check: <span className={shown.qc.status === "PASS" ? "text-emerald-400" : shown.qc.status === "WARN" ? "text-amber-400" : "text-red-400"}>{shown.qc.status === "PASS" ? "all passed" : shown.qc.status === "WARN" ? "passed with warnings" : "FAILED"}</span>
                  {" · "}{shown.qc.checks.filter(c => c.status === "PASS").length}/{shown.qc.checks.length} checks passed
                </summary>
                <div className="mt-2 space-y-1">
                  {shown.qc.checks.map(c => (
                    <p key={c.name}><span className={c.status === "PASS" ? "text-emerald-400" : c.status === "WARN" ? "text-amber-400" : "text-red-400"}>{c.status}</span> {c.name}: {c.detail}</p>
                  ))}
                </div>
              </details>
            )}
            {shown.edl && (
              <details className="rounded-lg border border-[#27272A] p-3 text-xs text-[#A1A1AA]">
                <summary className="cursor-pointer text-white">Edit plan: {shown.edl.segments.length} cuts · {shown.edl.checks.map(c => c.status === "PASS" ? "✓" : c.status === "WARN" ? "!" : "✗").join(" ")}</summary>
                <div className="mt-2 space-y-1">
                  {shown.edl.checks.map(c => (
                    <p key={c.name}><span className={c.status === "PASS" ? "text-emerald-400" : c.status === "WARN" ? "text-amber-400" : "text-red-400"}>{c.status}</span> {c.name}: {c.detail}</p>
                  ))}
                  {shown.edl.audio.mode === "continuous" && shown.edl.audio.source_in != null && (
                    <p>Sound: {shown.edl.audio.source_in.toFixed(1)}s to {(shown.edl.audio.source_out ?? 0).toFixed(1)}s of the video, whole sentences</p>
                  )}
                  <table className="w-full mt-1"><tbody>
                    {shown.edl.segments.map(g => (
                      <tr key={g.id}><td>#{g.id + 1}</td><td>{g.output_in.toFixed(1)}–{g.output_out.toFixed(1)}s</td><td>from {g.source_in.toFixed(1)}–{g.source_out.toFixed(1)}s</td><td>{g.reason}</td></tr>
                    ))}
                  </tbody></table>
                </div>
              </details>
            )}
            {shown.understood?.text && (
              <p className="text-sm text-[#FF86BE] text-center">Gemini understood: {shown.understood.text}</p>
            )}
            {shown.plan && (
              <div className="text-xs text-[#A1A1AA] border border-[#262626] p-3 space-y-1">
                <p className="text-white">Edit plan from your skills ({shown.plan.source === "gemini" ? "Gemini" : "house default"}): {shown.plan.pace} pace · {shown.plan.grade} grade · flashes {shown.plan.flashes} · music {shown.plan.music} · sfx {shown.plan.sfx}{shown.plan.transitions.length ? " · " + shown.plan.transitions.join(", ") : ""}{shown.plan.gemini_heard_audio ? " · Gemini heard audio" : ""}</p>
                {shown.plan.audio_sync_strategy && <p className="text-[#FF86BE]">Audio sync: {shown.plan.audio_sync_strategy}</p>}
                {shown.plan.skills_applied?.map((s) => <p key={s}>• {s}</p>)}
                {!!shown.plan.skills_loaded?.length && <p>Skills read: {shown.plan.skills_loaded.join(", ")}</p>}
              </div>
            )}
            {subs && shown.subtitles === false && (
              <p className="text-sm text-amber-300 text-center">
                No speech found in this part of the video, so no subtitles were added.
              </p>
            )}
            {shown.triage && shown.triage.length > 0 && (
              <div className="border border-[#262626] bg-[#0D0D0D] p-3">
                <p className="text-xs uppercase tracking-wider text-[#71717A] mb-2">Gemini picked</p>
                <ul className="space-y-1 text-sm">
                  {shown.triage.map((t) => (
                    <li key={t.slot + t.shot} className="flex justify-between gap-3">
                      <span className="text-[#FF86BE] w-40 shrink-0">{t.slot}</span>
                      <span className="text-[#D4D4D8] flex-1 truncate">{t.note}</span>
                      <span className="text-[#71717A] shrink-0">
                        {t.at}s · {t.tier}-shot {t.avg}/5
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="flex flex-wrap gap-3 justify-center">
              <a href={quickFileUrl(shown.file ?? "", true)} className={primary}>
                <Download className="w-4 h-4" /> Download MP4
              </a>
              <button onClick={handleMake} className={ghost}>
                <RotateCcw className="w-4 h-4" /> Make another
              </button>
              <button
                type="button"
                onClick={() => setShowTweakStudio(true)}
                className="px-4 py-2 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black text-sm font-medium flex items-center gap-1.5 cursor-pointer"
              >
                <SlidersHorizontal className="w-4 h-4" /> Tweak in CapCut Studio
              </button>
            </div>
          </div>
        )}

        {!Boolean(shown?.file) && (multiIds.length > 0 || Boolean(selected)) && !showTweakStudio && (
          <div className="mt-4 flex justify-end">
            <button
              type="button"
              onClick={() => setShowTweakStudio(true)}
              className="text-xs text-[#A1A1AA] hover:text-[#FF86BE] underline cursor-pointer"
            >
              Skip AI and open CapCut Tweak Editor manually
            </button>
          </div>
        )}

        {(showTweakStudio || Boolean(shown?.file)) && (
          <div className="mt-8 pt-6 border-t border-[#262626] space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">Tweak AI Edit in CapCut Studio</h3>
                <p className="text-xs text-[#71717A]">
                  Your AI cuts are loaded below — scrub/skip anywhere, trim edges, split, reorder clips, adjust speed/look/text, mix or remove original clip sound, and export.
                </p>
              </div>
              {!Boolean(shown?.file) && (
                <button
                  type="button"
                  onClick={() => setShowTweakStudio(false)}
                  className={ghost}
                >
                  Hide Manual Studio
                </button>
              )}
            </div>
            <CapCutStudio
              embedded
              title="Quick Edit — CapCut Tweak Studio"
              initialRatio={format === "landscape" ? "16:9" : format === "square" ? "1:1" : "9:16"}
              initialMusicId={musicId}
              initialRemoveOriginalAudio={removeOriginalAudio}
              syncToken={shown?.file ?? `${library.length}_${multiIds.join(",")}_${selected?.id ?? ""}`}
              initialClips={(() => {
                const primaryId = (multiIds[0] ?? selected?.id) || 0;
                const segs = shown?.edl?.segments ?? [];
                if (segs.length > 0) {
                  return segs.map((s): InitialStudioClip => ({
                    media_id: s.media_id ?? primaryId,
                    in: s.source_in,
                    out: s.source_out,
                  }));
                }
                const ids = multiIds.length > 0 ? multiIds : selected ? [selected.id] : [];
                return ids.map((id): InitialStudioClip => {
                  const m = library.find((x) => x.id === id);
                  return { media_id: id, in: 0, out: Math.max(1, m?.duration_seconds ?? 15) };
                });
              })()}
            />
          </div>
        )}
      </Step>
    </div>
  );
}
