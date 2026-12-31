import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from core.database import Database, db as default_db
from creova.platform_store import PlatformStoreMixin

logger = logging.getLogger(__name__)

_JSON_SCHEDULE_FIELDS = ("platforms", "days_of_week", "custom_dates")
_JSON_ITEM_FIELDS = ("hashtags", "quality_notes", "carousel_slides")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_json_loads(val: Any, default: Any):
    if val is None or val == "":
        return default
    if isinstance(val, (list, dict)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


def _json_dumps(val: Any, default: str = "[]") -> str:
    if val is None:
        return default
    if isinstance(val, str):
        return val
    return json.dumps(val)


class CreovaStore(PlatformStoreMixin):
    """Persistence layer for CREOVA schedules, content queue items, platform tables, and agent logs."""

    def __init__(self, database: Optional[Database] = None):
        self.db = database or default_db

    def _row_to_dict(self, row: Any, json_fields: tuple[str, ...] = ()) -> Optional[dict]:
        if not row:
            return None
        d = dict(row) if self.db.is_sqlite else dict(row)
        for field in json_fields:
            if field in d:
                d[field] = _safe_json_loads(d[field], [])
        return d

    # --- Schedules ---
    def create_schedule(
        self,
        title: str,
        mode: str,
        platforms: list[str],
        frequency: str,
        publish_time_ist: str,
        days_of_week: Optional[list[str]] = None,
        custom_dates: Optional[list[str]] = None,
        approval_mode: str = "already_approved",
        status: str = "active",
        next_run_at_utc: Optional[str] = None,
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                INSERT INTO creova_schedules (
                    title, mode, platforms, frequency, publish_time_ist,
                    days_of_week, custom_dates, approval_mode, status, next_run_at_utc
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """)
            cursor.execute(
                query,
                (
                    title,
                    mode,
                    _json_dumps(platforms),
                    frequency,
                    publish_time_ist,
                    _json_dumps(days_of_week or []),
                    _json_dumps(custom_dates or []),
                    approval_mode,
                    status,
                    next_run_at_utc,
                ),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def get_schedule(self, schedule_id: int) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("SELECT * FROM creova_schedules WHERE id = %s")
            cursor.execute(query, (schedule_id,))
            return self._row_to_dict(cursor.fetchone(), _JSON_SCHEDULE_FIELDS)

    def list_schedules(self, limit: int = 100) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("SELECT * FROM creova_schedules ORDER BY id DESC LIMIT %s")
            cursor.execute(query, (limit,))
            return [
                self._row_to_dict(r, _JSON_SCHEDULE_FIELDS)
                for r in cursor.fetchall()
            ]

    def update_schedule_status(
        self,
        schedule_id: int,
        status: str,
        next_run_at_utc: Optional[str] = None,
    ) -> Optional[dict]:
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                UPDATE creova_schedules
                SET status = %s,
                    next_run_at_utc = COALESCE(%s, next_run_at_utc),
                    updated_at = %s
                WHERE id = %s
            """)
            cursor.execute(query, (status, next_run_at_utc, now_iso, schedule_id))
            if self.db.is_sqlite:
                conn.commit()
        return self.get_schedule(schedule_id)

    # --- Content Items ---
    def create_item(
        self,
        *,
        mode: str,
        title: str,
        platform: str,
        caption: str,
        schedule_id: Optional[int] = None,
        user_id: int = 1,
        media_type: str = "text",
        raw_input: str = "",
        linkedin_version: str = "",
        instagram_version: str = "",
        hashtags: Optional[list[str]] = None,
        reel_script: str = "",
        media_path: str = "",
        media_url: str = "",
        approval_status: str = "approved",
        publish_status: str = "scheduled",
        scheduled_for_utc: Optional[str] = None,
        scheduled_for_ist: Optional[str] = None,
        timezone_name: str = "Asia/Kolkata",
        approval_deadline_utc: Optional[str] = None,
        fallback_rule: str = "skip",
        quality_score: int = 85,
        quality_notes: Optional[list[str]] = None,
        carousel_slides: Optional[list[str]] = None,
        visual_suggestion: str = "",
        cta: str = "",
        delivery_mode: str = "sandbox_demo",
        pillar: str = "",
        queue_position: int = 0,
        max_retries: int = 3,
    ) -> int:
        content_hash = hashlib.sha256((caption or "").strip().encode("utf-8")).hexdigest()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                INSERT INTO creova_items (
                    schedule_id, user_id, mode, title, platform, media_type, raw_input,
                    caption, linkedin_version, instagram_version, hashtags, reel_script,
                    media_path, media_url, approval_status, publish_status,
                    scheduled_for_utc, scheduled_for_ist, timezone, approval_deadline_utc,
                    fallback_rule, quality_score, quality_notes, content_hash,
                    carousel_slides, visual_suggestion, cta, delivery_mode, pillar,
                    queue_position, max_retries
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """)
            cursor.execute(
                query,
                (
                    schedule_id,
                    user_id,
                    mode,
                    title,
                    platform,
                    media_type,
                    raw_input,
                    caption,
                    linkedin_version,
                    instagram_version,
                    _json_dumps(hashtags or []),
                    reel_script,
                    media_path,
                    media_url,
                    approval_status,
                    publish_status,
                    scheduled_for_utc,
                    scheduled_for_ist,
                    timezone_name,
                    approval_deadline_utc,
                    fallback_rule,
                    quality_score,
                    _json_dumps(quality_notes or []),
                    content_hash,
                    _json_dumps(carousel_slides or []),
                    visual_suggestion,
                    cta,
                    delivery_mode,
                    pillar,
                    queue_position,
                    max_retries,
                ),
            )
            if self.db.is_sqlite:
                conn.commit()
            item_id = cursor.lastrowid
        created = self.get_item(item_id)
        if created:
            self.sync_publishing_queue(created)
        return item_id

    def get_item(self, item_id: int) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("SELECT * FROM creova_items WHERE id = %s")
            cursor.execute(query, (item_id,))
            return self._row_to_dict(cursor.fetchone(), _JSON_ITEM_FIELDS)

    def list_items(
        self,
        mode: Optional[str] = None,
        platform: Optional[str] = None,
        publish_status: Optional[str] = None,
        approval_status: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        clauses = []
        params: list[Any] = []
        if mode:
            clauses.append("mode = %s")
            params.append(mode)
        if platform:
            clauses.append("platform = %s")
            params.append(platform)
        if publish_status:
            clauses.append("publish_status = %s")
            params.append(publish_status)
        if approval_status:
            clauses.append("approval_status = %s")
            params.append(approval_status)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM creova_items
            {where}
            ORDER BY COALESCE(scheduled_for_utc, '9999-12-31T23:59:59Z') ASC, id DESC
            LIMIT %s
        """
        params.append(limit)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query(sql), tuple(params))
            return [self._row_to_dict(r, _JSON_ITEM_FIELDS) for r in cursor.fetchall()]

    def update_item(self, item_id: int, **fields: Any) -> Optional[dict]:
        allowed = {
            "title", "platform", "media_type", "caption", "linkedin_version",
            "instagram_version", "hashtags", "reel_script", "media_path", "media_url",
            "approval_status", "publish_status", "scheduled_for_utc", "scheduled_for_ist",
            "timezone", "approval_deadline_utc", "fallback_rule", "quality_score",
            "quality_notes", "carousel_slides", "visual_suggestion", "cta", "delivery_mode",
            "last_error", "retry_count", "next_retry_at_utc",
        }
        updates = []
        params: list[Any] = []
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k in ("hashtags", "quality_notes", "carousel_slides"):
                v = _json_dumps(v)
            updates.append(f"{k} = %s")
            params.append(v)

        if "caption" in fields and fields["caption"] is not None:
            updates.append("content_hash = %s")
            params.append(hashlib.sha256(str(fields["caption"]).strip().encode("utf-8")).hexdigest())

        if not updates:
            return self.get_item(item_id)

        updates.append("updated_at = %s")
        params.append(_utc_now_iso())
        params.append(item_id)

        sql = f"UPDATE creova_items SET {', '.join(updates)} WHERE id = %s"
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query(sql), tuple(params))
            if self.db.is_sqlite:
                conn.commit()
        updated = self.get_item(item_id)
        if updated:
            self.sync_publishing_queue(updated)
        return updated

    def approve_item(
        self,
        item_id: int,
        caption: Optional[str] = None,
        platform: Optional[str] = None,
        scheduled_for_utc: Optional[str] = None,
        scheduled_for_ist: Optional[str] = None,
        hashtags: Optional[list[str]] = None,
        media_path: Optional[str] = None,
        media_url: Optional[str] = None,
        media_type: Optional[str] = None,
        decision_by: str = "user",
        decision_note: str = "",
    ) -> Optional[dict]:
        item = self.get_item(item_id)
        if not item:
            return None

        target_publish_status = "scheduled"
        if item.get("publish_status") == "published":
            target_publish_status = "published"

        approval_req_status = "edited_approved" if caption and caption.strip() != (item.get("caption") or "").strip() else "approved"
        updated = self.update_item(
            item_id,
            caption=caption,
            platform=platform,
            scheduled_for_utc=scheduled_for_utc,
            scheduled_for_ist=scheduled_for_ist,
            hashtags=hashtags,
            media_path=media_path,
            media_url=media_url,
            media_type=media_type,
            approval_status="approved",
            publish_status=target_publish_status,
            last_error="",
        )
        self.decide_approval_by_item(item_id, approval_req_status, decision_by=decision_by, decision_note=decision_note)
        return updated

    def reject_item(self, item_id: int, reason: str = "", decision_by: str = "user") -> Optional[dict]:
        item = self.get_item(item_id)
        if not item:
            return None
        updated = self.update_item(
            item_id,
            approval_status="rejected",
            publish_status="rejected",
            last_error=reason or "Rejected by user",
        )
        self.decide_approval_by_item(item_id, "rejected", decision_by=decision_by, decision_note=reason)
        return updated

    def skip_item(self, item_id: int, reason: str = "Approval deadline passed") -> Optional[dict]:
        item = self.get_item(item_id)
        if not item:
            return None
        updated = self.update_item(
            item_id,
            approval_status="skipped",
            publish_status="skipped",
            last_error=reason,
        )
        self.decide_approval_by_item(item_id, "expired_skipped", decision_by="system", decision_note=reason)
        return updated

    def delete_item(self, item_id: int) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("DELETE FROM creova_items WHERE id = %s"), (item_id,))
            deleted = cursor.rowcount > 0
            if self.db.is_sqlite:
                conn.commit()
            return deleted

    def get_due_items(self, now_utc_iso: Optional[str] = None) -> list[dict]:
        cutoff = now_utc_iso or _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                SELECT * FROM creova_items
                WHERE approval_status = 'approved'
                  AND publish_status IN ('scheduled', 'queued')
                  AND scheduled_for_utc IS NOT NULL
                  AND scheduled_for_utc != ''
                  AND scheduled_for_utc <= %s
                ORDER BY scheduled_for_utc ASC, id ASC
            """)
            cursor.execute(query, (cutoff,))
            return [self._row_to_dict(r, _JSON_ITEM_FIELDS) for r in cursor.fetchall()]

    def get_retryable_items(self, now_utc_iso: Optional[str] = None) -> list[dict]:
        cutoff = now_utc_iso or _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                SELECT * FROM creova_items
                WHERE approval_status = 'approved'
                  AND publish_status = 'failed'
                  AND retry_count < max_retries
                  AND (external_post_id IS NULL OR external_post_id = '')
                  AND next_retry_at_utc IS NOT NULL
                  AND next_retry_at_utc <= %s
                ORDER BY next_retry_at_utc ASC, id ASC
            """)
            cursor.execute(query, (cutoff,))
            return [self._row_to_dict(r, _JSON_ITEM_FIELDS) for r in cursor.fetchall()]

    def claim_item_for_publishing(self, item_id: int, idempotency_key: str) -> Optional[dict]:
        """Atomically transition an approved item to 'publishing' so concurrent runners cannot double-post."""
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if self.db.is_sqlite:
                cursor.execute("BEGIN IMMEDIATE")
            try:
                query = self.db._prep_query("""
                    UPDATE creova_items
                    SET publish_status = 'publishing',
                        idempotency_key = COALESCE(idempotency_key, %s),
                        last_error = NULL,
                        updated_at = %s
                    WHERE id = %s
                      AND approval_status = 'approved'
                      AND publish_status IN ('scheduled', 'queued', 'failed')
                      AND (external_post_id IS NULL OR external_post_id = '')
                """)
                cursor.execute(query, (idempotency_key, now_iso, item_id))
                claimed = cursor.rowcount == 1
                if self.db.is_sqlite:
                    conn.commit()
            except Exception:
                if self.db.is_sqlite:
                    conn.rollback()
                raise
        return self.get_item(item_id) if claimed else None

    def mark_item_result(
        self,
        item_id: int,
        publish_status: str,
        external_post_id: Optional[str] = None,
        last_error: Optional[str] = None,
        retry_count: Optional[int] = None,
        next_retry_at_utc: Optional[str] = None,
        published_at_utc: Optional[str] = None,
        delivery_mode: Optional[str] = None,
    ) -> Optional[dict]:
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                UPDATE creova_items
                SET publish_status = %s,
                    external_post_id = COALESCE(%s, external_post_id),
                    last_error = %s,
                    retry_count = COALESCE(%s, retry_count),
                    next_retry_at_utc = %s,
                    published_at_utc = COALESCE(%s, published_at_utc),
                    delivery_mode = COALESCE(%s, delivery_mode),
                    updated_at = %s
                WHERE id = %s
            """)
            cursor.execute(
                query,
                (
                    publish_status,
                    external_post_id,
                    last_error,
                    retry_count,
                    next_retry_at_utc,
                    published_at_utc,
                    delivery_mode,
                    now_iso,
                    item_id,
                ),
            )
            if self.db.is_sqlite:
                conn.commit()
        updated = self.get_item(item_id)
        if updated:
            self.sync_publishing_queue(updated)
        return updated

    # --- Logs & Notifications ---
    def add_log(
        self,
        agent_name: str,
        message: str,
        level: str = "info",
        item_id: Optional[int] = None,
        schedule_id: Optional[int] = None,
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("""
                INSERT INTO creova_logs (item_id, schedule_id, agent_name, level, message)
                VALUES (%s, %s, %s, %s, %s)
            """)
            cursor.execute(query, (item_id, schedule_id, agent_name, level, message))
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_logs(self, limit: int = 50) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query("SELECT * FROM creova_logs ORDER BY id DESC LIMIT %s")
            cursor.execute(query, (limit,))
            return [dict(r) for r in cursor.fetchall()]
