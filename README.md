# AOGI.Build

**Autonomous AI Software Engineering Platform**

AOGI.Build mengubah instruksi pengguna menjadi proyek perangkat lunak yang direncanakan, dikembangkan, dijalankan, diuji, diperbaiki, dan dievaluasi melalui quality gate. Dashboard menampilkan event backend nyata; tidak ada progress bar atau agent simulasi.

> Status repositori ini: **MVP terintegrasi**. Provider AI dan Tavily memerlukan API key pengguna. Tanpa key, sistem tetap dapat menjalankan alur deterministik yang jujur dan diberi label `deterministic`; riset eksternal dilewati dan tidak ada sumber yang dikarang.

## Kemampuan yang tersedia

- FastAPI backend + dashboard web modern.
- SQLite persistent project memory: spesifikasi, task, event, riset, test, bug, usage provider, file history, checkpoint, dan artefak.
- Task graph dengan dependency, retry, iteration budget, token/monetary budget, pause/resume/cancel/stop/retry.
- Agent: Project Manager, Researcher, Architect, Developer, Integration, Code Reviewer, Testing Engineer, Debugging, Release Manager.
- Dua Developer task paralel dengan worktree terisolasi dan penggabungan file tanpa konflik.
- Provider adapter untuk Groq, OpenRouter, xKiro, Google Gemini, NVIDIA NIM, dan Cohere.
- Tavily Search, Extract, Crawl, dan Research.
- API key disimpan terenkripsi dengan Fernet; browser hanya menerima status dan key hint.
- Routing model per kapabilitas dan fallback berantai.
- Target adapter: Static Web, Streamlit + GitHub, React/Vite, Next.js, Flask, FastAPI.
- Eksekusi command dengan timeout, resource limit, environment bersih, process-group cleanup, dan pilihan backend Docker/bubblewrap.
- Testing nyata: unit/integration test yang dihasilkan, build verification, smoke test server, pemeriksaan fitur statis, UI/responsive static inspection, security review, dan regression loop.
- Quality gate berbasis bukti dan laporan rilis yang transparan.
- Download source ZIP dan preview aplikasi hasil generate.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python -m uvicorn aogx_build.main:app --host 0.0.0.0 --port 8000
```

Buka `http://localhost:8000`.

## Deploy dengan Streamlit

Repository ini menyediakan `app.py` di root sebagai **Streamlit console untuk AOGI.Build** dengan tampilan chat minimalis bertema gelap, bubble pengguna di kanan, dan jawaban AI tanpa bubble. File tersebut menjalankan modul AOGI.Build langsung di dalam proses Streamlit, sehingga tidak perlu menyiapkan URL API terpisah.

Jalankan secara lokal:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Kamu bisa mengobrol biasa seperti asisten AI. Jika pesan merupakan permintaan membuat aplikasi, AOGI.Build akan memulai workflow build dan menampilkan progresnya di chat. Target default adalah Static Web. Gunakan prefix `/streamlit`, `/flask`, `/fastapi`, `/react`, atau `/nextjs` untuk memilih target lain. Perintah `/status` menampilkan status proyek aktif dan `/help` menampilkan bantuan.

Kolom chat memiliki tombol **+** untuk memilih file atau gambar dan membuka kamera (tergantung perangkat), tombol pengaturan untuk memilih mode Otomatis, Chat, atau Build dan target build, serta mikrofon untuk dikte bahasa Indonesia. Dikte memakai Web Speech API browser dan membutuhkan dukungan browser serta izin mikrofon. Model AI tetap mengikuti konfigurasi provider dan route di server, bukan pilihan model per sesi.

Lampiran dibatasi 10 file dengan total 3 MB. File teks UTF-8 yang didukung diteruskan sebagai konteks, maksimal 20.000 karakter total; lampiran gambar ditampilkan di chat, tetapi gambar dan file nonteks belum dianalisis oleh backend. Lampiran berada di sesi chat dan bukan file proyek build. Tekan Enter untuk mengirim atau Shift+Enter untuk baris baru.

Untuk Streamlit Community Cloud:

