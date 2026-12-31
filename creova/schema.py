import logging

logger = logging.getLogger(__name__)


SQLITE_PLATFORM_DDL = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'creator',
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS user_preferences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        niche TEXT NOT NULL DEFAULT '',
        account_description TEXT NOT NULL DEFAULT '',
        target_audience TEXT NOT NULL DEFAULT '',
        platforms TEXT NOT NULL DEFAULT '["instagram", "linkedin"]',
        content_language TEXT NOT NULL DEFAULT 'English',
        style_tone TEXT NOT NULL DEFAULT 'Educational, clear, and authentic',
        content_formats TEXT NOT NULL DEFAULT '["text", "image", "carousel", "reel"]',
        niche_profile_json TEXT NOT NULL DEFAULT '{}',
        boundaries_json TEXT NOT NULL DEFAULT '[]',
        onboarding_completed INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS connected_accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        platform TEXT NOT NULL,
        account_name TEXT NOT NULL DEFAULT '',
        account_handle TEXT NOT NULL DEFAULT '',
        external_account_id TEXT NOT NULL DEFAULT '',
        auth_provider TEXT NOT NULL DEFAULT 'sandbox',
        encrypted_access_token TEXT NOT NULL DEFAULT '',
        encrypted_refresh_token TEXT NOT NULL DEFAULT '',
        token_expires_at TEXT,
        scopes TEXT NOT NULL DEFAULT '[]',
        connection_mode TEXT NOT NULL DEFAULT 'sandbox',
        status TEXT NOT NULL DEFAULT 'disconnected',
        last_verified_at TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, platform)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS automation_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        automation_mode TEXT NOT NULL DEFAULT 'approval_required',
        auto_publish_authorized INTEGER NOT NULL DEFAULT 0,
        authorized_at_utc TEXT,
        frequency TEXT NOT NULL DEFAULT 'daily',
        days_of_week TEXT NOT NULL DEFAULT '["Mon", "Wed", "Fri"]',
        custom_dates TEXT NOT NULL DEFAULT '[]',
        timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
        approval_time_local TEXT NOT NULL DEFAULT '07:00',
        separate_approval_times INTEGER NOT NULL DEFAULT 0,
        ig_approval_time_local TEXT NOT NULL DEFAULT '07:00',
        li_approval_time_local TEXT NOT NULL DEFAULT '07:00',
        ig_publish_time_local TEXT NOT NULL DEFAULT '09:00',
        li_publish_time_local TEXT NOT NULL DEFAULT '11:00',
        min_review_window_minutes INTEGER NOT NULL DEFAULT 30,
        fallback_rule TEXT NOT NULL DEFAULT 'skip',
        notification_channels TEXT NOT NULL DEFAULT '["in_app"]',
        notification_email TEXT NOT NULL DEFAULT '',
        telegram_chat_id TEXT NOT NULL DEFAULT '',
        automation_status TEXT NOT NULL DEFAULT 'active',
        last_planned_date_local TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS content_calendar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        plan_date_local TEXT NOT NULL,
        platform TEXT NOT NULL,
        pillar TEXT NOT NULL DEFAULT '',
        topic TEXT NOT NULL,
        angle TEXT NOT NULL DEFAULT '',
        content_format TEXT NOT NULL DEFAULT 'text',
        trend_source TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'planned',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS generated_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        calendar_id INTEGER,
        schedule_id INTEGER,
        item_id INTEGER,
        platform TEXT NOT NULL,
        content_format TEXT NOT NULL DEFAULT 'text',
        title TEXT NOT NULL,
        hook TEXT NOT NULL DEFAULT '',
        caption TEXT NOT NULL,
        hashtags TEXT NOT NULL DEFAULT '[]',
        reel_script TEXT NOT NULL DEFAULT '',
        carousel_slides TEXT NOT NULL DEFAULT '[]',
        visual_suggestion TEXT NOT NULL DEFAULT '',
        cta TEXT NOT NULL DEFAULT '',
        quality_score INTEGER NOT NULL DEFAULT 85,
        quality_notes TEXT NOT NULL DEFAULT '[]',
        content_hash TEXT NOT NULL DEFAULT '',
        approval_status TEXT NOT NULL DEFAULT 'pending_approval',
        publish_status TEXT NOT NULL DEFAULT 'pending_approval',
        scheduled_for_utc TEXT,
        scheduled_for_local TEXT,
        timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
        idempotency_key TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS post_media (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        post_id INTEGER,
        item_id INTEGER,
        media_type TEXT NOT NULL DEFAULT 'image',
        filename TEXT NOT NULL,
        storage_path TEXT NOT NULL DEFAULT '',
        public_url TEXT NOT NULL DEFAULT '',
        mime_type TEXT NOT NULL DEFAULT '',
        size_bytes INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS approval_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        post_id INTEGER,
        item_id INTEGER NOT NULL,
        platform TEXT NOT NULL,
        planned_publish_utc TEXT,
        planned_publish_local TEXT,
        approval_deadline_utc TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        decision_by TEXT DEFAULT '',
        decision_note TEXT DEFAULT '',
        decided_at_utc TEXT,
        notified_at_utc TEXT,
        notification_idempotency_key TEXT UNIQUE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS publishing_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        post_id INTEGER,
        item_id INTEGER NOT NULL UNIQUE,
        platform TEXT NOT NULL,
        idempotency_key TEXT NOT NULL,
        scheduled_for_utc TEXT,
        status TEXT NOT NULL DEFAULT 'queued',
        attempts INTEGER NOT NULL DEFAULT 0,
        max_retries INTEGER NOT NULL DEFAULT 3,
        next_retry_at_utc TEXT,
        last_error TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS publishing_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        post_id INTEGER,
        item_id INTEGER,
        queue_id INTEGER,
        platform TEXT NOT NULL,
        action TEXT NOT NULL,
        status TEXT NOT NULL,
        external_post_id TEXT DEFAULT '',
        delivery_mode TEXT NOT NULL DEFAULT 'sandbox_demo',
        response_summary TEXT DEFAULT '',
        error_message TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS analytics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        post_id INTEGER,
        item_id INTEGER,
        platform TEXT NOT NULL,
        metric_date TEXT NOT NULL,
        impressions INTEGER NOT NULL DEFAULT 0,
        reach INTEGER NOT NULL DEFAULT 0,
        likes INTEGER NOT NULL DEFAULT 0,
        comments INTEGER NOT NULL DEFAULT 0,
        shares INTEGER NOT NULL DEFAULT 0,
        saves INTEGER NOT NULL DEFAULT 0,
        clicks INTEGER NOT NULL DEFAULT 0,
        engagement_rate REAL NOT NULL DEFAULT 0.0,
        source TEXT NOT NULL DEFAULT 'sandbox_estimate',
        collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        category TEXT NOT NULL DEFAULT 'system',
        channel TEXT NOT NULL DEFAULT 'in_app',
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        payload_json TEXT NOT NULL DEFAULT '{}',
        idempotency_key TEXT UNIQUE,
        is_read INTEGER NOT NULL DEFAULT 0,
        delivery_status TEXT NOT NULL DEFAULT 'delivered',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS agent_execution_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 1,
        workflow_run_id TEXT NOT NULL DEFAULT '',
        agent_name TEXT NOT NULL,
        stage TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'completed',
        summary TEXT NOT NULL,
        details_json TEXT NOT NULL DEFAULT '{}',
        duration_ms INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
]

