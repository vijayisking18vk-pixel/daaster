export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api";

export interface HealthResponse {
  status: string;
  service: string;
  timestamp: string;
  memory: { total_gb: number; available_gb: number; used_percent: number };
  tools: {
    ffmpeg_installed: boolean;
    ffprobe_installed: boolean;
    ffmpeg_path: string | null;
    ffprobe_path: string | null;
  };
  config: {
    gemini_configured: boolean;
    youtube_configured: boolean;
    supabase_configured: boolean;
    database_mode: string;
  };
  directories_ready: boolean;
}

export interface OverviewResponse {
  discovered_candidates: number;
  approved_sources: number;
  videos_analysed: number;
  clips_generated: number;
  daily_production_count: number;
  daily_target: number;
  queued_jobs: number;
  failed_jobs: number;
}

export interface SettingsResponse {
  gemini_configured: boolean;
  youtube_configured: boolean;
  supabase_configured: boolean;
  gemini_model: string;
  transcription_model: "base" | "small";
  transcription_device: string;
  transcription_compute_type: string;
  clip_duration: number;
  daily_target: number;
  max_concurrent_jobs: number;
  data_dir: string;
  output_dir: string;
  media_dir: string;
  music_dir: string;
}

export interface DiscoveryKeyword {
  id: number;
  keyword: string;
  is_default: number;
}

export interface DiscoveryCandidate {
  id: number;
  platform: "facebook" | "youtube" | "other";
  external_video_id: string;
  original_url: string;
  title: string;
  description: string;
  thumbnail_url: string;
  uploader_name: string;
  upload_date: string;
  view_count: number | null;
  duration_seconds: number | null;
  video_definition: string;
  query_used: string;
  identity_score: number;
  source_credibility_score: number;
  quality_score: number;
  originality_score: number;
  historical_rarity_score: number;
  final_score: number;
  classification: string;
  authenticity_status: string;
  originality_status: string;
  metadata_quality_confidence: string;
  actual_source_quality: string;
  final_export_quality: string;
  discovery_status: string;
  is_famous_repost: number;
}

export interface FacebookDiscoveryInfo {
  capabilities: {
    meta_content_library: { configured: boolean; message: string };
    graph_api_pages: { configured: boolean; message: string };
    manual_assisted_discovery: { configured: boolean; message: string };
  };
  assisted_search_links: { query: string; facebook_search_url: string }[];
}

export interface FamousClip {
  id: number;
  title: string;
  platform: string;
  source_url: string;
  uploader: string;
  upload_date: string;
  event_name: string;
}

export interface SourceMedia {
  id: number;
  file_name: string;
  file_path: string;
  file_hash: string;
  source_url: string | null;
  source_channel: string | null;
  rights_status: string;
  rights_notes: string | null;
  permission_confirmed: number;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  video_codec: string | null;
  audio_codec: string | null;
  has_audio: number;
  file_size_bytes: number;
  created_at: string;
  already_existed?: boolean;
}

export interface TranscriptSegment {
  start: number;
  end: number;
  text: string;
  words?: { word: string; start: number; end: number }[];
}

export interface ClipCandidate {
  id: number;
  source_media_id: number;
  transcript_id: number;
  start_time: number;
  end_time: number;
  title: string;
  topic: string | null;
  opening_hook: string | null;
  transcript_excerpt: string | null;
  reason_for_selection: string | null;
  quality_score: number;
  confidence: number;
  status: string;
}

export interface MusicTrack {
  id: number;
  title: string;
  file_name: string;
  file_path: string;
  category: string;
  duration_seconds: number | null;
  license_confirmed: number;
  license_notes: string | null;
}

export interface GeneratedClip {
  id: number;
  render_job_id: number | null;
  source_media_id: number | null;
  title: string;
  file_path: string;
  output_dir: string | null;
  captions_path: string | null;
  metadata_path: string | null;
  duration_seconds: number | null;
  resolution: string | null;
  quality_warning: string | null;
  quality_status: string;
  captions?: {
    short_title?: string;
    factual_description?: string;
    engaging_caption?: string;
    hashtags?: string[];
    suggested_thumbnail_text?: string;
  };
  created_at: string;
}

