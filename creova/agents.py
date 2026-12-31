import json
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from core.config import config
from creova.campaign_planner import CampaignPlannerAgent
from creova.caption_optimizer import format_high_reach_caption, generate_reach_hashtags, strip_markdown
from creova.connectors import SocialConnectorManager
from creova.media_generator import ai_media_generator
from creova.multi_agents import MasterOrchestratorAgent
from creova.notifications import NotificationService
from creova.scheduler_utils import compute_next_ist_slot, compute_queue_slots, compute_retry_time, to_utc_iso, utc_now
from creova.store import CreovaStore
from lib.publora_client import publora_client

logger = logging.getLogger(__name__)

UPLOAD_DIR = config.DATA_DIR / "user_uploads"
ALLOWED_PLATFORMS = {"instagram", "linkedin", "youtube_short"}


@dataclass
class AdaptedPackage:
    title: str
    instagram_version: str
    linkedin_version: str
    hashtags: list[str]
    reel_script: str


class ContentIntakeAgent:
    """Receives media, captions, raw text, and batch payloads safely."""

    IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm"}

    def save_uploaded_bytes(self, filename: str, data: bytes) -> dict[str, str]:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", os.path.basename(filename or "upload.bin"))
        unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
        dest = UPLOAD_DIR / unique_name
        dest.write_bytes(data)

        ext = Path(safe_name).suffix.lower()
        if ext in self.VIDEO_EXTS:
            media_type = "reel" if "reel" in safe_name.lower() else "video"
        elif ext in self.IMAGE_EXTS:
            media_type = "image"
        else:
            media_type = "text"

        return {
            "filename": unique_name,
            "media_path": str(dest),
            "media_url": f"/uploads/{unique_name}",
            "media_type": media_type,
        }

    def detect_media_type(self, media_path: str = "", requested_type: str = "") -> str:
        clean_path = (media_path or "").split("?")[0].split("#")[0]
        ext = Path(clean_path).suffix.lower() if clean_path else ""
        if ext in self.VIDEO_EXTS:
            return "reel" if (requested_type or "").lower() == "reel" else "video"
        if ext in self.IMAGE_EXTS:
            return "image"
        if requested_type:
            return requested_type.lower()
        return "text"


class ContentAdaptationAndCaptionAgent:
    """Prepares Instagram/LinkedIn high-reach captions, hashtags, and Reel scripts using LLM with deterministic fallback."""

    @staticmethod
    def _fallback_package(
        topic_or_text: str,
        platforms: Optional[list[str]] = None,
        include_video_script: bool = False,
    ) -> AdaptedPackage:
        plats = set(platforms or ["instagram", "linkedin"])
        clean = strip_markdown(topic_or_text or "Daily Creator Update")
        title = clean.splitlines()[0][:80]
        ig_caption, ig_tags = format_high_reach_caption(clean, platform="instagram", use_llm=False) if "instagram" in plats else ("", [])
        li_post, li_tags = format_high_reach_caption(clean, platform="linkedin", use_llm=False) if "linkedin" in plats else ("", [])
        hashtags = ig_tags or li_tags
        reel_script = (
            "[0-3s Hook] Stop scrolling — this changes how you work every day.\n"
            f"[3-20s Story] Here is how {title} turns a complex idea into a clear, repeatable workflow.\n"
            "[20-30s CTA] Save this workflow and drop your questions in the comments."
        ) if (include_video_script and "instagram" in plats) else ""
        return AdaptedPackage(
            title=title,
            instagram_version=ig_caption,
            linkedin_version=li_post,
            hashtags=hashtags,
            reel_script=reel_script,
        )

    def adapt(
        self,
        topic_or_text: str,
        platforms: Optional[list[str]] = None,
        include_video_script: bool = False,
    ) -> AdaptedPackage:
        plats = [p for p in (platforms or ["instagram", "linkedin"]) if p in ALLOWED_PLATFORMS] or ["instagram", "linkedin"]
        plat_set = set(plats)
        clean = strip_markdown(topic_or_text or "")
        if not clean:
            return self._fallback_package("Daily Update", platforms=plats, include_video_script=include_video_script)

        try:
            from lib.llm_client import llm_client

            keys = ['"title": "..."', '"hashtags": ["#tag1", ...]']
            rules = []
            if "instagram" in plat_set:
                keys.append('"instagram_caption": "..."')
                rules.append(
                    "- instagram_caption: line 1 scroll-stopping hook (under 10 words), concrete real-world example or exact steps (NO generic fluff or clichés), "
                    "save/share CTA at the end, followed by 12-15 high-reach discovery + niche hashtags. ZERO markdown asterisks (**)."
                )
            if "linkedin" in plat_set:
                keys.append('"linkedin_post": "..."')
                rules.append(
                    "- linkedin_post: crisp practitioner storytelling (600-1200 chars), strong non-generic opener, specific tools/examples/takeaways with • bullets (NO generic 'most creators lose hours' filler), "
                    "engaging closing question, 4-5 targeted professional hashtags. ZERO markdown asterisks (**)."
                )
            if include_video_script and "instagram" in plat_set:
                keys.append('"reel_script": "..."')
                rules.append("- reel_script: concise 30s script with [0-3s Hook], [3-22s Body], [22-30s CTA].")

            prompt = (
                "You are CREOVA's Content Adaptation & High-Reach Caption Agent.\n"
                f"Generate content ONLY for the requested platform(s): {', '.join(plats)}.\n"
                "Return ONLY valid JSON with these keys:\n"
                "{" + ", ".join(keys) + "}\n\n"
                "Rules:\n" + "\n".join(rules) + f"\n\nInput:\n{clean}"
            )
            raw = llm_client.generate(prompt, temperature=0.55, max_tokens=1200)
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                hashtags = parsed.get("hashtags") or []
                if isinstance(hashtags, str):
                    hashtags = [h.strip() for h in hashtags.split() if h.strip()]
                hashtags = [str(h) for h in hashtags if str(h).strip()]
                primary_plat = "instagram" if "instagram" in plat_set else "linkedin"
                if len(hashtags) < (8 if primary_plat == "instagram" else 3):
                    hashtags = generate_reach_hashtags(clean, platform=primary_plat)

                ig_cap = strip_markdown(str(parsed.get("instagram_caption") or "")) if "instagram" in plat_set else ""
                li_cap = strip_markdown(str(parsed.get("linkedin_post") or "")) if "linkedin" in plat_set else ""
                reel = strip_markdown(str(parsed.get("reel_script") or "")) if (include_video_script and "instagram" in plat_set) else ""
                title = strip_markdown(str(parsed.get("title") or clean.splitlines()[0][:80]))

                ig_ok = ("instagram" not in plat_set) or bool(ig_cap)
                li_ok = ("linkedin" not in plat_set) or bool(li_cap)
                if ig_ok and li_ok:
                    if ig_cap and ig_cap.count("#") < 6:
                        ig_cap = f"{ig_cap}\n\n{' '.join(hashtags[:14])}"
                    return AdaptedPackage(
                        title=title[:80],
                        instagram_version=ig_cap,
                        linkedin_version=li_cap,
                        hashtags=hashtags[:15],
                        reel_script=reel,
                    )
        except Exception as e:
            logger.warning(f"LLM adaptation unavailable, using deterministic fallback: {e}")

        return self._fallback_package(clean, platforms=plats, include_video_script=include_video_script)


