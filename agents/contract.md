# System & Agent Contracts

Kontrak antarmuka yang tidak boleh dilanggar tanpa sinkronisasi backend, frontend, dan test.

## 1. Task State Machine
Status valid `Task`:
`proposed` -> `pending` -> `exploring` -> `plan_ready` -> (`analysis_completed` | `approved` | `revised` | `rejected`) -> (`patch_ready` | `needs_review`) -> `pr_created` -> (`merged_deploying` -> (`healed_verified` | `auto_rolled_back`)) / `completed` (atau `failed`).
- **Execution Mode (`execution_mode`):** `analysis_only` | `plan_then_patch` (default) | `autonomous`. Task ber-mode `analysis_only` diblokir keras oleh `AutonomousDecisionService` & `PatchGeneratorUseCase` agar tidak pernah memicu patch/PR, dan ditutup bersih ke `analysis_completed` via `decision="complete_analysis"`.
- **Analysis Focus (`analysis_type`):** `bug_rca` | `feature_analysis` | `gap_analysis` | `codebase_onboarding`, didukung field opsional `business_context`.
- Aturan transisi: `patch_generator.py` memproses task pada status `pending`, `plan_ready`, atau `approved`, dan menyuntikkan spesifikasi Opsi (`A`/`B`/`C`) yang disetujui dari `StandardPlan`.
- `POST /api/v1/tasks/{id}/decide` mendukung `auto_generate_patch=true` agar persetujuan rencana langsung memicu sintesis patch terverifikasi (`patch_ready`).
- `plan_ready` wajib tercapai sebelum eksekusi patch/PR pada alur Plan-First.
- **Early Policy Routing (`evaluate_plan_risk` + `AutonomousDecisionService`):** saat task mencapai `plan_ready`, jika `AUTONOMOUS_MODE=true`, seluruh guardrail (`evaluate_plan_safety`) lolos, dan `evaluate_plan_risk(plan)` berstatus `auto_approve` (`<= 3` file non-sensitif, tanpa `questions_for_owner`, effort non-high), sistem otomatis memilih opsi rekomendasi (`plan.selected_option`), mengubah status ke `approved`, dan memicu `PatchGeneratorUseCase` tanpa menunggu `/decide`.

## 2. Standard Plan Output (Plan-First)
Setiap rencana solusi yang dihasilkan `plan_generator.py` wajib memuat:
1. Ringkasan Masalah & Root Cause
2. Dampak (Fungsi, Data, Performa, Keamanan)
3. **3 Opsi Solusi (Opsi A, Opsi B, Opsi C)** dengan trade-off jelas
4. Rekomendasi Role (PM, Dev, QA)
5. Rencana Verifikasi / Testing
6. **Mode 1 Critical Thinking Partner (opsional, otomatis aktif pada `analysis_only` / `feature_analysis` / `gap_analysis` / `codebase_onboarding`):** `critical_questions`, `business_process_flow`, `blast_radius`, `gap_analysis`, dan `decision_matrix` (skor berbobot dihitung deterministik via `compute_decision_matrix` di Python).
7. **Transparansi Fallback & Telemetri Token (`StandardPlan`):** menyimpan `is_fallback`, `fallback_reason`, `prompt_tokens`, `completion_tokens`, `total_tokens`, dan `model_used`; setiap generate plan non-zero juga mencatat log `token_usage_metrics` (Gemini `usage_metadata` maupun OpenAI-compatible `usage`) agar otomatis teragregasi di `GET /api/v1/kpi/summary`.

## 3. API & Webhook Contracts
- **Prefix:** `/api/v1`
- **Tasks:**
  - `GET /api/v1/tasks`, `POST /api/v1/tasks`
  - `GET /api/v1/tasks/{id}/plan`, `GET /api/v1/tasks/{id}/plan/export` (Markdown / ADR)
  - `POST /api/v1/tasks/{id}/decide` (opsi `A`/`B`/`C`, feedback revisi, atau `complete_analysis` untuk mode `analysis_only`)
  - `POST /api/v1/tasks/{id}/chat` (chat per role)
  - `POST /api/v1/tasks/{id}/meeting` (deliberasi multi-role, maks 3 putaran)
- **Projects & Repo Scanner:**
  - `GET /api/v1/projects`, `POST /api/v1/projects`
  - `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}` (termasuk `autonomy_level`: `analysis_only` | `pr_only` | `auto_merge`)
  - `GET /api/v1/projects/{project_id}/agent-states`, `POST /api/v1/projects/{project_id}/scan`
