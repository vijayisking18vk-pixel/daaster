"use client";

import { useEffect, useState } from "react";
import { RotateCcw, MessageSquareHeart } from "lucide-react";
import { getFeedbackPreferences, resetEditorialPreferences } from "@/lib/api";

export default function FeedbackPage() {
  const [data, setData] = useState<Awaited<
    ReturnType<typeof getFeedbackPreferences>
  > | null>(null);

  function load() {
    getFeedbackPreferences()
      .then(setData)
      .catch(() => {});
  }

  useEffect(() => {
    load();
  }, []);

  async function handleReset() {
    await resetEditorialPreferences();
    load();
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="border-b border-[#262626] pb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-white">
            Feedback &amp; Learned Preferences
          </h1>
          <p className="text-sm text-[#A1A1AA] mt-1">
            DAASTER learns preferred clip duration, editing preset, subtitle
            style, transition density, and crop mode from your feedback.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleReset()}
          className="flex items-center gap-1.5 px-3 py-2 text-xs border border-[#262626] bg-[#161616] hover:border-[#FF86BE] text-white cursor-pointer"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>Reset Editorial Preferences</span>
        </button>
      </div>

      {data && (
        <section className="grid grid-cols-2 sm:grid-cols-3 gap-3">
          <PrefCard label="Preferred Duration" value={`${data.preferences.preferred_duration}s`} />
          <PrefCard label="Preferred Preset" value={data.preferences.preferred_preset} />
          <PrefCard label="Preferred Subtitle Style" value={data.preferences.preferred_subtitle_style} />
          <PrefCard label="Preferred Font" value={data.preferences.preferred_font} />
          <PrefCard label="Preferred Color" value={data.preferences.preferred_subtitle_color} />
          <PrefCard label="Preferred Crop Mode" value={data.preferences.preferred_crop_mode} />
        </section>
      )}

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A] flex items-center gap-2">
          <MessageSquareHeart className="w-4 h-4 text-[#FF86BE]" />
          <span>Feedback History</span>
        </h2>
        <div className="space-y-2 text-xs">
          {data?.feedback.map((f) => (
            <div
              key={f.id}
              className="p-3 bg-[#111111] border border-[#262626] flex justify-between gap-4"
            >
              <div>
                <span className="font-medium text-white">
                  {f.clip_title || "Clip"}
                </span>{" "}
                — <span className="text-[#FF86BE]">{f.rating_label}</span>
                {f.reason_category && (
                  <span className="text-[#A1A1AA]"> ({f.reason_category})</span>
                )}
              </div>
              <span className="font-mono text-[#71717A]">{f.created_at}</span>
            </div>
          ))}
          {(!data || data.feedback.length === 0) && (
            <div className="text-[#71717A]">
              No clip feedback submitted yet. Rate clips in Generated Clips.
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

function PrefCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="p-4 bg-[#161616] border border-[#262626]">
      <div className="text-xs text-[#A1A1AA]">{label}</div>
      <div className="text-sm font-mono font-medium text-white mt-1">
        {value}
      </div>
    </div>
  );
}