export interface AutomationStatus {
  enabled: boolean;
  paused: boolean;
  schedule_morning: string;
  schedule_evening: string;
  daily_target: number;
  daily_production_count: number;
  queued_jobs: number;
  last_run_at: string | null;
  last_status: string | null;
  logs: { id: number; level: string; module: string; message: string; created_at: string }[];
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    cache: "no-store",
    headers: isFormData
      ? init?.headers
      : { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const text = await res.text();
    let msg = text || res.statusText;
    try {
      const parsed = JSON.parse(text);
      if (parsed.detail) msg = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const getHealth = () => fetchJson<HealthResponse>("/health");
export const getOverview = () => fetchJson<OverviewResponse>("/overview");
export const getSettings = () => fetchJson<SettingsResponse>("/settings");
export const updateSettings = (payload: Partial<SettingsResponse>) =>
  fetchJson<SettingsResponse>("/settings", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const testGeminiConnection = () =>
  fetchJson<{
    ok: boolean;
    model: string;
    response: string;
    usage: { prompt_tokens: number; output_tokens: number; total_tokens: number };
  }>("/settings/test-gemini", { method: "POST" });

// Discovery
export const getKeywords = () =>
  fetchJson<{ keywords: DiscoveryKeyword[] }>("/discovery/keywords");
export const addKeyword = (keyword: string) =>
  fetchJson<DiscoveryKeyword>("/discovery/keywords", {
    method: "POST",
    body: JSON.stringify({ keyword }),
  });
export const deleteKeyword = (id: number) =>
  fetchJson<{ deleted: boolean }>(`/discovery/keywords/${id}`, {
    method: "DELETE",
  });
export const searchDiscovery = (params: {
  query?: string;
  max_results?: number;
  order?: string;
  max_views?: number;
  published_before?: string;
  hd_only?: boolean;
}) => {
  const sp = new URLSearchParams();
  if (params.query) sp.set("query", params.query);
  if (params.max_results) sp.set("max_results", String(params.max_results));
  if (params.order) sp.set("order", params.order);
  if (params.max_views !== undefined) sp.set("max_views", String(params.max_views));
  if (params.published_before) sp.set("published_before", params.published_before);
  if (params.hd_only) sp.set("hd_only", "true");
  return fetchJson<{
    query: string;
    fetched: number;
    inserted: number;
    rejected_irrelevant: number;
    skipped_duplicates: number;
  }>(`/discovery/search?${sp.toString()}`);
};
export const getDiscoveredVideos = (params: {
  q?: string;
  platform?: string;
  filter_mode?: string;
  sort_by?: string;
  max_views?: number;
  exclude_processed?: boolean;
}) => {
  const sp = new URLSearchParams();
  if (params.q) sp.set("q", params.q);
  if (params.platform) sp.set("platform", params.platform);
  if (params.filter_mode) sp.set("filter_mode", params.filter_mode);
  if (params.sort_by) sp.set("sort_by", params.sort_by);
  if (params.max_views !== undefined) sp.set("max_views", String(params.max_views));
  if (params.exclude_processed) sp.set("exclude_processed", "true");
  return fetchJson<{ videos: DiscoveryCandidate[] }>(
    `/discovery/videos?${sp.toString()}`
  );
};
export const getFacebookDiscoveryInfo = () =>
  fetchJson<FacebookDiscoveryInfo>("/discovery/facebook/search-links");
export const importFacebookCandidate = (payload: {
  original_url: string;
  title: string;
  uploader_name?: string;
  upload_date?: string;
  description?: string;
}) =>
  fetchJson<{ created: boolean; candidate: DiscoveryCandidate }>(
    "/discovery/facebook/import",
    { method: "POST", body: JSON.stringify(payload) }
  );
export const reviewCandidate = (
  id: number,
  payload: {
    review_status: string;
    reviewer_notes?: string;
    rights_status?: string;
    final_decision: string;
  }
) =>
  fetchJson(`/discovery/candidates/${id}/review`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const addFamousClip = (payload: {
  title: string;
  platform: string;
  source_url: string;
  uploader?: string;
  upload_date?: string;
  event_name?: string;
}) =>
  fetchJson<{ famous_clip: FamousClip; flagged_candidates: number }>(
    "/discovery/famous-clips",
    { method: "POST", body: JSON.stringify(payload) }
  );
export const getFamousClips = () =>
  fetchJson<{ famous_clips: FamousClip[] }>("/discovery/famous-clips");
export const updateDiscoveredStatus = (id: number, discovery_status: string) =>
  fetchJson(`/discovery/videos/${id}/status`, {
    method: "POST",
    body: JSON.stringify({ discovery_status }),
  });

// Media Library
export const getMediaList = () => fetchJson<{ media: SourceMedia[] }>("/media");
export const uploadMedia = (formData: FormData) =>
  fetchJson<SourceMedia>("/media/upload", { method: "POST", body: formData });

export function uploadMediaWithProgress(
  formData: FormData,
  onProgress?: (pct: number) => void
): Promise<SourceMedia> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/media/upload`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as SourceMedia);
        } catch {
          reject(new Error("Invalid upload response from server"));
        }
      } else {
        try {
          const parsed = JSON.parse(xhr.responseText);
          reject(new Error(parsed.detail || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed (${xhr.status})`));
        }
      }
    };
    xhr.onerror = () => reject(new Error("Network error: could not reach backend upload endpoint"));
    xhr.send(formData);
  });
}
export const importMediaFolder = (payload: {
  folder_path: string;
  source_url?: string;
  source_channel?: string;
  rights_notes?: string;
  permission_confirmed: boolean;
}) =>
  fetchJson<{ imported_count: number; skipped_duplicates: string[] }>(
    "/media/import-folder",
    { method: "POST", body: JSON.stringify(payload) }
  );
