# Netrasaathi (नेत्रसाथी)
## Universal Voice-First Assistive STEM Learning Platform

Netrasaathi is an accessible, voice-first web platform engineered for visually, hearing, and physically impaired students. It transforms complex visual study materials (diagrams, flowcharts, graphs, formulas, tables) into structured, spoken audio explanations and synchronized live captions in multiple languages, with hands-free voice commands and grounded Q&A.

---

## Core Capabilities & Architectural Pillars

1. **Accessibility & Usability**:
   * High-contrast accessible educational layout with a crisp vector emblem (`Logo.tsx` and `/icon.svg`), interactive 3D Voice Tutor (`VoiceAvatar3D`), and non-color-only status indicators.
   * Full keyboard navigation without mouse: `Space` (Play/Pause), `N` (Next Card), `P` (Previous Card), `R` (Repeat), `M` (Stop), `C` (Voice Commands), `V` (Direct Voice Ask), `H` (Voice Guide).
   * Skip-to-content bypass link for screen readers, ARIA live regions matching displayed UI and speech output, and visual frequency waveform meters for deaf or hard-of-hearing students.

2. **Privacy Layer (FR16 & PRD)**:
   * Automatic redaction of sensitive Indian and global PII (Aadhaar numbers, PAN cards, phone numbers, email addresses) using Microsoft Presidio and spaCy NLP before external AI processing.
   * Lazy loading of heavy NLP models to preserve memory on cloud container runtimes.
   * Solid opaque black burn-in image redaction on 200 DPI page scans.
   * Audit trail records timestamps and actions only, strictly omitting raw document text or student question transcripts.

3. **Multi-Modal Visual Understanding (Two-Stage OpenAI Vision AI)**:
   * **Stage A (once per page):** Extracts language-neutral structured content (`diagram`, `flowchart`, `graph`, `table`, `formula`, `text`, key terms) into `pages.stage_a_json`.
   * **Stage B (per language and detail level):** Generates `short`, `standard`, or `detailed` pedagogical blocks with localized `extra_help_text` disclaimers, cached in `page_explanations`, with per-block Unicode script validation and single-block JSON translation repair fallback.
   * Clear error handling and automatic fallback to raw extracted 200 DPI OCR text when external AI services or page images are unavailable.

4. **Spoken Audio Reader & Multilingual Support**:
   * Strictly supports the **7 approved Indian languages**: English (India) `en-IN`, Hindi `hi-IN`, Bengali `bn-IN`, Tamil `ta-IN`, Telugu `te-IN`, Marathi `mr-IN`, and Malayalam `ml-IN`.
   * Client-side Web Speech synthesis with `voiceschanged` awaiting, low-latency sentence chunking, script-aware voice selection, and automatic fallback to backend neural TTS (`/api/v1/audio/tts` using `gpt-4o-mini-tts` with native pronunciation instructions for regional Indian scripts).
   * Real-time word-boundary tracking with synchronized highlighted captions for deaf and hard-of-hearing learners.

5. **Speech-to-Text & Hands-Free Voice Commands**:
   * Browser microphone speech recognition with real-time audio volume visualizer.
   * Multilingual phonetic command recognition for navigation:
     * Next: *"next"*, *"forward"*, *"aage"*, *"agla"*, *"porer"*
     * Previous: *"previous"*, *"back"*, *"peechhe"*, *"pichla"*, *"agero"*
     * Repeat: *"repeat"*, *"again"*, *"dobara"*, *"phir se"*
     * Play/Pause: *"play"*, *"chalao"*, *"shuru"*, *"stop"*, *"roko"*, *"ruk jao"*
     * Speed: *"slower"*, *"dheere"*, *"faster"*, *"tez"*, *"jaldi"*
     * Assistance: *"help"*, *"madad"*, *"captions"*, *"language"*, *"bhasha"*

6. **Grounded Q&A Engine**:
   * Intent resolution runs before TF-IDF retrieval for summaries (*"Summarize the core concepts..."*), block/page navigation (*"Explain block 2 again"*), and type-scoped requests (*"Explain the flowchart"*), using only stored page/block context and citing exact page and block numbers.
   * Ordinary content questions continue to use `TfidfVectorizer(stop_words="english", ngram_range=(1, 2))` with `top_k=3` and a strict `0.04` cosine similarity threshold.
   * Explicit `{ answer, grounded, citations, reason }` responses ensure refusals and missing-content states are clearly labeled in the UI rather than marked `"Verified Answer"`.

