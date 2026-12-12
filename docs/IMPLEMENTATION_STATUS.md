# Status implementasi

## Terimplementasi dan terintegrasi

- [x] FastAPI app, dashboard, SQLite memory
- [x] Project intake, specification, acceptance criteria
- [x] Task graph, dependency, parallel developer worktree
- [x] Provider Manager, retry/backoff, fallback, usage
- [x] Enam adapter provider resmi
- [x] Tavily Search/Extract/Crawl/Research adapter
- [x] Agent spesialisasi dengan fungsi nyata
- [x] Enam target adapter dan generator aplikasi
- [x] Analisis kode tanpa eksekusi: syntax AST, validitas JSON, integritas struktur, keseimbangan kurung JS/CSS, UI/responsive static inspection, security review statis
- [x] Analisis mendalam oleh model AI (route `review`) dengan temuan berseverity tanpa klaim eksekusi
- [x] Debugging, repair loop (debugging → analisis ulang → review), quality gate berbasis analisis
- [x] Release reports, ZIP delivery, local Git preparation
- [x] Pause/resume/cancel/stop/retry controls

## Tidak digunakan lagi (dihapus)

- [x] Sandbox (Docker/bubblewrap/namespaces/restricted-local) — dihapus karena pipeline tidak pernah menjalankan kode generated
- [x] Preview server & endpoint preview — pengguna menjalankan aplikasi sendiri setelah unduh ZIP
- [x] Eksekusi install/test/build/smoke oleh Testing Engineer — diganti analisis kode murni

## Bukti verifikasi terakhir (10 Desember 2026)