export const approveMediaRights = (
  id: number,
  payload: {
    rights_status: string;
    rights_notes?: string;
    permission_confirmed: boolean;
  }
) =>
  fetchJson<SourceMedia>(`/media/${id}/approve-rights`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const deleteMedia = (id: number) =>
  fetchJson(`/media/${id}`, { method: "DELETE" });

// Analysis
export const getTaskProgress = (taskId: string) =>
  fetchJson<{
    task_id: string;
    step: string;
    percent: number;
    detail: string;
    status: string;
  }>(`/progress/${encodeURIComponent(taskId)}`);

export const transcribeMedia = (mediaId: number, modelSize?: string, taskId?: string) =>
  fetchJson(`/analysis/${mediaId}/transcribe`, {
    method: "POST",
    body: JSON.stringify({ model_size: modelSize ?? null, task_id: taskId ?? null }),
  });
export const selectClips = (mediaId: number) =>
  fetchJson<{ clips: ClipCandidate[] }>(`/analysis/${mediaId}/select-clips`, {
    method: "POST",
  });
export const getAnalysis = (mediaId: number) =>
  fetchJson<{
    media: SourceMedia;
    transcript: {
      id: number;
      language: string;
      model_used: string;
      full_text: string;
      segments: TranscriptSegment[];
    } | null;
    clips: ClipCandidate[];
  }>(`/analysis/${mediaId}`);
export const updateClipCandidate = (
  clipId: number,
  payload: Partial<{
    start_time: number;
    end_time: number;
    title: string;
    status: string;
  }>
) =>
  fetchJson<ClipCandidate>(`/analysis/clips/${clipId}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// Music
export const getMusicList = () => fetchJson<{ tracks: MusicTrack[] }>("/music");
export const uploadMusic = (formData: FormData) =>
  fetchJson<MusicTrack>("/music/upload", { method: "POST", body: formData });
export const uploadAudioFile = (file: File, title?: string, category = "epic_cinematic") => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("title", (title ?? file.name.replace(/\.[^.]+$/, "")).trim() || "Uploaded Audio");
  fd.append("category", category);
  fd.append("license_confirmed", "true");
  return uploadMusic(fd);
};
export const deleteMusic = (id: number) =>
  fetchJson(`/music/${id}`, { method: "DELETE" });

// Render & Generated Clips
export const getRenderPresets = () =>
  fetchJson<{ color_presets: Record<string, unknown>; templates: Record<string, { label: string }> }>(
    "/render/presets"
  );
export const renderClip = (mediaId: number, payload: Record<string, unknown>) =>
  fetchJson<{ job_id: number; status: string; clip: GeneratedClip }>(
    `/render/${mediaId}`,
    { method: "POST", body: JSON.stringify(payload) }
  );
export const getGeneratedClips = () =>
  fetchJson<{ clips: GeneratedClip[] }>("/clips");
export const updateClipQuality = (clipId: number, quality_status: string) =>
  fetchJson(`/clips/${clipId}/quality`, {
    method: "POST",
    body: JSON.stringify({ quality_status }),
  });
export const openClipFolder = (clipId: number) =>
  fetchJson(`/clips/${clipId}/open-folder`, { method: "POST" });

// Automation
export const getAutomationStatus = () =>
  fetchJson<AutomationStatus>("/automation/status");
export const pauseAutomation = () =>
  fetchJson("/automation/pause", { method: "POST" });
export const resumeAutomation = () =>
  fetchJson("/automation/resume", { method: "POST" });
export const runAutomationNow = () =>
  fetchJson<{ status: string; message?: string; output_file?: string }>(
    "/automation/run",
    { method: "POST" }
  );

// DAASTER 2.0: Apify, Document Import, Full Video Understanding, Typography & Feedback
export const inspectApifySchema = (actorId: string) =>
  fetchJson<{ actor_id: string; name: string; title: string; description: string }>(
    `/discovery/apify/schema?actor_id=${encodeURIComponent(actorId)}`
  );

export const runApifyActor = (payload: {
  actor_id: string;
  input_payload: Record<string, unknown>;
  platform_hint: string;
}) =>
  fetchJson<{
    actor_id: string;
    status: string;
    items_count: number;
    imported_relevant: number;
    rejected_irrelevant: number;
  }>("/discovery/apify/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getApifyRuns = () =>
  fetchJson<{
    runs: { id: number; actor_id: string; status: string; items_count: number; created_at: string }[];
  }>("/discovery/apify/runs");

export const uploadDiscoveryDocument = (formData: FormData) =>
  fetchJson<{
    id: number;
    document_name: string;
    extracted_count: number;
    valid_count: number;
    invalid_count: number;
    duplicate_count: number;
    unsupported_count: number;
    items: { url: string; platform: string; status: string; note: string }[];
  }>("/discovery/documents/upload", { method: "POST", body: formData });

export const getDiscoveryDocuments = () =>
  fetchJson<{
    documents: {
      id: number;
      document_name: string;
      file_type: string;
      extracted_count: number;
      valid_count: number;
      duplicate_count: number;
      items: { url: string; platform: string; status: string }[];
      created_at: string;
    }[];
  }>("/discovery/documents");

export const approveDocumentLinks = (docId: number, urls: string[]) =>
  fetchJson<{ doc_id: number; imported: number }>(
    `/discovery/documents/${docId}/approve`,
    { method: "POST", body: JSON.stringify({ urls }) }
  );

export const runFullVideoAnalysis = (mediaId: number, force = false) =>
  fetchJson<{
    cached: boolean;
    scenes: { timestamp: number; type: string }[];
    audio_events: { timestamp: number; type: string }[];
    context_summary: string;
  }>(`/analysis/${mediaId}/full-analyze?force=${force}`, { method: "POST" });

export const selectClipsWithMode = (mediaId: number, duration_mode: string, taskId?: string) =>
  fetchJson<{ clips: ClipCandidate[] }>(`/analysis/${mediaId}/select-clips`, {
    method: "POST",
    body: JSON.stringify({ duration_mode, task_id: taskId ?? null }),
  });

export const getTypographyFonts = () =>
  fetchJson<{ fonts: { name: string; category: string; available: boolean }[] }>(
    "/typography/fonts"
  );

export const uploadTypographyFont = (formData: FormData) =>
  fetchJson<{ uploaded: boolean; font_name: string }>(
    "/typography/fonts/upload",
    { method: "POST", body: formData }
  );

export const getTypographyPresets = () =>
  fetchJson<{
    presets: Record<
      string,
      { font: string; size: number; primary: string; highlight: string; box: boolean }
    >;
  }>("/typography/presets");

export const submitClipFeedback = (
  clipId: number,
  payload: {
    rating_label: string;
    reason_category?: string;
    notes?: string;
    rating_score?: number;
    version_key?: string;
    is_best?: boolean;
  }
) =>
  fetchJson(`/clips/${clipId}/feedback`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getFeedbackPreferences = () =>
  fetchJson<{
    preferences: {
      preferred_duration: number;
      preferred_preset: string;
      preferred_font: string;
      preferred_subtitle_style: string;
      preferred_subtitle_color: string;
      preferred_crop_mode: string;
    };
    feedback: {
      id: number;
      clip_title: string | null;
      rating_label: string;
      reason_category: string;
      notes: string;
      created_at: string;
    }[];
    labels: string[];
  }>("/feedback/preferences");

// DAASTER 3.0: Editorial Plans & Three-Version Comparison
export interface VersionCut {
  source_in: number;
  source_out: number;
  timeline_start: number;
  timeline_end: number;
  cut_type: string;
  zoom_instruction: string;
  speed: number;
  reason: string;
}

export interface VersionTransition {
  at_cut_index: number;
  transition_type: string;
  duration_sec: number;
  reason: string;
}

export interface ClipVersionRecord {
  id: number;
  editorial_plan_id: number;
  generated_clip_id: number | null;
  version_key: "cinematic" | "mass" | "documentary";
  duration_seconds: number;
  opening_strategy: string;
  closing_strategy: string;
  status: string;
  rating: number | null;
  is_best: number;
  version_plan: {
    version: string;
    duration: number;
    opening_strategy: string;
    closing_strategy: string;
    cuts: VersionCut[];
    transitions: VersionTransition[];
    subtitle_plan: { style_preset: string; font: string; primary_color: string; highlight_color: string };
    audio_plan: { use_music: boolean; music_style: string; original_audio_only: boolean; volume: number };
    colour_plan: { preset: string };
    reframing_plan: { aspect_ratio: string; crop_mode: string };
    editorial_explanation: string;
  };
}

export interface EditorialPlanRecord {
  id: number;
  highlight_id: string;
  source_media_id: number;
  source_start: number;
  source_end: number;
  recommended_duration: number;
  highlight_reason: string;
  editorial_score: number;
  context_summary: string;
  clip_versions: ClipVersionRecord[];
}

export const createEditorialPlan = (
  mediaId: number,
  payload: {
    clip_candidate_id?: number | null;
    source_start?: number;
    source_end?: number;
    burn_subtitles?: boolean;
    instructions?: string;
    task_id?: string;
  }
) =>
  fetchJson<EditorialPlanRecord>(`/editorial/${mediaId}/plan`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getEditorialPlans = (mediaId: number) =>
  fetchJson<{ plans: EditorialPlanRecord[] }>(`/editorial/${mediaId}`);

export const renderAllThreeVersions = (
  planId: number,
  payload: { music_id?: number | null; task_id?: string }
) =>
  fetchJson<{
    plan_id: number;
    versions: { version: string; generated_clip_id: number; file_path: string; duration_seconds: number }[];
  }>(`/editorial/plans/${planId}/render-all`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const renderSingleVersion = (
  planId: number,
  versionKey: "cinematic" | "mass" | "documentary",
  payload: { music_id?: number | null; task_id?: string }
) =>
  fetchJson<{ version: string; generated_clip_id: number; file_path: string }>(
    `/editorial/plans/${planId}/render-version/${versionKey}`,
    { method: "POST", body: JSON.stringify(payload) }
  );

export const evaluateClipVersion = (
  versionId: number,
  payload: { status?: string; rating?: number; is_best?: boolean }
) =>
  fetchJson(`/editorial/versions/${versionId}/evaluate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const resetEditorialPreferences = () =>
  fetchJson<{ reset: boolean }>("/feedback/reset", { method: "POST" });

// ---------- Quick Create ----------
export interface QuickJob {
  status: "running" | "done" | "failed";
  file?: string;
  error?: string;
  bpm?: number;
  cuts?: number;
  duration?: number;
  format?: string;
  shots_found?: number;
  style?: string;
  avg_shot_s?: number;
  flashes?: number;
  scoring?: string;
  subtitles?: boolean;
  subtitle_note?: string;
  ai_music?: boolean;
  ai_music_note?: string;
  warnings?: string[];
  variant?: string;
  label?: string;
  why?: string;
  versions?: QuickJob[];
  reframe?: { mode: string; low_confidence?: number; two_people?: number;
    parts: { from: number; to: number; x: number; x_end?: number; mode: string; seen: number }[] };
  qc?: { status: "PASS" | "WARN" | "FAIL"; checks: { name: string; status: "PASS" | "WARN" | "FAIL"; detail: string }[] };
  edl?: { style: string; duration: number; audio: { mode: string; source_in?: number | null; source_out?: number | null };
    segments: { id: number; media_id?: number; source_duration?: number; source_in: number; source_out: number; output_in: number; output_out: number; reason: string }[];
    checks: { name: string; status: "PASS" | "WARN" | "FAIL"; detail: string }[] };
  understood?: { text: string; changes: Record<string, unknown> };
  sfx?: unknown;
  audio_sync?: {
    source: string;
    bpm: number;
    highs_detected: number;
    cuts_synced_to_highs: number;
    high_times?: number[];
  };
  plan?: {
    style?: string;
    pace: string;
    transitions: string[];
    grade: string;
    zoom: number;
    flashes: string;
    music?: string;
    sfx?: string;
    skills_applied?: string[];
    skills_loaded?: string[];
    reason?: string;
    audio_sync_strategy?: string;
    gemini_heard_audio?: boolean;
    source: string;
  };
  requested?: { seconds: number; from: number; to: number };
  triage?: { slot: string; shot: number; at: number; avg: number; tier: string; note: string }[];
  media_ids?: number[];
  drive_analyzed_count?: number;
  drive_selected_files?: string[];
}
export type QuickEditPayload = {
  target_seconds: number;
  format: "vertical" | "landscape" | "square";
  style: "mass" | "smooth" | "speech";
  subtitles: boolean;
  subtitle_karaoke?: boolean;
  versions?: boolean;
  follow_subject?: boolean;
  sfx?: boolean;
  motion_graphics?: "auto" | "rich" | "off";
  reference_id?: string;
  keep_whole?: boolean;
  client_id?: number;
  start_seconds: number;
  end_seconds?: number;
  music_id?: number;
  subtitle_font?: string;
  subtitle_color?: string;
  subtitle_highlight?: string;
  subtitle_size?: number;
  crop_x?: number;
  ai_music?: boolean;
  media_ids?: number[];
  remove_original_audio?: boolean;
  music_volume?: number;
  instructions?: string;
  history?: { role: string; content: string }[];
  ref_ids?: string[];
};
export const startQuickEdit = (mediaId: number, payload: QuickEditPayload) =>
  fetchJson<{ task_id: string }>(`/quick/${mediaId}/auto-edit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const startDriveAutoEdit = (
  payload: QuickEditPayload & {
    url: string;
    permission_confirmed: boolean;
    file_ids?: string[];
    max_videos?: number;
  }
) =>
  fetchJson<{ task_id: string }>("/quick/drive/auto-edit", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const getQuickJob = (taskId: string) => fetchJson<QuickJob>(`/quick/jobs/${taskId}`);
export const quickFileUrl = (name: string, download = false) =>
  `${API_BASE_URL}/quick/files/${encodeURIComponent(name)}${download ? "?download=true" : ""}`;
export interface LinkItem {
  url: string;
  platform: string;
  external_video_id: string | null;
  status: string;
}
export const importQuickLinks = (payload: { google_doc_url?: string; text?: string }) =>
  fetchJson<{ doc_id: number; items: LinkItem[]; total: number }>("/quick/links", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const mediaStreamUrl = (id: number) => `${API_BASE_URL}/media/${id}/stream`;
export const getEditingGuides = () =>
  fetchJson<{ guides: { name: string; chars: number }[] }>("/quick/guides");
export const uploadEditingGuide = (formData: FormData) =>
  fetchJson<{ saved: string }>("/quick/guides", { method: "POST", body: formData });
export const getStudioStatus = () =>
  fetchJson<{ items: { key: string; label: string; ok: boolean; detail: string }[] }>("/quick/status");

// Google Drive import + Gemini ranking of which videos are best to edit
export interface VideoRanking {
  media_id: number;
  file_name: string;
  duration: number | null;
  score: number;
  best_style: "mass" | "smooth" | "speech";
  summary?: string;
  issues?: string;
  best_moments?: number[];
  by?: "gemini" | "technical";
}
export interface BgJob {
  status: "running" | "done" | "failed";
  error?: string;
  imported?: number;
  rankings?: VideoRanking[];
  files?: DriveFile[];
  media_id?: number;
}
export interface DriveFile {
  id: string;
  name: string;
  thumb: string;
  folder?: string;
  score?: number;
  style?: string;
  note?: string;
  already_downloaded?: boolean;
  media_id?: number | null;
}
export const drivePreviewStreamUrl = (fileId: string) =>
  `${API_BASE_URL}/quick/drive/preview/${encodeURIComponent(fileId)}`;
export const browseDrive = (url: string, brief = "") =>
  fetchJson<{ task_id: string }>("/quick/drive/browse", { method: "POST", body: JSON.stringify({ url, brief, rank: true }) });
export const importDrive = (url: string, fileIds: string[] = []) =>
  fetchJson<{ task_id: string }>("/quick/drive", {
    method: "POST",
    body: JSON.stringify({ url, permission_confirmed: true, file_ids: fileIds }),
  });
export const rankLibrary = () => fetchJson<{ task_id: string }>("/quick/rank", { method: "POST" });
export const getRankings = () => fetchJson<{ rankings: VideoRanking[] }>("/quick/rankings");
export type ReferenceReelInfo = {
  id: string;
  name?: string;
  summary?: string;
  pace?: string;
  instructions?: string | string[];
  measured?: { shots: number; length_s: number; median_shot_s: number };
};
export const uploadReferenceReel = (fd: FormData) =>
  fetchJson<{ task_id: string }>("/quick/reference-reel", { method: "POST", body: fd });
export const listReferenceReels = () => fetchJson<{ reels: ReferenceReelInfo[] }>("/quick/reference-reels");
export type Client = {
  id: number;
  name: string;
  kind: string;
  lines: string[];
  colors: { primary?: string; secondary?: string; text?: string; highlight?: string };
  font: string;
  tamil_font: string;
  guidelines: string;
  has_logo: boolean;
};
export type ClientIn = Omit<Client, "id" | "has_logo">;
export const listClients = () =>
  fetchJson<{ clients: Client[]; kinds: Record<string, string>; fonts: string[] }>("/clients");
export const saveClient = (c: ClientIn, id?: number) =>
  fetchJson<Client>(id ? `/clients/${id}` : "/clients", { method: id ? "PUT" : "POST", body: JSON.stringify(c) });
export const deleteClient = (id: number) => fetchJson<{ deleted: number }>(`/clients/${id}`, { method: "DELETE" });
export const uploadClientLogo = (id: number, fd: FormData) =>
  fetchJson<Client>(`/clients/${id}/logo`, { method: "POST", body: fd });
export const uploadFont = (fd: FormData) =>
  fetchJson<{ font: string; fonts: string[] }>("/clients/fonts", { method: "POST", body: fd });
export const clientLogoUrl = (id: number) => `${API_BASE_URL}/clients/${id}/logo`;

// --- Studio (CapCut-style multi-track timeline renderer) ---
export const extractAudioFromMedia = (mediaId: number) =>
  fetchJson<MusicTrack>(`/media/${mediaId}/extract-audio`, { method: "POST" });
export const generateVoiceover = (body: { text: string; title?: string; voice_id?: string }) =>
  fetchJson<MusicTrack>("/music/generate-voice", { method: "POST", body: JSON.stringify(body) });
export const musicStreamUrl = (trackId: number) => `${API_BASE_URL}/music/${trackId}/stream`;

export type TimelineClip = {
  media_id: number;
  in: number;
  out: number;
  crop_x?: number;
  crop_y?: number;
  framing_mode?: "fill" | "fit_blur" | "fit_bars";
  speed?: number;
  volume?: number;
  mute?: boolean;
  contrast?: number;
  saturation?: number;
  brightness?: number;
  transition?: "cut" | "fade" | "fadeblack" | "slideleft" | "slideright" | "wipeleft" | "wiperight" | "zoomin" | "flash";
  trans_dur?: number;
  text?: string;
  text_at?: number;
  text_dur?: number;
  text_size?: number;
  text_color?: string;
};
export type TimelineTextOverlay = {
  text: string;
  start: number;
  end: number;
  x: number;
  y: number;
  size: number;
  color: string;
  bg: string;
  style: "plain" | "shadow" | "outline" | "box";
};
export type AudioClip = {
  track_id: number;
  start_at: number;
  in: number;
  out?: number;
  volume?: number;
  fade_in?: number;
  fade_out?: number;
};
export type ImageOverlay = {
  ref_id: string;
  at: number;
  duration: number;
  x?: number;
  y?: number;
  scale?: number;
  opacity?: number;
  contrast?: number;
  saturation?: number;
  brightness?: number;
};
export type TimelineRequest = {
  width?: number; height?: number; fps?: number;
  clips: TimelineClip[];
  audio_clips?: AudioClip[];
  image_overlays?: ImageOverlay[];
  texts?: TimelineTextOverlay[];
  music_id?: number | null; music_vol?: number;
  remove_original_audio?: boolean;
  zoom?: number;
  rotate?: number;
  flip?: boolean;
  warmth?: number;
  vignette?: number;
  fade_in?: number;
  fade_out?: number;
  name?: string;
};
export const startTimelineRender = (body: TimelineRequest) =>
  fetchJson<{ job_id: string }>("/timeline/render", { method: "POST", body: JSON.stringify(body) });
export const getTimelineRender = (jobId: string) =>
  fetchJson<{ job_id: string; state: string; file?: string; path?: string; error?: string }>(`/timeline/render/${jobId}`);
export const getBgJob = (taskId: string) => fetchJson<BgJob>(`/quick/jobs/${taskId}`);
export const combineVideos = (mediaIds: number[], format: string) =>
  fetchJson<{ task_id: string }>("/quick/combine", { method: "POST", body: JSON.stringify({ media_ids: mediaIds, format, permission_confirmed: true }) });
export const isDriveUrl = (u: string) => /drive\.google\.com\/(drive\/(u\/\d+\/)?folders\/|file\/d\/|open\?id=|uc\?)/.test(u);

// Preview framing + reference photos for Gemini instructions
export const getPictureArea = (mediaId: number) =>
  fetchJson<{ width: number; height: number; picture_width: number; picture_height: number }>(
    `/quick/${mediaId}/frame`
  );
export const uploadReference = async (file: File) => {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API_BASE_URL}/quick/refs`, { method: "POST", body: fd });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? "Upload failed");
  return (await res.json()) as { ref_id: string };
};
export const refUrl = (id: string) => `${API_BASE_URL}/quick/refs/${id}`;

