# Product Requirement Document (PRD) & Analisis Penyimpangan
## Virtual Dev Team: Re-alignment & Execution Blueprint

**Versi Dokumen:** 2.0 (Disusun Berdasarkan Draf Perencanaan 19 November 2026)  
**Status:** Draf Final untuk Implementasi  
**Filosofi Utama:** *AI mengusulkan, manusia memutuskan.*

---

## 1. Analisis Penyimpangan (Gap Analysis)

Berdasarkan analisis komparatif antara dokumen acuan (*Virtual Dev Team: Tujuan, Alur, dan Rencana*) dan implementasi riil pada repositori saat ini (`Virtual-dev-team`), ditemukan beberapa deviasi fundamental dalam arsitektur, fokus produk, dan alur operasional:

### 1.1 Matriks Penyimpangan (Current State vs Target State)

| Dimensi | Kondisi Repositori Saat Ini (As-Is) | Tujuan Sebenarnya / Dokumen (To-Be) | Tingkat Penyimpangan |
| :--- | :--- | :--- | :--- |
| **Filosofi & Alur Utama** | Masuk $\rightarrow$ Langsung bikin Patch $\rightarrow$ Buat PR. Sistem berperilaku sebagai *autonomous bug patcher* instan. | Masuk $\rightarrow$ Sanitasi $\rightarrow$ Rangkum $\rightarrow$ **Buat Rencana (3 Opsi + Dampak + Risiko)** $\rightarrow$ **Manusia Memutuskan** $\rightarrow$ (Opsional) Patch. | **Kritikal** (Melanggar prinsip *rencana sebelum kode*) |
| **Struktur Agent** | Single-agent monolithic (1 agent Gemini menangani baca file, diagnosa akar masalah, dan penulisan patch diff sekaligus). | **Multi-Role Team Terpisah**: <br>• **PM**: Triase masukan, cek duplikat, prioritasi, laporan pagi.<br>• **Developer**: Eksplorasi & 3 opsi solusi arsitektural.<br>• **QA**: Penilaian risiko regresi & saran skenario tes. | **Kritikal** (Beban peran bercampur, rawan halusinasi dan bias solusi tunggal) |
| **Sumber Masukan (Triggers)** | Terbatas pada webhook Sentry dan task manual via REST endpoint. | Integrasi menyeluruh untuk proyek sampingan: **GitHub Issues baru**, **permintaan klien** (masuk via issue/tugas), dan **error Sentry**. | **Sedang** |
| **Konsumsi Token & Kecepatan** | Boros token (6–9 panggilan Gemini per bug, baca file s.d. 100 KB, re-send full chat history). Sering terkena **HTTP 429 Rate Limit**. | **Hemat dan Terukur**: Injeksi file konteks proyek (`project_context.md`) di awal, batas maks 3 putaran tool, baca cuplikan kode terarah, model bertingkat (Flash-Lite / Flash). | **Kritikal** (Menyebabkan kegagalan operasional di free tier) |
| **Antrean & Eksekusi** | Single in-memory worker berurutan dengan `time.sleep()` sinkron yang membekukan proses server saat limit 429; hilang saat restart. | Antrean berprioritas (*prioritized queue*), asinkron, non-blocking, persisten, dan tahan restart. | **Tinggi** |
| **Keamanan & Tata Kelola** | Endpoint API tanpa autentikasi, Webhook Sentry tanpa verifikasi signature HMAC, CORS wildcard `*`, Sentry DSN hardcoded. | Zero-Trust Minimal Perimeter: Autentikasi endpoint (API key / Bearer), verifikasi signature webhook, CORS ketat, fine-grained GitHub token. | **Kritikal** |
| **Interaksi Pengguna** | Hanya Web Dashboard pasif; tidak ada kanal komunikasi dua arah atau ringkasan berkala. | **Dukungan Chat Interaktif**: Chat per role, rapat singkat antar-role (maks 3 putaran), dan **Laporan Pagi (Morning Digest)** ke Telegram/Discord/Slack. | **Tinggi** |

---

## 2. Product Overview & Vision

