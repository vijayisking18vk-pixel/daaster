"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getStudioStatus } from "@/lib/api";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Search,
  FolderOpen,
  Music,
  Film,
  Clock,
  Settings,
  FileSpreadsheet,
  Bot,
  Type,
  MessageSquareHeart,
  Wand2,
  Scissors,
  ChevronDown,
  Users,
  Sparkles,
} from "lucide-react";

const MAIN_ITEMS = [
  { href: "/create", label: "Quick Create", icon: Wand2 },
  { href: "/editor", label: "Cinematic Editor", icon: Scissors },
  { href: "/studio", label: "Studio (CapCut)", icon: Sparkles },
  { href: "/clients", label: "Clients", icon: Users },
  { href: "/edits", label: "My Edits", icon: Film },
  { href: "/generated", label: "My Clips", icon: Film },
];

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/discover", label: "Video Discovery", icon: Search },
  { href: "/apify", label: "Apify Discovery", icon: Bot },
  { href: "/documents", label: "Document Import", icon: FileSpreadsheet },
  { href: "/library", label: "Video Library", icon: FolderOpen },
  { href: "/typography", label: "Typography Studio", icon: Type },
  { href: "/music", label: "Music Studio", icon: Music },
  { href: "/feedback", label: "Feedback & Prefs", icon: MessageSquareHeart },
  { href: "/automation", label: "Automation", icon: Clock },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const inAdvanced = NAV_ITEMS.some((i) => (i.href === "/" ? pathname === "/" : pathname.startsWith(i.href)));
  const [showAdvanced, setShowAdvanced] = useState(inAdvanced);
  const [status, setStatus] = useState<{ key: string; label: string; ok: boolean; detail: string }[] | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () =>
      getStudioStatus()
        .then((r) => alive && setStatus(r.items))
        .catch(() => alive && setStatus([{ key: "backend", label: "Backend", ok: false, detail: "Not running" }]));
    load();
    const t = setInterval(load, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  return (
    <aside className="w-60 shrink-0 border-r border-[#262626] bg-[#111111] flex flex-col">
      <div className="h-16 px-5 flex items-center justify-between border-b border-[#262626]">
        <Link href="/create" className="flex items-center gap-2.5">
          <span className="text-lg font-medium tracking-[0.14em] text-white">
            DAASTER
          </span>
          <svg
            viewBox="0 0 24 24"
            className="w-4 h-4 text-[#FF86BE]"
            fill="currentColor"
            aria-hidden="true"
          >
            <rect x="10.75" y="2" width="2.5" height="20" />
            <rect x="2" y="10.75" width="20" height="2.5" />
            <rect
              x="10.75"
              y="2"
              width="2.5"
              height="20"
              transform="rotate(45 12 12)"
            />
            <rect
              x="10.75"
              y="2"
              width="2.5"
              height="20"
              transform="rotate(-45 12 12)"
            />
          </svg>
        </Link>
        <span className="text-[10px] font-mono uppercase tracking-widest text-[#FF86BE]">
          daas.media
        </span>
      </div>

      <nav className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
        {MAIN_ITEMS.map((item) => {
          const Icon = item.icon;
          const active =
            item.href === "/"
              ? pathname === "/"
              : pathname.startsWith(item.href);

          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-center gap-3 px-3 py-2 text-sm border transition-colors ${
                active
                  ? "bg-[#1A1A1A] text-white border-[#2E2E2E] border-l-2 border-l-[#FF86BE]"
                  : "text-[#A1A1AA] border-transparent hover:text-[#F5F3EF] hover:bg-[#161616]"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="w-full mt-4 flex items-center justify-between px-3 py-2 text-[10px] uppercase tracking-widest text-[#71717A] hover:text-[#A1A1AA]"
        >
          Advanced tools
          <ChevronDown className={`w-3.5 h-3.5 transition-transform ${showAdvanced ? "rotate-180" : ""}`} />
        </button>
        {showAdvanced && (
          <div className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname.startsWith(item.href);

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 px-3 py-2 text-sm border transition-colors ${
                    active
                      ? "bg-[#1A1A1A] text-white border-[#2E2E2E] border-l-2 border-l-[#FF86BE]"
                      : "text-[#A1A1AA] border-transparent hover:text-[#F5F3EF] hover:bg-[#161616]"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </div>
        )}
      </nav>

      <div className="p-4 border-t border-[#262626] text-[11px] space-y-1.5">
        <p className="uppercase tracking-widest text-[10px] text-[#71717A] mb-1">What&apos;s working</p>
        {(status ?? []).map((it) => (
          <div key={it.key} className="flex items-start gap-2" title={it.detail}>
            <span className={`mt-1 w-1.5 h-1.5 rounded-full shrink-0 ${it.ok ? "bg-emerald-400" : "bg-red-500"}`} />
            <span className={it.ok ? "text-[#D4D4D8]" : "text-red-300"}>
              {it.label}
              {!it.ok && <span className="text-[#71717A]"> · off</span>}
            </span>
          </div>
        ))}
        {status === null && <p className="text-[#71717A]">Checking…</p>}
      </div>
    </aside>
  );
}
