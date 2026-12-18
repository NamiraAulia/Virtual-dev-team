# Materi Presentasi: Monthly Review — Naik Level (Desember 2026)
## *From Quality Engineering to Contract-Driven Architecture & Production-Grade AI Systems*

> **Periode:** 27 November – 18 Desember 2026  
> **Cakupan:** **Sisi Pekerjaan** (`mkm-web`) + **Sisi Pengembangan Diri** (`Virtual-dev-team`)

---

## Slide 1: Cover — Monthly Review (Naik Level)

### **Monthly Review: From Quality Engineering to Contract-Driven Architecture & Production-Grade AI Systems**
**27 November – 18 Desember 2026**  
*Sisi Pekerjaan (`mkm-web`) & Sisi Pengembangan Diri (`Virtual-dev-team`)*

> **Catatan Presenter:**  
> Buka dengan menegaskan kesinambungan dari bulan lalu (28 Okt – 26 Nov): di sisi pekerjaan kita memperluas *automated testing* dan menjaga kontrak kode agar *zero-drift*, sementara di sisi pengembangan diri kita mewujudkan riset *AI Agent* & *Critical Thinking* menjadi sistem produksi nyata.

---

## Slide 2: Executive Summary (Highlights 1 Bulan)

1. **Sisi Pekerjaan — Skala Quality Engineering & Contract Guard:**  
   Menutup target `ReturnGoods` (**28/28 passed**) dan menambah **133 test baru** di 4 modul + kontrak, sehingga total cakupan mencapai **12/16 modul** (**352/352 tests passed**, `tsc` **0 errors**), serta mendeteksi dini **10 API & 3 RBAC drift** lewat *Live Contract Drift Detection*.
2. **Sisi Pekerjaan — Delivery & Audit Lintas-Tim:**  
   Menyelesaikan fitur *Approval History* e-DN (`#45793` & `#45794`), audit keamanan frontend (Zustand DevTools & Security Headers), dan isolasi *root cause* bug backend `PUT /Role` v2.3 di PRD.
3. **Sisi Pengembangan Diri — Virtual Dev Team (Level 4 & 5):**  
   Membangun sistem *Plan-First Multi-Role AI* (PM, Dev, QA) lengkap dengan **Mode 1 `analysis_only` (*Critical Thinking Partner*)**, **5-Layer Deterministic Gates**, **2-Way Discord**, dan **186/186 backend unit tests passed**.

> **Catatan Presenter:**  
> Soroti bahwa kedua sisi saling menguatkan: disiplin *contract parity* & *unit testing* di pekerjaan langsung menginspirasi arsitektur *gatekeeper* deterministik di proyek AI.

---

## Slide 3: Jembatan Progres (Bulan Kemarin vs Bulan Ini)

| Dimensi | Bulan Kemarin (28 Okt – 26 Nov) | Bulan Ini — Naik Level (27 Nov – 18 Des) |
| :--- | :--- | :--- |
| **Cakupan Test (`mkm-web`)** | 7 modul inti (`ReturnGoods` 90%) | **12/16 modul** (**352/352 tests passed**; `ReturnGoods` **100%**, +`FinishGoods`, `DTS`, `PlanDTS`, `Setting`) |
| **Kontrak & Arsitektur** | Dokumentasi kontrak & *Decision Matrix* manual | **Live Contract Drift Detection** (`contractParity.test.ts` 11/11 passed; deteksi 10 API & 3 RBAC drift) |
| **Riset AI Agent** | Riset konseptual Level 1–5 + *golden fixtures* | Sistem nyata **Virtual Dev Team** (Multi-Role PM/Dev/QA, 5-Layer Gates, Autonomous Org, 2-Way Discord) |
| **Critical Thinking** | Rencana pengembangan diri di slide penutup | Diwujudkan menjadi **Mode 1 `analysis_only`** (5 Pilar + *Weighted Decision Matrix* deterministik) |

> **Catatan Presenter:**  
> Slide ini langsung menjawab pertanyaan "apa bedanya bulan ini dengan bulan lalu?" dengan angka dan bukti konkret di kedua sisi.

---

## SISI PEKERJAAN (`mkm-web`)

---

## Slide 4: Sisi Pekerjaan — Capaian Goals & *Production Delivery*

### **1. Penuntasan Goals Bulan Lalu**
- **`ReturnGoods` 100% Selesai:** `28/28` test cases passed (`fb0c895`, 26 Nov 2026).
- **Ekspansi Cakupan Modul (7 $\rightarrow$ 12 dari 16 Modul):**
  - `FinishGoods`: **27 tests** | `DTS`: **16 tests** | `PlanDTS`: **24 tests** | `Setting`: **55 tests** (`ParameterConfig` 13, `ProfileSetting` 5, `RoleSetting` 17, `UserSetting` 20) | `contracts`: **11 tests**.
  - **Total Penambahan Periode Ini:** **+133 tests** (Total keseluruhan: **16/16 test files**, **352/352 passed**, `npx tsc --noEmit` **0 errors**).

