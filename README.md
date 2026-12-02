# Briefline

Briefline is a discovery workspace for business analysts. It turns meeting dialogue into requirements, traceable evidence, follow-up questions, and an editable Business Requirements Document (BRD).

## Features

- Three fictional, credential-free demos for manufacturing, IT and retail, with local speech synthesis, speaker labels and playback controls.
- Requirements and follow-up questions linked to transcript evidence, with analyst approval, question resolution and editable BRD sections.
- Built-in sample guidelines that add a required ERP integration topic, plus PDF preview and export.
- Responsive light and dark themes. Local live meetings support microphone transcription, speaker diarisation and structured analysis when configured.

## Screenshots

| Meeting setup | Meeting workspace | Review and export |
| --- | --- | --- |
| ![Meeting setup](output/ui-redesign/setup-desktop-light.jpg) | ![Meeting workspace](output/ui-redesign/workspace-active-speaker.jpg) | ![Review and export](output/ui-redesign/review-desktop-light.jpg) |

[Mobile, alternate themes and PDF preview](output/ui-redesign)

## Run locally

With Docker and Compose installed:

```sh
docker compose up --build
```

Open [Briefline](http://localhost:5173). Choose a scenario, optionally select **Use sample guidelines**, confirm the simulation and start playback. Each 18-turn demo runs for about 2½ minutes at normal speed and opens review automatically. Use the speed and mute controls as needed. Briefline uses local English system voices when available and otherwise plays the transcript on the same schedule. Resuming or changing speed restarts the current turn.

For local development, install Python 3.12 and Node 22. In PowerShell, use two terminals from the repository root:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
.venv\Scripts\python -m uvicorn main:app --app-dir backend --port 8000 --ws-max-size 300000
```

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

On macOS or Linux substitute `.venv/bin/python` and `npm`. Vite proxies API and WebSocket requests during development. Keep one API worker for the SQLite deployment and the in-process stream and analysis locks.

## Architecture

```mermaid
flowchart LR
  Browser["React / TypeScript"]
  API["FastAPI"]
  DB[("SQLite")]
  Deepgram["Deepgram"]
  OpenAI["OpenAI"]
  PDF["PyMuPDF / ReportLab"]
  Browser <-->|HTTP and WebSocket| API
  API <--> DB
  API <-->|Audio and diarised results| Deepgram
  API <-->|Structured analysis| OpenAI
  API <--> PDF
```

Each meeting has a per-meeting access token kept in browser session storage. SQLite stores the token hash and meeting data. The active meeting can be reloaded in its original tab. Deleting a meeting removes its database row. The API forwards microphone chunks in memory and stores only final transcript segments. Live analysis checks for new transcript segments at roughly 20-second intervals while a meeting is open. The demo analyses progressively at scripted milestones so that it can show an open question before the answer arrives.

The live analysis payload includes the meeting objective, industry, guidelines, transcript and previous findings. Model results pass a strict schema check and require verbatim evidence for transcript-derived requirements and automatically answered questions. The analyst can rename speaker labels and approve the final wording. Guideline PDFs can reorder or rename recognised headings and include custom numbered headings. Use `Required topic: Topic name` on a separate line for explicit topic detection. Include that topic as a numbered heading to give it a dedicated section. The sample adds an ERP section and a scripted ERP follow-up in the demo, while live analysis formulates its own question from the conversation and guidelines.

## Environment

Copy `.env.example` to `.env` for backend overrides. Leave the default settings for a local demo.

| Variable | Use |
| --- | --- |
| `LIVE_ENABLED` | Defaults to `false`. Set `true` on an access-controlled deployment to enable paid live mode. |
| `DEEPGRAM_API_KEY` | Backend key for streaming transcription. Required for live mode. |
| `OPENAI_API_KEY` | Backend key for structured analysis. Required for live mode. |
| `OPENAI_MODEL` | Structured Outputs-capable model. Defaults to `gpt-4o-mini`. |
| `PUBLIC_DEMO_ONLY` | Forces live mode off and uses built-in scenario metadata. The Vercel demo allows validated guideline uploads. |
| `APP_ORIGINS` | Comma-separated allowed frontend origins for browser API calls and WebSockets. Include the exact scheme, hostname and port. |
| `DB_PATH` | SQLite path. The local default is `backend/meetings.sqlite`. The container default is `/data/meetings.sqlite`. |
| `VITE_API_URL` | Public backend origin, set at frontend build time for a split deployment. Keep provider keys out of all Vite variables. |

Live microphone streaming requires HTTPS or localhost and Opus recording support. Chrome or Firefox are customarily suitable. Browser clients may reconnect with a fresh stream after a disconnect. Speaker numbering is provider-generated, and may change after reconnection.

### Manual microphone smoke test

1. Confirm the ignored repository-root `.env` has `LIVE_ENABLED=true`, `PUBLIC_DEMO_ONLY=false`, and both provider keys. From the repository root run `docker compose up --build -d` so Compose applies the current configuration.
2. Open [localhost:5173](http://localhost:5173) in Chrome or Firefox. Select **Live meeting**, enter fictional Manufacturing details, choose **Use sample guidelines** and give consent. Start the meeting and allow microphone access for localhost.
3. Say “Operators must scan every pallet at receiving and record the bin location.” After a short pause, have a second consenting speaker say “Supervisors must see stock by bin.” Check for final transcript rows and speaker labels. The label count depends on the audio and speaker separation.
4. For a single OpenAI request, end the meeting promptly once the lines have been spoken. The final pass should capture the stated requirements and ask about ERP integration because the sample makes that a required topic. To check a second analysis update, use **Analyse now** after the first transcript arrives, then say “The ERP is Atlas and receives a nightly file of pallet receipts” and end the meeting.
5. In **Review & export**, verify the follow-up status and supporting evidence, then preview the BRD. Select **Download PDF** to prepare it and **Save PDF** to save it. If Deepgram reports an incomplete stream close, review the last transcript lines for missing words.

## Deploy the public demo on Vercel Hobby with Neon Free

The production frontend is a Vite project on Vercel's CDN. A second Vercel project runs FastAPI as a Python function. Neon stores the demo meeting document as JSONB, keyed by meeting ID and a hash of its bearer token. Row locks serialize updates within each meeting, and Postgres coordinates admission across function instances. The browser keeps the meeting token in tab session storage. Local Docker continues to use SQLite and the existing live providers.

1. Create a Neon **Free** project and run [the schema](backend/neon.sql) in its SQL editor. Copy the pooled Postgres connection URL with TLS enabled.
2. Import the GitHub repository into a Vercel **Hobby** scope. Create the API project with root directory `backend` and the **FastAPI** preset. Set the backend's server-side `DATABASE_URL` to the pooled Neon URL, `PUBLIC_DEMO_ONLY=true`, `LIVE_ENABLED=false`, and `CRON_SECRET` to a random value of at least 32 characters. Leave both paid provider keys unset. [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi)
3. Import the repository again with root directory `frontend` and the **Vite** preset. Set `VITE_API_URL` to the API project's HTTPS origin at build time. Use `npm run build` and output directory `dist`. [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite)
4. Set `APP_ORIGINS` on the API project to the exact frontend production origin and redeploy the API. Confirm `/api/config` reports `public_demo_only: true`, `live: false`, and `guidelines_upload: true`. Test preflight, cross-meeting access rejection, and all three demos through review and export.

Production sessions expire 24 hours after creation. A daily authenticated Vercel cron and new-meeting requests remove expired rows. The database admits at most 500 active sessions, and the demo returns a capacity message when full. Uploaded text-based PDFs have a 4 MiB file limit. The API retains only the extracted text and filename with the meeting. Use fictional or otherwise non-sensitive guidelines for the public demo.

## Verification

```powershell
.venv\Scripts\python -m unittest discover -s backend -v
npm.cmd --prefix frontend run build
node --test frontend/test/demoSpeech.test.mjs
docker compose config -q
```

Automated tests use a temporary database and mock provider failures. To regenerate the sample PDFs, run `.venv\Scripts\python backend/generate_examples.py`. The resulting [synthetic guidelines](output/pdf/synthetic-company-guidelines.pdf) and [example BRD](output/pdf/example-warehouse-brd.pdf) are included.

Set `BRIEFLINE_TEST_POSTGRES_URL` to a disposable PostgreSQL database to include the serverless regression suite. It tests all scenario workflows, concurrent writes, bearer-token isolation, uploads, PDF response sizes, and expiry.

## MVP limits

- Guideline extraction supports text-based PDFs up to 4 MB, 20 pages and 12,000 characters. Document headings are matched using known names and numbered headings. Briefline uses its own PDF formatting. Scanned templates need text conversion before upload.
- Live transcript history is capped at 45,000 characters and 1,000 final segments. Audio during a disconnect is unavailable and diarisation requires analyst review.
- The demo and local developer deployment are designed for individual meetings in one browser session. Closing the session can lose the access token.
- Public demo sessions expire after 24 hours. Export drafts you want to keep. Vercel Hobby and Neon Free usage quotas apply, and the first request after idle may take longer.
- Vercel Functions limit requests and responses to 4.5 MB. Briefline caps the upload envelope near 4 MiB and trims large preview responses at a page boundary. Extremely large exports return a size error. [Vercel Function limits](https://vercel.com/docs/functions/limitations)
- Real-provider smoke testing uses synthetic Opus audio. Physical microphone permissions, capture and in-room speaker separation require the manual browser test above.
