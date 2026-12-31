export type Platform = "instagram" | "linkedin" | "youtube_short";

export interface CreovaUser {
  id: number;
  email: string;
  name: string;
  role: string;
  created_at?: string;
}

export interface UserPreferences {
  id: number;
  user_id: number;
  niche: string;
  account_description: string;
  target_audience: string;
  platforms: string[];
  content_language: string;
  style_tone: string;
  content_formats: string[];
  niche_profile_json: {
    pillars?: string[];
    core_themes?: string[];
    audience_pain_points?: string[];
    boundaries?: string[];
    voice_summary?: string;
  };
  boundaries_json: string[];
  onboarding_completed: boolean;
}

export interface AutomationSettings {
  id: number;
  user_id: number;
  automation_mode: "approval_required" | "fully_automatic";
  auto_publish_authorized: boolean;
  authorized_at_utc: string | null;
  frequency: "daily" | "weekly" | "custom";
  days_of_week: string[];
  custom_dates: string[];
  timezone: string;
  approval_time_local: string;
  separate_approval_times: boolean;
  ig_approval_time_local: string;
  li_approval_time_local: string;
  ig_publish_time_local: string;
  li_publish_time_local: string;
  min_review_window_minutes: number;
  fallback_rule: "skip" | "reschedule";
  notification_channels: string[];
  notification_email: string;
  telegram_chat_id: string;
  automation_status: "active" | "paused" | "stopped";
  last_planned_date_local: string;
}

export interface ConnectedAccount {
  id: number;
  platform: "instagram" | "linkedin";
  account_name: string;
  account_handle: string;
  external_account_id: string;
  auth_provider: string;
  connection_mode: "official_api" | "publora" | "sandbox";
  status: "connected" | "disconnected" | "error";
  has_token: boolean;
  token_preview: string;
  scopes: string[];
}

export interface CreovaItem {
  id: number;
  user_id?: number;
  schedule_id: number | null;
  mode: "upload_schedule" | "queue_batch" | "ai_automation";
  title: string;
  platform: Platform;
  media_type: string;
  raw_input: string;
  caption: string;
  linkedin_version: string;
  instagram_version: string;
  hashtags: string[];
  reel_script: string;
  carousel_slides?: string[];
  visual_suggestion?: string;
  cta?: string;
  quality_score?: number;
  quality_notes?: string[];
  delivery_mode?: string;
  pillar?: string;
  media_path: string;
  media_url: string;
  approval_status: "approved" | "pending_approval" | "rejected" | "skipped";
  publish_status:
    | "draft"
    | "pending_approval"
    | "scheduled"
    | "queued"
    | "publishing"
    | "published"
    | "failed"
    | "rejected"
    | "skipped"
    | "publish_unknown"
    | "paused";
  scheduled_for_utc: string | null;
  scheduled_for_ist: string | null;
  timezone?: string;
  queue_position: number;
  external_post_id: string | null;
  retry_count: number;
  max_retries: number;
  last_error: string | null;
  published_at_utc: string | null;
  created_at: string;
}

export interface ApprovalRequestItem {
  id: number;
  item_id: number;
  platform: Platform;
  planned_publish_utc: string | null;
  planned_publish_local: string | null;
  approval_deadline_utc: string | null;
  status: string;
  decision_note: string;
  title: string;
  caption: string;
  hashtags: string[];
  reel_script: string;
  media_url: string;
  media_path: string;
  media_type: string;
  quality_score: number;
  quality_notes: string[];
  carousel_slides: string[];
  visual_suggestion: string;
  cta: string;
  approval_status: string;
  publish_status: string;
  scheduled_for_ist: string | null;
  created_at: string;
}

export interface PublishingLogItem {
  id: number;
  item_id: number | null;
  platform: string;
  action: string;
  status: string;
  external_post_id: string;
  delivery_mode: string;
  response_summary: string;
  error_message: string;
  created_at: string;
}

export interface AgentExecutionLog {
  id: number;
  workflow_run_id: string;
  agent_name: string;
  stage: string;
  status: string;
  summary: string;
  duration_ms: number;
  created_at: string;
}

export interface CalendarEntry {
  id: number;
  plan_date_local: string;
  platform: string;
  pillar: string;
  topic: string;
  angle: string;
  content_format: string;
  trend_source: string;
  status: string;
}