7. **Production Cloud Resilience (Render & Vercel)**:
   * Background asynchronous processing pipeline: uploads return immediately (`uploaded`), while pages are parsed, redacted, and analyzed sequentially in the background.
   * Resilient PostgreSQL connectivity: normalizes `postgres://` and `postgresql+psycopg://` to `postgresql://`, enforces `sslmode=require` on Neon/Supabase, resolves IPv4 `hostaddr` for Render containers without outbound IPv6, and uses connection pooling (`pool_pre_ping`, `pool_recycle`, `pool_size=5`).
   * Ephemeral disk resilience: if a container restart removes temporary scans, the API serves persistent text blocks and structured cards without crashing, and `/ask` clearly reports unprocessed documents when no blocks or OCR text exist.
   * Free Render disks reset on restart. Connect a managed PostgreSQL database (such as **Neon** or **Supabase** free tier) to Render's `DATABASE_URL` so user accounts (stored as salted `bcrypt` hashes) and study metadata persist permanently across restarts. Attach a Persistent Disk at `STORAGE_PATH` if you want uploaded page images to survive restarts as well.
   * Concurrency locks and explicit garbage collection (`gc.collect()`) to operate stably within a 512 MB RAM limit.

---

## Repository Structure

```text
Netrasaathi/
|-- backend/
|   |-- alembic/             (Database migration scripts and version history)
|   |-- app/
|   |   |-- models/          (User, Document, Page, Block, PageExplanation, AuditLog)
|   |   |-- routers/         (auth, documents, admin, audio)
|   |   |-- schemas/         (Pydantic validation schemas)
|   |   |-- security/        (JWT tokens, bcrypt + strong password policy, RBAC dependencies)
|   |   |-- services/        (languages, reader, storage, privacy, vision, qa, pipeline)
|   |   |-- config.py        (Pydantic settings with .env validation)
|   |   |-- database.py      (SQLAlchemy engine, connection pool, and migrations)
|   |   `-- main.py          (FastAPI entrypoint with CORS and route mounting)
|   |-- tests/               (82 automated backend unit tests)
|   |-- Dockerfile           (Hardened container build with curl healthcheck)
|   `-- requirements.txt     (Python dependencies)
|-- frontend/
|   |-- src/
|   |   |-- app/             (Next.js App Router: landing, dashboard, reader, upload, admin, auth)
|   |   |-- components/      (accessibility, player, reader, ui, voice)
|   |   |-- lib/             (api client, auth, languages, multilingual, password, qaHelpers, speech, types, utils, mock data)
|   |   `-- tests/           (35 automated client and accessibility unit tests)
|   |-- package.json
|   `-- tsconfig.json
|-- Netrasaathi_PRD.md        (Product Requirements Document)
|-- Netrasaathi_Architecture.md (System Architecture & Security Specification)
`-- README.md
```

---

## Installation & Setup Guide

### Prerequisites
* Python 3.11+
* Node.js 18+ (tested on Node.js 20+)
* Optional: Tesseract OCR (if local OCR is required). On Windows, install the extra Tesseract language data files (ben, tam, tel, mar, mal) and set TESSERACT_CMD.

### 1. Environment Configuration
Create a `.env` file in the project root by copying `.env.example` (never commit `.env`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | Runtime mode (`development` or `production`) |
| `SECRET_KEY` | dev key | Strong random 32+ char hex key for JWT signing |
| `DATABASE_URL` | `sqlite:///./netrasaathi.db` | PostgreSQL connection URL in production (`postgres://` auto-normalized to `postgresql://`) |
| `STORAGE_PATH` | `uploads` | Directory path for uploaded documents and rendered page images (alias: `UPLOAD_DIR`) |
| `OPENAI_API_KEY` | `""` | OpenAI key for Stage A/B Vision, grounded Q&A synthesis, and TTS |
| `MODEL_NAME` | `gpt-4o-mini` | Default chat model used for grounded Q&A synthesis |
| `MAX_UPLOAD_SIZE_MB` | `10` | Maximum upload file size in MB (alias: `MAX_FILE_SIZE_MB`) |
| `CORS_ORIGINS` | `https://netrasaathi-app.vercel.app,http://localhost:3000` | Comma-separated list of allowed frontend origins |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` (dev) | Backend API base URL configured on Vercel for the Next.js frontend |

### Deploying on Render
1. Set `ENVIRONMENT=production`, `SECRET_KEY`, `OPENAI_API_KEY`, `MODEL_NAME=gpt-4o-mini`, and `MAX_UPLOAD_SIZE_MB=10` in Render -> **Environment**.
2. Connect a persistent PostgreSQL database (Render Postgres, Neon, or Supabase) to `DATABASE_URL` so user accounts and extracted blocks persist across restarts.
3. Attach a Render **Persistent Disk** mounted at `STORAGE_PATH` (e.g. `/var/data/uploads`). On free-tier instances without a persistent disk, uploaded image files are lost on container restart, and `/ask` reports missing unprocessed documents clearly instead of a generic refusal.
4. Set `CORS_ORIGINS` to include your Vercel production URL (`https://netrasaathi-app.vercel.app`).
5. Verify `/health` returns `status: "ok"`, `db_type: "postgres"`, and `openai_configured: true`.

