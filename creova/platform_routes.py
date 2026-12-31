from typing import Any, Optional

from fastapi import APIRouter, Body, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from creova.media_generator import BRAND_LOGO_PATH, ai_media_generator
from creova.music_engine import MOOD_PROFILES
from creova.voiceover import LANGUAGE_PROFILES, VOICE_PRESETS, VoiceoverGenerationError
from creova.scheduler_utils import (
    COMMON_TIMEZONES,
    compute_next_local_slot,
    get_zone,
    parse_hhmm,
    to_local_label,
    utc_now,
    validate_approval_window,
)
from creova.security import create_session_token, decode_session_token


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3)
    name: str = Field(..., min_length=1)
    password: str = Field(..., min_length=4)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class OnboardingAndSettingsRequest(BaseModel):
    niche: str = Field(..., min_length=2)
    account_description: str = ""
    target_audience: str = "Creators, professionals, and builders"
    platforms: list[str] = Field(default_factory=lambda: ["instagram", "linkedin"])
    content_language: str = "English"
    style_tone: str = "Educational, practical, and authentic"
    content_formats: list[str] = Field(default_factory=lambda: ["text", "image", "carousel", "reel"])
    boundaries: list[str] = Field(default_factory=list)
    frequency: str = Field(default="daily", pattern="^(daily|weekly|custom)$")
    days_of_week: list[str] = Field(default_factory=lambda: ["Mon", "Wed", "Fri"])
    custom_dates: list[str] = Field(default_factory=list)
    timezone: str = "Asia/Kolkata"
    automation_mode: str = Field(default="approval_required", pattern="^(approval_required|fully_automatic)$")
    auto_publish_authorized: bool = False
    approval_time_local: str = "07:00"
    separate_approval_times: bool = False
    ig_approval_time_local: str = "07:00"
    li_approval_time_local: str = "07:00"
    ig_publish_time_local: str = "09:00"
    li_publish_time_local: str = "11:00"
    min_review_window_minutes: int = Field(default=30, ge=5, le=720)
    fallback_rule: str = Field(default="skip", pattern="^(skip|reschedule)$")
    notification_channels: list[str] = Field(default_factory=lambda: ["in_app"])
    notification_email: str = ""
    telegram_chat_id: str = ""
    automation_status: str = Field(default="active", pattern="^(active|paused|stopped)$")


class ConnectAccountRequest(BaseModel):
    platform: str = Field(..., pattern="^(instagram|linkedin)$")
    connection_mode: str = Field(default="sandbox", pattern="^(official_api|publora|sandbox)$")
    account_name: str = ""
    account_handle: str = ""
    external_account_id: str = ""
    access_token: str = ""
    refresh_token: str = ""
    scopes: list[str] = Field(default_factory=list)


class AutomationStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(active|paused|stopped)$")


class RunWorkflowRequest(BaseModel):
    target_date_local: Optional[str] = None
    force: bool = True


class RejectItemRequest(BaseModel):
    reason: str = "Rejected by user during review"


class ReplaceMediaRequest(BaseModel):
    media_path: str = ""
    media_url: str = ""
    media_type: str = "image"


class RescheduleItemRequest(BaseModel):
    publish_time_local: str = "19:00"
    scheduled_date_local: Optional[str] = None
    timezone_name: Optional[str] = None


class GenerateMediaRequest(BaseModel):
    title: str = "CREOVA Visual"
    caption: str = ""
    platform: str = Field(default="instagram", pattern="^(instagram|linkedin)$")
    media_type: str = Field(default="image", pattern="^(image|video|reel)$")
    duration_seconds: Optional[float] = Field(default=None, ge=5, le=180)
    scene_count: Optional[int] = Field(default=None, ge=2, le=15)
    voiceover_enabled: bool = True
    voice: str = "professional_female"
    language: str = "en"
    music_enabled: bool = True
    music_mood: str = "educational"
    visual_style: str = "cinematic"
    background_audio_path: Optional[str] = None
    pillar: str = ""
    visual_suggestion: str = ""
    reel_script: str = ""
    hashtags: list[str] = Field(default_factory=list)
    use_remote: Optional[bool] = None
    theme_idx: Optional[int] = None


