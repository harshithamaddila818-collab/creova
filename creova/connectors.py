import logging
import os
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Optional

import requests

from core.config import config
from creova.store import CreovaStore
from lib.publora_client import publora_client

logger = logging.getLogger(__name__)

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_VIDEO_EXTS = {".mp4", ".mov", ".m4v"}


class SocialConnectorManager:
    """Dispatches posts via official Meta Graph API, official LinkedIn API, Publora bridge,
    or clearly labeled Sandbox/Demo mode when live OAuth tokens are unavailable."""

    def __init__(self, store: CreovaStore):
        self.store = store

    def get_connector_status(self, user_id: int = 1) -> dict[str, Any]:
        accounts = {a["platform"]: a for a in self.store.list_connected_accounts(user_id)}
        ig_acc = accounts.get("instagram")
        li_acc = accounts.get("linkedin")

        ig_mode = ig_acc.get("connection_mode") if (ig_acc and ig_acc.get("status") == "connected") else None
        li_mode = li_acc.get("connection_mode") if (li_acc and li_acc.get("status") == "connected") else None

        ig_live = bool(
            (ig_mode == "official_api" and ig_acc.get("has_token"))
            or (ig_mode != "sandbox" and ((config.META_ACCESS_TOKEN and config.IG_BUSINESS_ACCOUNT_ID) or (config.PUBLORA_API_KEY and config.INSTAGRAM_PLATFORM_ID)))
        )
        li_live = bool(
            (li_mode == "official_api" and li_acc.get("has_token"))
            or (li_mode != "sandbox" and ((config.LINKEDIN_ACCESS_TOKEN and config.LINKEDIN_PERSON_URN) or (config.PUBLORA_API_KEY and config.LINKEDIN_PLATFORM_ID)))
        )

        return {
            "instagram": {
                "connected": ig_live or bool(ig_acc and ig_acc.get("status") == "connected"),
                "mode": ig_mode or ("official_api" if ig_live else "unconfigured"),
                "account": ig_acc,
            },
            "linkedin": {
                "connected": li_live or bool(li_acc and li_acc.get("status") == "connected"),
                "mode": li_mode or ("official_api" if li_live else "unconfigured"),
                "account": li_acc,
            },
        }

    def publish(
        self,
        *,
        user_id: int,
        platform: str,
        caption: str,
        media_ref: Optional[str] = None,
        media_type: str = "text",
        idempotency_key: str = "",
        publora_platform_id: str = "",
    ) -> dict[str, Any]:
        account = self.store.get_connected_account(user_id, platform, include_secret=True)
        eff_media_type = self._normalize_media_type(media_ref, media_type, platform)

        # 1. Clearly Labeled Sandbox / Demo Mode when user explicitly enabled Sandbox on this account
        if account and account.get("status") == "connected" and account.get("connection_mode") == "sandbox":
            sim_id = f"sandbox_{platform}_{uuid.uuid4().hex[:10]}"
            return {
                "success": True,
                "ambiguous": False,
                "post_id": sim_id,
                "delivery_mode": "sandbox_demo",
                "simulated": True,
                "media_type": eff_media_type,
                "note": f"Simulated {eff_media_type} publish in Sandbox/Demo mode (not sent to live platform API).",
            }

        # 2. Direct Official Meta Graph API for Instagram (when user or env provides token + IG ID)
        if platform == "instagram":
            token = (account.get("access_token") if account and account.get("connection_mode") == "official_api" else "") or config.META_ACCESS_TOKEN
            ig_id = (account.get("external_account_id") if account and account.get("connection_mode") == "official_api" else "") or config.IG_BUSINESS_ACCOUNT_ID
            if token and ig_id:
                return self._publish_meta_instagram(token, ig_id, caption, media_ref, eff_media_type)

        # 3. Direct Official LinkedIn API (when user or env provides token + Person/Org URN)
        if platform == "linkedin":
            token = (account.get("access_token") if account and account.get("connection_mode") == "official_api" else "") or config.LINKEDIN_ACCESS_TOKEN
            urn = (account.get("external_account_id") if account and account.get("connection_mode") == "official_api" else "") or config.LINKEDIN_PERSON_URN
            if token and urn:
                return self._publish_linkedin_official(token, urn, caption)

        # 4. Publora official publishing bridge
        if config.PUBLORA_API_KEY and publora_platform_id:
            res = publora_client.publish_or_schedule_post(
                message=caption,
                scheduled_time=None,
                image_path=media_ref,
                idempotency_key=idempotency_key,
                platforms=[publora_platform_id],
                media_type=eff_media_type,
            )
            if res.get("success"):
                res["delivery_mode"] = "publora"
            return res

        return {
            "success": False,
            "ambiguous": False,
            "delivery_mode": "unconfigured",
            "error": (
                f"{platform.title()} connector is not configured. Connect an official OAuth account, "
                f"set PUBLORA_API_KEY + {platform.upper()}_PLATFORM_ID, or enable Sandbox Mode in Connected Accounts."
            ),
        }

    @staticmethod
    def _extract_ext(media_ref: Optional[str]) -> str:
        clean = str(media_ref or "").strip().split("?")[0].split("#")[0]
        return Path(clean).suffix.lower() if clean else ""

    @classmethod
    def _normalize_media_type(cls, media_ref: Optional[str], media_type: str, platform: str) -> str:
        ext = cls._extract_ext(media_ref)
        if ext in _VIDEO_EXTS:
            return "reel" if platform == "instagram" else "video"
        if ext in _IMAGE_EXTS:
            return "image"
        norm = (media_type or "").strip().lower()
        return norm or "text"

    @staticmethod
    def _is_public_url(url: str) -> bool:
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception:
            return False
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        host = (parsed.hostname or "").lower()
        return host not in ("localhost", "127.0.0.1", "0.0.0.0")

    @classmethod
    def _resolve_public_media_url(cls, media_ref: Optional[str]) -> tuple[Optional[str], Optional[str]]:
        ref = str(media_ref or "").strip()
        if not ref:
            return None, "Instagram requires an image (JPG/PNG) or video/Reel (MP4)."

        if ref.startswith(("http://", "https://")):
            if not cls._is_public_url(ref):
                return None, f"Meta Graph API cannot fetch localhost media URLs ({ref}); provide a public HTTPS URL."
            return ref, None

        local_path = ref
        if ref.startswith("/uploads/"):
            candidate = config.DATA_DIR / "user_uploads" / os.path.basename(ref.split("?")[0])
            if candidate.exists():
                local_path = str(candidate)

        if not os.path.exists(local_path):
            return None, f"Media file does not exist for upload: {ref}"

        # Option 1: Configured public HTTPS deployment URL serving /uploads/<filename>
        public_base = (os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
        if public_base.startswith("https://") and os.path.dirname(os.path.abspath(local_path)) == str((config.DATA_DIR / "user_uploads").resolve()):
            return f"{public_base}/uploads/{os.path.basename(local_path)}", None

        # Option 2: Existing Publora HTTPS media uploader workflow (Catbox / Litterbox)
        uploaded_url = publora_client.upload_local_media(local_path)
        if uploaded_url and cls._is_public_url(uploaded_url):
            return uploaded_url, None

        return (
            None,
            "Meta Graph API requires a publicly accessible HTTPS URL for this media file. "
            "Set PUBLIC_BASE_URL or RENDER_EXTERNAL_URL (HTTPS), or ensure outbound HTTPS upload access is available.",
        )

    @classmethod
    def _publish_meta_instagram(
        cls, access_token: str, ig_business_id: str, caption: str, media_ref: Optional[str], media_type: str
    ) -> dict[str, Any]:
        ext = cls._extract_ext(media_ref)
        norm_type = (media_type or "").strip().lower()

        if ext == ".gif":
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": "Instagram does not support GIF files; provide a JPG, PNG, or MP4 Reel.",
            }
        if ext and ext not in (_IMAGE_EXTS | _VIDEO_EXTS):
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": f"Unsupported Instagram media format '{ext}'. Use JPG, PNG, WEBP, or MP4/MOV.",
            }
        if ext in _VIDEO_EXTS and norm_type == "image":
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": "Media type mismatch: MP4/MOV video must be published as a video/Reel, not an image.",
            }
        if ext in _IMAGE_EXTS and norm_type in ("video", "reel"):
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": "Media type mismatch: image file cannot be published as an Instagram Reel.",
            }

        is_video = (norm_type in ("video", "reel")) or (ext in _VIDEO_EXTS)
        public_url, url_err = cls._resolve_public_media_url(media_ref)
        if url_err or not public_url:
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": url_err or "Missing public HTTPS media URL.",
            }

        try:
            create_url = f"https://graph.facebook.com/v21.0/{ig_business_id}/media"
            payload: dict[str, Any] = {"caption": caption, "access_token": access_token}
            if is_video:
                payload["media_type"] = "REELS"
                payload["video_url"] = public_url
                payload["share_to_feed"] = "true"
            else:
                payload["image_url"] = public_url

            c_resp = requests.post(create_url, data=payload, timeout=30)
            c_data = c_resp.json()
            if c_resp.status_code != 200 or not c_data.get("id"):
                return {
                    "success": False,
                    "ambiguous": False,
                    "delivery_mode": "official_api",
                    "error": f"Meta Graph media creation failed: {c_data.get('error', {}).get('message', c_resp.text[:200])}",
                }

            creation_id = c_data["id"]

            # For Reels/MP4 videos, Meta processes the video asynchronously; poll until FINISHED before publishing
            if is_video:
                status_url = f"https://graph.facebook.com/v21.0/{creation_id}"
                container_ready = False
                for attempt in range(12):
                    s_resp = requests.get(
                        status_url,
                        params={"fields": "status_code,status", "access_token": access_token},
                        timeout=20,
                    )
                    if s_resp.status_code != 200:
                        return {
                            "success": False,
                            "ambiguous": False,
                            "delivery_mode": "official_api",
                            "error": f"Meta Reel status check failed (HTTP {s_resp.status_code}): {s_resp.text[:200]}",
                        }
                    s_data = s_resp.json()
                    code = str(s_data.get("status_code") or "").upper()
                    if code == "FINISHED":
                        container_ready = True
                        break
                    if code in ("ERROR", "EXPIRED"):
                        return {
                            "success": False,
                            "ambiguous": False,
                            "delivery_mode": "official_api",
                            "error": f"Meta Reel container failed ({code}): {s_data.get('status') or 'Processing error'}",
                        }
                    if attempt < 11:
                        time.sleep(2)
                if not container_ready:
                    return {
                        "success": False,
                        "ambiguous": False,
                        "delivery_mode": "official_api",
                        "error": "Meta Reel video processing did not finish in time; retry publishing shortly.",
                    }

            pub_url = f"https://graph.facebook.com/v21.0/{ig_business_id}/media_publish"
            p_resp = requests.post(pub_url, data={"creation_id": creation_id, "access_token": access_token}, timeout=30)
            p_data = p_resp.json()
            if p_resp.status_code == 200 and p_data.get("id"):
                return {
                    "success": True,
                    "ambiguous": False,
                    "post_id": str(p_data["id"]),
                    "delivery_mode": "official_api",
                    "media_type": "reel" if is_video else "image",
                }
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": f"Meta Graph media_publish failed: {p_data.get('error', {}).get('message', p_resp.text[:200])}",
            }
        except requests.Timeout as e:
            return {"success": False, "ambiguous": True, "delivery_mode": "official_api", "error": f"Meta Graph API timeout: {e}"}
        except Exception as e:
            return {"success": False, "ambiguous": False, "delivery_mode": "official_api", "error": str(e)}

    @staticmethod
    def _publish_linkedin_official(access_token: str, author_urn: str, caption: str) -> dict[str, Any]:
        if not author_urn.startswith("urn:li:"):
            author_urn = f"urn:li:person:{author_urn}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0",
            "LinkedIn-Version": "202405",
        }
        body = {
            "author": author_urn,
            "commentary": caption,
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        try:
            resp = requests.post("https://api.linkedin.com/rest/posts", json=body, headers=headers, timeout=30)
            if resp.status_code in (200, 201):
                post_urn = resp.headers.get("x-restli-id") or resp.headers.get("X-RestLi-Id") or f"li_{uuid.uuid4().hex[:10]}"
                return {"success": True, "ambiguous": False, "post_id": post_urn, "delivery_mode": "official_api"}
            return {
                "success": False,
                "ambiguous": False,
                "delivery_mode": "official_api",
                "error": f"LinkedIn API HTTP {resp.status_code}: {resp.text[:250]}",
            }
        except requests.Timeout as e:
            return {"success": False, "ambiguous": True, "delivery_mode": "official_api", "error": f"LinkedIn API timeout: {e}"}
        except Exception as e:
            return {"success": False, "ambiguous": False, "delivery_mode": "official_api", "error": str(e)}
