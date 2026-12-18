# Agent Skills

Kemampuan teknis dan spesialisasi yang dibutuhkan saat mengerjakan task di repositori ini.

## 1. Backend & AI Orchestration (`backend/app/`)
- **FastAPI & Clean Architecture:** Memisahkan `domain/`, `use_cases/`, `infrastructure/`, dan `presentation/api_v1/`.
- **AI Engine & Verification (`infrastructure/ai/`):** Mengelola `gemini_engine.py`, `openrouter_engine.py` (OpenAI-compatible fallback & reasoning recovery), `engine_common.py`, pre-fetching file, chunk reading, token usage logging, `ast_verifier.py`, `sandbox_runner.py`, `qa_reviewer.py`, `policy_gate.py`, dan `safety_guard.py`.
- **Async Queue & Watchdog:** `TaskQueue` (`infrastructure/queue/task_queue.py`) untuk eksekusi terprioritas non-blocking serta `PostDeployWatchdog` (`use_cases/post_deploy_watchdog.py`) untuk pemantauan pasca-merge.

## 2. Security & Reliability (`infrastructure/security/`)
- **Data Sanitization:** Regex & masking PII/secret via `DataSanitizer`.
- **Auth & Webhook Verification:** Machine API Key (`X-API-Key` / `Bearer`), Supabase Owner JWT (`OWNER_EMAILS`), Cron Secret, HMAC-SHA256 (Sentry & GitHub), dan Ed25519 signature verification (Discord Interactions).

## 3. Frontend Dashboard (`frontend/src/`)
- **React 18 + TypeScript + Vite + Tailwind CSS:** Komponen modular (`PlanViewer`, `CriticalAnalysisPanels`, `TeamDiscussion`, `MorningDigestModal`, `KPIModal`, `SentryModal`, `TaskModal`, `DiffViewer`, `RCAPanel`, `ActionControls`, `Header`, `Sidebar`, `LoginGate`, `Office2DFullPage`).
- **i18n:** Selalu update `locales/id.ts` dan `locales/en.ts` secara bersamaan untuk string UI baru.

## 4. Testing & Verification
- **Backend:** `unittest` dengan mock AI/GitHub/DB di `backend/tests/test_*.py`.
- **Frontend:** `tsc -b && vite build` (menggunakan Node v22 untuk Rolldown/Vite 8) untuk memastikan zero TypeScript & bundling error.