export interface EditItem {
  file: string; created: number; size_mb: number; media_id: number | null;
  style?: string; format?: string; duration?: number; subtitles?: boolean; ai_music?: boolean;
  titles: string[]; grade?: string; understood?: string | null;
}
export const listEdits = () => fetchJson<{ edits: EditItem[] }>("/quick/edits");
export const deleteEdit = (name: string) => fetchJson<{ deleted: string }>(`/quick/edits/${encodeURIComponent(name)}`, { method: "DELETE" });

export type TranscriptWord = { word: string; start: number; end: number; conf?: number | null; review?: string };
export type TranscriptSeg = { start: number; end: number; text: string; speaker?: string | null; words?: TranscriptWord[];
  asr_text?: string; needs_review?: number; reviewed?: boolean };
export const readTranscript = (id: number) =>
  fetchJson<{ segments: TranscriptSeg[]; needs_review: number; words_flagged: number }>(`/quick/${id}/transcript`);
export const saveTranscript = (id: number, edits: { i: number; text: string }[], approve: number[]) =>
  fetchJson<{ saved: number; needs_review: number }>(`/quick/${id}/transcript`, { method: "PUT", body: JSON.stringify({ edits, approve }) });

export const sendFeedback = (body: { file: string; verdict: "keep" | "reject"; tags: string[]; note: string; settings: Record<string, unknown> }) =>
  fetchJson<{ saved: boolean; profile: { count: number; lines: string[] } }>("/quick/feedback", { method: "POST", body: JSON.stringify(body) });
export const readPreferences = () => fetchJson<{ count: number; lines: string[]; brief: string }>("/quick/preferences");
export const forgetPreferences = () => fetchJson<{ forgotten: number }>("/quick/preferences", { method: "DELETE" });
