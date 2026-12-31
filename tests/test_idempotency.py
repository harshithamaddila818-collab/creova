import gc
import uuid
import threading
import unittest
from unittest.mock import patch, MagicMock
from core.database import Database
from core.config import config
from orchestrator import AgentOrchestrator


class TestIdempotency(unittest.TestCase):
    def setUp(self):
        config.DB_TYPE = "sqlite"
        self.db_path = config.DATA_DIR / f"test_idemp_{uuid.uuid4().hex[:8]}.db"
        config.SQLITE_PATH = self.db_path
        self.db = Database()
        self.orch = AgentOrchestrator()

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            p = self.db_path.with_name(self.db_path.name + suffix)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass

    def test_concurrent_approvals_publish_once(self):
        post_id = self.db.save_post_draft("RAG", "Hook", "Unique draft text for concurrency test")
        post = self.db.get_post(post_id)

        publora_mock = MagicMock()
        publora_mock.is_configured = True
        publora_mock.publish_or_schedule_post.return_value = {
            "success": True,
            "ambiguous": False,
            "post_id": "grp_12345",
            "scheduled_time_utc": "2026-12-11T16:00:00Z",
        }
        tg_mock = MagicMock()

        with patch("orchestrator.db", self.db), \
             patch("orchestrator.publora_client", publora_mock), \
             patch("orchestrator.telegram_bot", tg_mock), \
             patch.object(self.orch, "_verify_live_publication"):
            threads = [
                threading.Thread(target=self.orch._publish_post_now, args=(post, "123"))
                for _ in range(10)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(publora_mock.publish_or_schedule_post.call_count, 1)
        self.assertEqual(tg_mock.send_message.call_count, 1)
        saved = self.db.get_post(post_id)
        self.assertEqual(saved["post_urn"], "grp_12345")

    def test_duplicate_update_id_blocked(self):
        self.assertTrue(self.db.claim_telegram_update(999001))
        self.assertFalse(self.db.claim_telegram_update(999001))

    def test_timeout_locks_post_as_publish_unknown(self):
        post_id = self.db.save_post_draft("Agents", "Hook", "Timeout safety draft")
        post = self.db.get_post(post_id)

        publora_mock = MagicMock()
        publora_mock.is_configured = True
        publora_mock.publish_or_schedule_post.return_value = {
            "success": False,
            "ambiguous": True,
            "error": "Read timed out",
        }
        tg_mock = MagicMock()

        with patch("orchestrator.db", self.db), \
             patch("orchestrator.publora_client", publora_mock), \
             patch("orchestrator.telegram_bot", tg_mock):
            self.orch._publish_post_now(post, "123")
            self.orch._publish_post_now(post, "123")

        self.assertEqual(publora_mock.publish_or_schedule_post.call_count, 1)
        self.assertEqual(self.db.get_post(post_id)["status"], "publish_unknown")


if __name__ == "__main__":
    unittest.main()