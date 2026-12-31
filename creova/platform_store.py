import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from creova.security import decrypt_token, encrypt_token, hash_password, mask_secret, verify_password

logger = logging.getLogger(__name__)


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


class PlatformStoreMixin:
    """Data-access methods for users, preferences, OAuth accounts, automation settings,
    approvals, queue/logs, analytics, notifications, and agent execution logs."""

    # --- Users ---
    def create_user(self, email: str, name: str, password: str, role: str = "creator") -> dict:
        clean_email = email.strip().lower()
        pw_hash = hash_password(password)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            query = self.db._prep_query(
                "INSERT INTO users (email, name, password_hash, role) VALUES (%s, %s, %s, %s)"
            )
            cursor.execute(query, (clean_email, name.strip(), pw_hash, role))
            if self.db.is_sqlite:
                conn.commit()
            user_id = cursor.lastrowid
        return self.get_user_by_id(user_id)

    def get_user_by_email(self, email: str) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT * FROM users WHERE email = %s"), (email.strip().lower(),))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT * FROM users WHERE id = %s"), (user_id,))
            row = cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d.pop("password_hash", None)
            return d

    def authenticate_user(self, email: str, password: str) -> Optional[dict]:
        user = self.get_user_by_email(email)
        if not user or not verify_password(password, user.get("password_hash", "")):
            return None
        user.pop("password_hash", None)
        return user

    def ensure_default_user(self) -> dict:
        existing = self.get_user_by_id(1)
        if existing:
            return existing
        demo_email = "creator@creova.ai"
        by_email = self.get_user_by_email(demo_email)
        if by_email:
            by_email.pop("password_hash", None)
            return by_email
        return self.create_user(demo_email, "CREOVA Creator", "creova-demo-2026", role="creator")

    # --- User Preferences ---
    def get_preferences(self, user_id: int) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT * FROM user_preferences WHERE user_id = %s"), (user_id,))
            row = cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d["platforms"] = _safe_json_loads(d.get("platforms"), ["instagram", "linkedin"])
            d["content_formats"] = _safe_json_loads(d.get("content_formats"), ["text", "image", "carousel", "reel"])
            d["niche_profile_json"] = _safe_json_loads(d.get("niche_profile_json"), {})
            d["boundaries_json"] = _safe_json_loads(d.get("boundaries_json"), [])
            d["onboarding_completed"] = bool(d.get("onboarding_completed"))
            return d

    def upsert_preferences(self, user_id: int, data: dict[str, Any]) -> dict:
        existing = self.get_preferences(user_id)
        merged = {
            "niche": data.get("niche", existing["niche"] if existing else ""),
            "account_description": data.get("account_description", existing["account_description"] if existing else ""),
            "target_audience": data.get("target_audience", existing["target_audience"] if existing else ""),
            "platforms": _json_dumps(data.get("platforms", existing["platforms"] if existing else ["instagram", "linkedin"])),
            "content_language": data.get("content_language", existing["content_language"] if existing else "English"),
            "style_tone": data.get("style_tone", existing["style_tone"] if existing else "Educational, clear, and authentic"),
            "content_formats": _json_dumps(data.get("content_formats", existing["content_formats"] if existing else ["text", "image", "carousel", "reel"])),
            "niche_profile_json": _json_dumps(data.get("niche_profile_json", existing["niche_profile_json"] if existing else {}), "{}"),
            "boundaries_json": _json_dumps(data.get("boundaries_json", existing["boundaries_json"] if existing else [])),
            "onboarding_completed": 1 if data.get("onboarding_completed", existing["onboarding_completed"] if existing else True) else 0,
        }
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if existing:
                sql = self.db._prep_query("""
                    UPDATE user_preferences
                    SET niche=%s, account_description=%s, target_audience=%s, platforms=%s,
                        content_language=%s, style_tone=%s, content_formats=%s,
                        niche_profile_json=%s, boundaries_json=%s, onboarding_completed=%s, updated_at=%s
                    WHERE user_id=%s
                """)
                cursor.execute(sql, (
                    merged["niche"], merged["account_description"], merged["target_audience"], merged["platforms"],
                    merged["content_language"], merged["style_tone"], merged["content_formats"],
                    merged["niche_profile_json"], merged["boundaries_json"], merged["onboarding_completed"],
                    now_iso, user_id,
                ))
            else:
                sql = self.db._prep_query("""
                    INSERT INTO user_preferences (
                        user_id, niche, account_description, target_audience, platforms,
                        content_language, style_tone, content_formats, niche_profile_json,
                        boundaries_json, onboarding_completed
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """)
                cursor.execute(sql, (
                    user_id, merged["niche"], merged["account_description"], merged["target_audience"],
                    merged["platforms"], merged["content_language"], merged["style_tone"],
                    merged["content_formats"], merged["niche_profile_json"], merged["boundaries_json"],
                    merged["onboarding_completed"],
                ))
            if self.db.is_sqlite:
                conn.commit()
        return self.get_preferences(user_id)

    # --- Connected Social Accounts ---
    def upsert_connected_account(
        self,
        *,
        user_id: int,
        platform: str,
        account_name: str = "",
        account_handle: str = "",
        external_account_id: str = "",
        auth_provider: str = "sandbox",
        access_token: str = "",
        refresh_token: str = "",
        token_expires_at: Optional[str] = None,
        scopes: Optional[list[str]] = None,
        connection_mode: str = "sandbox",
        status: str = "connected",
    ) -> dict:
        enc_access = encrypt_token(access_token) if access_token else ""
        enc_refresh = encrypt_token(refresh_token) if refresh_token else ""
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("SELECT id, encrypted_access_token, encrypted_refresh_token FROM connected_accounts WHERE user_id=%s AND platform=%s"),
                (user_id, platform),
            )
            existing = cursor.fetchone()
            if existing:
                ex = dict(existing)
                final_access = enc_access or ex.get("encrypted_access_token", "")
                final_refresh = enc_refresh or ex.get("encrypted_refresh_token", "")
                cursor.execute(
                    self.db._prep_query("""
                        UPDATE connected_accounts
                        SET account_name=%s, account_handle=%s, external_account_id=%s,
                            auth_provider=%s, encrypted_access_token=%s, encrypted_refresh_token=%s,
                            token_expires_at=%s, scopes=%s, connection_mode=%s, status=%s,
                            last_verified_at=%s, updated_at=%s
                        WHERE user_id=%s AND platform=%s
                    """),
                    (
                        account_name, account_handle, external_account_id, auth_provider,
                        final_access, final_refresh, token_expires_at, _json_dumps(scopes or []),
                        connection_mode, status, now_iso, now_iso, user_id, platform,
                    ),
                )
            else:
                cursor.execute(
                    self.db._prep_query("""
                        INSERT INTO connected_accounts (
                            user_id, platform, account_name, account_handle, external_account_id,
                            auth_provider, encrypted_access_token, encrypted_refresh_token,
                            token_expires_at, scopes, connection_mode, status, last_verified_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """),
                    (
                        user_id, platform, account_name, account_handle, external_account_id,
                        auth_provider, enc_access, enc_refresh, token_expires_at,
                        _json_dumps(scopes or []), connection_mode, status, now_iso,
                    ),
                )
            if self.db.is_sqlite:
                conn.commit()
        return self.get_connected_account(user_id, platform)

    def get_connected_account(self, user_id: int, platform: str, include_secret: bool = False) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("SELECT * FROM connected_accounts WHERE user_id=%s AND platform=%s"),
                (user_id, platform),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return self._sanitize_account_row(dict(row), include_secret=include_secret)

    def list_connected_accounts(self, user_id: int, include_secret: bool = False) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("SELECT * FROM connected_accounts WHERE user_id=%s ORDER BY platform ASC"),
                (user_id,),
            )
            return [self._sanitize_account_row(dict(r), include_secret=include_secret) for r in cursor.fetchall()]

    def disconnect_account(self, user_id: int, platform: str) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    UPDATE connected_accounts
                    SET status='disconnected', encrypted_access_token='', encrypted_refresh_token='', updated_at=%s
                    WHERE user_id=%s AND platform=%s
                """),
                (_utc_now_iso(), user_id, platform),
            )
            changed = cursor.rowcount > 0
            if self.db.is_sqlite:
                conn.commit()
            return changed

    @staticmethod
    def _sanitize_account_row(d: dict, include_secret: bool = False) -> dict:
        d["scopes"] = _safe_json_loads(d.get("scopes"), [])
        enc = d.pop("encrypted_access_token", "")
        enc_ref = d.pop("encrypted_refresh_token", "")
        d["has_token"] = bool(enc)
        if enc:
            try:
                plain = decrypt_token(enc)
                d["token_preview"] = mask_secret(plain)
                if include_secret:
                    d["access_token"] = plain
            except Exception:
                d["token_preview"] = "enc:invalid"
        else:
            d["token_preview"] = ""
        if include_secret and enc_ref:
            try:
                d["refresh_token"] = decrypt_token(enc_ref)
            except Exception:
                d["refresh_token"] = ""
        return d

    # --- Automation Settings ---
    def get_automation_settings(self, user_id: int) -> Optional[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT * FROM automation_settings WHERE user_id=%s"), (user_id,))
            row = cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d["days_of_week"] = _safe_json_loads(d.get("days_of_week"), ["Mon", "Wed", "Fri"])
            d["custom_dates"] = _safe_json_loads(d.get("custom_dates"), [])
            d["notification_channels"] = _safe_json_loads(d.get("notification_channels"), ["in_app"])
            d["auto_publish_authorized"] = bool(d.get("auto_publish_authorized"))
            d["separate_approval_times"] = bool(d.get("separate_approval_times"))
            return d

    def upsert_automation_settings(self, user_id: int, data: dict[str, Any]) -> dict:
        existing = self.get_automation_settings(user_id) or {}
        mode = data.get("automation_mode", existing.get("automation_mode", "approval_required"))
        authorized = bool(data.get("auto_publish_authorized", existing.get("auto_publish_authorized", False)))
        auth_at = existing.get("authorized_at_utc")
        if mode == "fully_automatic" and authorized and not auth_at:
            auth_at = _utc_now_iso()

        merged = {
            "automation_mode": mode,
            "auto_publish_authorized": 1 if authorized else 0,
            "authorized_at_utc": auth_at,
            "frequency": data.get("frequency", existing.get("frequency", "daily")),
            "days_of_week": _json_dumps(data.get("days_of_week", existing.get("days_of_week", ["Mon", "Wed", "Fri"]))),
            "custom_dates": _json_dumps(data.get("custom_dates", existing.get("custom_dates", []))),
            "timezone": data.get("timezone", existing.get("timezone", "Asia/Kolkata")),
            "approval_time_local": data.get("approval_time_local", existing.get("approval_time_local", "07:00")),
            "separate_approval_times": 1 if data.get("separate_approval_times", existing.get("separate_approval_times", False)) else 0,
            "ig_approval_time_local": data.get("ig_approval_time_local", existing.get("ig_approval_time_local", "07:00")),
            "li_approval_time_local": data.get("li_approval_time_local", existing.get("li_approval_time_local", "07:00")),
            "ig_publish_time_local": data.get("ig_publish_time_local", existing.get("ig_publish_time_local", "09:00")),
            "li_publish_time_local": data.get("li_publish_time_local", existing.get("li_publish_time_local", "11:00")),
            "min_review_window_minutes": int(data.get("min_review_window_minutes", existing.get("min_review_window_minutes", 30))),
            "fallback_rule": data.get("fallback_rule", existing.get("fallback_rule", "skip")),
            "notification_channels": _json_dumps(data.get("notification_channels", existing.get("notification_channels", ["in_app"]))),
            "notification_email": data.get("notification_email", existing.get("notification_email", "")),
            "telegram_chat_id": data.get("telegram_chat_id", existing.get("telegram_chat_id", "")),
            "automation_status": data.get("automation_status", existing.get("automation_status", "active")),
            "last_planned_date_local": data.get("last_planned_date_local", existing.get("last_planned_date_local", "")),
        }
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if existing:
                sql = self.db._prep_query("""
                    UPDATE automation_settings
                    SET automation_mode=%s, auto_publish_authorized=%s, authorized_at_utc=%s,
                        frequency=%s, days_of_week=%s, custom_dates=%s, timezone=%s,
                        approval_time_local=%s, separate_approval_times=%s,
                        ig_approval_time_local=%s, li_approval_time_local=%s,
                        ig_publish_time_local=%s, li_publish_time_local=%s,
                        min_review_window_minutes=%s, fallback_rule=%s,
                        notification_channels=%s, notification_email=%s, telegram_chat_id=%s,
                        automation_status=%s, last_planned_date_local=%s, updated_at=%s
                    WHERE user_id=%s
                """)
                cursor.execute(sql, (
                    merged["automation_mode"], merged["auto_publish_authorized"], merged["authorized_at_utc"],
                    merged["frequency"], merged["days_of_week"], merged["custom_dates"], merged["timezone"],
                    merged["approval_time_local"], merged["separate_approval_times"],
                    merged["ig_approval_time_local"], merged["li_approval_time_local"],
                    merged["ig_publish_time_local"], merged["li_publish_time_local"],
                    merged["min_review_window_minutes"], merged["fallback_rule"],
                    merged["notification_channels"], merged["notification_email"], merged["telegram_chat_id"],
                    merged["automation_status"], merged["last_planned_date_local"], now_iso, user_id,
                ))
            else:
                sql = self.db._prep_query("""
                    INSERT INTO automation_settings (
                        user_id, automation_mode, auto_publish_authorized, authorized_at_utc,
                        frequency, days_of_week, custom_dates, timezone, approval_time_local,
                        separate_approval_times, ig_approval_time_local, li_approval_time_local,
                        ig_publish_time_local, li_publish_time_local, min_review_window_minutes,
                        fallback_rule, notification_channels, notification_email, telegram_chat_id,
                        automation_status, last_planned_date_local
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """)
                cursor.execute(sql, (
                    user_id, merged["automation_mode"], merged["auto_publish_authorized"], merged["authorized_at_utc"],
                    merged["frequency"], merged["days_of_week"], merged["custom_dates"], merged["timezone"],
                    merged["approval_time_local"], merged["separate_approval_times"],
                    merged["ig_approval_time_local"], merged["li_approval_time_local"],
                    merged["ig_publish_time_local"], merged["li_publish_time_local"],
                    merged["min_review_window_minutes"], merged["fallback_rule"],
                    merged["notification_channels"], merged["notification_email"], merged["telegram_chat_id"],
                    merged["automation_status"], merged["last_planned_date_local"],
                ))
            if self.db.is_sqlite:
                conn.commit()
        return self.get_automation_settings(user_id)

    def list_all_automation_settings(self) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT user_id FROM automation_settings"))
            rows = cursor.fetchall()
        return [s for r in rows if (s := self.get_automation_settings(r["user_id"]))]

    def set_automation_status(self, user_id: int, status: str) -> Optional[dict]:
        return self.upsert_automation_settings(user_id, {"automation_status": status})

    # --- Content Calendar & Generated Posts ---
    def add_calendar_entry(
        self, *, user_id: int, plan_date_local: str, platform: str,
        pillar: str, topic: str, angle: str = "", content_format: str = "text",
        trend_source: str = "", status: str = "planned",
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO content_calendar (
                        user_id, plan_date_local, platform, pillar, topic, angle, content_format, trend_source, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, plan_date_local, platform, pillar, topic, angle, content_format, trend_source, status),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_calendar_entries(self, user_id: int = 1, limit: int = 60) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("SELECT * FROM content_calendar WHERE user_id=%s ORDER BY plan_date_local DESC, id DESC LIMIT %s"),
                (user_id, limit),
            )
            return [dict(r) for r in cursor.fetchall()]

    def create_generated_post(self, **kwargs: Any) -> int:
        caption = kwargs.get("caption", "")
        content_hash = kwargs.get("content_hash") or hashlib.sha256(caption.strip().encode("utf-8")).hexdigest()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO generated_posts (
                        user_id, calendar_id, schedule_id, item_id, platform, content_format,
                        title, hook, caption, hashtags, reel_script, carousel_slides,
                        visual_suggestion, cta, quality_score, quality_notes, content_hash,
                        approval_status, publish_status, scheduled_for_utc, scheduled_for_local,
                        timezone, idempotency_key
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (
                    kwargs.get("user_id", 1),
                    kwargs.get("calendar_id"),
                    kwargs.get("schedule_id"),
                    kwargs.get("item_id"),
                    kwargs["platform"],
                    kwargs.get("content_format", "text"),
                    kwargs.get("title", "AI Post"),
                    kwargs.get("hook", ""),
                    caption,
                    _json_dumps(kwargs.get("hashtags", [])),
                    kwargs.get("reel_script", ""),
                    _json_dumps(kwargs.get("carousel_slides", [])),
                    kwargs.get("visual_suggestion", ""),
                    kwargs.get("cta", ""),
                    int(kwargs.get("quality_score", 85)),
                    _json_dumps(kwargs.get("quality_notes", [])),
                    content_hash,
                    kwargs.get("approval_status", "pending_approval"),
                    kwargs.get("publish_status", "pending_approval"),
                    kwargs.get("scheduled_for_utc"),
                    kwargs.get("scheduled_for_local"),
                    kwargs.get("timezone", "Asia/Kolkata"),
                    kwargs.get("idempotency_key"),
                ),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def find_recent_content_hashes(self, user_id: int = 1, limit: int = 40) -> set[str]:
        hashes: set[str] = set()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("SELECT content_hash FROM generated_posts WHERE user_id=%s ORDER BY id DESC LIMIT %s"),
                (user_id, limit),
            )
            for row in cursor.fetchall():
                if row["content_hash"]:
                    hashes.add(row["content_hash"])
            cursor.execute(
                self.db._prep_query("SELECT content_hash FROM creova_items WHERE content_hash != '' ORDER BY id DESC LIMIT %s"),
                (limit,),
            )
            for row in cursor.fetchall():
                if row["content_hash"]:
                    hashes.add(row["content_hash"])
        return hashes

    def save_post_media(
        self, *, user_id: int = 1, post_id: Optional[int] = None, item_id: Optional[int] = None,
        media_type: str = "image", filename: str = "", storage_path: str = "",
        public_url: str = "", mime_type: str = "", size_bytes: int = 0,
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO post_media (
                        user_id, post_id, item_id, media_type, filename, storage_path, public_url, mime_type, size_bytes
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, post_id, item_id, media_type, filename, storage_path, public_url, mime_type, size_bytes),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    # --- Approval Requests ---
    def create_approval_request(
        self, *, user_id: int, item_id: int, platform: str,
        post_id: Optional[int] = None, planned_publish_utc: Optional[str] = None,
        planned_publish_local: Optional[str] = None, approval_deadline_utc: Optional[str] = None,
        notification_idempotency_key: Optional[str] = None,
    ) -> Optional[int]:
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if notification_idempotency_key:
                cursor.execute(
                    self.db._prep_query("SELECT id FROM approval_requests WHERE notification_idempotency_key=%s"),
                    (notification_idempotency_key,),
                )
                existing = cursor.fetchone()
                if existing:
                    return existing["id"]
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO approval_requests (
                        user_id, post_id, item_id, platform, planned_publish_utc,
                        planned_publish_local, approval_deadline_utc, status,
                        notified_at_utc, notification_idempotency_key
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)
                """),
                (
                    user_id, post_id, item_id, platform, planned_publish_utc,
                    planned_publish_local, approval_deadline_utc, now_iso, notification_idempotency_key,
                ),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_approval_requests(self, user_id: Optional[int] = None, status: Optional[str] = None, limit: int = 100) -> list[dict]:
        clauses = []
        params: list[Any] = []
        if user_id is not None:
            clauses.append("ar.user_id = %s")
            params.append(user_id)
        if status:
            clauses.append("ar.status = %s")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT ar.*, ci.title, ci.caption, ci.hashtags, ci.reel_script,
                   ci.media_url, ci.media_path, ci.media_type, ci.quality_score,
                   ci.quality_notes, ci.carousel_slides, ci.visual_suggestion, ci.cta,
                   ci.approval_status, ci.publish_status, ci.scheduled_for_ist, ci.scheduled_for_utc
            FROM approval_requests ar
            LEFT JOIN creova_items ci ON ci.id = ar.item_id
            {where}
            ORDER BY ar.id DESC
            LIMIT %s
        """
        params.append(limit)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query(sql), tuple(params))
            rows = []
            for r in cursor.fetchall():
                d = dict(r)
                d["hashtags"] = _safe_json_loads(d.get("hashtags"), [])
                d["quality_notes"] = _safe_json_loads(d.get("quality_notes"), [])
                d["carousel_slides"] = _safe_json_loads(d.get("carousel_slides"), [])
                rows.append(d)
            return rows

    def decide_approval_by_item(self, item_id: int, status: str, decision_by: str = "user", decision_note: str = ""):
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    UPDATE approval_requests
                    SET status=%s, decision_by=%s, decision_note=%s, decided_at_utc=%s
                    WHERE item_id=%s AND status='pending'
                """),
                (status, decision_by, decision_note, now_iso, item_id),
            )
            if self.db.is_sqlite:
                conn.commit()

    def get_expired_pending_items(self, now_utc_iso: Optional[str] = None) -> list[dict]:
        cutoff = now_utc_iso or _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    SELECT * FROM creova_items
                    WHERE approval_status = 'pending_approval'
                      AND publish_status NOT IN ('rejected', 'skipped', 'published')
                      AND (
                        (approval_deadline_utc IS NOT NULL AND approval_deadline_utc != '' AND approval_deadline_utc <= %s)
                        OR (approval_deadline_utc IS NULL AND scheduled_for_utc IS NOT NULL AND scheduled_for_utc != '' AND scheduled_for_utc <= %s)
                      )
                """),
                (cutoff, cutoff),
            )
            rows = []
            for r in cursor.fetchall():
                d = dict(r)
                d["hashtags"] = _safe_json_loads(d.get("hashtags"), [])
                rows.append(d)
            return rows

    # --- Publishing Queue & Logs ---
    def sync_publishing_queue(self, item: dict):
        if not item:
            return
        now_iso = _utc_now_iso()
        idem = item.get("idempotency_key") or f"creova-item-{item['id']}"
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("SELECT id FROM publishing_queue WHERE item_id=%s"), (item["id"],))
            existing = cursor.fetchone()
            if existing:
                cursor.execute(
                    self.db._prep_query("""
                        UPDATE publishing_queue
                        SET status=%s, scheduled_for_utc=%s, attempts=%s, next_retry_at_utc=%s,
                            last_error=%s, idempotency_key=%s, updated_at=%s
                        WHERE item_id=%s
                    """),
                    (
                        item.get("publish_status", "queued"),
                        item.get("scheduled_for_utc"),
                        item.get("retry_count", 0),
                        item.get("next_retry_at_utc"),
                        item.get("last_error"),
                        idem,
                        now_iso,
                        item["id"],
                    ),
                )
            else:
                cursor.execute(
                    self.db._prep_query("""
                        INSERT INTO publishing_queue (
                            user_id, item_id, platform, idempotency_key, scheduled_for_utc,
                            status, attempts, max_retries, next_retry_at_utc, last_error
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """),
                    (
                        item.get("user_id", 1),
                        item["id"],
                        item["platform"],
                        idem,
                        item.get("scheduled_for_utc"),
                        item.get("publish_status", "queued"),
                        item.get("retry_count", 0),
                        item.get("max_retries", 3),
                        item.get("next_retry_at_utc"),
                        item.get("last_error"),
                    ),
                )
            if self.db.is_sqlite:
                conn.commit()

    def add_publishing_log(
        self, *, user_id: int = 1, item_id: Optional[int] = None, post_id: Optional[int] = None,
        platform: str, action: str, status: str, external_post_id: str = "",
        delivery_mode: str = "sandbox_demo", response_summary: str = "", error_message: str = "",
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO publishing_logs (
                        user_id, post_id, item_id, platform, action, status,
                        external_post_id, delivery_mode, response_summary, error_message
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, post_id, item_id, platform, action, status, external_post_id, delivery_mode, response_summary, error_message),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_publishing_logs(self, user_id: Optional[int] = None, limit: int = 100) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute(
                    self.db._prep_query("SELECT * FROM publishing_logs WHERE user_id=%s ORDER BY id DESC LIMIT %s"),
                    (user_id, limit),
                )
            else:
                cursor.execute(self.db._prep_query("SELECT * FROM publishing_logs ORDER BY id DESC LIMIT %s"), (limit,))
            return [dict(r) for r in cursor.fetchall()]

    # --- Analytics ---
    def record_analytics(
        self, *, user_id: int = 1, item_id: Optional[int] = None, post_id: Optional[int] = None,
        platform: str, metric_date: str, impressions: int = 0, reach: int = 0,
        likes: int = 0, comments: int = 0, shares: int = 0, saves: int = 0,
        clicks: int = 0, source: str = "platform_api",
    ) -> int:
        eng_rate = round(((likes + comments + shares + saves) / impressions) * 100, 2) if impressions > 0 else 0.0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO analytics (
                        user_id, post_id, item_id, platform, metric_date, impressions,
                        reach, likes, comments, shares, saves, clicks, engagement_rate, source
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, post_id, item_id, platform, metric_date, impressions, reach, likes, comments, shares, saves, clicks, eng_rate, source),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_analytics(self, user_id: Optional[int] = None, limit: int = 100) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute(
                    self.db._prep_query("SELECT * FROM analytics WHERE user_id=%s ORDER BY id DESC LIMIT %s"),
                    (user_id, limit),
                )
            else:
                cursor.execute(self.db._prep_query("SELECT * FROM analytics ORDER BY id DESC LIMIT %s"), (limit,))
            return [dict(r) for r in cursor.fetchall()]

    # --- Notifications ---
    def create_notification(
        self, *, user_id: int = 1, category: str, channel: str = "in_app",
        title: str, message: str, payload: Optional[dict[str, Any]] = None,
        idempotency_key: Optional[str] = None, delivery_status: str = "delivered",
    ) -> Optional[int]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if idempotency_key:
                cursor.execute(
                    self.db._prep_query("SELECT id FROM notifications WHERE idempotency_key=%s"),
                    (idempotency_key,),
                )
                if cursor.fetchone():
                    return None
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO notifications (
                        user_id, category, channel, title, message, payload_json, idempotency_key, delivery_status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, category, channel, title, message, _json_dumps(payload or {}, "{}"), idempotency_key, delivery_status),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_notifications(self, user_id: Optional[int] = None, limit: int = 50) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute(
                    self.db._prep_query("SELECT * FROM notifications WHERE user_id=%s ORDER BY id DESC LIMIT %s"),
                    (user_id, limit),
                )
            else:
                cursor.execute(self.db._prep_query("SELECT * FROM notifications ORDER BY id DESC LIMIT %s"), (limit,))
            res = []
            for r in cursor.fetchall():
                d = dict(r)
                d["payload_json"] = _safe_json_loads(d.get("payload_json"), {})
                d["is_read"] = bool(d.get("is_read"))
                res.append(d)
            return res

    def mark_notification_read(self, notification_id: int) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("UPDATE notifications SET is_read=1 WHERE id=%s"), (notification_id,))
            changed = cursor.rowcount > 0
            if self.db.is_sqlite:
                conn.commit()
            return changed

    def mark_all_notifications_read(self, user_id: int = 1) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(self.db._prep_query("UPDATE notifications SET is_read=1 WHERE user_id=%s AND is_read=0"), (user_id,))
            count = cursor.rowcount
            if self.db.is_sqlite:
                conn.commit()
            return count

    # --- Agent Execution Logs ---
    def add_agent_execution_log(
        self, *, user_id: int = 1, workflow_run_id: str = "", agent_name: str,
        stage: str = "", status: str = "completed", summary: str,
        details: Optional[dict[str, Any]] = None, duration_ms: int = 0,
    ) -> int:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    INSERT INTO agent_execution_logs (
                        user_id, workflow_run_id, agent_name, stage, status, summary, details_json, duration_ms
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """),
                (user_id, workflow_run_id, agent_name, stage, status, summary, _json_dumps(details or {}, "{}"), duration_ms),
            )
            if self.db.is_sqlite:
                conn.commit()
            return cursor.lastrowid

    def list_agent_execution_logs(self, user_id: Optional[int] = None, limit: int = 80) -> list[dict]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute(
                    self.db._prep_query("SELECT * FROM agent_execution_logs WHERE user_id=%s ORDER BY id DESC LIMIT %s"),
                    (user_id, limit),
                )
            else:
                cursor.execute(self.db._prep_query("SELECT * FROM agent_execution_logs ORDER BY id DESC LIMIT %s"), (limit,))
            res = []
            for r in cursor.fetchall():
                d = dict(r)
                d["details_json"] = _safe_json_loads(d.get("details_json"), {})
                res.append(d)
            return res

    # --- Startup Job Recovery ---
    def recover_stuck_publishing_items(self) -> int:
        """Reset any items left mid-'publishing' during an unexpected shutdown (with no external_post_id) back to 'failed' for safe retry."""
        now_iso = _utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                self.db._prep_query("""
                    UPDATE creova_items
                    SET publish_status='failed',
                        last_error='Recovered after process restart; queued for safe retry.',
                        next_retry_at_utc=%s,
                        updated_at=%s
                    WHERE publish_status='publishing'
                      AND (external_post_id IS NULL OR external_post_id = '')
                """),
                (now_iso, now_iso),
            )
            count = cursor.rowcount
            if self.db.is_sqlite:
                conn.commit()
            return count
