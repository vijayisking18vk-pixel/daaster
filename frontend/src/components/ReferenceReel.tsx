"use client";

import { useEffect, useState } from "react";
import { getBgJob, getTaskProgress, listReferenceReels, uploadReferenceReel, type ReferenceReelInfo } from "@/lib/api";

/** Upload a reel whose editing you like. Gemini watches it (using the reel-editor skill), writes
 *  step-by-step instructions, and the edit follows them. The reel's own footage is never used. */
export default function ReferenceReel({ value, onChange }: { value: string | null; onChange: (id: string | null) => void }) {
  const [reels, setReels] = useState<ReferenceReelInfo[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  const load = async () => setReels((await listReferenceReels()).reels);
  useEffect(() => {
    void load().catch(() => undefined);
  }, []);

  const upload = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true);
    setMsg("Uploading the reference reel…");
    try {
      const fd = new FormData();
      fd.append("file", f);
      const { task_id } = await uploadReferenceReel(fd);
      for (;;) {
        await new Promise((r) => setTimeout(r, 3000));
        const [p, j] = await Promise.all([getTaskProgress(task_id).catch(() => null), getBgJob(task_id)]);
        if (p) setMsg(`${p.step} · ${p.percent}%`);
        if (j.status === "failed") throw new Error(j.error ?? "Analysis failed");
        if (j.status === "done") break;
      }
      await load();
      const fresh = (await listReferenceReels()).reels[0];
      if (fresh?.id) onChange(fresh.id);
      setOpen(true);
      setMsg("Analysed. Your next edit will follow it.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setBusy(false);
    }
  };

  const cur = reels.find((r) => r.id === value);
  const ins = cur ? (Array.isArray(cur.instructions) ? cur.instructions.join("\n") : String(cur.instructions ?? "")) : "";

  return (
    <div className="border border-[#27272A] p-3 space-y-2 text-sm">
      <p className="text-[#D4D4D8]">
        Reference reel <span className="text-xs text-[#71717A]">· a reel whose editing you like: Gemini watches it and edits your video the same way (its footage is not used)</span>
      </p>
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <label className={`underline cursor-pointer ${busy ? "opacity-40 pointer-events-none" : ""}`}>
          Upload a reference reel
          <input type="file" accept="video/*" className="hidden" onChange={(e) => void upload(e.target.files?.[0])} />
        </label>
        {reels.length > 0 && (
          <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}
            className="bg-[#0D0D0D] border border-[#3F3F46] text-white px-1 py-0.5 max-w-[260px]">
            <option value="">No reference</option>
            {reels.map((r) => (
              <option key={r.id} value={r.id}>{r.name ?? r.id}</option>
            ))}
          </select>
        )}
        {cur && <button className="underline text-[#A1A1AA]" onClick={() => setOpen((v) => !v)}>{open ? "Hide" : "Show"} what Gemini learned</button>}
      </div>
      {msg && <p className="text-xs text-[#A1A1AA]">{msg}</p>}
      {cur && open && (
        <div className="text-xs text-[#A1A1AA] space-y-1">
          <p className="text-white">{cur.summary}</p>
          {cur.measured && (
            <p>Measured: {cur.measured.shots} shots in {cur.measured.length_s}s · median shot {cur.measured.median_shot_s}s · pace {cur.pace}</p>
          )}
          <pre className="whitespace-pre-wrap font-sans">{ins}</pre>
        </div>
      )}
    </div>
  );
}
