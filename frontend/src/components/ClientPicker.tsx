"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { clientLogoUrl, listClients, type Client } from "@/lib/api";

/** Pick whose video this is: their name lines, fonts, colours, logo and guidelines go into the edit. */
export default function ClientPicker({ value, onChange }: { value: number | null; onChange: (id: number | null) => void }) {
  const [clients, setClients] = useState<Client[]>([]);
  useEffect(() => {
    listClients().then((r) => setClients(r.clients)).catch(() => undefined);
  }, []);
  const cur = clients.find((c) => c.id === value);
  return (
    <div className="border border-[#27272A] p-3 text-sm space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[#D4D4D8]">Client</span>
        <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
          className="bg-[#0D0D0D] border border-[#3F3F46] text-white text-xs px-2 py-1 min-w-[200px]">
          <option value="">No client (house style)</option>
          {clients.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
        <Link href="/clients" className="text-xs underline text-[#FF86BE]">Add / edit clients</Link>
      </div>
      {cur && (
        <div className="flex items-center gap-3 text-xs text-[#A1A1AA]">
          {cur.has_logo && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={clientLogoUrl(cur.id)} alt="" className="h-10 w-10 object-contain bg-[#111]" />
          )}
          <div className="space-y-0.5">
            <p className="text-white">{cur.lines.join(" · ") || "No name lines yet"}</p>
            <p className="flex items-center gap-1">
              {Object.entries(cur.colors).filter(([, v]) => v).map(([k, v]) => (
                <span key={k} title={k} className="inline-block w-3 h-3 border border-[#3F3F46]" style={{ background: v }} />
              ))}
              <span className="ml-1">{cur.font || "house font"}{cur.tamil_font ? ` · ${cur.tamil_font}` : ""}</span>
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