export interface NotificationItem {
  id: number;
  category: string;
  channel: string;
  title: string;
  message: string;
  payload_json: Record<string, unknown>;
  is_read: boolean;
  delivery_status: string;
  created_at: string;
}

export interface CreovaSchedule {
  id: number;
  title: string;
  mode: string;
  platforms: string[];
  frequency: string;
  publish_time_ist: string;
  days_of_week: string[];
  approval_mode: string;
  status: "active" | "paused" | "completed";
  next_run_at_utc: string | null;
}

export interface CreovaLog {
  id: number;
  item_id: number | null;
  schedule_id: number | null;
  agent_name: string;
  level: "info" | "warning" | "error" | "success";
  message: string;
  created_at: string;
}

export interface AnalyticsSummary {
  total_items: number;
  active_schedules: number;
  pending_approval: number;
  published_count: number;
  scheduled_count: number;
  failed_count: number;
  rejected_count?: number;
  skipped_count?: number;
  paused_count: number;
  success_rate_pct: number;
  by_platform: Record<string, number>;
  by_status: Record<string, number>;
  engagement?: {
    records_count: number;
    by_platform: Record<
      string,
      { posts: number; impressions: number; reach: number; likes: number; comments: number; shares: number; saves: number }
    >;
  };
  recommendations: string[];
}

export interface HealthResponse {
  status: string;
  service: string;
  api_version?: string;
  video_engine?: boolean;
  tagline: string;
  timezone: string;
  now_ist: string;
  scheduler_running: boolean;
  automation_status?: string;
  connectors: {
    linkedin: boolean;
    instagram: boolean;
    linkedin_mode?: string;
    instagram_mode?: string;
    telegram: boolean;
    llm_provider: string;
  };
}

export interface DashboardResponse {
  user?: CreovaUser;
  preferences?: UserPreferences | null;
  automation_settings?: AutomationSettings | null;
  accounts?: ConnectedAccount[];
  connectors?: Record<string, { connected: boolean; mode: string; account?: ConnectedAccount | null }>;
  analytics: AnalyticsSummary;
  schedules: CreovaSchedule[];
  items: CreovaItem[];
  approvals?: ApprovalRequestItem[];
  publishing_logs?: PublishingLogItem[];
  agent_execution_logs?: AgentExecutionLog[];
  calendar_entries?: CalendarEntry[];
  notifications?: NotificationItem[];
  unread_notifications?: number;
  logs: CreovaLog[];
  weekly_plan: Record<string, CreovaItem[]>;
}

const TOKEN_KEY = "creova_auth_token";

export function getAuthToken(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(TOKEN_KEY) || "";
}

