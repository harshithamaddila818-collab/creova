import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Optional

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core.config import config
from creova.agents import UPLOAD_DIR, creova_orchestrator
from creova.media_generator import ai_media_generator
from creova.platform_routes import create_platform_router
from creova.scheduler_utils import IST, compute_next_ist_slot, compute_next_local_slot, to_ist_label, to_utc_iso, utc_now
from creova.security import decode_session_token

logger = logging.getLogger("CreovaAPI")

_scheduler = None


class Mode1ScheduleRequest(BaseModel):
    platforms: list[str] = Field(default_factory=lambda: ["instagram"])
    caption: str = Field(..., min_length=1)
    frequency: str = Field(default="daily", pattern="^(daily|weekly|custom)$")
    publish_time_ist: str = Field(default="19:00")
    days_of_week: list[str] = Field(default_factory=list)
    custom_dates: list[str] = Field(default_factory=list)
    approval_mode: str = Field(default="already_approved", pattern="^(already_approved|require_approval)$")
    title: str = ""
    media_path: str = ""
    media_url: str = ""
    media_type: str = ""


class Mode2QueuePost(BaseModel):
    title: str = ""
    caption: str
    platform: Optional[str] = None
    media_type: str = "text"
    media_path: str = ""
    media_url: str = ""


class Mode2QueueRequest(BaseModel):
    posts: list[Mode2QueuePost] = Field(default_factory=list)
    raw_batch_text: str = ""
    default_platform: str = "instagram"
    publish_time_ist: str = "19:00"
    start_date_ist: Optional[str] = None
    approval_mode: str = Field(default="already_approved", pattern="^(already_approved|require_approval)$")


class Mode3GenerateRequest(BaseModel):
    topic_or_content: str = Field(..., min_length=2)
    platforms: list[str] = Field(default_factory=lambda: ["instagram", "linkedin"])
    frequency: str = Field(default="daily", pattern="^(daily|weekly|custom)$")
    publish_time_ist: str = "19:00"
    media_path: str = ""
    media_url: str = ""
    include_video: bool = False
    duration_seconds: Optional[float] = Field(default=None, ge=5, le=180)
    scene_count: Optional[int] = Field(default=None, ge=2, le=15)
    voiceover_enabled: bool = True
    voice: str = "professional_female"
    language: str = "en"
    music_enabled: bool = True
    music_mood: str = "educational"
    visual_style: str = "cinematic"


class ApproveItemRequest(BaseModel):
    caption: Optional[str] = None
    platform: Optional[str] = None
    publish_time_ist: Optional[str] = None
    scheduled_date_ist: Optional[str] = None
    timezone_name: Optional[str] = None
    hashtags: Optional[list[str]] = None
    media_path: Optional[str] = None
    media_url: Optional[str] = None
    media_type: Optional[str] = None


