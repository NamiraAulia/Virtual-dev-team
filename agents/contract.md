# System & Agent Contracts

Kontrak antarmuka yang tidak boleh dilanggar tanpa sinkronisasi backend, frontend, dan test.

## 1. Task State Machine
Status valid `Task`:
`pending` -> `exploring` -> `plan_ready` -> (`approved` | `revised` | `rejected`) -> `patch_ready` -> `pr_created` / `completed` (atau `failed`).
- Aturan transisi: `patch_generator.py` memproses task pada status `pending`, `plan_ready`, atau `approved`, dan menyuntikkan spesifikasi Opsi (`A`/`B`/`C`) yang disetujui dari `StandardPlan`.
- `POST /api/v1/tasks/{id}/decide` mendukung `auto_generate_patch=true` agar persetujuan rencana langsung memicu sintesis patch terverifikasi (`patch_ready`).
- `plan_ready` wajib tercapai sebelum eksekusi patch/PR pada alur Plan-First.

## 2. Standard Plan Output (Plan-First)
Setiap rencana solusi yang dihasilkan `plan_generator.py` wajib memuat:
1. Ringkasan Masalah & Root Cause
2. Dampak (Fungsi, Data, Performa, Keamanan)
3. **3 Opsi Solusi (Opsi A, Opsi B, Opsi C)** dengan trade-off jelas
4. Rekomendasi Role (PM, Dev, QA)
5. Rencana Verifikasi / Testing

## 3. API & Webhook Contracts
- **Prefix:** `/api/v1`
- **Tasks:**
  - `GET /api/v1/tasks`, `POST /api/v1/tasks`
  - `GET /api/v1/tasks/{id}/plan`
  - `POST /api/v1/tasks/{id}/decide` (opsi `A`/`B`/`C` atau feedback revisi)
  - `POST /api/v1/tasks/{id}/chat` (chat per role)
  - `POST /api/v1/tasks/{id}/meeting` (deliberasi multi-role, maks 3 putaran)
- **Digest:** `GET /api/v1/digest/morning`, `POST /api/v1/digest/morning/dispatch`, `GET /api/v1/digest/morning/cron`
- **KPI & Episodic Memory:**
  - `GET /api/v1/kpi/summary` (Acceptance Rate, Turnaround Time, Token Cost, CI Self-Heal count, Episodic Memories)
  - `POST /api/v1/kpi/memories`, `DELETE /api/v1/kpi/memories/{memory_id}`
- **Webhooks:**
  - `POST /api/v1/webhooks/sentry` (verifikasi HMAC + deduplikasi task aktif)
  - `POST /api/v1/webhooks/github` (trigger dari GitHub `issues:opened`, `check_run:completed` gagal, dan `pull_request_review:changes_requested`)

## 4. Patch Contract
- Patch menggunakan search/replace block yang diverifikasi lokal + validasi sintaks/AST (`ast_verifier.py`) sebelum disimpan.
- Jika `search_block` tidak cocok persis atau menghasilkan error sintaks/AST, engine menjalankan self-repair (maks `max_repairs=2`).
- Skor keyakinan deterministik (`confidence_score` & `verification_breakdown`) disimpan ke `TaskRecord` dan ditampilkan dinamis di `RCAPanel`.
- Sebelum transisi ke `patch_ready`, `qa_reviewer.py` menjalankan QA Reviewer Gatekeeper (kesesuaian cakupan `StandardPlan`, pemindaian secret/keamanan, kebersihan diff, dan ko-generasi saran unit test) lalu menyertakan `qa_review` ke `verification_breakdown` serta audit log `qa_reviewer_gatekeeper`.

## 5. Auth Contract
- Header: `X-API-Key` atau `Authorization: Bearer <token>`.
- CORS dikonfigurasi ketat di `backend/app/main.py` melalui `backend/app/config.py`.
