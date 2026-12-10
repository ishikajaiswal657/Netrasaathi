# Netrasaathi: Product Requirements Document

## 1. Summary
- Netrasaathi is an accessible, voice-first web platform engineered to explain study materials to visually, hearing, and physically impaired students.
- A student uploads a PDF or study page image (`JPG`/`PNG`), personal data is detected and redacted before external AI calls, and the app explains text, diagrams, flowcharts, graphs, tables, and formulas in simple, voice-friendly language with synchronized captions.
- Explanations and spoken audio support **7 approved languages**: `en-IN` (English India), `hi-IN` (Hindi), `bn-IN` (Bengali), `ta-IN` (Tamil), `te-IN` (Telugu), `mr-IN` (Marathi), and `ml-IN` (Malayalam), across 3 detail levels (`short`, `standard`, `detailed`).
- Students can navigate hands-free with keyboard shortcuts or voice commands and ask follow-up questions strictly grounded in their uploaded document.

## 2. Problem
- Traditional screen readers read plain linear text but cannot interpret diagrams, flowcharts, graphs, tables, formulas, or scanned courseware.
- Visually impaired students often wait on a sighted peer or tutor to describe visual study material, limiting independent learning.
- Unreliable document Q&A tools either refuse navigation/summary queries completely or fabricate unverified answers from outside knowledge.

## 3. Goals
- Let students upload notes and receive structured, reading-order audio and caption explanations covering both text and visual elements.
- Deliver explanations in the student's chosen supported Indian language (`en-IN`, `hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `mr-IN`, `ml-IN`) at `short`, `standard`, or `detailed` depth.
- Clearly separate material drawn directly from the student's notes (`from_notes_text`) from optional intuitive analogies (`extra_help_text` with localized spoken disclaimers).
- Answer follow-up questions (including summary, visual-type, and block/page navigation queries) strictly from the student's document with accurate UI verification badges and page/block citations.
- Protect sensitive student PII before external AI Vision calls and persist accounts and extracted study data across cloud container restarts.

## 4. Non-goals (Future Scope)
- Personalized long-term learner profiles and spaced-repetition telemetry
- Automated quiz generation and grading workflows
- Cross-document knowledge graphs
- Learning management system (LMS) / LTI integration
- Full client-side offline Vision inference

## 5. Users
- **Primary (`student`):** A visually impaired, hearing-impaired, or print-disabled student studying on desktop or mobile via keyboard navigation, screen reader, live captions, and voice input/output.
- **Secondary (`admin`):** A platform administrator reviewing zero-content audit logs and aggregate platform operational metrics (`/admin/audit-logs`, `/admin/stats`).

## 6. User Stories
- As a student, I can sign up with a strong password and log in securely so my files remain isolated to my account.
- As a student, I can upload PDFs or page images and track asynchronous processing (`reading` -> `cleaning` -> `explaining` -> `ready`).
- As a student, I can switch among the 7 supported languages and 3 detail levels (`short`, `standard`, `detailed`) and hear native-script explanations read clearly via browser Web Speech or backend neural TTS (`gpt-4o-mini-tts`).
- As a student, I can understand diagrams, flowcharts, graphs, tables, and formulas step by step without visual assistance.
- As a student, I can pause, repeat, jump cards, adjust speed (`0.75x`–`1.5x`), toggle captions, and use hands-free multilingual voice commands or keyboard shortcuts.
- As a student, I can ask questions (`"Summarize the core concept"`, `"Explain block 2 again"`, `"Explain the flowchart"`, or specific topic queries), see contextual suggested chips derived from the current page, and know whether an answer is verified or not found in my document.
- As a student, I can trust that Aadhaar, PAN, phone numbers, and emails are redacted before AI Vision calls.
- As an admin, I can audit upload, process, view, and ask actions without accessing any student document text or spoken questions.

## 7. Functional Requirements