class GenerateItemMediaRequest(BaseModel):
    media_type: Optional[str] = Field(default=None, pattern="^(image|video|reel)$")
    duration_seconds: Optional[float] = Field(default=None, ge=5, le=180)
    scene_count: Optional[int] = Field(default=None, ge=2, le=15)
    voiceover_enabled: Optional[bool] = None
    voice: Optional[str] = None
    language: Optional[str] = None
    music_enabled: Optional[bool] = None
    music_mood: Optional[str] = None
    visual_style: Optional[str] = None
    background_audio_path: Optional[str] = None
    use_remote: Optional[bool] = None
    theme_idx: Optional[int] = None
    reel_script: Optional[str] = None


class ShareMediaRequest(BaseModel):
    platforms: list[str] = Field(default_factory=lambda: ["instagram"])
    title: str = ""
    caption: str = Field(..., min_length=1)
    media_path: str = ""
    media_url: str = ""
    media_type: str = ""
    include_video: bool = False
    duration_seconds: Optional[float] = Field(default=None, ge=5, le=180)
    scene_count: Optional[int] = Field(default=None, ge=2, le=15)
    voiceover_enabled: bool = True
    voice: str = "professional_female"
    language: str = "en"
    music_enabled: bool = True
    music_mood: str = "educational"
    visual_style: str = "cinematic"
    publish_now: bool = True
    publish_time_local: str = "19:00"
    timezone_name: str = "Asia/Kolkata"
    use_remote: Optional[bool] = None


class CampaignPlanRequest(BaseModel):
    campaign_topic: str = Field(..., min_length=2)
    days: int = Field(default=7, ge=1, le=30)
    platforms: list[str] = Field(default_factory=lambda: ["instagram", "linkedin"])
    start_date_local: Optional[str] = None
    ig_publish_time_local: str = "09:00"
    li_publish_time_local: str = "11:00"
    timezone_name: str = "Asia/Kolkata"
    approval_mode: str = Field(default="already_approved", pattern="^(already_approved|require_approval)$")
    goal_or_context: str = ""
    videos_per_week: int = Field(default=2, ge=0, le=7)
    voiceover_enabled: bool = True
    voice: str = "professional_female"
    language: str = "en"
    music_enabled: bool = True
    music_mood: str = "educational"
    visual_style: str = "cinematic"
    use_remote_images: Optional[bool] = None


class BrandWatermarkRequest(BaseModel):
    brand_label: str = Field(..., min_length=1, max_length=28)


