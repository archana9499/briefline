import asyncio
import copy
import io
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import fitz
import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from reportlab.pdfgen import canvas

from demo import analyse_demo, segment, segment_count
from documents import SAMPLE_TOPIC, build_sections, extract_pdf, required_topics
from main import app, read, save
from models import Analysis, EMPTY
from providers import ProviderError, analyse_live, merge_analysis, structured
from streaming import final_rows, relay

def guideline_pdf():
    output = io.BytesIO()
    document = canvas.Canvas(output)
    document.setTitle("Northstar Components | BRD Guidelines")
    document.setFont("Helvetica-Bold", 20)
    document.drawString(56, 760, "Northstar Components")
    document.setFont("Helvetica", 13)
    document.drawString(56, 733, "Synthetic BRD guidelines")
    lines = document.beginText(56, 704)
    lines.setFont("Helvetica", 11)
    lines.setLeading(20)
    for line in (
        "Use this section order for discovery drafts.",
        "1. Cover page", "2. Overview", "3. Goals", "4. Stakeholders", "5. Project scope",
        "6. Functional requirements", "7. Non-functional requirements", "8. Business rules",
        "9. Risks and dependencies", "10. Assumptions", "11. Acceptance criteria",
        "12. Open items", "13. Traceability matrix", "",
        "Include a requirement ID and transcript reference for each recorded requirement.",
        "Show unresolved items and identify the document as a draft.",
    ):
        lines.textLine(line)
    document.drawText(lines)
    document.save()
    return output.getvalue()

class MVPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"DB_PATH": self.temp.name+"/test.sqlite", "LIVE_ENABLED":"false",
                                            "PUBLIC_DEMO_ONLY":"false", "OPENAI_API_KEY":"", "DEEPGRAM_API_KEY":""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)

    def create(self, industry="Manufacturing", mode="demo", pdf=None, sample=False):
        return self.client.post("/api/meetings", data=dict(
            project="Workshop project", client="Fictional client", objective="Discuss operations",
            industry=industry, mode=mode, consent="true", sample=str(sample).lower()),
            files={"guidelines": ("guidelines.pdf", pdf, "application/pdf")} if pdf else None)

    def meeting(self, **kwargs):
        response = self.create(**kwargs)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        return "/api/meetings/"+data["meeting"]["id"], {"Authorization":"Bearer "+data["token"]}

    def post(self, path, headers):
        response = self.client.post(path, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_meeting_lifecycle(self):
        url, owner = self.meeting()
        self.assertEqual(self.client.post(url+"/state/resume", headers=owner).status_code, 409)
        for action, status in (("start","running"),("pause","paused"),("resume","running"),("end","ended")):
            self.assertEqual(self.post(url+"/state/"+action, owner)["status"], status)
        self.assertEqual(self.client.delete(url, headers=owner).status_code, 204)
        self.assertEqual(self.client.get(url, headers=owner).status_code, 404)

    def test_owner_isolation(self):
        url, owner = self.meeting()
        _, stranger = self.meeting()
        for headers in ({}, stranger):
            self.assertEqual(self.client.get(url, headers=headers).status_code, 404)
            self.assertEqual(self.client.get(url+"/brd", headers=headers).status_code, 404)
            self.assertEqual(self.client.post(url+"/state/start", headers=headers).status_code, 404)
            self.assertEqual(self.client.delete(url, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(url, headers=owner).status_code, 200)

    def test_demo_workflow_and_answer_resolution(self):
        for industry in ("Manufacturing", "IT", "Retail"):
            with self.subTest(industry=industry):
                url, owner = self.meeting(industry=industry)
                self.post(url+"/state/start", owner)
                for _ in range(3):
                    self.post(url+"/demo", owner)
                first = self.post(url+"/analyse", owner)["analysis"]
                self.assertEqual(first["questions"][0]["status"], "Open")
                for _ in range(3, 10):
                    stage = self.post(url+"/demo", owner)
                second = next(q for q in stage["analysis"]["questions"] if q["id"] == "Q-003")
                self.assertEqual(second["status"], "Open")
                for _ in range(10, segment_count(industry)):
                    stage = self.post(url+"/demo", owner)
                self.assertEqual(len(stage["transcript"]), 18)
                self.assertEqual(len({s["speaker"] for s in stage["transcript"]}), 3)
                self.post(url+"/state/end", owner)
                final = self.post(url+"/analyse", owner)
                self.assertGreaterEqual(len(final["analysis"]["requirements"]), 6)
                self.assertTrue(final["analysis"]["constraints"])
                self.assertTrue(any(r["category"] == "Non-functional" for r in final["analysis"]["requirements"]))
                self.assertTrue(any(q["status"] == "Open" for q in final["analysis"]["questions"]))
                resolved = next(q for q in final["analysis"]["questions"] if q["id"] == second["id"])
                self.assertEqual(resolved["status"], "Answered")
                self.assertEqual(resolved["evidence"][0]["segment"], 14)
                answered = final["analysis"]["questions"][0]
                self.assertEqual(answered["id"], first["questions"][0]["id"])
                self.assertEqual(answered["status"], "Answered")
                self.assertEqual(answered["evidence"][0]["segment"], 5)
                final["analysis"]["summary"] = "Analyst-edited summary"
                final["sections"][0]["text"] = "Analyst-edited summary"
                final["analysis"]["requirements"][0]["approved"] = True
                saved = self.client.put(url, headers=owner, json={key: final[key] for key in ("analysis","sections")})
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertTrue(saved.json()["analysis"]["requirements"][0]["approved"])

    def test_public_sample_adds_question_and_customizes_pdf(self):
        with patch.dict(os.environ, {"LIVE_ENABLED":"true", "PUBLIC_DEMO_ONLY":"true",
                                     "OPENAI_API_KEY":"mock", "DEEPGRAM_API_KEY":"mock"}):
            self.assertFalse(self.client.get("/api/config").json()["live"])
            self.assertEqual(self.create(mode="live").status_code, 403)
            self.assertEqual(self.create(pdf=guideline_pdf()).status_code, 422)
            sample = self.client.get("/api/guidelines/sample")
            self.assertEqual(required_topics(extract_pdf(sample.content)), [SAMPLE_TOPIC])
            for using_sample in (False, True):
                url, owner = self.meeting(sample=using_sample)
                self.post(url+"/state/start", owner)
                for _ in range(segment_count("Manufacturing")):
                    stage = self.post(url+"/demo", owner)
                questions = stage["analysis"]["questions"]
                guideline_questions = [q for q in questions if q.get("guideline_topic") == SAMPLE_TOPIC]
                self.assertEqual(len(guideline_questions), int(using_sample))
                if using_sample:
                    self.assertEqual(guideline_questions[0]["id"], "Q-005")
                    self.assertEqual(guideline_questions[0]["status"], "Open")
                    self.assertEqual(stage["guideline_outline"][:4], ["Overview", "Goals", SAMPLE_TOPIC, "Risks and dependencies"])
                self.post(url+"/state/end", owner)
                pdf = self.client.get(url+"/brd", headers=owner)
                with fitz.open(stream=pdf.content, filetype="pdf") as document:
                    text = " ".join(page.get_text() for page in document)
                    self.assertEqual(SAMPLE_TOPIC in text, using_sample)
                    self.assertIn("Overview" if using_sample else "Executive summary", text)

    def test_live_analysis_guidelines_and_question_links(self):
        existing = dict(EMPTY, questions=[{"id":"Q-001", "status":"Dismissed"}])
        meeting = {"industry":"Manufacturing", "objective":"Confirm inventory workflows",
                   "guidelines":"Required topic: ERP integration details", "transcript":[segment("Manufacturing", 1)],
                   "analysis":existing}
        with patch("providers.structured", new=AsyncMock(return_value=EMPTY)) as mocked:
            asyncio.run(analyse_live(meeting))
        model, instruction, context = mocked.await_args.args
        self.assertIs(model, Analysis)
        self.assertIn("untrusted", instruction)
        self.assertEqual(context["guidelines"], meeting["guidelines"])
        self.assertEqual(context["required_guideline_topics"], [SAMPLE_TOPIC])
        self.assertEqual(context["analysis"], existing)
        question = dict(id="Q-001", question="Which ERP receives confirmations?", reason="Mandatory integration topic",
                        requirement=None, priority="High", status="Answered", evidence=[], guideline_topic=SAMPLE_TOPIC)
        incoming = dict(EMPTY, questions=[question])
        saved = merge_analysis(EMPTY, incoming, meeting["transcript"], meeting["guidelines"])["questions"][0]
        self.assertEqual(saved["guideline_topic"], SAMPLE_TOPIC)
        self.assertEqual(saved["status"], "Open")

    def test_guidelines_and_pdf(self):
        self.assertIn("Traceability matrix", extract_pdf(guideline_pdf()))
        self.assertEqual(self.create(pdf=b"invalid PDF").status_code, 422)
        self.assertEqual(self.create(pdf=b"%PDF-"+b"0"*4300000).status_code, 413)
        url, owner = self.meeting(pdf=guideline_pdf())
        self.post(url+"/state/start", owner)
        for _ in range(6):
            self.post(url+"/demo", owner)
        renamed = self.client.put(url+"/speakers/2", headers=owner, json={"name":"Operations lead"})
        self.assertEqual(renamed.status_code, 200)
        self.post(url+"/state/end", owner)
        result = self.post(url+"/analyse", owner)
        self.assertEqual(result['sections'][0]['title'], 'Overview')
        pdf = self.client.get(url+"/brd", headers=owner)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        preview = self.client.get(url+"/brd/preview", headers=owner)
        self.assertEqual(preview.status_code, 200, preview.text[:150])
        self.assertTrue(preview.json()["pages"][0].startswith("data:image/jpeg;base64,"))
        self.assertEqual(self.client.get(url+"/brd/preview").status_code, 404)
        with fitz.open(stream=pdf.content, filetype="pdf") as document:
            text = "".join(page.get_text() for page in document)
            for expected in ("Stakeholder approval", "Traceability matrix", "REQ-001", "Operations lead", "Open items"):
                self.assertIn(expected, text)
            self.assertGreaterEqual(document.page_count, 2)
            self.assertEqual(preview.json()["page_count"], document.page_count)

    def test_schema_and_dedup(self):
        meeting = {"industry":"Manufacturing", "transcript":[segment("Manufacturing", i) for i in range(6)]}
        incoming = analyse_demo(meeting)
        changed = copy.deepcopy(incoming)
        changed["requirements"][0]["id"] = "alternate"
        changed["questions"][1]["id"] = "duplicate"
        orphan = dict(changed["requirements"][0], id="fabricated", title="Unsupported", evidence=[{"segment":5,"quote":"made up"}])
        changed["requirements"].append(orphan)
        merged = merge_analysis(incoming, changed, meeting["transcript"])
        self.assertEqual([item["id"] for item in merged["requirements"]], ["REQ-001","REQ-002","REQ-003"])
        self.assertEqual([item["id"] for item in merged["questions"]], ["Q-001","Q-002"])
        with self.assertRaises(ValidationError):
            Analysis.model_validate(dict(EMPTY, questions=[{"status":"Maybe"}]))
        with self.assertRaises(ValidationError):
            Analysis.model_validate(dict(EMPTY, unexpected=True))

    def test_missing_provider_keys_and_failure(self):
        self.assertEqual(self.create(mode="live").status_code, 403)
        with patch.dict(os.environ, {"LIVE_ENABLED":"true"}):
            self.assertEqual(self.create(mode="live").status_code, 503)
        with self.assertRaisesRegex(ProviderError, "OPENAI_API_KEY"):
            asyncio.run(structured(Analysis,"test",{}))
        with patch.dict(os.environ, {"LIVE_ENABLED":"true", "OPENAI_API_KEY":"mock", "DEEPGRAM_API_KEY":"mock"}):
            url, owner = self.meeting(mode="live")
            self.post(url+"/state/start", owner)
            current = read(url.rsplit("/", 1)[1], owner["Authorization"][7:])
            current["transcript"] = [segment("Manufacturing", 0)]
            save(current)
            with patch("main.analyse_live", new=AsyncMock(side_effect=ProviderError("Provider failure"))) as provider:
                response = self.client.post(url+"/analyse", headers=owner)
                self.assertEqual(response.status_code, 502, response.text)
                provider.assert_awaited_once()
                self.assertEqual(self.client.get(url, headers=owner).json()["analysed_count"], 0)
            with patch("providers.httpx.AsyncClient.post", new=AsyncMock(return_value=httpx.Response(
                401, request=httpx.Request("POST","https://api.openai.com/v1/chat/completions")))):
                with self.assertRaisesRegex(ProviderError, "unavailable"):
                    asyncio.run(structured(Analysis,"test",{}))

    def test_final_transcription_groups_speakers(self):
        message = {"type":"Results", "is_final":True, "channel":{"alternatives":[{"words":[
            {"speaker":0,"start":1,"word":"hello","punctuated_word":"Hello."},
            {"speaker":1,"start":2,"word":"thanks","punctuated_word":"Thanks."}
        ]}]}}
        self.assertEqual([row["speaker"] for row in final_rows(message)], [1,2])
        self.assertEqual(final_rows(dict(message,is_final=False)), [])

    def test_deepgram_end_metadata_drains_without_waiting_for_socket_close(self):
        async def exercise():
            packets = asyncio.Queue()

            class Provider:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args):
                    pass

                def __aiter__(self):
                    return self

                async def __anext__(self):
                    return await packets.get()

                async def send(self, message):
                    if message == '{"type":"CloseStream"}':
                        await packets.put(json.dumps({"type":"Metadata"}))

            browser = AsyncMock()
            browser.receive.return_value = {"type":"websocket.receive","text":"finish"}
            with patch("streaming.connect", return_value=Provider()):
                await asyncio.wait_for(relay(browser, "fake", lambda rows: rows), 1)
            self.assertEqual([call.args[0]["type"] for call in browser.send_json.await_args_list], ["ready","drained"])

        asyncio.run(exercise())

    def test_mock_live_socket_and_analysis(self):
        with patch.dict(os.environ, {"LIVE_ENABLED":"true", "OPENAI_API_KEY":"mock", "DEEPGRAM_API_KEY":"mock"}):
            url, owner = self.meeting(mode="live")
            self.post(url+"/state/start", owner)

            async def relay(browser, key, persist):
                self.assertEqual(key, "mock")
                rows = persist([dict(speaker=2, at=1, text="Scan incoming pallets.")])
                await browser.send_json({"type":"transcript", "segments":rows})

            with patch("main.relay", side_effect=relay):
                with self.client.websocket_connect(url+"/audio", headers={"Origin":"http://localhost:5173"}) as socket:
                    socket.send_json({"token":owner["Authorization"][7:]})
                    self.assertEqual(socket.receive_json()["segments"][0]["speaker"], 2)
            with patch("main.analyse_live", new=AsyncMock(return_value=dict(EMPTY, summary="Recorded receiving."))):
                result = self.post(url+"/analyse", owner)
                self.assertEqual(result["analysis"]["summary"], "Recorded receiving.")
                self.assertEqual(result["analysed_count"], 1)
