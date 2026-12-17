"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Copy,
  Download,
  Eye,
  Film,
  Image as ImageIcon,
  Loader2,
  Music,
  Pause,
  Play,
  Plus,
  Redo2,
  Scissors,
  SkipBack,
  SkipForward,
  Trash2,
  Type as TypeIcon,
  Undo2,
  Upload,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import {
  extractAudioFromMedia,
  generateVoiceover,
  getMediaList,
  getMusicList,
  getTimelineRender,
  mediaStreamUrl,
  musicStreamUrl,
  quickFileUrl,
  refUrl,
  startTimelineRender,
  uploadAudioFile,
  uploadMediaWithProgress,
  uploadReference,
  type AudioClip,
  type ImageOverlay,
  type MusicTrack,
  type SourceMedia,
  type TimelineClip,
  type TimelineTextOverlay,
} from "@/lib/api";

export type InitialStudioClip = {
  media_id: number;
  in: number;
  out: number;
  transition?: TimelineClip["transition"];
  speed?: number;
  volume?: number;
  mute?: boolean;
};

type Clip = TimelineClip & { uid: string; name: string; sourceDur: number };
type AudioItem = AudioClip & { uid: string; title: string; maxDuration: number };
type OverlayItem = ImageOverlay & { uid: string; name: string };
type TextItem = TimelineTextOverlay & {
  uid: string;
  font: string;
  weight: number;
  anim: "none" | "fade" | "rise" | "pop";
};

type InspectorTab = "clip" | "frame" | "look" | "text" | "audio" | "pic" | "export";

type LookState = {
  preset: string;
  bright: number;
  contrast: number;
  sat: number;
  warm: number;
  vig: number;
  blur: number;
};

type FrameState = {
  aspect: "9:16" | "16:9" | "1:1" | "4:5";
  fit: "fill" | "fit_blur" | "fit_bars";
  zoom: number;
  px: number;
  py: number;
  rot: number;
  flip: boolean;
  fadeIn: number;
  fadeOut: number;
};

const LOOK_PRESETS: Record<string, [number, number, number, number, number, number]> = {
  none: [100, 100, 100, 0, 0, 0],
  vivid: [104, 115, 145, 8, 10, 0],
  mono: [105, 120, 0, 0, 25, 0],
  warm: [104, 105, 110, 45, 15, 0],
  cool: [100, 108, 95, -40, 10, 0],
  film: [98, 92, 78, 22, 40, 0],
  punch: [100, 135, 125, 0, 30, 0],
  dream: [112, 88, 105, 15, 20, 2],
};

const TRANSITIONS: { value: NonNullable<TimelineClip["transition"]>; label: string }[] = [
  { value: "cut", label: "Cut" },
  { value: "fade", label: "Fade" },
  { value: "fadeblack", label: "Dip Black" },
  { value: "slideleft", label: "Slide L" },
  { value: "slideright", label: "Slide R" },
  { value: "wipeleft", label: "Wipe L" },
  { value: "wiperight", label: "Wipe R" },
  { value: "zoomin", label: "Zoom In" },
  { value: "flash", label: "Flash" },
];

let _uid = 1;
const uid = () => `cc_${Date.now().toString(36)}_${_uid++}`;
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
const fmt = (s: number) => {
  const x = Math.max(0, s || 0);
  const m = Math.floor(x / 60);
  const r = x - m * 60;
  return `${m}:${String(Math.floor(r)).padStart(2, "0")}.${String(Math.floor((r % 1) * 100)).padStart(2, "0")}`;
};

export interface CapCutStudioProps {
  embedded?: boolean;
  title?: string;
  initialClips?: InitialStudioClip[];
  initialRatio?: "9:16" | "16:9" | "1:1" | "4:5";
  initialMusicId?: number | null;
  initialRemoveOriginalAudio?: boolean;
  syncToken?: string | number;
}