### 2. Backend Setup & Run

```powershell
# Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # Linux/macOS

# Install dependencies
pip install -r backend/requirements.txt
python -m spacy download en_core_web_sm

# Run FastAPI server
python -m uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

The interactive OpenAPI documentation will be available at: `http://localhost:8000/docs`

### 3. Frontend Setup & Run

```powershell
cd frontend
npm install

# Start development server
npm run dev
```

The accessible web application will be available at: `http://localhost:3000`

---

## Running the Automated Test Suite

### Backend Unit Tests (82 Tests)
Validates configuration, bcrypt hashing, strong password validation, JWT authentication, multi-tenant document isolation, PII redaction, Presidio Indian recognizers, Vision AI block structuring, intent + TF-IDF grounded Q&A, Alembic migrations, database persistence, and production security hardening:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

*Expected output*: `82 passed`

### Frontend Unit Tests (35 Tests)
Validates formatting utilities, screen-reader ARIA labels, zero-latency sentence chunking, script-aware voice selection, multi-lingual voice commands, password strength validation, Q&A badge/citation guards, dynamic sample chips, audit log privacy verification, contrast ratio calculation, and production UI guards:

```powershell
npm test --prefix frontend
```

*Expected output*: `35 tests, 11 suites, 35 pass, 0 fail`

### Production Build Verification
Verifies TypeScript type safety, static page generation, and webpack asset bundling:

```powershell
npm run build --prefix frontend
```

*Expected output*: `Compiled successfully, Finished TypeScript, Generating static pages (10/10)`

---

## Accessibility Keyboard Quick-Reference

| Key | Action | Context |
| :--- | :--- | :--- |
| `Space` | Play / Pause narration | Talking Reader |
| `N` | Move to next card | Talking Reader |
| `P` | Move to previous card | Talking Reader |
| `R` | Repeat current card | Talking Reader |
| `M` | Stop audio playback | Talking Reader |
| `C` | Toggle hands-free voice commands | Talking Reader |
| `V` | Open Direct Voice Concept Explainer | Global |
| `H` | Open Voice Commands spoken reference guide | Talking Reader |
| `Tab` | Sequentially navigate interactive controls | Global |

---

## Security Compliance & Privacy Invariants

* **Strong Password Policy & Bcrypt Storage**: Signups enforce at least 8 characters including uppercase, lowercase, digit, and special character on both backend (`UserCreate`) and frontend (`validatePasswordStrength`) with accessible live checklists, stored strictly as salted `bcrypt` password hashes (`rounds=12`).
* **Multi-Tenant Isolation**: Every database query on `/documents` strictly filters by the authenticated `user_id`. Students can never view, download, or query another student's courseware.
* **Production Secret Key Enforcement**: On startup in production mode, the server rejects default development secret keys to protect against JWT forgery.
* **Privacy-Preserving Audit Trails**: Audit tables store `id`, `user_id`, `action`, `document_id`, `ip_address`, and `created_at`. No raw document text, OCR transcript, student question, or AI answer string is ever logged.
* **PII Defense-in-Depth**: Indian national IDs (Aadhaar, PAN), phone numbers, and emails are identified using Microsoft Presidio and permanently redacted on disk with solid opaque black Pillow rectangles prior to multi-modal analysis.
* **Groundedness Guardrails**: Answers come only from your uploaded material. Pre-TF-IDF intent handling resolves navigation, summary, and visual-type requests strictly from stored blocks, while ordinary content queries use `TfidfVectorizer(stop_words="english", ngram_range=(1, 2))` (`top_k=3`, `0.04` cosine threshold). Out-of-scope questions are refused with `"I cannot find that in your document."`, `grounded=false`, and no page citation chips.
