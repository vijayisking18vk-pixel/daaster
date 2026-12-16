"use client";

import { useState } from "react";
import { sendFeedback, type QuickJob } from "@/lib/api";

const TAGS: [string, string][] = [
  ["too_long", "Too long"], ["too_short", "Too short"], ["too_many_cuts", "Too many cuts"], ["too_few_cuts", "Too few cuts"],
  ["too_much_zoom", "Too much zoom"], ["no_music", "No music"], ["music_too_loud", "Music too loud"],
  ["too_many_effects", "Too many effects"], ["captions_wrong", "Captions wrong"], ["captions_small", "Captions too small"],
  ["wrong_part", "Wrong part chosen"], ["bad_framing", "Bad framing"], ["great_opening", "Great opening"], ["great_ending", "Great ending"],
];

/** Spec §15: tell DAASTER what you thought, so later edits follow your taste. */
export default function EditFeedback({ job }: { job: QuickJob }) {
  const [verdict, setVerdict] = useState<"keep" | "reject" | null>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const send = async (v: "keep" | "reject") => {
    setVerdict(v);
    try {
      const r = await sendFeedback({
        file: job.file ?? "", verdict: v, tags, note,
        settings: { duration: job.duration, cuts: job.cuts, style: job.plan?.style, variant: job.variant,
          grade: job.plan?.grade, music: !!job.ai_music, sfx: !!job.sfx, subtitles: job.subtitles },
      });
      setMsg(`Saved. DAASTER now remembers ${r.profile.count} verdicts and gives them to Gemini with every edit.`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="border border-[#27272A] p-3 space-y-2 text-sm">
      <p className="text-[#D4D4D8]">How was this edit? <span className="text-xs text-[#71717A]">Your answer shapes future edits.</span></p>
      <div className="flex flex-wrap gap-1">
        {TAGS.map(([k, label]) => (
          <button key={k} onClick={() => setTags(tags.includes(k) ? tags.filter((t) => t !== k) : [...tags, k])}
            className={`text-xs px-2 py-1 border ${tags.includes(k) ? "border-white text-white" : "border-[#3F3F46] text-[#A1A1AA]"}`}>
            {label}
          </button>
        ))}
      </div>
      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500}
        placeholder="Anything else? e.g. open with the Kolathur Kural line"
        className="w-full bg-[#18181B] border border-[#3F3F46] px-2 py-1 text-sm" />
      <div className="flex gap-2">
        <button onClick={() => send("keep")} className={`px-3 py-1 text-sm ${verdict === "keep" ? "bg-emerald-500 text-black" : "bg-white text-black"}`}>👍 Keep this</button>
        <button onClick={() => send("reject")} className={`px-3 py-1 text-sm border ${verdict === "reject" ? "border-red-400 text-red-300" : "border-[#3F3F46] text-[#D4D4D8]"}`}>👎 Not right</button>
      </div>
      {msg && <p className="text-xs text-[#A1A1AA]">{msg}</p>}
    </div>
  );
}
