import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import neon_store
from documents import MAX_UPLOAD, SAMPLE_TOPIC, sample_pdf
from main import VERCEL_BODY_BUDGET, app


@unittest.skipUnless(os.getenv("BRIEFLINE_TEST_POSTGRES_URL"), "requires disposable PostgreSQL")
class ServerlessTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "VERCEL": "1", "DATABASE_URL": os.environ["BRIEFLINE_TEST_POSTGRES_URL"],
            "LIVE_ENABLED": "true", "CRON_SECRET": "test-cron-secret",
        })
        env.start()
        self.addCleanup(env.stop)
        with neon_store.connection() as conn:
            conn.execute(Path(__file__).with_name("neon.sql").read_text())
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def create(self, industry="Manufacturing", **kwargs):
        mode = kwargs.pop("mode", "demo")
        data = dict(project="Synthetic test", client="Example", objective="Explore requirements",
                    industry=industry, mode=mode, consent="true")
        return self.client.post("/api/meetings", data=data, **kwargs)

    def session(self, industry="Manufacturing", **kwargs):
        response = self.create(industry, **kwargs)
        self.assertEqual(response.status_code, 201, response.text)
        record = response.json()
        path = "/api/meetings/" + record["meeting"]["id"]
        headers = {"Authorization": "Bearer " + record["token"]}
        self.addCleanup(self.client.delete, path, headers=headers)
        return path, headers

    def test_production_demo_flows_and_isolation(self):
        flags = self.client.get("/api/config").json()
        self.assertTrue(flags["public_demo_only"] and flags["guidelines_upload"])
        self.assertFalse(flags["live"])
        self.assertEqual(self.create(mode="live").status_code, 403)
        self.assertEqual(self.create(files={"guidelines": ("fake.pdf", b"invalid", "application/pdf")}).status_code, 422)
        other_path, other = self.session()
        for industry in ("Manufacturing", "IT", "Retail"):
            with self.subTest(industry=industry):
                path, owner = self.session(industry, files={"guidelines": ("example.pdf", sample_pdf(), "application/pdf")})
                self.assertEqual(self.client.get(path, headers=other).status_code, 404)
                self.assertEqual(self.client.post(path + "/state/start", headers=owner).status_code, 200)
                # Concurrent requests simulate separate serverless invocations appending to one session.
                with ThreadPoolExecutor(max_workers=4) as workers:
                    responses = list(workers.map(lambda _: self.client.post(path + "/demo", headers=owner), range(18)))
                self.assertEqual(sorted(len(response.json()["transcript"]) for response in responses), list(range(1, 19)))
                ended = self.client.post(path + "/state/end", headers=owner).json()
                self.assertTrue(any(q["guideline_topic"] == SAMPLE_TOPIC for q in ended["analysis"]["questions"]))
                self.assertTrue(any(q["status"] == "Answered" for q in ended["analysis"]["questions"]))
                edited = {key: ended[key] for key in ("analysis", "sections")}
                edited["analysis"]["requirements"][0]["approved"] = True
                self.assertEqual(self.client.put(path, headers=other, json=edited).status_code, 404)
                saved = self.client.put(path, headers=owner, json=edited)
                self.assertTrue(saved.json()["analysis"]["requirements"][0]["approved"])
                for suffix in ("/brd", "/brd/preview"):
                    response = self.client.get(path + suffix, headers=owner)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertLess(len(response.content), VERCEL_BODY_BUDGET)
                    self.assertEqual(self.client.get(path + suffix, headers=other).status_code, 404)
                self.assertTrue(self.client.get(path + "/brd", headers=owner).content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(other_path, headers=other).status_code, 200)

    def test_expiry_and_authenticated_cleanup(self):
        path, owner = self.session()
        meeting_id = path.rsplit("/", 1)[-1]
        with neon_store.connection() as conn:
            conn.execute("UPDATE demo_meetings SET expires_at = now() - interval '1 second' WHERE id = %s", (meeting_id,))
        self.assertEqual(self.client.get(path, headers=owner).status_code, 404)
        self.assertEqual(self.client.get("/api/cron/demo-cleanup").status_code, 404)
        response = self.client.get("/api/cron/demo-cleanup", headers={"Authorization": "Bearer test-cron-secret"})
        self.assertGreaterEqual(response.json()["deleted"], 1)
        with neon_store.connection() as conn:
            self.assertIsNone(conn.execute("SELECT id FROM demo_meetings WHERE id = %s", (meeting_id,)).fetchone())

    def test_upload_budget_and_capacity(self):
        pdf = sample_pdf()
        padded = pdf + b" " * (MAX_UPLOAD - len(pdf))
        path, owner = self.session(files={"guidelines": ("limit.pdf", padded, "application/pdf")})
        self.assertEqual(self.client.get(path, headers=owner).status_code, 200)
        too_large = self.create(files={"guidelines": ("oversized.pdf", padded + b" ", "application/pdf")})
        self.assertEqual(too_large.status_code, 422)
        with patch.object(neon_store, "MAX_SESSIONS", 1):
            self.assertEqual(self.create().status_code, 503)
