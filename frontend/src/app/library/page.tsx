"use client";

import { useEffect, useState, useCallback } from "react";
import { Upload, FolderInput, CheckCircle2, Trash2, XCircle } from "lucide-react";
import {
  approveMediaRights,
  deleteMedia,
  getMediaList,
  importMediaFolder,
  SourceMedia,
  uploadMedia,
} from "@/lib/api";

export default function LibraryPage() {
  const [media, setMedia] = useState<SourceMedia[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceChannel, setSourceChannel] = useState("");
  const [rightsNotes, setRightsNotes] = useState("");
  const [permissionConfirmed, setPermissionConfirmed] = useState(false);
  const [folderPath, setFolderPath] = useState("");
  const [uploading, setUploading] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await getMediaList();
      setMedia(res.media);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load media library");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    setMsg(null);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (sourceUrl) fd.append("source_url", sourceUrl);
      if (sourceChannel) fd.append("source_channel", sourceChannel);
      if (rightsNotes) fd.append("rights_notes", rightsNotes);
      fd.append("permission_confirmed", String(permissionConfirmed));
      const created = await uploadMedia(fd);
      setMsg(`Uploaded '${created.file_name}' (${created.rights_status}).`);
      setFile(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleFolderImport(e: React.FormEvent) {
    e.preventDefault();
    if (!folderPath.trim()) return;
    setUploading(true);
    setMsg(null);
    setError(null);
    try {
      const res = await importMediaFolder({
        folder_path: folderPath.trim(),
        source_url: sourceUrl || undefined,
        source_channel: sourceChannel || undefined,
        rights_notes: rightsNotes || undefined,
        permission_confirmed: permissionConfirmed,
      });
      setMsg(
        `Imported ${res.imported_count} file(s); ${res.skipped_duplicates.length} duplicate(s) skipped.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Folder import failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleRights(id: number, status: "approved" | "rejected") {
    try {
      await approveMediaRights(id, {
        rights_status: status,
        permission_confirmed: status === "approved",
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update rights");
    }
  }

  async function handleDelete(id: number) {
    try {
      await deleteMedia(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete media");
    }
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="border-b border-[#262626] pb-4">
        <h1 className="text-xl font-medium tracking-tight text-white">
          Authorised Video Library
        </h1>
        <p className="text-sm text-[#A1A1AA] mt-1">
          Upload MP4, MOV, or MKV files you own or have permission to edit.
          Originals are stored unchanged in <code className="font-mono">media/original/</code>.
        </p>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}
      {msg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form
          onSubmit={handleUpload}
          className="p-5 bg-[#161616] border border-[#262626] space-y-3"
        >
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
            Upload Authorised Video
          </h2>
          <input
            type="file"
            accept=".mp4,.mov,.mkv"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="block w-full text-xs text-[#A1A1AA] file:mr-3 file:py-1.5 file:px-3 file:border file:border-[#262626] file:bg-[#111111] file:text-white"
          />
          <input
            type="text"
            value={sourceUrl}
            onChange={(e) => setSourceUrl(e.target.value)}
            placeholder="Original Source URL (optional)"
            className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
          />
          <input
            type="text"
            value={sourceChannel}
            onChange={(e) => setSourceChannel(e.target.value)}
            placeholder="Source Channel / Owner"
            className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
          />
          <input
            type="text"
            value={rightsNotes}
            onChange={(e) => setRightsNotes(e.target.value)}
            placeholder="Rights & Permission Notes"
            className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
          />
          <label className="flex items-center gap-2 text-xs text-[#D4D4D8]">
            <input
              type="checkbox"
              checked={permissionConfirmed}
              onChange={(e) => setPermissionConfirmed(e.target.checked)}
            />
            <span>I confirm permission to edit and publish this footage.</span>
          </label>
          <button
            type="submit"
            disabled={!file || uploading}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium disabled:opacity-50 cursor-pointer"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>{uploading ? "Uploading..." : "Upload Source Video"}</span>
          </button>
        </form>

        <form
          onSubmit={handleFolderImport}
          className="p-5 bg-[#161616] border border-[#262626] space-y-3"
        >
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
            Import From Local Folder
          </h2>
          <input
            type="text"
            value={folderPath}
            onChange={(e) => setFolderPath(e.target.value)}
            placeholder="e.g. C:\Videos\VijayArchive"
            className="w-full px-3 py-1.5 text-sm font-mono bg-[#111111] border border-[#262626] text-white"
          />
          <p className="text-xs text-[#71717A]">
            Scans the folder for MP4, MOV, and MKV files, computes SHA-256
            hashes to avoid duplicates, and inspects streams with FFprobe.
          </p>
          <button
            type="submit"
            disabled={!folderPath.trim() || uploading}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium border border-[#262626] bg-[#111111] hover:bg-[#1C1C21] text-white disabled:opacity-50 cursor-pointer"
          >
            <FolderInput className="w-3.5 h-3.5" />
            <span>Import Folder</span>
          </button>
        </form>
      </div>

      <section className="space-y-3">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Registered Source Media ({media.length})
        </h2>
        <div className="space-y-2">
          {media.map((m) => (
            <div
              key={m.id}
              className="p-4 bg-[#161616] border border-[#262626] flex flex-wrap items-center justify-between gap-4"
            >
              <div className="space-y-1">
                <div className="text-sm font-medium text-white">
                  #{m.id} · {m.file_name}
                </div>
                <div className="text-xs font-mono text-[#A1A1AA]">
                  {m.width ?? "?"}×{m.height ?? "?"} · {m.fps ?? "?"} fps ·{" "}
                  {m.duration_seconds ? `${m.duration_seconds}s` : "—"} ·{" "}
                  {m.video_codec ?? "?"}/{m.audio_codec ?? "no audio"} ·{" "}
                  <span
                    className={
                      m.rights_status === "approved"
                        ? "text-emerald-400"
                        : m.rights_status === "rejected"
                        ? "text-[#EF4444]"
                        : "text-amber-400"
                    }
                  >
                    {m.rights_status}
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2">
                {m.rights_status !== "approved" && (
                  <button
                    type="button"
                    onClick={() => void handleRights(m.id, "approved")}
                    className="flex items-center gap-1 px-2.5 py-1 text-xs bg-emerald-700/30 border border-emerald-700 text-emerald-300 cursor-pointer"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>Approve Rights</span>
                  </button>
                )}
                {m.rights_status !== "rejected" && (
                  <button
                    type="button"
                    onClick={() => void handleRights(m.id, "rejected")}
                    className="flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] bg-[#111111] text-[#A1A1AA] cursor-pointer"
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    <span>Reject</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleDelete(m.id)}
                  className="flex items-center gap-1 px-2.5 py-1 text-xs border border-[#FF86BE]/40 text-[#FCA5A5] cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Delete</span>
                </button>
              </div>
            </div>
          ))}
          {media.length === 0 && (
            <div className="p-6 bg-[#161616] border border-[#262626] text-sm text-[#71717A]">
              No source videos uploaded yet.
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