- **Digest:** `GET /api/v1/digest/morning`, `POST /api/v1/digest/morning/dispatch`, `GET /api/v1/digest/morning/cron`
- **KPI & Episodic Memory:**
  - `GET /api/v1/kpi/summary` (Acceptance Rate, Turnaround Time, Token Cost, CI Self-Heal count, `auto_merged_count`, `healed_verified_count`, `auto_rolled_back_count`, `autonomous_success_rate_pct`, Episodic Memories)
  - `POST /api/v1/kpi/memories`, `DELETE /api/v1/kpi/memories/{memory_id}` (sumber otomatis: `owner_revision`, `pr_review`, `ci_failure`, `auto_rollback`, `prod_verified`, `manual`)
- **Webhooks:**
  - `POST /api/v1/webhooks/sentry` (verifikasi HMAC + cek `PostDeployWatchdog` untuk task `merged_deploying` dalam jendela `AUTONOMOUS_WATCHDOG_WINDOW_MINUTES` -> *auto-revert* ke `auto_rolled_back` & alert Owner jika cocok, atau deduplikasi & enqueue task baru)
  - `POST /api/v1/webhooks/github` (trigger dari GitHub `issues:opened`, `check_run:completed` gagal -> self-healing, `check_run:completed` sukses -> auto-merge ke `merged_deploying` jika `autonomous_mode` + `autonomous_auto_merge` + `ai-auto/*` + `auto_approve` + safety guard lolos, dan `pull_request_review:changes_requested`)
  - `POST /api/v1/webhooks/discord` (2-way Discord Interactions dengan verifikasi Ed25519 `X-Signature-Ed25519` & `X-Signature-Timestamp` menggunakan `DISCORD_PUBLIC_KEY`: Type 1 PING, Type 2 slash command `/chat`, `/meeting`, `/approve`, `/revisi`, `/tanya`, `/scan`, serta Type 3 button `approve:<task_id>:<option>` & `reject:<task_id>`)
- **Post-Deploy Watchdog (`post_deploy_watchdog.py`):** sweep background tiap 60 detik mempromosikan task `merged_deploying` yang lolos jendela pemantauan tanpa regresi Sentry ke `healed_verified`.

## 4. Patch Contract
- Patch menggunakan search/replace block yang diverifikasi lokal + validasi sintaks/AST (`ast_verifier.py`) sebelum disimpan.
- Jika `search_block` tidak cocok persis atau menghasilkan error sintaks/AST, engine menjalankan self-repair (maks `max_repairs=2`).
- Jika `sandbox_workspace_dir` atau `sandbox_runner` aktif, `sandbox_runner.py` mengeksekusi unit test di direktori temp terisolasi dan memicu loop self-repair (maks `max_sandbox_repairs=2`) sebelum QA Reviewer Gatekeeper; kegagalan setelah batas repair menurunkan `confidence_score` (<= 35.0).
- **Risk Policy Gate (`policy_gate.py`, `risk-policy/v1`):** dijalankan setelah QA Gatekeeper; hasil disimpan di `verification_breakdown.policy_decision` = `{decision, risk_level, auto_approve_eligible, reasons, rules_triggered, metrics, policy_version}`.
  - `blocked` (critical): QA `security_passed=false` atau patch gagal di-apply di sandbox.
  - `human_review` (high): menyentuh path sensitif (auth/rbac, `.env`/secrets, `config|settings.*`, migrations/supabase/`.sql`, manifest dependency, `.github/`/Docker/`vercel.json`, payment), test sandbox gagal, atau QA `changes_requested`.
  - `human_review` (medium): tanpa bukti sandbox/QA, > 3 file, > 80 baris berubah, atau `confidence_score < 85`.
  - `auto_approve` (low): hanya jika semua gate di atas lolos **dengan bukti**.
