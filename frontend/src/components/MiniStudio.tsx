"use client";

// A CapCut-style mini editor that lives inside the Cinematic Editor page.
// Appears under the SOURCE · 9:16 framing preview. Works for the current source media
// (or any later `addMedia`). Exports via POST /api/timeline/render.

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Play, Pause, Scissors, Trash2, Plus, Rewind, FastForward, Download, Loader2, Type as TypeIcon,
} from "lucide-react";
import {
  getMediaList, getMusicList, getTimelineRender, mediaStreamUrl, quickFileUrl,
  startTimelineRender,
  type MusicTrack, type SourceMedia, type TimelineClip,
} from "@/lib/api";

type Seg = TimelineClip & { uid: string; name?: string; duration?: number };

const TRANSITIONS = ["cut", "fade", "fadeblack", "slideleft", "slideright", "wipeleft", "wiperight", "flash"] as const;
const PX_PER_SEC = 50;
function uid() { return Math.random().toString(36).slice(2, 10); }

export default function MiniStudio({
  defaultMediaId, defaultIn, defaultOut, aspect = "9:16",
}: { defaultMediaId: number | null; defaultIn: number; defaultOut: number; aspect?: "9:16" | "16:9" | "1:1"; }) {
  const [media, setMedia] = useState<SourceMedia[]>([]);
  const [music, setMusic] = useState<MusicTrack[]>([]);
  const [musicId, setMusicId] = useState<number | null>(null);
  const [musicVol, setMusicVol] = useState(0.25);
  const [segs, setSegs] = useState<Seg[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [cursor, setCursor] = useState(0);
  const [job, setJob] = useState<{ id: string; state: string; file?: string; error?: string } | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => { getMediaList().then(r => setMedia(r.media)).catch(() => {}); getMusicList().then(r => setMusic(r.tracks)).catch(() => {}); }, []);

  const dims = aspect === "9:16" ? [1080, 1920] : aspect === "16:9" ? [1920, 1080] : [1080, 1080];
  const total = useMemo(() => segs.reduce((s, c) => s + Math.max(0.05, c.out - c.in), 0), [segs]);
  const cur = segs.find(s => s.uid === selected) || null;

  const atCursor = useMemo(() => {
    let acc = 0;
    for (const s of segs) {
      const d = Math.max(0.05, s.out - s.in);
      if (cursor < acc + d) return { seg: s, offset: cursor - acc };
      acc += d;
    }
    return null;
  }, [segs, cursor]);

  useEffect(() => {
    const v = videoRef.current; if (!v || !atCursor) return;
    const t = atCursor.seg.in + atCursor.offset;
    if (Math.abs(v.currentTime - t) > 0.25) v.currentTime = t;
  }, [atCursor]);

  useEffect(() => {
    if (!playing) return;
    let last = performance.now(); let id = 0;
    const step = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      setCursor(c => { const n = c + dt; if (n >= total) { setPlaying(false); return total; } return n; });
      id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [playing, total]);

  useEffect(() => {
    if (!job || job.state === "done" || job.state === "failed") return;
    const t = setInterval(async () => {
      try { const r = await getTimelineRender(job.id); setJob({ id: job.id, state: r.state, file: r.file, error: r.error }); } catch {}
    }, 1200);
    return () => clearInterval(t);
  }, [job]);

  function add(m: SourceMedia, inS = 0, outS?: number) {
    const dur = m.duration_seconds ?? 5;
    const s: Seg = {
      uid: uid(), media_id: m.id, name: m.file_name, duration: dur,
      in: Math.max(0, inS), out: Math.min(dur, outS ?? Math.min(dur, inS + 5)),
      crop_x: 50, crop_y: 50, speed: 1, volume: 1,
      transition: segs.length ? "fade" : "cut", trans_dur: 0.2,
      text: "", text_at: 0, text_dur: 2, text_size: 72, text_color: "white",
    };
    setSegs(ss => [...ss, s]); setSelected(s.uid);
  }

  function addDefault() {
    if (!defaultMediaId) return;
    const m = media.find(x => x.id === defaultMediaId);
    if (!m) return;
    add(m, defaultIn, defaultOut);
  }

  function patch(u: string, p: Partial<Seg>) { setSegs(ss => ss.map(s => s.uid === u ? { ...s, ...p } : s)); }
  function del(u: string) { setSegs(ss => ss.filter(s => s.uid !== u)); if (selected === u) setSelected(null); }
  function split() {
    if (!atCursor) return;
    const { seg, offset } = atCursor;
    if (offset < 0.1 || offset > (seg.out - seg.in) - 0.1) return;
    const at = seg.in + offset;
    setSegs(ss => {
      const i = ss.findIndex(s => s.uid === seg.uid); if (i < 0) return ss;
      const a: Seg = { ...seg, out: at };
      const b: Seg = { ...seg, uid: uid(), in: at, transition: "cut" };
      return [...ss.slice(0, i), a, b, ...ss.slice(i + 1)];
    });
  }
  async function render() {
    if (!segs.length) return;
    const payload = {
      width: dims[0], height: dims[1], fps: 30,
      clips: segs.map(({ uid: _u, name: _n, duration: _d, ...rest }) => rest),
      music_id: musicId ?? undefined, music_vol: musicVol, name: "editor",
    };
    const r = await startTimelineRender(payload); setJob({ id: r.job_id, state: "starting" });
  }

  const aspectCss = aspect === "9:16" ? "9/16" : aspect === "16:9" ? "16/9" : "1/1";

  return (
    <div className="w-full mt-4 border border-[#262626] bg-[#111111] p-3 space-y-3">
      <div className="flex items-center gap-2 text-[11px] font-mono text-[#A1A1AA]">
        <span className="font-semibold text-white">MINI-STUDIO</span>
        <span>· CapCut-style timeline editor · works before OR after a Gemini edit</span>
        <div className="ml-auto flex items-center gap-2">
          <button onClick={addDefault} disabled={!defaultMediaId}
            className="px-2 py-1 border border-[#262626] bg-[#161616] hover:bg-[#222] text-white text-[11px] flex items-center gap-1 disabled:opacity-40">
            <Plus className="w-3 h-3" />Add current clip ({defaultIn.toFixed(1)}→{defaultOut.toFixed(1)}s)
          </button>
          <button onClick={render} disabled={!segs.length || !!(job?.state && job.state !== "done" && job.state !== "failed")}
            className="px-3 py-1 bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] flex items-center gap-1 disabled:opacity-40">
            {job && job.state !== "done" && job.state !== "failed"
              ? <><Loader2 className="w-3 h-3 animate-spin" />{job.state}</>
              : <><Download className="w-3 h-3" />Export MP4</>}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-[180px_1fr_240px] gap-3">
        {/* Source list */}
        <div className="border border-[#262626] p-2 bg-[#161616] max-h-[300px] overflow-y-auto">
          <div className="text-[10px] uppercase opacity-60 mb-1">Source clips</div>
          {media.map(m => (
            <button key={m.id} onClick={() => add(m)}
              className="w-full text-left text-[11px] p-1.5 mb-1 border border-[#262626] bg-[#111] hover:bg-[#222] text-white truncate">
              {m.file_name} <span className="opacity-50">· {Math.round(m.duration_seconds ?? 0)}s</span>
            </button>
          ))}
          <div className="text-[10px] uppercase opacity-60 mt-2 mb-1">Music</div>
          <select value={musicId ?? ""} onChange={e => setMusicId(e.target.value ? Number(e.target.value) : null)}
            className="w-full bg-[#111] border border-[#262626] text-white text-[11px] px-1 py-1">
            <option value="">None</option>
            {music.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          <div className="text-[10px] opacity-60 mt-1">Music vol {Math.round(musicVol * 100)}%</div>
          <input type="range" min={0} max={1} step={0.05} value={musicVol}
            onChange={e => setMusicVol(Number(e.target.value))} className="w-full" />
        </div>

        {/* Preview + timeline */}
        <div className="flex flex-col gap-2">
          <div className="bg-black border border-[#262626] grid place-items-center overflow-hidden" style={{ height: 180 }}>
            <div style={{ aspectRatio: aspectCss }} className="h-full relative">
              {atCursor ? (
                <video ref={videoRef} key={atCursor.seg.uid + atCursor.seg.media_id}
                  src={mediaStreamUrl(atCursor.seg.media_id)} muted playsInline autoPlay={playing}
                  className="h-full w-full object-cover"
                  style={{ objectPosition: `${atCursor.seg.crop_x}% ${atCursor.seg.crop_y}%` }} />
              ) : (
                <div className="h-full w-full grid place-items-center text-[11px] opacity-60 px-3 text-center">
                  Click "Add current clip" or a source above to start.
                </div>
              )}
              {atCursor?.seg.text && cursor >= (atCursor.seg.text_at ?? 0) &&
                cursor <= (atCursor.seg.text_at ?? 0) + (atCursor.seg.text_dur ?? 2) && (
                  <div className="absolute inset-x-0 bottom-[20%] text-center pointer-events-none">
                    <span className="inline-block px-2 py-0.5 bg-black/60 text-white font-bold"
                      style={{ fontSize: `${(atCursor.seg.text_size ?? 72) / 4}px` }}>{atCursor.seg.text}</span>
                  </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <button onClick={() => setCursor(Math.max(0, cursor - 1))} className="p-1 border border-[#262626] bg-[#161616] text-white"><Rewind className="w-3 h-3" /></button>
            <button onClick={() => setPlaying(p => !p)} className="p-1 bg-[#FF86BE] text-black">{playing ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}</button>
            <button onClick={() => setCursor(Math.min(total, cursor + 1))} className="p-1 border border-[#262626] bg-[#161616] text-white"><FastForward className="w-3 h-3" /></button>
            <span className="font-mono">{cursor.toFixed(2)} / {total.toFixed(2)}s</span>
            <button onClick={split} className="ml-2 px-2 py-1 border border-[#262626] bg-[#161616] text-white flex items-center gap-1"><Scissors className="w-3 h-3" />Split</button>
            <button onClick={() => selected && del(selected)} className="px-2 py-1 border border-[#262626] bg-[#161616] text-white flex items-center gap-1"><Trash2 className="w-3 h-3" />Delete</button>
          </div>

          <div className="relative overflow-x-auto bg-[#0a0a0a] border border-[#262626]"
            onClick={e => {
              const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect();
              setCursor(Math.max(0, Math.min(total, (e.clientX - r.left + e.currentTarget.scrollLeft) / PX_PER_SEC)));
            }}>
            <div className="flex" style={{ width: Math.max(500, total * PX_PER_SEC + 40), minHeight: 72 }}>
              {segs.map(s => {
                const w = Math.max(20, (s.out - s.in) * PX_PER_SEC);
                const sel = s.uid === selected;
                return (
                  <div key={s.uid} onClick={e => { e.stopPropagation(); setSelected(s.uid); }}
                    style={{ width: w }}
                    className={`h-16 mx-0.5 px-1.5 py-1 cursor-pointer text-[10px] overflow-hidden flex flex-col justify-between
                      ${sel ? "bg-[#FF86BE] text-black" : "bg-[#3a3a3a] text-white hover:bg-[#4a4a4a]"}`}>
                    <div className="truncate font-semibold">{s.name}</div>
                    <div className="opacity-70 truncate">{s.in.toFixed(1)}→{s.out.toFixed(1)}s · {s.transition}</div>
                  </div>
                );
              })}
              {!segs.length && <div className="text-[11px] opacity-50 p-3">No segments yet.</div>}
            </div>
            <div className="absolute top-0 bottom-0 w-0.5 bg-white pointer-events-none" style={{ left: cursor * PX_PER_SEC }} />
          </div>

          {job && (job.state === "done" && job.file
            ? <a className="text-[11px] text-emerald-400 underline" href={quickFileUrl(job.file, true)}>Download {job.file}</a>
            : job.state === "failed"
              ? <span className="text-[11px] text-red-400">Failed: {job.error?.slice(0, 200)}</span>
              : <span className="text-[11px] opacity-70">{job.state}…</span>)}
        </div>

        {/* Inspector */}
        <div className="border border-[#262626] p-2 bg-[#161616] text-[11px] max-h-[400px] overflow-y-auto">
          {cur ? (
            <div className="space-y-2">
              <div className="font-semibold truncate">{cur.name}</div>
              <R label={`In ${cur.in.toFixed(2)}s`}>
                <input type="range" min={0} max={cur.duration ?? 10} step={0.1} value={cur.in}
                  onChange={e => patch(cur.uid, { in: Math.min(Number(e.target.value), cur.out - 0.1) })} className="w-full" />
              </R>
              <R label={`Out ${cur.out.toFixed(2)}s`}>
                <input type="range" min={0} max={cur.duration ?? 10} step={0.1} value={cur.out}
                  onChange={e => patch(cur.uid, { out: Math.max(Number(e.target.value), cur.in + 0.1) })} className="w-full" />
              </R>
              <R label={`Crop X ${Math.round(cur.crop_x ?? 50)}%`}>
                <input type="range" min={0} max={100} value={cur.crop_x ?? 50}
                  onChange={e => patch(cur.uid, { crop_x: Number(e.target.value) })} className="w-full" />
              </R>
              <R label={`Crop Y ${Math.round(cur.crop_y ?? 50)}%`}>
                <input type="range" min={0} max={100} value={cur.crop_y ?? 50}
                  onChange={e => patch(cur.uid, { crop_y: Number(e.target.value) })} className="w-full" />
              </R>
              <R label={`Speed ${(cur.speed ?? 1).toFixed(2)}×`}>
                <input type="range" min={0.5} max={2} step={0.05} value={cur.speed ?? 1}
                  onChange={e => patch(cur.uid, { speed: Number(e.target.value) })} className="w-full" />
              </R>
              <R label={`Volume ${Math.round((cur.volume ?? 1) * 100)}%`}>
                <input type="range" min={0} max={1.5} step={0.05} value={cur.volume ?? 1}
                  onChange={e => patch(cur.uid, { volume: Number(e.target.value) })} className="w-full" />
              </R>
              <R label="Transition">
                <select value={cur.transition ?? "cut"} onChange={e => patch(cur.uid, { transition: e.target.value as Seg["transition"] })}
                  className="w-full bg-[#111] border border-[#262626] text-white px-1 py-1">
                  {TRANSITIONS.map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </R>
              <R label={`Trans ${(cur.trans_dur ?? 0.2).toFixed(2)}s`}>
                <input type="range" min={0.05} max={0.6} step={0.05} value={cur.trans_dur ?? 0.2}
                  onChange={e => patch(cur.uid, { trans_dur: Number(e.target.value) })} className="w-full" />
              </R>
              <div className="border-t border-[#262626] pt-2">
                <div className="flex items-center gap-1 mb-1 opacity-80"><TypeIcon className="w-3 h-3" />Text overlay</div>
                <input value={cur.text ?? ""} onChange={e => patch(cur.uid, { text: e.target.value })}
                  placeholder="Caption / title" className="w-full bg-[#111] border border-[#262626] text-white px-1 py-1" />
                <R label={`At ${(cur.text_at ?? 0).toFixed(1)}s`}>
                  <input type="range" min={0} max={cur.out - cur.in} step={0.1} value={cur.text_at ?? 0}
                    onChange={e => patch(cur.uid, { text_at: Number(e.target.value) })} className="w-full" />
                </R>
                <R label={`For ${(cur.text_dur ?? 2).toFixed(1)}s`}>
                  <input type="range" min={0.3} max={cur.out - cur.in} step={0.1} value={cur.text_dur ?? 2}
                    onChange={e => patch(cur.uid, { text_dur: Number(e.target.value) })} className="w-full" />
                </R>
                <R label={`Size ${cur.text_size}`}>
                  <input type="range" min={32} max={144} step={2} value={cur.text_size ?? 72}
                    onChange={e => patch(cur.uid, { text_size: Number(e.target.value) })} className="w-full" />
                </R>
                <select value={cur.text_color ?? "white"} onChange={e => patch(cur.uid, { text_color: e.target.value })}
                  className="w-full bg-[#111] border border-[#262626] text-white px-1 py-1">
                  {["white", "yellow", "red", "black", "cyan", "#FFD27A"].map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
            </div>
          ) : <div className="opacity-60">Select a segment above to edit its range, crop, transition and text.</div>}
        </div>
      </div>
    </div>
  );
}

function R({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><div className="opacity-70 mb-0.5">{label}</div>{children}</div>;
}
