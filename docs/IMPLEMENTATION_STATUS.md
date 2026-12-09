# Status implementasi

## Terimplementasi dan terintegrasi

- [x] FastAPI app, dashboard, SQLite memory
- [x] Project intake, specification, acceptance criteria
- [x] Task graph, dependency, parallel developer worktree
- [x] Provider Manager, retry/backoff, fallback, usage
- [x] Enam adapter provider resmi
- [x] Tavily Search/Extract/Crawl/Research adapter
- [x] Agent spesialisasi dengan fungsi nyata
- [x] Sandbox command, resource limit, server preview
- [x] Enam target adapter dan generator aplikasi
- [x] Real test/build/server smoke execution
- [x] Static security review dan optional independent AI review
- [x] Debugging, repair, regression, quality gate
- [x] Release reports, ZIP delivery, local Git preparation
- [x] Pause/resume/cancel/stop/retry controls

## Bukti verifikasi terakhir (8 Desember 2026)

- 23 automated tests lulus; Ruff, Python `compileall`, JavaScript `node --check`, dan `git diff --check` bersih.
- Pipeline deterministik mencapai `ready_for_release` untuk Static Web, Streamlit, Flask, FastAPI, React, dan Next.js dengan backend `linux-namespaces`.
- Test namespace membuktikan host path tidak terlihat, network eksternal tidak terjangkau saat test/build, workspace tetap writable, dan smoke server hanya diekspos melalui relay loopback.
- Test UI Static Web mengeksekusi JavaScript aplikasi dalam DOM emulasi: menambah transaksi, memeriksa saldo dan persistensi `localStorage`, lalu menghapus transaksi.
- Dashboard dijalankan melalui Uvicorn pada `0.0.0.0:8000`; halaman utama, asset, health, provider, target, dan dokumentasi API merespons.
- Stop dan retry melalui API telah diuji: run berhenti pada checkpoint, retry membuat run berikutnya, dan pipeline kembali `ready_for_release`.
- Token API opsional (`AOGI_API_TOKEN`) dilindungi constant-time comparison; endpoint file menolak `.env`/`.env.*`, key file, dan direktori dependency.
- `restricted-local` kini opt-in (`AOGI_ALLOW_LOCAL_SANDBOX=0` secara default). Backend yang tidak tersedia atau tidak disetujui gagal tertutup dan menolak eksekusi kode.
- Isolasi produksi tetap memerlukan cgroup CPU/RAM/PID dan quota disk tingkat host. Respons provider AI live belum diuji karena tidak ada kredensial provider.

## Memerlukan konfigurasi pengguna

- [ ] API key provider AI
- [ ] API key Tavily
- [ ] Model routing per kapabilitas
- [ ] Docker/bubblewrap atau hardening host untuk cgroup dan quota disk produksi
- [ ] Reverse proxy dan autentikasi multi-user

## Belum tersedia

- [ ] Visual browser E2E/screenshot tanpa browser terinstall
- [ ] Push/deployment otomatis tanpa approval flow
- [ ] Multi-user auth dan RBAC
- [ ] Billing ledger harga model yang tidak disediakan provider
