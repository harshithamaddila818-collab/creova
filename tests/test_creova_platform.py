import gc
import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.config import config
from core.database import Database
from creova.agents import SchedulingAndMonitoringOrchestrator
from creova.api import create_app
from creova.scheduler_utils import compute_next_local_slot, validate_approval_window
from creova.store import CreovaStore


def _fake_synthesize_line(*, text, dest_wav, voice="professional_female", language="en", mood_style="educational", ffmpeg_exe=None):
    """Synthesize a clean audible spoken-length test waveform WAV for offline sandbox verification."""
    import math
    import struct
    import wave

    words = len((text or "").split())
    dur = max(1.4, min(3.8, words * 0.32))
    sr = 24000
    frames = int(dur * sr)
    pcm = bytearray()
    freq = 185.0 if "male" in str(voice) else 235.0
    for idx in range(frames):
        t = idx / float(sr)
        env = min(1.0, t / 0.08) * min(1.0, max(0.0, (dur - t) / 0.08))
        val = int(9000 * env * math.sin(2.0 * math.pi * (freq + 15.0 * math.sin(t * 4.0)) * t))
        pcm.extend(struct.pack("<h", val))
    with wave.open(str(dest_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(pcm))
    return {"provider": "mock_tts_wav", "duration": round(dur, 3), "rms": 6300.0, "voice": voice}


class TestCreovaFullPlatform(unittest.TestCase):
    def setUp(self):
        os.environ["CREOVA_DISABLE_REMOTE_MEDIA"] = "1"
        config.DB_TYPE = "sqlite"
        self.db_path = config.DATA_DIR / f"test_platform_{uuid.uuid4().hex[:8]}.db"
        config.SQLITE_PATH = self.db_path
        self.db = Database()
        self.store = CreovaStore(database=self.db)
        self.orch = SchedulingAndMonitoringOrchestrator(store=self.store)
        self.app = create_app(orchestrator=self.orch, start_scheduler=False)
        self.client = TestClient(self.app)

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            p = self.db_path.with_name(self.db_path.name + suffix)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass

    def test_auth_and_encrypted_oauth_storage(self):
        reg = self.client.post(
            "/api/auth/register",
            json={"email": "alice@creova.ai", "name": "Alice", "password": "secret-pass"},
        )
        self.assertEqual(reg.status_code, 200)
        token = reg.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@creova.ai", "password": "wrong-password"},
        )
        self.assertEqual(bad_login.status_code, 401)

        me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["email"], "alice@creova.ai")

        # Connect Instagram via Official API -> access token must be encrypted at rest and masked in API
        conn_resp = self.client.post(
            "/api/accounts/connect",
            headers=headers,
            json={
                "platform": "instagram",
                "connection_mode": "official_api",
                "account_handle": "@alice_ai",
                "external_account_id": "1784140000123",
                "access_token": "EAABsbCS1234567890SECRET_TOKEN",
            },
        )
        self.assertEqual(conn_resp.status_code, 200)
        acc = conn_resp.json()["account"]
        self.assertTrue(acc["has_token"])
        self.assertNotIn("SECRET_TOKEN", acc["token_preview"])
        self.assertNotIn("access_token", acc)

        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT encrypted_access_token FROM connected_accounts WHERE platform='instagram'"
            ).fetchone()
            self.assertTrue(row["encrypted_access_token"].startswith("enc:"))
            self.assertNotIn("SECRET_TOKEN", row["encrypted_access_token"])

    def test_dst_timezone_and_approval_window_validation(self):
        # Winter EST (-05:00) vs Summer EDT (-04:00)
        winter_ref = datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)
        w_utc, _ = compute_next_local_slot("09:00", tz_name="America/New_York", now_utc=winter_ref)
        self.assertEqual(w_utc, "2026-01-15T14:00:00Z")

        summer_ref = datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc)
        s_utc, _ = compute_next_local_slot("09:00", tz_name="America/New_York", now_utc=summer_ref)
        self.assertEqual(s_utc, "2026-07-15T13:00:00Z")

        # Approval time later than publish time triggers clear warning
        warn_res = validate_approval_window(
            automation_mode="approval_required",
            platforms=["instagram", "linkedin"],
            approval_time_local="10:00",
            ig_publish_time_local="09:00",
            li_publish_time_local="11:00",
            min_review_window_minutes=30,
        )
        self.assertFalse(warn_res["valid"])
        self.assertGreaterEqual(len(warn_res["warnings"]), 1)

    def test_mode_a_approval_workflow_distinct_content_and_fallback(self):
        # Mode B without authorization must be rejected
        bad_mode_b = self.client.post(
            "/api/onboarding",
            json={
                "niche": "AI Engineering",
                "platforms": ["instagram", "linkedin"],
                "automation_mode": "fully_automatic",
                "auto_publish_authorized": False,
            },
        )
        self.assertEqual(bad_mode_b.status_code, 400)

        # Save Mode A configuration
        setup = self.client.post(
            "/api/onboarding",
            json={
                "niche": "AI Engineering",
                "account_description": "Practical multi-agent architectures",
                "target_audience": "Software engineers and builders",
                "platforms": ["instagram", "linkedin"],
                "content_language": "English",
                "style_tone": "Crisp and practical",
                "frequency": "daily",
                "timezone": "Asia/Kolkata",
                "automation_mode": "approval_required",
                "approval_time_local": "06:30",
                "ig_publish_time_local": "09:00",
                "li_publish_time_local": "11:00",
                "fallback_rule": "skip",
                "notification_channels": ["in_app"],
            },
        )
        self.assertEqual(setup.status_code, 200)

        with patch("creova.multi_agents.TrendIntelligenceAgent.discover_trends") as mock_trends, \
             patch("creova.multi_agents._llm_available", return_value=False), \
             patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            mock_trends.return_value = [
                {
                    "source": "CREOVA Test",
                    "title": "Stateful AI Orchestration",
                    "summary": "Building reliable agent workflows",
                    "url": "",
                }
            ]
            wf = self.client.post("/api/workflow/run", json={"force": True})
        self.assertEqual(wf.status_code, 200)
        items = wf.json()["items"]
        self.assertEqual(len(items), 2)
        for it in items:
            if it.get("media_path"):
                self.addCleanup(lambda p=it["media_path"]: os.path.exists(p) and os.remove(p))

        ig_item = next(i for i in items if i["platform"] == "instagram")
        li_item = next(i for i in items if i["platform"] == "linkedin")
        # Platform-specific content must never be identical
        self.assertNotEqual(ig_item["caption"], li_item["caption"])
        self.assertEqual(ig_item["approval_status"], "pending_approval")
        self.assertEqual(li_item["approval_status"], "pending_approval")

        # Notifications created (1 per platform)
        notifs = self.client.get("/api/notifications").json()
        self.assertEqual(len(notifs["notifications"]), 2)

        # Reject Instagram post -> never publishable
        rej = self.client.post(f"/api/items/{ig_item['id']}/reject", json={"reason": "Needs a new video"})
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["item"]["publish_status"], "rejected")
        self.assertFalse(self.orch.publisher.publish_item(ig_item["id"])["ok"])

        # Deadline expiration fallback skips unapproved LinkedIn post
        self.store.update_item(li_item["id"], approval_deadline_utc="2020-01-01T00:00:00Z")
        tick = self.client.post("/api/monitor/tick").json()
        self.assertEqual(len(tick["deadline_actions"]), 1)
        self.assertEqual(self.store.get_item(li_item["id"])["publish_status"], "skipped")

    def test_mode_b_fully_automatic_sandbox_pause_and_recovery(self):
        with patch("creova.multi_agents.TrendIntelligenceAgent.discover_trends") as mock_trends, \
             patch("creova.multi_agents._llm_available", return_value=False), \
             patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            mock_trends.return_value = [
                {"source": "Test", "title": "CLI Developer Velocity", "summary": "Fast local feedback loops", "url": ""}
            ]
            # Connect Sandbox accounts for IG & LI
            self.client.post("/api/accounts/connect", json={"platform": "instagram", "connection_mode": "sandbox"})
            self.client.post("/api/accounts/connect", json={"platform": "linkedin", "connection_mode": "sandbox"})

            # Configure Mode B (Fully Automatic) with explicit authorization
            setup = self.client.post(
                "/api/onboarding",
                json={
                    "niche": "Developer Tools",
                    "platforms": ["instagram", "linkedin"],
                    "automation_mode": "fully_automatic",
                    "auto_publish_authorized": True,
                    "timezone": "Asia/Kolkata",
                    "ig_publish_time_local": "09:00",
                    "li_publish_time_local": "11:00",
                },
            )
            self.assertEqual(setup.status_code, 200)

            wf = self.client.post("/api/workflow/run", json={"target_date_local": "2020-01-02", "force": True})
            self.assertEqual(wf.status_code, 200)
            items = wf.json()["items"]
            for it in items:
                if it.get("media_path"):
                    self.addCleanup(lambda p=it["media_path"]: os.path.exists(p) and os.remove(p))
            for it in items:
                self.assertEqual(it["approval_status"], "approved")
                self.assertEqual(it["publish_status"], "scheduled")
                # Move slot into the past so monitor tick dispatches
                self.store.update_item(it["id"], scheduled_for_utc="2020-01-02T00:00:00Z")

            # Pause automation -> monitor tick must skip dispatching ai_automation items
            self.client.post("/api/automation/status", json={"status": "paused"})
            paused_tick = self.client.post("/api/monitor/tick").json()
            self.assertEqual(len(paused_tick["dispatched"]), 0)

            # Resume automation -> monitor tick dispatches cleanly via sandbox_demo
            self.client.post("/api/automation/status", json={"status": "active"})
            active_tick = self.client.post("/api/monitor/tick").json()
            self.assertEqual(len(active_tick["dispatched"]), 2)
            for d in active_tick["dispatched"]:
                self.assertTrue(d["ok"])

            logs = self.client.get("/api/publishing-logs").json()["publishing_logs"]
            self.assertEqual(len(logs), 2)
            self.assertTrue(all(l["delivery_mode"] == "sandbox_demo" for l in logs))

            # Startup recovery resets stuck 'publishing' items without external_post_id
            stuck_id = self.store.create_item(
                mode="ai_automation",
                title="Mid-flight crash test",
                platform="linkedin",
                caption="Recover me on startup",
                approval_status="approved",
                publish_status="publishing",
            )
            recovered_count = self.orch.recover_on_startup()
            self.assertEqual(recovered_count, 1)
            self.assertEqual(self.store.get_item(stuck_id)["publish_status"], "failed")

    def test_ai_image_generation_fallback_self_heal_and_share(self):
        import os
        from unittest.mock import MagicMock

        # 1. Remote OpenAI / Gemini / FLUX failure must fall back cleanly to local Editorial Card JPEG
        with patch("creova.media_generator.requests.post", side_effect=RuntimeError("Remote API down")), \
             patch("creova.media_generator.requests.get", side_effect=RuntimeError("Pollinations down")), \
             patch("creova.media_generator.AIMediaGenerator._build_art_prompt", return_value="Minimalist 3D geometric art"):
            resp = self.client.post(
                "/api/media/generate",
                json={
                    "title": "**AI Agents in Production**",
                    "caption": "How deterministic guardrails prevent silent publishing failures.",
                    "platform": "instagram",
                    "use_remote": True,
                },
            )
        self.assertEqual(resp.status_code, 200)
        gen = resp.json()
        self.assertEqual(gen["generator_source"], "creova_editorial_card")
        self.assertEqual(gen["width"], 1080)
        self.assertEqual(gen["height"], 1080)
        self.assertTrue(os.path.exists(gen["media_path"]))
        self.addCleanup(lambda: os.path.exists(gen["media_path"]) and os.remove(gen["media_path"]))

        # Generated image is served over HTTP
        img_resp = self.client.get(gen["media_url"])
        self.assertEqual(img_resp.status_code, 200)

        # 1b. Brand watermark label endpoint updates watermark configuration
        wm = self.client.post("/api/brand/watermark", json={"brand_label": "@vibeof_1420"})
        self.assertEqual(wm.status_code, 200)
        self.assertEqual(self.client.get("/api/brand").json()["brand_label"], "@vibeof_1420")

        # 2. Approved Instagram post with NO media_path self-heals during publish_item instead of failing
        item_id = self.store.create_item(
            mode="upload_schedule",
            title="Self-Healing IG Post",
            platform="instagram",
            caption="Publishing without a pre-attached image recovers automatically.",
            approval_status="approved",
            publish_status="scheduled",
        )
        publora_mock = MagicMock()
        publora_mock.instagram_platform_id = "ig_test_1"
        publora_mock.publish_or_schedule_post.return_value = {
            "success": True,
            "ambiguous": False,
            "post_id": "ig_healed_1",
        }
        with patch("creova.agents.publora_client", publora_mock), \
             patch("creova.agents.PublishingAgent._notify_telegram"), \
             patch.object(config, "PUBLORA_API_KEY", "test_key"), \
             patch.object(config, "INSTAGRAM_PLATFORM_ID", "ig_test_1"):
            res = self.orch.publisher.publish_item(item_id)
        self.assertTrue(res["ok"])
        healed = self.store.get_item(item_id)
        self.assertTrue(os.path.exists(healed["media_path"]))
        self.addCleanup(lambda: os.path.exists(healed["media_path"]) and os.remove(healed["media_path"]))

        # 3. /api/media/share shares to chosen platforms (Instagram + LinkedIn) in Sandbox mode
        self.client.post("/api/accounts/connect", json={"platform": "instagram", "connection_mode": "sandbox"})
        self.client.post("/api/accounts/connect", json={"platform": "linkedin", "connection_mode": "sandbox"})
        with patch("creova.multi_agents._llm_available", return_value=False):
            share = self.client.post(
                "/api/media/share",
                json={
                    "platforms": ["instagram", "linkedin"],
                    "title": "Cross-Platform AI Share",
                    "caption": "Generated once with AI visual and shared to our chosen platforms.",
                    "media_path": gen["media_path"],
                    "media_url": gen["media_url"],
                    "publish_now": True,
                },
            )
        self.assertEqual(share.status_code, 200)
        results = share.json()["results"]
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["ok"] for r in results))

    def test_next_week_campaign_planner_mode2_ig_visuals_and_startup_heal(self):
        import os

        # 1. Single-topic 7-day campaign with 2 videos/week generates MP4 videos on 2 days & images on 5 days
        with patch("creova.multi_agents._llm_available", return_value=False), \
             patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            camp_resp = self.client.post(
                "/api/campaigns/plan",
                json={
                    "campaign_topic": "AI Learning Buddy for Students",
                    "days": 7,
                    "platforms": ["instagram", "linkedin"],
                    "start_date_local": "2026-12-14",
                    "ig_publish_time_local": "09:00",
                    "li_publish_time_local": "11:00",
                    "timezone_name": "Asia/Kolkata",
                    "approval_mode": "already_approved",
                    "videos_per_week": 2,
                },
            )
        self.assertEqual(camp_resp.status_code, 200)
        items = camp_resp.json()["items"]
        self.assertEqual(len(items), 14)
        video_items = [it for it in items if it["media_url"].endswith(".mp4")]
        image_items = [it for it in items if it["media_url"].endswith(".jpg")]
        self.assertEqual(len(video_items), 4)
        self.assertEqual(len(image_items), 10)
        for it in items:
            self.assertEqual(it["approval_status"], "approved")
            self.assertEqual(it["publish_status"], "scheduled")
            self.assertTrue(os.path.exists(it["media_path"]))
            self.addCleanup(lambda p=it["media_path"]: os.path.exists(p) and os.remove(p))

        # 1b. Single-platform Mode 3 (LinkedIn only, no video) generates ONLY LinkedIn & NO Instagram/Reel Script
        with patch.object(config, "GROQ_API_KEY", ""), \
             patch.object(config, "OPENAI_API_KEY", ""), \
             patch.object(config, "GEMINI_API_KEY", ""):
            m3_li = self.client.post(
                "/api/mode3/generate",
                json={
                    "topic_or_content": "How multi-modal prompting adapts lessons.",
                    "platforms": ["linkedin"],
                    "publish_time_ist": "11:00",
                    "include_video": False,
                },
            )
        self.assertEqual(m3_li.status_code, 200)
        m3_body = m3_li.json()
        self.assertEqual(m3_body["platforms"], ["linkedin"])
        self.assertEqual(len(m3_body["items"]), 1)
        self.assertEqual(m3_body["items"][0]["platform"], "linkedin")
        self.assertEqual(m3_body["package"]["instagram_version"], "")
        self.assertEqual(m3_body["package"]["reel_script"], "")
        for it in m3_body["items"]:
            if it.get("media_path"):
                self.addCleanup(lambda p=it["media_path"]: os.path.exists(p) and os.remove(p))

        # 1c. Mode 3 with include_video=True generates a real MP4 Reel + script
        with patch.object(config, "GROQ_API_KEY", ""), \
             patch.object(config, "OPENAI_API_KEY", ""), \
             patch.object(config, "GEMINI_API_KEY", ""), \
             patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            m3_vid = self.client.post(
                "/api/mode3/generate",
                json={
                    "topic_or_content": "3-step Socratic prompting for exam prep",
                    "platforms": ["instagram"],
                    "publish_time_ist": "19:00",
                    "include_video": True,
                },
            )
        self.assertEqual(m3_vid.status_code, 200)
        vid_item = m3_vid.json()["items"][0]
        self.assertEqual(vid_item["media_type"], "reel")
        self.assertTrue(vid_item["media_url"].endswith(".mp4"))
        self.assertTrue(os.path.exists(vid_item["media_path"]))
        self.addCleanup(lambda p=vid_item["media_path"]: os.path.exists(p) and os.remove(p))

        # 1d. Daily AI workflow with content_formats=["reel"] generates an MP4 video
        with patch("creova.multi_agents.TrendIntelligenceAgent.discover_trends") as mock_trends, \
             patch("creova.multi_agents._llm_available", return_value=False), \
             patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            mock_trends.return_value = [
                {"source": "Test", "title": "Socratic AI Tutoring", "summary": "Guided learning flow", "url": ""}
            ]
            self.client.post(
                "/api/onboarding",
                json={
                    "niche": "AI Learning",
                    "platforms": ["instagram"],
                    "content_formats": ["reel"],
                    "automation_mode": "approval_required",
                },
            )
            wf_vid = self.client.post("/api/workflow/run", json={"force": True})
        self.assertEqual(wf_vid.status_code, 200)
        wf_item = wf_vid.json()["items"][0]
        self.assertEqual(wf_item["media_type"], "reel")
        self.assertTrue(wf_item["media_url"].endswith(".mp4"))
        self.assertTrue(os.path.exists(wf_item["media_path"]))
        self.addCleanup(lambda p=wf_item["media_path"]: os.path.exists(p) and os.remove(p))

        # 1e. LLMClient automatically fails over from Groq to Gemini when Groq fails
        from lib.llm_client import LLMClient
        client_llm = LLMClient()
        with patch.object(config, "LLM_PROVIDER", "groq"), \
             patch.object(config, "GROQ_API_KEY", "g_key"), \
             patch.object(config, "GEMINI_API_KEY", "gem_key"), \
             patch.object(client_llm, "_call_groq", side_effect=RuntimeError("Groq 429")), \
             patch.object(client_llm, "_call_gemini", return_value="Gemini failover response"):
            out = client_llm.generate("Hello")
        self.assertEqual(out, "Gemini failover response")

        # 2. Mode 2 Instagram batch queue strips ** markdown, adds high-reach hashtags, and auto-generates AI visuals
        with patch.object(config, "GROQ_API_KEY", ""), \
             patch.object(config, "OPENAI_API_KEY", ""), \
             patch.object(config, "GEMINI_API_KEY", ""):
            m2 = self.client.post(
                "/api/mode2/queue",
                json={
                    "posts": [
                        {
                            "title": "**Day 2: Behind the Scenes**",
                            "caption": "**Day 2: Behind the Scenes – Building an AI Learning Buddy**\nFrom idea to prototype.",
                        }
                    ],
                    "default_platform": "instagram",
                    "publish_time_ist": "19:00",
                    "approval_mode": "already_approved",
                },
            )
        self.assertEqual(m2.status_code, 200)
        m2_item = m2.json()["items"][0]
        self.assertNotIn("**", m2_item["title"])
        self.assertNotIn("**", m2_item["caption"])
        self.assertGreaterEqual(len(m2_item["hashtags"]), 8)
        self.assertGreaterEqual(m2_item["caption"].count("#"), 8)
        self.assertTrue(os.path.exists(m2_item["media_path"]))
        self.addCleanup(lambda p=m2_item["media_path"]: os.path.exists(p) and os.remove(p))

        # 3. Startup healing fixes previously failed 'Instagram requires an image' items
        failed_id = self.store.create_item(
            mode="queue_batch",
            title="Day 1: Why We Built an AI Learning Buddy",
            platform="instagram",
            caption="Legacy failed item without media",
            approval_status="approved",
            publish_status="failed",
        )
        self.store.update_item(failed_id, last_error="Instagram requires an image (JPG/PNG) or video/Reel (MP4).")
        healed_count = self.orch.recover_on_startup()
        self.assertGreaterEqual(healed_count, 1)
        repaired = self.store.get_item(failed_id)
        self.assertEqual(repaired["publish_status"], "scheduled")
        self.assertTrue(os.path.exists(repaired["media_path"]))
        self.addCleanup(lambda p=repaired["media_path"]: os.path.exists(p) and os.remove(p))

    def test_video_generation_routes_mime_types_and_reel_publishing(self):
        import os
        import subprocess
        from unittest.mock import MagicMock
        from creova.media_generator import ai_media_generator
        from creova.voiceover import VoiceoverGenerationError

        # 0. Strict TTS guarantee: never silently fall back to silent video when voiceover_enabled=True fails
        with patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=VoiceoverGenerationError("TTS unavailable")):
            no_vo = self.client.post(
                "/api/media/generate",
                json={
                    "title": "TTS Failure Must Surface",
                    "caption": "Ensure voiceover errors never silently yield silent videos.",
                    "platform": "instagram",
                    "media_type": "video",
                    "voiceover_enabled": True,
                    "use_remote": False,
                },
            )
        self.assertEqual(no_vo.status_code, 500)
        self.assertIn("TTS unavailable", no_vo.json()["detail"])

        # 1. POST /api/media/generate supports media_type='video' for IG (1080x1920) & LI (1280x720) with audio
        with patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            ig_vid = self.client.post(
                "/api/media/generate",
                json={
                    "title": "Prompt Engineering Framework",
                    "caption": "Step 1: Define role.\nStep 2: Give examples.",
                    "platform": "instagram",
                    "media_type": "video",
                    "reel_script": "[0-3s Hook] Stop guessing prompts.\n[22-30s CTA] Save this Reel.",
                    "use_remote": False,
                },
            )
        self.assertEqual(ig_vid.status_code, 200)
        vdata = ig_vid.json()
        self.assertEqual(vdata["media_type"], "reel")
        self.assertEqual(vdata["mime_type"], "video/mp4")
        self.assertEqual(vdata["width"], 1080)
        self.assertEqual(vdata["height"], 1920)
        self.assertEqual(vdata["aspect_ratio"], "9:16")
        self.assertTrue(vdata["has_audio"])
        self.assertEqual(vdata["audio_codec"], "aac")
        self.assertGreaterEqual(vdata["duration_seconds"], 30.0)
        self.assertLessEqual(vdata["duration_seconds"], 45.0)
        self.assertGreaterEqual(vdata["scene_count"], 5)
        self.assertLessEqual(vdata["scene_count"], 8)
        self.assertTrue(vdata["media_url"].endswith(".mp4"))
        self.assertTrue(os.path.exists(vdata["media_path"]))
        self.assertGreater(os.path.getsize(vdata["media_path"]), 1000)
        self.addCleanup(lambda p=vdata["media_path"]: os.path.exists(p) and os.remove(p))

        # Verify MP4 container signature & HTTP Content-Type
        with open(vdata["media_path"], "rb") as f:
            self.assertIn(b"ftyp", f.read(32))
        http_vid = self.client.get(vdata["media_url"])
        self.assertEqual(http_vid.status_code, 200)
        self.assertEqual(http_vid.headers.get("content-type"), "video/mp4")

        # Verify playability / H.264 stream decode via ffmpeg
        ffmpeg_exe = ai_media_generator._find_ffmpeg()
        self.assertIsNotNone(ffmpeg_exe)
        decode_proc = subprocess.run(
            [ffmpeg_exe, "-v", "error", "-i", vdata["media_path"], "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(decode_proc.returncode, 0, msg=decode_proc.stderr)

        # LinkedIn default landscape video (1280x720, 45-60s default 50s, 6-10 scenes, AAC audio)
        with patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            li_vid = self.client.post(
                "/api/media/generate",
                json={
                    "title": "Agentic Architecture",
                    "caption": "How modular orchestration scales cleanly.",
                    "platform": "linkedin",
                    "media_type": "video",
                    "use_remote": False,
                },
            )
        self.assertEqual(li_vid.status_code, 200)
        ldata = li_vid.json()
        self.assertEqual(ldata["media_type"], "video")
        self.assertEqual(ldata["mime_type"], "video/mp4")
        self.assertEqual(ldata["width"], 1280)
        self.assertEqual(ldata["height"], 720)
        self.assertEqual(ldata["aspect_ratio"], "16:9")
        self.assertTrue(ldata["has_audio"])
        self.assertEqual(ldata["audio_codec"], "aac")
        self.assertGreaterEqual(ldata["duration_seconds"], 45.0)
        self.assertLessEqual(ldata["duration_seconds"], 60.0)
        self.assertGreaterEqual(ldata["scene_count"], 6)
        self.assertLessEqual(ldata["scene_count"], 10)
        self.addCleanup(lambda p=ldata["media_path"]: os.path.exists(p) and os.remove(p))

        # Strict failure: never silently return JPEG when video generation fails
        with patch("creova.media_generator.AIMediaGenerator._find_ffmpeg", return_value=None):
            fail_vid = self.client.post(
                "/api/media/generate",
                json={
                    "title": "Should Fail Without FFmpeg",
                    "caption": "Testing strict error behavior.",
                    "platform": "instagram",
                    "media_type": "video",
                    "use_remote": False,
                },
            )
        self.assertEqual(fail_vid.status_code, 500)
        self.assertIn("Video generation failed", fail_vid.json()["detail"])

        # 2. POST /api/items/{id}/generate-media supports media_type=video and preserves item metadata
        item_id = self.store.create_item(
            mode="ai_automation",
            title="Keep My Title",
            platform="instagram",
            caption="Keep my original caption #EdTech",
            hashtags=["#EdTech"],
            approval_status="pending_approval",
            publish_status="queued",
            scheduled_for_ist="2026-12-20 09:00 IST",
        )
        with patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            attach_vid = self.client.post(f"/api/items/{item_id}/generate-media?media_type=video&use_remote=false")
        self.assertEqual(attach_vid.status_code, 200)
        attached = attach_vid.json()["item"]
        self.assertEqual(attached["title"], "Keep My Title")
        self.assertEqual(attached["caption"], "Keep my original caption #EdTech")
        self.assertEqual(attached["scheduled_for_ist"], "2026-12-20 09:00 IST")
        self.assertEqual(attached["media_type"], "reel")
        self.assertTrue(attached["media_url"].endswith(".mp4"))
        self.addCleanup(lambda p=attached["media_path"]: os.path.exists(p) and os.remove(p))

        with self.db.get_connection() as conn:
            pm_rows = conn.execute(
                "SELECT media_type, mime_type, size_bytes, filename FROM post_media WHERE item_id = ?",
                (item_id,),
            ).fetchall()
            self.assertEqual(len(pm_rows), 1)
            self.assertEqual(pm_rows[0]["media_type"], "reel")
            self.assertEqual(pm_rows[0]["mime_type"], "video/mp4")
            self.assertGreater(pm_rows[0]["size_bytes"], 1000)

        # 3. /api/media/share distinguishes MP4 vs JPG and rejects unsupported formats cleanly
        bad_share = self.client.post(
            "/api/media/share",
            json={
                "platforms": ["instagram"],
                "title": "Unsupported GIF",
                "caption": "Trying GIF on IG",
                "media_url": "https://cdn.example.com/anim.gif",
                "publish_now": False,
            },
        )
        self.assertEqual(bad_share.status_code, 400)

        self.client.post("/api/accounts/connect", json={"platform": "instagram", "connection_mode": "sandbox"})
        mp4_share = self.client.post(
            "/api/media/share",
            json={
                "platforms": ["instagram"],
                "title": "Share MP4 Reel",
                "caption": "Sharing an existing MP4 Reel.",
                "media_path": vdata["media_path"],
                "media_url": vdata["media_url"],
                "publish_now": True,
            },
        )
        self.assertEqual(mp4_share.status_code, 200)
        shared_res = mp4_share.json()["results"][0]
        self.assertTrue(shared_res["ok"])
        self.assertEqual(shared_res["item"]["media_type"], "reel")

        # 4. Meta Graph API Instagram Reel publishing polls container status -> publishes only after FINISHED
        post_calls = []

        def fake_meta_post(url, data=None, **kwargs):
            post_calls.append((url, data))
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/media"):
                resp.json.return_value = {"id": "creation_reel_1"}
            else:
                resp.json.return_value = {"id": "ig_reel_published_99"}
            return resp

        get_statuses = iter([
            {"status_code": "IN_PROGRESS"},
            {"status_code": "FINISHED"},
        ])

        def fake_meta_get(url, params=None, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = next(get_statuses)
            return resp

        with patch("creova.connectors.requests.post", side_effect=fake_meta_post), \
             patch("creova.connectors.requests.get", side_effect=fake_meta_get), \
             patch("creova.connectors.time.sleep"):
            pub_reel = self.orch.connectors._publish_meta_instagram(
                "meta_tok_123",
                "178414000999",
                "Watch this 3-step prompt Reel!",
                "https://cdn.example.com/reel_test.mp4",
                "reel",
            )
        self.assertTrue(pub_reel["success"])
        self.assertEqual(pub_reel["post_id"], "ig_reel_published_99")
        self.assertEqual(pub_reel["media_type"], "reel")
        self.assertEqual(post_calls[0][1]["media_type"], "REELS")
        self.assertEqual(post_calls[0][1]["video_url"], "https://cdn.example.com/reel_test.mp4")
        self.assertNotIn("image_url", post_calls[0][1])

    def test_configurable_video_durations_and_storyboard(self):
        import base64
        import os
        import re
        import subprocess
        import tempfile
        import wave
        from unittest.mock import MagicMock
        from creova.media_generator import ai_media_generator
        from creova.voiceover import VoiceoverEngine

        ffmpeg_exe = ai_media_generator._find_ffmpeg()
        self.assertIsNotNone(ffmpeg_exe)

        # 0. Video Studio options endpoint + TTS provider request checks (OpenAI & Gemini 3.8 TTS Telugu)
        opts_resp = self.client.get("/api/video/options")
        self.assertEqual(opts_resp.status_code, 200)
        opts_data = opts_resp.json()
        self.assertTrue(any(l["id"] == "te" for l in opts_data["languages"]))
        self.assertEqual(len(opts_data["music_moods"]), 5)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf_sample:
            sample_wav_path = tf_sample.name
        self.addCleanup(lambda p=sample_wav_path: os.path.exists(p) and os.remove(p))
        _fake_synthesize_line(text="Test Telugu and English narration line.", dest_wav=sample_wav_path)
        with open(sample_wav_path, "rb") as f:
            sample_wav_bytes = f.read()

        tts_engine = VoiceoverEngine()
        gemini_resp = MagicMock()
        gemini_resp.status_code = 200
        gemini_resp.json.return_value = {"output_audio": {"data": base64.b64encode(sample_wav_bytes).decode("ascii")}}
        with patch.object(config, "GEMINI_API_KEY", "test_gem_key"), \
             patch.object(config, "OPENAI_API_KEY", ""), \
             patch("creova.voiceover.requests.post", return_value=gemini_resp) as mock_gem_tts, \
             tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as out_te:
            out_te_path = out_te.name
        self.addCleanup(lambda p=out_te_path: os.path.exists(p) and os.remove(p))
        with patch.object(config, "GEMINI_API_KEY", "test_gem_key"), \
             patch.object(config, "OPENAI_API_KEY", ""), \
             patch("creova.voiceover.requests.post", return_value=gemini_resp) as mock_gem_tts:
            res_te = tts_engine.synthesize_line(
                text="నమస్కారం! AI prompting నేర్చుకుందాం.",
                dest_wav=ai_media_generator.output_dir / "test_te.wav" if False else __import__("pathlib").Path(out_te_path),
                voice="professional_female",
                language="te",
                ffmpeg_exe=ffmpeg_exe,
            )
        self.assertIn("gemini", res_te["provider"])
        self.assertGreater(res_te["rms"], 100.0)
        self.assertIn("Telugu", mock_gem_tts.call_args[1]["json"]["input"][0]["content"][0]["annotations"][0]["style"])

        cases = [
            {"platform": "instagram", "duration_seconds": 30, "scene_count": None, "mood": "educational", "style": "cinematic", "w": 1080, "h": 1920, "ar": "9:16", "min_s": 5, "max_s": 8},
            {"platform": "instagram", "duration_seconds": 45, "scene_count": 7, "mood": "inspirational", "style": "warm_studio", "w": 1080, "h": 1920, "ar": "9:16", "min_s": 7, "max_s": 7},
            {"platform": "linkedin", "duration_seconds": 45, "scene_count": None, "mood": "technology", "style": "tech_future", "w": 1280, "h": 720, "ar": "16:9", "min_s": 6, "max_s": 10},
            {"platform": "linkedin", "duration_seconds": 60, "scene_count": 8, "mood": "professional", "style": "editorial_clean", "w": 1280, "h": 720, "ar": "16:9", "min_s": 8, "max_s": 8},
        ]

        with patch("creova.voiceover.VoiceoverEngine.synthesize_line", side_effect=_fake_synthesize_line):
            for idx, c in enumerate(cases):
                payload = {
                    "title": f"Dynamic {c['platform'].title()} Deep Dive #{idx+1}",
                    "caption": (
                        "First, pinpoint the exact bottleneck slowing students down.\n"
                        "Second, apply a 3-step guided breakdown instead of vague theory.\n"
                        "Third, test one concrete real-world example in five minutes.\n"
                        "Finally, review results weekly and refine."
                    ),
                    "platform": c["platform"],
                    "media_type": "video",
                    "duration_seconds": c["duration_seconds"],
                    "voiceover_enabled": True,
                    "voice": "professional_female" if c["platform"] == "instagram" else "professional_male",
                    "language": "en",
                    "music_enabled": True,
                    "music_mood": c["mood"],
                    "visual_style": c["style"],
                    "use_remote": False,
                }
                if c["scene_count"] is not None:
                    payload["scene_count"] = c["scene_count"]

                resp = self.client.post("/api/media/generate", json=payload)
                self.assertEqual(resp.status_code, 200, msg=resp.text)
                body = resp.json()
                self.addCleanup(lambda p=body["media_path"]: os.path.exists(p) and os.remove(p))

                meta = ai_media_generator.probe_video(body["media_path"], ffmpeg_exe=ffmpeg_exe)
                vol = subprocess.run(
                    [ffmpeg_exe, "-i", body["media_path"], "-af", "volumedetect", "-f", "null", "-"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                mean_match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol.stderr)
                mean_db = float(mean_match.group(1)) if mean_match else -99.0

                print(
                    f"DURATION_CHECK platform={c['platform']} requested={c['duration_seconds']}s "
                    f"actual={meta['duration']}s scenes={body['scene_count']} "
                    f"res={meta['width']}x{meta['height']} ({meta['aspect_ratio']}) "
                    f"codec={meta['codec']} audio={meta['has_audio']} ({meta['audio_codec']}) mean_vol={mean_db}dB mood={c['mood']}"
                )
                self.assertAlmostEqual(meta["duration"], c["duration_seconds"], delta=0.6)
                self.assertEqual(meta["width"], c["w"])
                self.assertEqual(meta["height"], c["h"])
                self.assertEqual(meta["aspect_ratio"], c["ar"])
                self.assertEqual(meta["codec"], "h264")
                self.assertTrue(meta["has_audio"])
                self.assertEqual(meta["audio_codec"], "aac")
                self.assertGreater(mean_db, -45.0, msg="Mixed voiceover+music audio must be clearly audible")
                self.assertGreaterEqual(body["scene_count"], c["min_s"])
                self.assertLessEqual(body["scene_count"], c["max_s"])

                # Verify structured cinematic storyboard schema & non-repeating scenes
                scenes = body["script"]
                self.assertEqual(len(scenes), body["scene_count"])
                vis_descs = [s["visual_description"] for s in scenes]
                self.assertEqual(len(vis_descs), len(set(vis_descs)), msg="Visual descriptions must be unique per scene")
                self.assertTrue(any(s["text_overlay"] == "" for s in scenes), msg="Not every scene should be covered in slide text")
                if c["platform"] == "instagram":
                    self.assertLessEqual(scenes[0]["duration_seconds"], 4.0)
                for sc in scenes:
                    for key in ("scene_number", "duration_seconds", "narration", "visual_description", "camera_movement", "animation_instructions", "transition"):
                        self.assertIn(key, sc)
                        self.assertTrue(bool(sc[key]))

                # Verify MP4 decodes cleanly
                dec = subprocess.run([ffmpeg_exe, "-v", "error", "-i", body["media_path"], "-f", "null", "-"], capture_output=True, text=True, timeout=60)
                self.assertEqual(dec.returncode, 0, msg=dec.stderr)

        # Verify silent opt-out works ONLY when explicitly disabled (voiceover_enabled=False, music_enabled=False)
        silent_resp = self.client.post(
            "/api/media/generate",
            json={
                "title": "Silent Visual Only",
                "caption": "Explicitly opted out of voiceover and music.",
                "platform": "instagram",
                "media_type": "video",
                "duration_seconds": 15,
                "scene_count": 5,
                "voiceover_enabled": False,
                "music_enabled": False,
                "use_remote": False,
            },
        )
        self.assertEqual(silent_resp.status_code, 200, msg=silent_resp.text)
        s_body = silent_resp.json()
        self.addCleanup(lambda p=s_body["media_path"]: os.path.exists(p) and os.remove(p))
        s_meta = ai_media_generator.probe_video(s_body["media_path"], ffmpeg_exe=ffmpeg_exe)
        self.assertFalse(s_meta["has_audio"])


if __name__ == "__main__":
    unittest.main()
