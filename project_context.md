# Project Context: Virtual Dev Team

Dokumen konteks arsitektur dan konvensi proyek. Dokumen ini dirancang untuk diinjeksikan secara terarah ke dalam sistem/agent AI agar memahami struktur basis kode tanpa harus menjelajah puluhan berkas secara mentah.

---

## 1. Ringkasan Proyek
- **Nama Proyek:** Virtual Dev Team
- **Tujuan Utama:** Menjadi tim pengembang AI virtual yang proaktif memantau, memelihara, dan menganalisis proyek sampingan (*side project*).
- **Filosofi Inti:** **AI mengusulkan, manusia memutuskan.** (Keluaran pertama adalah rencana terstruktur dengan 3 opsi perbaikan, bukan commit atau merge otomatis).
- **Repositori Target Utama:** `NamiraAulia/gopos-app` (aplikasi POS / Point of Sales)

---

## 2. Tech Stack & Dependensi
- **Backend:**
  - Python 3.9+ / FastAPI (`backend/app`)
  - Database: Supabase (PostgreSQL via `supabase-py` / `postgrest`)
  - AI Engine: Google Gemini API (`google-genai` / Gemini 3.5 Flash-Lite, Gemini 3.8 Flash) & OpenRouter fallback
  - VCS / Git Adapter: PyGithub & Git
  - Testing: Python `unittest` (`backend/tests/`)
- **Frontend:**
  - React 18+ / TypeScript / Vite (`frontend/`)
  - Styling: Tailwind CSS & Lucide Icons
  - Internationalization: Bahasa Indonesia (`id`) & English (`en`)
  - State Management & Realtime: Supabase Realtime & Context API

---

## 3. Struktur Direktori Utama
```
Virtual-dev-team/
├── backend/
│   ├── app/
│   │   ├── config.py                 # Pydantic Settings & environment variables
│   │   ├── main.py                   # FastAPI entry point, CORS, routers
│   │   ├── domain/                   # Domain entities (Task, Patch, Plan)
│   │   ├── infrastructure/           # External integrations
│   │   │   ├── ai/                   # Gemini & LLM engine integrations
│   │   │   ├── database/             # Supabase client & schemas
│   │   │   ├── github/               # GitHub adapter (branches, commits, PRs)
│   │   │   ├── queue/                # Task queue & rate-limit handling
│   │   │   └── security/             # Sanitizer & API Auth guards
│   │   ├── presentation/api_v1/      # REST API endpoints & Webhooks
│   │   └── use_cases/                # Business logic orchestration
│   ├── tests/                        # Unit & Integration tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/               # React UI components
│   │   ├── context/                  # Language & auth context
│   │   ├── locales/                  # id.ts & en.ts translations
│   │   └── App.tsx                   # Main dashboard view
│   └── package.json
├── docs/                             # PRD & Technical Documentation
├── project_context.md                # Berkas konteks statis ini
└── README.md                         # Panduan utama proyek
```

---

## 4. Konvensi Kode & Pedoman Keamanan
1. **Sanitasi Data:**
   - Semua input teks dari error log atau issue wajib dibersihkan menggunakan `DataSanitizer` sebelum dikirim ke prompt LLM.
   - PII, API Key, Token, dan kredensial database disamarkan dengan penanda `[REDACTED_*]`.
2. **Read-Only by Default:**
   - Agent AI hanya memiliki izin baca pada repositori saat fase analisis.
   - Perubahan berkas atau pembuatan branch PR hanya dapat dieksekusi setelah ada instruksi persetujuan (*approval*) dari pemilik proyek.
3. **Optimasi Token & Rate Limiting:**
   - Batas tool calling maksimal 3 putaran.
   - Hindari membaca file utuh berukuran besar; utamakan baris yang relevan (*chunked line range*).
   - Gunakan model hemat biaya (*Flash-Lite/Flash*) untuk triase awal dan eksplorasi.

