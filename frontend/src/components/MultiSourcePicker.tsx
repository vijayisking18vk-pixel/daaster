"use client";

import { useEffect, useState } from "react";
import { API_BASE_URL, combineVideos, getBgJob, getMediaList, getTaskProgress, type SourceMedia } from "@/lib/api";

// Upload one file over XHR so we get real progress and no fetch body-copy.
function xhrUpload(file: File, onProgress: (pct: number) => void): Promise<{ id: number }> {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("permission_confirmed", "true");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/media/upload`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText)); } catch { reject(new Error("Bad upload response")); }
      } else {
        try { reject(new Error(JSON.parse(xhr.responseText).detail || `Upload failed (${xhr.status})`)); }
        catch { reject(new Error(`Upload failed (${xhr.status})`)); }
      }
    };
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.send(fd);
  });
}

const VIDEO = /\.(mp4|mov|mkv|m4v|webm|avi)$/i;

/** Upload several videos (or a whole folder), tick the ones to use, and edit them as one.
 *  One ticked video is used as it is; several are joined in the order ticked (#1, #2, ...). */
export default function MultiSourcePicker({ format, onPicked }: { format: string; onPicked: (id: number) => void }) {
  const [lib, setLib] = useState<SourceMedia[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [rightsOk, setRightsOk] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  type ProgRow = { name: string; pct: number; state: "queued" | "uploading" | "done" | "failed"; error?: string };
  const [prog, setProg] = useState<ProgRow[]>([]);

  const load = async () => {
    const r = await getMediaList();
    const ok = r.media.filter((m) => m.rights_status === "approved");
    setLib(ok);
    return ok;
  };
  useEffect(() => {
    void load().catch(() => undefined);
  }, []);

  const upload = async () => {
    setBusy(true);
    setMsg(null);
    // seed progress rows so the user sees them appear immediately
    setProg(files.map((f) => ({ name: f.name, pct: 0, state: "queued" as const })));
    const made: number[] = [];
    const errors: string[] = [];
    const CONCURRENCY = 6; // six at a time — backend runs each in its own thread now
    let next = 0;
    const worker = async () => {
      while (true) {
        const i = next++;
        if (i >= files.length) return;
        const f = files[i];
        setProg((p) => p.map((r, k) => k === i ? { ...r, state: "uploading" } : r));
        try {
          const { id } = await xhrUpload(f, (pct) =>
            setProg((p) => p.map((r, k) => k === i ? { ...r, pct } : r)));
          made.push(id);
          setProg((p) => p.map((r, k) => k === i ? { ...r, pct: 100, state: "done" } : r));
        } catch (e) {
          const msg = e instanceof Error ? e.message : "failed";
          errors.push(`${f.name}: ${msg}`);
          setProg((p) => p.map((r, k) => k === i ? { ...r, state: "failed", error: msg } : r));
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(CONCURRENCY, files.length) }, worker));
    setFiles([]);
    await load();
    setPicked((p) => [...p, ...made.filter((id) => !p.includes(id))]);
    setMsg(errors.length
      ? `${made.length} uploaded, ${errors.length} failed: ${errors.slice(0, 2).join("; ")}`
      : `${made.length} uploaded and ticked. Untick any you don't want, then press Use.`);
    setBusy(false);
  };

  const use = async () => {
    if (picked.length === 1) {
      onPicked(picked[0]);
      setMsg("Selected.");
      return;
    }
    setBusy(true);
    try {
      const { task_id } = await combineVideos(picked, format);
      for (;;) {
        await new Promise((r) => setTimeout(r, 3000));
        const [p, j] = await Promise.all([getTaskProgress(task_id).catch(() => null), getBgJob(task_id)]);
        if (p) setMsg(`Joining ${picked.length} videos · ${p.step} · ${p.percent}%`);
        if (j.status === "failed") throw new Error(j.error ?? "Joining failed");
        if (j.status === "done" && j.media_id) {
          await load();
          onPicked(j.media_id);
          setPicked([]);
          setMsg(`Joined ${picked.length} videos into one and selected it. Now make your edit.`);
          return;
        }
      }
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Joining failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border border-[#27272A] p-3 space-y-3 text-sm">
      <p className="text-[#D4D4D8]">Optional: Combine several videos into one <span className="text-xs text-[#71717A]">· upload several or a folder, then tick which ones to stitch together</span></p>
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-xs underline cursor-pointer">
          Add videos
          <input type="file" accept=".mp4,.mov,.mkv,.webm,.m4v,.avi,video/*" multiple className="hidden"
            onChange={(e) => {
              const picked = Array.from(e.target.files ?? []);
              if (picked.length) setFiles((p) => [...p, ...picked]);
              e.currentTarget.value = "";
            }} />
        </label>
        <label className="text-xs underline cursor-pointer">
          Add a whole folder
          <input type="file" multiple className="hidden" {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
            onChange={(e) => {
              const picked = Array.from(e.target.files ?? []).filter((f) => VIDEO.test(f.name));
              if (picked.length) setFiles((p) => [...p, ...picked]);
              e.currentTarget.value = "";
            }} />
        </label>
        {!!files.length && (
          <>
            <span className="text-xs text-[#A1A1AA]">{files.length} ready</span>
            <button className="text-xs text-[#A1A1AA]" onClick={() => setFiles([])}>Clear</button>
            <label className="text-xs flex items-center gap-1 text-[#A1A1AA]">
              <input type="checkbox" checked={rightsOk} onChange={(e) => setRightsOk(e.target.checked)} />
              I own these videos or have permission to edit them
            </label>
            <button disabled={!rightsOk || busy} onClick={upload} className="bg-white text-black px-2 py-1 text-xs disabled:opacity-40">
              Upload {files.length}
            </button>
          </>
        )}
      </div>
      {!!prog.length && (
        <div className="space-y-1 max-h-40 overflow-y-auto border border-[#27272A] p-2 bg-[#0e0e0e]">
          <div className="flex items-center justify-between text-[11px] text-[#A1A1AA]">
            <span>
              Uploading {prog.filter(p => p.state === "uploading").length}/{prog.length} ·
              done {prog.filter(p => p.state === "done").length} ·
              failed {prog.filter(p => p.state === "failed").length}
            </span>
            {prog.every(p => p.state === "done" || p.state === "failed") && (
              <button className="underline" onClick={() => setProg([])}>Clear</button>
            )}
          </div>
          {prog.map((r, i) => (
            <div key={i} className="text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="truncate flex-1">{r.name}</span>
                <span className={
                  r.state === "done" ? "text-emerald-400"
                  : r.state === "failed" ? "text-red-400"
                  : r.state === "uploading" ? "text-[#FF86BE]"
                  : "text-[#71717A]"}>
                  {r.state === "failed" ? "failed" : `${r.pct}%`}
                </span>
              </div>
              <div className="h-1 bg-[#262626] rounded overflow-hidden">
                <div className={`h-full ${
                  r.state === "done" ? "bg-emerald-500"
                  : r.state === "failed" ? "bg-red-500"
                  : "bg-[#FF86BE]"}`}
                  style={{ width: `${r.pct}%` }} />
              </div>
              {r.error && <div className="text-[10px] text-red-400">{r.error}</div>}
            </div>
          ))}
        </div>
      )}
      <div className="max-h-48 overflow-y-auto space-y-1">
        {lib.map((m) => {
          const k = picked.indexOf(m.id);
          return (
            <label key={m.id} className="flex items-center gap-2 text-xs text-[#D4D4D8]">
              <input type="checkbox" checked={k >= 0}
                onChange={() => setPicked((p) => (k >= 0 ? p.filter((x) => x !== m.id) : [...p, m.id]))} />
              <span className="w-6 text-[#FF86BE]">{k >= 0 ? `#${k + 1}` : ""}</span>
              <span className="truncate">{m.file_name}</span>
              <span className="text-[#71717A] ml-auto">{Math.round(m.duration_seconds ?? 0)}s</span>
            </label>
          );
        })}
        {!lib.length && <p className="text-xs text-[#71717A]">No videos yet - add some above.</p>}
      </div>
      <button disabled={!picked.length || busy} onClick={use} className="bg-white text-black px-3 py-1 text-sm disabled:opacity-40">
        {busy ? "Working…" : picked.length > 1 ? `Use these ${picked.length} videos together` : picked.length === 1 ? "Use this video" : "Tick videos to use"}
      </button>
      {msg && <p className="text-xs text-[#A1A1AA]">{msg}</p>}
    </div>
  );
}
