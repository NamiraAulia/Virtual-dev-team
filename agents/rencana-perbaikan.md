# Catatan Perubahan (Fase 0 & 1) dan Rencana Implementasi (Fase 2–4)

Dokumen ini mencatat perubahan yang sudah diterapkan pada **Fase 0** dan **Fase 1**, serta rencana implementasi teknis untuk **Fase 2**, **Fase 3**, dan **Fase 4**.

---

## 1. Catatan Perubahan Fase 0 (Keamanan)

Tujuan Fase 0 adalah menutup celah kebocoran kredensial, akses API tanpa autentikasi, celah RLS database, dan pembacaan file sensitif oleh AI.

| Item | Masalah Awal (Hasil Cek Kode) | Perubahan yang Dilakukan | File Terkait |
| :--- | :--- | :--- | :--- |
| Token hardcoded & adapter frontend | `test_adapter.ts` menyimpan PAT GitHub hardcoded; `GitHubAdapter.ts` di frontend tidak dipakai di mana pun. | Menghapus seluruh folder `frontend/src/infrastructure/adapters/github/` (`GitHubAdapter.ts`, `test_adapter.ts`, `index.ts`). *(Tindakan manual: revoke token di GitHub & bersihkan riwayat git bila perlu).* | — (dihapus) |
| RLS Supabase & publishable key | Policy RLS memakai `FOR ALL USING (true)` tanpa `TO service_role`; `config.py` menerima `next_public_supabase_publishable_key`. | Policy RLS dibatasi `TO service_role` dengan `auth.role() = 'service_role'`. `config.py` menghapus alias publishable key dan menambahkan validator yang menolak prefix `sb_publishable_`. | `backend/supabase_schema.sql`, `backend/app/config.py` |
| Autentikasi API | Sebagian endpoint (`GET/POST /tasks`, `/plan`, `/stream`, `/run`, `/reset`, `/logs`, `GET /digest/morning`) belum memakai `verify_api_key`. | Memasang `Depends(verify_api_key)` ke seluruh endpoint task & digest, menambah dukungan `?api_key=` untuk SSE `EventSource`, mode fail-closed di production, serta mengirim `X-API-Key` dari frontend jika `VITE_API_AUTH_TOKEN` disetel. | `backend/app/infrastructure/security/auth.py`, `backend/app/presentation/api_v1/tasks.py`, `backend/app/presentation/api_v1/digest.py`, `frontend/src/api/client.ts` |
| Verifikasi webhook Sentry | `/api/v1/webhooks/sentry` sudah memakai `verify_sentry_signature`, tetapi `/api/v1/tasks/webhook/sentry` belum. | Memasang `Depends(verify_sentry_signature)` pada `/tasks/webhook/sentry` dan mode fail-closed di production jika secret kosong. | `backend/app/infrastructure/security/auth.py`, `backend/app/presentation/api_v1/tasks.py` |
| Endpoint debug Sentry | `send_default_pii=False` sudah benar, tetapi `/sentry-debug` dan `/api/v1/trigger-sample-error` masih aktif. | Menghapus kedua endpoint debug tersebut. | `backend/app/main.py` |
| Filter `.env` & secret ke AI | `GitHubAdapter.read_file` membaca file mentah (termasuk `.env`) tanpa sanitasi sebelum dikirim ke LLM. | Menambahkan `_is_sensitive_file()` untuk memblokir `.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa`, `id_ed25519`, `.npmrc`, `.pypirc`, `credentials.json`, `service-account*.json`; menyaring isi file dengan `DataSanitizer.sanitize_text()`; menghapus `env` dari regex `prefetch_relevant_files()`. | `backend/app/infrastructure/github/adapter.py` |
| Allowlist repo target | Input `repo_full_name` bisa diisi sembarang repo. | Menambahkan `allowed_repos` di `Settings` (default `[target_repo]`) dan validasi `403 Forbidden` di `POST /tasks`, `/tasks/webhook/sentry`, `/webhooks/sentry`, dan `/webhooks/github`. | `backend/app/config.py`, `backend/app/presentation/api_v1/webhooks/sentry.py`, `backend/app/presentation/api_v1/webhooks/github.py` |