1. Push branch yang berisi implementasi ini ke GitHub.
2. Buka [share.streamlit.io](https://share.streamlit.io), lalu pilih **Create app** / **Deploy a public app**.
3. Pilih repository dan branch yang sesuai.
4. Isi **Main file path** dengan `app.py`.
5. Pilih Python 3.11 atau 3.12, lalu klik **Deploy**.

### API key melalui Streamlit Secrets

Kamu tidak perlu memasukkan API key secara manual di aplikasi. Buka **App settings → Secrets** pada Streamlit Community Cloud, lalu tambahkan konfigurasi TOML berikut:

```toml
[providers.groq]
api_key = "ISI_GROQ_API_KEY"
chat_model = "openai/gpt-oss-120b"

[providers.gemini]
api_key = "ISI_GEMINI_API_KEY"

[providers.nvidia]
api_key = "ISI_NVIDIA_API_KEY"

[routes.chat]
provider = "groq"
model = "openai/gpt-oss-120b"

[routes.general]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.reasoning]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.coding]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.review]
provider = "gemini"
model = "gemini-2.0-flash"
```

Setelah menyimpan Secrets, restart app. AOGI.Build akan memuat API key dan routing secara otomatis. Chat biasa sekarang menggunakan route `chat` dengan provider **Groq** dan model default `openai/gpt-oss-120b`, dengan fallback `openai/gpt-oss-20b`. Model lama `llama-3.3-70b-versatile` sudah dihentikan Groq untuk paket free/developer dan akan otomatis diganti ketika aplikasi memuat Secrets. Jika `GROQ_API_KEY` tersedia tetapi route `chat` belum diisi, aplikasi akan otomatis membuat route chat Groq. Format alternatif yang juga didukung adalah `GEMINI_API_KEY`, `NVIDIA_API_KEY`, atau `AOGI_GEMINI_API_KEY` sebagai key flat di Secrets.

Contoh lengkap tersedia di `.streamlit/secrets.toml.example`. Jangan commit file `secrets.toml` ke GitHub.

Batasan Streamlit Community Cloud:

- Filesystem bersifat sementara, sehingga database dan workspace dapat hilang saat app restart.
- Fitur yang menjalankan kode generated membutuhkan sandbox seperti Docker/bubblewrap. Hosting Streamlit sederhana mungkin hanya dapat menjalankan UI tanpa isolasi penuh.
- Jangan expose aplikasi publik tanpa autentikasi karena API key provider disimpan di backend.
- Untuk penggunaan produksi, deploy FastAPI sebagai web service dengan persistent disk dan sandbox penuh.

### Konfigurasi provider

1. Buka **Providers**.
2. Masukkan API key pada provider yang tersedia.
3. Klik **Test koneksi**, lalu **Muat model**.
4. Pada **Capability routing**, pilih provider dan model resmi untuk `reasoning`, `coding`, `review`, dan kapabilitas lain.
5. Tambahkan fallback bila diinginkan.

API key tidak dikirim kembali ke browser. Jangan commit `.env`, database, atau file key enkripsi.

### Sandbox

Backend dipilih otomatis dengan prioritas:

1. Docker
2. bubblewrap
3. Linux rootless namespaces (`unshare`) bila tersedia
4. `restricted-local` hanya untuk pengembangan dan hanya jika opt-in

Backend `linux-namespaces` menyediakan chroot minimal, `/usr` read-only, workspace read-write, PID namespace, network namespace untuk test/build, pencegahan eskalasi capability, dan relay HTTP loopback untuk smoke test. Backend ini tetap memerlukan cgroup dan quota disk tingkat host untuk penggunaan produksi.

`restricted-local` membatasi CPU/RAM/file descriptor/waktu dan membersihkan environment, tetapi **bukan security boundary** untuk kode tidak tepercaya. Default `AOGI_ALLOW_LOCAL_SANDBOX=0`; bila tidak ada backend isolasi, AOGI menolak menjalankan kode generated.

## Alur autonomous run

1. Project Manager membuat spesifikasi dan acceptance criteria.
2. Researcher memakai Tavily bila dikonfigurasi.
3. Architect menyusun arsitektur berdasarkan target adapter.
4. Developer menghasilkan aplikasi dan dokumentasi secara paralel.
5. Integration menggabungkan file dari worktree.
6. Code Reviewer memeriksa statis dan, bila tersedia, menggunakan model berbeda dari penulis.
7. Testing Engineer memasang dependensi, menjalankan test/build, dan menyalakan aplikasi untuk smoke test.
8. Debugging menerapkan patch terarah bila ada kegagalan.
9. Regression testing dan review diulang sesuai iteration budget.
10. Release Manager mengevaluasi quality gate dan membuat README, deployment guide, test report, bug report, serta release report.

Proses berhenti dengan status `needs_attention`, `budget_exceeded`, `failed`, `cancelled`, atau `stopped` bila quality gate belum terpenuhi. AOGI tidak mengklaim aplikasi sempurna atau bebas bug.

## API utama

- `GET /api/health`
- `GET/POST /api/projects`
- `POST /api/projects/{id}/{start,pause,resume,cancel,stop,retry}`
- `GET /api/projects/{id}/events/stream`
- `GET /api/projects/{id}/{tasks,research,tests,bugs,files,release}`
- `GET /api/projects/{id}/files/content?path=...`
- `GET /api/projects/{id}/download`
- `GET/PUT /api/providers`
- `GET /api/providers/{provider}/models`
- `PUT /api/providers/config/routes`
- `GET /api/providers/usage`
- `POST /api/tavily/{search,extract,crawl,research}`
- `GET /api/projects/{project_id}/provider-usage`

Dokumentasi interaktif: `/docs`.

## Pengujian platform

```bash
pytest
python -m compileall -q aogx_build
node --check aogx_build/static/app.js
```

Test platform mencakup API, persistence, keamanan path, provider routing dengan mock transport, task generation, sandbox, dan satu alur end-to-end deterministik yang benar-benar menjalankan generated app.

## Batasan yang diketahui

- Belum ada autentikasi multi-user. Jangan expose langsung ke internet tanpa reverse proxy dan autentikasi.
- Preview dan eksekusi generated app berjalan lokal pada host AOGI; Docker direkomendasikan untuk isolasi penuh.
- Browser E2E visual belum tersedia di lingkungan tanpa browser. UI saat ini diverifikasi melalui static inspection dan test aplikasi; dashboard tidak menyembunyikan keterbatasan ini.
- Model capability tidak diasumsikan seragam. Pengguna harus memilih model dari katalog resmi dan mengonfigurasi routing.
- Push GitHub dan deployment tidak dilakukan tanpa persetujuan eksplisit.
- Generator deterministik adalah fallback transparan, bukan klaim bahwa model AI telah digunakan.

## Dokumentasi

- [Arsitektur](docs/ARCHITECTURE.md)
- [Keamanan & sandbox](docs/SECURITY.md)
- [Provider & referensi API resmi](docs/PROVIDERS.md)
- [Status implementasi](docs/IMPLEMENTATION_STATUS.md)
