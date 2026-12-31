import os
import re
import time
import logging
import requests
from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from core.config import config

logger = logging.getLogger(__name__)


class PubloraClient:
    BASE_URL = "https://api.publora.com/api/v1"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or config.PUBLORA_API_KEY
        self.platform_id = config.LINKEDIN_PLATFORM_ID
        self.instagram_platform_id = getattr(config, "INSTAGRAM_PLATFORM_ID", "") or os.getenv("INSTAGRAM_PLATFORM_ID", "")

    @property
    def is_configured(self) -> bool:
        key = self.api_key or config.PUBLORA_API_KEY
        plat = self.platform_id or config.LINKEDIN_PLATFORM_ID
        return bool(key and plat)

    @property
    def is_instagram_configured(self) -> bool:
        key = self.api_key or config.PUBLORA_API_KEY
        ig_plat = self.instagram_platform_id or getattr(config, "INSTAGRAM_PLATFORM_ID", "") or os.getenv("INSTAGRAM_PLATFORM_ID", "")
        return bool(key and ig_plat)

    def _resolve_scheduled_time(self, scheduled_time: Optional[str]) -> str:
        """Resolve scheduled_time into ISO-8601 UTC format (YYYY-MM-DDTHH:MM:SSZ)."""
        now_utc = datetime.now(timezone.utc)

        if not scheduled_time:
            target_utc = now_utc + timedelta(seconds=60)
            return target_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

        if re.match(r"^\d{1,2}:\d{2}$", scheduled_time.strip()):
            hour, minute = map(int, scheduled_time.strip().split(":"))
            ist_tz = timezone(timedelta(hours=5, minutes=30))
            now_ist = datetime.now(ist_tz)
            target_ist = now_ist.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target_ist <= now_ist:
                target_ist += timedelta(days=1)
            return target_ist.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        return scheduled_time

    def upload_local_media(self, local_path: str, post_id: Optional[int] = None) -> Optional[str]:
        """Upload a local image or MP4 video file to an HTTPS host so Publora/Meta can ingest it via URL."""
        if not os.path.exists(local_path):
            return None

        filename = os.path.basename(local_path)
        ext = os.path.splitext(filename)[1].lower()
        mime_map = {
            ".gif": "image/gif",
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".m4v": "video/x-m4v",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp"
        }
        mime_type = mime_map.get(ext, "application/octet-stream")

        # Prefer first-party HTTPS endpoint if explicitly configured and file lives in user_uploads
        public_base = (os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
        uploads_dir = str((config.DATA_DIR / "user_uploads").resolve())
        if public_base.startswith("https://") and os.path.dirname(os.path.abspath(local_path)) == uploads_dir:
            first_party_url = f"{public_base}/uploads/{filename}"
            logger.info(f"Using configured public HTTPS media URL: {first_party_url}")
            return first_party_url

        req_timeout = 60 if mime_type.startswith("video/") else 35
        for attempt in range(2):
            try:
                with open(local_path, "rb") as f:
                    resp = requests.post(
                        "https://catbox.moe/user/api.php",
                        data={"reqtype": "fileupload"},
                        files={"fileToUpload": (filename, f, mime_type)},
                        timeout=req_timeout
                    )
                    if resp.status_code == 200 and resp.text.strip().startswith("http"):
                        public_url = resp.text.strip()
                        logger.info(f"Uploaded local media ({mime_type}) to Catbox: {public_url}")
                        return public_url
            except Exception as e:
                logger.warning(f"Catbox upload attempt {attempt+1} failed: {e}")
                time.sleep(1)

        try:
            with open(local_path, "rb") as f:
                resp = requests.post(
                    "https://litterbox.catbox.moe/resources/internals/api.php",
                    data={"reqtype": "fileupload", "time": "72h"},
                    files={"fileToUpload": (filename, f, mime_type)},
                    timeout=req_timeout
                )
                if resp.status_code == 200 and resp.text.strip().startswith("http"):
                    public_url = resp.text.strip()
                    logger.info(f"Uploaded local media ({mime_type}) to Litterbox: {public_url}")
                    return public_url
        except Exception as e:
            logger.warning(f"Litterbox upload failed: {e}")

        render_url = os.getenv("RENDER_EXTERNAL_URL", "http://localhost:10000").rstrip("/")
        if post_id:
            fallback_url = f"{render_url}/dl/raw/{post_id}"
        else:
            fallback_url = f"{render_url}/uploads/{filename}"
        logger.info(f"Using first-party media URL fallback: {fallback_url}")
        return fallback_url

    def get_post_status(self, post_group_id: str) -> dict[str, Any]:
        """Query Publora for the live status of a post group."""
        api_key = self.api_key or config.PUBLORA_API_KEY
        if not api_key or not post_group_id:
            return {}
        headers = {
            "x-publora-key": api_key,
            "Content-Type": "application/json"
        }
        try:
            resp = requests.get(f"{self.BASE_URL}/get-post/{post_group_id}", headers=headers, timeout=20)
            if resp.status_code == 200:
                return resp.json()
            return {"error": f"HTTP {resp.status_code}: {resp.text[:200]}"}
        except Exception as e:
            return {"error": str(e)}

    def publish_or_schedule_post(
        self,
        message: str,
        scheduled_time: Optional[str] = None,
        image_path: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        platforms: Optional[list[str]] = None,
        media_type: Optional[str] = None,
    ) -> dict[str, Any]:
        """Publish or schedule a social post (text, image, or MP4 video/Reel) via Publora API."""
        api_key = self.api_key or config.PUBLORA_API_KEY
        default_platform = self.platform_id or config.LINKEDIN_PLATFORM_ID
        target_platforms = platforms or ([default_platform] if default_platform else [])
        resolved_schedule_utc = self._resolve_scheduled_time(scheduled_time)

        # Safe demo mode: skip live HTTP calls and external media uploads when DRY_RUN=true
        if os.getenv("DRY_RUN", "false").strip().lower() in ("true", "1", "yes"):
            dry_post_id = f"dryrun_{int(time.time())}"
            logger.info(
                f"[DRY_RUN] Simulated Publora publish for platforms {target_platforms or ['mock']} "
                f"(post_id={dry_post_id}, scheduledTime={resolved_schedule_utc}, media={image_path}, media_type={media_type})"
            )
            return {
                "success": True,
                "ambiguous": False,
                "mock": True,
                "post_id": dry_post_id,
                "scheduled_time_utc": resolved_schedule_utc,
                "media_url": str(image_path) if image_path else None,
                "data": {
                    "success": True,
                    "mock": True,
                    "postGroupId": dry_post_id,
                    "scheduledTime": resolved_schedule_utc,
                    "platforms": target_platforms or ["mock"],
                },
            }

        if not (api_key and target_platforms):
            return {
                "success": False,
                "ambiguous": False,
                "mode": "manual",
                "message": "Publora API key / Platform ID not set in .env."
            }

        headers = {
            "x-publora-key": api_key,
            "Content-Type": "application/json"
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        payload: dict[str, Any] = {
            "content": message,
            "platforms": target_platforms,
            "scheduledTime": resolved_schedule_utc
        }

        public_media_url = None
        if image_path:
            raw_ref = str(image_path).strip()
            resolved_ref = raw_ref
            if raw_ref.startswith("/uploads/"):
                disk_candidate = config.DATA_DIR / "user_uploads" / os.path.basename(raw_ref.split("?")[0])
                if disk_candidate.exists():
                    resolved_ref = str(disk_candidate)

            clean_ext = os.path.splitext(resolved_ref.split("?")[0].split("#")[0])[1].lower()
            allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".m4v"}
            if clean_ext and clean_ext not in allowed_exts:
                return {
                    "success": False,
                    "ambiguous": False,
                    "error": f"Unsupported media format '{clean_ext}' for Publora publishing.",
                }
            norm_mtype = (media_type or "").strip().lower()
            if clean_ext in {".mp4", ".mov", ".m4v"} and norm_mtype == "image":
                return {
                    "success": False,
                    "ambiguous": False,
                    "error": "Media type mismatch: MP4/MOV video must not be tagged as an image.",
                }
            if clean_ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"} and norm_mtype in ("video", "reel"):
                return {
                    "success": False,
                    "ambiguous": False,
                    "error": "Media type mismatch: image file cannot be published as a video/Reel.",
                }

            if resolved_ref.startswith(("http://", "https://")):
                if "://localhost" in resolved_ref or "://127.0.0.1" in resolved_ref:
                    return {
                        "success": False,
                        "ambiguous": False,
                        "error": f"Publora requires a public HTTPS media URL, not localhost ({resolved_ref}).",
                    }
                public_media_url = resolved_ref
                payload["mediaUrls"] = [public_media_url]
            elif os.path.exists(resolved_ref):
                public_media_url = self.upload_local_media(resolved_ref)
                if not public_media_url or "://localhost" in public_media_url or "://127.0.0.1" in public_media_url:
                    return {
                        "success": False,
                        "ambiguous": False,
                        "error": (
                            "Could not obtain a publicly accessible HTTPS URL for local media. "
                            "Set PUBLIC_BASE_URL or RENDER_EXTERNAL_URL (HTTPS), or verify upload host connectivity."
                        ),
                    }
                payload["mediaUrls"] = [public_media_url]
            else:
                return {
                    "success": False,
                    "ambiguous": False,
                    "error": f"Media file or public URL not found: {raw_ref}",
                }

        try:
            logger.info(
                f"Sending post request to Publora API for platforms {target_platforms} "
                f"(scheduledTime={resolved_schedule_utc}, idempotency_key={idempotency_key}, media={public_media_url}, media_type={media_type})..."
            )
            resp = requests.post(f"{self.BASE_URL}/create-post", json=payload, headers=headers, timeout=35)
            try:
                data = resp.json()
            except ValueError:
                data = {"raw": resp.text[:300]}

            if resp.status_code in (200, 201) and data.get("success"):
                post_group_id = data.get("postGroupId") or data.get("id")
                logger.info(f"Publora post scheduled for live dispatch! Post Group ID: {post_group_id}")
                return {
                    "success": True,
                    "ambiguous": False,
                    "post_id": post_group_id,
                    "scheduled_time_utc": data.get("scheduledTime") or resolved_schedule_utc,
                    "media_url": public_media_url,
                    "data": data
                }

            error_msg = data.get("error") or data.get("message") or str(data)
            err_lower = str(error_msg).lower()
            is_permanent = any(
                phrase in err_lower
                for phrase in ("post limit reached", "connection expired", "unauthorized", "invalid api key")
            )
            is_ambiguous = False if is_permanent else (resp.status_code == 409 or resp.status_code >= 500)

            logger.error(
                f"Publora HTTP {resp.status_code} (ambiguous={is_ambiguous}, action_required={is_permanent}): {data}"
            )
            return {
                "success": False,
                "ambiguous": is_ambiguous,
                "action_required": is_permanent,
                "status_code": resp.status_code,
                "error": error_msg,
            }

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            logger.error(f"Ambiguous network/timeout error calling Publora: {e}")
            return {
                "success": False,
                "ambiguous": True,
                "error": f"Network/timeout error (post may already be queued): {e}"
            }
        except Exception as e:
            logger.error(f"Unexpected error calling Publora: {e}")
            return {"success": False, "ambiguous": False, "error": str(e)}


publora_client = PubloraClient()