export default function CapCutStudio({
  embedded = false,
  title = "DAASTER CapCut Tweak Studio",
  initialClips,
  initialRatio = "9:16",
  initialMusicId = null,
  initialRemoveOriginalAudio = false,
  syncToken,
}: CapCutStudioProps) {
  const [media, setMedia] = useState<SourceMedia[]>([]);
  const [tracks, setTracks] = useState<MusicTrack[]>([]);
  const [previewSource, setPreviewSource] = useState<SourceMedia | null>(null);

  // Upload queue inside studio
  const [uploadQueue, setUploadQueue] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<string | null>(null);

  // Timeline state
  const [clips, setClips] = useState<Clip[]>([]);
  const [audioClips, setAudioClips] = useState<AudioItem[]>([]);
  const [texts, setTexts] = useState<TextItem[]>([]);
  const [imageOverlays, setImageOverlays] = useState<OverlayItem[]>([]);
  const [uploadedRefs, setUploadedRefs] = useState<{ ref_id: string; name: string }[]>([]);
  const [removeOriginalAudio, setRemoveOriginalAudio] = useState(initialRemoveOriginalAudio);

  const [frame, setFrame] = useState<FrameState>({
    aspect: initialRatio,
    fit: "fill",
    zoom: 1,
    px: 0.5,
    py: 0.5,
    rot: 0,
    flip: false,
    fadeIn: 0.25,
    fadeOut: 0.35,
  });
  const [look, setLook] = useState<LookState>({
    preset: "none",
    bright: 100,
    contrast: 100,
    sat: 100,
    warm: 0,
    vig: 0,
    blur: 0,
  });

  // Selection & inspector
  const [selClipUid, setSelClipUid] = useState<string | null>(null);
  const [selAudioUid, setSelAudioUid] = useState<string | null>(null);
  const [selTextUid, setSelTextUid] = useState<string | null>(null);
  const [selOverlayUid, setSelOverlayUid] = useState<string | null>(null);
  const [tab, setTab] = useState<InspectorTab>("clip");

  // Playback / transport
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [previewMuted, setPreviewMuted] = useState(false);
  const [pps, setPps] = useState(64);

  // Filmstrip thumbnails keyed by media_id
  const [strips, setStrips] = useState<Record<number, string>>({});
  const stripsLoadingRef = useRef<Set<number>>(new Set());

  // Undo / redo history snapshots
  const undoStackRef = useRef<string[]>([]);
  const redoStackRef = useRef<string[]>([]);
  const lastSnapRef = useRef<string>("");
  const [histTick, setHistTick] = useState(0);

  // Audio / Voice / Ref upload helpers
  const [voiceText, setVoiceText] = useState("");
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [picBusy, setPicBusy] = useState(false);

  // Status + Render Job
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [job, setJob] = useState<{ id: string; state: string; file?: string; error?: string } | null>(null);

  // DOM & engine refs
  const stageRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const timelineRef = useRef<HTMLDivElement | null>(null);
  const timelineInnerRef = useRef<HTMLDivElement | null>(null);
  const insLineRef = useRef<HTMLDivElement | null>(null);
  const trimBarRef = useRef<HTMLDivElement | null>(null);
  const videoElsRef = useRef<Record<number, HTMLVideoElement>>({});
  const audioElsRef = useRef<Record<string, HTMLAudioElement>>({});
  const refImgElsRef = useRef<Record<string, HTMLImageElement>>({});
  const hitsRef = useRef<{ uid: string; x0: number; y0: number; x1: number; y1: number }[]>([]);

  const dragRef = useRef<
    | { kind: "scrub" }
    | { kind: "trim"; clipUid: string; edge: "l" | "r"; x0: number; origIn: number; origOut: number; moved: boolean }
    | { kind: "clip"; clipUid: string; x0: number; moved: boolean; to?: number; origIdx: number; off: number }
    | { kind: "text"; textUid: string; edge?: "l" | "r"; x0: number; origStart: number; origEnd: number; moved: boolean }
    | { kind: "audio"; audioUid: string; x0: number; origStartAt: number; moved: boolean }
    | null
  >(null);

  const trimDragRef = useRef<{
    clipUid: string;
    edge: "l" | "r" | "m";
    rect: DOMRect;
    x0: number;
    origIn: number;
    origOut: number;
    sourceDur: number;
  } | null>(null);

  const canvasDragRef = useRef<{
    textUid: string;
    x0: number;
    y0: number;
    origX: number;
    origY: number;
  } | null>(null);

  const snapshot = useCallback(
    () =>
      JSON.stringify({
        clips,
        audioClips,
        texts,
        imageOverlays,
        frame,
        look,
        removeOriginalAudio,
        selClipUid,
        selTextUid,
      }),
    [clips, audioClips, texts, imageOverlays, frame, look, removeOriginalAudio, selClipUid, selTextUid]
  );

  const pushHistory = useCallback(() => {
    const s = snapshot();
    if (s === lastSnapRef.current) return;
    if (lastSnapRef.current) {
      undoStackRef.current.push(lastSnapRef.current);
      if (undoStackRef.current.length > 80) undoStackRef.current.shift();
    }
    redoStackRef.current = [];
    lastSnapRef.current = s;
    setHistTick((n) => n + 1);
  }, [snapshot]);

  const applySnapshot = useCallback((raw: string) => {
    const o = JSON.parse(raw);
    setClips(o.clips ?? []);
    setAudioClips(o.audioClips ?? []);
    setTexts(o.texts ?? []);
    setImageOverlays(o.imageOverlays ?? []);
    if (o.frame) setFrame(o.frame);
    if (o.look) setLook(o.look);
    if (typeof o.removeOriginalAudio === "boolean") setRemoveOriginalAudio(o.removeOriginalAudio);
    setSelClipUid(o.selClipUid ?? null);
    setSelTextUid(o.selTextUid ?? null);
    lastSnapRef.current = raw;
    setHistTick((n) => n + 1);
  }, []);

  const undo = useCallback(() => {
    if (!undoStackRef.current.length) return;
    redoStackRef.current.push(snapshot());
    const prev = undoStackRef.current.pop()!;
    applySnapshot(prev);
  }, [applySnapshot, snapshot]);

  const redo = useCallback(() => {
    if (!redoStackRef.current.length) return;
    undoStackRef.current.push(snapshot());
    const nxt = redoStackRef.current.pop()!;
    applySnapshot(nxt);
  }, [applySnapshot, snapshot]);

  const refreshLibraries = useCallback(async () => {
    const [mRes, muRes] = await Promise.all([
      getMediaList().catch(() => ({ media: [] })),
      getMusicList().catch(() => ({ tracks: [] })),
    ]);
    setMedia(mRes.media);
    setTracks(muRes.tracks);
    return { media: mRes.media, tracks: muRes.tracks };
  }, []);

  useEffect(() => {
    void refreshLibraries();
  }, [refreshLibraries, syncToken]);

  // Hydrate initial clips / ratio / audio from parent (e.g., Quick Edit or Cinematic Editor results)
  const seededTokenRef = useRef<string | number | undefined>(undefined);
  useEffect(() => {
    if (!media.length) return;
    if (syncToken !== undefined && seededTokenRef.current === syncToken) return;
    if (!initialClips || !initialClips.length) return;

    const hydrated: Clip[] = [];
    for (const ic of initialClips) {
      const m = media.find((x) => x.id === ic.media_id);
      if (!m) continue;
      const sourceDur = Math.max(1, m.duration_seconds ?? 15);
      const cin = Math.max(0, Math.min(sourceDur - 0.3, ic.in ?? 0));
      const cout = Math.max(cin + 0.3, Math.min(sourceDur, ic.out ?? sourceDur));
      hydrated.push({
        uid: uid(),
        media_id: m.id,
        name: m.file_name,
        sourceDur,
        in: Number(cin.toFixed(2)),
        out: Number(cout.toFixed(2)),
        crop_x: 50,
        crop_y: 50,
        framing_mode: "fill",
        speed: ic.speed ?? 1,
        volume: ic.volume ?? 1,
        mute: ic.mute ?? false,
        contrast: 1,
        saturation: 1,
        brightness: 0,
        transition: ic.transition ?? "cut",
        trans_dur: 0.25,
      });
    }
    if (hydrated.length === initialClips.length) {
      seededTokenRef.current = syncToken ?? "init";
    }
    if (hydrated.length > 0) {
      setClips(hydrated);
      setSelClipUid(hydrated[0].uid);
      setCursor(0);
      setPlaying(false);
    }
    setFrame((f) => ({ ...f, aspect: initialRatio }));
    setRemoveOriginalAudio(initialRemoveOriginalAudio);
    if (initialMusicId) {
      const tr = tracks.find((t) => t.id === initialMusicId);
      if (tr) {
        const dur = Math.max(2, tr.duration_seconds || 30);
        setAudioClips([
          {
            uid: uid(),
            track_id: tr.id,
            title: tr.title,
            maxDuration: dur,
            start_at: 0,
            in: 0,
            out: dur,
            volume: 0.45,
            fade_in: 0.2,
            fade_out: 0.3,
          },
        ]);
      }
    }
  }, [initialClips, initialMusicId, initialRatio, initialRemoveOriginalAudio, media, syncToken, tracks]);

  // Compute segment positions on the timeline
  const clipTimeline = useMemo(() => {
    let t = 0;
    return clips.map((c, index) => {
      const spd = clamp(c.speed ?? 1, 0.25, 4);
      const effDur = Math.max(0.15, (c.out - c.in) / spd);
      const start = t;
      t += effDur;
      return { index, clip: c, start, end: t, effDur, spd };
    });
  }, [clips]);

  const total = clipTimeline.length ? clipTimeline[clipTimeline.length - 1].end : 0;

  const locate = useCallback(
    (t: number) => {
      for (let i = 0; i < clipTimeline.length; i++) {
        const row = clipTimeline[i];
        if (t < row.end - 0.001 || i === clipTimeline.length - 1) {
          const offsetTimeline = clamp(t - row.start, 0, row.effDur);
          const local = clamp(row.clip.in + offsetTimeline * row.spd, row.clip.in, Math.max(row.clip.in, row.clip.out - 0.001));
          return { ...row, local };
        }
      }
      return null;
    },
    [clipTimeline]
  );

  const curClip = clips.find((c) => c.uid === selClipUid) ?? null;
  const curAudio = audioClips.find((a) => a.uid === selAudioUid) ?? null;
  const curText = texts.find((t) => t.uid === selTextUid) ?? null;
  const curOverlay = imageOverlays.find((o) => o.uid === selOverlayUid) ?? null;

  // Compute canvas dimensions from Frame aspect
  const outDims = useMemo<[number, number]>(() => {
    switch (frame.aspect) {
      case "16:9":
        return [1920, 1080];
      case "1:1":
        return [1080, 1080];
      case "4:5":
        return [1080, 1350];
      default:
        return [1080, 1920];
    }
  }, [frame.aspect]);

  const canvasDims = useMemo<[number, number]>(() => {
    const r = outDims[0] / outDims[1];
    if (r >= 1) return [Math.round(540 * r) & ~1, 540];
    return [540, Math.round(540 / r) & ~1];
  }, [outDims]);

  // Preload/maintain hidden <video> element per source media_id used in clips
  const neededMediaIds = useMemo(() => Array.from(new Set(clips.map((c) => c.media_id))), [clips]);

  useEffect(() => {
    const keep = new Set(neededMediaIds);
    for (const idStr of Object.keys(videoElsRef.current)) {
      const idNum = Number(idStr);
      if (!keep.has(idNum)) {
        videoElsRef.current[idNum].pause();
        videoElsRef.current[idNum].removeAttribute("src");
        videoElsRef.current[idNum].load();
        delete videoElsRef.current[idNum];
      }
    }
    for (const id of neededMediaIds) {
      if (!videoElsRef.current[id]) {
        const v = document.createElement("video");
        v.src = mediaStreamUrl(id);
        v.playsInline = true;
        v.preload = "auto";
        v.crossOrigin = "anonymous";
        videoElsRef.current[id] = v;
      }
    }
  }, [neededMediaIds]);

  // Generate filmstrip thumbnails for sources cleanly in background (limited batch)
  const ensureStrip = useCallback((m: SourceMedia) => {
    if (stripsLoadingRef.current.has(m.id)) return;
    stripsLoadingRef.current.add(m.id);
    const v = document.createElement("video");
    v.src = mediaStreamUrl(m.id);
    v.muted = true;
    v.playsInline = true;
    v.preload = "auto";
    v.crossOrigin = "anonymous";
    const dur = Math.max(1, m.duration_seconds ?? 10);
    const n = 10;
    const th = 56;
    const tw = Math.max(32, Math.round((th * (m.width || 16)) / (m.height || 9)));
    const c = document.createElement("canvas");
    c.width = n * tw;
    c.height = th;
    const x = c.getContext("2d");

    (async () => {
      try {
        await new Promise<void>((resolve, reject) => {
          if (v.readyState >= 2) return resolve();
          v.addEventListener("loadeddata", () => resolve(), { once: true });
          v.addEventListener("error", () => reject(), { once: true });
        });
        for (let i = 0; i < n; i++) {
          await new Promise<void>((resolve) => {
            let done = false;
            const fin = () => {
              if (done) return;
              done = true;
              resolve();
            };
            v.addEventListener("seeked", fin, { once: true });
            v.currentTime = Math.min(dur - 0.05, ((i + 0.5) / n) * dur);
            setTimeout(fin, 1800);
          });
          if (x) x.drawImage(v, i * tw, 0, tw, th);
        }
        const url = c.toDataURL("image/jpeg", 0.65);
        setStrips((prev) => ({ ...prev, [m.id]: url }));
      } catch {
        // Ignore filmstrip errors silently
      } finally {
        v.removeAttribute("src");
        v.load();
      }
    })();
  }, []);

  useEffect(() => {
    for (const id of neededMediaIds) {
      const m = media.find((x) => x.id === id);
      if (m && !strips[m.id]) ensureStrip(m);
    }
  }, [ensureStrip, media, neededMediaIds, strips]);

  // Preload Pic-Editor overlay HTMLImageElements
  useEffect(() => {
    for (const ov of imageOverlays) {
      if (!refImgElsRef.current[ov.ref_id]) {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.src = refUrl(ov.ref_id);
        refImgElsRef.current[ov.ref_id] = img;
      }
    }
  }, [imageOverlays]);

  // Draw current canvas frame
  const drawCanvas = useCallback(
    (tNow: number) => {
      const cv = canvasRef.current;
      if (!cv) return;
      const cx = cv.getContext("2d");
      if (!cx) return;
      const W = cv.width;
      const H = cv.height;

      cx.save();
      cx.fillStyle = "#000000";
      cx.fillRect(0, 0, W, H);
      hitsRef.current = [];

      const L = locate(tNow);
      if (L) {
        const v = videoElsRef.current[L.clip.media_id];
        if (v && v.readyState >= 2 && v.videoWidth > 0) {
          const sw = v.videoWidth;
          const sh = v.videoHeight;
          const rot = ((frame.rot % 360) + 360) % 360;
          const ew = rot % 180 ? sh : sw;
          const eh = rot % 180 ? sw : sh;
          const fitMode = frame.fit === "fill" && (L.clip.framing_mode === "fit_bars" || L.clip.framing_mode === "fit_blur")
            ? L.clip.framing_mode
            : frame.fit;
          const k = (fitMode === "fill" ? Math.max : Math.min)(W / ew, H / eh) * frame.zoom;
          const cropX = L.clip.crop_x != null ? L.clip.crop_x / 100 : frame.px;
          const cropY = L.clip.crop_y != null ? L.clip.crop_y / 100 : frame.py;
          const ox = (0.5 - cropX) * (ew * k - W);
          const oy = (0.5 - cropY) * (eh * k - H);

          const cBright = look.bright + (L.clip.brightness ?? 0) * 100;
          const cCon = look.contrast * (L.clip.contrast ?? 1);
          const cSat = look.sat * (L.clip.saturation ?? 1);

          // Blurred backdrop for fit_blur
          if (fitMode === "fit_blur") {
            const kb = Math.max(W / ew, H / eh) * 1.05;
            cx.save();
            cx.translate(W / 2, H / 2);
            cx.rotate((rot * Math.PI) / 180);
            if (frame.flip) cx.scale(-1, 1);
            cx.filter = `blur(18px) brightness(${Math.max(40, cBright * 0.7)}%) contrast(${cCon}%) saturate(${cSat}%)`;
            try {
              cx.drawImage(v, (-sw * kb) / 2, (-sh * kb) / 2, sw * kb, sh * kb);
            } catch {
              // ignore unready video frame
            }
            cx.restore();
          }

          cx.save();
          cx.translate(W / 2 + ox, H / 2 + oy);
          cx.rotate((rot * Math.PI) / 180);
          if (frame.flip) cx.scale(-1, 1);
          let f = `brightness(${cBright}%) contrast(${cCon}%) saturate(${cSat}%)`;
          if (look.blur > 0) f += ` blur(${((look.blur * W) / 1200).toFixed(2)}px)`;
          cx.filter = f;
          try {
            cx.drawImage(v, (-sw * k) / 2, (-sh * k) / 2, sw * k, sh * k);
          } catch {
            // ignore
          }
          cx.restore();

          if (look.warm !== 0) {
            cx.save();
            cx.globalCompositeOperation = "overlay";
            cx.globalAlpha = (Math.abs(look.warm) / 100) * 0.45;
            cx.fillStyle = look.warm > 0 ? "#ff8a28" : "#2a7cff";
            cx.fillRect(0, 0, W, H);
            cx.restore();
          }
          if (look.vig > 0) {
            const d = Math.hypot(W, H) / 2;
            const g = cx.createRadialGradient(W / 2, H / 2, d * 0.35, W / 2, H / 2, d);
            g.addColorStop(0, "rgba(0,0,0,0)");
            g.addColorStop(1, `rgba(0,0,0,${(look.vig / 100) * 0.9})`);
            cx.fillStyle = g;
            cx.fillRect(0, 0, W, H);
          }
        }
      }

      // Draw Pic-Editor overlays
      for (const ov of imageOverlays) {
        if (tNow < ov.at || tNow > ov.at + ov.duration) continue;
        const img = refImgElsRef.current[ov.ref_id];
        if (!img || !img.complete || !img.naturalWidth) continue;
        const ow = Math.max(24, W * (ov.scale ?? 0.35));
        const oh = ow * (img.naturalHeight / img.naturalWidth);
        const ox = ((ov.x ?? 50) / 100) * (W - ow);
        const oy = ((ov.y ?? 25) / 100) * (H - oh);
        cx.save();
        cx.globalAlpha = clamp(ov.opacity ?? 1, 0.05, 1);
        cx.filter = `contrast(${(ov.contrast ?? 1) * 100}%) saturate(${(ov.saturation ?? 1) * 100}%) brightness(${100 + (ov.brightness ?? 0) * 100}%)`;
        cx.drawImage(img, ox, oy, ow, oh);
        cx.restore();
      }

      // Draw draggable Text overlays
      for (const t of texts) {
        if (tNow < t.start || tNow >= t.end || !t.text.trim()) continue;
        const fs = (t.size / 100) * H;
        const lines = t.text.split("\n");
        const lh = fs * 1.15;
        let alpha = 1;
        let dy = 0;
        const ad = 0.35;
        if (t.anim !== "none") {
          const e = Math.min((tNow - t.start) / ad, (t.end - tNow) / ad, 1);
          alpha = clamp(e, 0, 1);
          if (t.anim === "rise") dy = (1 - alpha) * fs * 0.6;
        }
        cx.save();
        cx.globalAlpha = alpha;
        if (t.anim === "pop") {
          const sc = 0.7 + 0.3 * alpha;
          cx.translate(t.x * W, t.y * H);
          cx.scale(sc, sc);
          cx.translate(-t.x * W, -t.y * H);
        }
        cx.font = `${t.weight} ${fs}px "${t.font}", Archivo, sans-serif`;
        cx.textAlign = "center";
        cx.textBaseline = "middle";
        const ws = lines.map((l) => cx.measureText(l).width);
        const bw = Math.max(...ws) + fs * 0.8;
        const bh = lines.length * lh + fs * 0.35;
        const cx0 = t.x * W;
        const cy0 = t.y * H + dy;
        const y0 = cy0 - bh / 2;
        hitsRef.current.push({ uid: t.uid, x0: cx0 - bw / 2, y0, x1: cx0 + bw / 2, y1: y0 + bh });
        if (t.style === "box") {
          cx.fillStyle = t.bg;
          const r = fs * 0.25;
          cx.beginPath();
          if (cx.roundRect) cx.roundRect(cx0 - bw / 2, y0, bw, bh, r);
          else cx.rect(cx0 - bw / 2, y0, bw, bh);
          cx.fill();
        }
        if (t.style === "shadow") {
          cx.shadowColor = "rgba(0,0,0,0.75)";
          cx.shadowBlur = fs * 0.3;
          cx.shadowOffsetY = fs * 0.06;
        }
        lines.forEach((l, i) => {
          const yy = y0 + fs * 0.175 + lh * (i + 0.5);
          if (t.style === "outline") {
            cx.lineWidth = fs * 0.14;
            cx.lineJoin = "round";
            cx.strokeStyle = t.bg;
            cx.strokeText(l, cx0, yy);
          }
          cx.fillStyle = t.color;
          cx.fillText(l, cx0, yy);
        });
        cx.restore();
      }

      // Fade in / fade out overlay
      let fadeMul = 1;
      if (frame.fadeIn > 0) fadeMul = Math.min(fadeMul, tNow / frame.fadeIn);
      if (frame.fadeOut > 0 && total > 0) fadeMul = Math.min(fadeMul, (total - tNow) / frame.fadeOut);
      fadeMul = clamp(fadeMul, 0, 1);
      if (fadeMul < 1 && clips.length > 0) {
        cx.fillStyle = `rgba(0,0,0,${1 - fadeMul})`;
        cx.fillRect(0, 0, W, H);
      }
      cx.restore();
    },
    [clips.length, frame, imageOverlays, locate, look, texts, total]
  );

  // Sync hidden <video> elements + extracted/music <audio> elements with cursor & playback state
  useEffect(() => {
    const L = locate(cursor);
    for (const [idStr, v] of Object.entries(videoElsRef.current)) {
      const id = Number(idStr);
      const isCur = L && L.clip.media_id === id;
      if (!isCur) {
        if (!v.paused) v.pause();
        continue;
      }
      v.playbackRate = L.spd;
      const shouldMute = previewMuted || removeOriginalAudio || Boolean(L.clip.mute);
      v.muted = shouldMute;
      v.volume = shouldMute ? 0 : clamp(L.clip.volume ?? 1, 0, 1);
      if (Math.abs(v.currentTime - L.local) > (playing ? 0.25 : 0.05)) {
        v.currentTime = L.local;
      }
      if (playing && v.paused) {
        void v.play().catch(() => {});
      } else if (!playing && !v.paused) {
        v.pause();
      }
    }

    // Audio tracks sync
    const activeAudio = new Set(audioClips.map((a) => a.uid));
    for (const k of Object.keys(audioElsRef.current)) {
      if (!activeAudio.has(k)) {
        audioElsRef.current[k].pause();
        delete audioElsRef.current[k];
      }
    }
    for (const ac of audioClips) {
      let el = audioElsRef.current[ac.uid];
      if (!el) {
        el = new Audio(musicStreamUrl(ac.track_id));
        audioElsRef.current[ac.uid] = el;
      }
      el.muted = previewMuted;
      el.volume = previewMuted ? 0 : clamp(ac.volume ?? 0.85, 0, 1);
      const acOut = ac.out ?? ac.maxDuration;
      const acEnd = ac.start_at + Math.max(0.2, acOut - ac.in);
      if (playing && cursor >= ac.start_at && cursor <= acEnd) {
        const targetPos = ac.in + (cursor - ac.start_at);
        if (Math.abs(el.currentTime - targetPos) > 0.3) el.currentTime = targetPos;
        if (el.paused) void el.play().catch(() => {});
      } else if (!el.paused) {
        el.pause();
      }
    }
    drawCanvas(cursor);
  }, [audioClips, cursor, drawCanvas, locate, playing, previewMuted, removeOriginalAudio]);

  // Animation loop advancing cursor when playing + redrawing when seeking settles
  useEffect(() => {
    let raf = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - lastTs) / 1000);
      lastTs = now;
      if (playing && total > 0) {
        setCursor((c) => {
          const nxt = c + dt;
          if (nxt >= total) {
            setPlaying(false);
            return total;
          }
          return nxt;
        });
      }
      drawCanvas(cursor);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [cursor, drawCanvas, playing, total]);

  // Clean up audio elements on unmount
  useEffect(() => {
    return () => {
      for (const a of Object.values(audioElsRef.current)) a.pause();
      for (const v of Object.values(videoElsRef.current)) v.pause();
    };
  }, []);

  // Poll backend render job
  useEffect(() => {
    if (!job || job.state === "done" || job.state === "failed") return;
    const t = setInterval(async () => {
      try {
        const r = await getTimelineRender(job.id);
        setJob({ id: job.id, state: r.state, file: r.file, error: r.error });
      } catch {
        // transient
      }
    }, 1200);
    return () => clearInterval(t);
  }, [job]);

  // Timeline & clip manipulation helpers
  const addSourceToTimeline = useCallback(
    (m: SourceMedia) => {
      const sourceDur = Math.max(1, m.duration_seconds ?? 15);
      const c: Clip = {
        uid: uid(),
        media_id: m.id,
        name: m.file_name,
        sourceDur,
        in: 0,
        out: sourceDur,
        crop_x: 50,
        crop_y: 50,
        framing_mode: "fill",
        speed: 1,
        volume: 1,
        mute: false,
        contrast: 1,
        saturation: 1,
        brightness: 0,
        transition: clips.length > 0 ? "fade" : "cut",
        trans_dur: 0.25,
      };
      pushHistory();
      setClips((prev) => [...prev, c]);
      setSelClipUid(c.uid);
      setTab("clip");
      setStatusMsg(`Added "${m.file_name}" (with its original sound) to timeline.`);
    },
    [clips.length, pushHistory]
  );

  const addTrackToTimeline = useCallback(
    (t: MusicTrack) => {
      const dur = Math.max(2, t.duration_seconds || 30);
      const ac: AudioItem = {
        uid: uid(),
        track_id: t.id,
        title: t.title,
        maxDuration: dur,
        start_at: Math.max(0, Number(cursor.toFixed(2))),
        in: 0,
        out: dur,
        volume: 0.85,
        fade_in: 0.2,
        fade_out: 0.3,
      };
      pushHistory();
      setAudioClips((prev) => [...prev, ac]);
      setSelAudioUid(ac.uid);
      setTab("audio");
      setStatusMsg(`Added "${t.title}" onto audio track at ${cursor.toFixed(1)}s.`);
    },
    [cursor, pushHistory]
  );

  const doSplit = useCallback(() => {
    const L = locate(cursor);
    if (!L) return;
    if (L.local - L.clip.in < 0.15 || L.clip.out - L.local < 0.15) {
      setStatusMsg("Move the playhead inside the clip to split it.");
      return;
    }
    const splitPt = Number(L.local.toFixed(2));
    const right: Clip = { ...L.clip, uid: uid(), in: splitPt, transition: "cut" };
    pushHistory();
    setClips((prev) => prev.flatMap((c) => (c.uid === L.clip.uid ? [{ ...c, out: splitPt }, right] : [c])));
    setSelClipUid(right.uid);
  }, [cursor, locate, pushHistory]);

  const doTrimIn = useCallback(() => {
    const L = locate(cursor);
    if (!L || L.clip.out - L.local < 0.15) return;
    const newIn = Number(L.local.toFixed(2));
    pushHistory();
    setClips((prev) => prev.map((c) => (c.uid === L.clip.uid ? { ...c, in: newIn } : c)));
    setCursor(L.start);
  }, [cursor, locate, pushHistory]);

  const doTrimOut = useCallback(() => {
    const L = locate(cursor);
    if (!L || L.local - L.clip.in < 0.15) return;
    const newOut = Number(L.local.toFixed(2));
    pushHistory();
    setClips((prev) => prev.map((c) => (c.uid === L.clip.uid ? { ...c, out: newOut } : c)));
  }, [cursor, locate, pushHistory]);

  const doDup = useCallback(() => {
    if (!curClip) return;
    const copy: Clip = { ...curClip, uid: uid() };
    pushHistory();
    setClips((prev) => {
      const idx = prev.findIndex((c) => c.uid === curClip.uid);
      const next = [...prev];
      next.splice(idx + 1, 0, copy);
      return next;
    });
    setSelClipUid(copy.uid);
  }, [curClip, pushHistory]);

  const doDelClip = useCallback(() => {
    if (!curClip) return;
    pushHistory();
    setClips((prev) => {
      const idx = prev.findIndex((c) => c.uid === curClip.uid);
      const next = prev.filter((c) => c.uid !== curClip.uid);
      setSelClipUid(next[idx]?.uid ?? next[idx - 1]?.uid ?? null);
      return next;
    });
  }, [curClip, pushHistory]);

  const moveClip = useCallback(
    (dir: -1 | 1) => {
      if (!curClip) return;
      pushHistory();
      setClips((prev) => {
        const idx = prev.findIndex((c) => c.uid === curClip.uid);
        const to = idx + dir;
        if (idx < 0 || to < 0 || to >= prev.length) return prev;
        const copy = [...prev];
        const [item] = copy.splice(idx, 1);
        copy.splice(to, 0, item);
        return copy;
      });
    },
    [curClip, pushHistory]
  );

  const addTextAtPlayhead = useCallback(() => {
    const st = Math.min(cursor, Math.max(0, total - 0.5));
    const item: TextItem = {
      uid: uid(),
      text: "Your text",
      start: Number(st.toFixed(2)),
      end: Number(Math.max(st + 0.5, Math.min(st + 3, total || st + 3)).toFixed(2)),
      x: 0.5,
      y: 0.72,
      size: 7.5,
      color: "#ffffff",
      bg: "#000000",
      style: "shadow",
      font: "Archivo",
      weight: 900,
      anim: "fade",
    };
    pushHistory();
    setTexts((prev) => [...prev, item]);
    setSelTextUid(item.uid);
    setTab("text");
  }, [cursor, pushHistory, total]);

  // Keyboard shortcuts (Ctrl+Z, S, I, O, D, Space, Arrows)
  useEffect(() => {
    if (embedded) return; // avoid stealing keys while typing in /create or /editor inputs when embedded
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest("input,textarea,select,[contenteditable]")) return;
      const k = e.key.toLowerCase();
      const mod = e.ctrlKey || e.metaKey;
      if (mod && k === "z") {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
        return;
      }
      if (mod && k === "y") {
        e.preventDefault();
        redo();
        return;
      }
      if (mod) return;
      if (k === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (k === "s") doSplit();
      else if (k === "i") doTrimIn();
      else if (k === "o") doTrimOut();
      else if (k === "d") doDup();
      else if (k === "arrowleft") {
        e.preventDefault();
        setPlaying(false);
        setCursor((c) => Math.max(0, c - (e.shiftKey ? 1 : 1 / 30)));
      } else if (k === "arrowright") {
        e.preventDefault();
        setPlaying(false);
        setCursor((c) => Math.min(total, c + (e.shiftKey ? 1 : 1 / 30)));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [doDup, doSplit, doTrimIn, doTrimOut, embedded, redo, total, undo]);

  // Upload individual files inside Studio
  async function handleStudioUpload(picked: File[]) {
    if (!picked.length) return;
    setUploading(true);
    setErrorMsg(null);
    const added: SourceMedia[] = [];
    const failed: string[] = [];
    try {
      for (let i = 0; i < picked.length; i++) {
        const f = picked[i];
        setUploadProgress(`Uploading ${i + 1}/${picked.length}: ${f.name} (0%)`);
        const fd = new FormData();
        fd.append("file", f);
        fd.append("permission_confirmed", "true");
        try {
          const res = await uploadMediaWithProgress(fd, (pct) =>
            setUploadProgress(`Uploading ${i + 1}/${picked.length}: ${f.name} (${pct}%)`)
          );
          added.push(res);
        } catch (err) {
          failed.push(`${f.name}: ${err instanceof Error ? err.message : "Upload failed"}`);
        }
      }
      setUploadQueue([]);
      await refreshLibraries();
      if (added.length > 0) {
        setPreviewSource(added[added.length - 1]);
        setStatusMsg(`Uploaded ${added.length} video(s). Click "+" on any video to add it to your edit!`);
      }
      if (failed.length > 0) setErrorMsg(failed.join("; "));
    } finally {
      setUploadProgress(null);
      setUploading(false);
    }
  }

  async function handleExtractAudio(m: SourceMedia) {
    setErrorMsg(null);
    setStatusMsg(`Extracting clean audio from "${m.file_name}"...`);
    try {
      const tr = await extractAudioFromMedia(m.id);
      await refreshLibraries();
      addTrackToTimeline(tr);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not extract audio");
    }
  }

  async function handleStudioAudioUpload(file: File | undefined) {
    if (!file) return;
    setErrorMsg(null);
    setStatusMsg(`Uploading audio "${file.name}"...`);
    try {
      const tr = await uploadAudioFile(file);
      await refreshLibraries();
      addTrackToTimeline(tr);
      setStatusMsg(`Uploaded "${tr.title}" and added to audio timeline!`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Audio upload failed");
    }
  }

  async function handleGenerateVoice() {
    if (!voiceText.trim()) return;
    setVoiceBusy(true);
    setErrorMsg(null);
    try {
      const tr = await generateVoiceover({ text: voiceText.trim(), title: `Voiceover: ${voiceText.trim().slice(0, 22)}` });
      await refreshLibraries();
      addTrackToTimeline(tr);
      setVoiceText("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "ElevenLabs voiceover failed");
    } finally {
      setVoiceBusy(false);
    }
  }

  async function handlePicUpload(file: File | undefined) {
    if (!file) return;
    setPicBusy(true);
    setErrorMsg(null);
    try {
      const r = await uploadReference(file);
      const refObj = { ref_id: r.ref_id, name: file.name };
      setUploadedRefs((prev) => [refObj, ...prev]);
      const ov: OverlayItem = {
        uid: uid(),
        ref_id: r.ref_id,
        name: file.name,
        at: Number(cursor.toFixed(2)),
        duration: 3,
        x: 50,
        y: 25,
        scale: 0.35,
        opacity: 1,
        contrast: 1,
        saturation: 1,
        brightness: 0,
      };
      pushHistory();
      setImageOverlays((prev) => [...prev, ov]);
      setSelOverlayUid(ov.uid);
      setTab("pic");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Photo upload failed");
    } finally {
      setPicBusy(false);
    }
  }

  async function handleBackendRender() {
    if (!clips.length) return;
    setPlaying(false);
    setErrorMsg(null);
    try {
      const { job_id } = await startTimelineRender({
        width: outDims[0],
        height: outDims[1],
        fps: 30,
        clips: clips.map(({ media_id, in: cin, out, crop_x, crop_y, framing_mode, speed, volume, mute, contrast, saturation, brightness, transition, trans_dur }) => ({
          media_id,
          in: cin,
          out,
          crop_x,
          crop_y,
          framing_mode: framing_mode || frame.fit,
          speed,
          volume,
          mute: removeOriginalAudio ? true : mute,
          contrast: (contrast ?? 1) * (look.contrast / 100),
          saturation: (saturation ?? 1) * (look.sat / 100),
          brightness: (brightness ?? 0) + (look.bright - 100) / 100,
          transition,
          trans_dur,
        })),
        audio_clips: audioClips.map(({ track_id, start_at, in: ain, out, volume, fade_in, fade_out }) => ({
          track_id,
          start_at,
          in: ain,
          out,
          volume,
          fade_in,
          fade_out,
        })),
        image_overlays: imageOverlays.map(({ ref_id, at, duration, x, y, scale, opacity, contrast, saturation, brightness }) => ({
          ref_id,
          at,
          duration,
          x,
          y,
          scale,
          opacity,
          contrast,
          saturation,
          brightness,
        })),
        texts: texts.map(({ text, start, end, x, y, size, color, bg, style }) => ({
          text,
          start,
          end,
          x,
          y,
          size,
          color,
          bg,
          style,
        })),
        remove_original_audio: removeOriginalAudio,
        zoom: frame.zoom,
        rotate: frame.rot,
        flip: frame.flip,
        warmth: look.warm,
        vignette: look.vig,
        fade_in: frame.fadeIn,
        fade_out: frame.fadeOut,
      });
      setJob({ id: job_id, state: "starting" });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Export failed");
    }
  }

  // Timeline drag handlers
  function getTimelineX(clientX: number) {
    const el = timelineInnerRef.current;
    if (!el) return 0;
    return Math.max(0, clientX - el.getBoundingClientRect().left);
  }

  function onTimelinePointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (e.button > 0) return;
    const target = e.target as HTMLElement;
    const clipEl = target.closest<HTMLElement>("[data-clip-uid]");
    const textEl = target.closest<HTMLElement>("[data-text-uid]");
    const audioEl = target.closest<HTMLElement>("[data-audio-uid]");
    const edge = target.dataset.edge as "l" | "r" | undefined;
    const x = getTimelineX(e.clientX);

    if (clipEl) {
      const cUid = clipEl.dataset.clipUid!;
      const row = clipTimeline.find((r) => r.clip.uid === cUid);
      if (!row) return;
      setSelClipUid(cUid);
      setPlaying(false);
      setTab("clip");
      if (edge) {
        dragRef.current = { kind: "trim", clipUid: cUid, edge, x0: e.clientX, origIn: row.clip.in, origOut: row.clip.out, moved: false };
      } else {
        dragRef.current = {
          kind: "clip",
          clipUid: cUid,
          x0: e.clientX,
          moved: false,
          origIdx: row.index,
          off: x - row.start * pps,
        };
      }
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }

    if (textEl) {
      const tUid = textEl.dataset.textUid!;
      const tx = texts.find((t) => t.uid === tUid);
      if (!tx) return;
      setSelTextUid(tUid);
      setPlaying(false);
      setTab("text");
      dragRef.current = { kind: "text", textUid: tUid, edge, x0: e.clientX, origStart: tx.start, origEnd: tx.end, moved: false };
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }

    if (audioEl) {
      const aUid = audioEl.dataset.audioUid!;
      const ac = audioClips.find((a) => a.uid === aUid);
      if (!ac) return;
      setSelAudioUid(aUid);
      setPlaying(false);
      setTab("audio");
      dragRef.current = { kind: "audio", audioUid: aUid, x0: e.clientX, origStartAt: ac.start_at, moved: false };
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }

    dragRef.current = { kind: "scrub" };
    setCursor(clamp(x / pps, 0, Math.max(0.01, total)));
    e.currentTarget.setPointerCapture(e.pointerId);
  }

  function onTimelinePointerMove(e: React.PointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - ("x0" in d ? d.x0 : e.clientX);
    if (d.kind === "scrub") {
      setCursor(clamp(getTimelineX(e.clientX) / pps, 0, total));
      return;
    }
    if (d.kind === "trim") {
      const c = clips.find((k) => k.uid === d.clipUid);
      if (!c) return;
      d.moved = true;
      const spd = c.speed ?? 1;
      const deltaS = (dx / pps) * spd;
      if (d.edge === "l") {
        const ni = clamp(d.origIn + deltaS, 0, c.out - 0.15);
        setClips((prev) => prev.map((k) => (k.uid === c.uid ? { ...k, in: Number(ni.toFixed(2)) } : k)));
      } else {
        const no = clamp(d.origOut + deltaS, c.in + 0.15, c.sourceDur);
        setClips((prev) => prev.map((k) => (k.uid === c.uid ? { ...k, out: Number(no.toFixed(2)) } : k)));
      }
      return;
    }
    if (d.kind === "clip") {
      if (Math.abs(dx) > 6) d.moved = true;
      if (!d.moved) return;
      const x = getTimelineX(e.clientX);
      let s = 0;
      let idx = clips.length;
      let insX = total * pps;
      for (let i = 0; i < clipTimeline.length; i++) {
        const w = clipTimeline[i].effDur * pps;
        if (x < s + w / 2) {
          idx = i;
          insX = s;
          break;
        }
        s += w;
      }
      d.to = idx;
      if (insLineRef.current) {
        insLineRef.current.style.display = "block";
        insLineRef.current.style.left = `${insX - 1}px`;
      }
      return;
    }
    if (d.kind === "text") {
      d.moved = true;
      const ds = dx / pps;
      const len = d.origEnd - d.origStart;
      setTexts((prev) =>
        prev.map((t) => {
          if (t.uid !== d.textUid) return t;
          if (d.edge === "l") return { ...t, start: Number(clamp(d.origStart + ds, 0, t.end - 0.2).toFixed(2)) };
          if (d.edge === "r") return { ...t, end: Number(Math.max(t.start + 0.2, d.origEnd + ds).toFixed(2)) };
          const st = Math.max(0, d.origStart + ds);
          return { ...t, start: Number(st.toFixed(2)), end: Number((st + len).toFixed(2)) };
        })
      );
      return;
    }
    if (d.kind === "audio") {
      d.moved = true;
      const ns = Math.max(0, d.origStartAt + dx / pps);
      setAudioClips((prev) => prev.map((a) => (a.uid === d.audioUid ? { ...a, start_at: Number(ns.toFixed(2)) } : a)));
    }
  }

  function onTimelinePointerUp() {
    const d = dragRef.current;
    dragRef.current = null;
    if (insLineRef.current) insLineRef.current.style.display = "none";
    if (!d) return;
    if (d.kind === "clip") {
      if (d.moved && d.to != null) {
        pushHistory();
        setClips((prev) => {
          const i = prev.findIndex((c) => c.uid === d.clipUid);
          if (i < 0) return prev;
          let to = d.to!;
          const copy = [...prev];
          const [movedItem] = copy.splice(i, 1);
          if (to > i) to--;
          copy.splice(to, 0, movedItem);
          return copy;
        });
      } else {
        const row = clipTimeline[d.origIdx];
        if (row) setCursor(clamp(row.start + d.off / pps, 0, total));
      }
      return;
    }
    if (d.kind === "trim" || d.kind === "text" || d.kind === "audio") {
      if (d.moved) pushHistory();
    }
  }

  // Canvas pointer (drag positioned text or click to play/pause)
  function canvasPt(e: React.PointerEvent<HTMLCanvasElement>): [number, number] {
    const cv = canvasRef.current!;
    const r = cv.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * cv.width, ((e.clientY - r.top) / r.height) * cv.height];
  }

  function onCanvasPointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    const [x, y] = canvasPt(e);
    const hit = [...hitsRef.current].reverse().find((h) => x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1);
    if (!hit) {
      setPlaying((p) => !p);
      return;
    }
    const tx = texts.find((t) => t.uid === hit.uid);
    if (!tx) return;
    setSelTextUid(tx.uid);
    setTab("text");
    canvasDragRef.current = { textUid: tx.uid, x0: x, y0: y, origX: tx.x, origY: tx.y };
    e.currentTarget.setPointerCapture(e.pointerId);
  }

  function onCanvasPointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
    const cv = canvasRef.current;
    if (!cv) return;
    const [x, y] = canvasPt(e);
    const d = canvasDragRef.current;
    if (!d) {
      const hit = hitsRef.current.some((h) => x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1);
      cv.style.cursor = hit ? "move" : "pointer";
      return;
    }
    const nx = clamp(d.origX + (x - d.x0) / cv.width, 0.05, 0.95);
    const ny = clamp(d.origY + (y - d.y0) / cv.height, 0.05, 0.95);
    setTexts((prev) => prev.map((t) => (t.uid === d.textUid ? { ...t, x: Number(nx.toFixed(3)), y: Number(ny.toFixed(3)) } : t)));
  }

  function onCanvasPointerUp() {
    if (canvasDragRef.current) {
      canvasDragRef.current = null;
      pushHistory();
    }
  }

  const timelineWidth = Math.max(760, total * pps + 260);
  const rulerSteps = useMemo(() => {
    const steps = [0.5, 1, 2, 5, 10, 15, 30, 60];
    const step = steps.find((s) => s * pps >= 70) ?? 60;
    const out: number[] = [];
    for (let s = 0; s * pps < timelineWidth; s += step) out.push(s);
    return out;
  }, [pps, timelineWidth]);

  const activeLocation = locate(cursor);

  return (
    <div
      className={`flex flex-col bg-[#131418] text-[#F2EEE6] border border-[#30333C] ${
        embedded ? "min-h-[820px]" : "h-[calc(100vh-56px)] min-h-[700px]"
      } overflow-hidden`}
    >
      {/* Top Studio Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b border-[#30333C] bg-[#1C1E24] shrink-0">
        <div className="flex items-center gap-3">
          <span className="font-semibold text-sm tracking-wide text-white flex items-center gap-2">
            <Film className="w-4 h-4 text-[#FF86BE]" /> {title}
          </span>
          <span className="text-[11px] font-mono text-[#A3A3AD]">
            {outDims[0]}×{outDims[1]} · {clips.length} clip(s) · {total.toFixed(1)}s
          </span>
          {statusMsg && <span className="text-[11px] text-[#FF86BE] truncate max-w-md">{statusMsg}</span>}
          {errorMsg && <span className="text-[11px] text-red-400 truncate max-w-md">{errorMsg}</span>}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={!undoStackRef.current.length && histTick >= 0}
            onClick={undo}
            title="Undo (Ctrl+Z)"
            className="px-2.5 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white disabled:opacity-40 cursor-pointer flex items-center gap-1"
          >
            <Undo2 className="w-3.5 h-3.5" /> Undo
          </button>
          <button
            type="button"
            disabled={!redoStackRef.current.length && histTick >= 0}
            onClick={redo}
            title="Redo (Ctrl+Shift+Z)"
            className="px-2.5 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white disabled:opacity-40 cursor-pointer flex items-center gap-1"
          >
            <Redo2 className="w-3.5 h-3.5" /> Redo
          </button>
          <button
            type="button"
            onClick={() => {
              pushHistory();
              setRemoveOriginalAudio((v) => !v);
            }}
            className={`px-2.5 py-1 text-xs border cursor-pointer flex items-center gap-1 ${
              removeOriginalAudio
                ? "border-red-500/70 bg-red-500/15 text-red-300"
                : "border-emerald-500/60 bg-emerald-500/10 text-emerald-300"
            }`}
            title="Toggle original clip sound on or off across the whole edit"
          >
            {removeOriginalAudio ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
            {removeOriginalAudio ? "Original Audio Removed" : "Keeping Original Clip Sound"}
          </button>
          <button
            type="button"
            disabled={!clips.length || job?.state === "rendering" || job?.state === "starting"}
            onClick={() => void handleBackendRender()}
            className="px-3.5 py-1 text-xs font-semibold bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-45 cursor-pointer flex items-center gap-1.5"
          >
            {job?.state === "rendering" || job?.state === "starting" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Download className="w-3.5 h-3.5" />
            )}
            Export MP4
          </button>
        </div>
      </div>

      {/* Main Split: Canvas Stage + Transport (Left) & Inspector Tabs (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 flex-1 min-h-0">
        {/* Stage & Transport */}
        <div className="lg:col-span-8 flex flex-col min-h-0 bg-[#0C0D10]">
          <div ref={stageRef} className="relative flex-1 flex items-center justify-center p-3 min-h-[260px] overflow-hidden">
            <canvas
              ref={canvasRef}
              width={canvasDims[0]}
              height={canvasDims[1]}
              onPointerDown={onCanvasPointerDown}
              onPointerMove={onCanvasPointerMove}
              onPointerUp={onCanvasPointerUp}
              className="max-h-full max-w-full bg-black shadow-[0_10px_35px_rgba(0,0,0,0.8)] border border-[#30333C]"
              style={{ aspectRatio: `${canvasDims[0]} / ${canvasDims[1]}` }}
            />
            {clips.length === 0 && (
              <div className="absolute inset-0 flex flex-col items-center justify-center bg-[#0C0D10]/90 text-center p-6 space-y-2">
                <p className="text-base font-semibold text-white">Timeline is empty</p>
                <p className="text-xs text-[#A3A3AD] max-w-sm">
                  Click <strong className="text-[#FF86BE]">+ Add</strong> on any video in the strip below to add multiple videos into one edit — no combining required!
                </p>
              </div>
            )}
          </div>

          {/* Scrub Bar + Transport Bar */}
          <div className="px-4 pt-2 pb-1 border-t border-[#30333C] bg-[#1C1E24] shrink-0">
            <input
              type="range"
              min={0}
              max={Math.max(0.1, total)}
              step={0.05}
              value={Math.min(cursor, Math.max(0.1, total))}
              onChange={(e) => {
                setPlaying(false);
                setCursor(Number(e.target.value));
              }}
              aria-label="Timeline scrub"
              className="w-full h-1.5 accent-[#FF86BE] cursor-pointer"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1.5 px-4 pb-2 bg-[#1C1E24] shrink-0">
            <button
              type="button"
              onClick={() => setPlaying((p) => !p)}
              disabled={!clips.length}
              className="w-9 h-8 bg-[#F2EEE6] text-[#111111] flex items-center justify-center cursor-pointer disabled:opacity-40"
              title="Play / Pause (Space)"
            >
              {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                setCursor((c) => Math.max(0, c - 5));
              }}
              className="px-2 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white cursor-pointer"
              title="Back 5 seconds"
            >
              -5s
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                setCursor((c) => Math.max(0, c - 1 / 30));
              }}
              className="px-2 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white cursor-pointer flex items-center gap-1"
              title="Back 1 frame"
            >
              <SkipBack className="w-3 h-3" /> 1f
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                setCursor((c) => Math.min(total, c + 1 / 30));
              }}
              className="px-2 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white cursor-pointer flex items-center gap-1"
              title="Forward 1 frame"
            >
              1f <SkipForward className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                setCursor((c) => Math.min(total, c + 5));
              }}
              className="px-2 py-1 text-xs border border-[#30333C] bg-[#24262E] text-white cursor-pointer"
              title="Forward 5 seconds"
            >
              +5s
            </button>
            <div className="font-mono text-xs px-2 text-white">
              {fmt(cursor)} <span className="text-[#A3A3AD]">/ {fmt(total)}</span>
            </div>
            <button
              type="button"
              onClick={() => setPreviewMuted((m) => !m)}
              className="px-2 py-1 text-xs border border-[#30333C] bg-[#24262E] text-[#A3A3AD] hover:text-white cursor-pointer"
              title="Mute browser preview"
            >
              {previewMuted ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
            </button>
            <div className="flex-1" />
            <button
              type="button"
              disabled={!clips.length}
              onClick={doTrimIn}
              className="px-2.5 py-1 text-xs border border-[#30333C] bg-[#24262E] hover:border-[#FF86BE] cursor-pointer disabled:opacity-40"
              title="Trim start of clip to playhead (I)"
            >
              Trim Start
            </button>
            <button
              type="button"
              disabled={!clips.length}
              onClick={doSplit}
              className="px-2.5 py-1 text-xs border border-[#30333C] bg-[#24262E] hover:border-[#FF86BE] cursor-pointer disabled:opacity-40 flex items-center gap-1"
              title="Split clip at playhead (S)"
            >
              <Scissors className="w-3 h-3 text-[#FF86BE]" /> Split
            </button>
            <button
              type="button"
              disabled={!clips.length}
              onClick={doTrimOut}
              className="px-2.5 py-1 text-xs border border-[#30333C] bg-[#24262E] hover:border-[#FF86BE] cursor-pointer disabled:opacity-40"
              title="Trim end of clip to playhead (O)"
            >
              Trim End
            </button>
          </div>
        </div>

        {/* Right Inspector Tabs */}
        <aside className="lg:col-span-4 border-l border-[#30333C] bg-[#1C1E24] flex flex-col min-h-0">
          <div className="flex border-b border-[#30333C] overflow-x-auto shrink-0">
            {(
              [
                { id: "clip", label: "Clip" },
                { id: "frame", label: "Frame" },
                { id: "look", label: "Look" },
                { id: "text", label: "Text" },
                { id: "audio", label: "Audio" },
                { id: "pic", label: "Pic" },
                { id: "export", label: "Export" },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`flex-1 py-2.5 px-2 text-xs font-semibold border-b-2 cursor-pointer whitespace-nowrap ${
                  tab === t.id ? "border-[#FF86BE] text-white bg-[#24262E]" : "border-transparent text-[#A3A3AD]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
            {/* CLIP TAB */}
            {tab === "clip" &&
              (!curClip ? (
                <p className="text-[#A3A3AD]">Select a clip on the timeline to trim it, adjust speed, transitions, or clip sound.</p>
              ) : (
                <div className="space-y-3">
                  <div>
                    <div className="text-sm font-bold text-white truncate">{curClip.name}</div>
                    <div className="text-[11px] text-[#A3A3AD]">
                      Plays {((curClip.out - curClip.in) / (curClip.speed ?? 1)).toFixed(2)}s · Source {curClip.sourceDur.toFixed(1)}s
                    </div>
                  </div>

                  {/* Interactive Trim Bar (from HTML editor) */}
                  <div>
                    <div className="text-[11px] text-[#A3A3AD] mb-1">Drag edges or bar to trim</div>
                    <div
                      ref={trimBarRef}
                      onPointerDown={(e) => {
                        const rect = e.currentTarget.getBoundingClientRect();
                        const edge = ((e.target as HTMLElement).dataset.edge as "l" | "r") || "m";
                        setPlaying(false);
                        trimDragRef.current = {
                          clipUid: curClip.uid,
                          edge,
                          rect,
                          x0: e.clientX,
                          origIn: curClip.in,
                          origOut: curClip.out,
                          sourceDur: curClip.sourceDur,
                        };
                        e.currentTarget.setPointerCapture(e.pointerId);
                      }}
                      onPointerMove={(e) => {
                        const d = trimDragRef.current;
                        if (!d) return;
                        const dx = ((e.clientX - d.x0) / d.rect.width) * d.sourceDur;
                        setClips((prev) =>
                          prev.map((c) => {
                            if (c.uid !== d.clipUid) return c;
                            if (d.edge === "l") return { ...c, in: Number(clamp(d.origIn + dx, 0, c.out - 0.15).toFixed(2)) };
                            if (d.edge === "r") return { ...c, out: Number(clamp(d.origOut + dx, c.in + 0.15, d.sourceDur).toFixed(2)) };
                            const len = d.origOut - d.origIn;
                            const ni = clamp(d.origIn + dx, 0, Math.max(0, d.sourceDur - len));
                            return { ...c, in: Number(ni.toFixed(2)), out: Number((ni + len).toFixed(2)) };
                          })
                        );
                      }}
                      onPointerUp={() => {
                        if (trimDragRef.current) {
                          trimDragRef.current = null;
                          pushHistory();
                        }
                      }}
                      className="relative h-12 rounded bg-black border border-[#30333C] overflow-hidden select-none touch-none"
                      style={
                        strips[curClip.media_id]
                          ? { backgroundImage: `url(${strips[curClip.media_id]})`, backgroundSize: "100% 100%" }
                          : undefined
                      }
                    >
                      <div
                        className="absolute inset-y-0 left-0 bg-black/75"
                        style={{ width: `${(curClip.in / curClip.sourceDur) * 100}%` }}
                      />
                      <div
                        className="absolute inset-y-0 right-0 bg-black/75"
                        style={{ left: `${(curClip.out / curClip.sourceDur) * 100}%` }}
                      />
                      <div
                        className="absolute inset-y-0 border-2 border-[#FF86BE] cursor-grab"
                        style={{
                          left: `${(curClip.in / curClip.sourceDur) * 100}%`,
                          width: `${((curClip.out - curClip.in) / curClip.sourceDur) * 100}%`,
                        }}
                      >
                        <div data-edge="l" className="absolute inset-y-0 left-0 w-2.5 bg-[#FF86BE] cursor-ew-resize" />
                        <div data-edge="r" className="absolute inset-y-0 right-0 w-2.5 bg-[#FF86BE] cursor-ew-resize" />
                      </div>
                      {activeLocation && activeLocation.clip.uid === curClip.uid && (
                        <div
                          className="absolute inset-y-0 w-0.5 bg-white pointer-events-none"
                          style={{ left: `${(activeLocation.local / curClip.sourceDur) * 100}%` }}
                        />
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-2 mt-2">
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Start (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          min={0}
                          max={curClip.out - 0.15}
                          value={curClip.in}
                          onChange={(e) => {
                            const v = clamp(Number(e.target.value), 0, curClip.out - 0.15);
                            setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, in: Number(v.toFixed(2)) } : c)));
                          }}
                          className="w-full px-2 py-1 bg-[#121317] border border-[#30333C] text-white"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">End (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          min={curClip.in + 0.15}
                          max={curClip.sourceDur}
                          value={curClip.out}
                          onChange={(e) => {
                            const v = clamp(Number(e.target.value), curClip.in + 0.15, curClip.sourceDur);
                            setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, out: Number(v.toFixed(2)) } : c)));
                          }}
                          className="w-full px-2 py-1 bg-[#121317] border border-[#30333C] text-white"
                        />
                      </label>
                    </div>
                  </div>

                  {/* Speed chips */}
                  <div>
                    <div className="text-[#A3A3AD] mb-1">Speed</div>
                    <div className="flex flex-wrap gap-1.5">
                      {[0.5, 0.75, 1, 1.25, 1.5, 2].map((sp) => (
                        <button
                          key={sp}
                          type="button"
                          onClick={() => {
                            pushHistory();
                            setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, speed: sp } : c)));
                          }}
                          className={`px-2.5 py-1 rounded-full border cursor-pointer ${
                            (curClip.speed ?? 1) === sp ? "bg-white text-black border-white font-semibold" : "border-[#30333C] bg-[#24262E]"
                          }`}
                        >
                          {sp}x
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Clip Original Sound Controls */}
                  <div className="p-2.5 bg-[#121317] border border-[#30333C] space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-white font-medium">This Clip&apos;s Original Sound</span>
                      <span className="font-mono text-[#FF86BE]">{Math.round((curClip.volume ?? 1) * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={2}
                      step={0.05}
                      value={curClip.volume ?? 1}
                      onChange={(e) =>
                        setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, volume: Number(e.target.value) } : c)))
                      }
                      className="w-full accent-[#FF86BE]"
                    />
                    <div className="flex items-center justify-between">
                      <label className="flex items-center gap-2 text-[#D4D4D8]">
                        <input
                          type="checkbox"
                          checked={Boolean(curClip.mute)}
                          onChange={(e) => {
                            pushHistory();
                            setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, mute: e.target.checked } : c)));
                          }}
                        />
                        Mute this clip&apos;s sound
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          const srcM = media.find((x) => x.id === curClip.media_id);
                          if (srcM) void handleExtractAudio(srcM);
                        }}
                        className="px-2 py-1 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black cursor-pointer"
                      >
                        Extract Audio
                      </button>
                    </div>
                  </div>

                  {/* Transition IN */}
                  <div>
                    <div className="text-[#A3A3AD] mb-1">Transition into this clip</div>
                    <div className="grid grid-cols-3 gap-1">
                      {TRANSITIONS.map((t) => (
                        <button
                          key={t.value}
                          type="button"
                          onClick={() => {
                            pushHistory();
                            setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, transition: t.value } : c)));
                          }}
                          className={`py-1 px-1.5 border text-[11px] cursor-pointer ${
                            (curClip.transition ?? "cut") === t.value
                              ? "border-[#FF86BE] bg-[#1F1218] text-white"
                              : "border-[#30333C] bg-[#24262E] text-[#A3A3AD]"
                          }`}
                        >
                          {t.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Quick Clip Actions */}
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    <button type="button" onClick={doSplit} className="px-2.5 py-1.5 border border-[#30333C] bg-[#24262E] cursor-pointer flex items-center gap-1">
                      <Scissors className="w-3 h-3" /> Split
                    </button>
                    <button type="button" onClick={doDup} className="px-2.5 py-1.5 border border-[#30333C] bg-[#24262E] cursor-pointer flex items-center gap-1">
                      <Copy className="w-3 h-3" /> Duplicate
                    </button>
                    <button type="button" onClick={() => moveClip(-1)} className="px-2.5 py-1.5 border border-[#30333C] bg-[#24262E] cursor-pointer">
                      ← Move Left
                    </button>
                    <button type="button" onClick={() => moveClip(1)} className="px-2.5 py-1.5 border border-[#30333C] bg-[#24262E] cursor-pointer">
                      Move Right →
                    </button>
                    <button type="button" onClick={doDelClip} className="px-2.5 py-1.5 border border-red-500/40 bg-red-500/10 text-red-300 cursor-pointer flex items-center gap-1">
                      <Trash2 className="w-3 h-3" /> Delete
                    </button>
                  </div>
                </div>
              ))}

            {/* FRAME TAB */}
            {tab === "frame" && (
              <div className="space-y-3">
                <div>
                  <div className="text-[#A3A3AD] mb-1">Aspect Ratio</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(
                      [
                        ["9:16", "9:16 Vertical"],
                        ["16:9", "16:9 Wide"],
                        ["1:1", "1:1 Square"],
                        ["4:5", "4:5 Portrait"],
                      ] as const
                    ).map(([v, lbl]) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => {
                          pushHistory();
                          setFrame((f) => ({ ...f, aspect: v }));
                        }}
                        className={`px-2.5 py-1 rounded-full border cursor-pointer ${
                          frame.aspect === v ? "bg-white text-black border-white font-semibold" : "border-[#30333C] bg-[#24262E]"
                        }`}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="text-[#A3A3AD] mb-1">Fit</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(
                      [
                        ["fill", "Fill & crop"],
                        ["fit_blur", "Fit with blur"],
                        ["fit_bars", "Fit with black bars"],
                      ] as const
                    ).map(([v, lbl]) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => {
                          pushHistory();
                          setFrame((f) => ({ ...f, fit: v }));
                          setClips((prev) => prev.map((c) => ({ ...c, framing_mode: v })));
                        }}
                        className={`px-2.5 py-1 rounded-full border cursor-pointer ${
                          frame.fit === v ? "bg-white text-black border-white font-semibold" : "border-[#30333C] bg-[#24262E]"
                        }`}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                </div>
                <label className="block space-y-1">
                  <span className="text-[#A3A3AD]">Zoom ({frame.zoom.toFixed(2)}x)</span>
                  <input
                    type="range"
                    min={1}
                    max={4}
                    step={0.02}
                    value={frame.zoom}
                    onChange={(e) => setFrame((f) => ({ ...f, zoom: Number(e.target.value) }))}
                    className="w-full accent-[#FF86BE]"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[#A3A3AD]">Pan Left / Right ({Math.round((curClip?.crop_x ?? frame.px * 100))}%)</span>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={curClip?.crop_x ?? Math.round(frame.px * 100)}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setFrame((f) => ({ ...f, px: val / 100 }));
                      if (curClip) setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, crop_x: val } : c)));
                    }}
                    className="w-full accent-[#FF86BE]"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[#A3A3AD]">Pan Up / Down ({Math.round((curClip?.crop_y ?? frame.py * 100))}%)</span>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={curClip?.crop_y ?? Math.round(frame.py * 100)}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setFrame((f) => ({ ...f, py: val / 100 }));
                      if (curClip) setClips((prev) => prev.map((c) => (c.uid === curClip.uid ? { ...c, crop_y: val } : c)));
                    }}
                    className="w-full accent-[#FF86BE]"
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      pushHistory();
                      setFrame((f) => ({ ...f, rot: (f.rot + 90) % 360 }));
                    }}
                    className="px-2.5 py-1 border border-[#30333C] bg-[#24262E] cursor-pointer"
                  >
                    Rotate 90° ({frame.rot}°)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      pushHistory();
                      setFrame((f) => ({ ...f, flip: !f.flip }));
                    }}
                    className="px-2.5 py-1 border border-[#30333C] bg-[#24262E] cursor-pointer"
                  >
                    {frame.flip ? "Unflip" : "Flip Horizontal"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      pushHistory();
                      setFrame((f) => ({ ...f, fit: "fill", zoom: 1, px: 0.5, py: 0.5, rot: 0, flip: false }));
                    }}
                    className="px-2.5 py-1 border border-[#30333C] bg-[#24262E] cursor-pointer"
                  >
                    Reset
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-2 border-t border-[#30333C]">
                  <label className="space-y-1">
                    <span className="text-[#A3A3AD]">Fade In ({frame.fadeIn.toFixed(1)}s)</span>
                    <input
                      type="range"
                      min={0}
                      max={3}
                      step={0.1}
                      value={frame.fadeIn}
                      onChange={(e) => setFrame((f) => ({ ...f, fadeIn: Number(e.target.value) }))}
                      className="w-full accent-[#FF86BE]"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-[#A3A3AD]">Fade Out ({frame.fadeOut.toFixed(1)}s)</span>
                    <input
                      type="range"
                      min={0}
                      max={3}
                      step={0.1}
                      value={frame.fadeOut}
                      onChange={(e) => setFrame((f) => ({ ...f, fadeOut: Number(e.target.value) }))}
                      className="w-full accent-[#FF86BE]"
                    />
                  </label>
                </div>
              </div>
            )}

            {/* LOOK TAB */}
            {tab === "look" && (
              <div className="space-y-3">
                <div>
                  <div className="text-[#A3A3AD] mb-1">Cinematic Presets</div>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(LOOK_PRESETS).map(([k, vals]) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => {
                          pushHistory();
                          setLook({
                            preset: k,
                            bright: vals[0],
                            contrast: vals[1],
                            sat: vals[2],
                            warm: vals[3],
                            vig: vals[4],
                            blur: vals[5],
                          });
                        }}
                        className={`px-2.5 py-1 rounded-full border capitalize cursor-pointer ${
                          look.preset === k ? "bg-white text-black border-white font-semibold" : "border-[#30333C] bg-[#24262E]"
                        }`}
                      >
                        {k}
                      </button>
                    ))}
                  </div>
                </div>
                {(
                  [
                    ["Brightness", "bright", 50, 150, 1, "%"],
                    ["Contrast", "contrast", 50, 160, 1, "%"],
                    ["Saturation", "sat", 0, 200, 1, "%"],
                    ["Warmth", "warm", -100, 100, 1, ""],
                    ["Vignette", "vig", 0, 100, 1, "%"],
                    ["Blur", "blur", 0, 10, 0.5, "px"],
                  ] as const
                ).map(([lbl, key, mn, mx, st, unit]) => (
                  <label key={key} className="block space-y-1">
                    <span className="text-[#A3A3AD]">
                      {lbl}: {look[key]}
                      {unit}
                    </span>
                    <input
                      type="range"
                      min={mn}
                      max={mx}
                      step={st}
                      value={look[key]}
                      onChange={(e) => setLook((l) => ({ ...l, preset: "custom", [key]: Number(e.target.value) }))}
                      className="w-full accent-[#FF86BE]"
                    />
                  </label>
                ))}
              </div>
            )}

            {/* TEXT TAB */}
            {tab === "text" && (
              <div className="space-y-3">
                <button
                  type="button"
                  onClick={addTextAtPlayhead}
                  className="w-full py-2 bg-[#FF86BE] text-[#111111] font-semibold cursor-pointer flex items-center justify-center gap-1"
                >
                  <TypeIcon className="w-3.5 h-3.5" /> Add Text at Playhead
                </button>
                <div className="space-y-1">
                  {texts.map((t) => (
                    <button
                      key={t.uid}
                      type="button"
                      onClick={() => {
                        setSelTextUid(t.uid);
                        if (cursor < t.start || cursor >= t.end) setCursor(t.start + 0.05);
                      }}
                      className={`w-full text-left px-2.5 py-1.5 border flex justify-between cursor-pointer ${
                        selTextUid === t.uid ? "border-[#FF86BE] bg-[#1F1218]" : "border-[#30333C] bg-[#121317]"
                      }`}
                    >
                      <span className="truncate">{t.text.split("\n")[0] || "Text"}</span>
                      <span className="font-mono text-[#A3A3AD]">{t.start.toFixed(1)}–{t.end.toFixed(1)}s</span>
                    </button>
                  ))}
                  {!texts.length && <p className="text-[#A3A3AD]">No text titles yet (captions/titles stay off unless you add them).</p>}
                </div>

                {curText && (
                  <div className="space-y-2.5 border-t border-[#30333C] pt-3">
                    <textarea
                      rows={2}
                      value={curText.text}
                      onChange={(e) =>
                        setTexts((prev) => prev.map((t) => (t.uid === curText.uid ? { ...t, text: e.target.value } : t)))
                      }
                      className="w-full p-2 bg-[#121317] border border-[#30333C] text-white"
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Show at (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          value={curText.start}
                          onChange={(e) =>
                            setTexts((prev) =>
                              prev.map((t) => (t.uid === curText.uid ? { ...t, start: clamp(Number(e.target.value), 0, t.end - 0.1) } : t))
                            )
                          }
                          className="w-full px-2 py-1 bg-[#121317] border border-[#30333C] text-white"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Hide at (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          value={curText.end}
                          onChange={(e) =>
                            setTexts((prev) =>
                              prev.map((t) => (t.uid === curText.uid ? { ...t, end: Math.max(t.start + 0.1, Number(e.target.value)) } : t))
                            )
                          }
                          className="w-full px-2 py-1 bg-[#121317] border border-[#30333C] text-white"
                        />
                      </label>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {(["plain", "shadow", "outline", "box"] as const).map((st) => (
                        <button
                          key={st}
                          type="button"
                          onClick={() => setTexts((prev) => prev.map((t) => (t.uid === curText.uid ? { ...t, style: st } : t)))}
                          className={`px-2 py-1 rounded-full border capitalize cursor-pointer ${
                            curText.style === st ? "bg-white text-black border-white font-semibold" : "border-[#30333C] bg-[#24262E]"
                          }`}
                        >
                          {st}
                        </button>
                      ))}
                    </div>
                    <label className="block space-y-1">
                      <span className="text-[#A3A3AD]">Size ({curText.size.toFixed(1)}%)</span>
                      <input
                        type="range"
                        min={2}
                        max={22}
                        step={0.5}
                        value={curText.size}
                        onChange={(e) =>
                          setTexts((prev) => prev.map((t) => (t.uid === curText.uid ? { ...t, size: Number(e.target.value) } : t)))
                        }
                        className="w-full accent-[#FF86BE]"
                      />
                    </label>
                    <div className="grid grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Text Colour</span>
                        <input
                          type="color"
                          value={curText.color}
                          onChange={(e) =>
                            setTexts((prev) => prev.map((t) => (t.uid === curText.uid ? { ...t, color: e.target.value } : t)))
                          }
                          className="w-full h-8 bg-[#121317] border border-[#30333C]"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Box / Outline</span>
                        <input
                          type="color"
                          value={curText.bg}
                          onChange={(e) =>
                            setTexts((prev) => prev.map((t) => (t.uid === curText.uid ? { ...t, bg: e.target.value } : t)))
                          }
                          className="w-full h-8 bg-[#121317] border border-[#30333C]"
                        />
                      </label>
                    </div>
                    <p className="text-[11px] text-[#A3A3AD]">Tip: Drag text directly on the video preview to move it.</p>
                    <button
                      type="button"
                      onClick={() => {
                        pushHistory();
                        setTexts((prev) => prev.filter((t) => t.uid !== curText.uid));
                        setSelTextUid(null);
                      }}
                      className="px-2.5 py-1 border border-red-500/40 bg-red-500/10 text-red-300 cursor-pointer"
                    >
                      Delete Text
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* AUDIO TAB (Extracted Audio + Keep / Remove Original Sound + Music) */}
            {tab === "audio" && (
              <div className="space-y-3">
                <div className="p-2.5 border border-[#30333C] bg-[#121317] space-y-2">
                  <div className="text-white font-semibold">Clip Original Sound Mode</div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        pushHistory();
                        setRemoveOriginalAudio(false);
                      }}
                      className={`py-1.5 px-2 border text-[11px] cursor-pointer ${
                        !removeOriginalAudio ? "border-[#FF86BE] bg-[#1F1218] text-white" : "border-[#30333C] bg-[#24262E] text-[#A3A3AD]"
                      }`}
                    >
                      Keep Original Clip Audio
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        pushHistory();
                        setRemoveOriginalAudio(true);
                      }}
                      className={`py-1.5 px-2 border text-[11px] cursor-pointer ${
                        removeOriginalAudio ? "border-red-400 bg-red-500/15 text-red-200" : "border-[#30333C] bg-[#24262E] text-[#A3A3AD]"
                      }`}
                    >
                      Remove Original Audio
                    </button>
                  </div>
                  <p className="text-[11px] text-[#A3A3AD]">
                    Default keeps each clip&apos;s own original synced sound, mixed cleanly with any extracted audio track below.
                  </p>
                </div>

                {curClip && (
                  <button
                    type="button"
                    onClick={() => {
                      const srcM = media.find((x) => x.id === curClip.media_id);
                      if (srcM) void handleExtractAudio(srcM);
                    }}
                    className="w-full py-2 border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black font-medium cursor-pointer flex items-center justify-center gap-1.5"
                  >
                    <Music className="w-3.5 h-3.5" /> Extract Audio from &ldquo;{curClip.name}&rdquo; &amp; Add Track
                  </button>
                )}

                <label className="w-full py-2 border border-[#30333C] bg-[#24262E] hover:border-[#FF86BE] text-white font-medium cursor-pointer flex items-center justify-center gap-1.5">
                  <Upload className="w-3.5 h-3.5 text-[#FF86BE]" /> Upload Separate Audio File (.mp3, .wav, .aac, .m4a, .ogg, .flac)
                  <input
                    type="file"
                    accept=".mp3,.wav,.aac,.m4a,.ogg,.flac,audio/*"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.target.value = "";
                      void handleStudioAudioUpload(f);
                    }}
                  />
                </label>

                <div className="space-y-1">
                  <div className="text-[#A3A3AD]">Extracted Audio &amp; Music Library (click + to add)</div>
                  <div className="max-h-36 overflow-y-auto space-y-1">
                    {tracks.map((t) => (
                      <div key={t.id} className="flex items-center justify-between gap-2 p-2 border border-[#30333C] bg-[#121317]">
                        <div className="min-w-0">
                          <div className="text-white truncate">{t.title}</div>
                          <div className="text-[10px] text-[#A3A3AD]">
                            {t.category} · {(t.duration_seconds ?? 0).toFixed(1)}s
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => addTrackToTimeline(t)}
                          className="px-2 py-1 bg-[#FF86BE] text-black font-semibold shrink-0 cursor-pointer flex items-center gap-1"
                        >
                          <Plus className="w-3 h-3" /> Add
                        </button>
                      </div>
                    ))}
                    {!tracks.length && <p className="text-[#A3A3AD]">Extract audio from any video above, or upload music in Music Library.</p>}
                  </div>
                </div>

                {curAudio && (
                  <div className="p-2.5 border border-[#FF86BE] bg-[#121317] space-y-2">
                    <div className="flex justify-between items-center">
                      <span className="text-white font-semibold truncate">{curAudio.title}</span>
                      <button
                        type="button"
                        onClick={() => {
                          pushHistory();
                          setAudioClips((prev) => prev.filter((a) => a.uid !== curAudio.uid));
                          setSelAudioUid(null);
                        }}
                        className="text-red-400 text-[11px] cursor-pointer"
                      >
                        Remove
                      </button>
                    </div>
                    <label className="block space-y-1">
                      <span className="text-[#A3A3AD]">Audio Volume ({Math.round((curAudio.volume ?? 0.85) * 100)}%)</span>
                      <input
                        type="range"
                        min={0}
                        max={1.5}
                        step={0.05}
                        value={curAudio.volume ?? 0.85}
                        onChange={(e) =>
                          setAudioClips((prev) =>
                            prev.map((a) => (a.uid === curAudio.uid ? { ...a, volume: Number(e.target.value) } : a))
                          )
                        }
                        className="w-full accent-[#FF86BE]"
                      />
                    </label>
                    <div className="grid grid-cols-3 gap-1.5">
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">At (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          min={0}
                          value={curAudio.start_at}
                          onChange={(e) =>
                            setAudioClips((prev) =>
                              prev.map((a) => (a.uid === curAudio.uid ? { ...a, start_at: Math.max(0, Number(e.target.value)) } : a))
                            )
                          }
                          className="w-full px-1.5 py-1 bg-[#1C1E24] border border-[#30333C] text-white"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">In (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          min={0}
                          value={curAudio.in}
                          onChange={(e) =>
                            setAudioClips((prev) =>
                              prev.map((a) => (a.uid === curAudio.uid ? { ...a, in: Math.max(0, Number(e.target.value)) } : a))
                            )
                          }
                          className="w-full px-1.5 py-1 bg-[#1C1E24] border border-[#30333C] text-white"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[#A3A3AD]">Out (s)</span>
                        <input
                          type="number"
                          step="0.1"
                          min={curAudio.in + 0.2}
                          value={curAudio.out ?? curAudio.maxDuration}
                          onChange={(e) =>
                            setAudioClips((prev) =>
                              prev.map((a) =>
                                a.uid === curAudio.uid ? { ...a, out: Math.max(a.in + 0.2, Number(e.target.value)) } : a
                              )
                            )
                          }
                          className="w-full px-1.5 py-1 bg-[#1C1E24] border border-[#30333C] text-white"
                        />
                      </label>
                    </div>
                  </div>
                )}

                <div className="p-2.5 border border-[#30333C] bg-[#121317] space-y-2">
                  <div className="text-[#A3A3AD]">ElevenLabs Voiceover (optional)</div>
                  <textarea
                    rows={2}
                    value={voiceText}
                    onChange={(e) => setVoiceText(e.target.value)}
                    placeholder="Type dialogue or narration..."
                    className="w-full p-2 bg-[#1C1E24] border border-[#30333C] text-white"
                  />
                  <button
                    type="button"
                    disabled={voiceBusy || !voiceText.trim()}
                    onClick={() => void handleGenerateVoice()}
                    className="w-full py-1.5 bg-[#24262E] border border-[#FF86BE] text-[#FF86BE] hover:bg-[#FF86BE] hover:text-black cursor-pointer disabled:opacity-40"
                  >
                    {voiceBusy ? "Generating..." : "Generate Voice & Add to Audio Track"}
                  </button>
                </div>
              </div>
            )}

            {/* PIC TAB */}
            {tab === "pic" && (
              <div className="space-y-3">
                <label className="block p-3 border border-dashed border-[#3F3F46] bg-[#121317] text-center cursor-pointer">
                  <ImageIcon className="w-4 h-4 text-[#FF86BE] mx-auto mb-1" />
                  <span className="text-[#D4D4D8]">{picBusy ? "Uploading..." : "Upload Photo / Logo Overlay"}</span>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      void handlePicUpload(e.target.files?.[0]);
                      e.currentTarget.value = "";
                    }}
                  />
                </label>
                {uploadedRefs.map((r) => (
                  <div key={r.ref_id} className="flex items-center justify-between p-2 border border-[#30333C] bg-[#121317]">
                    <span className="truncate">{r.name}</span>
                    <button
                      type="button"
                      onClick={() => {
                        const ov: OverlayItem = {
                          uid: uid(),
                          ref_id: r.ref_id,
                          name: r.name,
                          at: Number(cursor.toFixed(2)),
                          duration: 3,
                          x: 50,
                          y: 25,
                          scale: 0.35,
                          opacity: 1,
                          contrast: 1,
                          saturation: 1,
                          brightness: 0,
                        };
                        setImageOverlays((prev) => [...prev, ov]);
                        setSelOverlayUid(ov.uid);
                      }}
                      className="px-2 py-0.5 bg-[#FF86BE] text-black cursor-pointer"
                    >
                      + Place
                    </button>
                  </div>
                ))}
                {curOverlay && (
                  <div className="p-2.5 border border-[#FF86BE] bg-[#121317] space-y-2">
                    <div className="flex justify-between">
                      <span className="text-white font-semibold">{curOverlay.name}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setImageOverlays((prev) => prev.filter((o) => o.uid !== curOverlay.uid));
                          setSelOverlayUid(null);
                        }}
                        className="text-red-400 cursor-pointer"
                      >
                        Remove
                      </button>
                    </div>
                    <label className="block">
                      <span className="text-[#A3A3AD]">Scale ({Math.round((curOverlay.scale ?? 0.35) * 100)}%)</span>
                      <input
                        type="range"
                        min={0.1}
                        max={0.95}
                        step={0.05}
                        value={curOverlay.scale ?? 0.35}
                        onChange={(e) =>
                          setImageOverlays((prev) => prev.map((o) => (o.uid === curOverlay.uid ? { ...o, scale: Number(e.target.value) } : o)))
                        }
                        className="w-full accent-[#FF86BE]"
                      />
                    </label>
                    <label className="block">
                      <span className="text-[#A3A3AD]">Opacity ({Math.round((curOverlay.opacity ?? 1) * 100)}%)</span>
                      <input
                        type="range"
                        min={0.1}
                        max={1}
                        step={0.05}
                        value={curOverlay.opacity ?? 1}
                        onChange={(e) =>
                          setImageOverlays((prev) => prev.map((o) => (o.uid === curOverlay.uid ? { ...o, opacity: Number(e.target.value) } : o)))
                        }
                        className="w-full accent-[#FF86BE]"
                      />
                    </label>
                  </div>
                )}
              </div>
            )}

            {/* EXPORT TAB */}
            {tab === "export" && (
              <div className="space-y-3">
                <div className="p-3 bg-[#121317] border border-[#30333C] font-mono space-y-1 text-[11px]">
                  <div className="text-white">Resolution: {outDims[0]}×{outDims[1]} ({frame.aspect})</div>
                  <div className="text-[#A3A3AD]">Clips: {clips.length} ({total.toFixed(1)}s)</div>
                  <div className="text-[#A3A3AD]">
                    Audio: {removeOriginalAudio ? "Original muted" : "Each clip's original synced sound"} + {audioClips.length} extra track(s)
                  </div>
                  <div className="text-[#A3A3AD]">Codec: H.264 CRF 19 · AAC 192 kbps · Watermark-free</div>
                </div>
                <button
                  type="button"
                  disabled={!clips.length || job?.state === "rendering" || job?.state === "starting"}
                  onClick={() => void handleBackendRender()}
                  className="w-full py-2.5 bg-[#FF86BE] hover:bg-[#ff6eb1] text-black font-semibold cursor-pointer disabled:opacity-45"
                >
                  {job?.state === "rendering" || job?.state === "starting" ? "Rendering final MP4..." : "Export Final MP4"}
                </button>
                {job?.state === "failed" && <p className="text-red-400">{job.error}</p>}
                {job?.state === "done" && job.file && (
                  <div className="space-y-2 border border-emerald-500/40 bg-[#121317] p-2.5">
                    <div className="text-emerald-400 font-semibold">Export ready!</div>
                    <video src={quickFileUrl(job.file)} controls className="w-full max-h-60 bg-black border border-[#30333C]" />
                    <a
                      href={quickFileUrl(job.file, true)}
                      download
                      className="block w-full py-2 text-center bg-white text-black font-semibold"
                    >
                      Download MP4
                    </a>
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Bottom CapCut Source Strip + Interactive Multi-Track Filmstrip Timeline */}
      <footer className="border-t border-[#30333C] bg-[#1C1E24] shrink-0">
        {/* Source Media Strip with + Add & Preview */}
        <div className="flex items-center gap-2 px-3 py-2 border-b border-[#30333C] overflow-x-auto">
          <label className="flex items-center gap-1.5 px-2.5 py-1.5 border border-dashed border-[#FF86BE] bg-[#121317] text-xs text-[#FF86BE] cursor-pointer shrink-0 hover:bg-[#1F1218]">
            <Upload className="w-3.5 h-3.5" />
            <span>{uploading ? uploadProgress || "Uploading..." : "+ Upload Videos"}</span>
            <input
              type="file"
              accept=".mp4,.mov,.mkv,.webm,.m4v,.avi,video/*"
              multiple
              disabled={uploading}
              className="hidden"
              onChange={(e) => {
                const picked = Array.from(e.target.files ?? []);
                e.currentTarget.value = "";
                if (picked.length) void handleStudioUpload(picked);
              }}
            />
          </label>
          {uploadQueue.length > 0 && <span className="text-xs text-[#A3A3AD]">{uploadQueue.length} queued</span>}

          {media.map((m) => (
            <div
              key={m.id}
              className="flex items-center gap-2 bg-[#24262E] border border-[#30333C] rounded px-2 py-1 shrink-0"
            >
              <button
                type="button"
                onClick={() => setPreviewSource(m)}
                title="Preview this video before adding"
                className="flex items-center gap-1.5 text-left cursor-pointer"
              >
                <div className="w-12 h-7 bg-black rounded overflow-hidden relative flex items-center justify-center shrink-0">
                  <video
                    src={`${mediaStreamUrl(m.id)}#t=${Math.min(5, (m.duration_seconds ?? 10) / 2)}`}
                    preload="metadata"
                    muted
                    className="w-full h-full object-cover"
                  />
                  <Eye className="w-3 h-3 text-white/80 absolute" />
                </div>
                <div className="max-w-[120px]">
                  <div className="text-[11px] text-white truncate">{m.file_name}</div>
                  <div className="text-[10px] font-mono text-[#A3A3AD]">{(m.duration_seconds ?? 0).toFixed(1)}s</div>
                </div>
              </button>
              <button
                type="button"
                onClick={() => addSourceToTimeline(m)}
                className="px-2 py-1 bg-[#FF86BE] hover:bg-[#ff6eb1] text-black text-xs font-bold rounded cursor-pointer flex items-center gap-0.5"
                title="Add this clip individually to timeline"
              >
                <Plus className="w-3.5 h-3.5" /> Add
              </button>
            </div>
          ))}
        </div>

        {/* Multi-Track Timeline */}
        <div
          ref={timelineRef}
          onPointerDown={onTimelinePointerDown}
          onPointerMove={onTimelinePointerMove}
          onPointerUp={onTimelinePointerUp}
          onPointerCancel={onTimelinePointerUp}
          className="relative overflow-x-auto overflow-y-hidden h-[176px] select-none touch-pan-x bg-[#131418]"
        >
          <div ref={timelineInnerRef} className="relative h-full" style={{ width: timelineWidth }}>
            {/* Ruler */}
            <div className="absolute inset-x-0 top-0 h-6 border-b border-[#30333C] cursor-pointer">
              {rulerSteps.map((s) => (
                <div
                  key={s}
                  style={{ left: s * pps }}
                  className="absolute inset-y-0 border-l border-[#30333C] pl-1 pt-0.5 text-[10px] font-mono text-[#A3A3AD]"
                >
                  {fmt(s).replace(".00", "")}
                </div>
              ))}
            </div>

            {/* Video Track */}
            <div className="absolute inset-x-0 top-8 h-[68px] flex">
              {clipTimeline.map(({ clip, effDur, spd }) => {
                const w = Math.max(12, effDur * pps - 2);
                const selected = clip.uid === selClipUid;
                return (
                  <div
                    key={clip.uid}
                    data-clip-uid={clip.uid}
                    style={{
                      width: w,
                      backgroundImage: strips[clip.media_id] ? `url(${strips[clip.media_id]})` : undefined,
                      backgroundSize: strips[clip.media_id]
                        ? `${(w * clip.sourceDur) / Math.max(0.1, clip.out - clip.in)}px 100%`
                        : undefined,
                      backgroundPosition: strips[clip.media_id]
                        ? `${-((clip.in / clip.sourceDur) * ((w * clip.sourceDur) / Math.max(0.1, clip.out - clip.in)))}px 0`
                        : undefined,
                    }}
                    className={`relative h-full flex-none rounded bg-[#39445E] mr-0.5 overflow-hidden border-2 cursor-pointer ${
                      selected ? "border-[#FF86BE]" : "border-transparent"
                    }`}
                  >
                    <div
                      data-edge="l"
                      className={`absolute inset-y-0 left-0 w-2.5 cursor-ew-resize z-10 ${selected ? "bg-[#FF86BE]" : ""}`}
                    />
                    <div
                      data-edge="r"
                      className={`absolute inset-y-0 right-0 w-2.5 cursor-ew-resize z-10 ${selected ? "bg-[#FF86BE]" : ""}`}
                    />
                    {spd !== 1 && (
                      <span className="absolute top-1 right-3 text-[10px] font-mono bg-[#FF86BE] text-black px-1 rounded">
                        {spd}x
                      </span>
                    )}
                    {(removeOriginalAudio || clip.mute) && (
                      <span className="absolute top-1 left-3 text-[10px] bg-black/75 text-red-300 px-1 rounded">
                        muted
                      </span>
                    )}
                    <span className="absolute left-2.5 right-2.5 bottom-1 text-[11px] font-semibold bg-black/75 text-white px-1.5 py-0.5 rounded truncate">
                      {clip.name} · {effDur.toFixed(1)}s
                    </span>
                  </div>
                );
              })}
            </div>

            {/* Text Track */}
            <div className="absolute inset-x-0 top-[102px] h-7">
              {texts.map((t) => (
                <div
                  key={t.uid}
                  data-text-uid={t.uid}
                  style={{ left: t.start * pps, width: Math.max(24, (t.end - t.start) * pps) }}
                  className={`absolute inset-y-0 bg-[#F2EEE6] text-[#16171B] rounded text-[11px] font-bold px-3 flex items-center truncate cursor-grab border-2 ${
                    selTextUid === t.uid ? "border-[#FF86BE]" : "border-transparent"
                  }`}
                >
                  <div data-edge="l" className="absolute inset-y-0 left-0 w-2 cursor-ew-resize" />
                  <span className="truncate">{t.text.split("\n")[0] || "Text"}</span>
                  <div data-edge="r" className="absolute inset-y-0 right-0 w-2 cursor-ew-resize" />
                </div>
              ))}
            </div>

            {/* Extracted Audio / Music Track */}
            <div className="absolute inset-x-0 top-[134px] h-8">
              {audioClips.map((ac) => {
                const dur = Math.max(0.5, (ac.out ?? ac.maxDuration) - ac.in);
                return (
                  <div
                    key={ac.uid}
                    data-audio-uid={ac.uid}
                    style={{ left: ac.start_at * pps, width: Math.max(28, dur * pps) }}
                    className={`absolute inset-y-0 rounded text-[11px] px-2.5 flex items-center gap-1.5 cursor-grab border ${
                      selAudioUid === ac.uid ? "border-[#FF86BE] bg-[#2D1924] text-white" : "border-[#30333C] bg-[#1E2E2B] text-emerald-200"
                    }`}
                  >
                    <Music className="w-3 h-3 shrink-0" />
                    <span className="truncate">{ac.title}</span>
                  </div>
                );
              })}
            </div>

            {/* Reorder Insertion Line & Playhead */}
            <div ref={insLineRef} className="hidden absolute top-8 h-[68px] w-1 bg-white z-20 pointer-events-none" />
            <div
              style={{ left: cursor * pps }}
              className="absolute inset-y-0 w-0.5 bg-[#FF86BE] z-30 pointer-events-none"
            >
              <div className="w-2.5 h-2.5 bg-[#FF86BE] -translate-x-1 rotate-45 -translate-y-1" />
            </div>
          </div>
        </div>

        {/* Bottom Hint + Timeline Zoom */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-1.5 border-t border-[#30333C] text-[11px] text-[#A3A3AD]">
          <span>Drag clip edges to trim · Drag clips to reorder · Click &ldquo;+ Add&rdquo; on any video above to use multiple videos without combining</span>
          <label className="flex items-center gap-2">
            <span>Timeline Zoom</span>
            <input
              type="range"
              min={15}
              max={240}
              value={pps}
              onChange={(e) => setPps(Number(e.target.value))}
              className="w-28 accent-[#FF86BE]"
            />
          </label>
        </div>
      </footer>

      {/* Modal Preview when clicking any Source Video before adding */}
      {previewSource && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4"
          onClick={() => setPreviewSource(null)}
        >
          <div
            className="bg-[#1C1E24] border border-[#30333C] max-w-2xl w-full p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="text-sm font-semibold text-white truncate">
                Preview: {previewSource.file_name} ({(previewSource.duration_seconds ?? 0).toFixed(1)}s)
              </div>
              <button type="button" onClick={() => setPreviewSource(null)} className="text-[#A3A3AD] hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <video
              key={previewSource.id}
              src={mediaStreamUrl(previewSource.id)}
              controls
              autoPlay
              className="w-full max-h-[60vh] bg-black border border-[#30333C]"
            />
            <div className="flex flex-wrap justify-end gap-2">
              {previewSource.has_audio ? (
                <button
                  type="button"
                  onClick={() => {
                    void handleExtractAudio(previewSource);
                    setPreviewSource(null);
                  }}
                  className="px-3 py-1.5 text-xs border border-[#30333C] bg-[#24262E] text-white hover:border-[#FF86BE] cursor-pointer flex items-center gap-1"
                >
                  <Music className="w-3.5 h-3.5 text-[#FF86BE]" /> Extract Audio Track
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  addSourceToTimeline(previewSource);
                  setPreviewSource(null);
                }}
                className="px-4 py-1.5 text-xs font-semibold bg-[#FF86BE] text-black cursor-pointer flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" /> Add to Timeline
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