class MediaAgent:
    """Validates and resolves platform-compatible media paths/URLs, with AI visual recovery."""

    ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
    ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".m4v"}

    @staticmethod
    def _extract_ext(ref: str) -> str:
        clean = (ref or "").strip().split("?")[0].split("#")[0]
        return Path(clean).suffix.lower() if clean else ""

    @staticmethod
    def _resolve_local_candidate(media_path: str = "", media_url: str = "") -> tuple[str, str]:
        m_path = (media_path or "").strip()
        m_url = (media_url or "").strip()
        if (not m_path or not os.path.exists(m_path)) and m_url.startswith("/uploads/"):
            disk_candidate = UPLOAD_DIR / os.path.basename(m_url.split("?")[0])
            if disk_candidate.exists():
                m_path = str(disk_candidate)
        return m_path, m_url

    def validate_media_reference(
        self,
        *,
        media_path: str = "",
        media_url: str = "",
        media_type: str = "",
        platforms: Optional[list[str]] = None,
    ) -> Optional[str]:
        m_path, m_url = self._resolve_local_candidate(media_path, media_url)
        ref = m_path if (m_path and os.path.exists(m_path)) else (m_path or m_url)
        if not ref:
            return None

        if m_path and not m_path.startswith(("http://", "https://", "/uploads/")) and not os.path.exists(m_path):
            return f"Media file not found on disk: {os.path.basename(m_path)}"
        if m_path and os.path.exists(m_path) and os.path.getsize(m_path) == 0:
            return f"Media file is empty (0 bytes): {os.path.basename(m_path)}"

        if m_url and not m_url.startswith(("/uploads/", "http://", "https://")):
            return "Media URL must start with https://, http://, or /uploads/."

        ext = self._extract_ext(ref)
        plats = set(platforms or ["instagram"])
        if ext == ".gif" and "instagram" in plats:
            return "Instagram does not accept raw GIF files; upload JPG, PNG, or MP4."
        if ext and ext not in (self.ALLOWED_IMAGE_EXTS | self.ALLOWED_VIDEO_EXTS | {".gif"}):
            return f"Unsupported media format '{ext}'. Supported formats: JPG, PNG, WEBP, and MP4/MOV."

        req_type = (media_type or "").strip().lower()
        if ext in self.ALLOWED_VIDEO_EXTS and req_type == "image":
            return "Media type mismatch: MP4/MOV video files cannot be tagged as images."
        if ext in self.ALLOWED_IMAGE_EXTS and req_type in ("video", "reel"):
            return "Media type mismatch: image files cannot be published as videos/Reels."
        return None

    def resolve_for_platform(self, item: dict, platform: str, allow_sandbox_text: bool = False) -> tuple[Optional[str], Optional[str]]:
        media_path, media_url = self._resolve_local_candidate(
            item.get("media_path") or "",
            item.get("media_url") or "",
        )
        candidate = media_path if (media_path and os.path.exists(media_path)) else media_url
        if not candidate and media_path:
            # Provided local media_path does not exist anymore
            return None, f"Attached media file was not found: {os.path.basename(media_path)}"

        item_type = (item.get("media_type") or "").strip().lower()
        if not candidate and item_type in ("video", "reel"):
            return None, "Video/Reel item has no MP4 file or media URL attached."

        if platform == "instagram":
            if not candidate and not allow_sandbox_text:
                return None, "Instagram requires an image (JPG/PNG) or video/Reel (MP4)."
            if candidate:
                err = self.validate_media_reference(
                    media_path=media_path,
                    media_url=media_url,
                    media_type=item_type,
                    platforms=["instagram"],
                )
                if err:
                    return None, err
        elif candidate:
            err = self.validate_media_reference(
                media_path=media_path,
                media_url=media_url,
                media_type=item_type,
                platforms=[platform],
            )
            if err:
                return None, err

        return candidate or None, None

    def ensure_ai_media(self, item: dict, use_remote: Optional[bool] = None) -> dict[str, Any]:
        """Generate and return a guaranteed JPEG visual or MP4 video matching the item's requested media_type."""
        if (item.get("media_type") or "").strip().lower() in ("video", "reel"):
            return ai_media_generator.generate_video_for_post(
                title=item.get("title") or "CREOVA Post",
                caption=item.get("caption") or "",
                reel_script=item.get("reel_script") or "",
                platform=item.get("platform") or "instagram",
                pillar=item.get("pillar") or "",
                visual_suggestion=item.get("visual_suggestion") or "",
                use_remote=use_remote,
                allow_image_fallback=False,
            )
        return ai_media_generator.generate_for_post(
            title=item.get("title") or "CREOVA Post",
            caption=item.get("caption") or "",
            platform=item.get("platform") or "instagram",
            pillar=item.get("pillar") or "",
            visual_suggestion=item.get("visual_suggestion") or "",
            hashtags=item.get("hashtags") or [],
            use_remote=use_remote,
        )


