"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { DashboardShell } from "@/components/DashboardShell";
import {
  API_BASE_URL,
  getMediaList,
  getMusicList,
  getTimelineRender,
  mediaStreamUrl,
  quickFileUrl,
  startTimelineRender,
  type MusicTrack,
  type SourceMedia,
  type TimelineClip,
} from "@/lib/api";
import {
  Play,
  Pause,
  Scissors,
  Trash2,
  Plus,
  Type as TypeIcon,
  Rewind,
  FastForward,
  Download,
  Loader2,
  Volume2,
} from "lucide-react";

type Clip = TimelineClip & { uid: string; name?: string; duration?: number };

const TRANSITIONS = ["cut", "fade", "fadeblack", "slideleft", "slideright", "wipeleft", "wiperight", "flash"] as const;
const PX_PER_SEC = 60; // timeline zoom

function uid() { return Math.random().toString(36).slice(2, 10); }

export default function StudioPage() {
  const [media, setMedia] = useState<SourceMedia[]>([]);
  const [music, setMusic] = useState<MusicTrack[]>([]);
  const [musicId, setMusicId] = useState<number | null>(null);
  const [musicVol, setMusicVol] = useState(0.25);
  const [fmt, setFmt] = useState<"9:16" | "16:9" | "1:1">("9:16");
  const [clips, setClips] = useState<Clip[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [cursor, setCursor] = useState(0); // seconds on timeline
  const [job, setJob] = useState<{ id: string; state: string; file?: string; error?: string } | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const dims = fmt === "9:16" ? [1080, 1920] : fmt === "16:9" ? [1920, 1080] : [1080, 1080];

  useEffect(() => {
    getMediaList().then(r => setMedia(r.media)).catch(() => {});
    getMusicList().then(r => setMusic(r.tracks)).catch(() => {});
  }, []);

  const total = useMemo(() => clips.reduce((s, c) => s + Math.max(0.05, c.out - c.in), 0), [clips]);
  const cur = clips.find(c => c.uid === selected) || null;

  // which clip is at the cursor
  const atCursor = useMemo(() => {
    let acc = 0;
    for (const c of clips) {
      const d = Math.max(0.05, c.out - c.in);
      if (cursor < acc + d) return { clip: c, offsetInClip: cursor - acc };
      acc += d;
    }
    return null;
  }, [clips, cursor]);

  // keep <video> synced with cursor
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !atCursor) return;
    const target = atCursor.clip.in + atCursor.offsetInClip;
    if (Math.abs(v.currentTime - target) > 0.25) v.currentTime = target;
  }, [atCursor]);

  // play loop
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let id = 0;
    const step = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      setCursor(c => {
        const n = c + dt;
        if (n >= total) { setPlaying(false); return total; }
        return n;
      });
      id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [playing, total]);

  // poll render job
  useEffect(() => {
    if (!job || job.state === "done" || job.state === "failed") return;
    const t = setInterval(async () => {
      try {
        const r = await getTimelineRender(job.id);
        setJob({ id: job.id, state: r.state, file: r.file, error: r.error });
      } catch { /* ignore */ }
    }, 1200);
    return () => clearInterval(t);
  }, [job]);

  function addMedia(m: SourceMedia) {
    const dur = m.duration_seconds ?? 5;
    const c: Clip = {
      uid: uid(), media_id: m.id, name: m.file_name, duration: dur,
      in: 0, out: Math.min(dur, 5), crop_x: 50, crop_y: 50, speed: 1, volume: 1,
      transition: clips.length ? "fade" : "cut", trans_dur: 0.2,
      text: "", text_at: 0, text_dur: 2, text_size: 72, text_color: "white",
    };
    setClips(cs => [...cs, c]);
    setSelected(c.uid);
  }

  function patch(u: string, p: Partial<Clip>) {
    setClips(cs => cs.map(c => c.uid === u ? { ...c, ...p } : c));
  }

  function del(u: string) {
    setClips(cs => cs.filter(c => c.uid !== u));
    if (selected === u) setSelected(null);
  }

  function split() {
    if (!atCursor) return;
    const { clip, offsetInClip } = atCursor;
    if (offsetInClip < 0.1 || offsetInClip > (clip.out - clip.in) - 0.1) return;
    const at = clip.in + offsetInClip;
    setClips(cs => {
      const idx = cs.findIndex(c => c.uid === clip.uid);
      if (idx < 0) return cs;
      const a: Clip = { ...clip, out: at };
      const b: Clip = { ...clip, uid: uid(), in: at, transition: "cut" };
      return [...cs.slice(0, idx), a, b, ...cs.slice(idx + 1)];
    });
  }

  async function render() {
    if (!clips.length) return;
    const payload = {
      width: dims[0], height: dims[1], fps: 30,
      clips: clips.map(({ uid: _u, name: _n, duration: _d, ...rest }) => rest),
      music_id: musicId ?? undefined, music_vol: musicVol,
      name: "studio",
    };
    const r = await startTimelineRender(payload);
    setJob({ id: r.job_id, state: "starting" });
  }

  const aspect = fmt === "9:16" ? "9/16" : fmt === "16:9" ? "16/9" : "1/1";

  return (
    <DashboardShell>
      <div className="grid grid-cols-[260px_1fr_300px] gap-3 h-[calc(100vh-100px)]">
        {/* LEFT: source picker */}
        <div className="bg-neutral-900/70 rounded-lg p-3 overflow-y-auto">
          <div className="flex items-center justify-between mb-2">
            <h3 className="font-semibold text-sm">Source videos</h3>
            <Plus className="w-4 h-4 opacity-60" />
          </div>
          <div className="space-y-1.5">
            {media.map(m => (
              <button key={m.id} onClick={() => addMedia(m)}
                className="w-full text-left text-xs p-2 rounded bg-neutral-800 hover:bg-neutral-700 flex flex-col">
                <span className="truncate">{m.file_name}</span>
                <span className="text-[10px] opacity-60">
                  {Math.round(m.duration_seconds ?? 0)}s · {m.width}×{m.height}
                </span>
              </button>
            ))}
            {!media.length && <div className="text-xs opacity-60">Upload clips on Create first.</div>}
          </div>
          <h3 className="font-semibold text-sm mt-4 mb-2">Music</h3>
          <select value={musicId ?? ""} onChange={e => setMusicId(e.target.value ? Number(e.target.value) : null)}
            className="w-full text-xs bg-neutral-800 rounded px-2 py-1 mb-2">
            <option value="">No music</option>
            {music.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          <label className="text-[11px] opacity-70 flex items-center gap-1">
            <Volume2 className="w-3 h-3" /> {Math.round(musicVol * 100)}%
          </label>
          <input type="range" min={0} max={1} step={0.05} value={musicVol}
            onChange={e => setMusicVol(Number(e.target.value))} className="w-full" />
        </div>

        {/* CENTER: preview + timeline */}
        <div className="flex flex-col gap-3">
          <div className="flex-1 bg-black rounded-lg grid place-items-center overflow-hidden">
            <div style={{ aspectRatio: aspect }} className="h-full max-w-full relative">
              {atCursor ? (
                <video key={atCursor.clip.uid} ref={videoRef}
                  src={mediaStreamUrl(atCursor.clip.media_id)}
                  muted playsInline
                  className="h-full w-full object-cover"
                  style={{ objectPosition: `${atCursor.clip.crop_x}% ${atCursor.clip.crop_y}%` }}
                  autoPlay={playing}
                  onPause={() => playing && videoRef.current?.play().catch(() => {})}
                />
              ) : (
                <div className="h-full w-full grid place-items-center text-sm opacity-60">
                  Add a clip to start
                </div>
              )}
              {atCursor?.clip.text && cursor >= (atCursor.clip.text_at ?? 0) &&
                cursor <= (atCursor.clip.text_at ?? 0) + (atCursor.clip.text_dur ?? 2) && (
                <div className="absolute inset-x-0 bottom-[20%] text-center pointer-events-none">
                  <span className="inline-block px-3 py-1 bg-black/60 text-white font-bold"
                    style={{ fontSize: `${(atCursor.clip.text_size ?? 72) / 3}px` }}>
                    {atCursor.clip.text}
                  </span>
                </div>
              )}
            </div>
          </div>

          <div className="bg-neutral-900/70 rounded-lg p-2">
            <div className="flex items-center gap-2 mb-2 text-xs">
              <button onClick={() => setCursor(Math.max(0, cursor - 1))} className="p-1 rounded bg-neutral-800 hover:bg-neutral-700"><Rewind className="w-4 h-4" /></button>
              <button onClick={() => setPlaying(p => !p)} className="p-1 rounded bg-fuchsia-600 hover:bg-fuchsia-500">
                {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              </button>
              <button onClick={() => setCursor(Math.min(total, cursor + 1))} className="p-1 rounded bg-neutral-800 hover:bg-neutral-700"><FastForward className="w-4 h-4" /></button>
              <span className="tabular-nums w-28">{cursor.toFixed(2)} / {total.toFixed(2)} s</span>
              <button onClick={split} className="ml-2 px-2 py-1 rounded bg-neutral-800 hover:bg-neutral-700 flex items-center gap-1"><Scissors className="w-3 h-3" />Split</button>
              <button onClick={() => selected && del(selected)} className="px-2 py-1 rounded bg-neutral-800 hover:bg-neutral-700 flex items-center gap-1"><Trash2 className="w-3 h-3" />Delete</button>
              <div className="ml-auto flex items-center gap-2">
                <select value={fmt} onChange={e => setFmt(e.target.value as "9:16" | "16:9" | "1:1")}
                  className="bg-neutral-800 rounded px-2 py-1">
                  <option value="9:16">9:16</option><option value="16:9">16:9</option><option value="1:1">1:1</option>
                </select>
                <button onClick={render} disabled={!clips.length || !!(job?.state && job.state !== "done" && job.state !== "failed")}
                  className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 flex items-center gap-1">
                  {job && job.state !== "done" && job.state !== "failed"
                    ? <><Loader2 className="w-3 h-3 animate-spin" />{job.state}</>
                    : <><Download className="w-3 h-3" />Export</>}
                </button>
              </div>
            </div>

            <div className="relative overflow-x-auto bg-neutral-950 rounded"
              onClick={e => {
                const rect = (e.currentTarget as HTMLDivElement).getBoundingClientRect();
                setCursor(Math.max(0, Math.min(total, (e.clientX - rect.left + e.currentTarget.scrollLeft) / PX_PER_SEC)));
              }}>
              <div className="flex" style={{ width: Math.max(600, total * PX_PER_SEC + 40), minHeight: 90 }}>
                {clips.map(c => {
                  const w = Math.max(20, (c.out - c.in) * PX_PER_SEC);
                  const isSel = c.uid === selected;
                  return (
                    <div key={c.uid} onClick={(e) => { e.stopPropagation(); setSelected(c.uid); }}
                      style={{ width: w }}
                      className={`h-20 mx-0.5 rounded flex flex-col justify-between px-1.5 py-1 cursor-pointer text-[10px] overflow-hidden
                        ${isSel ? "bg-fuchsia-700" : "bg-neutral-700 hover:bg-neutral-600"}`}>
                      <div className="truncate font-semibold">{c.name}</div>
                      <div className="opacity-70 truncate">{c.in.toFixed(1)}→{c.out.toFixed(1)}s · {c.transition}</div>
                    </div>
                  );
                })}
              </div>
              <div className="absolute top-0 bottom-0 w-px bg-fuchsia-400 pointer-events-none"
                style={{ left: cursor * PX_PER_SEC }} />
            </div>

            {job && (
              <div className="mt-2 text-xs">
                {job.state === "done" && job.file ? (
                  <a className="text-emerald-400 underline" href={quickFileUrl(job.file, true)}>Download {job.file}</a>
                ) : job.state === "failed" ? (
                  <span className="text-red-400">Failed: {job.error?.slice(0, 200)}</span>
                ) : (
                  <span className="opacity-70">{job.state}…</span>
                )}
              </div>
            )}
          </div>
        </div>

        {/* RIGHT: inspector */}
        <div className="bg-neutral-900/70 rounded-lg p-3 overflow-y-auto text-xs">
          <h3 className="font-semibold text-sm mb-2">SOURCE · {fmt} framing</h3>
          {cur ? (
            <div className="space-y-3">
              <div>
                <div className="opacity-70">{cur.name}</div>
                <div className="opacity-50">Clip of {cur.duration?.toFixed(1)}s</div>
              </div>

              <L label={`In ${cur.in.toFixed(2)}s`}>
                <input type="range" min={0} max={cur.duration ?? 10} step={0.1} value={cur.in}
                  onChange={e => patch(cur.uid, { in: Math.min(Number(e.target.value), cur.out - 0.1) })} className="w-full" />
              </L>
              <L label={`Out ${cur.out.toFixed(2)}s`}>
                <input type="range" min={0} max={cur.duration ?? 10} step={0.1} value={cur.out}
                  onChange={e => patch(cur.uid, { out: Math.max(Number(e.target.value), cur.in + 0.1) })} className="w-full" />
              </L>

              <L label={`Crop X ${Math.round(cur.crop_x ?? 50)}%`}>
                <input type="range" min={0} max={100} value={cur.crop_x ?? 50}
                  onChange={e => patch(cur.uid, { crop_x: Number(e.target.value) })} className="w-full" />
              </L>
              <L label={`Crop Y ${Math.round(cur.crop_y ?? 50)}%`}>
                <input type="range" min={0} max={100} value={cur.crop_y ?? 50}
                  onChange={e => patch(cur.uid, { crop_y: Number(e.target.value) })} className="w-full" />
              </L>

              <L label={`Speed ${(cur.speed ?? 1).toFixed(2)}×`}>
                <input type="range" min={0.5} max={2} step={0.05} value={cur.speed ?? 1}
                  onChange={e => patch(cur.uid, { speed: Number(e.target.value) })} className="w-full" />
              </L>
              <L label={`Volume ${Math.round((cur.volume ?? 1) * 100)}%`}>
                <input type="range" min={0} max={1.5} step={0.05} value={cur.volume ?? 1}
                  onChange={e => patch(cur.uid, { volume: Number(e.target.value) })} className="w-full" />
              </L>

              <L label="Transition in">
                <select value={cur.transition ?? "cut"} onChange={e => patch(cur.uid, { transition: e.target.value as Clip["transition"] })}
                  className="w-full bg-neutral-800 rounded px-2 py-1">
                  {TRANSITIONS.map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </L>
              <L label={`Transition ${((cur.trans_dur ?? 0.2)).toFixed(2)}s`}>
                <input type="range" min={0.05} max={0.6} step={0.05} value={cur.trans_dur ?? 0.2}
                  onChange={e => patch(cur.uid, { trans_dur: Number(e.target.value) })} className="w-full" />
              </L>

              <div className="pt-2 border-t border-neutral-800">
                <div className="flex items-center gap-2 mb-1"><TypeIcon className="w-3 h-3" /><span className="font-semibold">Text</span></div>
                <input value={cur.text ?? ""} onChange={e => patch(cur.uid, { text: e.target.value })}
                  placeholder="Caption / title" className="w-full bg-neutral-800 rounded px-2 py-1 mb-1" />
                <L label={`At ${((cur.text_at ?? 0)).toFixed(1)}s`}>
                  <input type="range" min={0} max={cur.out - cur.in} step={0.1} value={cur.text_at ?? 0}
                    onChange={e => patch(cur.uid, { text_at: Number(e.target.value) })} className="w-full" />
                </L>
                <L label={`For ${((cur.text_dur ?? 2)).toFixed(1)}s`}>
                  <input type="range" min={0.3} max={cur.out - cur.in} step={0.1} value={cur.text_dur ?? 2}
                    onChange={e => patch(cur.uid, { text_dur: Number(e.target.value) })} className="w-full" />
                </L>
                <L label={`Size ${cur.text_size}`}>
                  <input type="range" min={32} max={144} step={2} value={cur.text_size ?? 72}
                    onChange={e => patch(cur.uid, { text_size: Number(e.target.value) })} className="w-full" />
                </L>
                <select value={cur.text_color ?? "white"} onChange={e => patch(cur.uid, { text_color: e.target.value })}
                  className="w-full bg-neutral-800 rounded px-2 py-1">
                  {["white", "yellow", "red", "black", "cyan", "#FFD27A"].map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
            </div>
          ) : (
            <div className="opacity-60">Select a clip to edit its region, transition, text, speed and volume.</div>
          )}
        </div>
      </div>
      <p className="mt-2 text-[11px] opacity-60">
        Use this editor BEFORE the Gemini edit for a precise custom cut, or open an exported Gemini edit's source and keep refining AFTER.
        Export lands in D:\DAAS. Base URL: {API_BASE_URL}.
      </p>
    </DashboardShell>
  );
}

function L({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="opacity-70 mb-0.5">{label}</div>
      {children}
    </div>
  );
}
