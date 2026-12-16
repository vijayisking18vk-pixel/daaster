"use client";

import { useEffect, useState } from "react";
import {
  clientLogoUrl, deleteClient, listClients, saveClient, uploadClientLogo, uploadFont,
  type Client, type ClientIn,
} from "@/lib/api";

const EMPTY: ClientIn = {
  name: "", kind: "political", lines: ["", "", ""],
  colors: { primary: "#C8102E", secondary: "#FFC400", text: "#FFFFFF", highlight: "#FACC15" },
  font: "", tamil_font: "", guidelines: "",
};
const COLOUR_LABELS: Record<string, string> = {
  primary: "Main colour (bands, title bars)", secondary: "Second colour", text: "Text colour", highlight: "Key-word colour",
};
const field = "w-full bg-[#0D0D0D] border border-[#3F3F46] px-3 py-2 text-sm text-white focus:outline-none focus:border-[#FF86BE]";

export default function ClientsPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [kinds, setKinds] = useState<Record<string, string>>({});
  const [fonts, setFonts] = useState<string[]>([]);
  const [editId, setEditId] = useState<number | null>(null);
  const [form, setForm] = useState<ClientIn>(EMPTY);
  const [msg, setMsg] = useState<string | null>(null);
  const [logo, setLogo] = useState<File | null>(null);

  const load = async () => {
    const r = await listClients();
    setClients(r.clients);
    setKinds(r.kinds);
    setFonts(r.fonts);
  };
  useEffect(() => {
    void load().catch((e) => setMsg(String(e)));
  }, []);

  const edit = (c: Client | null) => {
    setEditId(c?.id ?? null);
    setForm(c ? { name: c.name, kind: c.kind, lines: [...c.lines, "", "", ""].slice(0, Math.max(3, c.lines.length + 1)),
      colors: { ...EMPTY.colors, ...c.colors }, font: c.font, tamil_font: c.tamil_font, guidelines: c.guidelines } : EMPTY);
    setLogo(null);
    setMsg(null);
  };

  const save = async () => {
    try {
      const c = await saveClient({ ...form, lines: form.lines.filter((l) => l.trim()) }, editId ?? undefined);
      if (logo) {
        const fd = new FormData();
        fd.append("file", logo);
        await uploadClientLogo(c.id, fd);
      }
      await load();
      setEditId(c.id);
      setLogo(null);
      setMsg(`Saved ${c.name}. Pick it under "Client" in Quick Create or the Cinematic Editor.`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Save failed");
    }
  };

  const addFont = async (f: File | undefined, which: "font" | "tamil_font") => {
    if (!f) return;
    try {
      const fd = new FormData();
      fd.append("file", f);
      const r = await uploadFont(fd);
      setFonts(r.fonts);
      setForm((p) => ({ ...p, [which]: r.font }));
      setMsg(`Font added: ${r.font}`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Font upload failed");
    }
  };

  const fontField = (which: "font" | "tamil_font", label: string) => (
    <label className="block text-xs text-[#A1A1AA] space-y-1">
      {label}
      <div className="flex gap-2">
        <select value={form[which]} onChange={(e) => setForm({ ...form, [which]: e.target.value })} className={field}>
          <option value="">{which === "font" ? "House font" : "TAU-Neythal (house Tamil font)"}</option>
          {fonts.map((f) => <option key={f}>{f}</option>)}
        </select>
        <label className="text-xs underline cursor-pointer whitespace-nowrap self-center text-[#FF86BE]">
          Upload .ttf/.otf
          <input type="file" accept=".ttf,.otf" className="hidden" onChange={(e) => void addFont(e.target.files?.[0], which)} />
        </label>
      </div>
    </label>
  );

  return (
    <div className="max-w-5xl space-y-6">
      <header>
        <h1 className="text-xl text-white">Clients</h1>
        <p className="text-sm text-[#A1A1AA]">Each client&apos;s name lines, fonts, colours, logo and guidelines. Pick a client in either editor and every edit matches their brand.</p>
      </header>

      <div className="flex flex-wrap gap-2">
        {clients.map((c) => (
          <button key={c.id} onClick={() => edit(c)}
            className={`flex items-center gap-2 border px-3 py-2 text-sm ${editId === c.id ? "border-[#FF86BE] text-white" : "border-[#27272A] text-[#D4D4D8]"}`}>
            {c.has_logo && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={clientLogoUrl(c.id)} alt="" className="h-6 w-6 object-contain" />
            )}
            {c.name}
          </button>
        ))}
        <button onClick={() => edit(null)} className="border border-dashed border-[#3F3F46] px-3 py-2 text-sm text-[#A1A1AA]">+ New client</button>
      </div>

      <div className="border border-[#27272A] p-4 space-y-4">
        <div className="grid md:grid-cols-2 gap-4">
          <label className="block text-xs text-[#A1A1AA] space-y-1">
            Client name
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={field} placeholder="e.g. MTC.N. Thaniga" />
          </label>
          <label className="block text-xs text-[#A1A1AA] space-y-1">
            Type of content
            <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} className={field}>
              {Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
        </div>
        {form.kind === "political" && (
          <p className="text-xs text-[#FF86BE]">Political: edits follow your political mass-reel guide and the style learned from your reels first (blessing opener, entry, proof, hero hold, poster close).</p>
        )}

        <div className="space-y-2">
          <p className="text-xs text-[#A1A1AA]">Name / title lines - shown exactly as written on the closing card (first line biggest)</p>
          {form.lines.map((l, i) => (
            <input key={i} value={l} className={field}
              placeholder={["Name, e.g. MTC.N.தணிகா", "Post, e.g. மாவட்ட கழக செயலாளர்", "Area / slogan"][i] ?? "Another line"}
              onChange={(e) => setForm({ ...form, lines: form.lines.map((x, k) => (k === i ? e.target.value : x)) })} />
          ))}
          <button className="text-xs underline text-[#A1A1AA]" onClick={() => setForm({ ...form, lines: [...form.lines, ""] })}>+ Add a line</button>
        </div>

        <div className="grid md:grid-cols-4 gap-3">
          {Object.keys(COLOUR_LABELS).map((k) => (
            <label key={k} className="text-xs text-[#A1A1AA] space-y-1 block">
              {COLOUR_LABELS[k]}
              <div className="flex items-center gap-2">
                <input type="color" value={(form.colors as Record<string, string>)[k] || "#000000"}
                  onChange={(e) => setForm({ ...form, colors: { ...form.colors, [k]: e.target.value } })} className="h-8 w-10 bg-transparent" />
                <span className="font-mono">{(form.colors as Record<string, string>)[k]}</span>
              </div>
            </label>
          ))}
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          {fontField("font", "Brand font (English)")}
          {fontField("tamil_font", "Brand font (Tamil)")}
        </div>

        <label className="block text-xs text-[#A1A1AA] space-y-1">
          Logo or poster (used on the closing card)
          <div className="flex items-center gap-3">
            {editId && clients.find((c) => c.id === editId)?.has_logo && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`${clientLogoUrl(editId)}?v=${Date.now()}`} alt="" className="h-14 object-contain bg-[#111]" />
            )}
            <input type="file" accept="image/*" onChange={(e) => setLogo(e.target.files?.[0] ?? null)} className="text-xs" />
          </div>
        </label>

        <label className="block text-xs text-[#A1A1AA] space-y-1">
          Brand guidelines (Gemini follows these on every edit for this client)
          <textarea value={form.guidelines} rows={6} onChange={(e) => setForm({ ...form, guidelines: e.target.value })} className={field}
            placeholder={"e.g. Always open with the party leader. Never show rival party colours. Use only red and yellow. Name always spelled MTC.N.தணிகா."} />
        </label>

        <div className="flex flex-wrap items-center gap-3">
          <button disabled={!form.name.trim()} onClick={save} className="bg-white text-black px-4 py-2 text-sm disabled:opacity-40">
            {editId ? "Save changes" : "Add client"}
          </button>
          {editId && (
            <button className="text-xs underline text-red-300" onClick={async () => {
              if (!confirm("Delete this client? Their logo is removed too. Edits already made stay.")) return;
              await deleteClient(editId);
              edit(null);
              await load();
            }}>Delete client</button>
          )}
          {msg && <span className="text-xs text-[#A1A1AA]">{msg}</span>}
        </div>
      </div>
    </div>
  );
}
