"use client";

import { useState } from "react";
import { forgetPreferences, readPreferences } from "@/lib/api";

/** What DAASTER has learned from your feedback - shown exactly as Gemini receives it. */
export default function PreferencesPanel() {
  const [lines, setLines] = useState<string[] | null>(null);
  const [count, setCount] = useState(0);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const p = await readPreferences();
    setLines(p.lines);
    setCount(p.count);
  };
  const forget = async () => {
    if (!confirm(`Forget all ${count} verdicts and notes? Future edits go back to the house style. This can't be undone.`)) return;
    setBusy(true);
    await forgetPreferences();
    await load();
    setBusy(false);
  };

  if (lines === null) {
    return <button onClick={load} className="text-sm underline text-[#D4D4D8]">What DAASTER has learned about your taste</button>;
  }
  return (
    <div className="border border-[#27272A] p-3 text-sm space-y-1">
      <p className="text-[#D4D4D8]">Learned from {count} verdicts <span className="text-xs text-[#71717A]">· Gemini reads this with every edit (it isn&apos;t retrained); what you type for an edit still wins</span></p>
      {lines.length ? lines.map((l, i) => <p key={i} className="text-xs text-[#A1A1AA]">• {l}</p>)
        : <p className="text-xs text-[#A1A1AA]">Nothing yet - press Keep or Not right under a finished edit.</p>}
      <div className="flex gap-3 pt-1">
        <button onClick={() => setLines(null)} className="text-xs text-[#A1A1AA]">Close</button>
        {count > 0 && <button onClick={forget} disabled={busy} className="text-xs text-red-300">Forget everything</button>}
      </div>
    </div>
  );
}
