# Agent Skills

Kemampuan teknis dan spesialisasi yang dibutuhkan saat mengerjakan task di repositori ini.

## 1. Backend & AI Orchestration (`backend/app/`)
- **FastAPI & Clean Architecture:** Memisahkan `domain/`, `use_cases/`, `infrastructure/`, dan `presentation/api_v1/`.
- **AI Engine (`infrastructure/ai/`):** Mengelola `gemini_engine.py`, pre-fetching file, chunk reading, token usage logging, dan patch self-repair.
- **Async Queue (`infrastructure/queue/task_queue.py`):** Menjaga eksekusi task terprioritas (Priority 1–3) non-blocking dan tahan rate limit.

## 2. Security & Reliability (`infrastructure/security/`)
- **Data Sanitization:** Regex & masking PII/secret via `DataSanitizer`.
- **Auth & Webhook Verification:** API Key guard dan validasi HMAC-SHA256.

## 3. Frontend Dashboard (`frontend/src/`)
- **React 18 + TypeScript + Vite + Tailwind CSS:** Komponen modular (`PlanViewer`, `TeamDiscussion`, `MorningDigestModal`, `DiffViewer`, `RCAPanel`, `ActionControls`).
- **i18n:** Selalu update `locales/id.ts` dan `locales/en.ts` secara bersamaan untuk string UI baru.

## 4. Testing & Verification
- **Backend:** `unittest` dengan mock AI/GitHub/DB di `backend/tests/test_*.py`.
- **Frontend:** `tsc -b && vite build` untuk memastikan zero TypeScript & bundling error.