class UpdateItemRequest(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    platform: Optional[str] = None
    publish_status: Optional[str] = None
    publish_time_ist: Optional[str] = None
    scheduled_date_ist: Optional[str] = None


def _parse_batch_text(raw_batch_text: str) -> list[dict[str, Any]]:
    text = (raw_batch_text or "").strip()
    if not text:
        return []
    if "\n---\n" in text or "\r\n---\r\n" in text:
        chunks = [c.strip() for c in re.split(r"\r?\n---\r?\n", text) if c.strip()]
    else:
        chunks = [c.strip() for c in text.splitlines() if c.strip()]
    return [{"caption": chunk, "title": chunk.splitlines()[0][:80]} for chunk in chunks]


def create_app(orchestrator=None, start_scheduler: bool = True) -> FastAPI:
    orch = orchestrator or creova_orchestrator

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        global _scheduler
        try:
            orch.recover_on_startup()
        except Exception as e:
            logger.warning(f"Startup recovery skipped: {e}")
        if start_scheduler:
            try:
                from apscheduler.schedulers.background import BackgroundScheduler

                _scheduler = BackgroundScheduler(timezone="UTC")
                _scheduler.add_job(
                    orch.run_monitor_tick,
                    "interval",
                    seconds=30,
                    id="creova_monitor_tick",
                    replace_existing=True,
                )
                _scheduler.start()
                logger.info("CREOVA APScheduler monitor started (30s interval).")
            except Exception as e:
                logger.warning(f"APScheduler startup skipped: {e}")
        yield
        if _scheduler:
            try:
                _scheduler.shutdown(wait=False)
            except Exception:
                pass
            _scheduler = None

    app = FastAPI(
        title="CREOVA Autonomous Content Automation API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(create_platform_router(orch))

    @app.get("/api/health")
    def health():
        conn_status = orch.connectors.get_connector_status(1)
        settings = orch.store.get_automation_settings(1)
        return {
            "status": "ok",
            "service": "CREOVA",
            "api_version": "2026-12-12-v3",
            "video_engine": bool(ai_media_generator._find_ffmpeg()),
            "tagline": "Create Once. Grow Everywhere. Automate Your Digital Presence.",
            "timezone": (settings or {}).get("timezone") or config.TIMEZONE,
            "now_ist": to_ist_label(utc_now()),
            "scheduler_running": bool(_scheduler and _scheduler.running),
            "automation_status": (settings or {}).get("automation_status") or "not_configured",
            "connectors": {
                "linkedin": conn_status["linkedin"]["connected"],
                "instagram": conn_status["instagram"]["connected"],
                "linkedin_mode": conn_status["linkedin"]["mode"],
                "instagram_mode": conn_status["instagram"]["mode"],
                "telegram": bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID),
                "llm_provider": config.LLM_PROVIDER,
            },
        }

    @app.post("/api/uploads")
    async def upload_media(file: UploadFile = File(...)):
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(data) > 50 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File exceeds 50MB limit.")
        saved = orch.intake.save_uploaded_bytes(file.filename or "media.bin", data)
        orch.store.add_log("ContentIntakeAgent", f"Uploaded {saved['filename']} ({saved['media_type']}).")
        return saved

    @app.get("/uploads/{filename}")
    def serve_upload(filename: str):
        safe_name = os.path.basename(filename)
        file_path = UPLOAD_DIR / safe_name
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Media file not found")
        ext = file_path.suffix.lower()
        explicit_mimes = {
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".m4v": "video/x-m4v",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }
        return FileResponse(str(file_path), media_type=explicit_mimes.get(ext))

    @app.post("/api/mode1/schedule")
    def mode1_schedule(req: Mode1ScheduleRequest):
        try:
            return orch.create_mode1_schedule(
                platforms=req.platforms,
                caption=req.caption,
                frequency=req.frequency,
                publish_time_ist=req.publish_time_ist,
                days_of_week=req.days_of_week,
                custom_dates=req.custom_dates,
                approval_mode=req.approval_mode,
                title=req.title,
                media_path=req.media_path,
                media_url=req.media_url,
                media_type=req.media_type,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            logger.exception("Mode 3 generation failed")
            raise HTTPException(status_code=500, detail=f"Video/content generation failed: {e}")

    @app.post("/api/mode2/queue")
    def mode2_queue(req: Mode2QueueRequest):
        posts_payload = [p.model_dump() for p in req.posts]
        if not posts_payload and req.raw_batch_text.strip():
            posts_payload = _parse_batch_text(req.raw_batch_text)
        try:
            return orch.create_mode2_queue(
                posts=posts_payload,
                default_platform=req.default_platform,
                publish_time_ist=req.publish_time_ist,
                start_date_ist=req.start_date_ist,
                approval_mode=req.approval_mode,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            logger.exception("Mode 3 generation failed")
            raise HTTPException(status_code=500, detail=f"Video/content generation failed: {e}")

    @app.post("/api/mode3/generate")
    def mode3_generate(req: Mode3GenerateRequest):
        try:
            return orch.generate_mode3_drafts(
                topic_or_content=req.topic_or_content,
                platforms=req.platforms,
                frequency=req.frequency,
                publish_time_ist=req.publish_time_ist,
                media_path=req.media_path,
                media_url=req.media_url,
                include_video=req.include_video,
                duration_seconds=req.duration_seconds,
                scene_count=req.scene_count,
                voiceover_enabled=req.voiceover_enabled,
                voice=req.voice,
                language=req.language,
                music_enabled=req.music_enabled,
                music_mood=req.music_mood,
                visual_style=req.visual_style,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            logger.exception("Mode 3 generation failed")
            raise HTTPException(status_code=500, detail=f"Video/content generation failed: {e}")

    @app.get("/api/items")
    def list_items(
        mode: Optional[str] = None,
        platform: Optional[str] = None,
        publish_status: Optional[str] = None,
        approval_status: Optional[str] = None,
    ):
        return {
            "items": orch.store.list_items(
                mode=mode,
                platform=platform,
                publish_status=publish_status,
                approval_status=approval_status,
            )
        }

    @app.post("/api/items/{item_id}/approve")
    def approve_item(item_id: int, req: ApproveItemRequest):
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")

        utc_iso = None
        ist_label = None
        if req.publish_time_ist:
            tz_name = req.timezone_name or existing.get("timezone") or "Asia/Kolkata"
            if tz_name == "Asia/Kolkata":
                utc_iso, ist_label = compute_next_ist_slot(
                    publish_time_ist=req.publish_time_ist,
                    frequency="daily",
                    start_date_ist=req.scheduled_date_ist,
                )
            else:
                utc_iso, ist_label = compute_next_local_slot(
                    publish_time_local=req.publish_time_ist,
                    tz_name=tz_name,
                    frequency="daily",
                    start_date_local=req.scheduled_date_ist,
                )

        updated = orch.store.approve_item(
            item_id,
            caption=req.caption,
            platform=req.platform,
            scheduled_for_utc=utc_iso,
            scheduled_for_ist=ist_label,
            hashtags=req.hashtags,
            media_path=req.media_path,
            media_url=req.media_url,
            media_type=req.media_type,
        )
        orch.store.add_log(
            "SchedulingAgent",
            f"Approved Item #{item_id} and moved it into the automatic publishing queue.",
            level="success",
            item_id=item_id,
        )
        return {"item": updated}

    @app.patch("/api/items/{item_id}")
    def update_item(item_id: int, req: UpdateItemRequest):
        existing = orch.store.get_item(item_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Item not found")

        utc_iso = None
        ist_label = None
        if req.publish_time_ist:
            utc_iso, ist_label = compute_next_ist_slot(
                publish_time_ist=req.publish_time_ist,
                frequency="daily",
                start_date_ist=req.scheduled_date_ist,
            )

        updated = orch.store.update_item(
            item_id,
            title=req.title,
            caption=req.caption,
            platform=req.platform,
            publish_status=req.publish_status,
            scheduled_for_utc=utc_iso,
            scheduled_for_ist=ist_label,
        )
        orch.store.add_log("SchedulingAgent", f"Updated Item #{item_id} (status={updated.get('publish_status')}).", item_id=item_id)
        return {"item": updated}

    @app.delete("/api/items/{item_id}")
    def delete_item(item_id: int):
        if not orch.store.delete_item(item_id):
            raise HTTPException(status_code=404, detail="Item not found")
        orch.store.add_log("SchedulingAgent", f"Deleted Item #{item_id}.", item_id=item_id)
        return {"deleted": True, "id": item_id}

    @app.post("/api/items/{item_id}/publish-now")
    def publish_now(item_id: int):
        item = orch.store.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        if item["approval_status"] != "approved":
            raise HTTPException(status_code=400, detail="AI/pending drafts must be approved before publishing.")
        return orch.publisher.publish_item(item_id)

    @app.post("/api/items/{item_id}/retry")
    def retry_item(item_id: int):
        item = orch.store.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        if item["publish_status"] == "publish_unknown":
            raise HTTPException(status_code=409, detail="Item status is uncertain; manual check required to prevent duplicate posts.")
        return orch.publisher.publish_item(item_id)

    @app.get("/api/schedules")
    def list_schedules():
        return {"schedules": orch.store.list_schedules()}

    @app.patch("/api/schedules/{schedule_id}/toggle")
    def toggle_schedule(schedule_id: int):
        sched = orch.store.get_schedule(schedule_id)
        if not sched:
            raise HTTPException(status_code=404, detail="Schedule not found")
        new_status = "paused" if sched["status"] == "active" else "active"
        updated = orch.store.update_schedule_status(schedule_id, new_status)
        orch.store.add_log("SchedulingAgent", f"Schedule #{schedule_id} set to {new_status}.", schedule_id=schedule_id)
        return {"schedule": updated}

    @app.get("/api/calendar")
    def get_calendar():
        items = orch.store.list_items(limit=300)
        by_day: dict[str, list[dict]] = {}
        weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        weekly_plan: dict[str, list[dict]] = {day: [] for day in weekdays}

        for item in items:
            utc_str = item.get("scheduled_for_utc")
            if not utc_str:
                continue
            try:
                dt_ist = datetime.fromisoformat(utc_str.replace("Z", "+00:00")).astimezone(IST)
                date_key = dt_ist.strftime("%Y-%m-%d")
                by_day.setdefault(date_key, []).append(item)
                day_name = weekdays[dt_ist.weekday()]
                weekly_plan[day_name].append(item)
            except Exception:
                continue

        return {"calendar": by_day, "weekly_plan": weekly_plan}

    @app.get("/api/logs")
    def list_logs(limit: int = 50):
        return {"logs": orch.store.list_logs(limit=limit)}

    @app.post("/api/monitor/tick")
    def trigger_monitor_tick():
        return orch.run_monitor_tick()

    @app.get("/api/dashboard")
    def dashboard(authorization: Optional[str] = Header(default=None)):
        user = None
        if authorization and authorization.lower().startswith("bearer "):
            payload = decode_session_token(authorization.split(" ", 1)[1].strip())
            if payload:
                user = orch.store.get_user_by_id(int(payload["sub"]))
        if not user:
            user = orch.store.ensure_default_user()
        notifs = orch.store.list_notifications(user_id=user["id"], limit=40)
        return {
            "user": user,
            "preferences": orch.store.get_preferences(user["id"]),
            "automation_settings": orch.store.get_automation_settings(user["id"]),
            "accounts": orch.store.list_connected_accounts(user["id"]),
            "connectors": orch.connectors.get_connector_status(user["id"]),
            "analytics": orch.compute_analytics(user_id=user["id"]),
            "schedules": orch.store.list_schedules(limit=30),
            "items": orch.store.list_items(limit=120),
            "approvals": orch.store.list_approval_requests(user_id=user["id"], limit=60),
            "publishing_logs": orch.store.list_publishing_logs(user_id=user["id"], limit=40),
            "agent_execution_logs": orch.store.list_agent_execution_logs(user_id=user["id"], limit=40),
            "calendar_entries": orch.store.list_calendar_entries(user_id=user["id"], limit=30),
            "notifications": notifs,
            "unread_notifications": sum(1 for n in notifs if not n.get("is_read")),
            "logs": orch.store.list_logs(limit=25),
            "weekly_plan": get_calendar()["weekly_plan"],
        }

    return app


app = create_app()
