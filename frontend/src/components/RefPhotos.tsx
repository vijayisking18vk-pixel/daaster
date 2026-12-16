"use client";

import { useState } from "react";
import { ImagePlus, Loader2, X } from "lucide-react";
import { refUrl, uploadReference } from "@/lib/api";

/** Reference photos attached to the Gemini instructions (a face, a place, a look to match). */
export function RefPhotos({ ids, onChange }: { ids: string[]; onChange: (ids: string[]) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function add(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    setErr(null);
    const next = [...ids];
    try {
      for (const f of Array.from(files).slice(0, 6 - ids.length)) {
        next.push((await uploadReference(f)).ref_id);
      }
      onChange(next);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Upload failed");
      onChange(next);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {ids.map((id) => (
        <div key={id} className="relative w-14 h-14 border border-[#3F3F46] bg-black">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={refUrl(id)} alt="Reference" className="w-full h-full object-cover" />
          <button
            type="button"
            aria-label="Remove photo"
            onClick={() => onChange(ids.filter((x) => x !== id))}
            className="absolute -top-1.5 -right-1.5 bg-black border border-[#3F3F46] rounded-full p-0.5 text-white"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      ))}
      {ids.length < 6 && (
        <label className="h-14 px-3 border border-dashed border-[#3F3F46] text-xs text-[#A1A1AA] hover:border-[#FF86BE] hover:text-white flex items-center gap-1.5 cursor-pointer">
          {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <ImagePlus className="w-4 h-4" />}
          Add photos
          <input type="file" accept="image/*" multiple className="hidden" onChange={(e) => void add(e.target.files)} />
        </label>
      )}
      <span className="text-xs text-[#71717A]">Optional: faces, places or moments Gemini should look for.</span>
      {err && <span className="text-xs text-red-300">{err}</span>}
    </div>
  );
}
