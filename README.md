# AOGI.Build

**Autonomous AI Software Engineering Platform**

AOGI.Build mengubah instruksi pengguna menjadi proyek perangkat lunak yang direncanakan, dikembangkan, dianalisis mendalam, diperbaiki, dan dievaluasi melalui quality gate. Aplikasi hasil build **tidak pernah dijalankan oleh sistem**; semua bukti berasal dari analisis kode dan pengguna tetap menjadi pemeriksa akhir. Dashboard menampilkan event backend nyata; tidak ada progress bar atau agent simulasi.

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
- Analisis kode tanpa eksekusi: syntax Python (AST), validitas JSON, integritas struktur file, keseimbangan kurung JS/CSS, pemeriksaan fitur statis, UI/responsive static inspection, dan security review statis.
- Analisis mendalam oleh model AI: kode dibaca per fungsi, alur data dilogika, dan error/bug potensial diprediksi sebelum pengguna menjalankannya.
- Loop perbaikan: temuan blocking (critical/high) menjadi bug, lalu debugging → analisis ulang → review diulang sesuai iteration budget sampai tidak ada temuan blocking.
- Quality gate berbasis bukti analisis dan laporan rilis yang transparan, termasuk catatan bahwa verifikasi runtime manual oleh pengguna tetap diperlukan.
- Download source ZIP; pengguna yang menjalankan dan mengecek aplikasi hasil build.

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

Menu **Dashboard** di sidebar menampilkan landing page interaktif tentang aplikasi: deskripsi lengkap (apa itu AOGx Build, cara kerjanya, dan pembuatnya AOGI — Ampera Official Group Ind.), logo AOGx dengan efek garis glow yang berjalan mengikuti pola logo, gambar bertema AI, tombol **Get Started** yang mengarah ke halaman Agent, serta animasi scroll modern: scroll skew/velocity skew, pinned horizontal scroll pada bagian "Alur Kerja", parallax, scrub animation, scroll progress indicator, dan reveal on scroll. Halaman dirender dari `aogx_build/dashboard.py` + `aogx_build/dashboard_page.html` lewat `st.html(..., unsafe_allow_javascript=True)`.

Jalankan secara lokal:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Kamu bisa mengobrol biasa seperti asisten AI. Jika pesan merupakan permintaan membuat aplikasi, AOGI.Build akan memulai workflow build dan menampilkan progresnya di chat. Target default adalah Static Web. Gunakan prefix `/streamlit`, `/flask`, `/fastapi`, `/react`, atau `/nextjs` untuk memilih target lain. Perintah `/status` menampilkan status proyek aktif dan `/help` menampilkan bantuan.

Kolom chat memiliki tombol **+** untuk memilih file atau gambar dan membuka kamera (tergantung perangkat), tombol pengaturan untuk memilih mode Otomatis, Chat, atau Build dan target build, serta mikrofon untuk dikte bahasa Indonesia. Dikte memakai Web Speech API browser dan membutuhkan dukungan browser serta izin mikrofon. Model AI tetap mengikuti konfigurasi provider dan route di server, bukan pilihan model per sesi.

Lampiran dibatasi 10 file dengan total 3 MB. File teks UTF-8 yang didukung diteruskan sebagai konteks, maksimal 20.000 karakter total; lampiran gambar ditampilkan di chat, tetapi gambar dan file nonteks belum dianalisis oleh backend. Lampiran berada di sesi chat dan bukan file proyek build. Tekan Enter untuk mengirim atau Shift+Enter untuk baris baru.

Permintaan build melewati fase **Thinking** singkat, lalu kartu interaksi muncul sebagai panel melayang tepat di atas kolom chat input (bukan pesan di kolom chat): format aplikasi → teknologi → prioritas fitur → penyimpanan data → kebutuhan tambahan. Logo dan judul layar awal disembunyikan selama fase thinking, setiap kartu baru dianimasikan dari balik kolom input, dan kartu yang dijawab rontok menjadi butiran debu sebelum kartu berikutnya naik. Kartu terakhir menutup wizard dan build langsung dimulai.

