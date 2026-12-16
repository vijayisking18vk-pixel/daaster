"use client";

import { useEffect, useState } from "react";
import { Bot, Play, Search } from "lucide-react";
import { getApifyRuns, inspectApifySchema, runApifyActor } from "@/lib/api";

export default function ApifyPage() {
  const [actorId, setActorId] = useState("");
  const [platformHint, setPlatformHint] = useState("other");
  const [inputJson, setInputJson] = useState("{\n  \n}");
  const [schemaInfo, setSchemaInfo] = useState<{
    title?: string;
    description?: string;
  } | null>(null);
  const [runs, setRuns] = useState<
    { id: number; actor_id: string; status: string; items_count: number; created_at: string }[]
  >([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getApifyRuns()
      .then((r) => setRuns(r.runs))
      .catch(() => {});
  }, []);

  async function handleInspect() {
    if (!actorId.trim()) return;
    setError(null);
    setMsg(null);
    try {
      const info = await inspectApifySchema(actorId.trim());
      setSchemaInfo(info);
      setMsg(`Actor '${info.title || info.actor_id}' verified.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inspect actor");
    }
  }

  async function handleRun(e: React.FormEvent) {
    e.preventDefault();
    if (!actorId.trim()) return;
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      const parsed = JSON.parse(inputJson || "{}");
      const res = await runApifyActor({
        actor_id: actorId.trim(),
        input_payload: parsed,
        platform_hint: platformHint,
      });
      setMsg(
        `Apify run (${res.status}): ${res.items_count} items returned, ${res.imported_relevant} relevant imported, ${res.rejected_irrelevant} irrelevant rejected.`
      );
      const r = await getApifyRuns();
      setRuns(r.runs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Apify run failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Apify Discovery
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          Configure an Apify Actor ID, inspect its schema, and pass public
          metadata results through DAASTER&apos;s Joseph Vijay relevance and
          duplicate filters.
        </p>
      </div>

      {error && (
        <div className="p-3 border border-red-500/50 bg-red-950/30 text-sm text-red-200">
          {error}
        </div>
      )}
      {msg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300">
          {msg}
        </div>
      )}

      <form
        onSubmit={handleRun}
        className="p-5 bg-[#161616] border border-[#262626] space-y-4"
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <label className="block space-y-1 sm:col-span-2">
            <span className="text-xs text-[#A1A1AA]">Apify Actor ID</span>
            <div className="flex gap-2">
              <input
                type="text"
                required
                value={actorId}
                onChange={(e) => setActorId(e.target.value)}
                placeholder="username/actor-name"
                className="flex-1 px-3 py-1.5 text-sm font-mono bg-[#111111] border border-[#262626] text-white"
              />
              <button
                type="button"
                onClick={() => void handleInspect()}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#262626] bg-[#111111] text-white cursor-pointer"
              >
                <Search className="w-3.5 h-3.5" />
                <span>Inspect</span>
              </button>
            </div>
          </label>

          <label className="block space-y-1">
            <span className="text-xs text-[#A1A1AA]">Platform Hint</span>
            <select
              value={platformHint}
              onChange={(e) => setPlatformHint(e.target.value)}
              className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            >
              <option value="other">Other</option>
              <option value="facebook">Facebook</option>
              <option value="youtube">YouTube</option>
            </select>
          </label>
        </div>

        {schemaInfo && (
          <div className="p-3 bg-[#111111] border border-[#262626] text-xs text-[#A1A1AA]">
            <strong className="text-white">{schemaInfo.title}</strong>:{" "}
            {schemaInfo.description?.slice(0, 260) || "No description"}
          </div>
        )}

        <label className="block space-y-1">
          <span className="text-xs text-[#A1A1AA]">Actor Input JSON</span>
          <textarea
            rows={5}
            value={inputJson}
            onChange={(e) => setInputJson(e.target.value)}
            className="w-full p-3 text-xs font-mono bg-[#111111] border border-[#262626] text-white"
          />
        </label>

        <button
          type="submit"
          disabled={busy || !actorId.trim()}
          className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-50 cursor-pointer"
        >
          <Play className="w-3.5 h-3.5" />
          <span>{busy ? "Running Actor..." : "Run Apify Discovery"}</span>
        </button>
      </form>

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A] flex items-center gap-2">
          <Bot className="w-4 h-4 text-[#FF86BE]" />
          <span>Recent Apify Runs</span>
        </h2>
        <div className="space-y-2 text-xs font-mono">
          {runs.map((r) => (
            <div
              key={r.id}
              className="p-2.5 bg-[#111111] border border-[#262626] flex justify-between"
            >
              <span className="text-white">{r.actor_id}</span>
              <span className="text-[#A1A1AA]">
                {r.status} · {r.items_count} items · {r.created_at}
              </span>
            </div>
          ))}
          {runs.length === 0 && (
            <div className="text-[#71717A]">No Apify runs recorded yet.</div>
          )}
        </div>
      </section>
    </div>
  );
}
