import asyncio
import copy
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from demo import SCENARIOS, analyse_demo, segment, segment_count
from documents import (MAX_UPLOAD, SAMPLE_GUIDELINES, SAMPLE_NAME, build_sections, extract_pdf, make_pdf,
                       outline, preview_pdf, required_topics, sample_pdf)
from models import EMPTY, INDUSTRIES, Review
from providers import ProviderError, analyse_live, merge_analysis
from streaming import relay
import neon_store

def serverless():
    return os.getenv("VERCEL") == "1"


if not serverless():
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
app = FastAPI(title="Briefline")
origins = os.getenv("APP_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])
analysing = set()
streaming = set()
MAX_TRANSCRIPT = 45000
VERCEL_BODY_BUDGET = 4_400_000

@app.middleware("http")
async def limit_requests(request: Request, call_next):
    if request.method in ("POST", "PUT"):
        limit = MAX_UPLOAD + 65536 if request.url.path == "/api/meetings" else 220000
        length = request.headers.get("content-length")
        body_required = request.method == "PUT" or request.url.path == "/api/meetings"
        if length is None and body_required:
            if not serverless():
                return JSONResponse({"detail": "Request must include a content length."}, 411)
            if len(await request.body()) > limit:
                return JSONResponse({"detail": "Request exceeds the allowed size."}, 413)
        if length is not None and (not length.isdecimal() or len(length) > 10 or int(length) > limit):
            return JSONResponse({"detail": "Request exceeds the allowed size."}, 413)
    response = await call_next(request)
    if request.url.path.startswith("/api/meetings"):
        response.headers["Cache-Control"] = "no-store"
    return response

def database():
    path = Path(os.getenv("DB_PATH", str(Path(__file__).parent / "meetings.sqlite")))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS meetings (id TEXT PRIMARY KEY, owner TEXT NOT NULL, data TEXT NOT NULL)")
    return conn

def owner_hash(owner):
    return hashlib.sha256(owner.encode()).hexdigest()

def read(meeting_id, token):
    if not token:
        raise HTTPException(404, "Meeting not found.")
    if serverless():
        return neon_store.read(meeting_id, owner_hash(token))
    with closing(database()) as conn:
        row = conn.execute("SELECT data FROM meetings WHERE id = ? AND owner = ?",
                           (meeting_id, owner_hash(token))).fetchone()
    if not row:
        raise HTTPException(404, "Meeting not found.")
    return json.loads(row[0])

def save(meeting):
    with closing(database()) as conn, conn:
        conn.execute("UPDATE meetings SET data = ? WHERE id = ?", (json.dumps(meeting), meeting["id"]))

@contextmanager
def edit(meeting_id, secret):
    if serverless():
        if not secret:
            raise HTTPException(404, "Meeting not found.")
        with neon_store.edit(meeting_id, owner_hash(secret)) as meeting:
            yield meeting
        return
    meeting = read(meeting_id, secret)
    yield meeting
    save(meeting)

def public(meeting):
    result = {key: value for key, value in meeting.items() if key != "guidelines"}
    if meeting["guidelines"]:
        result["guideline_outline"] = [title for _, title in outline(meeting["guidelines"])]
        result["guideline_topics"] = required_topics(meeting["guidelines"])
    if meeting["mode"] == "demo":
        result["demo_count"] = segment_count(meeting["industry"])
    return result

def live_enabled():
    return not public_demo_only() and os.getenv("LIVE_ENABLED", "false").lower() == "true"

def public_demo_only():
    return serverless() or os.getenv("PUBLIC_DEMO_ONLY", "false").lower() == "true"

def guidelines_upload_allowed():
    return not public_demo_only() or serverless()

def token(authorization):
    return authorization[7:] if authorization.startswith("Bearer ") and len(authorization) <= 120 else ""

@app.get("/api/config")
def config():
    return {"live": live_enabled() and bool(os.getenv("DEEPGRAM_API_KEY") and os.getenv("OPENAI_API_KEY")),
            "public_demo_only": public_demo_only(),
            "guidelines_upload": guidelines_upload_allowed(),
            "scenarios": {name: {key: data[key] for key in ("project", "client", "objective")}
                          for name, data in SCENARIOS.items()}}

@app.get("/api/guidelines/sample")
async def download_sample():
    return Response(await asyncio.to_thread(sample_pdf), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{SAMPLE_NAME}"'})

@app.post("/api/meetings", status_code=201)
async def create(project: str = Form(max_length=120), client: str = Form(max_length=120),
                 industry: str = Form(max_length=40), objective: str = Form(max_length=1500),
                 participants: str = Form("", max_length=500), mode: Literal["demo", "live"] = Form(),
                 consent: bool = Form(), guidelines: UploadFile | None = File(None),
                 sample: bool = Form(False)):
    if not all(value.strip() for value in (project, client, objective)) or industry not in INDUSTRIES or not consent:
        raise HTTPException(422, "Complete the meeting details and confirm consent.")
    if mode == "demo" and industry not in SCENARIOS:
        raise HTTPException(422, "Choose one of the three demo scenarios.")
    if mode == "live":
        if not live_enabled():
            raise HTTPException(403, "Live meetings are disabled on this deployment.")
        if not config()["live"]:
            raise HTTPException(503, "Configure the Deepgram and OpenAI API keys on the server.")
    if public_demo_only():
        if guidelines and not guidelines_upload_allowed():
            raise HTTPException(422, "Uploads are disabled in the public demo.")
        scenario = SCENARIOS[industry]
        project, client, objective = (scenario[key] for key in ("project", "client", "objective"))
        participants = ""
    if sample and guidelines:
        raise HTTPException(422, "Choose either the sample guidelines or an uploaded PDF.")
    text = SAMPLE_GUIDELINES if sample else ""
    filename = SAMPLE_NAME if sample else ""
    if guidelines:
        filename = (guidelines.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if (guidelines.content_type != "application/pdf" or not filename.lower().endswith(".pdf")
                or len(filename) > 180 or not filename.isprintable()):
            raise HTTPException(422, "Upload a PDF file.")
        try:
            text = await asyncio.to_thread(extract_pdf, await guidelines.read(MAX_UPLOAD + 1))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    meeting_id, secret = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
    meeting = dict(id=meeting_id, project=project.strip(), client=client.strip(), industry=industry,
                   objective=objective.strip(), participants=participants.strip(), mode=mode,
                   guidelines=text, guideline_name=filename,
                   sample_guidelines=sample,
                   status="ready", transcript=[], speakers={}, analysis=copy.deepcopy(EMPTY),
                   analysed_count=0, sections=[], elapsed=0, running_since=None)
    if serverless():
        await asyncio.to_thread(neon_store.create, meeting, owner_hash(secret))
    else:
        with closing(database()) as conn, conn:
            conn.execute("INSERT INTO meetings VALUES (?, ?, ?)", (meeting_id, owner_hash(secret), json.dumps(meeting)))
    return {"meeting": public(meeting), "token": secret}

@app.get("/api/meetings/{meeting_id}")
async def get(meeting_id: str, authorization: str = Header("")):
    return public(read(meeting_id, token(authorization)))

@app.delete("/api/meetings/{meeting_id}", status_code=204)
async def delete(meeting_id: str, authorization: str = Header("")):
    secret = token(authorization)
    if serverless():
        if not secret:
            raise HTTPException(404, "Meeting not found.")
        await asyncio.to_thread(neon_store.delete, meeting_id, owner_hash(secret))
        return Response(status_code=204)
    read(meeting_id, secret)
    with closing(database()) as conn, conn:
        conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
    return Response(status_code=204)

@app.get("/api/cron/demo-cleanup", include_in_schema=False)
def cleanup_demo(authorization: str = Header("")):
    secret = os.getenv("CRON_SECRET")
    supplied = token(authorization)
    if not serverless() or not secret or not secrets.compare_digest(supplied.encode(), secret.encode()):
        raise HTTPException(404, "Not found.")
    with neon_store.connection() as conn:
        deleted = neon_store.cleanup(conn)
    return JSONResponse({"deleted": deleted}, headers={"Cache-Control": "no-store"})

@app.post("/api/meetings/{meeting_id}/state/{action}")
async def lifecycle(meeting_id: str, action: Literal["start", "pause", "resume", "end"],
                    authorization: str = Header("")):
    with edit(meeting_id, token(authorization)) as meeting:
        transitions = {"start": ("ready", "running"), "pause": ("running", "paused"),
                       "resume": ("paused", "running"), "end": (("running", "paused"), "ended")}
        source, target = transitions[action]
        if meeting["status"] not in ((source,) if isinstance(source, str) else source):
            raise HTTPException(409, "That action is unavailable in the current meeting state.")
        if action == "end" and meeting["mode"] == "live" and (meeting_id in streaming or meeting_id in analysing):
            raise HTTPException(409, "Wait for transcription to finish before ending.")
        now = time.time()
        if meeting["running_since"] is not None:
            meeting["elapsed"] += now - meeting["running_since"]
        meeting["running_since"] = now if target == "running" else None
        meeting["status"] = target
        if target == "ended":
            meeting["sections"] = build_sections(meeting)
        return public(meeting)


@app.post("/api/meetings/{meeting_id}/demo")
async def demo_tick(meeting_id: str, authorization: str = Header("")):
    with edit(meeting_id, token(authorization)) as meeting:
        if meeting["mode"] != "demo" or meeting["status"] != "running":
            raise HTTPException(409, "Start a demo meeting before playing the transcript.")
        index = len(meeting["transcript"])
        if index < segment_count(meeting["industry"]):
            meeting["transcript"].append(segment(meeting["industry"], index))
            if len(meeting["transcript"]) in (3, 5, 6, 8, 9, 10, 11, 12, 14, 15, segment_count(meeting["industry"])):
                meeting["analysis"] = merge_analysis(
                    meeting["analysis"], analyse_demo(meeting), meeting["transcript"], meeting["guidelines"])
                meeting["analysed_count"] = len(meeting["transcript"])
        return public(meeting)


@app.put("/api/meetings/{meeting_id}/speakers/{speaker}")
async def rename(meeting_id: str, speaker: int, payload: dict[str, str], authorization: str = Header("")):
    with edit(meeting_id, token(authorization)) as meeting:
        name = payload.get("name", "").strip()
        if not 1 <= len(name) <= 60 or not any(row["speaker"] == speaker for row in meeting["transcript"]):
            raise HTTPException(422, "Enter a name between 1 and 60 characters for a transcript speaker.")
        meeting["speakers"][str(speaker)] = name
        return public(meeting)


@app.post("/api/meetings/{meeting_id}/analyse")
async def analyse(meeting_id: str, authorization: str = Header("")):
    secret = token(authorization)
    if serverless():
        with edit(meeting_id, secret) as meeting:
            if meeting["status"] == "ready":
                raise HTTPException(409, "Start the meeting before analysing.")
            count = len(meeting["transcript"])
            if count != meeting["analysed_count"]:
                meeting["analysis"] = merge_analysis(
                    meeting["analysis"], analyse_demo(meeting), meeting["transcript"], meeting["guidelines"])
                meeting["analysed_count"] = count
                if meeting["status"] == "ended":
                    meeting["sections"] = build_sections(meeting)
            return public(meeting)
    meeting = read(meeting_id, secret)
    if meeting_id in analysing:
        raise HTTPException(409, "Analysis is already running.")
    if meeting["status"] == "ready":
        raise HTTPException(409, "Start the meeting before analysing.")
    count = len(meeting["transcript"])
    if count == meeting["analysed_count"]:
        return public(meeting)
    analysing.add(meeting_id)
    try:
        result = analyse_demo(meeting) if meeting["mode"] == "demo" else await analyse_live(meeting)
        current = read(meeting_id, secret)
        current["analysis"] = merge_analysis(current["analysis"], result, meeting["transcript"], meeting["guidelines"])
        current["analysed_count"] = count
        if current["status"] == "ended":
            current["sections"] = build_sections(current)
        save(current)
        return public(current)
    except ProviderError as error:
        raise HTTPException(502, str(error)) from None
    finally:
        analysing.discard(meeting_id)

@app.put("/api/meetings/{meeting_id}")
async def review(meeting_id: str, changes: Review, authorization: str = Header("")):
    with edit(meeting_id, token(authorization)) as meeting:
        if meeting["status"] != "ended" or (meeting["mode"] == "live" and meeting_id in analysing):
            raise HTTPException(409, "Finish the meeting and analysis before saving the review.")
        data = changes.model_dump()
        if any(not item["title"].strip() or not item["description"].strip() for item in data["analysis"]["requirements"]):
            raise HTTPException(422, "Each requirement needs a title and description.")
        keys = [section["key"] for section in data["sections"]]
        if len(keys) != len(set(keys)):
            raise HTTPException(422, "Document section keys must be unique.")
        for group in ("requirements", "questions"):
            ids = [item["id"] for item in data["analysis"][group]]
            if len(ids) != len(set(ids)):
                raise HTTPException(422, "Requirement and question IDs must be unique.")
        requirement_ids = {r["id"] for r in data["analysis"]["requirements"]}
        for question in data["analysis"]["questions"]:
            if question["requirement"] not in requirement_ids:
                question["requirement"] = None
        if len(json.dumps(data)) > 200000:
            raise HTTPException(422, "This review exceeds the storage limit.")
        meeting.update(data)
        return public(meeting)


@app.get("/api/meetings/{meeting_id}/brd")
async def export(meeting_id: str, authorization: str = Header("")):
    meeting = read(meeting_id, token(authorization))
    if meeting["status"] != "ended":
        raise HTTPException(409, "End the meeting before exporting.")
    pdf = await asyncio.to_thread(make_pdf, meeting)
    if serverless() and len(pdf) > VERCEL_BODY_BUDGET:
        raise HTTPException(413, "This draft exceeds the export limit. Shorten large sections and try again.")
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="business-requirements-draft.pdf"'})

@app.get("/api/meetings/{meeting_id}/brd/preview")
async def preview(meeting_id: str, authorization: str = Header("")):
    meeting = read(meeting_id, token(authorization))
    if meeting["status"] != "ended":
        raise HTTPException(409, "End the meeting before previewing the draft.")
    return await asyncio.to_thread(preview_pdf, meeting, byte_budget=VERCEL_BODY_BUDGET if serverless() else None)

@app.websocket("/api/meetings/{meeting_id}/audio")
async def audio(websocket: WebSocket, meeting_id: str):
    if websocket.headers.get("origin") not in origins or not config()["live"]:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive_json(), 5)
        secret = message["token"]
        meeting = read(meeting_id, secret)
        if meeting["mode"] != "live" or meeting["status"] != "running" or meeting_id in streaming:
            raise HTTPException(409)
    except Exception:
        await websocket.close(code=1008)
        return
    streaming.add(meeting_id)
    offset = meeting["elapsed"] + max(0, time.time() - meeting["running_since"])

    def persist(rows):
        current = read(meeting_id, secret)
        if current["status"] not in ("running", "paused"):
            return []
        size = sum(len(row["text"]) for row in current["transcript"])
        final = []
        for row in rows:
            size += len(row["text"])
            if size > MAX_TRANSCRIPT or len(current["transcript"]) >= 1000:
                raise ProviderError("Transcript limit reached. End the meeting to review recorded content.")
            row.update(id=len(current["transcript"]) + 1, at=row["at"] + offset)
            current["transcript"].append(row)
            final.append(row)
        save(current)
        return final

    try:
        await relay(websocket, os.environ["DEEPGRAM_API_KEY"], persist)
    finally:
        streaming.discard(meeting_id)
        try:
            await websocket.close()
        except RuntimeError:
            pass
