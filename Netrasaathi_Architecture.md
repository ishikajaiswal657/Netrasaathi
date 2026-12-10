# Netrasaathi: System Architecture & Security Specification

## 1. High-Level Architecture

```text
  Student / Admin (Keyboard, Screen Reader, Voice, Captions)
            |
   Next.js 16 Frontend (Vercel: App Router, TypeScript, Tailwind)
   - Vector brand emblem & icon.svg, 3D Voice Tutor (VoiceAvatar3D)
   - Accessible signup checklist & strong password strength validation
   - Talking Reader (7 languages, 3 detail levels, dynamic Q&A chips)
   - Speech engine: chunked Web Speech TTS/STT + backend neural TTS fallback
            |  HTTPS + JWT Bearer Token
            v
   FastAPI Backend (Render Docker Container, single Uvicorn worker)
   |-- Auth & Security   --> JWT, bcrypt (rounds=12), strong password policy, RBAC
   |-- Storage Service   --> STORAGE_PATH per-user isolation + magic-byte validation
   |-- Pipeline Worker   --> Thread-locked sequential processing + gc.collect()
   |-- Reader Service    --> PyMuPDF (200 DPI) + multi-lang Tesseract OCR
   |-- Privacy Service   --> Lazy Presidio + Indian PII regex + Pillow black burn-in
   |-- Vision Service    --> Stage A extraction + Stage B 7-lang explanation & repair
   |-- Q&A Service       --> Intent resolver -> TF-IDF (0.04) -> grounded synthesis
   |-- Audio Router      --> /api/v1/audio/tts (gpt-4o-mini-tts + script detection)
   |-- Audit Logger      --> Zero-content action logs + /health diagnostic endpoint
            |
            v
   PostgreSQL (Neon / Render Postgres / SQLite local dev)
   (users, documents, pages, blocks, page_explanations, audit_logs)
```

## 2. Core Components & Tooling

| Component | Technology | Responsibility |
|---|---|---|
| Frontend | Next.js 16.4.6, React, TypeScript, Tailwind CSS | Accessible UI, Talking Reader, Voice Question Panel, strong signup validation, demo mode |
| Speech Output | Web Speech API + OpenAI `gpt-4o-mini-tts` | Fast sentence-chunked playback with `voiceschanged` handling and automatic backend neural TTS fallback for Indian regional scripts |
| Speech Input | Browser `SpeechRecognition` + Web Audio analyzer | Hands-free voice commands and voice Q&A dictation with unsupported-browser notices |
| Backend API | FastAPI + Pydantic v2 + Uvicorn | Validation, RBAC dependencies, async background pipeline, CORS middleware |
| Database & Migrations | SQLAlchemy 2.0 + Alembic + `psycopg2-binary` / `psycopg[binary]` | Schema management, `postgres://`/`postgresql+psycopg://` normalization, Neon/Supabase `sslmode=require`, IPv4 `hostaddr` preference |
| PDF & OCR | PyMuPDF + `pytesseract` | 200 DPI page rendering, native text extraction, multi-language OCR (`eng+hin+ben+tam+tel+mar+mal` fallback to installed packs) |
| Privacy & Redaction | Microsoft Presidio + spaCy (`en_core_web_sm`) + Pillow | Detects Aadhaar, PAN, emails, phones, names; blacks out bounding boxes on page images |
| Vision & Translation | OpenAI Chat Completions (`beta.chat.completions.parse` + JSON fallback) | Two-stage visual extraction/pedagogy + per-block target Unicode script enforcement |
| Grounded Q&A | Custom Intent Resolver + `scikit-learn` `TfidfVectorizer` | Summary/navigation/type intent routing + strict `(1, 2)` TF-IDF retrieval (`threshold=0.04`) |
| Password Security | `bcrypt` (12 salt rounds) + strength validator | Rejects weak signups; stores salted hashes only |

## 3. Data Flow: Upload to Multilingual Spoken Explanation