class PublishingAgent:
    """Dispatches approved items through official Meta/LinkedIn/Publora connectors or Sandbox mode with idempotency."""

    def __init__(
        self,
        store: CreovaStore,
        media_agent: Optional[MediaAgent] = None,
        connectors: Optional[SocialConnectorManager] = None,
        notifier: Optional[NotificationService] = None,
    ):
        self.store = store
        self.media_agent = media_agent or MediaAgent()
        self.connectors = connectors or SocialConnectorManager(self.store)
        self.notifier = notifier or NotificationService(self.store)

    @staticmethod
    def _platform_id(platform: str) -> str:
        if platform == "instagram":
            return getattr(publora_client, "instagram_platform_id", "") or config.INSTAGRAM_PLATFORM_ID
        if platform == "linkedin":
            return getattr(publora_client, "platform_id", "") or config.LINKEDIN_PLATFORM_ID
        return ""

    @staticmethod
    def _notify_telegram(text: str):
        try:
            if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
                from lib.telegram_bot import telegram_bot
                telegram_bot.send_message(text)
        except Exception as e:
            logger.debug(f"Telegram notification skipped: {e}")

    def publish_item(self, item_id: int) -> dict[str, Any]:
        item = self.store.get_item(item_id)
        if not item:
            return {"ok": False, "error": "Item not found"}

        if item.get("approval_status") != "approved" or item.get("publish_status") in ("rejected", "skipped"):
            return {"ok": False, "error": "Item requires user approval before publishing"}

        idempotency_key = item.get("idempotency_key") or f"creova-item-{item_id}-{uuid.uuid4().hex[:12]}"
        claimed = self.store.claim_item_for_publishing(item_id, idempotency_key=idempotency_key)
        if not claimed:
            current = self.store.get_item(item_id) or {}
            return {
                "ok": False,
                "error": f"Item already in state '{current.get('publish_status')}' or already published",
                "item": current,
            }

        user_id = claimed.get("user_id") or 1
        platform = claimed["platform"]
        platform_id = self._platform_id(platform)
        account = self.store.get_connected_account(user_id, platform)
        explicit_mode = account.get("connection_mode") if (account and account.get("status") == "connected") else None
        is_sandbox_only = explicit_mode == "sandbox"

        claimed_mtype = (claimed.get("media_type") or "").strip().lower()
        media_ref, media_err = self.media_agent.resolve_for_platform(
            claimed, platform, allow_sandbox_text=is_sandbox_only
        )
        if media_err and "requires an image" in media_err and claimed_mtype not in ("video", "reel"):
            # Self-heal: auto-generate a real AI image so missing/failed image generation never blocks publishing
            try:
                generated = self.media_agent.ensure_ai_media(claimed)
                self.store.update_item(
                    item_id,
                    media_path=generated["media_path"],
                    media_url=generated["media_url"],
                    media_type="image",
                )
                media_ref = generated["media_path"]
                media_err = None
                self.store.add_log(
                    "MediaAgent",
                    f"Auto-generated AI fallback visual ({generated['filename']}) for Item #{item_id} to prevent publish failure.",
                    level="info",
                    item_id=item_id,
                )
            except Exception as gen_exc:
                media_err = f"Media recovery failed: {gen_exc}"

        if media_err:
            retries = (claimed.get("retry_count") or 0) + 1
            updated = self.store.mark_item_result(
                item_id,
                publish_status="failed",
                last_error=media_err,
                retry_count=retries,
                next_retry_at_utc=None,
            )
            self.store.add_publishing_log(
                user_id=user_id, item_id=item_id, platform=platform, action="publish",
                status="failed", delivery_mode="validation", error_message=media_err,
            )
            self.store.add_log("MediaAgent", f"Item #{item_id} blocked: {media_err}", level="error", item_id=item_id)
            return {"ok": False, "error": media_err, "item": updated}

        # Normalize effective media_type from both item record and actual file extension
        ref_ext = self.media_agent._extract_ext(str(media_ref or ""))
        if ref_ext in self.media_agent.ALLOWED_VIDEO_EXTS:
            eff_media_type = "reel" if platform == "instagram" else "video"
        elif ref_ext in self.media_agent.ALLOWED_IMAGE_EXTS:
            eff_media_type = "image"
        else:
            eff_media_type = claimed_mtype or "text"

        if explicit_mode in ("sandbox", "official_api"):
            res = self.connectors.publish(
                user_id=user_id,
                platform=platform,
                caption=claimed["caption"],
                media_ref=media_ref,
                media_type=eff_media_type,
                idempotency_key=claimed.get("idempotency_key") or idempotency_key,
                publora_platform_id=platform_id,
            )
        elif config.PUBLORA_API_KEY and platform_id:
            res = publora_client.publish_or_schedule_post(
                message=claimed["caption"],
                scheduled_time=None,
                image_path=media_ref,
                idempotency_key=claimed.get("idempotency_key") or idempotency_key,
                platforms=[platform_id],
                media_type=eff_media_type,
            )
            if res.get("success"):
                res["delivery_mode"] = "publora"
        else:
            res = self.connectors.publish(
                user_id=user_id,
                platform=platform,
                caption=claimed["caption"],
                media_ref=media_ref,
                media_type=eff_media_type,
                idempotency_key=claimed.get("idempotency_key") or idempotency_key,
                publora_platform_id=platform_id,
            )

        delivery_mode = res.get("delivery_mode") or "official_api"
        settings = self.store.get_automation_settings(user_id)

        if res.get("success"):
            ext_id = str(res.get("post_id") or "")
            now_iso = to_utc_iso(utc_now())
            updated = self.store.mark_item_result(
                item_id,
                publish_status="published",
                external_post_id=ext_id,
                last_error=None,
                published_at_utc=now_iso,
                delivery_mode=delivery_mode,
            )
            self.store.add_publishing_log(
                user_id=user_id, item_id=item_id, platform=platform, action="publish",
                status="published", external_post_id=ext_id, delivery_mode=delivery_mode,
                response_summary=res.get("note") or f"Published via {delivery_mode}",
            )
            self.store.add_log(
                "PublishingAgent",
                f"Published Item #{item_id} to {platform} via {delivery_mode} (external_id={ext_id})",
                level="success",
                item_id=item_id,
                schedule_id=claimed.get("schedule_id"),
            )
            if settings:
                self.notifier.send_publish_notification(
                    user_id=user_id, item=updated, success=True, delivery_mode=delivery_mode, settings=settings
                )
            self._notify_telegram(
                f"✅ <b>CREOVA Published Item #{item_id}</b>\n"
                f"Platform: <b>{platform.title()}</b> ({delivery_mode})\n"
                f"Title: {claimed['title']}"
            )
            return {"ok": True, "item": updated, "delivery_mode": delivery_mode}

        if res.get("ambiguous"):
            err = res.get("error") or "Ambiguous network timeout; auto-retry halted to prevent duplicate posts"
            updated = self.store.mark_item_result(
                item_id,
                publish_status="publish_unknown",
                last_error=err,
                delivery_mode=delivery_mode,
            )
            self.store.add_publishing_log(
                user_id=user_id, item_id=item_id, platform=platform, action="publish",
                status="publish_unknown", delivery_mode=delivery_mode, error_message=err,
            )
            self.store.add_log("MonitoringAgent", f"Item #{item_id} marked publish_unknown: {err}", level="warning", item_id=item_id)
            return {"ok": False, "error": err, "item": updated}

        err = res.get("error") or "Publishing failed"
        retries = (claimed.get("retry_count") or 0) + 1
        max_retries = claimed.get("max_retries") or 3
        next_retry = compute_retry_time(retries) if retries < max_retries else None
        updated = self.store.mark_item_result(
            item_id,
            publish_status="failed",
            last_error=err,
            retry_count=retries,
            next_retry_at_utc=next_retry,
            delivery_mode=delivery_mode,
        )
        self.store.add_publishing_log(
            user_id=user_id, item_id=item_id, platform=platform, action="publish",
            status="failed", delivery_mode=delivery_mode, error_message=err,
        )
        self.store.add_log(
            "MonitoringAgent",
            f"Item #{item_id} failed (attempt {retries}/{max_retries}): {err}",
            level="error",
            item_id=item_id,
        )
        if settings:
            self.notifier.send_publish_notification(
                user_id=user_id, item=updated, success=False, delivery_mode=delivery_mode, settings=settings, error=err
            )
        return {"ok": False, "error": err, "item": updated}