export function setAuthToken(token: string) {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

function resolveApiUrl(path: string, directBackend = false): string {
  if (!directBackend || typeof window === "undefined") {
    return path;
  }
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (configured) {
    return `${configured.replace(/\/$/, "")}${path}`;
  }
  const { hostname, port, protocol } = window.location;
  if (port === "3000" && (hostname === "localhost" || hostname === "127.0.0.1")) {
    return `${protocol}//${hostname}:8000${path}`;
  }
  return path;
}

async function apiFetch<T>(path: string, init?: RequestInit & { directBackend?: boolean }): Promise<T> {
  const token = getAuthToken();
  const { directBackend, ...fetchInit } = init || {};
  const url = resolveApiUrl(path, Boolean(directBackend));
  const res = await fetch(url, {
    ...fetchInit,
    headers: {
      ...(fetchInit.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(fetchInit.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    throw new Error(errBody.detail || errBody.error || `Request failed (${res.status})`);
  }
  return res.json();
}

export const creovaApi = {
  health: () => apiFetch<HealthResponse>("/api/health"),
  dashboard: () => apiFetch<DashboardResponse>("/api/dashboard"),
  register: (payload: { email: string; name: string; password: string }) =>
    apiFetch<{ token: string; user: CreovaUser }>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    apiFetch<{ token: string; user: CreovaUser }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getOnboarding: () =>
    apiFetch<{
      user: CreovaUser;
      preferences: UserPreferences | null;
      automation_settings: AutomationSettings | null;
      timezones: string[];
      validation: { valid: boolean; warnings: string[]; review_windows: Record<string, number> } | null;
    }>("/api/onboarding"),
  saveOnboarding: (payload: Record<string, unknown>) =>
    apiFetch<{
      preferences: UserPreferences;
      automation_settings: AutomationSettings;
      validation: { valid: boolean; warnings: string[]; review_windows: Record<string, number> };
    }>("/api/onboarding", { method: "POST", body: JSON.stringify(payload) }),
  setAutomationStatus: (status: "active" | "paused" | "stopped") =>
    apiFetch<{ automation_settings: AutomationSettings }>("/api/automation/status", {
      method: "POST",
      body: JSON.stringify({ status }),
    }),
  connectAccount: (payload: {
    platform: "instagram" | "linkedin";
    connection_mode: "official_api" | "publora" | "sandbox";
    account_name?: string;
    account_handle?: string;
    external_account_id?: string;
    access_token?: string;
  }) => apiFetch("/api/accounts/connect", { method: "POST", body: JSON.stringify(payload) }),
  disconnectAccount: (platform: string) => apiFetch(`/api/accounts/${platform}`, { method: "DELETE" }),
  runWorkflow: (force = true) =>
    apiFetch<{
      workflow_run_id?: string;
      skipped?: boolean;
      reason?: string;
      items?: CreovaItem[];
    }>("/api/workflow/run", { method: "POST", body: JSON.stringify({ force }), directBackend: true }),
  uploadMedia: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<{ filename: string; media_path: string; media_url: string; media_type: string }>("/api/uploads", {
      method: "POST",
      body: form,
    });
  },
  generateMedia: (payload: {
    title: string;
    caption: string;
    platform?: "instagram" | "linkedin";
    media_type?: "image" | "video" | "reel";
    duration_seconds?: number;
    scene_count?: number;
    voiceover_enabled?: boolean;
    voice?: string;
    language?: string;
    music_enabled?: boolean;
    music_mood?: string;
    visual_style?: string;
    use_remote?: boolean;
  }) =>
    apiFetch<{
      filename: string;
      media_path: string;
      media_url: string;
      media_type: string;
      mime_type?: string;
      duration_seconds?: number;
      has_audio?: boolean;
      generator_source: string;
    }>("/api/media/generate", { method: "POST", body: JSON.stringify(payload), directBackend: true }),
  generateItemMedia: (
    itemId: number,
    useRemote = false,
    options?: {
      media_type?: "image" | "video" | "reel";
      duration_seconds?: number;
      voiceover_enabled?: boolean;
      voice?: string;
      language?: string;
      music_enabled?: boolean;
      music_mood?: string;
      visual_style?: string;
    }
  ) =>
    apiFetch<{ item: CreovaItem; media: { filename: string; media_url: string; generator_source: string } }>(
      `/api/items/${itemId}/generate-media?use_remote=${useRemote}`,
      { method: "POST", body: options ? JSON.stringify(options) : undefined, directBackend: true }
    ),
  shareMedia: (payload: {
    platforms: string[];
    title: string;
    caption: string;
    media_path?: string;
    media_url?: string;
    media_type?: string;
    include_video?: boolean;
    duration_seconds?: number;
    voiceover_enabled?: boolean;
    voice?: string;
    language?: string;
    music_enabled?: boolean;
    music_mood?: string;
    visual_style?: string;
    publish_now?: boolean;
    publish_time_local?: string;
  }) =>
    apiFetch<{ results: Array<{ ok: boolean; error?: string; delivery_mode?: string; item?: CreovaItem }> }>(
      "/api/media/share",
      { method: "POST", body: JSON.stringify(payload), directBackend: true }
    ),
  planCampaign: (payload: {
    campaign_topic: string;
    days: number;
    platforms: string[];
    start_date_local?: string;
    ig_publish_time_local: string;
    li_publish_time_local: string;
    timezone_name: string;
    approval_mode: "already_approved" | "require_approval";
    goal_or_context?: string;
    videos_per_week?: number;
    voiceover_enabled?: boolean;
    voice?: string;
    language?: string;
    music_enabled?: boolean;
    music_mood?: string;
    visual_style?: string;
  }) =>
    apiFetch<{
      campaign_run_id: string;
      start_date_local: string;
      days: number;
      platforms: string[];
      items: CreovaItem[];
    }>("/api/campaigns/plan", { method: "POST", body: JSON.stringify(payload), directBackend: true }),
  getBrand: () => apiFetch<{ brand_label: string; has_custom_logo: boolean; logo_url: string }>("/api/brand"),
  setBrandWatermark: (brand_label: string) =>
    apiFetch<{ brand_label: string }>("/api/brand/watermark", {
      method: "POST",
      body: JSON.stringify({ brand_label }),
    }),
  uploadBrandLogo: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<{ has_custom_logo: boolean; logo_url: string }>("/api/brand/logo", {
      method: "POST",
      body: form,
    });
  },
  scheduleMode1: (payload: {
    platforms: string[];
    caption: string;
    frequency: "daily" | "weekly" | "custom";
    publish_time_ist: string;
    days_of_week: string[];
    custom_dates: string[];
    approval_mode: "already_approved" | "require_approval";
    title: string;
    media_path: string;
    media_url: string;
    media_type: string;
  }) => apiFetch("/api/mode1/schedule", { method: "POST", body: JSON.stringify(payload) }),
  queueMode2: (payload: {
    raw_batch_text: string;
    default_platform: string;
    publish_time_ist: string;
    start_date_ist?: string;
    approval_mode: "already_approved" | "require_approval";
  }) => apiFetch("/api/mode2/queue", { method: "POST", body: JSON.stringify(payload) }),
  generateMode3: (payload: {
    topic_or_content: string;
    platforms: string[];
    frequency: "daily" | "weekly" | "custom";
    publish_time_ist: string;
    media_path: string;
    media_url: string;
    include_video?: boolean;
    duration_seconds?: number;
    scene_count?: number;
    voiceover_enabled?: boolean;
    voice?: string;
    language?: string;
    music_enabled?: boolean;
    music_mood?: string;
    visual_style?: string;
  }) =>
    apiFetch<{
      schedule: CreovaSchedule;
      platforms: string[];
      package: {
        title: string;
        instagram_version: string;
        linkedin_version: string;
        hashtags: string[];
        reel_script: string;
      };
      items: CreovaItem[];
    }>("/api/mode3/generate", { method: "POST", body: JSON.stringify(payload), directBackend: true }),
  approveItem: (
    id: number,
    body: {
      caption?: string;
      publish_time_ist?: string;
      scheduled_date_ist?: string;
      timezone_name?: string;
      hashtags?: string[];
      media_path?: string;
      media_url?: string;
      media_type?: string;
    } = {}
  ) => apiFetch<{ item: CreovaItem }>(`/api/items/${id}/approve`, { method: "POST", body: JSON.stringify(body) }),
  rejectItem: (id: number, reason = "Rejected by user during review") =>
    apiFetch<{ item: CreovaItem }>(`/api/items/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  replaceMedia: (id: number, body: { media_path: string; media_url: string; media_type: string }) =>
    apiFetch<{ item: CreovaItem }>(`/api/items/${id}/replace-media`, { method: "POST", body: JSON.stringify(body) }),
  rescheduleItem: (id: number, body: { publish_time_local: string; scheduled_date_local?: string; timezone_name?: string }) =>
    apiFetch<{ item: CreovaItem }>(`/api/items/${id}/reschedule`, { method: "POST", body: JSON.stringify(body) }),
  updateItem: (
    id: number,
    body: { title?: string; caption?: string; publish_status?: string; publish_time_ist?: string; scheduled_date_ist?: string }
  ) => apiFetch<{ item: CreovaItem }>(`/api/items/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteItem: (id: number) => apiFetch(`/api/items/${id}`, { method: "DELETE" }),
  publishNow: (id: number) => apiFetch<{ ok: boolean; error?: string; item?: CreovaItem }>(`/api/items/${id}/publish-now`, { method: "POST" }),
  retryItem: (id: number) => apiFetch<{ ok: boolean; error?: string; item?: CreovaItem }>(`/api/items/${id}/retry`, { method: "POST" }),
  toggleSchedule: (id: number) => apiFetch(`/api/schedules/${id}/toggle`, { method: "PATCH" }),
  runMonitorTick: () => apiFetch<{ checked_at_utc: string; due_count: number; retry_count: number }>("/api/monitor/tick", { method: "POST" }),
  markNotificationRead: (id: number) => apiFetch(`/api/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: () => apiFetch("/api/notifications/read-all", { method: "POST" }),
};
