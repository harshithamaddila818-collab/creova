import gc
import os
import threading
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from core.config import config
from core.database import Database
from creova.agents import SchedulingAndMonitoringOrchestrator
from creova.api import create_app
from creova.scheduler_utils import IST, compute_next_ist_slot, compute_queue_slots
from creova.store import CreovaStore


class TestCreovaMVP(unittest.TestCase):
    def setUp(self):
        os.environ["CREOVA_DISABLE_REMOTE_MEDIA"] = "1"
        config.DB_TYPE = "sqlite"
        self.db_path = config.DATA_DIR / f"test_creova_{uuid.uuid4().hex[:8]}.db"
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

    def test_ist_slot_and_30_day_queue_math(self):
        ref_utc = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)  # 17:30 IST
        utc_iso, ist_label = compute_next_ist_slot("19:00", frequency="daily", now_utc=ref_utc)
        self.assertEqual(utc_iso, "2026-12-11T13:30:00Z")
        self.assertEqual(ist_label, "2026-12-11 19:00 IST")

        slots = compute_queue_slots(30, "19:00", now_utc=ref_utc)
        self.assertEqual(len(slots), 30)
        self.assertEqual(slots[0][1], "2026-12-11 19:00 IST")
        self.assertEqual(slots[29][1], "2027-01-09 19:00 IST")

    def test_mode1_upload_and_schedule_via_api(self):
        upload_resp = self.client.post(
            "/api/uploads",
            files={"file": ("hackathon_reel.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        self.assertEqual(upload_resp.status_code, 200)
        uploaded = upload_resp.json()
        self.assertEqual(uploaded["media_type"], "reel")
        self.addCleanup(lambda: os.path.exists(uploaded["media_path"]) and os.remove(uploaded["media_path"]))

        res = self.client.post(
            "/api/mode1/schedule",
            json={
                "platforms": ["instagram"],
                "caption": "My 36-hour AI hackathon experience!",
                "frequency": "daily",
                "publish_time_ist": "19:00",
                "approval_mode": "already_approved",
                "media_path": uploaded["media_path"],
                "media_url": uploaded["media_url"],
                "media_type": uploaded["media_type"],
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(len(body["items"]), 1)
        item = body["items"][0]
        self.assertEqual(item["approval_status"], "approved")
        self.assertEqual(item["publish_status"], "scheduled")
        self.assertIn("19:00 IST", item["scheduled_for_ist"])

    def test_mode2_30_post_queue_automation(self):
        posts = [{"title": f"Day {i+1}", "caption": f"Automated post #{i+1}"} for i in range(30)]
        res = self.client.post(
            "/api/mode2/queue",
            json={
                "posts": posts,
                "default_platform": "linkedin",
                "publish_time_ist": "09:00",
                "approval_mode": "already_approved",
            },
        )
        self.assertEqual(res.status_code, 200)
        items = res.json()["items"]
        self.assertEqual(len(items), 30)
        self.assertEqual(items[0]["queue_position"], 1)
        self.assertEqual(items[29]["queue_position"], 30)

        cal = self.client.get("/api/calendar").json()
        self.assertEqual(len(cal["calendar"]), 30)

    def test_mode3_requires_approval_before_publishing(self):
        with patch.object(self.orch.adapter, "adapt") as mock_adapt:
            from creova.agents import AdaptedPackage

            mock_adapt.return_value = AdaptedPackage(
                title="36h Hackathon",
                instagram_version="IG caption #Hackathon",
                linkedin_version="LinkedIn architecture post",
                hashtags=["#CREOVA", "#Hackathon"],
                reel_script="[0-3s Hook] Build fast.",
            )
            res = self.client.post(
                "/api/mode3/generate",
                json={
                    "topic_or_content": "My 36-hour hackathon experience.",
                    "platforms": ["instagram", "linkedin"],
                    "publish_time_ist": "19:00",
                },
            )
        self.assertEqual(res.status_code, 200)
        items = res.json()["items"]
        self.assertEqual(len(items), 2)
        for it in items:
            self.assertEqual(it["approval_status"], "pending_approval")
            self.assertEqual(it["publish_status"], "queued")
            # Cannot publish unapproved Mode 3 draft
            pub_resp = self.client.post(f"/api/items/{it['id']}/publish-now")
            self.assertEqual(pub_resp.status_code, 400)

        # Approve LinkedIn draft -> moves to scheduled
        li_item = next(i for i in items if i["platform"] == "linkedin")
        app_resp = self.client.post(f"/api/items/{li_item['id']}/approve", json={})
        self.assertEqual(app_resp.status_code, 200)
        self.assertEqual(app_resp.json()["item"]["approval_status"], "approved")
        self.assertEqual(app_resp.json()["item"]["publish_status"], "scheduled")

    def test_concurrent_publishing_idempotency_and_ambiguous_lock(self):
        item_id = self.store.create_item(
            mode="upload_schedule",
            title="Idempotent Post",
            platform="linkedin",
            caption="Hello LinkedIn from CREOVA",
            approval_status="approved",
            publish_status="scheduled",
            scheduled_for_utc="2020-01-01T00:00:00Z",
            scheduled_for_ist="2020-01-01 05:30 IST",
        )

        publora_mock = MagicMock()
        publora_mock.platform_id = "li_test_1"
        publora_mock.publish_or_schedule_post.return_value = {
            "success": True,
            "ambiguous": False,
            "post_id": "grp_creova_1",
        }

        with patch("creova.agents.publora_client", publora_mock), \
             patch("creova.agents.PublishingAgent._notify_telegram"), \
             patch.object(config, "PUBLORA_API_KEY", "test_key"), \
             patch.object(config, "LINKEDIN_PLATFORM_ID", "li_test_1"):
            threads = [
                threading.Thread(target=self.orch.publisher.publish_item, args=(item_id,))
                for _ in range(8)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(publora_mock.publish_or_schedule_post.call_count, 1)
        saved = self.store.get_item(item_id)
        self.assertEqual(saved["publish_status"], "published")
        self.assertEqual(saved["external_post_id"], "grp_creova_1")

        # Ambiguous timeout must mark publish_unknown and reject auto-retry
        item2_id = self.store.create_item(
            mode="upload_schedule",
            title="Timeout Post",
            platform="linkedin",
            caption="Timeout test",
            approval_status="approved",
            publish_status="scheduled",
            scheduled_for_utc="2020-01-01T00:00:00Z",
        )
        timeout_mock = MagicMock()
        timeout_mock.platform_id = "li_test_1"
        timeout_mock.publish_or_schedule_post.return_value = {
            "success": False,
            "ambiguous": True,
            "error": "Read timed out",
        }
        with patch("creova.agents.publora_client", timeout_mock), \
             patch.object(config, "PUBLORA_API_KEY", "test_key"), \
             patch.object(config, "LINKEDIN_PLATFORM_ID", "li_test_1"):
            self.orch.publisher.publish_item(item2_id)
            retry_resp = self.client.post(f"/api/items/{item2_id}/retry")

        self.assertEqual(self.store.get_item(item2_id)["publish_status"], "publish_unknown")
        self.assertEqual(retry_resp.status_code, 409)

    def test_monitor_tick_dispatches_and_advances_daily_recurrence(self):
        sched_id = self.store.create_schedule(
            title="Daily LinkedIn",
            mode="upload_schedule",
            platforms=["linkedin"],
            frequency="daily",
            publish_time_ist="19:00",
            approval_mode="already_approved",
            status="active",
        )
        item_id = self.store.create_item(
            schedule_id=sched_id,
            mode="upload_schedule",
            title="Daily LinkedIn",
            platform="linkedin",
            caption="Daily automated insight",
            approval_status="approved",
            publish_status="scheduled",
            scheduled_for_utc="2020-01-01T00:00:00Z",
            scheduled_for_ist="2020-01-01 05:30 IST",
        )
        publora_mock = MagicMock()
        publora_mock.platform_id = "li_test_1"
        publora_mock.publish_or_schedule_post.return_value = {
            "success": True,
            "ambiguous": False,
            "post_id": "grp_daily_1",
        }
        with patch("creova.agents.publora_client", publora_mock), \
             patch("creova.agents.PublishingAgent._notify_telegram"), \
             patch.object(config, "PUBLORA_API_KEY", "test_key"), \
             patch.object(config, "LINKEDIN_PLATFORM_ID", "li_test_1"):
            tick_resp = self.client.post("/api/monitor/tick")

        self.assertEqual(tick_resp.status_code, 200)
        self.assertEqual(tick_resp.json()["due_count"], 1)
        self.assertEqual(self.store.get_item(item_id)["publish_status"], "published")
        all_items = self.store.list_items(mode="upload_schedule")
        self.assertEqual(len(all_items), 2)
        next_item = [it for it in all_items if it["id"] != item_id][0]
        self.assertEqual(next_item["publish_status"], "scheduled")


if __name__ == "__main__":
    unittest.main()