### 2.1 Ringkasan Produk
**Virtual Dev Team** adalah sistem pendamping virtual berbasis AI yang bertindak sebagai tim pengembang terdedikasi untuk memantau, memelihara, dan menganalisis proyek-proyek sampingan (*side projects*) yang terbengkalai. 

Sistem ini tidak serta-merta mengubah kode secara liar, melainkan memberikan advokasi terstruktur: menganalisis setiap masalah/permintaan, menyusun 3 alternatif solusi beserta estimasi dampak dan risikonya, lalu menyerahkan keputusan akhir kepada pemilik proyek (*human-in-the-loop*).

### 2.2 Prinsip Desain Inti
1. **AI Mengusulkan, Manusia Memutuskan:** Tidak ada commit, patch, atau merge tanpa persetujuan eksplisit dari pemilik.
2. **Rencana Sebelum Kode:** Keluaran primer dari setiap masukan adalah dokumen rencana (*Standard Plan*), bukan kode patch.
3. **Workflow Dulu, Otonom Belakangan:** Menggunakan alur kerja deterministik dan terarah sebelum memberikan kebebasan otonom pada agent.
4. **Satu Role, Satu Tanggung Jawab:** Pemisahan tegas antara tugas PM, Developer, dan QA guna menghindari bias konfirmasi.
5. **Konteks Tertulis (Context Ingestion):** Arsitektur proyek dan konvensi didokumentasikan dalam berkas statis agar AI tidak berspekulasi liar.
6. **Token-Efficiency First:** Menghitung metrik dengan skrip Python biasa; LLM hanya digunakan untuk reasoning, sintesis, dan narasi.

### 2.3 Non-Goals (Batasan Ruang Lingkup)
- **Bukan Agent Otonom Penuh:** Tidak akan memodifikasi repositori atau deploy tanpa izin.
- **Bukan Kantor 3D Kompleks:** Antarmuka visual 3D adalah opsional/sekunder. Prioritas utama adalah keandalan alur logika dan kejelasan komunikasi.
- **Bukan Pengganti Human Review:** Penilaian AI dianggap sebagai hipotesis teknis yang tetap memerlukan validasi pemilik.
- **Bukan Pembangun Fitur Raksasa Sendirian:** Tugas difokuskan pada bug fixing, pemeliharaan dependensi, refactoring minor, dan implementasi fitur kecil-menengah yang terisolasi.

---

## 3. Struktur Role & Tanggung Jawab (Multi-Role Team)

| Role | Tanggung Jawab Utama | Wewenang (Boleh) | Batasan Ketat (Tidak Boleh) |
| :--- | :--- | :--- | :--- |
| **PM (Product Manager)** | • Membaca masukan (Issue/Sentry)<br>• Cek duplikasi issue/PR lama<br>• Menentukan level prioritas<br>• Mengompilasi Laporan Pagi harian | Membaca issue/PR, mengusulkan label, menyusun digest | Mengubah kode sumber, menutup issue secara mandiri |
| **Developer** | • Menelusuri arsitektur dan file relevan<br>• Merumuskan 3 alternatif solusi (A, B, C)<br>• Menganalisis dampak sistemik<br>• Membuat patch draft saat disetujui | Membaca repositori (read-only), membuat draft patch & branch baru | Melakukan direct commit ke main branch, merge PR |
| **QA (Quality Assurance)** | • Mengidentifikasi potensi regresi<br>• Menilai risiko keamanan & data<br>• Menyusun skenario pengujian unit/integrasi | Membaca repositori dan hasil test run/CI | Mengubah kode aplikasi |
| **Pemilik Proyek** | • Mengarahkan strategi<br>• Memilih opsi solusi<br>• Meminta revisi lewat diskusi per role<br>• Memberikan persetujuan akhir | Mengambil semua keputusan eksekutif & merge PR | N/A |

---

## 4. Alur Kerja Standar (System Workflow)