def create_platform_router(orch) -> APIRouter:
    router = APIRouter(prefix="/api")

    def resolve_user(authorization: Optional[str] = None) -> dict[str, Any]:
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization.split(" ", 1)[1].strip()
            payload = decode_session_token(token)
            if not payload:
                raise HTTPException(status_code=401, detail="Invalid or expired session token.")
            user = orch.store.get_user_by_id(int(payload["sub"]))
            if not user:
                raise HTTPException(status_code=401, detail="User account not found.")
            return user
        return orch.store.ensure_default_user()

    # --- Auth ---
    @router.post("/auth/register")
    def register(req: RegisterRequest):
        if orch.store.get_user_by_email(req.email):
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        try:
            user = orch.store.create_user(req.email, req.name, req.password)
        except VoiceoverGenerationError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Campaign planning failed: {e}")
        token = create_session_token(user["id"], user["email"])
        return {"token": token, "user": user}

    @router.post("/auth/login")
    def login(req: LoginRequest):
        user = orch.store.authenticate_user(req.email, req.password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        token = create_session_token(user["id"], user["email"])
        return {"token": token, "user": user}

    @router.get("/auth/me")
    def auth_me(authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return {"user": user}

    # --- Onboarding & Automation Setup ---
    @router.get("/onboarding")
    def get_onboarding(authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        prefs = orch.store.get_preferences(user["id"])
        settings = orch.store.get_automation_settings(user["id"])
        validation = None
        if prefs and settings:
            validation = validate_approval_window(
                automation_mode=settings["automation_mode"],
                platforms=prefs["platforms"],
                approval_time_local=settings["approval_time_local"],
                separate_approval_times=settings["separate_approval_times"],
                ig_approval_time_local=settings["ig_approval_time_local"],
                li_approval_time_local=settings["li_approval_time_local"],
                ig_publish_time_local=settings["ig_publish_time_local"],
                li_publish_time_local=settings["li_publish_time_local"],
                min_review_window_minutes=settings["min_review_window_minutes"],
            )
        return {
            "user": user,
            "preferences": prefs,
            "automation_settings": settings,
            "timezones": COMMON_TIMEZONES,
            "validation": validation,
        }

    def _save_onboarding(req: OnboardingAndSettingsRequest, user: dict[str, Any]) -> dict[str, Any]:
        try:
            get_zone(req.timezone)
            parse_hhmm(req.approval_time_local)
            parse_hhmm(req.ig_approval_time_local)
            parse_hhmm(req.li_approval_time_local)
            parse_hhmm(req.ig_publish_time_local)
            parse_hhmm(req.li_publish_time_local)
        except VoiceoverGenerationError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Campaign planning failed: {e}")

        valid_platforms = [p for p in req.platforms if p in ("instagram", "linkedin")]
        if not valid_platforms:
            raise HTTPException(status_code=400, detail="Select at least one platform (instagram or linkedin).")

        if req.automation_mode == "fully_automatic" and not req.auto_publish_authorized:
            raise HTTPException(
                status_code=400,
                detail="Explicit authorization is required before enabling Fully Automatic publishing mode.",
            )

        validation = validate_approval_window(
            automation_mode=req.automation_mode,
            platforms=valid_platforms,
            approval_time_local=req.approval_time_local,
            separate_approval_times=req.separate_approval_times,
            ig_approval_time_local=req.ig_approval_time_local,
            li_approval_time_local=req.li_approval_time_local,
            ig_publish_time_local=req.ig_publish_time_local,
            li_publish_time_local=req.li_publish_time_local,
            min_review_window_minutes=req.min_review_window_minutes,
        )

        prefs_payload = {
            "niche": req.niche.strip(),
            "account_description": req.account_description.strip(),
            "target_audience": req.target_audience.strip(),
            "platforms": valid_platforms,
            "content_language": req.content_language.strip() or "English",
            "style_tone": req.style_tone.strip() or "Educational, practical, and authentic",
            "content_formats": req.content_formats or ["text", "image", "carousel", "reel"],
            "boundaries_json": req.boundaries,
            "onboarding_completed": True,
        }
        profile = orch.master.niche_agent.analyze(prefs_payload)
        prefs_payload["niche_profile_json"] = profile
        saved_prefs = orch.store.upsert_preferences(user["id"], prefs_payload)

        saved_settings = orch.store.upsert_automation_settings(
            user["id"],
            {
                "automation_mode": req.automation_mode,
                "auto_publish_authorized": req.auto_publish_authorized,
                "frequency": req.frequency,
                "days_of_week": req.days_of_week,
                "custom_dates": req.custom_dates,
                "timezone": req.timezone,
                "approval_time_local": req.approval_time_local,
                "separate_approval_times": req.separate_approval_times,
                "ig_approval_time_local": req.ig_approval_time_local,
                "li_approval_time_local": req.li_approval_time_local,
                "ig_publish_time_local": req.ig_publish_time_local,
                "li_publish_time_local": req.li_publish_time_local,
                "min_review_window_minutes": req.min_review_window_minutes,
                "fallback_rule": req.fallback_rule,
                "notification_channels": req.notification_channels or ["in_app"],
                "notification_email": req.notification_email.strip(),
                "telegram_chat_id": req.telegram_chat_id.strip(),
                "automation_status": req.automation_status,
            },
        )
        orch.store.add_log(
            "NicheUnderstandingAgent",
            f"Saved automation strategy for '{req.niche}' ({req.automation_mode}, tz={req.timezone}).",
            level="success",
        )
        return {
            "preferences": saved_prefs,
            "automation_settings": saved_settings,
            "validation": validation,
        }

    @router.post("/onboarding")
    def save_onboarding(req: OnboardingAndSettingsRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return _save_onboarding(req, user)

    @router.put("/automation/settings")
    def update_automation_settings(req: OnboardingAndSettingsRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return _save_onboarding(req, user)

    @router.post("/automation/status")
    def set_automation_status(req: AutomationStatusRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        settings = orch.store.get_automation_settings(user["id"])
        if not settings:
            raise HTTPException(status_code=400, detail="Complete Initial Automation Setup first.")
        updated = orch.store.set_automation_status(user["id"], req.status)
        orch.store.add_log("MasterOrchestratorAgent", f"Automation status changed to '{req.status}'.", level="info")
        return {"automation_settings": updated}

    # --- Connected Social Accounts ---
    @router.get("/accounts")
    def list_accounts(authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return {
            "accounts": orch.store.list_connected_accounts(user["id"]),
            "connectors": orch.connectors.get_connector_status(user["id"]),
        }

    @router.post("/accounts/connect")
    def connect_account(req: ConnectAccountRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        if req.connection_mode == "official_api" and not (req.access_token and req.external_account_id):
            raise HTTPException(
                status_code=400,
                detail="Official API connection requires both an OAuth access token and platform account ID / URN.",
            )
        account = orch.store.upsert_connected_account(
            user_id=user["id"],
            platform=req.platform,
            account_name=req.account_name or f"{req.platform.title()} ({req.connection_mode})",
            account_handle=req.account_handle or f"@creova_{req.platform}",
            external_account_id=req.external_account_id or f"{req.connection_mode}_{req.platform}",
            auth_provider=req.connection_mode,
            access_token=req.access_token,
            refresh_token=req.refresh_token,
            scopes=req.scopes or (["instagram_basic", "instagram_content_publish"] if req.platform == "instagram" else ["w_member_social"]),
            connection_mode=req.connection_mode,
            status="connected",
        )
        orch.store.add_log(
            "MasterOrchestratorAgent",
            f"Connected {req.platform.title()} account in {req.connection_mode} mode.",
            level="success",
        )
        return {"account": account, "connectors": orch.connectors.get_connector_status(user["id"])}

    @router.delete("/accounts/{platform}")
    def disconnect_account(platform: str, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        orch.store.disconnect_account(user["id"], platform)
        return {"disconnected": True, "platform": platform}

    # --- Brand Logo & Watermark ---
    @router.get("/brand")
    def get_brand_settings():
        label = orch.store.db.get_bot_state("brand_watermark_label") or "CREOVA"
        return {
            "brand_label": label,
            "has_custom_logo": BRAND_LOGO_PATH.exists(),
            "logo_url": "/api/brand/logo" if BRAND_LOGO_PATH.exists() else "",
        }

    @router.post("/brand/watermark")
    def set_brand_watermark(req: BrandWatermarkRequest):
        clean_label = req.brand_label.strip()[:28]
        orch.store.db.set_bot_state("brand_watermark_label", clean_label)
        orch.store.add_log("MediaAgent", f"Updated image/video watermark label to '{clean_label}'.", level="success")
        return {"brand_label": clean_label}

    @router.post("/brand/logo")
    async def upload_brand_logo(file: UploadFile = File(...)):
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded logo is empty.")
        BRAND_LOGO_PATH.parent.mkdir(parents=True, exist_ok=True)
        BRAND_LOGO_PATH.write_bytes(data)
        orch.store.add_log("MediaAgent", "Uploaded custom brand logo for image/video watermarks.", level="success")
        return {"has_custom_logo": True, "logo_url": "/api/brand/logo"}

    @router.get("/brand/logo")
    def serve_brand_logo():
        if not BRAND_LOGO_PATH.exists():
            raise HTTPException(status_code=404, detail="No custom brand logo uploaded")
        return FileResponse(str(BRAND_LOGO_PATH))

    # --- Multi-Agent Workflow & Approval Inbox ---
    @router.post("/workflow/run")
    def run_workflow(req: RunWorkflowRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        try:
            return orch.master.run_daily_workflow(
                user_id=user["id"],
                target_date_local=req.target_date_local,
                force=req.force,
            )
        except VoiceoverGenerationError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Campaign planning failed: {e}")

    @router.get("/approvals")
    def list_approvals(status: Optional[str] = None, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return {"approvals": orch.store.list_approval_requests(user_id=user["id"], status=status)}

    @router.post("/items/{item_id}/reject")
    def reject_item(item_id: int, req: RejectItemRequest):
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")
        updated = orch.store.reject_item(item_id, reason=req.reason)
        orch.store.add_log("ApprovalAgent", f"Rejected Item #{item_id}: {req.reason}", level="warning", item_id=item_id)
        return {"item": updated}

    @router.post("/items/{item_id}/replace-media")
    def replace_media(item_id: int, req: ReplaceMediaRequest):
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")
        updated = orch.store.update_item(
            item_id,
            media_path=req.media_path,
            media_url=req.media_url,
            media_type=req.media_type,
        )
        orch.store.add_log("MediaAgent", f"Replaced media on Item #{item_id} ({req.media_type}).", item_id=item_id)
        return {"item": updated}

    @router.get("/video/options")
    def get_video_studio_options():
        return {
            "voices": [{"id": k, "label": v["label"]} for k, v in VOICE_PRESETS.items()],
            "languages": [{"id": k, "name": v["name"]} for k, v in LANGUAGE_PROFILES.items()],
            "music_moods": [{"id": k, "label": v["label"]} for k, v in MOOD_PROFILES.items()],
            "visual_styles": [
                {"id": "cinematic", "label": "Cinematic Film"},
                {"id": "warm_studio", "label": "Warm Creator Studio"},
                {"id": "tech_future", "label": "Tech Future Glow"},
                {"id": "editorial_clean", "label": "Editorial Clean"},
            ],
            "defaults": {
                "instagram": {"duration_seconds": 35, "scene_count": 6},
                "linkedin": {"duration_seconds": 50, "scene_count": 8},
                "voiceover_enabled": True,
                "voice": "professional_female",
                "language": "en",
                "music_enabled": True,
                "music_mood": "educational",
                "visual_style": "cinematic",
            },
        }

    def _generate_post_asset(
        *,
        requested_media_type: str,
        title: str,
        caption: str,
        platform: str,
        pillar: str = "",
        visual_suggestion: str = "",
        reel_script: str = "",
        hashtags: Optional[list[str]] = None,
        duration_seconds: Optional[float] = None,
        scene_count: Optional[int] = None,
        voiceover_enabled: bool = True,
        voice: str = "professional_female",
        language: str = "en",
        music_enabled: bool = True,
        music_mood: str = "educational",
        visual_style: str = "cinematic",
        background_audio_path: Optional[str] = None,
        use_remote: Optional[bool] = None,
        theme_idx: Optional[int] = None,
    ) -> dict[str, Any]:
        norm = (requested_media_type or "image").strip().lower()
        if norm not in ("image", "video", "reel"):
            raise HTTPException(status_code=400, detail="Unsupported media_type. Use 'image' or 'video'.")
        if norm in ("video", "reel"):
            try:
                gen = ai_media_generator.generate_video_for_post(
                    title=title,
                    caption=caption,
                    reel_script=reel_script,
                    platform=platform,
                    pillar=pillar,
                    visual_suggestion=visual_suggestion,
                    duration_seconds=duration_seconds,
                    scene_count=scene_count,
                    voiceover_enabled=voiceover_enabled,
                    voice=voice,
                    language=language,
                    music_enabled=music_enabled,
                    music_mood=music_mood,
                    visual_style=visual_style,
                    background_audio_path=background_audio_path,
                    use_remote=use_remote,
                    theme_idx=theme_idx,
                    allow_image_fallback=False,
                )
            except VoiceoverGenerationError as e:
                raise HTTPException(status_code=500, detail=str(e))
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Video generation failed: {e}")
            if not str(gen.get("media_path", "")).lower().endswith(".mp4") or gen.get("media_type") not in ("video", "reel"):
                raise HTTPException(status_code=500, detail="Video generation failed to produce a valid MP4 file.")
            gen["mime_type"] = "video/mp4"
            return gen

        gen = ai_media_generator.generate_for_post(
            title=title,
            caption=caption,
            platform=platform,
            pillar=pillar,
            visual_suggestion=visual_suggestion,
            hashtags=hashtags,
            use_remote=use_remote,
            theme_idx=theme_idx,
        )
        gen["mime_type"] = gen.get("mime_type") or "image/jpeg"
        return gen

    @router.post("/media/generate")
    def generate_media(req: GenerateMediaRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        gen = _generate_post_asset(
            requested_media_type=req.media_type,
            title=req.title,
            caption=req.caption,
            platform=req.platform,
            pillar=req.pillar,
            visual_suggestion=req.visual_suggestion,
            reel_script=req.reel_script,
            hashtags=req.hashtags,
            duration_seconds=req.duration_seconds,
            scene_count=req.scene_count,
            voiceover_enabled=req.voiceover_enabled,
            voice=req.voice,
            language=req.language,
            music_enabled=req.music_enabled,
            music_mood=req.music_mood,
            visual_style=req.visual_style,
            background_audio_path=req.background_audio_path,
            use_remote=req.use_remote,
            theme_idx=req.theme_idx,
        )
        media_id = orch.store.save_post_media(
            user_id=user["id"],
            media_type=gen["media_type"],
            filename=gen["filename"],
            storage_path=gen["media_path"],
            public_url=gen["media_url"],
            mime_type=gen["mime_type"],
            size_bytes=gen["size_bytes"],
        )
        gen["media_record_id"] = media_id
        orch.store.add_log(
            "MediaAgent",
            f"Generated AI {gen['media_type']} {gen['filename']} ({gen['generator_source']}) for {req.platform}.",
            level="success",
        )
        return gen

    @router.post("/items/{item_id}/generate-media")
    def generate_item_media(
        item_id: int,
        media_type: Optional[str] = Query(default=None),
        duration_seconds: Optional[float] = Query(default=None),
        scene_count: Optional[int] = Query(default=None),
        voiceover_enabled: Optional[bool] = Query(default=None),
        voice: Optional[str] = Query(default=None),
        language: Optional[str] = Query(default=None),
        music_enabled: Optional[bool] = Query(default=None),
        music_mood: Optional[str] = Query(default=None),
        visual_style: Optional[str] = Query(default=None),
        use_remote: Optional[bool] = Query(default=None),
        theme_idx: Optional[int] = Query(default=None),
        body: Optional[GenerateItemMediaRequest] = Body(default=None),
        authorization: Optional[str] = Header(default=None),
    ):
        user = resolve_user(authorization)
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")

        req_media_type = ((body.media_type if body and body.media_type else media_type) or "image").strip().lower()
        if req_media_type not in ("image", "video", "reel"):
            raise HTTPException(status_code=400, detail="Unsupported media_type. Use 'image' or 'video'.")
        eff_duration = body.duration_seconds if (body and body.duration_seconds is not None) else duration_seconds
        eff_scenes = body.scene_count if (body and body.scene_count is not None) else scene_count
        eff_vo = body.voiceover_enabled if (body and body.voiceover_enabled is not None) else (voiceover_enabled if voiceover_enabled is not None else True)
        eff_voice = (body.voice if (body and body.voice) else None) or voice or "professional_female"
        eff_lang = (body.language if (body and body.language) else None) or language or "en"
        eff_music = body.music_enabled if (body and body.music_enabled is not None) else (music_enabled if music_enabled is not None else True)
        eff_mood = (body.music_mood if (body and body.music_mood) else None) or music_mood or "educational"
        eff_style = (body.visual_style if (body and body.visual_style) else None) or visual_style or "cinematic"
        eff_audio = body.background_audio_path if body else None
        eff_use_remote = body.use_remote if (body and body.use_remote is not None) else use_remote
        eff_theme_idx = body.theme_idx if (body and body.theme_idx is not None) else theme_idx
        eff_reel_script = (body.reel_script if (body and body.reel_script) else None) or existing.get("reel_script") or ""

        gen = _generate_post_asset(
            requested_media_type=req_media_type,
            title=existing.get("title") or "CREOVA Post",
            caption=existing.get("caption") or "",
            platform=existing.get("platform") or "instagram",
            pillar=existing.get("pillar") or "",
            visual_suggestion=existing.get("visual_suggestion") or "",
            reel_script=eff_reel_script,
            hashtags=existing.get("hashtags") or [],
            duration_seconds=eff_duration,
            scene_count=eff_scenes,
            voiceover_enabled=eff_vo,
            voice=eff_voice,
            language=eff_lang,
            music_enabled=eff_music,
            music_mood=eff_mood,
            visual_style=eff_style,
            background_audio_path=eff_audio,
            use_remote=eff_use_remote,
            theme_idx=eff_theme_idx,
        )
        update_kwargs: dict[str, Any] = {
            "media_path": gen["media_path"],
            "media_url": gen["media_url"],
            "media_type": gen["media_type"],
        }
        if not existing.get("reel_script") and gen.get("reel_script_text"):
            update_kwargs["reel_script"] = gen["reel_script_text"]
        updated = orch.store.update_item(item_id, **update_kwargs)
        orch.store.save_post_media(
            user_id=user["id"],
            item_id=item_id,
            media_type=gen["media_type"],
            filename=gen["filename"],
            storage_path=gen["media_path"],
            public_url=gen["media_url"],
            mime_type=gen["mime_type"],
            size_bytes=gen["size_bytes"],
        )
        orch.store.add_log(
            "MediaAgent",
            f"Attached AI {gen['media_type']} {gen['filename']} ({gen['generator_source']}) to Item #{item_id}.",
            level="success",
            item_id=item_id,
        )
        return {"item": updated, "media": gen}

    @router.post("/media/share")
    def share_media_to_platforms(req: ShareMediaRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        valid_platforms = [p for p in req.platforms if p in ("instagram", "linkedin")]
        if not valid_platforms:
            raise HTTPException(status_code=400, detail="Choose at least one platform (instagram or linkedin).")

        provided_ref = (req.media_path or req.media_url or "").strip()
        if provided_ref:
            ref_err = orch.media.validate_media_reference(
                media_path=req.media_path,
                media_url=req.media_url,
                media_type=req.media_type,
                platforms=valid_platforms,
            )
            if ref_err:
                raise HTTPException(status_code=400, detail=ref_err)

        utc_iso, local_label = compute_next_local_slot(
            publish_time_local=req.publish_time_local,
            tz_name=req.timezone_name,
            frequency="daily",
        )
        pkg = orch.adapter.adapt(req.caption, platforms=valid_platforms, include_video_script=req.include_video)
        results: list[dict[str, Any]] = []
        wants_video = req.include_video or (req.media_type or "").strip().lower() in ("video", "reel")

        for plat in valid_platforms:
            plat_caption = pkg.instagram_version if (plat == "instagram" and len(valid_platforms) > 1) else (
                pkg.linkedin_version if (plat == "linkedin" and len(valid_platforms) > 1) else req.caption
            )
            m_path = req.media_path
            m_url = req.media_url
            m_meta: Optional[dict[str, Any]] = None

            if not m_path and not m_url:
                gen = _generate_post_asset(
                    requested_media_type="video" if wants_video else "image",
                    title=req.title or pkg.title,
                    caption=plat_caption,
                    platform=plat,
                    reel_script=pkg.reel_script,
                    hashtags=pkg.hashtags,
                    duration_seconds=req.duration_seconds,
                    scene_count=req.scene_count,
                    voiceover_enabled=req.voiceover_enabled,
                    voice=req.voice,
                    language=req.language,
                    music_enabled=req.music_enabled,
                    music_mood=req.music_mood,
                    visual_style=req.visual_style,
                    use_remote=req.use_remote,
                )
                m_path = gen["media_path"]
                m_url = gen["media_url"]
                m_type = gen["media_type"]
                m_meta = gen
            else:
                detected = orch.intake.detect_media_type(m_path or m_url, req.media_type)
                if detected in ("video", "reel"):
                    m_type = "reel" if plat == "instagram" else "video"
                else:
                    m_type = detected or "image"

            item_id = orch.store.create_item(
                user_id=user["id"],
                mode="upload_schedule",
                title=(req.title or pkg.title)[:80],
                platform=plat,
                media_type=m_type,
                raw_input=req.caption,
                caption=plat_caption,
                hashtags=pkg.hashtags,
                reel_script=pkg.reel_script if (m_type in ("reel", "video") and plat == "instagram") else "",
                media_path=m_path,
                media_url=m_url,
                approval_status="approved",
                publish_status="scheduled",
                scheduled_for_utc=utc_iso,
                scheduled_for_ist=local_label,
                timezone_name=req.timezone_name,
            )
            if m_meta:
                orch.store.save_post_media(
                    user_id=user["id"],
                    item_id=item_id,
                    media_type=m_meta["media_type"],
                    filename=m_meta["filename"],
                    storage_path=m_meta["media_path"],
                    public_url=m_meta["media_url"],
                    mime_type=m_meta["mime_type"],
                    size_bytes=m_meta["size_bytes"],
                )
            if req.publish_now:
                pub_res = orch.publisher.publish_item(item_id)
                results.append(pub_res)
            else:
                results.append({"ok": True, "item": orch.store.get_item(item_id)})

        return {"results": results}

    @router.post("/campaigns/plan")
    def plan_campaign(req: CampaignPlanRequest, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        try:
            get_zone(req.timezone_name)
            parse_hhmm(req.ig_publish_time_local)
            parse_hhmm(req.li_publish_time_local)
            return orch.campaign_planner.plan_and_schedule_campaign(
                user_id=user["id"],
                campaign_topic=req.campaign_topic,
                days=req.days,
                platforms=req.platforms,
                start_date_local=req.start_date_local,
                ig_publish_time_local=req.ig_publish_time_local,
                li_publish_time_local=req.li_publish_time_local,
                timezone_name=req.timezone_name,
                approval_mode=req.approval_mode,
                goal_or_context=req.goal_or_context,
                videos_per_week=req.videos_per_week,
                voiceover_enabled=req.voiceover_enabled,
                voice=req.voice,
                language=req.language,
                music_enabled=req.music_enabled,
                music_mood=req.music_mood,
                visual_style=req.visual_style,
                use_remote_images=req.use_remote_images,
            )
        except VoiceoverGenerationError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Campaign planning failed: {e}")

    @router.post("/items/{item_id}/reschedule")
    def reschedule_item(item_id: int, req: RescheduleItemRequest):
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")
        tz_name = req.timezone_name or existing.get("timezone") or "Asia/Kolkata"
        try:
            utc_iso, local_label = compute_next_local_slot(
                publish_time_local=req.publish_time_local,
                tz_name=tz_name,
                frequency="daily",
                start_date_local=req.scheduled_date_local,
            )
        except VoiceoverGenerationError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Campaign planning failed: {e}")
        updated = orch.store.update_item(
            item_id,
            scheduled_for_utc=utc_iso,
            scheduled_for_ist=local_label,
            timezone=tz_name,
            approval_deadline_utc=utc_iso,
        )
        orch.store.add_log("SchedulingAgent", f"Rescheduled Item #{item_id} to {local_label}.", item_id=item_id)
        return {"item": updated}

    # --- Publishing Logs, Analytics, Calendar, Notifications ---
    @router.get("/publishing-logs")
    def get_publishing_logs(limit: int = 80, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return {"publishing_logs": orch.store.list_publishing_logs(user_id=user["id"], limit=limit)}

    @router.get("/analytics")
    def get_analytics(authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        return {
            "summary": orch.compute_analytics(user_id=user["id"]),
            "agent_execution_logs": orch.store.list_agent_execution_logs(user_id=user["id"], limit=60),
            "calendar_entries": orch.store.list_calendar_entries(user_id=user["id"], limit=30),
            "now_local": to_local_label(
                utc_now(),
                (orch.store.get_automation_settings(user["id"]) or {}).get("timezone", "Asia/Kolkata"),
            ),
        }

    @router.get("/notifications")
    def get_notifications(limit: int = 50, authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        items = orch.store.list_notifications(user_id=user["id"], limit=limit)
        unread = sum(1 for n in items if not n.get("is_read"))
        return {"notifications": items, "unread_count": unread}

    @router.post("/notifications/{notif_id}/read")
    def mark_notif_read(notif_id: int):
        orch.store.mark_notification_read(notif_id)
        return {"ok": True}

    @router.post("/notifications/read-all")
    def mark_all_read(authorization: Optional[str] = Header(default=None)):
        user = resolve_user(authorization)
        count = orch.store.mark_all_notifications_read(user["id"])
        return {"marked": count}

    return router
