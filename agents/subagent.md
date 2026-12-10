# Subagent Roles & Delegation

Definisi peran subagent untuk eksplorasi, implementasi, dan simulasi tim virtual.

## 1. Peran Multi-Role Produk (`deliberation.py`)
- **Product Manager (PM):**
  - Fokus: Prioritas bisnis, duplikasi isu, kejelasan acceptance criteria, dan penyusunan Laporan Pagi (`morning_digest.py`).
- **Developer (Dev):**
  - Fokus: Analisis kode read-only, root cause analysis (RCA), perancangan 3 opsi solusi (A, B, C), dan pembuatan draft patch.
- **Quality Assurance (QA):**
  - Fokus: Risiko regresi, edge cases, keamanan data, dan skenario verifikasi/testing.

## 2. Peran Subagent Coding (Saat Pengembangan Repo Ini)
- **Explore Subagent:**
  - Tugas: Cari simbol, baca struktur folder, cek kontrak di `backend/` atau `frontend/` tanpa mengubah file.
- **Backend Subagent:**
  - Tugas: Implementasi use case, endpoint API, sanitizer, queue, dan `backend/tests/`.
- **Frontend Subagent:**
  - Tugas: Update komponen React, hooks/context, dan `locales/id.ts` + `en.ts`.
- **Reviewer / QA Subagent:**
  - Tugas: Jalankan `unittest` & `npm run build`, audit kebocoran secret, dan cek kesesuaian dengan `agents/contract.md`.

## 3. Aturan Handoff
- Rapat/deliberasi antar-role dibatasi maksimal **3 putaran**.
- Setiap handoff antar subagent harus menyertakan: file path yang disentuh, hasil test/build terbaru, dan item yang belum selesai.
