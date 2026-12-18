# Agent Rules

Aturan wajib setiap agent saat bekerja di repositori `Virtual-dev-team`.

## 1. Prinsip Inti
- **AI mengusulkan, manusia memutuskan:** Jangan pernah commit/push/merge otomatis ke repositori target tanpa approval eksplisit pemilik proyek, kecuali seluruh guardrail otonom (`AUTONOMOUS_MODE=true`, `autonomy_level` project mengizinkan, `policy_decision="auto_approve"`, dan `safety_guard` lolos) terpenuhi.
- **Read-Only by Default:** Fase analisis hanya boleh membaca file/struktur kode; mutasi hanya setelah keputusan `approved`.
- **Minimal Diff:** Ubah hanya baris yang relevan. Jangan refactor kode tidak terkait.

## 2. Keamanan & Privasi
- Wajib lewatkan semua teks log/issue/stacktrace eksternal ke `DataSanitizer` (`backend/app/infrastructure/security/sanitizer.py`) sebelum dikirim ke LLM.
- Dilarang keras menuliskan API key, token, password, atau DSN produksi di kode, test, log, atau dokumen.
- Endpoint eksekutif wajib terproteksi `X-API-Key` / `Authorization: Bearer`; webhook wajib verifikasi HMAC-SHA256.

## 3. Efisiensi Token & Rate Limit (Anti HTTP 429)
- Baca `AGENTS.md` dan `project_context.md` dulu sebelum menjelajah folder secara acak.
- Batasi eksplorasi tool-calling maksimal **3 putaran**.
- Utamakan pre-fetching file relevan dan chunked line reading; hindari membaca file besar secara utuh jika tidak perlu.
- Gunakan model ringan (`gemini-flash-latest` / Flash-Lite) untuk triase/eksplorasi awal.

## 4. Disiplin Kode & Verifikasi
- **Backend:** Jalankan unit test sebelum menyatakan selesai:
  `cd backend && source venv/bin/activate && PYTHONPATH=. python3 -m unittest discover -s tests`
- **Frontend:** Jalankan typecheck & build sebelum menyatakan selesai:
  `cd frontend && npm run build`
- Setiap perubahan kontrak API, state machine, atau alur baru wajib memperbarui `agents/contract.md` dan `agents/task.md`.