class SchedulingAndMonitoringOrchestrator:
    """Coordinates Mode 1, Mode 2, Mode 3 intake, recurring schedules, due-post dispatch, retries, and analytics."""

    def __init__(self, store: Optional[CreovaStore] = None):
        self.store = store or CreovaStore()
        self.intake = ContentIntakeAgent()
        self.adapter = ContentAdaptationAndCaptionAgent()
        self.media = MediaAgent()
        self.notifier = NotificationService(self.store)
        self.connectors = SocialConnectorManager(self.store)
        self.publisher = PublishingAgent(self.store, self.media, self.connectors, self.notifier)
        self.master = MasterOrchestratorAgent(self.store, self.publisher, self.notifier)
        self.campaign_planner = CampaignPlannerAgent(self.store)

    def recover_on_startup(self) -> int:
        """Recover stuck mid-flight jobs and ensure Instagram items have AI visuals after restart."""
        self.store.ensure_default_user()
        recovered = self.store.recover_stuck_publishing_items()
        healed_media = 0
        for item in self.store.list_items(limit=200):
            err = (item.get("last_error") or "").lower()
            is_failed_missing_img = (
                item.get("publish_status") == "failed"
                and "requires an image" in err
                and item.get("approval_status") == "approved"
            )
            is_active_ig_missing_img = (
                item.get("platform") == "instagram"
                and item.get("publish_status") in ("scheduled", "queued", "pending_approval")
                and not (item.get("media_path") or "").strip()
                and not (item.get("media_url") or "").strip()
            )
            if is_failed_missing_img or is_active_ig_missing_img:
                try:
                    gen = self.media.ensure_ai_media(item, use_remote=False)
                    updates: dict[str, Any] = {
                        "media_path": gen["media_path"],
                        "media_url": gen["media_url"],
                        "media_type": "image",
                    }
                    if is_failed_missing_img:
                        updates["publish_status"] = "scheduled"
                        updates["last_error"] = ""
                        updates["next_retry_at_utc"] = to_utc_iso(utc_now())
                    self.store.update_item(item["id"], **updates)
                    healed_media += 1
                    self.store.add_log(
                        "MediaAgent",
                        f"Attached AI visual ({gen['filename']}) to Item #{item['id']}.",
                        level="info",
                        item_id=item["id"],
                    )
                except Exception as e:
                    logger.warning(f"Could not heal item #{item['id']}: {e}")
        if recovered:
            self.store.add_log("MasterOrchestratorAgent", f"Recovered {recovered} mid-flight item(s) after restart.", level="warning")
        return recovered + healed_media

    def create_mode1_schedule(
        self,
        *,
        platforms: list[str],
        caption: str,
        frequency: str = "daily",
        publish_time_ist: str = "19:00",
        days_of_week: Optional[list[str]] = None,
        custom_dates: Optional[list[str]] = None,
        approval_mode: str = "already_approved",
        title: str = "",
        media_path: str = "",
        media_url: str = "",
        media_type: str = "",
    ) -> dict[str, Any]:
        valid_platforms = [p for p in platforms if p in ALLOWED_PLATFORMS]
        if not valid_platforms:
            raise ValueError("Select at least one valid platform (instagram or linkedin).")

        approval_status = "approved" if approval_mode == "already_approved" else "pending_approval"
        publish_status = "scheduled" if approval_status == "approved" else "queued"
        utc_iso, ist_label = compute_next_ist_slot(
            publish_time_ist=publish_time_ist,
            frequency=frequency,
            days_of_week=days_of_week,
            custom_dates=custom_dates,
        )
        resolved_type = self.intake.detect_media_type(media_path, media_type)
        clean_title = (title or caption.splitlines()[0] if caption else "Scheduled Post")[:80]

        schedule_id = self.store.create_schedule(
            title=clean_title,
            mode="upload_schedule",
            platforms=valid_platforms,
            frequency=frequency,
            publish_time_ist=publish_time_ist,
            days_of_week=days_of_week or [],
            custom_dates=custom_dates or [],
            approval_mode=approval_mode,
            status="active",
            next_run_at_utc=utc_iso,
        )

        created_items: list[dict] = []
        for plat in valid_platforms:
            item_media_path = media_path
            item_media_url = media_url
            item_media_type = resolved_type
            if plat == "instagram" and not item_media_path and not item_media_url:
                gen = ai_media_generator.generate_for_post(
                    title=clean_title,
                    caption=caption,
                    platform=plat,
                    use_remote=False,
                )
                item_media_path = gen["media_path"]
                item_media_url = gen["media_url"]
                item_media_type = gen["media_type"]

            item_id = self.store.create_item(
                schedule_id=schedule_id,
                mode="upload_schedule",
                title=clean_title,
                platform=plat,
                media_type=item_media_type,
                raw_input=caption,
                caption=caption,
                media_path=item_media_path,
                media_url=item_media_url,
                approval_status=approval_status,
                publish_status=publish_status,
                scheduled_for_utc=utc_iso,
                scheduled_for_ist=ist_label,
            )
            created_items.append(self.store.get_item(item_id))

        self.store.add_log(
            "SchedulingAgent",
            f"Mode 1 schedule #{schedule_id} created ({frequency} at {publish_time_ist} IST) for {', '.join(valid_platforms)}.",
            level="info",
            schedule_id=schedule_id,
        )
        return {"schedule": self.store.get_schedule(schedule_id), "items": created_items}

    def create_mode2_queue(
        self,
        *,
        posts: list[dict[str, Any]],
        default_platform: str = "instagram",
        publish_time_ist: str = "19:00",
        start_date_ist: Optional[str] = None,
        approval_mode: str = "already_approved",
    ) -> dict[str, Any]:
        if not posts:
            raise ValueError("Provide at least 1 post for queue automation.")

        approval_status = "approved" if approval_mode == "already_approved" else "pending_approval"
        publish_status = "scheduled" if approval_status == "approved" else "queued"
        slots = compute_queue_slots(len(posts), publish_time_ist, start_date_ist=start_date_ist)

        schedule_id = self.store.create_schedule(
            title=f"{len(posts)}-Day Content Queue",
            mode="queue_batch",
            platforms=[default_platform],
            frequency="daily",
            publish_time_ist=publish_time_ist,
            approval_mode=approval_mode,
            status="active",
            next_run_at_utc=slots[0][0],
        )

        created_items: list[dict] = []
        use_llm_for_small_batch = len(posts) <= 7
        for idx, entry in enumerate(posts):
            raw_caption = str(entry.get("caption") or "").strip()
            if not raw_caption:
                continue
            plat = entry.get("platform") or default_platform
            if plat not in ALLOWED_PLATFORMS:
                plat = default_platform
            title = strip_markdown(str(entry.get("title") or raw_caption.splitlines()[0]))[:80]
            caption, tags = format_high_reach_caption(raw_caption, platform=plat, use_llm=use_llm_for_small_batch)
            utc_iso, ist_label = slots[idx]
            item_media_path = str(entry.get("media_path") or "")
            item_media_url = str(entry.get("media_url") or "")
            item_media_type = str(entry.get("media_type") or "text")
            if plat == "instagram" and not item_media_path and not item_media_url:
                gen = ai_media_generator.generate_for_post(
                    title=title,
                    caption=caption,
                    platform=plat,
                    hashtags=tags,
                    theme_idx=idx,
                )
                item_media_path = gen["media_path"]
                item_media_url = gen["media_url"]
                item_media_type = gen["media_type"]

            item_id = self.store.create_item(
                schedule_id=schedule_id,
                mode="queue_batch",
                title=title,
                platform=plat,
                media_type=item_media_type,
                raw_input=raw_caption,
                caption=caption,
                hashtags=tags,
                media_path=item_media_path,
                media_url=item_media_url,
                approval_status=approval_status,
                publish_status=publish_status,
                scheduled_for_utc=utc_iso,
                scheduled_for_ist=ist_label,
                queue_position=idx + 1,
            )
            created_items.append(self.store.get_item(item_id))

        self.store.add_log(
            "SchedulingAgent",
            f"Mode 2 queue #{schedule_id} loaded {len(created_items)} daily posts starting {slots[0][1]}.",
            level="info",
            schedule_id=schedule_id,
        )
        return {"schedule": self.store.get_schedule(schedule_id), "items": created_items}

    def generate_mode3_drafts(
        self,
        *,
        topic_or_content: str,
        platforms: list[str],
        frequency: str = "daily",
        publish_time_ist: str = "19:00",
        media_path: str = "",
        media_url: str = "",
        include_video: bool = False,
        duration_seconds: Optional[float] = None,
        scene_count: Optional[int] = None,
        voiceover_enabled: bool = True,
        voice: str = "professional_female",
        language: str = "en",
        music_enabled: bool = True,
        music_mood: str = "educational",
        visual_style: str = "cinematic",
    ) -> dict[str, Any]:
        """Mode 3 ALWAYS saves AI-generated drafts as pending_approval before entering the auto-publish queue."""
        valid_platforms = [p for p in platforms if p in ALLOWED_PLATFORMS]
        if not valid_platforms:
            valid_platforms = ["instagram", "linkedin"]

        pkg = self.adapter.adapt(
            topic_or_content,
            platforms=valid_platforms,
            include_video_script=include_video,
        )
        utc_iso, ist_label = compute_next_ist_slot(publish_time_ist=publish_time_ist, frequency=frequency)

        schedule_id = self.store.create_schedule(
            title=pkg.title,
            mode="ai_automation",
            platforms=valid_platforms,
            frequency=frequency,
            publish_time_ist=publish_time_ist,
            approval_mode="require_approval",
            status="active",
            next_run_at_utc=utc_iso,
        )

        created_items: list[dict] = []
        for plat in valid_platforms:
            plat_caption = pkg.instagram_version if plat == "instagram" else pkg.linkedin_version
            item_media_path = media_path
            item_media_url = media_url
            gen_meta: Optional[dict[str, Any]] = None
            detected_type = self.intake.detect_media_type(media_path or media_url) if (media_path or media_url) else "image"
            item_media_type = ("reel" if plat == "instagram" else "video") if detected_type in ("video", "reel") else detected_type

            if not item_media_path and not item_media_url:
                if include_video:
                    gen = ai_media_generator.generate_video_for_post(
                        title=pkg.title,
                        caption=plat_caption,
                        reel_script=pkg.reel_script,
                        platform=plat,
                        duration_seconds=duration_seconds,
                        scene_count=scene_count,
                        voiceover_enabled=voiceover_enabled,
                        voice=voice,
                        language=language,
                        music_enabled=music_enabled,
                        music_mood=music_mood,
                        visual_style=visual_style,
                        allow_image_fallback=False,
                    )
                else:
                    gen = ai_media_generator.generate_for_post(
                        title=pkg.title,
                        caption=plat_caption,
                        platform=plat,
                        hashtags=pkg.hashtags,
                    )
                item_media_path = gen["media_path"]
                item_media_url = gen["media_url"]
                item_media_type = gen["media_type"]
                gen_meta = gen

            item_id = self.store.create_item(
                schedule_id=schedule_id,
                mode="ai_automation",
                title=pkg.title,
                platform=plat,
                media_type=item_media_type,
                raw_input=topic_or_content,
                caption=plat_caption,
                linkedin_version=pkg.linkedin_version if plat == "linkedin" else "",
                instagram_version=pkg.instagram_version if plat == "instagram" else "",
                hashtags=pkg.hashtags,
                reel_script=pkg.reel_script if (include_video and plat == "instagram") else "",
                media_path=item_media_path,
                media_url=item_media_url,
                approval_status="pending_approval",
                publish_status="queued",
                scheduled_for_utc=utc_iso,
                scheduled_for_ist=ist_label,
            )
            if gen_meta:
                self.store.save_post_media(
                    item_id=item_id,
                    media_type=gen_meta["media_type"],
                    filename=gen_meta["filename"],
                    storage_path=gen_meta["media_path"],
                    public_url=gen_meta["media_url"],
                    mime_type=gen_meta.get("mime_type") or ("video/mp4" if gen_meta["media_url"].endswith(".mp4") else "image/jpeg"),
                    size_bytes=gen_meta["size_bytes"],
                )
            created_items.append(self.store.get_item(item_id))

        self.store.add_log(
            "ContentAdaptationAgent",
            f"Mode 3 generated {len(created_items)} AI draft(s) for {', '.join(valid_platforms)} ('{pkg.title}'). Awaiting human approval.",
            level="info",
            schedule_id=schedule_id,
        )
        return {
            "schedule": self.store.get_schedule(schedule_id),
            "platforms": valid_platforms,
            "package": {
                "title": pkg.title,
                "instagram_version": pkg.instagram_version,
                "linkedin_version": pkg.linkedin_version,
                "hashtags": pkg.hashtags,
                "reel_script": pkg.reel_script,
            },
            "items": created_items,
        }

    def _advance_recurring_schedule(self, item: dict):
        """For active recurring Mode 1 daily/weekly schedules, enqueue the next future occurrence once today's dispatches."""
        sched_id = item.get("schedule_id")
        if not sched_id or item.get("mode") != "upload_schedule":
            return
        sched = self.store.get_schedule(sched_id)
        if not sched or sched.get("status") != "active":
            return
        freq = sched.get("frequency")
        if freq not in ("daily", "weekly"):
            return

        existing_future = [
            it for it in self.store.list_items(mode="upload_schedule", limit=200)
            if it.get("schedule_id") == sched_id
            and it.get("platform") == item.get("platform")
            and it.get("publish_status") in ("scheduled", "queued", "publishing")
        ]
        if existing_future:
            return

        ref_utc = utc_now() + timedelta(minutes=1)
        utc_iso, ist_label = compute_next_ist_slot(
            publish_time_ist=sched["publish_time_ist"],
            frequency=freq,
            days_of_week=sched.get("days_of_week") or [],
            now_utc=ref_utc,
        )
        approval_status = "approved" if sched.get("approval_mode") == "already_approved" else "pending_approval"
        publish_status = "scheduled" if approval_status == "approved" else "queued"

        new_id = self.store.create_item(
            schedule_id=sched_id,
            mode="upload_schedule",
            title=item["title"],
            platform=item["platform"],
            media_type=item.get("media_type", "text"),
            raw_input=item.get("raw_input", ""),
            caption=item["caption"],
            media_path=item.get("media_path", ""),
            media_url=item.get("media_url", ""),
            approval_status=approval_status,
            publish_status=publish_status,
            scheduled_for_utc=utc_iso,
            scheduled_for_ist=ist_label,
        )
        self.store.update_schedule_status(sched_id, "active", next_run_at_utc=utc_iso)
        self.store.add_log(
            "SchedulingAgent",
            f"Scheduled next {freq} recurrence (Item #{new_id}) for {ist_label}.",
            level="info",
            item_id=new_id,
            schedule_id=sched_id,
        )

    def run_monitor_tick(self) -> dict[str, Any]:
        """Trigger scheduled approval/planning windows, enforce deadlines, dispatch due approved items, and retry."""
        now_iso = to_utc_iso(utc_now())
        triggered_workflows = self.master.check_scheduled_approval_triggers()
        deadline_actions = self.master.approval_agent.process_expired_deadlines(now_iso)

        due = self.store.get_due_items(now_iso)
        retryable = self.store.get_retryable_items(now_iso)

        paused_users = {
            s["user_id"]
            for s in self.store.list_all_automation_settings()
            if s.get("automation_status") in ("paused", "stopped")
        }

        dispatched = []
        retried = []
        for item in due:
            if (item.get("user_id") or 1) in paused_users and item.get("mode") == "ai_automation":
                continue
            res = self.publisher.publish_item(item["id"])
            if res.get("ok"):
                self.master.analytics_agent.record_post_dispatch_metrics(
                    item.get("user_id") or 1, res.get("item") or item, res.get("delivery_mode") or "official_api"
                )
                self._advance_recurring_schedule(item)
            dispatched.append({"item_id": item["id"], "ok": res.get("ok"), "error": res.get("error")})

        for item in retryable:
            if (item.get("user_id") or 1) in paused_users and item.get("mode") == "ai_automation":
                continue
            res = self.publisher.publish_item(item["id"])
            if res.get("ok"):
                self.master.analytics_agent.record_post_dispatch_metrics(
                    item.get("user_id") or 1, res.get("item") or item, res.get("delivery_mode") or "official_api"
                )
                self._advance_recurring_schedule(item)
            retried.append({"item_id": item["id"], "ok": res.get("ok"), "error": res.get("error")})

        return {
            "checked_at_utc": now_iso,
            "triggered_workflows": len(triggered_workflows),
            "deadline_actions": deadline_actions,
            "due_count": len(due),
            "retry_count": len(retryable),
            "dispatched": dispatched,
            "retried": retried,
        }

    def compute_analytics(self, user_id: int = 1) -> dict[str, Any]:
        items = self.store.list_items(limit=500)
        schedules = self.store.list_schedules(limit=100)

        status_counts: dict[str, int] = {}
        platform_counts: dict[str, int] = {}
        pending_approval = 0
        for item in items:
            st = item.get("publish_status", "unknown")
            status_counts[st] = status_counts.get(st, 0) + 1
            pl = item.get("platform", "unknown")
            platform_counts[pl] = platform_counts.get(pl, 0) + 1
            if item.get("approval_status") == "pending_approval":
                pending_approval += 1

        published = status_counts.get("published", 0)
        failed = status_counts.get("failed", 0)
        attempted = published + failed
        success_rate = round((published / attempted) * 100, 1) if attempted else 100.0

        opt = self.master.optimization_agent.generate_recommendations(user_id=user_id)
        recommendations = list(opt["recommendations"])
        if pending_approval > 0:
            recommendations.insert(
                0,
                f"{pending_approval} draft(s) are waiting for your approval in the Approval Inbox before publishing.",
            )
        if failed > 0:
            recommendations.append(
                f"{failed} item(s) failed and are tracked by the Monitoring Agent for safe idempotent retry."
            )

        eng_summary = self.master.analytics_agent.summarize(user_id=user_id)
        return {
            "total_items": len(items),
            "active_schedules": sum(1 for s in schedules if s.get("status") == "active"),
            "pending_approval": pending_approval,
            "published_count": published,
            "scheduled_count": status_counts.get("scheduled", 0),
            "failed_count": failed,
            "rejected_count": status_counts.get("rejected", 0),
            "skipped_count": status_counts.get("skipped", 0),
            "paused_count": status_counts.get("paused", 0),
            "success_rate_pct": success_rate,
            "by_platform": platform_counts,
            "by_status": status_counts,
            "engagement": eng_summary,
            "recommendations": recommendations,
        }


creova_orchestrator = SchedulingAndMonitoringOrchestrator()