### 4.1 State Machine Lifecycle Tugas
Alur tugas ditata ulang secara terstruktur:
`masuk` $\rightarrow$ `sanitasi` $\rightarrow$ `dirangkum (PM)` $\rightarrow$ `rencana_siap (Dev 3 opsi + QA)` $\rightarrow$ `menunggu_keputusan` $\rightarrow$ `disetujui / revisi / ditolak` $\rightarrow$ (opsional) `patch_siap` $\rightarrow$ `PR_draft` $\rightarrow$ `selesai`.

### 4.2 Standar Format Dokumen Rencana (Standard Plan Output)
Setiap rencana yang dihasilkan ke pemilik **wajib** mengikuti struktur JSON/Markdown 7-elemen berikut:
1. **Ringkasan Masalah:** Deskripsi lugas mengenai akar gejala dan urgensinya.
2. **Keterbatasan Konteks (*Knowns vs Unknowns*):**
   - Apa yang dipastikan diketahui oleh tim virtual.
   - Apa yang *tidak* diketahui atau memerlukan konfirmasi dari pemilik.
3. **Komparasi 3 Opsi Penyelesaian:**
   - **Opsi A (Solusi Cepat/Minimal):** Usaha rendah, risiko rendah, perubahan lokal.
   - **Opsi B (Solusi Standar/Rekomendasi):** Keseimbangan kualitas kode dan kompleksitas.
   - **Opsi C (Solusi Menyeluruh/Refactoring):** Memperbaiki akar penyebab mendalam, usaha lebih tinggi.
   *(Setiap opsi mencantumkan daftar file terdampak, estimasi baris perubahan, dan tingkat kompleksitas).*
4. **Matriks Analisis Dampak:**
   - Fungsionalitas (efek ke alur user lain).
   - Integritas data & skema database.
   - Performa & konsumsi resource.
   - Keamanan & sanitasi input.
5. **Rekomendasi Tim & Justifikasi:** Alasan logis mengapa opsi tertentu diprioritaskan.
6. **Saran Rencana Pengujian (QA Test Strategy):** Skenario unit test, integration test, atau verifikasi manual yang wajib dicoba.
7. **Pertanyaan Penegasan untuk Pemilik:** 1–3 pertanyaan krusial jika terdapat ambiguitas spesifikasi.

---

## 5. Fitur Interaksi & Komunikasi

### 5.1 Chat per Role & Rapat Antar-Role
- **Chat per Role:** Pemilik dapat memilih untuk bertanya langsung kepada PM, Dev, atau QA secara spesifik dengan konteks riwayat yang telah dipadatkan.
- **Ruang Rapat Singkat (Multi-Agent Deliberation):** 
  - Jika pemilik menginginkan diskusi antar-role, PM, Dev, dan QA dapat berdiskusi secara sekuensial.
  - **Batas Keras:** Maksimal 3 putaran dialog antar-agent untuk mencegah putaran token tanpa batas dan lonjakan biaya. Di akhir putaran ke-3, PM merangkum kesimpulan final untuk pemilik.

### 5.2 Laporan Pagi (Morning Digest)
- Diterbitkan otomatis setiap pagi (pukul 08.00 waktu lokal) melalui kanal komunikasi (Telegram/Discord/Slack/Email).
- **Arsitektur Hemat Token:**
  1. Skrip deterministik Python mengumpulkan data agregat dari database & GitHub (jumlah issue baru, tugas menunggu approval, PR draft menggantung, hit error Sentry 24 jam terakhir).
  2. LLM hanya menerima angka agregat dan menghasilkan 1 paragraf narasi singkat, *actionable insights*, dan prioritas hari itu.

---

## 6. Persyaratan Teknis & Optimasi Biaya/Token

### 6.1 Strategi Anti Rate Limit (Mitigasi HTTP 429) & Hemat Token
1. **Model Tiering Strategy:**
   - **Gemini 3.5 Flash-Lite / 3.8 Flash:** Digunakan untuk tahapan rutin (eksplorasi repo, sanitasi, triase PM, riset QA, dan ringkasan laporan pagi).
   - **Gemini 3.1 Pro:** Hanya dipanggil untuk sintesis akhir arsitektur opsi dan perumusan patch final ketika disetujui.
