-- CREOVA Supabase / PostgreSQL Schema
-- Matches the 13 core tables required for production deployment on Supabase PostgreSQL.

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'creator',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_preferences (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    niche TEXT NOT NULL DEFAULT '',
    account_description TEXT NOT NULL DEFAULT '',
    target_audience TEXT NOT NULL DEFAULT '',
    platforms JSONB NOT NULL DEFAULT '["instagram", "linkedin"]'::jsonb,
    content_language TEXT NOT NULL DEFAULT 'English',
    style_tone TEXT NOT NULL DEFAULT 'Educational, clear, and authentic',
    content_formats JSONB NOT NULL DEFAULT '["text", "image", "carousel", "reel"]'::jsonb,
    niche_profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    boundaries_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connected_accounts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    account_name TEXT NOT NULL DEFAULT '',
    account_handle TEXT NOT NULL DEFAULT '',
    external_account_id TEXT NOT NULL DEFAULT '',
    auth_provider TEXT NOT NULL DEFAULT 'sandbox',
    encrypted_access_token TEXT NOT NULL DEFAULT '',
    encrypted_refresh_token TEXT NOT NULL DEFAULT '',
    token_expires_at TIMESTAMPTZ,
    scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
    connection_mode TEXT NOT NULL DEFAULT 'sandbox',
    status TEXT NOT NULL DEFAULT 'disconnected',
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, platform)
);

CREATE TABLE IF NOT EXISTS automation_settings (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    automation_mode TEXT NOT NULL DEFAULT 'approval_required',
    auto_publish_authorized BOOLEAN NOT NULL DEFAULT FALSE,
    authorized_at_utc TIMESTAMPTZ,
    frequency TEXT NOT NULL DEFAULT 'daily',
    days_of_week JSONB NOT NULL DEFAULT '["Mon", "Wed", "Fri"]'::jsonb,
    custom_dates JSONB NOT NULL DEFAULT '[]'::jsonb,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    approval_time_local TEXT NOT NULL DEFAULT '07:00',
    separate_approval_times BOOLEAN NOT NULL DEFAULT FALSE,
    ig_approval_time_local TEXT NOT NULL DEFAULT '07:00',
    li_approval_time_local TEXT NOT NULL DEFAULT '07:00',
    ig_publish_time_local TEXT NOT NULL DEFAULT '09:00',
    li_publish_time_local TEXT NOT NULL DEFAULT '11:00',
    min_review_window_minutes INTEGER NOT NULL DEFAULT 30,
    fallback_rule TEXT NOT NULL DEFAULT 'skip',
    notification_channels JSONB NOT NULL DEFAULT '["in_app"]'::jsonb,
    notification_email TEXT NOT NULL DEFAULT '',
    telegram_chat_id TEXT NOT NULL DEFAULT '',
    automation_status TEXT NOT NULL DEFAULT 'active',
    last_planned_date_local TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS content_calendar (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_date_local TEXT NOT NULL,
    platform TEXT NOT NULL,
    pillar TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL,
    angle TEXT NOT NULL DEFAULT '',
    content_format TEXT NOT NULL DEFAULT 'text',
    trend_source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS generated_posts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    calendar_id BIGINT REFERENCES content_calendar(id) ON DELETE SET NULL,
    schedule_id BIGINT,
    item_id BIGINT,
    platform TEXT NOT NULL,
    content_format TEXT NOT NULL DEFAULT 'text',
    title TEXT NOT NULL,
    hook TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL,
    hashtags JSONB NOT NULL DEFAULT '[]'::jsonb,
    reel_script TEXT NOT NULL DEFAULT '',
    carousel_slides JSONB NOT NULL DEFAULT '[]'::jsonb,
    visual_suggestion TEXT NOT NULL DEFAULT '',
    cta TEXT NOT NULL DEFAULT '',
    quality_score INTEGER NOT NULL DEFAULT 85,
    quality_notes JSONB NOT NULL DEFAULT '[]'::jsonb,
    content_hash TEXT NOT NULL DEFAULT '',
    approval_status TEXT NOT NULL DEFAULT 'pending_approval',
    publish_status TEXT NOT NULL DEFAULT 'pending_approval',
    scheduled_for_utc TIMESTAMPTZ,
    scheduled_for_local TEXT,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    idempotency_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS post_media (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id BIGINT REFERENCES generated_posts(id) ON DELETE CASCADE,
    item_id BIGINT,
    media_type TEXT NOT NULL DEFAULT 'image',
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL DEFAULT '',
    public_url TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id BIGINT REFERENCES generated_posts(id) ON DELETE CASCADE,
    item_id BIGINT NOT NULL,
    platform TEXT NOT NULL,
    planned_publish_utc TIMESTAMPTZ,
    planned_publish_local TEXT,
    approval_deadline_utc TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'pending',
    decision_by TEXT DEFAULT '',
    decision_note TEXT DEFAULT '',
    decided_at_utc TIMESTAMPTZ,
    notified_at_utc TIMESTAMPTZ,
    notification_idempotency_key TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS publishing_queue (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id BIGINT REFERENCES generated_posts(id) ON DELETE SET NULL,
    item_id BIGINT NOT NULL UNIQUE,
    platform TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    scheduled_for_utc TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    next_retry_at_utc TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS publishing_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id BIGINT,
    item_id BIGINT,
    queue_id BIGINT REFERENCES publishing_queue(id) ON DELETE SET NULL,
    platform TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    external_post_id TEXT DEFAULT '',
    delivery_mode TEXT NOT NULL DEFAULT 'sandbox_demo',
    response_summary TEXT DEFAULT '',
    error_message TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS analytics (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id BIGINT,
    item_id BIGINT,
    platform TEXT NOT NULL,
    metric_date TEXT NOT NULL,
    impressions INTEGER NOT NULL DEFAULT 0,
    reach INTEGER NOT NULL DEFAULT 0,
    likes INTEGER NOT NULL DEFAULT 0,
    comments INTEGER NOT NULL DEFAULT 0,
    shares INTEGER NOT NULL DEFAULT 0,
    saves INTEGER NOT NULL DEFAULT 0,
    clicks INTEGER NOT NULL DEFAULT 0,
    engagement_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    source TEXT NOT NULL DEFAULT 'sandbox_estimate',
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notifications (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL DEFAULT 'system',
    channel TEXT NOT NULL DEFAULT 'in_app',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key TEXT UNIQUE,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    delivery_status TEXT NOT NULL DEFAULT 'delivered',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_execution_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workflow_run_id TEXT NOT NULL DEFAULT '',
    agent_name TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'completed',
    summary TEXT NOT NULL,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