Untuk Streamlit Community Cloud:

1. Push branch yang berisi implementasi ini ke GitHub.
2. Buka [share.streamlit.io](https://share.streamlit.io), lalu pilih **Create app** / **Deploy a public app**.
3. Pilih repository dan branch yang sesuai.
4. Isi **Main file path** dengan `app.py`.
5. Pilih Python 3.11 atau 3.12, lalu klik **Deploy**.

### API key melalui Streamlit Secrets

Kamu tidak perlu memasukkan API key secara manual di aplikasi. Buka **App settings → Secrets** pada Streamlit Community Cloud, lalu cukup isi API key-nya:

```toml
GEMINI_API_KEY = "ISI_GEMINI_API_KEY"
GROQ_API_KEY = "ISI_GROQ_API_KEY"
OPENROUTER_API_KEY = "ISI_OPENROUTER_API_KEY"
COHERE_API_KEY = "ISI_COHERE_API_KEY"
TAVILY_API_KEY = "ISI_TAVILY_API_KEY"
```

Begitu key terbaca, aplikasi otomatis membuat route untuk seluruh kemampuan build: `reasoning`, `coding`, `review`, `chat`, `general`, dan `vision` (Gemini → Groq → OpenRouter → Cohere sebagai fallback). Jadi build benar-benar ditulis model, bukan template deterministik, tanpa perlu menulis tabel `[routes]`. Key juga boleh ditulis dalam bentuk `[providers.gemini] api_key = "…"`, `[gemini] api_key = "…"`, `GEMINI_KEY`, atau `AOGI_GEMINI_API_KEY`; `OPEN_ROUTER_API_KEY` juga dikenali.

Provider tanpa model default (`xkiro`, `nvidia`) perlu menyebut modelnya sendiri, misalnya `XKIRO_API_KEY` + `XKIRO_MODEL`. Model default tiap provider bisa dipaksa lewat `GEMINI_MODEL`, `GROQ_MODEL`, `OPENROUTER_MODEL`, atau `COHERE_MODEL`. Kalau nama model default ternyata sudah dipensiunkan provider, aplikasi mengambil model pengganti dari katalog provider secara otomatis.

Kalau salah satu provider menolak permintaan aplikasi (misalnya gateway yang memaksa `json_object` pada model yang tidak mendukung), keluarkan provider itu dari routing otomatis tanpa menghapus key-nya:

```toml
ROUTE_EXCLUDE = "xkiro"
```

Batas output tiap provider juga dijaga otomatis (Groq 7.000 token, Cohere 4.000, Gemini 8.192, OpenRouter 16.000, xKiro/NVIDIA 8.000) dan permintaan akan diulang dengan jumlah token lebih kecil bila provider menolak karena batas output.

Routing manual tetap didukung dan menang atas routing otomatis:

```toml
[routes.coding]
provider = "gemini"
model = "gemini-2.5-pro"
```

Status yang sedang aktif bisa dilihat di `/api/health` (`routes`, `build_routes_ready`) dan pada catatan build di aplikasi ("AI aktif — kode ditulis model (coding: …)"). Model tiap task juga dicatat di tabel `provider_usage`.

Contoh lengkap tersedia di `.streamlit/secrets.toml.example`. Jangan commit file `secrets.toml` ke GitHub.

Batasan Streamlit Community Cloud:

- Filesystem bersifat sementara, sehingga database dan workspace dapat hilang saat app restart.
- AOGI tidak pernah menjalankan aplikasi hasil build, jadi tidak memerlukan sandbox; pengguna mengunduh source ZIP dan menjalankannya sendiri untuk verifikasi.
- Jangan expose aplikasi publik tanpa autentikasi karena API key provider disimpan di backend.
- Untuk penggunaan produksi, deploy FastAPI sebagai web service dengan persistent disk.

### Menautkan repositori GitHub / GitLab

Di samping ikon pengaturan pada kolom chat ada **ikon tautan**. Saat ditekan, kontrol **Connections** (logo SVG GitHub + toggle, lalu GitLab + toggle) muncul berurutan dari bawah pada satu baris toolbar yang sama, tanpa panel besar di atas input. Logo berukuran 19 px, kartu setinggi 34 px, dan toggle 28 × 16 px. Klik ikon lagi, tekan Escape, atau klik area pesan untuk menutup. Animasi dinonaktifkan jika sistem memakai *reduced motion*. Pada layar sempit, mikrofon disembunyikan sementara saat Connections terbuka agar tombol kirim tetap muat.

**Alur normal (tanpa menempel token):**
1. Nyalakan toggle **GitHub** atau **GitLab** → tab baru disiapkan langsung dari klik pengguna, lalu diarahkan ke halaman otorisasi resmi provider. **Jangan tutup tab chat asal.** Jika pop-up diblokir, klik **Lanjutkan ke GitHub/GitLab** pada pemberitahuan yang terlihat di bawah input; tombol **Batalkan** menghapus percobaan OAuth.
2. Setujui akses (GitHub: `repo read:user`; GitLab: `api read_user`).
3. Provider mengembalikan `?code=…&state=…` ke tab otorisasi. Composer meneruskan callback lewat `postMessage` ke tab asal dengan pemeriksaan origin, jendela sumber, dan state. Jika browser/provider memutus `window.opener` (COOP/noopener), jalur cadangannya memakai `BroadcastChannel` same-origin dengan nama channel berdasarkan state acak per percobaan. Kode ditukar di server **sesi asal** memakai `client_secret` dan PKCE S256; state diperiksa lagi di server. Tab OAuth ditutup setelah hasil diproses, akun dan daftar repo tampil di tab chat. Token, client secret, dan PKCE verifier tidak masuk ke props browser. Pengiriman menunggu acknowledgment dan dicoba ulang maksimal 12 kali. Jika sesi asal tidak merespons, muncul **Coba hubungkan kembali** dan instruksi membuka tab asal pada browser/domain yang sama. Jika sesi asal sudah hilang karena ditutup/refreshed, mulai OAuth baru; callback tanpa state yang cocok tetap ditolak. Kode callback hanya dikirim melalui pesan browser, tidak disimpan ke localStorage/disk.
4. Matikan toggle yang aktif untuk memutus koneksi. Setelah terhubung, togglenya menyala dan di atas kolom chat muncul pemilih **repo** + **branch sumber**. Saat build dimulai, AOGI membuat branch kerja `aogi/<nama>-<mmdd-hhmm>` dan menampilkannya.

**Tampilan konteks repo/branch:** sebelum chat, header input memuat dua dropdown lebar (repo dan branch sumber), ikon gerigi pengaturan repositori, dan tombol × untuk menghapus pilihan tanpa memutus akun. Daftar pilihan terbuka tepat di bawah header, bukan panel besar di atas kolom chat. Setelah chat dimulai, header menjadi breadcrumb ringkas (logo layanan, nama repo, branch aktif); setelah build membuat branch `aogi/...`, branch kerja tersebut ditampilkan menggantikan pemilih branch sumber. Nama panjang dipotong visual, tetapi nama lengkap tetap tersedia sebagai tooltip. Tidak ada tombol PR/statistik diff tiruan.

**Autentikasi API GitLab:** access token hasil OAuth dikirim melalui header `Authorization: Bearer …`, bukan `PRIVATE-TOKEN`. Jalur PAT manual memakai Bearer yang sama. Header ini digunakan untuk membaca akun/proyek/branch dan membuat branch lewat REST API. Pesan 401 meminta koneksi ulang; pesan 403 mengarahkan pemeriksaan scope `api` dan izin tulis akun. Scope Git-over-HTTP `read_repository`/`write_repository` bukan pengganti scope `api` untuk membuat branch via REST API.

**Menu gerigi repo:** berisi **Manage repositories** (buka daftar repo, pilih repo, atau refresh daftar melalui API provider) dan **Disconnect** (putuskan akun). Menu ini terpisah dari pengaturan chat/build pada toolbar bawah. Tab, panah atas/bawah, Home/End, dan Escape dapat dipakai untuk navigasi keyboard. Status koneksi berhasil diringkas ke tooltip agar header tetap bersih; pesan gagal tetap terlihat.

**Loading authorize:** tab tunggu dan halaman callback menggunakan logo AOGx besar yang diam di tengah layar gelap, dengan glow putih yang menyapu dari kiri ke kanan pada logo (bukan bolak-balik). Tulisan **Menghubungkan....** tampil selama jeda minimal **5 detik** sebelum tab diarahkan ke provider; waktu menyiapkan URL di server ikut dihitung. Jeda memakai timer browser, tidak memblokir chat/server, dan dibatalkan jika pengguna menekan Batalkan. Aset logo dilayani lokal dari folder komponen. Animasi menghormati pengaturan *reduced motion*. Pesan timeout dan tombol retry tetap dapat digunakan pada tampilan loading ini; desain halaman provider GitHub/GitLab sendiri tidak diubah.

**Yang perlu disiapkan sekali oleh pemilik aplikasi** (OAuth app harus terdaftar di provider):
1. GitHub → *Settings → Developer settings → **OAuth Apps** → New OAuth App*. Isi *Homepage URL* dan *Authorization callback URL* dengan URL aplikasi, mis. `https://aogx-build.streamlit.app/` (harus persis, termasuk `/`).
2. GitLab → *Preferences → **Applications** → New application*. Redirect URI sama; centang scope `api` dan `read_user`.
3. Simpan kredensialnya di **Streamlit Secrets**:

```toml
GITHUB_CLIENT_ID = "Iv1.…"
GITHUB_CLIENT_SECRET = "…"
GITLAB_CLIENT_ID = "…"
GITLAB_CLIENT_SECRET = "…"
GITLAB_URL = "https://gitlab.com"        # opsional, untuk self-hosted
AOGI_APP_URL = "https://aogx-build.streamlit.app"   # paksa redirect URI bila Host header bukan domain publik
```

Redirect URI yang dipakai aplikasi ditampilkan pada dialog Connections (dari `AOGI_APP_URL`, atau header `Host`/`X-Forwarded-Proto`) — samakan persis dengan yang didaftarkan di provider. Kalau OAuth belum dikonfigurasi, toggle tampil nonaktif dan aplikasi menampilkan cara mengisinya.

**Cadangan: token manual.** Buka *Pakai token manual (cadangan)* di dialog yang sama — GitHub: PAT classic dengan scope `repo`; GitLab: scope `api`. Token (manual maupun OAuth) hanya tersimpan di memori sesi, tidak ditulis ke disk/DB, tidak dikirim ke model AI, dan ditampilkan tersamar (`••••1234`). Bisa juga disediakan lewat secrets `GITHUB_TOKEN`/`GITLAB_TOKEN`.

Kalau koneksi gagal, pesan menyebutkan penyebabnya (token/code ditolak, scope kurang, state tidak cocok, kuota API habis, repo/branch tidak ditemukan) tanpa menampilkan isi token. Pembuatan branch yang gagal tidak menggagalkan build.

### Konfigurasi provider

1. Buka **Providers**.
2. Masukkan API key pada provider yang tersedia.
3. Klik **Test koneksi**, lalu **Muat model**.
4. Pada **Capability routing**, pilih provider dan model resmi untuk `reasoning`, `coding`, `review`, dan kapabilitas lain.
5. Tambahkan fallback bila diinginkan.

API key tidak dikirim kembali ke browser. Jangan commit `.env`, database, atau file key enkripsi.

### Analisis tanpa eksekusi

AOGI tidak menjalankan, membangun, atau menyalakan aplikasi hasil build — tidak ada sandbox dan tidak ada preview server. Sebagai gantinya:

1. **Analisis statis deterministik** — syntax Python (AST), validitas JSON, file kosong, keseimbangan kurung JS/CSS (heuristik), viewport/responsive, dan marker fitur spesifikasi.
2. **Analisis mendalam oleh model AI** (bila route `review` dikonfigurasi) — seluruh kode dibaca per fungsi, alur data dilogika, dan error/bug potensial diprediksi dengan temuan berseverity (critical/high/medium/low).
3. **Loop perbaikan** — temuan critical/high menjadi bug; debugging menulis patch, lalu analisis ulang dan review diulang sampai tidak ada temuan blocking atau budget iterasi habis.
4. **Serah terima** — pengguna mengunduh source ZIP, menjalankan aplikasi sendiri di mesinnya, dan melakukan verifikasi akhir. Quality gate selalu mencatat bahwa verifikasi runtime manual masih diperlukan.

## Alur autonomous run

1. Project Manager membuat spesifikasi dan acceptance criteria.
2. Researcher memakai Tavily bila dikonfigurasi.
3. Architect menyusun arsitektur berdasarkan target adapter.
4. Developer menghasilkan aplikasi dan dokumentasi secara paralel.
5. Integration menggabungkan file dari worktree.
6. Code Reviewer memeriksa statis dan, bila tersedia, menggunakan model berbeda dari penulis.
7. Code Analyst menganalisis kode tanpa menjalankan aplikasi: pemeriksaan statis deterministik plus analisis mendalam oleh model AI yang memprediksi error dan bug.
8. Debugging menerapkan patch terarah bila ada temuan blocking. Temuan yang menunjuk berkas non-kode (dokumen seperti `docs/research.md`) ditandai `false_positive` dan diabaikan, bukan dipaksa dipatch.
9. Analisis ulang dan review diulang sesuai iteration budget sampai quality gate terpenuhi.
10. Release Manager mengevaluasi quality gate dan membuat README, deployment guide, analysis report, bug report, serta release report.

Temuan terbuka juga tampil langsung di bawah log build di halaman chat — blocking di atas, lengkap dengan severity, berkas:baris, dan penjelasan singkat. Tepat di bawahnya ada tombol unduh `BUG_REPORT.md` dan ZIP berkas hasil build, jadi temuan bisa diperiksa dan diperbaiki langsung dari chat.

Proses berhenti dengan status `needs_attention`, `budget_exceeded`, `failed`, `cancelled`, atau `stopped` bila quality gate belum terpenuhi. AOGI tidak mengklaim aplikasi sempurna atau bebas bug, dan tidak pernah mengklaim aplikasi sudah dijalankan — verifikasi runtime tetap tanggung jawab pengguna.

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

Test platform mencakup API, persistence, keamanan path, provider routing dengan mock transport, task generation, dan satu alur end-to-end deterministik yang mencapai quality gate berbasis analisis kode tanpa pernah menjalankan generated app.

## Batasan yang diketahui

- Belum ada autentikasi multi-user. Jangan expose langsung ke internet tanpa reverse proxy dan autentikasi.
- AOGI tidak pernah menjalankan aplikasi hasil build; hasil analisis kode bukan pengganti pengujian runtime. Pengguna mengunduh source ZIP dan memverifikasi sendiri.
- Browser E2E visual belum tersedia di lingkungan tanpa browser. UI hasil build diverifikasi melalui static inspection; dashboard tidak menyembunyikan keterbatasan ini.
- Model capability tidak diasumsikan seragam. Pengguna harus memilih model dari katalog resmi dan mengonfigurasi routing.
- Push GitHub dan deployment tidak dilakukan tanpa persetujuan eksplisit.
- Generator deterministik adalah fallback transparan, bukan klaim bahwa model AI telah digunakan.

## Dokumentasi

- [Arsitektur](docs/ARCHITECTURE.md)
- [Keamanan & analisis tanpa eksekusi](docs/SECURITY.md)
- [Provider & referensi API resmi](docs/PROVIDERS.md)
- [Status implementasi](docs/IMPLEMENTATION_STATUS.md)
