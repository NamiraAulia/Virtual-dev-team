# System Flow

Alur kerja end-to-end Virtual Dev Team dari deteksi isu / permintaan hingga keputusan manusia atau eksekusi otonom ber-guardrail.

```
[1. Trigger Masuk]
  Sentry Webhook / GitHub Webhook / Discord 2-Way / Repo Scanner / Manual Task
        |
        v
[2. Security & Deduplication]
  HMAC / Ed25519 Verify -> DataSanitizer (mask PII/secret) -> Cek duplikasi task aktif
        |
        v
[3. Prioritized Async Queue]
  TaskQueue (Priority 1: High, 2: Normal, 3: Low) + Rate-limit & fallback handling
        |
        v
[4. Read-Only Exploration & Plan-First]
  Ingest project_context.md -> 3-level code discovery & pre-fetch -> Max 3 tool rounds
        |
        v
[5. Standard Plan Ready (`plan_ready`)]
  Output 3 Opsi Solusi (A, B, C) + Dampak + Rekomendasi PM/Dev/QA
  (+ 5 Pilar Mode 1 jika `analysis_only` / `feature_analysis` / `gap_analysis` / `codebase_onboarding`)
        |
        +---> [Mode 1: `analysis_only`]
        |       Hard guard anti-patch/PR -> Owner review -> `complete_analysis` -> `analysis_completed`
        |
        +---> [Early Policy Routing (`AUTONOMOUS_MODE=true` & `auto_approve`)]
        |       Otomatis pilih opsi rekomendasi -> `approved` -> langsung ke tahap [7]
        |
        +---> [6. Human-in-the-Loop]
                Owner review via Dashboard / Morning Digest / Discord (`/approve`, `/revisi`, `/chat`, `/meeting`)
                |
                +---> Revise ---> Kembali ke analisis dengan feedback owner (+ catat Episodic Memory)
                +---> Reject ---> Tutup task (`rejected`)
                +---> Approve (Pilih Opsi A/B/C)
                        |
                        v
[7. Patch Generation, Gates & PR]
  PatchGenerator -> AST Verifier & Self-Repair (max 2x) -> Sandbox Runner (max 2x)
  -> QA Reviewer Gatekeeper -> Risk Policy Gate -> Safety Guard (`kill_switch`, budget, loop)
  -> `patch_ready` (atau Draft PR otomatis `ai-auto/<id>` jika `auto_approve` & `autonomy_level != analysis_only`)
        |
        v
[8. CI Self-Healing, Auto-Merge & Post-Deploy Watchdog]
  GitHub `check_run` gagal / PR `changes_requested` -> CI Self-Healing Patch
  GitHub `check_run` sukses + `autonomy_level == auto_merge` + `AUTONOMOUS_AUTO_MERGE=true`
  -> `merged_deploying` -> PostDeployWatchdog (window Sentry) -> `healed_verified` / `auto_rolled_back`
```

## Ringkasan Komponen per Tahap
- **Ingest:** `backend/app/presentation/api_v1/webhooks/{sentry,github,discord}.py`, `backend/app/presentation/api_v1/projects.py`
- **Sanitize & Auth:** `backend/app/infrastructure/security/{sanitizer,auth}.py`
- **Queue:** `backend/app/infrastructure/queue/task_queue.py`
- **Plan & Deliberation:** `backend/app/use_cases/{plan_generator,deliberation,morning_digest,autonomous_decision}.py`
- **Patch & Gates:** `backend/app/use_cases/{patch_generator,patch_gates}.py`, `backend/app/infrastructure/ai/{ast_verifier,sandbox_runner,qa_reviewer,policy_gate,safety_guard}.py`
- **Watchdog & KPI:** `backend/app/use_cases/{post_deploy_watchdog,kpi_service,episodic_memory_recorder}.py`
- **UI:** `frontend/src/components/{PlanViewer,CriticalAnalysisPanels,TeamDiscussion,MorningDigestModal,ActionControls,DiffViewer,RCAPanel,KPIModal,Header,Sidebar,LoginGate}.tsx`
