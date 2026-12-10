# AGENTS.md — Panduan Kerja Agent Virtual Dev Team

Baca file ini pertama kali sebelum menjelajah kode. Proyek ini menerapkan prinsip **AI mengusulkan, manusia memutuskan** dengan arsitektur **Plan-First Multi-Role** (PM, Developer, QA).

---

## 1. Peta Konteks (`agents/`)

| Modul | File | Fungsi |
| :--- | :--- | :--- |
| Rules | `agents/rules.md` | Aturan wajib: read-only default, sanitasi PII/secret, batas token/tool-call, disiplin test |
| Contract | `agents/contract.md` | Kontrak state machine Task, format Plan 3-opsi (A/B/C), endpoint `/api/v1`, patch & auth |
| Docs | `agents/docs.md` | Indeks cepat ke `project_context.md`, PRD, skema Supabase, config Vercel, dan i18n |
| Skill | `agents/skill.md` | Kapabilitas teknis (FastAPI/Gemini, Security, React/TS/Tailwind, `unittest`/Vite) |
| Subagent | `agents/subagent.md` | Peran multi-role produk (PM/Dev/QA) & delegasi subagent coding + aturan handoff |
| System Flow | `agents/system-flow.md` | Alur end-to-end: Webhook -> Sanitizer -> Queue -> Plan -> Deliberation -> Decision -> Patch |
| Task | `agents/task.md` | Status Fase 0–4 dan backlog aktif (Fase 3 push channel & Fase 5 KPI) |
| Lesson Learn | `agents/lesson-learn.md` | Pelajaran teknis Sprint 1–3 (pre-fetching, self-repair patch, anti HTTP 429, Vercel) |
| Report | `agents/report.md` | Laporan status proyek terbaru, hasil test/build, dan langkah berikutnya |

---

## 2. Quick Commands (Wajib Sebelum Selesai)

```bash
# 1. Jalankan semua unit test backend (42 tests)
cd backend && source venv/bin/activate && PYTHONPATH=. python3 -m unittest discover -s tests

# 2. Jalankan typecheck & production build frontend
cd frontend && npm run build

# 3. Jalankan backend lokal
cd backend && source venv/bin/activate && uvicorn app.main:app --reload --port 8000
```

---

## 3. Aturan Ringkas Agent
1. **Jangan menebak:** Cek `agents/contract.md` dan `agents/docs.md` sebelum membaca banyak file.
2. **Hemat token:** Batasi eksplorasi maksimal 3 putaran; baca hanya baris/file yang relevan.
3. **Keamanan:** Semua input eksternal wajib lewat `DataSanitizer`; jangan simpan kredensial di kode/dokumen.
4. **Update i18n:** Setiap perubahan teks UI wajib sinkron di `frontend/src/locales/id.ts` dan `en.ts`.
5. **Sinkronisasi Dokumen:** Jika mengubah kontrak API, alur, atau menyelesaikan task, perbarui `agents/contract.md` / `agents/task.md` / `agents/report.md`.