- **Autonomous Safety Guard & Kill Switch (`safety_guard.py`, `/api/v1/safety`):** dijalankan setelah Risk Policy Gate (`verification_breakdown.safety_verdict` & log `autonomous_safety_gate`) serta sebelum webhook CI self-healing (`webhooks/github.py`).
  - **Kill Switch:** `AUTONOMOUS_KILL_SWITCH=true` (env) atau toggle runtime `POST /api/v1/safety/kill-switch` langsung menghentikan pembuatan PR otonom & retry CI self-healing (`halted_by="kill_switch"`).
  - **Circuit Breaker Biaya & Token:** menolak otonomi jika biaya harian UTC >= `AUTONOMOUS_DAILY_BUDGET_USD` (default `$1.00`) atau token per task >= `AUTONOMOUS_TASK_MAX_TOKENS` (default `120000`).
  - **Loop Detector:** menolak otonomi jika `patch_fingerprint` identik sudah pernah dicoba atau siklus self-healing >= `AUTONOMOUS_MAX_LOOP_CYCLES` (default `3`).
  - **Eksekusi Draft PR Otonom:** jika `AUTONOMOUS_MODE=true`, `policy_decision="auto_approve"`, dan seluruh safety guard lolos (`allowed=true`), `PatchGeneratorUseCase` otomatis membuat branch `ai-auto/<task_id[:8]>`, membuka **Draft PR**, memperbarui status ke `pr_created`, dan mencatat `autonomous_pr_created`.
- Skor keyakinan deterministik (`confidence_score` & `verification_breakdown`) disimpan ke `TaskRecord` dan ditampilkan dinamis di `RCAPanel`.
- Sebelum transisi ke `patch_ready`, `qa_reviewer.py` menjalankan QA Reviewer Gatekeeper (kesesuaian cakupan `StandardPlan`, pemindaian secret/keamanan, kebersihan diff, rescan isu statis, dan ko-generasi saran unit test) lalu menyertakan `qa_review` ke `verification_breakdown` serta audit log `qa_reviewer_gatekeeper`. Jika gerbang gagal setelah maks 2x repair, status task menjadi `needs_review` (bukan `patch_ready`).
- **PR Creation Lock (`POST /api/v1/tasks/{id}/approve`):** endpoint pembuatan Draft PR menolak (`HTTP 400`) jika status task bukan `patch_ready` (mis. `needs_review`), jika `qa_review.verdict == "changes_requested"` / `passed == false`, atau jika patch merupakan placeholder/fallback.
- **Pre-Run Static Issue Revalidation (`task_revalidator.py`):** sebelum memanggil LLM pada `plan_generator.py` maupun `patch_generator.py`, task yang berasal dari scanner / Code Health dicek ulang ($0 token) pada isi file utuh (`read_full_file()`); bila isu sudah tidak ada (stale / false-positive), task otomatis ditutup ke `rejected` dengan ringkasan penjelasan.

## 5. Auth Contract
- Seluruh endpoint `/api/v1/tasks`, `/api/v1/projects`, `/api/v1/kpi`, `/api/v1/safety`, dan `/api/v1/digest/morning` diproteksi `verify_api_key` (sedangkan `/api/v1/digest/morning/cron` & `/dispatch` memakai `verify_cron_or_api_key`). Endpoint publik hanya `/health`, `/api/v1/health`, `/api/v1/auth/config`, serta webhook eksternal terverifikasi kriptografis (`/api/v1/webhooks/sentry`, `/api/v1/webhooks/github`, `/api/v1/webhooks/discord`).
- Dua kredensial diterima:
  1. **Machine API Key:** `X-API-Key: <API_AUTH_TOKEN>` atau `Authorization: Bearer <API_AUTH_TOKEN>`.
  2. **Supabase Owner JWT:** `Authorization: Bearer <supabase_access_token>` (diverifikasi server-side ke `/auth/v1/user` dan wajib cocok dengan daftar `OWNER_EMAILS` — tidak memakai `user_metadata`). Khusus endpoint SSE `*/stream`, parameter `?access_token=<token>` diizinkan karena `EventSource` browser tidak bisa mengirim header.
- Introspection: `GET /api/v1/auth/config` -> `{login_required, supabase_login_enabled, api_key_enabled}`; `GET /api/v1/auth/me` -> `{kind, subject, user_id}`.
- Fail-closed di produksi: jika berjalan di environment `VERCEL` / `VERCEL_ENV` tanpa `API_AUTH_TOKEN` maupun `OWNER_EMAILS`, request ditolak `HTTP 503`.
- Jejak audit manusia: keputusan `/decide` dan `/approve` mencatat aktor (`principal.subject` & `principal.kind`) pada `TaskLogEntry` (`owner_audit` / `owner_feedback`) serta body Draft PR.
- CORS dikonfigurasi ketat di `backend/app/main.py` melalui `backend/app/config.py`.
