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

## Bukti verifikasi terakhir (9 Desember 2026)

- 42 automated tests lulus; Ruff `check`, Python `compileall`, JavaScript `node --check`, dan `git diff --check` bersih.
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