| ID | Requirement |
|----|-------------|
| FR1 | Accept PDF, JPG, and PNG uploads with extension, size (`MAX_UPLOAD_SIZE_MB`, default 10 MB), page-count (`MAX_PAGES`), and binary magic-byte checks |
| FR2 | Split PDFs into 200 DPI pages, prefer native PDF text, and run multi-language Tesseract OCR (`eng+hin+ben+tam+tel+mar+mal` with fallback to installed packs/`eng`) for scans |
| FR3 | Detect personal data (names, emails, phone numbers, Aadhaar, PAN) in extracted text via Presidio and custom Indian regex recognizers |
| FR4 | Permanently black out detected PII words on page images via Pillow before any external AI Vision request |
| FR5 | Execute Two-Stage AI pipeline: Stage A extracts language-neutral structured items, key terms, diagrams, graphs, and tables once per page; Stage B generates pedagogical reading blocks in target language and detail level with per-block native-script validation and translation repair |
| FR6 | Teach concepts clearly (`title`, `one_line_summary`, `from_notes_text`, optional `extra_help_text` prefixed by localized disclaimer label) and fall back cleanly to raw extracted OCR blocks if Vision AI is unavailable |
| FR7 | Explain diagrams and flowcharts in reading order step by step across components and connectors |
| FR8 | Explain graphs with chart type, axis descriptions, main trend, and key highs/lows; explain tables and formulas in spoken plain language |
| FR9 | Read explanations aloud with chunked low-latency playback, play/pause/resume/stop/next/previous/repeat/speed controls, browser `voiceschanged` awaiting, automatic fallback to neural OpenAI TTS (`gpt-4o-mini-tts` for regional Indian scripts) when browser voices are missing, and live synchronized captions |
| FR10 | Answer follow-up questions using pre-TF-IDF intent resolution (`summary`, `block/page navigation`, `block_type` queries) plus TF-IDF (`ngram_range=(1, 2)`, `top_k=3`, `0.04` cosine threshold), passing current `page_number` and `block_index`, returning `{ answer, grounded, citations, reason }` with dynamic page-derived sample chips |
| FR11 | Visually distinguish verified answers (`"Verified Answer"` badge + `"Found on Page N"` chip only when `grounded && citations.length > 0`) from neutral refusals, missing block/page notices, and unprocessed-document messages, matching `aria-live` announcements and `"Listen to Answer"` speech |
| FR12 | Support full keyboard navigation (`Space`, `N`, `P`, `R`, `M`, `C`, `V`, `H`), hands-free voice commands, screen-reader ARIA labels, and browser STT notices on unsupported browsers (e.g., Firefox) |
| FR13 | Enforce strong passwords on signup (`>= 8` chars, uppercase, lowercase, digit, special character) with live accessible guidance and `bcrypt` password hashing |
| FR14 | Enforce JWT bearer authentication, RBAC (`student`, `admin`), and strict per-user `user_id` document ownership isolation |
| FR15 | Cache Stage A JSON on `pages` and Stage B explanations per `(page_id, language, detail_level)` in `page_explanations`, self-healing stale English-leaked regional entries |
| FR16 | Record zero-content audit log entries (`user_id`, `action`, `document_id`, `ip_address`, `created_at`) for `upload`, `process`, `view`, and `ask` without storing raw text, questions, or answers |
| FR17 | Persist user accounts and document metadata in managed PostgreSQL (Neon/Supabase/Render) and recover gracefully if ephemeral upload files expire after container restarts |

## 8. Non-Functional Requirements
- **Accessibility:** Full keyboard operability, accessible vector brand identity, high-contrast semantic states where color is never the sole indicator, reduced-motion support, and synchronized live announcements.
- **Privacy & Security:** Zero raw text/question logging; PII redaction prior to Vision calls; salted `bcrypt` password hashes (`rounds=12`); strict password strength validation; JWT secret enforcement in production; configurable `CORS_ORIGINS` allowing production and Vercel preview deployments.
- **Persistence & Cloud Reliability:** Supports both SQLite locally and PostgreSQL (`postgres://` and `postgresql+psycopg://` normalization, Neon/Supabase `sslmode=require`, IPv4 `hostaddr` preference, `connect_timeout=10`, connection pooling, and Alembic migrations) on 512 MB RAM containers using serialized background processing and `gc.collect()`.
- **Offline Demo Mode:** Isolated demo documents (`doc-101` etc.) mirror production explanation and `{ answer, grounded, citations, reason }` Q&A contracts cleanly without affecting real user documents.

## 9. Verification & Current Test Coverage
- **Backend Automated Suite:** `82 passed` across authentication/password policy, database persistence/IPv4/Alembic, document upload/isolation/fallback, Vision Stage A/Stage B script repair & neural TTS, PII redaction, intent + TF-IDF Q&A, admin RBAC, and Render hardening.
- **Frontend Automated Suite:** `35 passed` (`11` suites) covering utilities, strict 7-language normalization, chunked speech & script detection, voice commands, password strength rules, grounded Q&A badge/chip guards, dynamic sample chips, demo Q&A, and production UI guards.
- **Production Frontend Build:** Next.js `16.4.6` (`next build --webpack`) compiles cleanly across all `10` App Router routes.

## 10. Risks and Operational Limits
- Managed PostgreSQL (`DATABASE_URL`) is required on Render so user accounts and extracted text survive restarts; without a Render Persistent Disk mounted at `STORAGE_PATH`, raw page images reset after container restarts while saved text/blocks remain readable.
- Browser Web Speech recognition (`SpeechRecognition`) is unavailable in browsers such as Firefox; UI displays clear guidance and preserves full text/keyboard workflows.
- AI Vision accuracy on heavily degraded or handwritten scans depends on scan legibility; OCR fallback and prompt uncertainty rules mitigate fabrication.
- AI Vision and regional neural TTS API calls incur OpenAI usage cost; Stage A/Stage B database caching and in-memory TTS phrase caching minimize duplicate API calls.
