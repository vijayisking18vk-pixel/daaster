"use client";

import { useState } from "react";
import { readTranscript, saveTranscript, type TranscriptSeg } from "@/lib/api";

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Spec §3.1: see the captions, with the words to check marked, and correct them before editing. */
export default function CaptionReview({ mediaId }: { mediaId: number }) {
  const [segs, setSegs] = useState<TranscriptSeg[] | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [onlyFlagged, setOnlyFlagged] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await readTranscript(mediaId);
      setSegs(r.segments);
      setEdits({});
      setMsg(r.words_flagged ? `${r.words_flagged} words in ${r.needs_review} lines need a check.` : "No words flagged.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!segs) return;
    setBusy(true);
    try {
      const shown = segs.map((s, i) => ({ s, i })).filter(({ s }) => !onlyFlagged || s.needs_review);
      const changed = Object.entries(edits).map(([i, text]) => ({ i: Number(i), text }));
      const approve = shown.map(({ i }) => i).filter((i) => !(i in edits));
      const r = await saveTranscript(mediaId, changed, approve);
      setMsg(`Saved. ${r.needs_review} lines still need a check. Your next edit uses these captions.`);
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!segs) {
    return (
      <div className="mt-3">
        <button onClick={load} disabled={busy} className="text-sm underline text-[#D4D4D8]">
          {busy ? "Loading captions…" : "Check the captions"}
        </button>
        {msg && <p className="text-xs text-[#A1A1AA] mt-1">{msg}</p>}
      </div>
    );
  }
  const rows = segs.map((s, i) => ({ s, i })).filter(({ s }) => !onlyFlagged || s.needs_review);
  return (
    <div className="mt-3 border border-[#27272A] p-3 space-y-2 text-sm">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[#D4D4D8]">Captions <span className="text-xs text-[#71717A]">· <span className="text-amber-400">amber</span> = recogniser unsure, <span className="text-sky-400">blue</span> = changed by Gemini</span></p>
        <label className="text-xs text-[#A1A1AA] flex items-center gap-1">
          <input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)} /> only lines to check
        </label>
      </div>
      {msg && <p className="text-xs text-[#A1A1AA]">{msg}</p>}
      <div className="max-h-[50vh] overflow-y-auto space-y-2 pr-1">
        {rows.map(({ s, i }) => (
          <div key={i} className="border-b border-[#27272A] pb-2">
            <p className="text-xs text-[#71717A]">
              {fmt(s.start)}–{fmt(s.end)} {s.speaker ? `· ${s.speaker}` : ""} {s.reviewed ? "· ✓ checked" : ""}
            </p>
            <p className="leading-relaxed">
              {(s.words ?? []).map((w, k) => (
                <span key={k} title={w.review ? `${w.review}${w.conf != null ? ` (${Math.round(w.conf * 100)}%)` : ""}` : undefined}
                  className={w.review === "unsure" ? "text-amber-400 underline" : w.review ? "text-sky-400 underline" : ""}>
                  {w.word}{" "}
                </span>
              ))}
            </p>
            {s.asr_text && s.asr_text !== s.text && <p className="text-xs text-[#71717A]">Heard first as: {s.asr_text}</p>}
            <input
              value={edits[i] ?? s.text}
              onChange={(e) => setEdits({ ...edits, [i]: e.target.value })}
              className="w-full mt-1 bg-[#18181B] border border-[#3F3F46] px-2 py-1 text-sm"
            />
          </div>
        ))}
        {!rows.length && <p className="text-xs text-[#A1A1AA]">Nothing to check.</p>}
      </div>
      <div className="flex gap-2">
        <button onClick={save} disabled={busy} className="bg-white text-black px-3 py-1 text-sm">
          {busy ? "Saving…" : onlyFlagged ? "Save - the lines shown are correct" : "Save my corrections"}
        </button>
        <button onClick={() => setSegs(null)} className="text-sm text-[#A1A1AA]">Close</button>
      </div>
    </div>
  );
}
