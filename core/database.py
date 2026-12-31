import os
import hashlib
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
import pymysql
import pymysql.cursors
from typing import Optional, Any
from .config import config

logger = logging.getLogger(__name__)


class Database:
    def __init__(self):
        self.is_sqlite = (config.DB_TYPE == "sqlite")
        self.init_db()

    def _open_connection(self):
        """Open a raw MySQL or SQLite database connection."""
        if self.is_sqlite:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(config.SQLITE_PATH), timeout=20)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=20000;")
            return conn
        else:
            try:
                return pymysql.connect(
                    host=config.DB_HOST,
                    port=config.DB_PORT,
                    user=config.DB_USER,
                    password=config.DB_PASSWORD,
                    database=config.DB_NAME,
                    charset="utf8mb4",
                    cursorclass=pymysql.cursors.DictCursor,
                    autocommit=True
                )
            except Exception as e:
                logger.warning(f"MySQL unavailable ({e}). Falling back to SQLite.")
                self.is_sqlite = True
                return self._open_connection()

    def get_connection(self):
        """Return a context manager that guarantees the DB connection is closed on exit."""
        return closing(self._open_connection())

    def init_db(self):
        """Initialize database tables and idempotency columns."""
        if not self.is_sqlite:
            try:
                temp_conn = pymysql.connect(
                    host=config.DB_HOST,
                    port=config.DB_PORT,
                    user=config.DB_USER,
                    password=config.DB_PASSWORD,
                    charset="utf8mb4"
                )
                with temp_conn.cursor() as cursor:
                    cursor.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                    )
                temp_conn.close()
            except Exception as e:
                logger.warning(f"Notice connecting to MySQL root server: {e}. Switching to SQLite.")
                self.is_sqlite = True

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                if self.is_sqlite:
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS posts (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            topic TEXT NOT NULL,
                            hook_formula TEXT,
                            draft_text TEXT NOT NULL,
                            image_url TEXT,
                            status TEXT DEFAULT 'pending_approval',
                            scheduled_time TEXT,
                            post_urn TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS connections (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            person_name TEXT NOT NULL,
                            title TEXT,
                            company TEXT,
                            profile_url TEXT NOT NULL UNIQUE,
                            why_relevant TEXT,
                            customized_note TEXT NOT NULL,
                            status TEXT DEFAULT 'recommended',
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS trends (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            source TEXT,
                            title TEXT NOT NULL,
                            url TEXT UNIQUE,
                            summary TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS processed_telegram_updates (
                            update_id INTEGER PRIMARY KEY,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS bot_state (
                            key_name TEXT PRIMARY KEY,
                            value_text TEXT,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_schedules (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            title TEXT NOT NULL,
                            mode TEXT NOT NULL,
                            platforms TEXT NOT NULL,
                            frequency TEXT NOT NULL,
                            publish_time_ist TEXT NOT NULL,
                            days_of_week TEXT DEFAULT '[]',
                            custom_dates TEXT DEFAULT '[]',
                            approval_mode TEXT NOT NULL DEFAULT 'already_approved',
                            status TEXT NOT NULL DEFAULT 'active',
                            next_run_at_utc TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_items (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            schedule_id INTEGER,
                            mode TEXT NOT NULL,
                            title TEXT NOT NULL,
                            platform TEXT NOT NULL,
                            media_type TEXT NOT NULL DEFAULT 'text',
                            raw_input TEXT DEFAULT '',
                            caption TEXT NOT NULL,
                            linkedin_version TEXT DEFAULT '',
                            instagram_version TEXT DEFAULT '',
                            hashtags TEXT DEFAULT '[]',
                            reel_script TEXT DEFAULT '',
                            media_path TEXT DEFAULT '',
                            media_url TEXT DEFAULT '',
                            approval_status TEXT NOT NULL DEFAULT 'approved',
                            publish_status TEXT NOT NULL DEFAULT 'scheduled',
                            scheduled_for_utc TEXT,
                            scheduled_for_ist TEXT,
                            queue_position INTEGER DEFAULT 0,
                            idempotency_key TEXT,
                            external_post_id TEXT,
                            retry_count INTEGER DEFAULT 0,
                            max_retries INTEGER DEFAULT 3,
                            next_retry_at_utc TEXT,
                            last_error TEXT,
                            published_at_utc TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_logs (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            item_id INTEGER,
                            schedule_id INTEGER,
                            agent_name TEXT NOT NULL,
                            level TEXT NOT NULL DEFAULT 'info',
                            message TEXT NOT NULL,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                    """)
                    conn.commit()
                    logger.info("SQLite database initialized successfully.")
                else:
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS posts (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            topic VARCHAR(500) NOT NULL,
                            hook_formula VARCHAR(100),
                            draft_text TEXT NOT NULL,
                            image_url VARCHAR(500),
                            status VARCHAR(50) DEFAULT 'pending_approval',
                            scheduled_time VARCHAR(50),
                            post_urn VARCHAR(255),
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS connections (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            person_name VARCHAR(255) NOT NULL,
                            title VARCHAR(255),
                            company VARCHAR(255),
                            profile_url VARCHAR(500) NOT NULL UNIQUE,
                            why_relevant TEXT,
                            customized_note VARCHAR(500) NOT NULL,
                            status VARCHAR(50) DEFAULT 'recommended',
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS trends (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            source VARCHAR(100),
                            title VARCHAR(500) NOT NULL,
                            url VARCHAR(500) UNIQUE,
                            summary TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS processed_telegram_updates (
                            update_id BIGINT PRIMARY KEY,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS bot_state (
                            key_name VARCHAR(100) PRIMARY KEY,
                            value_text TEXT,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_schedules (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            title VARCHAR(255) NOT NULL,
                            mode VARCHAR(50) NOT NULL,
                            platforms TEXT NOT NULL,
                            frequency VARCHAR(50) NOT NULL,
                            publish_time_ist VARCHAR(16) NOT NULL,
                            days_of_week TEXT,
                            custom_dates TEXT,
                            approval_mode VARCHAR(50) NOT NULL DEFAULT 'already_approved',
                            status VARCHAR(50) NOT NULL DEFAULT 'active',
                            next_run_at_utc VARCHAR(64),
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_items (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            schedule_id INT,
                            mode VARCHAR(50) NOT NULL,
                            title VARCHAR(255) NOT NULL,
                            platform VARCHAR(50) NOT NULL,
                            media_type VARCHAR(50) NOT NULL DEFAULT 'text',
                            raw_input TEXT,
                            caption TEXT NOT NULL,
                            linkedin_version TEXT,
                            instagram_version TEXT,
                            hashtags TEXT,
                            reel_script TEXT,
                            media_path VARCHAR(500),
                            media_url VARCHAR(500),
                            approval_status VARCHAR(50) NOT NULL DEFAULT 'approved',
                            publish_status VARCHAR(50) NOT NULL DEFAULT 'scheduled',
                            scheduled_for_utc VARCHAR(64),
                            scheduled_for_ist VARCHAR(64),
                            queue_position INT DEFAULT 0,
                            idempotency_key VARCHAR(128),
                            external_post_id VARCHAR(255),
                            retry_count INT DEFAULT 0,
                            max_retries INT DEFAULT 3,
                            next_retry_at_utc VARCHAR(64),
                            last_error TEXT,
                            published_at_utc VARCHAR(64),
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS creova_logs (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            item_id INT,
                            schedule_id INT,
                            agent_name VARCHAR(100) NOT NULL,
                            level VARCHAR(32) NOT NULL DEFAULT 'info',
                            message TEXT NOT NULL,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """)
                    logger.info("MySQL database initialized successfully.")

                cols_to_add = [
                    ("media_bytes", "BLOB" if self.is_sqlite else "LONGBLOB"),
                    ("media_filename", "TEXT" if self.is_sqlite else "VARCHAR(255)"),
                    ("media_mime", "TEXT" if self.is_sqlite else "VARCHAR(100)"),
                    ("idempotency_key", "TEXT" if self.is_sqlite else "VARCHAR(128)"),
                    ("publishing_started_at", "TEXT" if self.is_sqlite else "VARCHAR(64)"),
                    ("last_error", "TEXT"),
                    ("content_hash", "TEXT" if self.is_sqlite else "VARCHAR(64)"),
                    ("ig_status", "TEXT" if self.is_sqlite else "VARCHAR(50)"),
                    ("ig_post_urn", "TEXT" if self.is_sqlite else "VARCHAR(255)"),
                    ("ig_idempotency_key", "TEXT" if self.is_sqlite else "VARCHAR(128)"),
                ]
                for col_name, col_type in cols_to_add:
                    try:
                        cursor.execute(f"ALTER TABLE posts ADD COLUMN {col_name} {col_type}")
                    except Exception:
                        pass
                from creova.schema import init_platform_schema
                init_platform_schema(cursor, is_sqlite=self.is_sqlite)
                if self.is_sqlite:
                    conn.commit()
        except Exception as e:
            logger.error(f"Failed to initialize database tables: {e}")
            raise

    def _prep_query(self, query: str) -> str:
        return query.replace("%s", "?") if self.is_sqlite else query

    @staticmethod
    def compute_content_hash(draft_text: str) -> str:
        return hashlib.sha256((draft_text or "").strip().encode("utf-8")).hexdigest()

    # --- Post Operations ---
    def save_post_draft(self, topic: str, hook_formula: str, draft_text: str, image_url: Optional[str] = None) -> int:
        content_hash = self.compute_content_hash(draft_text)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                INSERT INTO posts (topic, hook_formula, draft_text, image_url, status, content_hash)
                VALUES (%s, %s, %s, %s, 'pending_approval', %s)
            """)
            cursor.execute(query, (topic, hook_formula, draft_text, image_url, content_hash))
            if self.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def find_post_by_content_hash(self, draft_text: str) -> Optional[dict]:
        content_hash = self.compute_content_hash(draft_text)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("SELECT * FROM posts WHERE content_hash = %s ORDER BY id DESC LIMIT 1")
            cursor.execute(query, (content_hash,))
            row = cursor.fetchone()
            return dict(row) if (row and self.is_sqlite) else row

    def claim_post_for_publishing(self, post_id: int, idempotency_key: str) -> Optional[dict]:
        """Atomically transition a post to 'publishing'. Returns post dict ONLY for the single winning caller."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if self.is_sqlite:
                cursor.execute("BEGIN IMMEDIATE")
            try:
                query = self._prep_query("""
                    UPDATE posts
                    SET status = 'publishing',
                        idempotency_key = COALESCE(idempotency_key, %s),
                        publishing_started_at = %s,
                        last_error = NULL
                    WHERE id = %s
                      AND status IN ('pending_approval', 'draft', 'failed')
                      AND (post_urn IS NULL OR post_urn = '')
                """)
                cursor.execute(query, (idempotency_key, now_iso, post_id))
                claimed = (cursor.rowcount == 1)
                if self.is_sqlite:
                    conn.commit()
            except Exception:
                if self.is_sqlite:
                    conn.rollback()
                raise

        return self.get_post(post_id) if claimed else None

    def mark_post_publish_result(
        self,
        post_id: int,
        status: str,
        scheduled_time: Optional[str] = None,
        post_urn: Optional[str] = None,
        last_error: Optional[str] = None,
    ):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                UPDATE posts
                SET status = %s,
                    scheduled_time = COALESCE(%s, scheduled_time),
                    post_urn = COALESCE(%s, post_urn),
                    last_error = %s
                WHERE id = %s
            """)
            cursor.execute(query, (status, scheduled_time, post_urn, last_error, post_id))
            if self.is_sqlite:
                conn.commit()

    def claim_post_for_instagram(self, post_id: int, idempotency_key: str) -> Optional[dict]:
        """Atomically claim a post for Instagram publishing. Returns post dict ONLY to the winning caller."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if self.is_sqlite:
                cursor.execute("BEGIN IMMEDIATE")
            try:
                query = self._prep_query("""
                    UPDATE posts
                    SET ig_status = 'publishing',
                        ig_idempotency_key = COALESCE(ig_idempotency_key, %s),
                        last_error = NULL
                    WHERE id = %s
                      AND (ig_status IS NULL OR ig_status IN ('', 'pending', 'failed'))
                      AND (ig_post_urn IS NULL OR ig_post_urn = '')
                """)
                cursor.execute(query, (idempotency_key, post_id))
                claimed = (cursor.rowcount == 1)
                if self.is_sqlite:
                    conn.commit()
            except Exception:
                if self.is_sqlite:
                    conn.rollback()
                raise

        return self.get_post(post_id) if claimed else None

    def mark_instagram_publish_result(
        self,
        post_id: int,
        ig_status: str,
        ig_post_urn: Optional[str] = None,
        last_error: Optional[str] = None,
    ):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                UPDATE posts
                SET ig_status = %s,
                    ig_post_urn = COALESCE(%s, ig_post_urn),
                    last_error = %s
                WHERE id = %s
            """)
            cursor.execute(query, (ig_status, ig_post_urn, last_error, post_id))
            if self.is_sqlite:
                conn.commit()

    def update_post_status(self, post_id: int, status: str, scheduled_time: Optional[str] = None, post_urn: Optional[str] = None):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                UPDATE posts
                SET status = %s,
                    scheduled_time = COALESCE(%s, scheduled_time),
                    post_urn = COALESCE(%s, post_urn)
                WHERE id = %s
            """)
            cursor.execute(query, (status, scheduled_time, post_urn, post_id))
            if self.is_sqlite:
                conn.commit()

    def get_post(self, post_id: int) -> Optional[dict]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("SELECT * FROM posts WHERE id = %s")
            cursor.execute(query, (post_id,))
            row = cursor.fetchone()
            return dict(row) if (row and self.is_sqlite) else row

    def get_latest_pending_post(self) -> Optional[dict]:
        """Fetch the most recent post draft awaiting approval."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM posts WHERE status = 'pending_approval' ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
            return dict(row) if (row and self.is_sqlite) else row

    def get_latest_post(self) -> Optional[dict]:
        """Fetch the most recent post draft regardless of status."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
            return dict(row) if (row and self.is_sqlite) else row

    def update_post_image(self, post_id: int, image_url: str):
        """Update the image attached to a post."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("UPDATE posts SET image_url = %s WHERE id = %s")
            cursor.execute(query, (image_url, post_id))
            if self.is_sqlite:
                conn.commit()

    def save_post_media_blob(self, post_id: int, data: bytes, filename: str, mime_type: str = "image/gif"):
        """Save raw binary media into the database to lock quality and survive restarts."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                UPDATE posts
                SET media_bytes = %s, media_filename = %s, media_mime = %s
                WHERE id = %s
            """)
            cursor.execute(query, (data, filename, mime_type, post_id))
            if self.is_sqlite:
                conn.commit()
            logger.info(f"Saved {len(data)} bytes of {mime_type} into DB for Post #{post_id}")

    def get_post_media_blob(self, post_id: int) -> Optional[dict]:
        """Retrieve raw binary media for a post directly from the database."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("""
                SELECT media_bytes, media_filename, media_mime
                FROM posts
                WHERE id = %s
            """)
            cursor.execute(query, (post_id,))
            row = cursor.fetchone()
            if not row:
                return None
            res = dict(row) if self.is_sqlite else row
            if not res.get("media_bytes"):
                return None
            return res

    # --- Telegram Deduplication & State ---
    def claim_telegram_update(self, update_id: int) -> bool:
        """Atomically claim a Telegram update_id. Returns False if already processed."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if self.is_sqlite:
                cursor.execute(
                    "INSERT OR IGNORE INTO processed_telegram_updates (update_id) VALUES (?)",
                    (update_id,),
                )
                claimed = (cursor.rowcount == 1)
                conn.commit()
                return claimed
            else:
                cursor.execute(
                    "INSERT IGNORE INTO processed_telegram_updates (update_id) VALUES (%s)",
                    (update_id,),
                )
                return cursor.rowcount == 1

    def get_bot_state(self, key_name: str) -> Optional[str]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("SELECT value_text FROM bot_state WHERE key_name = %s")
            cursor.execute(query, (key_name,))
            row = cursor.fetchone()
            if not row:
                return None
            return row["value_text"] if isinstance(row, dict) else row["value_text"]

    def set_bot_state(self, key_name: str, value_text: str):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if self.is_sqlite:
                cursor.execute(
                    """
                    INSERT INTO bot_state (key_name, value_text)
                    VALUES (?, ?)
                    ON CONFLICT(key_name) DO UPDATE SET
                        value_text = excluded.value_text,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (key_name, value_text),
                )
                conn.commit()
            else:
                cursor.execute(
                    """
                    INSERT INTO bot_state (key_name, value_text)
                    VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE value_text = VALUES(value_text)
                    """,
                    (key_name, value_text),
                )

    # --- Connection Operations ---
    def save_connection_lead(self, person_name: str, title: str, company: str,
                             profile_url: str, why_relevant: str, customized_note: str) -> Optional[int]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                query = self._prep_query("""
                    INSERT INTO connections (person_name, title, company, profile_url, why_relevant, customized_note)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """)
                cursor.execute(query, (person_name, title, company, profile_url, why_relevant, customized_note))
                if self.is_sqlite:
                    conn.commit()
                return cursor.lastrowid
            except (pymysql.IntegrityError, sqlite3.IntegrityError):
                return None

    def get_pending_connections(self, limit: int = 5) -> list[dict]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = self._prep_query("SELECT * FROM connections WHERE status = 'recommended' ORDER BY id DESC LIMIT %s")
            cursor.execute(query, (limit,))
            rows = cursor.fetchall()
            return [dict(r) for r in rows] if self.is_sqlite else rows

    # --- Trend Operations ---
    def save_trend(self, source: str, title: str, url: str, summary: str):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                query = self._prep_query("""
                    INSERT INTO trends (source, title, url, summary)
                    VALUES (%s, %s, %s, %s)
                """)
                cursor.execute(query, (source, title, url, summary))
                if self.is_sqlite:
                    conn.commit()
            except (pymysql.IntegrityError, sqlite3.IntegrityError):
                pass


db = Database()