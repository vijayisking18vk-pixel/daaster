"use client";

import { useEffect, useState } from "react";
import { Type, Upload, CheckCircle2 } from "lucide-react";
import {
  getTypographyFonts,
  getTypographyPresets,
  uploadTypographyFont,
} from "@/lib/api";

export default function TypographyPage() {
  const [fonts, setFonts] = useState<
    { name: string; category: string; available: boolean }[]
  >([]);
  const [presets, setPresets] = useState<
    Record<string, { font: string; size: number; primary: string; highlight: string; box: boolean }>
  >({});
  const [fontFile, setFontFile] = useState<File | null>(null);
  const [fontName, setFontName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  async function load() {
    const [fRes, pRes] = await Promise.all([
      getTypographyFonts(),
      getTypographyPresets(),
    ]);
    setFonts(fRes.fonts);
    setPresets(pRes.presets);
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!fontFile || !fontName.trim()) return;
    const fd = new FormData();
    fd.append("file", fontFile);
    fd.append("font_name", fontName.trim());
    await uploadTypographyFont(fd);
    setMsg(`Uploaded font '${fontName.trim()}'.`);
    setFontName("");
    setFontFile(null);
    await load();
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Typography Studio
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          12 editable subtitle presets, font availability checker, and custom
          TTF/OTF font uploader.
        </p>
      </div>

      {msg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300">
          {msg}
        </div>
      )}

      <section className="space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          12 Subtitle Presets
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {Object.entries(presets).map(([name, p]) => (
            <div
              key={name}
              className="p-4 bg-[#161616] border border-[#262626] space-y-2"
            >
              <div className="text-xs font-mono text-[#A1A1AA]">{name}</div>
              <div
                className="p-2 bg-[#111111] text-center font-bold text-sm"
                style={{ color: p.primary }}
              >
                Sample <span style={{ color: p.highlight }}>Highlight</span>
              </div>
              <div className="text-[11px] font-mono text-[#71717A]">
                {p.font} · {p.size}px {p.box ? "· Box" : ""}
              </div>
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A] flex items-center gap-2">
            <Type className="w-4 h-4 text-[#FF86BE]" />
            <span>Font Availability Check</span>
          </h2>
          <div className="max-h-72 overflow-y-auto space-y-1.5 text-xs">
            {fonts.map((f) => (
              <div
                key={f.name}
                className="p-2 bg-[#111111] border border-[#262626] flex justify-between"
              >
                <span className="text-white">
                  {f.name}{" "}
                  <span className="text-[#71717A]">({f.category})</span>
                </span>
                <span
                  className={`font-mono flex items-center gap-1 ${
                    f.available ? "text-emerald-400" : "text-[#71717A]"
                  }`}
                >
                  {f.available && <CheckCircle2 className="w-3 h-3" />}
                  <span>{f.available ? "Available" : "Not installed"}</span>
                </span>
              </div>
            ))}
          </div>
        </section>

        <form
          onSubmit={handleUpload}
          className="p-5 bg-[#161616] border border-[#262626] space-y-3"
        >
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
            Upload Licensed Font (.ttf / .otf)
          </h2>
          <input
            type="text"
            value={fontName}
            onChange={(e) => setFontName(e.target.value)}
            placeholder="Font family name"
            className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
          />
          <input
            type="file"
            accept=".ttf,.otf"
            onChange={(e) => setFontFile(e.target.files?.[0] ?? null)}
            className="block w-full text-xs text-[#A1A1AA] file:mr-3 file:py-1.5 file:px-3 file:border file:border-[#262626] file:bg-[#111111] file:text-white"
          />
          <button
            type="submit"
            disabled={!fontFile || !fontName.trim()}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] text-[#111111] disabled:opacity-50 cursor-pointer"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Upload Font</span>
          </button>
        </form>
      </div>
    </div>
  );
}
