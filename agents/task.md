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
- [x] **Level 5 Lab 1 — Sandbox Test Gate:** `sandbox_runner.py` + self-repair terbatas (`max_sandbox_repairs=2`), `test_sandbox_runner.py`.
- [x] **Level 5 Lab 2 — Risk Policy Gate:** `policy_gate.py` deterministik (`auto_approve` / `human_review` / `blocked`) terpasang setelah QA Gatekeeper, `test_policy_gate.py`.
- [x] **Level 5 Lab 2.5 — Auth Hardening & Owner Login (Opsi A + B):** `API_AUTH_TOKEN` & `CRON_SECRET`, verifikasi Supabase JWT + allowlist `OWNER_EMAILS` + fail-closed di Vercel (`auth.py`, `api_v1/auth.py`), proteksi seluruh rute baca/tulis `/api/v1`, audit trail `owner_audit`, serta UI `LoginGate.tsx` dwibahasa (`id`/`en`) tanpa membundel secret ke frontend (`test_auth_owner.py`).
- [x] **Level 5 Lab 3 — Safety & Kill Switch:** `safety_guard.py` (`AUTONOMOUS_KILL_SWITCH` env + runtime `/api/v1/safety/kill-switch`, circuit breaker biaya harian/token per task, deteksi loop fingerprint & siklus CI), eksekusi Draft PR otonom untuk patch `auto_approve` saat `AUTONOMOUS_MODE=true`, pill Kill Switch 1-klik di `Header.tsx`, dan `test_safety_kill_switch.py`.
- [x] **Verifikasi Deployment Vercel & Optimasi Bundle:** Uji endpoint serverless `api/index.py` (`test_vercel_entrypoint.py`), fallback `/tmp/local_db.json` untuk read-only FS Vercel, serta lazy-loading & code-splitting Vite (`vite.config.ts` & `App.tsx`) sehingga seluruh chunk di bawah 500 kB.

## Roadmap Level 5: Autonomous Org (14 Hari)
- [x] **Minggu 1 Hari 1–2 — Status Lifecycle & Flag Auto-Merge:** Tambah status `merged_deploying`, `healed_verified`, `auto_rolled_back` (`TaskStatus`, `supabase_schema.sql`, `kpi_service.py`, UI badges & i18n) serta flag `autonomous_auto_merge` (`config.py`, `/api/v1/safety/status`).
- [x] **Minggu 1 Hari 3–4 — Early Policy Routing & Autonomous Decision (`plan_ready`):** Implementasi `evaluate_plan_risk` & `AutonomousDecisionService`.
- [x] **Minggu 1 Hari 5–7 — Auto-Merge Engine:** Tambah `merge_pull_request()` / `revert_commit()` & handler `check_run` sukses + unit test.
- [x] **Minggu 2 Hari 8–10 — Post-Deploy Watchdog & Auto-Rollback:** Bangun `PostDeployWatchdog` (`post_deploy_watchdog.py`), pantau Sentry selama `AUTONOMOUS_WATCHDOG_WINDOW_MINUTES` (default 20 menit), *auto-revert* ke `auto_rolled_back` + alert Owner, atau promosikan ke `healed_verified` jika aman (`test_post_deploy_watchdog.py`).
- [x] **Minggu 2 Hari 11–12 — Continuous Episodic Memory & KPI:** Otomasi pencatatan `EpisodicMemory` (`ci_failure`, `auto_rollback`, `prod_verified`) melalui `episodic_memory_recorder.py` & metrik otonom di `kpi_service.py` (`auto_merged_count`, `healed_verified_count`, `auto_rolled_back_count`, `autonomous_success_rate_pct`).
- [x] **Minggu 2 Hari 13–14 — UI & Verifikasi Akhir:** Update badge status, indikator `Auto-Merge ON` di `Header.tsx`, telemetri L5 & pewarnaan sumber memori di `KPIModal.tsx`, banner post-deploy di `RCAPanel.tsx`, sinkronisasi `id.ts`/`en.ts`, serta verifikasi full test (`unittest` & `npm run build`).

