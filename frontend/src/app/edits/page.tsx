"use client";

import { useEffect, useState } from "react";
import { Download, Loader2, Trash2 } from "lucide-react";
import { deleteEdit, listEdits, quickFileUrl, type EditItem } from "@/lib/api";

const RATIO: Record<string, string> = { vertical: "9:16", landscape: "16:9", square: "1:1" };

export default function EditsPage() {
  const [edits, setEdits] = useState<EditItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setEdits((await listEdits()).edits);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load edits");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function remove(name: string) {
    if (!window.confirm(`Delete ${name} permanently? This can't be undone.`)) return;
    await deleteEdit(name);
    setEdits((e) => (e ?? []).filter((x) => x.file !== name));
  }

  return (
    <div className="p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-white">My Edits</h1>
        <p className="text-sm text-[#A1A1AA]">Every edit from Quick Create and the Cinematic Editor, newest first.</p>
      </div>
      {error && <p className="text-sm text-red-400">{error}</p>}
      {!edits && !error && <Loader2 className="w-5 h-5 animate-spin text-[#FF86BE]" />}
      {edits && edits.length === 0 && <p className="text-sm text-[#A1A1AA]">No edits yet. Make one in Quick Create.</p>}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
        {edits?.map((e) => (
          <div key={e.file} className="border border-[#262626] bg-[#111111] p-3 space-y-2">
            <video
              src={quickFileUrl(e.file)}
              controls
              preload="metadata"
              className={`w-full bg-black ${e.format === "landscape" ? "aspect-video" : e.format === "square" ? "aspect-square" : "aspect-[9/16] max-h-[520px]"} object-contain`}
            />
            <div className="text-xs text-[#A1A1AA] space-y-1">
              <p className="text-white">
                {e.style ?? "edit"} · {RATIO[e.format ?? ""] ?? e.format ?? "?"} · {e.duration ? `${e.duration}s` : ""} · {e.size_mb} MB
              </p>
              <p>{new Date(e.created * 1000).toLocaleString()}</p>
              <p>
                {e.subtitles ? "Subtitles" : "No subtitles"}
                {e.ai_music ? " · ElevenLabs music" : ""}
                {e.grade ? ` · ${e.grade} grade` : ""}
              </p>
              {e.titles.length > 0 && <p>Titles: {e.titles.join(" · ")}</p>}
              {e.understood && <p className="text-[#FF86BE]">{e.understood}</p>}
            </div>
            <div className="flex gap-2">
              <a
                href={quickFileUrl(e.file, true)}
                className="flex items-center gap-1 px-3 py-1.5 text-xs bg-[#FF86BE] text-black font-medium"
              >
                <Download className="w-3.5 h-3.5" /> Download
              </a>
              <button
                type="button"
                onClick={() => void remove(e.file)}
                className="flex items-center gap-1 px-3 py-1.5 text-xs border border-[#3F3F46] text-[#A1A1AA] hover:text-red-400"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
