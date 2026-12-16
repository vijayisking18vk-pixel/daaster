"use client";

import { useEffect, useState } from "react";
import { FileSpreadsheet, Upload, CheckCircle2 } from "lucide-react";
import {
  approveDocumentLinks,
  getDiscoveryDocuments,
  uploadDiscoveryDocument,
} from "@/lib/api";

export default function DocumentsPage() {
  const [file, setFile] = useState<File | null>(null);
  const [docs, setDocs] = useState<
    {
      id: number;
      document_name: string;
      file_type: string;
      extracted_count: number;
      valid_count: number;
      duplicate_count: number;
      items: { url: string; platform: string; status: string }[];
      created_at: string;
    }[]
  >([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  async function load() {
    try {
      const res = await getDiscoveryDocuments();
      setDocs(res.documents);
    } catch {
      // ignore initial
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    setError(null);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await uploadDiscoveryDocument(fd);
      setMsg(
        `Parsed '${res.document_name}': ${res.extracted_count} links (${res.valid_count} valid, ${res.duplicate_count} duplicates).`
      );
      setFile(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleApproveAll(docId: number, urls: string[]) {
    try {
      const res = await approveDocumentLinks(docId, urls);
      setMsg(`Imported ${res.imported} candidate reference(s) into Video Discovery.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    }
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Document Video Importer
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          Upload PDF, DOCX, TXT, CSV, or XLSX files containing YouTube or
          Facebook reference links. Links are deduplicated and queued for review
          (never auto-downloaded).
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
        onSubmit={handleUpload}
        className="p-5 bg-[#161616] border border-[#262626] space-y-3"
      >
        <input
          type="file"
          accept=".pdf,.docx,.txt,.csv,.xlsx"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="block w-full text-xs text-[#A1A1AA] file:mr-3 file:py-1.5 file:px-3 file:border file:border-[#262626] file:bg-[#111111] file:text-white"
        />
        <button
          type="submit"
          disabled={!file || uploading}
          className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] disabled:opacity-50 cursor-pointer"
        >
          <Upload className="w-3.5 h-3.5" />
          <span>{uploading ? "Parsing Document..." : "Extract & Classify Links"}</span>
        </button>
      </form>

      <div className="space-y-3">
        {docs.map((d) => {
          const validUrls = d.items
            .filter((it) => it.status !== "invalid")
            .map((it) => it.url);
          return (
            <div
              key={d.id}
              className="p-4 bg-[#161616] border border-[#262626] space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-medium text-white">
                  <FileSpreadsheet className="w-4 h-4 text-[#FF86BE]" />
                  <span>{d.document_name}</span>
                </div>
                <div className="flex items-center gap-3 text-xs font-mono text-[#A1A1AA]">
                  <span>
                    {d.valid_count} valid / {d.duplicate_count} dup
                  </span>
                  {validUrls.length > 0 && (
                    <button
                      type="button"
                      onClick={() => void handleApproveAll(d.id, validUrls)}
                      className="flex items-center gap-1 px-2.5 py-1 bg-[#FF86BE] text-[#111111] font-medium cursor-pointer"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      <span>Import {validUrls.length} to Discovery</span>
                    </button>
                  )}
                </div>
              </div>
              <div className="max-h-40 overflow-y-auto space-y-1 text-xs font-mono">
                {d.items.map((it, idx) => (
                  <div
                    key={idx}
                    className="p-1.5 bg-[#111111] border border-[#262626] flex justify-between gap-3"
                  >
                    <span className="truncate text-[#F5F3EF]">{it.url}</span>
                    <span className="text-[#FF86BE] shrink-0">
                      {it.platform} · {it.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
