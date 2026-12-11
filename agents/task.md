# Tasks & Roadmap Tracking

Status implementasi berdasarkan `docs/PRD_Virtual_Dev_Team.md`.

## Status Fase
- [x] **Fase 0 — Fondasi & Keamanan:** Auth API key, HMAC webhook, `DataSanitizer`, `project_context.md`, PRD.
- [x] **Fase 1 — Hemat & Stabil:** Logging token/biaya, batas 3 putaran tool calling, pre-fetching file, async `TaskQueue`.
- [x] **Fase 2 — Alur Rencana Terlebih Dahulu:** `plan_generator.py` (3 opsi A/B/C), `/decide` & `/plan` endpoints, GitHub webhook trigger.
- [x] **Fase 3 — Multi-Role Team & Laporan Pagi (Core):** `deliberation.py` (PM, Dev, QA, meeting max 3 putaran), `morning_digest.py`, `/digest/morning`.
- [x] **Fase 4 — Antarmuka Visual & Interaktif (Core):** `PlanViewer`, `TeamDiscussion`, `MorningDigestModal`, `LiveActivityFeed`, `DiffViewer`, `RCAPanel`, dan `vercel.json` + `api/index.py`.

## Backlog Upgrade ke Agent Level 4 & Fase 5
- [x] **Level 4 Step 1 — Plan-to-Patch Handoff & AST Verification:** Injeksi spesifikasi Opsi A/B/C dari `/decide` ke `patch_generator.py`, validasi sintaks/AST nyata (`ast_verifier.py`), dan skor keyakinan dinamis di `RCAPanel`.
- [x] **Level 4 Step 2 — QA Reviewer Gatekeeper:** Audit otomatis diff patch terhadap `StandardPlan` & ko-generasi unit test oleh peran QA sebelum `patch_ready`.
- [x] **Level 4 Step 3 — Notifikasi Push Eksternal & Cron:** Integrasi Discord Webhook (`notifier.py`, `plan_ready`, `patch_ready`, `/api/v1/digest/morning/dispatch` & `/api/v1/digest/morning/cron`) + scheduler Vercel Cron (`vercel.json`) & GitHub Actions (`morning-digest.yml`).
- [x] **Level 4 Step 4 — GitHub CI Self-Healing & KPI Fase 5:**
  - Webhook `check_run` / `pull_request_review` untuk perbaikan otomatis PR gagal CI (`webhooks/github.py`, `patch_generator.py`).
  - Pantau Acceptance Rate (>= 80%), Turnaround Time (<= 10 menit), dan biaya token bulanan (`kpi_service.py`, `api_v1/kpi.py`, `KPIModal.tsx`) + Episodic Memory dari revisi owner & PR review (`episodic_memory.py`).
- [x] **Verifikasi Deployment Vercel & Optimasi Bundle:** Uji endpoint serverless `api/index.py` (`test_vercel_entrypoint.py`), fallback `/tmp/local_db.json` untuk read-only FS Vercel, serta lazy-loading & code-splitting Vite (`vite.config.ts` & `App.tsx`) sehingga seluruh chunk di bawah 500 kB.
