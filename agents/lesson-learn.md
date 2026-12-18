# Lessons Learned

Catatan teknis dari pengembangan Sprint 1–3 agar kesalahan serupa tidak terulang.

1. **Pre-fetching File Menghemat Putaran Tool Calling:**
   - Mengirim file yang sudah teridentifikasi dari stacktrace/konteks sebelum loop AI dimulai memangkas panggilan LLM dari 3–4 putaran menjadi 1–2 putaran.
2. **Search-Block Mismatch pada Patch Generator:**
   - LLM sering menghasilkan indentasi atau spasi sedikit berbeda saat membuat patch. Solusi: verifikasi lokal wajib + feedback isi file aktual ke loop self-repair (maks 2 percobaan).
3. **Mitigasi HTTP 429 & Blocking Worker:**
   - Sleep sinkron pada single worker memblokir antrean task lain. Penggantian ke async prioritized `TaskQueue` menjaga responsivitas webhook tetap cepat.
4. **Sanitasi Sebelum Prompt:**
   - Stacktrace Sentry/log raw sering membawa token/email/URL DB. `DataSanitizer` harus dijalankan di layer ingest sebelum data disimpan atau dikirim ke AI.
5. **Resolusi Konflik Merge (`main.py`):**
   - Perubahan router/middleware di `backend/app/main.py` rawan konflik antar sprint; pisahkan router per domain di `presentation/api_v1/` dan jaga `main.py` tetap tipis.
6. **Vercel Serverless Entrypoint:**
   - Deployment Vercel membutuhkan `api/index.py` dan `api/requirements.txt` terpisah agar routing `/api/*` berjalan tanpa mengubah struktur `backend/app/`.
7. **Dogfooding Mode 1 (Transparansi Fallback & Telemetri Token Plan):**
   - Model reasoning OpenAI-compatible (seperti DeepSeek V4 Flash) dapat menghabiskan `max_tokens=4096` di `reasoning_content` dan mengembalikan `content=""`; naikkan `max_tokens=8192`, pulihkan JSON dari `reasoning_content` jika ada, dan selalu tandai fallback secara transparan (`is_fallback`, `fallback_reason`) agar pengguna tidak tertipu template cadangan.
   - Pencatatan `token_usage_metrics` wajib dilakukan di **Plan Generation** (Gemini `usage_metadata` maupun OpenAI-compatible `usage`), bukan hanya di Patch Generation, agar `KPI & Memori` dan badge token di UI mencerminkan biaya Mode 1 secara akurat.
8. **Discord 2-Way Interactions & Signature Verification:**
   - Endpoint `POST /api/v1/webhooks/discord` wajib memverifikasi header `X-Signature-Ed25519` dan `X-Signature-Timestamp` menggunakan `DISCORD_PUBLIC_KEY` sebelum memproses `PING` maupun slash command/button, dan menjalankan operasi AI/GitHub lambat sebagai background task agar tidak terkena timeout 3 detik Discord.
