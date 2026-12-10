# Virtual Dev Team

> **AI mengusulkan, manusia memutuskan.**  
> Tim AI virtual otonom yang mengawasi, menganalisis, dan memelihara proyek-proyek sampingan (*side projects*) yang tidak terpegang dan tidak dirawat.

---

## 📌 Ringkasan Masalah & Solusi

Banyak proyek sampingan terbengkalai karena pemilik tidak sempat memantau log error, bug Sentry, maupun tiket permintaan pengguna. Ketika ada masalah, pemilik harus meluangkan waktu membaca stacktrace, menjelajah repositori, dan memikirkan perbaikan.

**Virtual Dev Team** menyelesaikan masalah ini dengan mendistribusikan tugas pemeliharaan ke tim virtual multi-role:
1. **Product Manager (PM):** Merangkum masukan, memeriksa duplikasi, menentukan prioritas, dan mengirimkan Laporan Pagi harian.
2. **Developer:** Menelusuri basis kode secara *read-only* dan merumuskan **3 alternatif rencana solusi (Opsi A, B, dan C)** beserta estimasi dampak (fungsi, data, performa, keamanan).
3. **Quality Assurance (QA):** Menilai risiko regresi dan menyarankan skenario pengujian.
4. **Pemilik Proyek (Human Decision Maker):** Memilih opsi terbaik, berdiskusi dengan role terkait, atau menyetujui implementasi draft patch.

---

## 🏛 Tiga Lapisan Arsitektur

| Lapisan | Komponen Utama | Peran |
| :--- | :--- | :--- |
| **Otak (*Brain*)** | Multi-Role Agents (PM, Dev, QA), Gemini 3.5 Flash-Lite / 3.8 Flash, `project_context.md`. | Menganalisis isu, menelusuri konteks proyek, dan menyusun dokumen rencana standar. |
| **Komunikasi (*Chat*)** | Webhook bot chat (Telegram/Discord/Slack/Email), Chat per role, Rapat singkat (maks 3 putaran), Laporan Pagi. | Menghubungkan tim virtual dengan pemilik secara proaktif tanpa harus selalu membuka dashboard. |
| **Visual (*UI*)** | React 18 / TypeScript / Vite Dashboard. | Memantau daftar tugas, meninjau perbandingan 3 opsi solusi, serta riwayat audit log. |

---

## 🔒 Keamanan & Tata Kelola Data

- **Penyaringan Kredensial & PII:** `DataSanitizer` otomatis menyaring API token, Bearer auth, email, dan URL database sensitif sebelum payload dikirim ke LLM.
- **Autentikasi Endpoint:** Endpoint eksekutif (persetujuan, penolakan, eksekusi PR) diproteksi menggunakan token otentikasi (`X-API-Key` atau `Authorization: Bearer`).
- **Verifikasi Webhook:** Webhook Sentry & GitHub diverifikasi menggunakan tanda tangan HMAC-SHA256.
- **Izin Minimalis (*Least Privilege*):** Menggunakan fine-grained GitHub Personal Access Token yang terbatas hanya pada repositori yang dipantau.

---

## 🚀 Panduan Memulai Cepat

### 1. Prasyarat
- Python 3.9+
- Node.js 18+ & npm
- Akun Supabase & Google AI Studio (Gemini API Key)

### 2. Menjalankan Backend
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Menjalankan unit test
PYTHONPATH=. python3 -m unittest discover -s tests

# Menjalankan server backend
uvicorn app.main:app --reload --port 8000
```

### 3. Menjalankan Frontend
```bash
cd frontend
npm install
npm run dev
```

---

## 📁 Struktur Direktori Monorepo

Root repositori sengaja memakai struktur **monorepo** agar deployment, CI/CD, dan AI agent bekerja tanpa konfigurasi tambahan:

| Folder / File di Root | Alasan Lokasi di Root |
| :--- | :--- |
| `backend/` | Layanan API utama (FastAPI, domain, use cases, tests). |
| `frontend/` | Dashboard UI (React + TypeScript + Vite). |
| `api/` & `vercel.json` | **Syarat Vercel Serverless:** Vercel otomatis mendeteksi Python entrypoint di `api/index.py` + `api/requirements.txt` untuk route `/api/*` sambil mengimpor kode dari `backend/`. |
| `docs/` | Dokumentasi tingkat produk lintas-lapisan (`PRD_Virtual_Dev_Team.md`), bukan milik backend/frontend saja. |
| `agents/` & `AGENTS.md` | Konteks modular & aturan kerja untuk AI coding agent. |
| `project_context.md` | Dibaca langsung oleh `github/adapter.py` & `gemini_engine.py` dari root repo. |
| `.github/` & `.vscode/` | Lokasi standar wajib untuk GitHub Actions CI dan konfigurasi Python workspace VS Code. |

---

## 📚 Dokumentasi & Efisiensi Agent
- [Panduan Utama Agent (`AGENTS.md`)](AGENTS.md) — *Entry point* ringkas untuk AI coding agent agar langsung memahami aturan, kontrak, alur, dan perintah verifikasi tanpa membuang token.
- Direktori `agents/` — Konteks modular agent:
  - `agents/rules.md` (aturan keamanan & token)
  - `agents/contract.md` (state machine, format plan 3 opsi, API contract)
  - `agents/docs.md` (indeks dokumen proyek)
  - `agents/skill.md` & `agents/subagent.md` (spesialisasi & delegasi peran)
  - `agents/system-flow.md` (alur end-to-end sistem)
  - `agents/task.md`, `agents/lesson-learn.md`, `agents/report.md` (status fase, pelajaran sprint, dan laporan terkini)
- [Dokumen PRD Lengkap (Product Requirement Document)](docs/PRD_Virtual_Dev_Team.md)
- [Konteks Proyek Tertulis](project_context.md)

### Cara Pakai Agent Lebih Efisien
Saat memulai sesi dengan AI coding agent (Pi, Claude Code, Cursor, Copilot, dll.), cukup arahkan ke `AGENTS.md` atau minta agent membaca `agents/task.md` dan `agents/contract.md` sesuai kebutuhan tugas agar eksplorasi file mentah dan penggunaan token tetap minimal.

---

## 📄 Lisensi
Didistribusikan di bawah Lisensi MIT. Lihat berkas `LICENSE` untuk informasi selengkapnya.