- 111 automated tests lulus; Python `compileall`, JavaScript `node --check`, harness UI-kit (`node tests/js/kit_harness.js`, jsdom, 42 pemeriksaan), dan `git diff --check` bersih.
- Permintaan model tidak lagi ditolak karena batas output: setiap provider punya `max_output_tokens` (Groq 7.000, Cohere 4.000, Gemini 8.192, OpenRouter 16.000, xKiro/NVIDIA 8.000) dan manager memakai nilai terkecil, plus retry sekali dengan `max_tokens` separuh bila provider tetap membalas 400 "maximum output length". Kegagalan semua provider kini dilaporkan berbarengan (`Semua provider gagal untuk coding: … | …`) sehingga penyebabnya langsung kelihatan, bukan hanya provider terakhir. Prompt debugging juga difokuskan ke temuan blocking (maksimal 6) agar jawabannya tidak terpotong. `ROUTE_EXCLUDE` disediakan untuk mengeluarkan provider bermasalah dari routing otomatis.
- Patch debugging tidak lagi hilang karena JSON ketat: model menulis newline mentah di dalam `content` sehingga `json.loads` gagal ("Expecting ',' delimiter") dan seluruh patch dibuang → "Tidak ada patch otomatis yang aman" → `needs_attention`. `extract_json_lenient()` kini memperbaiki newline/control char mentah, menutup JSON yang terpotong, dan menandai hasil terpotong; patch terakhir yang terpotong diabaikan agar berkas tidak tertulis separuh. Prompt debugging juga membatasi 4 berkas dan meminta newline di-escape, `max_tokens` naik ke 16000. Toleransi yang sama dipakai reviewer dan analisis AI mendalam.
- Pemeriksa keamanan/analisis statis tidak lagi memindai dokumen: cakupannya hanya berkas kode aplikasi (`.py`, `.js`, `.jsx`, `.ts`, `.tsx`, `.html`) dan melewati `docs/`, semua `*.md`, `node_modules`, `.git`, `dist`, serta `__pycache__`. Deteksi eksekusi kode dinamis kini berbasis pemanggilan sungguhan — Python lewat `ast.Call` untuk `eval`/`exec`, JS/TS lewat pola `eval(`/`new Function(` setelah komentar dan string dibuang — jadi kata "eval()" di laporan riset, komentar, atau teks pesan tidak menjadi temuan. Temuan kembar (judul + berkas + baris sama) digabung jadi satu. Temuan yang lokasinya bukan berkas kode diturunkan ke `info`, sehingga tidak pernah blocking: Debugging menandainya `false_positive` lalu berhenti tanpa patch, loop perbaikan dilewati, dan quality gate hanya menggagalkan rilis karena temuan blocking nyata yang masih terbuka — temuan non-blocking tetap tercatat sebagai saran perbaikan.
- Daftar temuan tampil langsung di chat, tepat di bawah log build: setiap baris memuat badge **Blocking/Non-blocking**, severity, judul, berkas:baris, dan penjelasan singkat; temuan blocking selalu di atas dan hanya temuan berstatus `open` yang ditampilkan. Di bawah daftar ada dua unduhan, `BUG_REPORT.md` (ringkasan semua temuan + saran perbaikan) dan ZIP berkas hasil build, sehingga temuan bisa diperiksa dan diperbaiki tanpa berpindah halaman. Panel ini ikut dirender pada pesan status akhir maupun saat run masih berjalan.
- Notifikasi status dibuat ringkas: kotak `st.error`/`st.warning` selebar halaman diganti chip kecil (`.aogi-alert`) berisi label + ringkasan satu baris dengan tooltip teks lengkap, supaya run yang butuh perhatian tidak terlihat seperti kegagalan besar.
- API key saja kini cukup untuk mengaktifkan jalur AI: dulu `apply_streamlit_secrets()` hanya membuat route `chat`, sehingga walau Gemini/Groq/OpenRouter/Cohere terpasang, reviewer melaporkan "route review belum dikonfigurasi" dan developer tetap memakai template deterministik. Sekarang seluruh route build (`reasoning`, `coding`, `review`, `general`, `chat`, `vision`) dibuat otomatis dari key yang ada dengan fallback antar provider, model bisa dipaksa lewat `*_MODEL`, nama key alternatif (`OPEN_ROUTER_API_KEY`, `GEMINI_KEY`, …) dikenali, dan route manual `[routes.*]` tetap menang. Nama model yang sudah dipensiunkan diperbaiki otomatis dari katalog provider (`refresh_auto_route`). Status aktif tampil di `/api/health` (`routes`, `build_routes_ready`) dan pada catatan build.
- Dua pemicu `needs_attention` yang tersisa ditutup: (1) `exclude_providers` tidak lagi mengosongkan kandidat review ketika penulis satu-satunya provider, dan (2) provider yang sedang gagal/down hanya menjadi limitasi quality gate, bukan kegagalan build.
- Kartu interaksi build dirapikan: pilihan GitHub dihapus dari kartu format (integrasi repository akan jadi fitur tersendiri), "Website HTML" menjadi **HTML Chrome**, dan "Python / Streamlit" menjadi **Python** — kata Streamlit juga hilang dari kartu teknologi ("Python.") dan dari catatan kartu. Memilih **HTML Chrome** kini melewati kartu teknologi (langsung ke kartu fitur) karena pilihannya sudah menentukan hasil.
- Pilihan teknologi sekarang benar-benar menentukan generator: `resolve_target()` memetakan React → `react`, Next.js → `nextjs`, HTML+CSS+JS → `static-web`, Python → `streamlit-github`; sebelumnya pilihan kartu hanya ditempel sebagai teks instruksi sehingga memilih Next.js tetap menghasilkan aplikasi HTML. Prefix eksplisit (`/flask`, `/fastapi`) tetap dihormati saat memilih "Custom stack". Vue dihapus dari daftar karena belum ada generator Vue — menawarkannya berarti menghasilkan kode yang tidak sesuai pilihan.
- Bug build selalu berakhir `needs_attention` ditutup: pemeriksaan keseimbangan bracket (`analyze js-css-balance`) memperlakukan `/` setelah `<` sebagai awal regex literal, sehingga `</div>`/`/>` di JSX menelan bracket sesudahnya (`)}` pada `</button>)}`) dan file yang valid dilaporkan tidak seimbang. Temuan itu tersimpan sebagai bug `high` (blocking) → review gagal → debugging tidak punya patch → run gagal. Kini `<` tidak dianggap awalan regex, dan keenam target (static-web, react, nextjs, flask, fastapi, streamlit-github) terbukti mencapai `ready_for_release`. Pesan debugging juga diperbaiki: saat tidak ada patch aman, log menyebut perbaikan manual diperlukan, bukan lagi "Applied safe deterministic fixes …" padahal tidak ada yang diperbaiki.
- Bug salah klasifikasi ditutup: pertanyaan kemampuan seperti "kamu bisa buat aplikasi nggak?" dulu memicu build karena klasifikasi hanya melihat kata kerja "buat" + kata "aplikasi", lalu sisa kalimat dipakai sebagai nama aplikasi (muncul "Nggak"). Kini `is_capability_question()` mengenali pertanyaan kemampuan/filler dan tanpa objek spesifik pertanyaan dijawab sebagai chat ("Bisa! … sebutkan aplikasinya"). Penamaan memakai satu sumber (`derive_project_name`) yang membuang prefix target (`/react …`), kata pengisi/pertanyaan, dan kata satu huruf, sehingga "buatkan saya aplikasi chatbot" → "Chatbot", "/react buatkan aplikasi kasir" → "Kasir", dan "buatkan dashboard keuangan dengan SQLite" → "Dashboard Keuangan SQLite"; `ProjectManagerAgent._infer_name` juga mendelegasikan ke fungsi yang sama.
- Bug baris log/status build terakhir tertutup kolom input ditutup: kolom input melayang di dasar viewport setinggi ±230–300px, sedangkan area scroll hanya punya padding bawah bawaan sehingga baris log terakhir tidak pernah bisa digulir ke atasnya. Kit (v7) kini melaporkan ruang yang dibutuhkan dari posisi kotak input sebenarnya (`--aogi-composer-space`) dan `stMainBlockContainer` memakainya sebagai padding bawah (cadangan 300px). Auto-scroll kit juga mengikuti pertumbuhan tinggi konten, bukan hanya jumlah pesan, jadi baris log build baru langsung terlihat.
- Bug kolom input ikut berubah jadi "Thinking…" saat menunggu jawaban chat ditutup: gelembung chat transien dulu dirender sebelum komposer sehingga mengambil alih posisi komponen input. Sekarang komposer digambar lebih dulu, jawaban provider diproses setelahnya (`process_chat_pending` dijalankan setelah `composer()`), dan indikator tunggalnya dock `Thinking` di atas kolom input.
- Action bar di bawah pesan AI (salin, dengarkan, suka/tidak suka, generate ulang) kini benar-benar bekerja: pencarian isi pesan diperbaiki untuk struktur DOM Streamlit yang asli (`stElementContainer > stMarkdown > stMarkdownContainer > .aogi-msg`, isi pesan di elemen berikutnya) — sebelumnya `nextElementSibling` dari markdown penanda selalu `null` sehingga tombol tidak pernah dapat teks. Ditambah toast umpan balik ("Jawaban disalin", batalkan suara, dsb.) supaya aksinya terlihat.
- Bug pesan chat kedua dan seterusnya tidak muncul ditutup. Dulu jawaban provider diminta di run yang sama *sebelum* riwayat chat dirender, jadi selama provider berpikir (retry antar-provider bisa puluhan detik) layar tidak berubah: pesan pengguna belum tampil dan jawaban AI belum ada. Sekarang `handle_prompt` hanya menambah pesan pengguna lalu `st.rerun()`, dan provider dipanggil di run berikutnya (`process_chat_pending`) tepat setelah riwayat dirender — pesan pengguna tampil seketika, loader tampil di dock atas kolom input + di alur chat. Kit composer (v5) juga menggulir ke bawah saat pesan baru masuk (hanya bila pengguna sedang di bawah, jadi tidak merampas posisi gulir saat membaca pesan lama).
- Bug tombol konfirmasi kartu tidak bisa diklik ditutup: komposer adalah iframe dengan padding transparan 124px di atas kotak input, dan iframe tetap menangkap klik di seluruh rect-nya sehingga tombol kartu yang menumpang di area itu mati. Saat ada dock (dan panel lampiran/pengaturan tertutup), area itu dipotong dengan `clip-path` — memotong gambar sekaligus hit-test — di kontainer elemen komposer maupun iframe-nya, dengan tinggi padding dilaporkan komposer (`--aogi-composer-padtop`) dan dock dinaikkan ke `z-index:999999`. Kit juga membersihkan sisa status rontok/kirim pada kartu baru agar kartu lanjutan tidak pernah tampil sebagai kotak kosong transparan.
- Tiga bug console kartu interaksi sebelumnya ditutup dengan bukti test: (1) hero (logo + judul) tidak lagi dirender pada run yang sama dengan loader `Thinking` — fase thinking kini punya script run sendiri; (2) posisi dock dihitung dari kotak input asli (bukan tepi kontainer komponen yang punya padding 124px) dan diakhiri animasi kartu rontok + butiran debu; (3) kartu kedua dan seterusnya selalu tampil karena kartu dirender langsung dari state wizard dengan `card_token` baru (elemen DOM baru) plus animasi masuk yang dipasang kit per token.
- Test end-to-end deterministik mencapai `ready_for_release` dengan bukti kategori `analysis-static`, `ui-static`, dan `feature-static`, dan membuktikan tidak ada record eksekusi (`server-smoke`, `dependency`, `test`, `build`).
- Health endpoint melaporkan `execution: static-analysis-only`.
- Dashboard tidak lagi memiliki tombol preview; Release Center hanya menawarkan unduhan source ZIP dengan catatan verifikasi manual.
- Pipeline berjalan tanpa backend sandbox apa pun dan tanpa environment variable terkait sandbox.
- Respons provider AI live belum diuji karena tidak ada kredensial provider; tanpa key, alur deterministik (analisis statis) tetap jujur dan dilabeli `deterministic`.

## Memerlukan konfigurasi pengguna

- [ ] API key provider AI
- [ ] API key Tavily
- [ ] Model routing per kapabilitas
- [ ] Reverse proxy dan autentikasi multi-user

## Belum tersedia

- [ ] Visual browser E2E/screenshot tanpa browser terinstall
- [ ] Push/deployment otomatis tanpa approval flow
- [ ] Multi-user auth dan RBAC
- [ ] Billing ledger harga model yang tidak disediakan provider