## Real-World Usability Upgrade (Mode 1 & Mode 2)
- [x] **Mode 1 — Critical Thinking Partner (`analysis_only`):** Tambah `ExecutionMode` (`analysis_only` / `plan_then_patch` / `autonomous`), `AnalysisType` (`feature_analysis` / `gap_analysis` / `codebase_onboarding` / `bug_rca`), status `analysis_completed`, 5 pilar output (`critical_questions`, `business_process_flow`, `blast_radius`, `gap_analysis`, `decision_matrix` deterministik), hard guard anti-patch/auto-PR, endpoint `GET /api/v1/tasks/{id}/plan/export` (Markdown/ADR), serta UI `TaskModal` + `CriticalAnalysisPanels` + `PlanViewer` dwibahasa (`test_critical_analysis_mode.py`).
- [x] **Mode 2 — Hands-Off Maintainer (Stop at PR):** Pengaturan `autonomy_level` per-project (`analysis_only` | `pr_only` default | `auto_merge`) di `ProjectRecord`, `PATCH /api/v1/projects/{id}`, enforcement hard cap anti-auto-merge di `webhooks/github.py` & anti-patch di `autonomous_decision.py`/`patch_generator.py`, selector di `Sidebar.tsx`, serta `test_project_autonomy_policy.py`.
- [x] **2-Way Discord Interactions (`webhooks/discord.py`):** Endpoint `POST /api/v1/webhooks/discord` dengan verifikasi Ed25519, dukungan PING, slash command (`/chat`, `/meeting`, `/approve`, `/revisi`, `/tanya`, `/scan`), button interaction (`approve`/`reject`), followup webhook async, serta `test_discord_interactions.py`.

## Backlog Bug & Perbaikan Aktif
- [x] **Bug Persistensi Add Project & Scan Repo (`supabase_client.py`):** Menambahkan `DatabasePersistenceError` agar kegagalan `create_project` / `update_project` pada koneksi Supabase aktif tidak diam-diam fallback ke `_mem_projects` (`/tmp/local_db.json`), menambahkan retry tanpa `autonomy_level` di `update_project`, surfacing `HTTP 503` di `projects.py`, tabel `projects` + `agent_states` di `backend/supabase_schema.sql`, serta unit test `test_project_persistence.py`.
- [x] **Akurasi Scanner & Anti-Fake-Patch (`adapter.py`, `patch_generator.py`, `patch_context.py`, `plan_generator.py`):**
  - Menghapus generator patch palsu (`generate_contextual_patch` / `[Fallback Mode — AI Patch Gagal]`) agar kegagalan AI melaporkan error nyata (`ExplorationExecutionError`) dan mengembalikan status task agar dapat dicoba ulang tanpa menyimpan patch kosmetik.
  - Memisahkan `read_full_file()` (tanpa pemotongan 200 baris) untuk scanner, pemeriksa AST, prefetch prompt, dan ekspor patch, sementara `read_file()` tetap menjaga batas 200 baris untuk tool penjelajahan AI.
- [x] **Fallback `search_code` Git Tree, Revalidasi Task Stale, & Kunci PR QA (`adapter.py`, `task_revalidator.py`, `tasks.py`, `ActionControls.tsx`):**
  - Menambahkan fallback pencarian berbasis Git tree + konten file penuh di `GitHubAdapter.search_code()` ketika GitHub Code Search API mengembalikan hasil kosong atau error.
  - Menambahkan validasi ulang $0-token (`task_revalidator.py`) sebelum `PlanGeneratorUseCase` dan `PatchGeneratorUseCase` memanggil LLM agar task scanner / `[HEALTH]` yang sudah tidak valid otomatis ditutup ke `rejected`.
  - Mengunci pembuatan Draft PR di backend (`POST /api/v1/tasks/{id}/approve`) dan UI (`ActionControls.tsx`) bila status `needs_review`, QA `changes_requested` / gagal, atau patch berupa placeholder fallback (`test_pipeline_reliability_guards.py`).