---

## 2. Catatan Perubahan Fase 1 (Mode Intip / Read-Only)

Tujuan Fase 1 adalah memastikan sistem hanya membaca repo dan mengekspor file `.patch`, tanpa pernah menulis branch, commit, atau PR ke GitHub.

| Item | Perubahan yang Dilakukan | File Terkait |
| :--- | :--- | :--- |
| Export `.patch` | Membuat `generate_unified_patch()` yang menghasilkan unified diff standar (`diff --git a/... b/...`) agar bisa langsung dipakai dengan `git apply`, serta endpoint `GET /api/v1/tasks/{id}/patch`. | `backend/app/use_cases/patch_export.py`, `backend/app/presentation/api_v1/tasks.py` |
| Tombol UI "Download .patch" | Mengganti tombol "Open PR" dan "Copy Git Patch" menjadi "Download .patch" yang mengunduh file `task-<id>.patch` melalui `api.downloadPatch()`, lengkap dengan sinkronisasi i18n `id.ts` & `en.ts`. | `frontend/src/api/client.ts`, `frontend/src/components/ActionControls.tsx`, `frontend/src/App.tsx`, `frontend/src/locales/en.ts`, `frontend/src/locales/id.ts` |
| Matikan `/approve` & tulis GitHub | Endpoint `POST /api/v1/tasks/{id}/approve` mengembalikan `403 Forbidden`; `create_branch()`, `commit_changes()`, dan `create_pull_request()` melempar `PermissionError`. | `backend/app/presentation/api_v1/tasks.py`, `backend/app/infrastructure/github/adapter.py` |
| `search_block` wajib unik (`count == 1`) | Memperbarui `verify_patch_set()` (yang dipakai oleh `GeminiEngine` dan `OpenRouterEngine`) agar gagal jika `search_block` cocok lebih dari 1 kali, sehingga AI dipaksa memberi konteks baris yang unik. | `backend/app/infrastructure/ai/ast_verifier.py` |

**Status Verifikasi:** 51 unit test backend lulus (`tests/test_mode_intip.py` + suite lama) dan `npx tsc -b` frontend lulus.

---

## 3. Rencana Implementasi Perubahan Berikutnya (Fase 2–4)

> Sebelum mengubah kode di setiap fase, temuan akan dicek ulang di file aktual terlebih dahulu.

### Fase 2: Perbaikan Bug & Stabilitas Runtime
1. **OpenRouter: hapus `action=PatchAction.MODIFY`**
   - *Cek ulang:* Periksa konstruktor `PatchAction` di `backend/app/infrastructure/ai/openrouter_engine.py` vs `backend/app/domain/patch.py`.
   - *Implementasi:* Hapus argumen `action=PatchAction.MODIFY` dan tambah unit test parsing `PatchSet` di `OpenRouterEngine`.
2. **`task_queue.set_processor()` belum pernah dipanggil**
   - *Cek ulang:* Periksa `backend/app/main.py` dan `backend/app/infrastructure/queue/task_queue.py`.
   - *Implementasi:* Daftarkan fungsi processor async di lifespan FastAPI (`app.main`) agar task dari webhook benar-benar diproses oleh `PatchGeneratorUseCase`.
3. **Satukan dua endpoint webhook Sentry**
   - *Cek ulang:* Bandingkan `POST /api/v1/webhooks/sentry` (`webhooks/sentry.py`) dan `POST /api/v1/tasks/webhook/sentry` (`tasks.py`).
   - *Implementasi:* Pertahankan satu endpoint kanonik (`/api/v1/webhooks/sentry`) lengkap dengan deduplikasi, sanitasi, HMAC verification, dan allowlist repo; hapus duplikatnya di `tasks.py`.