### **2. Production Delivery (`#45793` & `#45794`)**
- *Change Wording Approval Data on Detail E-DN - Stamping and Engine* ([DetailsComponent.tsx](file:///Users/it-gaadmin/Downloads/Namira/Project/mkm-web/src/modules/EDeliveryNote/Component/DetailsComponent.tsx), merged ke `main-dev`).
- **Dampak Bisnis:** Membedakan label *Approval History* antara **Sender** (`processState` 2–6: `Approval Time`, `Name`, `Remarks`) dan **Recipient** (`processState` 7–8: `Account Name`, `Received Time`, `Name`) dalam 1 komponen bersama untuk mempermudah audit penerimaan barang.

> **Catatan Presenter:**  
> Meski belum ada tag rilis baru setelah `v2.3.2` (10 Nov), pengiriman fitur `#45793` & `#45794` dan penambahan 133 unit test memperkokoh stabilitas sebelum rilis berikutnya.

---

## Slide 5: Sisi Pekerjaan — Riset Arsitektur & *Live Contract Drift Detection*

1. **Live Contract Drift Detection (`contractParity.test.ts` — 11/11 Passed):**
   - Menambahkan 3 guard otomatis tanpa mengubah kode produksi: *Live API Export Parity*, *Live RBAC Code Scan*, dan *Incident #45410 Guard Parity*.
   - **Temuan Nyata:** Pada eksekusi pertama langsung mendeteksi **10 nama fungsi API** dan **3 kode RBAC (`sec-use`, `sec-rol`, `sec-prm`)** yang tidak sinkron antara `src/` dan `.agents/contracts/`, lalu langsung diselaraskan di `api-registry.md` & `rbac-matrix.md`.
2. **Audit Keamanan Frontend (Rekomendasi Resmi, File Core Aman):**
   - Mengidentifikasi `src/store/index.ts` (Zustand `devtools` belum dibatasi `NODE_ENV !== "production"`) dan `next.config.js` (belum ada konfigurasi *HTTP Security Headers*).
3. **Standarisasi Workflow (`.agents/`):**
   - Menambah skill `mkm-analysis-report`, `PBI_IMPACT_ANALYSIS_SAMPLE.md`, `PRESENTATION_NOTES.md`, dan `LESSONS_LEARNED.md`.

> **Catatan Presenter:**  
> Tekankan nilai bisnis dari *Live Contract Drift Detection*: dokumentasi kontrak tidak lagi basi karena langsung diuji terhadap kode sumber aktual.

---

## Slide 6: Sisi Pekerjaan — Kendala, Investigasi Lintas-Tim, & *Lessons Learned*

1. **Drift Kontrak API & RBAC:**  
   *Solusi:* Otomatisasi scan langsung ke `src/service/` dan `src/modules/` melalui `contractParity.test.ts`.
2. **Unhandled Exception Teardown (`CKDOrderContainer.test.tsx`):**  
   *Masalah:* 352/352 test pass, tetapi React 18 *workLoop* melempar `ReferenceError: window is not defined` saat teardown (exit code 1).  
   *Tindak Lanjut:* Perbaikan *async unmount/cleanup* agar CI hijau dengan exit code 0.
3. **Investigasi Bug PRD `PUT /Role` v2.3 (`NHibernate.SessionException: Session was already closed`):**  
   *Masalah:* Gagal *Save Changes* Edit Role `id: 125` di E2E/PRD (sementara di Dev `200 OK`).  
   *Solusi:* Audit `src/service/role.ts` & DevTools membuktikan payload/header FE sudah sesuai spec `#45228`, sehingga investigasi terarah tepat ke lifecycle `ISession` NHibernate di server Backend PRD.

> **Catatan Presenter:**  
> Poin #3 menunjukkan kemampuan *problem solving* & *debugging* lintas-layer: tidak menebak-nebak, melainkan membuktikan kontrak FE lewat audit kode dan DevTools.

---

## SISI PENGEMBANGAN DIRI (`Virtual-dev-team`)

---

## Slide 7: Sisi Pengembangan Diri — Visi & *Gap Analysis* AI Agent

**Mewujudkan Target Bulan Lalu:** *Eksplorasi AI Agent Berbasis Fundamental* & *Critical Thinking* $\rightarrow$ **Virtual Dev Team** (*"AI Mengusulkan, Manusia Memutuskan"*).

| Dimensi | Pendekatan AI Konvensional (*As-Is*) | Arsitektur Virtual Dev Team (*To-Be*) |
| :--- | :--- | :--- |
| **Filosofi Alur** | Masuk $\rightarrow$ Langsung Patch $\rightarrow$ PR | Masuk $\rightarrow$ Sanitasi $\rightarrow$ **Rencana 3 Opsi (A/B/C)** $\rightarrow$ **Manusia Memutuskan** $\rightarrow$ Patch |
| **Struktur Agent** | *Single-agent monolithic* (rawan bias) | **Multi-Role:** PM (triase), Dev (3 opsi), QA (risiko & tes) |
| **Token & Rate Limit** | 6–9 panggilan LLM/bug, baca 100 KB (**HTTP 429**) | `project_context.md`, *pre-fetching*, maks 3 putaran, *model tiering* |
| **Antrean & Keamanan** | `time.sleep()` sinkron & endpoint terbuka | *Prioritized Async TaskQueue* & Zero-Trust Auth (`DataSanitizer`, HMAC/Ed25519) |

> **Catatan Presenter:**  
> Jelaskan bahwa pendekatan "AI langsung bikin patch" sering gagal di dunia nyata; Virtual Dev Team membalik polanya menjadi *Plan-First* dengan pemisahan peran.

---

## Slide 8: Sisi Pengembangan Diri — Arsitektur *Multi-Role* & Alur *End-to-End*

```mermaid
flowchart TD
    A["1. Trigger Masuk<br/>(Sentry, GitHub, Discord, Repo Scanner, Manual)"] --> B["2. Security & Deduplication<br/>(HMAC / Ed25519 -> DataSanitizer -> Cek Duplikat)"]
    B --> C["3. Prioritized Async Queue<br/>(TaskQueue: High / Normal / Low)"]
    C --> D["4. Read-Only Exploration<br/>(project_context.md -> 3-level discovery -> max 3 rounds)"]
    D --> E["5. Standard Plan Ready<br/>(3 Opsi A/B/C + Dampak + Rekomendasi PM/Dev/QA)"]
    E -->|Mode 1: analysis_only| F["Hard Guard Anti-Patch<br/>5 Pilar Output -> Export .md / ADR"]
    E -->|Human-in-the-Loop| G["6. Owner Review<br/>(Dashboard / Morning Digest / Discord)"]
    G -->|Approve Opsi A/B/C| H["7. Patch & 5-Layer Gates<br/>(PatchGen -> AST -> Sandbox -> QA -> Policy -> Safety)"]
    H --> I["Draft PR / Auto-Merge + CI Self-Healing<br/>+ Post-Deploy Watchdog (Sentry 20 mnt)"]
```

- **Batas Keras Deliberation:** Rapat antar-role (PM, Dev, QA) dibatasi **maksimal 3 putaran** untuk mencegah ledakan token.

> **Catatan Presenter:**  
> Ajak audiens melihat bagaimana *read-only default* dan batas 3 putaran menjaga biaya sekaligus kualitas analisis.

---

## Slide 9: Deep Dive AI — Optimasi Token & *5-Layer Deterministic Gates*

**Efisiensi Biaya (\$2–\$12 USD/bulan/proyek & 0% Error HTTP 429):**
- *Model Tiering* (*Flash/Flash-Lite* untuk triase & *Morning Digest*; *Pro/Reasoning* untuk arsitektur & patch).
- *Context Ingestion* (`project_context.md`) + *3-level discovery* & *pre-fetching* memangkas panggilan LLM dari 3–4 putaran menjadi **1–2 putaran**.
- Python menghitung metrik *Morning Digest* secara deterministik; LLM hanya menulis 1 paragraf narasi.

**5-Layer Deterministic Gates Sebelum Kode Menyentuh Repo:**
1. **AST Verifier:** Validasi sintaks Python/JSON/TSX + *self-repair* (maks 2x).
2. **Sandbox Runner:** Unit test di workspace terisolasi + *self-repair* (maks 2x).
3. **QA Reviewer Gatekeeper:** Audit *Plan Alignment*, *Secret Scan*, & *Diff Hygiene*.
4. **Risk Policy Gate:** Klasifikasi deterministik (`auto_approve`, `human_review`, `blocked`).
5. **Safety Guard:** **Kill Switch 1-klik**, *circuit breaker* budget harian & token/task, serta deteksi loop.

> **Catatan Presenter:**  
> Sama seperti `contractParity.test.ts` di pekerjaan, di sini AI tidak pernah dipercaya mentah-mentah—setiap output wajib lolos 5 gerbang deterministik.

---

## Slide 10: Deep Dive AI — 3 Mode Operasional, Dashboard, & *2-Way Discord*

- **3 Mode Operasional per Proyek:**
  - **Mode 1 (`analysis_only` — *Critical Thinking Partner*):** *Hard guard* anti-patch; menghasilkan **5 Pilar** (Pertanyaan Kritis, Peta Alur Bisnis, *Blast Radius*, *Gap Analysis*, *Weighted Decision Matrix* deterministik + ekspor ADR).
  - **Mode 2 (`pr_only`):** Berhenti di Draft PR (`ai-auto/<id>`) dengan *hard cap* anti-auto-merge.
  - **Level 5 (`auto_merge`):** *CI Self-Healing*, *Auto-Merge*, dan *Post-Deploy Watchdog* (20 menit).
- **Frontend & UX Polish (`Virtual-dev-team`):**
  - Optimasi Vite 8/Rolldown (`codeSplitting` + `React.lazy()`) memangkas chunk utama dari `601 kB` $\rightarrow$ `123–228 kB` (`2.069` modul, `380ms`, `0` warning).
  - Hapus metrik statis palsu, tampilkan banner *fallback* transparan (`is_fallback`), dwibahasa (`id`/`en`), dan `LoginGate` Supabase JWT.
- **2-Way Discord Interactions:** Slash commands (`/chat`, `/meeting`, `/approve`, `/revisi`, `/tanya`, `/scan`), tombol approve/reject, dan *Morning Digest* pukul **08.00 WIB**.

> **Catatan Presenter:**  
> Tunjukkan bahwa riset optimasi frontend dan keamanan juga langsung diterapkan di UI Virtual Dev Team.

---

## Slide 11: *Lessons Learned* Gabungan (Pekerjaan & Pengembangan Diri)

1. **Kontrak & Sanitasi Harus di Hulu:**  
   Di `mkm-web`, *Contract Drift* dicegah dengan scan langsung ke kode sumber; di `Virtual-dev-team`, kebocoran secret dicegah dengan `DataSanitizer` di layer ingest.
2. **Isolasi Masalah Berdasarkan Bukti:**  
   Audit payload & DevTools memisahkan bug Backend (`PUT /Role` NHibernate) dari FE; transparansi `is_fallback` & metrik jujur mencegah bias evaluasi AI.
3. **Kendala Teknis Spesifik Runtime:**  
   - *Teardown test* React 18 (`window is not defined`) perlu cleanup async yang bersih.
   - Model reasoning (DeepSeek V4 Flash) butuh `max_tokens=8192` + *recovery* `reasoning_content`.
   - Webhook Discord memiliki batas timeout 3 detik $\rightarrow$ operasi AI wajib dijalankan sebagai *background task* setelah verifikasi Ed25519.

> **Catatan Presenter:**  
> Gabungan pelajaran ini menunjukkan kematangan engineering baik di aplikasi produksi perusahaan maupun di sistem AI.

---

## Slide 12: Verifikasi, KPI, & Rencana Bulan Depan (Januari 2027)

### **Bukti Verifikasi Per 18 Desember 2026**
- **Sisi Pekerjaan (`mkm-web`):** `352/352` Vitest test cases passed (16 files, cakupan **12/16 modul**), `tsc --noEmit` **0 errors**, `contractParity` **11/11 passed**.
- **Sisi Pengembangan Diri (`Virtual-dev-team`):** `186/186` backend unit tests passed (`1.484s`), frontend build **2.069 modul (`380ms`, 0 warning `> 500 kB`)**, dan *live dogfooding* Mode 1 terverifikasi dengan Gemini Flash.

### **Rencana Kerja Januari 2027**
- **Sisi Pekerjaan:**
  1. Menutup gap **4 modul tersisa** (`Dashboard`, `Inventory`, `InventoryStatus`, `MasterData`) menuju cakupan **16/16 (100%)**.
  2. Memperbaiki teardown `CKDOrderContainer.test.tsx` (exit code 0) & merge `main-vitest` + `contracts/` ke branch utama.
  3. Mengajukan tiket hardening Zustand DevTools (`src/store/index.ts`), HTTP Security Headers (`next.config.js`), dan verifikasi fix Backend `PUT /Role` v2.3 di PRD.
- **Sisi Pengembangan Diri:**
  1. Migrasi SQL `projects` & `agent_states` di Supabase produksi + uji *live* Mode 2 (`pr_only`) & 2-Way Discord.
  2. Kalibrasi metrik KPI Fase 5 (Acceptance Rate $\ge 80\%$, Turnaround $\le 10$ menit) & *Continuous Episodic Memory*.