1. **Upload & Validation:** `POST /documents/upload` verifies extension, size (`MAX_UPLOAD_SIZE_MB`, default `10`), binary magic bytes, and page count (`MAX_PAGES`), saves the source file under `STORAGE_PATH/{user_id}/{document_id}/`, records an `upload` audit event, and queues `process_document_background`.
2. **Page Extraction & OCR:** `pipeline.py` acquires `_pipeline_lock` (one job at a time for 512 MB RAM safety), renders pages at 200 DPI, resizes to `MAX_IMAGE_DIM`, and extracts native text or OCR words with bounding boxes.
3. **PII Redaction:** `PrivacyService` scans OCR text and permanently draws opaque black rectangles over detected PII words on the saved page PNG (`output_path`), recording `pii_items_found`.
4. **Stage A (Language-Neutral Visual Extraction):** `VisionService.extract_stage_a` extracts structured JSON (`items`, `key_terms`, `diagrams`, `graphs`, `tables`) once per page and caches it in `pages.stage_a_json`. If OpenAI credentials or images are unavailable, a grounded OCR fallback keeps the page readable (`ready`).
5. **Stage B (Localized Explanation & Cache Healing):** On reader load or language/detail switch (`GET /documents/{id}/pages/{n}/explanation?lang=...&level=...`), `VisionService.process_page_blocks` generates or reads `page_explanations` for `(page_id, language, detail_level)` in any of the 7 approved locales (`en-IN`, `hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `mr-IN`, `ml-IN`).
   - `_has_expected_script` validates **every block and text field** (`title`, `one_line_summary`, `from_notes_text`, `extra_help_text`) against the target Unicode script range.
   - Leftover English blocks trigger `_repair_untranslated_blocks` in 3-block batches with a per-block `json_object` fallback; unverified translations are never persisted to the `page_explanations` cache.
6. **Speech Playback:** `speech.ts` awaits browser `voiceschanged`, selects script-matching voices, and automatically falls back to `/api/v1/audio/tts` (`gpt-4o-mini-tts` with language-specific pronunciation instructions and dominant-script check) whenever browser synthesis lacks a native voice for the requested Indian language.

## 4. Follow-Up Question (Grounded Q&A) Architecture

1. **Reader Context:** `VoiceQuestionPanel` sends `{ question, page_number, block_index }` to `POST /documents/{id}/ask`.
2. **Missing Content Check:** If the document has no pages, no blocks/OCR text, and missing source files, `/ask` immediately returns:
   `{ answer: "This document has no processed content yet. Please re-process or re-upload it.", grounded: false, citations: [], reason: "no_processed_content" }`.
3. **Pre-TF-IDF Intent Resolver (`QAService._resolve_intent`):**
   - **Block / Page Navigation:** Resolves `"explain block N"`, `"this block"`, `"again"`, or `"read page N"` directly from stored `Block` / `Page` passages; returns explicit missing block/page count messages (`grounded: false`) when absent.
   - **Title & Summary Intents:** Matches dynamic chip block titles or summary phrases (`"summarize"`, `"core concept"`, `"overview"`, `"key points"`, `"this section"`) against active page passages (falling back to the whole document).
   - **Type-Scoped Intents:** Matches `"flowchart"`, `"chart"`/`"graph"`, `"formula"`, `"diagram"`, or `"table"` against blocks of the corresponding `block_type`.
4. **Strict Content Retrieval (`QAService.retrieve_relevant_passages`):** Ordinary questions run `TfidfVectorizer(stop_words="english", ngram_range=(1, 2), token_pattern=r"(?u)\b\w+\b")` with `top_k=3` and `threshold=0.04`. Off-topic questions return `"I cannot find that in your document."` with `grounded=false`, `citations=[]`.
5. **Grounded Synthesis & UI State:** Answers synthesize solely from retrieved passages or resolved blocks with citations `[{ page, block_index }]`. The frontend renders `"Verified Answer"` and `"Found on Page ..."` **only** when `grounded === true && citations.length > 0`; refusals use neutral styling without citation chips, and `aria-live` matches `"Listen to Answer"` text.
6. **Dynamic Chips (`qaHelpers.ts`):** Suggested Q&A chips are built from the active page's actual block titles and `block_type` values so non-existent visual types are never suggested.

## 5. Database Schema

| Table | Main Columns |
|---|---|
| `users` | `id`, `email`, `password_hash` (bcrypt), `role`, `created_at` |
| `documents` | `id`, `user_id`, `filename`, `file_path`, `status`, `error_message`, `page_count`, `created_at` |
| `pages` | `id`, `document_id`, `page_number`, `image_path`, `ocr_text`, `pii_items_found`, `stage_a_json`, `status`, `error_message` |
| `blocks` | `id`, `page_id`, `order_index`, `block_type`, `title`, `one_line_summary`, `explanation_text` |
| `page_explanations` | `id`, `page_id`, `language`, `detail_level`, `one_line_summary`, `page_topic`, `blocks_json`, `created_at` |
| `audit_logs` | `id`, `user_id`, `action`, `document_id`, `ip_address`, `created_at` |

- `audit_logs` never stores document text, OCR transcripts, student questions, or AI answers.

## 6. API Endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/` | Public | Service metadata & docs links |
| GET | `/health` | Public | Health check returning `status`, `db_type`, `database_backend`, `openai_configured`, and `commit` |
| POST | `/auth/signup` | Public | Strong-password validated registration with bcrypt hashing |
| POST | `/auth/login` | Public | Email/password login returning JWT access token |
| GET | `/me` | Authenticated | Current user profile |
| POST | `/documents/upload` | Student/Owner | Validated upload + background pipeline dispatch |
| GET | `/documents` | Student/Owner | List documents scoped strictly to `current_user.id` |
| GET | `/documents/{id}` | Student/Owner | Retrieve document metadata |
| GET | `/documents/{id}/status` | Student/Owner | Poll processing status and page states |
| POST | `/documents/{id}/process` | Student/Owner | Synchronously trigger/refresh page processing |
| GET | `/documents/{id}/pages/{n}/blocks` | Student/Owner | Ordered reading blocks for a page |
| GET | `/documents/{id}/pages/{n}/explanation` | Student/Owner | Localized Stage B explanation (`lang`, `level`) |
| GET | `/documents/{id}/pages/{n}/image` | Student/Owner | Serve redacted PNG image (graceful 404 message if expired) |
| POST | `/documents/{id}/pages/{n}/retry` | Student/Owner | Retry Vision processing for a failed page |
| POST | `/documents/{id}/ask` | Student/Owner | Grounded Q&A accepting `{ question, page_number?, block_index? }` |
| POST | `/api/v1/audio/tts` | Public/Reader | Neural OpenAI TTS (`gpt-4o-mini-tts` for Indic scripts) |
| GET | `/admin/audit-logs` | Admin only | Query zero-content security audit events |
| GET | `/admin/stats` | Admin only | Aggregate user, document, and action breakdown metrics |

## 7. Security & Cloud Database Connectivity

| Area | Control |
|---|---|
| Password Policy & Hashing | Backend schema validator + frontend live guidance (`>= 8` chars, upper, lower, digit, special char); stored via `bcrypt` (12 rounds) |
| Sessions & Access Control | Signed JWT tokens; production startup rejects insecure default `SECRET_KEY`; every document query filters by `user_id`; RBAC enforced on admin routes |
| Uploads & Privacy | Sanitized filenames, magic-byte MIME verification, `MAX_UPLOAD_SIZE_MB` guard, Presidio + regex black-box image redaction |
| Database Persistence | Normalizes `postgres://` and `postgresql+psycopg://` to `postgresql://`, strips accidental quotes/`psql ` prefixes, enforces `sslmode=require` on Neon/Supabase, resolves IPv4 `hostaddr` (`AF_INET`) so Render IPv4-only containers connect reliably to Neon, with `pool_pre_ping=True`, `pool_recycle=300`, `pool_size=5`, `max_overflow=10` |
| CORS & Observability | `CORS_ORIGINS` (comma-separated) + Vercel preview origin regex; startup logs print `database={sqlite|postgres}` and resolved `STORAGE_PATH` without secrets |

## 8. Repository Structure

```text
Netrasaathi/
|-- backend/
|   |-- alembic/             (Alembic env.py with IPv4 + URL normalization, migration versions)
|   |-- app/
|   |   |-- main.py          (FastAPI app, lifespan cleanup/startup logs, CORS, /health)
|   |   |-- config.py        (Pydantic Settings with STORAGE_PATH, MAX_UPLOAD_SIZE_MB, MODEL_NAME aliases)
|   |   |-- database.py      (SQLAlchemy engine, Neon/Supabase SSL & IPv4 hostaddr resolution, init_db)
|   |   |-- models/          (User, Document, Page, Block, PageExplanation, AuditLog)
|   |   |-- schemas/         (User, Document, AskQuestionRequest/Response, CitationItem)
|   |   |-- routers/         (auth, documents, admin, audio)
|   |   |-- services/        (languages, reader, storage, privacy, vision, qa, pipeline)
|   |   `-- security/        (passwords + strength validator, tokens, dependencies)
|   |-- tests/               (82 unit tests across auth, config, database, documents, privacy, qa, vision, admin, hardening)
|   |-- Dockerfile
|   `-- requirements.txt
|-- frontend/
|   |-- public/icon.svg
|   `-- src/
|       |-- app/             (layout, icon.svg, favicon.ico, page, login, signup, dashboard, upload, reader/[documentId], admin/audit-logs)
|       |-- components/      (accessibility, player, reader, ui [Logo, Navbar, DemoBanner], voice [VoiceAvatar3D, VoiceQuestionPanel, DirectConceptExplainerModal])
|       |-- lib/             (api, auth, languages, multilingual, password, qaHelpers, speech, types, utils, mock-data)
|       `-- tests/           (35 unit tests across client utilities, i18n, password strength, Q&A badges & chips, demo Q&A)
|-- Dockerfile
|-- alembic.ini
|-- .env.example
|-- Netrasaathi_PRD.md
|-- Netrasaathi_Architecture.md
`-- README.md
```
