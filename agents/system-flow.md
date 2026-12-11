# System Flow

Alur kerja end-to-end Virtual Dev Team dari deteksi isu hingga keputusan manusia.

```
[1. Trigger Masuk]
  Sentry Webhook / GitHub Issue / Manual Task
        |
        v
[2. Security & Deduplication]
  HMAC Verify -> DataSanitizer (mask PII/secret) -> Cek duplikasi task aktif
        |
        v
[3. Prioritized Async Queue]
  TaskQueue (Priority 1: High, 2: Normal, 3: Low) + Rate-limit handling
        |
        v
[4. Read-Only Exploration & Plan-First]
  Ingest project_context.md -> Pre-fetch file relevan -> Max 3 tool rounds
        |
        v
[5. Standard Plan Ready (`plan_ready`)]
  Output 3 Opsi Solusi (A, B, C) + Dampak + Rekomendasi PM/Dev/QA
        |
        v
[6. Human-in-the-Loop]
  Owner review via Dashboard / Morning Digest / Role Chat / Team Meeting (max 3 rounds)
        |
        +---> Revise ---> Kembali ke analisis dengan feedback owner
        +---> Reject ---> Tutup task
        +---> Approve (Pilih Opsi A/B/C)
                |
                v
[7. Patch Generation & Verification]
  Generate PatchSet -> Verifikasi lokal (self-repair max 2x) -> Siap PR (`patch_ready`)
```

## Ringkasan Komponen per Tahap
- **Ingest:** `backend/app/presentation/api_v1/webhooks/{sentry,github}.py`
- **Sanitize:** `backend/app/infrastructure/security/sanitizer.py`
- **Queue:** `backend/app/infrastructure/queue/task_queue.py`
- **Plan & Deliberation:** `backend/app/use_cases/{plan_generator,deliberation,morning_digest}.py`
- **Patch:** `backend/app/use_cases/patch_generator.py`
- **UI:** `frontend/src/components/{PlanViewer,TeamDiscussion,MorningDigestModal,ActionControls,DiffViewer}.tsx`