CREOVA_ITEMS_EXTRA_COLUMNS = [
    ("user_id", "INTEGER DEFAULT 1"),
    ("timezone", "TEXT DEFAULT 'Asia/Kolkata'"),
    ("approval_deadline_utc", "TEXT"),
    ("fallback_rule", "TEXT DEFAULT 'skip'"),
    ("quality_score", "INTEGER DEFAULT 85"),
    ("quality_notes", "TEXT DEFAULT '[]'"),
    ("content_hash", "TEXT DEFAULT ''"),
    ("carousel_slides", "TEXT DEFAULT '[]'"),
    ("visual_suggestion", "TEXT DEFAULT ''"),
    ("cta", "TEXT DEFAULT ''"),
    ("delivery_mode", "TEXT DEFAULT 'sandbox_demo'"),
    ("pillar", "TEXT DEFAULT ''"),
]


def init_platform_schema(cursor, is_sqlite: bool = True):
    """Create CREOVA's relational platform tables and safe column migrations."""
    if is_sqlite:
        for ddl in SQLITE_PLATFORM_DDL:
            cursor.execute(ddl)
        for col_name, col_type in CREOVA_ITEMS_EXTRA_COLUMNS:
            try:
                cursor.execute(f"ALTER TABLE creova_items ADD COLUMN {col_name} {col_type}")
            except Exception:
                pass
    else:
        # MySQL fallback compatibility for existing deployments
        for ddl in SQLITE_PLATFORM_DDL:
            mysql_ddl = (
                ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "INT AUTO_INCREMENT PRIMARY KEY")
                .replace("TEXT NOT NULL UNIQUE", "VARCHAR(255) NOT NULL UNIQUE")
                .replace("UNIQUE(user_id, platform)", "UNIQUE KEY uniq_user_platform (user_id, platform)")
                .replace("TEXT UNIQUE", "VARCHAR(255) UNIQUE")
                .replace("INTEGER NOT NULL UNIQUE", "INT NOT NULL UNIQUE")
                .replace("INTEGER NOT NULL DEFAULT", "INT NOT NULL DEFAULT")
                .replace("INTEGER DEFAULT", "INT DEFAULT")
                .replace("INTEGER,", "INT,")
                .replace("INTEGER\n", "INT\n")
                .replace("REAL NOT NULL DEFAULT", "DOUBLE NOT NULL DEFAULT")
            )
            try:
                cursor.execute(mysql_ddl)
            except Exception as e:
                logger.debug(f"MySQL schema note: {e}")
        for col_name, col_type in CREOVA_ITEMS_EXTRA_COLUMNS:
            mysql_col = col_type.replace("INTEGER", "INT").replace("TEXT DEFAULT ''", "VARCHAR(255) DEFAULT ''")
            if mysql_col.startswith("TEXT"):
                mysql_col = "TEXT"
            try:
                cursor.execute(f"ALTER TABLE creova_items ADD COLUMN {col_name} {mysql_col}")
            except Exception:
                pass
