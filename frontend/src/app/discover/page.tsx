"use client";

import Link from "next/link";
import { useEffect, useState, useCallback } from "react";
import {
  Search,
  Plus,
  Trash2,
  ExternalLink,
  RefreshCw,
  CheckCircle2,
  XCircle,
  Copy,
  BookmarkPlus,
  Upload,
  AlertTriangle,
} from "lucide-react";
import {
  addFamousClip,
  addKeyword,
  deleteKeyword,
  DiscoveryCandidate,
  DiscoveryKeyword,
  FacebookDiscoveryInfo,
  getDiscoveredVideos,
  getFacebookDiscoveryInfo,
  getKeywords,
  importFacebookCandidate,
  reviewCandidate,
  searchDiscovery,
} from "@/lib/api";

export default function DiscoverPage() {
  const [keywords, setKeywords] = useState<DiscoveryKeyword[]>([]);
  const [newKw, setNewKw] = useState("");
  const [selectedQuery, setSelectedQuery] = useState('"Joseph Vijay"');
  const [order, setOrder] = useState<"relevance" | "date" | "viewCount">("relevance");
  const [maxViews, setMaxViews] = useState<string>("");
  const [publishedBefore, setPublishedBefore] = useState<string>("2018-01-01T00:00:00Z");
  const [hdOnly, setHdOnly] = useState(false);

  const [platform, setPlatform] = useState<"all" | "facebook" | "youtube" | "other">("all");
  const [filterMode, setFilterMode] = useState("joseph_vijay_only");
  const [sortBy, setSortBy] = useState("highest_ranked");
  const [filterText, setFilterText] = useState("");
  const [videos, setVideos] = useState<DiscoveryCandidate[]>([]);

  const [fbInfo, setFbInfo] = useState<FacebookDiscoveryInfo | null>(null);
  const [fbUrl, setFbUrl] = useState("");
  const [fbTitle, setFbTitle] = useState("");
  const [fbUploader, setFbUploader] = useState("");
  const [fbDate, setFbDate] = useState("");
  const [showFbPanel, setShowFbPanel] = useState(false);

  const [searching, setSearching] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [kwRes, vidRes, fbRes] = await Promise.all([
        getKeywords(),
        getDiscoveredVideos({
          q: filterText || undefined,
          platform,
          filter_mode: filterMode,
          sort_by: sortBy,
          max_views: maxViews ? Number(maxViews) : undefined,
        }),
        getFacebookDiscoveryInfo(),
      ]);
      setKeywords(kwRes.keywords);
      setVideos(vidRes.videos);
      setFbInfo(fbRes);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load discovery data");
    }
  }, [filterText, platform, filterMode, sortBy, maxViews]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSearch() {
    setSearching(true);
    setStatusMsg(null);
    setError(null);
    try {
      const res = await searchDiscovery({
        query: selectedQuery || undefined,
        max_results: 15,
        order,
        max_views: maxViews ? Number(maxViews) : undefined,
        published_before: publishedBefore || undefined,
        hd_only: hdOnly,
      });
      setStatusMsg(
        `YouTube "${res.query}": ${res.fetched} fetched, ${res.inserted} Joseph Vijay candidates saved, ${res.rejected_irrelevant} irrelevant rejected, ${res.skipped_duplicates} duplicates skipped.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "YouTube search failed");
    } finally {
      setSearching(false);
    }
  }

  async function handleImportFacebook(e: React.FormEvent) {
    e.preventDefault();
    if (!fbUrl.trim() || !fbTitle.trim()) return;
    setError(null);
    try {
      const res = await importFacebookCandidate({
        original_url: fbUrl.trim(),
        title: fbTitle.trim(),
        uploader_name: fbUploader.trim(),
        upload_date: fbDate.trim(),
      });
      setStatusMsg(
        `Facebook candidate imported: "${res.candidate.title}" (Score ${res.candidate.final_score}/100 · ${res.candidate.classification}).`
      );
      setFbUrl("");
      setFbTitle("");
      setFbUploader("");
      setFbDate("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Facebook import failed");
    }
  }

  async function handleAddKeyword(e: React.FormEvent) {
    e.preventDefault();
    if (!newKw.trim()) return;
    try {
      const created = await addKeyword(newKw.trim());
      setNewKw("");
      setSelectedQuery(created.keyword);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add keyword");
    }
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="border-b border-[#262626] pb-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-white">
            Discover Videos — Joseph Vijay
          </h1>
          <p className="text-sm text-[#A1A1AA] mt-1">
            Entity-aware multi-source discovery (Facebook Priority 1–2, YouTube
            Priority 3). Unrelated actors, Vijay TV programmes, and reposts are
            filtered and scored.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowFbPanel((v) => !v)}
          className="px-3.5 py-2 text-xs border border-[#262626] bg-[#161616] hover:bg-[#1C1C21] text-white cursor-pointer"
        >
          {showFbPanel ? "Hide Facebook Panel" : "Facebook Discovery & Import"}
        </button>
      </div>

      {error && (
        <div className="p-3 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}
      {statusMsg && (
        <div className="p-3 border border-emerald-700/50 bg-emerald-950/30 text-sm text-emerald-300">
          {statusMsg}
        </div>
      )}

      {showFbPanel && fbInfo && (
        <section className="p-5 bg-[#161616] border border-[#262626] space-y-4">
          <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
            Facebook Discovery Modes (No Unrestricted Scraping)
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="p-3 bg-[#111111] border border-[#262626] space-y-1">
              <div className="font-medium text-white">
                A. Meta Content Library
              </div>
              <div className="text-[#A1A1AA]">
                {fbInfo.capabilities.meta_content_library.message}
              </div>
            </div>
            <div className="p-3 bg-[#111111] border border-[#262626] space-y-1">
              <div className="font-medium text-white">
                B. Authorised Graph API Pages
              </div>
              <div className="text-[#A1A1AA]">
                {fbInfo.capabilities.graph_api_pages.message}
              </div>
            </div>
            <div className="p-3 bg-[#111111] border border-[#262626] space-y-1">
              <div className="font-medium text-white">
                C. Assisted Search &amp; Manual Import
              </div>
              <div className="text-[#A1A1AA]">
                {fbInfo.capabilities.manual_assisted_discovery.message}
              </div>
            </div>
          </div>

          <div className="space-y-2">
            <div className="text-xs text-[#A1A1AA]">
              Public Facebook Video Search Query Links:
            </div>
            <div className="flex flex-wrap gap-2">
              {fbInfo.assisted_search_links.slice(0, 10).map((item) => (
                <a
                  key={item.query}
                  href={item.facebook_search_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] bg-[#111111] hover:border-[#FF86BE] text-[#F5F3EF]"
                >
                  <ExternalLink className="w-3 h-3" />
                  <span>{item.query}</span>
                </a>
              ))}
            </div>
          </div>

          <form
            onSubmit={handleImportFacebook}
            className="grid grid-cols-1 sm:grid-cols-5 gap-2 pt-2"
          >
            <input
              type="url"
              required
              value={fbUrl}
              onChange={(e) => setFbUrl(e.target.value)}
              placeholder="Facebook Video URL"
              className="sm:col-span-2 px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            />
            <input
              type="text"
              required
              value={fbTitle}
              onChange={(e) => setFbTitle(e.target.value)}
              placeholder="Video Title / Context"
              className="px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            />
            <input
              type="text"
              value={fbUploader}
              onChange={(e) => setFbUploader(e.target.value)}
              placeholder="Page / Uploader"
              className="px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            />
            <button
              type="submit"
              className="px-3 py-1.5 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium cursor-pointer"
            >
              Save Facebook Candidate
            </button>
          </form>
        </section>
      )}

      <section className="p-5 bg-[#161616] border border-[#262626] space-y-4">
        <h2 className="text-xs font-mono uppercase tracking-widest text-[#71717A]">
          Exact-Name Search Queries (English &amp; Tamil)
        </h2>

        <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
          {keywords.map((kw) => (
            <div
              key={kw.id}
              className={`flex items-center gap-1.5 px-2.5 py-1 text-xs border ${
                selectedQuery === kw.keyword
                  ? "border-[#FF86BE] bg-[#FF86BE]/15 text-white"
                  : "border-[#262626] bg-[#111111] text-[#A1A1AA] hover:text-white"
              }`}
            >
              <button
                type="button"
                onClick={() => setSelectedQuery(kw.keyword)}
                className="cursor-pointer"
              >
                {kw.keyword}
              </button>
              <button
                type="button"
                onClick={() => void deleteKeyword(kw.id).then(loadAll)}
                className="text-[#71717A] hover:text-[#EF4444] cursor-pointer"
              >
                <Trash2 className="w-3 h-3" />
              </button>
            </div>
          ))}
        </div>

        <form onSubmit={handleAddKeyword} className="flex gap-2 max-w-md">
          <input
            type="text"
            value={newKw}
            onChange={(e) => setNewKw(e.target.value)}
            placeholder='Add entity-aware query (e.g. "Joseph Vijay" 1998)...'
            className="flex-1 px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
          />
          <button
            type="submit"
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#262626] bg-[#111111] text-white cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add</span>
          </button>
        </form>

        <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 pt-1">
          <label className="block space-y-1 sm:col-span-2">
            <span className="text-xs text-[#A1A1AA]">Active Query</span>
            <input
              type="text"
              value={selectedQuery}
              onChange={(e) => setSelectedQuery(e.target.value)}
              className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-[#A1A1AA]">YouTube Order</span>
            <select
              value={order}
              onChange={(e) =>
                setOrder(e.target.value as "relevance" | "date" | "viewCount")
              }
              className="w-full px-3 py-1.5 text-sm bg-[#111111] border border-[#262626] text-white"
            >
              <option value="relevance">Most Relevant</option>
              <option value="date">Upload Date</option>
              <option value="viewCount">View Count</option>
            </select>
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-[#A1A1AA]">Published Before</span>
            <input
              type="text"
              value={publishedBefore}
              onChange={(e) => setPublishedBefore(e.target.value)}
              className="w-full px-3 py-1.5 text-sm font-mono bg-[#111111] border border-[#262626] text-white"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-[#A1A1AA]">Max Views</span>
            <input
              type="number"
              value={maxViews}
              onChange={(e) => setMaxViews(e.target.value)}
              placeholder="Optional"
              className="w-full px-3 py-1.5 text-sm font-mono bg-[#111111] border border-[#262626] text-white"
            />
          </label>
        </div>

        <div className="flex items-center justify-between">
          <label className="flex items-center gap-2 text-xs text-[#D4D4D8]">
            <input
              type="checkbox"
              checked={hdOnly}
              onChange={(e) => setHdOnly(e.target.checked)}
            />
            <span>YouTube HD metadata filter (videoDefinition=high)</span>
          </label>

          <button
            type="button"
            onClick={() => void handleSearch()}
            disabled={searching}
            className="flex items-center gap-2 px-4 py-2 text-xs font-medium bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium disabled:opacity-50 cursor-pointer"
          >
            <Search className="w-3.5 h-3.5" />
            <span>{searching ? "Searching..." : "Search YouTube"}</span>
          </button>
        </div>
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {(["all", "facebook", "youtube", "other"] as const).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPlatform(p)}
                className={`px-3 py-1.5 text-xs uppercase font-mono border cursor-pointer ${
                  platform === p
                    ? "border-[#FF86BE] bg-[#FF86BE]/20 text-white"
                    : "border-[#262626] bg-[#161616] text-[#A1A1AA]"
                }`}
              >
                {p}
              </button>
            ))}

            <select
              value={filterMode}
              onChange={(e) => setFilterMode(e.target.value)}
              className="px-3 py-1.5 text-xs bg-[#161616] border border-[#262626] text-white"
            >
              <option value="joseph_vijay_only">Joseph Vijay Only (Score ≥ 60)</option>
              <option value="oldest">Oldest Uploads</option>
              <option value="lowest_views">Lowest View Count</option>
              <option value="high_quality">High Quality Metadata</option>
              <option value="strong_credibility">Strong Source Credibility</option>
              <option value="possible_original">Possible Original</option>
              <option value="possible_duplicate">Possible Duplicate / Repost</option>
              <option value="needs_review">Needs Review</option>
              <option value="rejected">Rejected / Irrelevant</option>
              <option value="all">All Stored</option>
            </select>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="px-3 py-1.5 text-xs bg-[#161616] border border-[#262626] text-white"
            >
              <option value="highest_ranked">Highest Ranked</option>
              <option value="identity_desc">Highest Identity Score</option>
              <option value="oldest">Oldest First</option>
              <option value="lowest_views">Lowest Views First</option>
              <option value="newest">Newest First</option>
            </select>

            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Filter candidates..."
              className="px-3 py-1.5 text-xs bg-[#161616] border border-[#262626] text-white"
            />
          </div>

          <button
            type="button"
            onClick={() => void loadAll()}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#262626] bg-[#161616] text-[#F5F3EF] cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>{videos.length} results</span>
          </button>
        </div>

        <div className="space-y-3">
          {videos.map((v) => (
            <div
              key={v.id}
              className="p-4 bg-[#161616] border border-[#262626] flex flex-col sm:flex-row gap-4"
            >
              {v.thumbnail_url ? (
                <img
                  src={v.thumbnail_url}
                  alt={v.title}
                  className="w-44 h-28 object-cover bg-[#111111] border border-[#262626] shrink-0"
                />
              ) : (
                <div className="w-44 h-28 bg-[#111111] border border-[#262626] shrink-0 flex items-center justify-center text-xs font-mono text-[#71717A] uppercase">
                  {v.platform}
                </div>
              )}

              <div className="flex-1 min-w-0 space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="text-sm font-medium text-white">{v.title}</div>
                  <div className="flex items-center gap-2 shrink-0 font-mono text-xs">
                    <span className="px-2 py-0.5 border border-[#262626] bg-[#111111] uppercase text-[#D4D4D8]">
                      {v.platform}
                    </span>
                    <span className="px-2 py-0.5 border border-[#FF86BE]/50 bg-[#FF86BE]/10 text-white">
                      Rank {v.final_score}/100
                    </span>
                  </div>
                </div>

                <div className="text-xs text-[#A1A1AA] flex flex-wrap gap-x-3 gap-y-1">
                  <span>Uploader: {v.uploader_name || "Unknown"}</span>
                  <span>
                    Date: <span className="font-mono">{v.upload_date ? v.upload_date.slice(0, 10) : "—"}</span>
                  </span>
                  {v.view_count !== null && (
                    <span>
                      Views: <span className="font-mono">{v.view_count.toLocaleString()}</span>
                    </span>
                  )}
                  <span className="text-[#F5F3EF]">{v.classification}</span>
                </div>

                <div className="flex flex-wrap gap-2 text-[11px] font-mono">
                  <span className="px-2 py-0.5 bg-[#111111] border border-[#262626] text-emerald-400">
                    Identity {v.identity_score}/100
                  </span>
                  <span className="px-2 py-0.5 bg-[#111111] border border-[#262626] text-[#D4D4D8]">
                    {v.metadata_quality_confidence}
                  </span>
                  <span className="px-2 py-0.5 bg-[#111111] border border-[#262626] text-amber-300">
                    {v.authenticity_status}
                  </span>
                  <span className="px-2 py-0.5 bg-[#111111] border border-[#262626] text-[#A1A1AA]">
                    {v.originality_status}
                  </span>
                  {v.is_famous_repost === 1 && (
                    <span className="px-2 py-0.5 bg-[#FF86BE]/20 border border-[#FF86BE] text-[#FCA5A5] flex items-center gap-1">
                      <AlertTriangle className="w-3 h-3" />
                      <span>POSSIBLE REPOST OF KNOWN VIDEO</span>
                    </span>
                  )}
                </div>

                <div className="pt-1 flex flex-wrap items-center gap-2">
                  <a
                    href={v.original_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] bg-[#111111] hover:bg-[#1C1C21] text-white"
                  >
                    <ExternalLink className="w-3 h-3" />
                    <span>Open Source</span>
                  </a>
                  <button
                    type="button"
                    onClick={() =>
                      void reviewCandidate(v.id, {
                        review_status: "approved_for_review",
                        final_decision: "shortlisted",
                      }).then(loadAll)
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-emerald-700 text-emerald-300 cursor-pointer"
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    <span>Approve for Review</span>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void reviewCandidate(v.id, {
                        review_status: "irrelevant",
                        final_decision: "rejected",
                      }).then(loadAll)
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] text-[#FCA5A5] cursor-pointer"
                  >
                    <XCircle className="w-3 h-3" />
                    <span>Mark Irrelevant</span>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void reviewCandidate(v.id, {
                        review_status: "duplicate",
                        final_decision: "duplicate",
                      }).then(loadAll)
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] text-[#A1A1AA] cursor-pointer"
                  >
                    <Copy className="w-3 h-3" />
                    <span>Mark Duplicate</span>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void addFamousClip({
                        title: v.title,
                        platform: v.platform,
                        source_url: v.original_url,
                        uploader: v.uploader_name,
                        upload_date: v.upload_date,
                      }).then(() => loadAll())
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs border border-[#262626] text-amber-300 cursor-pointer"
                  >
                    <BookmarkPlus className="w-3 h-3" />
                    <span>Add to Famous Clips</span>
                  </button>
                  <Link
                    href="/library"
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-[#FF86BE] hover:bg-[#ff6eb1] text-[#111111] font-medium"
                  >
                    <Upload className="w-3 h-3" />
                    <span>Submit Authorised Footage</span>
                  </Link>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