4. **Simpan `summary` di database**
   - *Cek ulang:* Periksa `PatchSet.summary`, `TaskRecord`, `supabase_schema.sql`, dan `supabase_client.py`.
   - *Implementasi:* Tambahkan kolom/field `summary` pada `supabase_schema.sql`, `TaskRecord`, dan `SupabaseClient` agar ringkasan AI tersimpan permanen.
5. **Panggilan sinkron memblokir event loop**
   - *Cek ulang:* Cari panggilan blocking (`google.genai`, `PyGithub`, `time.sleep`) di dalam `async def` (`gemini_engine.py`, `plan_generator.py`, `deliberation.py`, `morning_digest.py`, `adapter.py`).
   - *Implementasi:* Bungkus operasi I/O sinkron dengan `asyncio.to_thread(...)` dan ganti `time.sleep(...)` di fungsi async dengan `await asyncio.sleep(...)`.
6. **Task bisa nyangkut di `"exploring"`**
   - *Cek ulang:* Periksa `try/except/finally` dan timeout di `patch_generator.py` serta `task_queue.py`.
   - *Implementasi:* Pastikan setiap kegagalan/timeout pada `PatchGeneratorUseCase` selalu mengembalikan status task ke `failed` (atau `pending`) di database dan memancarkan event SSE status terbaru.
7. **Queue/event bus in-memory & proses panjang di Vercel**
   - *Cek ulang:* Periksa `api/index.py`, `vercel.json`, `task_queue.py`, dan `event_bus.py`.
   - *Implementasi:* Dokumentasikan batasan serverless Vercel (timeout & stateless in-memory) dan siapkan fallback eksekusi langsung + polling log DB saat `VERCEL=1`, sambil menjaga `TaskQueue` + SSE untuk server persisten.

### Fase 3: Kejujuran UI dan Kualitas
1. **Hapus data palsu di UI**
   - *Cek ulang:* Audit string/angka simulasi (`24/24 tests`, `coverage`, `confidence` statis, `AST verified` palsu, `crash trace`, `Simulate Edge Cases` alert) di `frontend/src/components/` dan `frontend/src/locales/`.
   - *Implementasi:* Ganti dengan data nyata dari backend (`verification_details`, `confidence_score`, `task_logs`) atau hapus metrik/tombol simulasi yang tidak memiliki implementasi nyata.
2. **Jalankan unit test di CI**
   - *Cek ulang:* Baca `.github/workflows/ci.yml`.
   - *Implementasi:* Jalankan `python3 -m unittest discover -s tests` (backend) dan `npm run build` / `tsc -b` (frontend) pada setiap push/PR.
3. **Kurangi duplikasi dua engine AI**
   - *Cek ulang:* Bandingkan `gemini_engine.py` dan `openrouter_engine.py`.
   - *Implementasi:* Ekstrak helper/base bersama (prompt builder, JSON extractor, dan `verify_and_repair` flow) agar perbaikan cukup di satu tempat.

### Fase 4: Animasi 2D ("Kantor Mini")
1. **Desain & Arsitektur State Visual**
   - Satu agent di belakang layar yang menampilkan 3 peran visual mengikuti tahap event log SSE:
     - **Detektif** (fase membaca & mencari: `list_directory`, `read_file`, `search_code`)
     - **Coder** (fase menyusun `PatchSet` / self-repair)
     - **Reviewer** (fase verifikasi `ast_verifier` & selesai)
2. **Implementasi Bertahap**
   - *Langkah 1:* Tentukan gaya visual bersama user (**pixel art** atau **chibi**).
   - *Langkah 2:* Bangun komponen kanvas/sprite 2D di frontend dengan **data dummy** state transitions.
   - *Langkah 3:* Hubungkan state animasi ke **event log SSE nyata** (`/api/v1/tasks/{id}/stream`) dan fallback polling log.