2. **Context Ingestion (`project_context.md`):**
   - File statis di root repositori proyek target yang merangkum arsitektur, teknologi, konvensi penamaan, dan daftar rute utama.
   - Menggantikan kebutuhan agent membaca puluhan berkas hanya untuk mengetahui kerangka dasar.
3. **Pembatasan Tool Calling:**
   - Batas eksplorasi diturunkan dari 5 putaran menjadi **maksimal 3 putaran**.
   - Agent dilarang membaca berkas utuh 100 KB; diwajibkan membaca irisan baris yang relevan (*chunked line range*).
4. **Queue Architecture:**
   - Mengganti antrean single-worker synchronous sleep dengan antrean asinkron (menggunakan database task Supabase / Redis / Celery / Background Task).
   - Backoff eksponensial non-blocking dengan jitter jika mendeteksi kode 429.

### 6.2 Matriks Keamanan Data (Security & Privacy)
- **Sanitasi Data:** Sanitizer menyaring API Keys, Auth Tokens, email personal, dan PII dari log error/issue sebelum dikirim ke prompt model AI.
- **Zero-Trust Endpoints:** Seluruh endpoint API manajemen tugas dan persetujuan dilindungi dengan API Key / Secret Token Header.
- **Webhook Signature Verification:** Verifikasi HMAC SHA256 pada webhook GitHub dan Sentry untuk mencegah request forgery.
- **Least-Privilege GitHub PAT:** Penggunaan fine-grained GitHub token dengan cakupan terbatas hanya pada repositori yang dipantau (Contents: Write untuk branch/PR, Issues: Read/Write).

---

## 7. Roadmap Implementasi Bertahap

- **Fase 0: Fondasi & Keamanan (Minggu 1)**
  - Mengamankan endpoint API dengan auth header & CORS ketat.
  - Verifikasi HMAC webhook Sentry/GitHub.
  - Template `project_context.md` dan dokumentasi arsitektur.
- **Fase 1: Hemat & Stabil (Minggu 2)**
  - Logging pemakaian token dan pelacakan biaya.
  - Membatasi tool calling maks 3 putaran dan chunk reading.
  - Mengganti single-worker sleep dengan async queue non-blocking.
- **Fase 2: Alur Rencana Terlebih Dahulu (Minggu 3–4)**
  - Refactoring lifecycle task: status `rencana_siap`.
  - Format output rencana standar 7-elemen dengan 3 opsi (A, B, C).
  - Integrasi pemicu GitHub Issues.
- **Fase 3: Multi-Role Team & Laporan Pagi (Minggu 5–6)**
  - Implementasi prompt spesifik untuk PM, Developer, dan QA.
  - Logika deliberasi rapat bergiliran (maks 3 putaran).
  - Skrip agregasi metrik dan penjadwalan Laporan Pagi ke kanal bot chat.
- **Fase 4: Antarmuka Visual & Interaktif (Setelah Fase 3 Terbukti)**
  - UI visual dashboard untuk komparasi 3 opsi & feed aktivitas tim.
- **Fase 5: Evaluasi & Kalibrasi Berkelanjutan**
  - Tinjau metrik persetujuan, akurasi rekomendasi, dan pengeluaran token API.

---

## 8. Metrik Keberhasilan (Success Metrics / KPIs)

1. **Acceptance Rate:** $\ge 80\%$ rencana disetujui oleh pemilik tanpa perombakan total.
2. **Turnaround Time:** Waktu dari issue/error masuk hingga ringkasan rencana tiba di chat pemilik $\le 10$ menit.
3. **Efisiensi API:** Maksimal 2–3 panggilan LLM per penyusunan rencana awal.
4. **Resiliensi Rate Limit:** Penurunan insiden error HTTP 429 hingga $0\%$ pada jam operasional standar.
5. **Zero Hallucination / Security Leak:** 0 kebocoran kredensial pelanggan atau API keys ke endpoint LLM eksternal.
6. **Cost Control:** Estimasi biaya operasional tetap berada di rentang \$2 – \$12 USD/bulan per proyek sampingan.

