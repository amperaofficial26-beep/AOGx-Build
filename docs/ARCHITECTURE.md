# Arsitektur AOGI.Build

## Lapisan

```text
Dashboard (HTML/CSS/JS)
        │ HTTP + SSE
FastAPI API
        │
Orchestrator ── Task Graph / Checkpoint / Budget
        │
Agent Layer ─── Provider Manager ─── Provider Adapters
        │                  │
Static Analysis Layer ◄──── Target Adapters
        │
SQLite Memory + Project Workspace + Run Worktrees
```

Aplikasi hasil build tidak pernah dijalankan: tidak ada sandbox, tidak ada server preview, dan tidak ada command eksekusi dari pipeline. Serah terima ke pengguna berupa source ZIP dan laporan analisis.

## Provider Manager

`ProviderManager` adalah satu-satunya titik yang mengetahui registry provider, credential terenkripsi, routing kapabilitas, retry, exponential backoff, timeout, concurrency semaphore, rate spacing, fallback, dan pencatatan usage.

Adapter:

- Groq: `https://api.groq.com/openai/v1/chat/completions`
- OpenRouter: `https://openrouter.ai/api/v1/chat/completions`
- xKiro: `https://api.xkiro.com/v1/chat/completions`
- NVIDIA NIM: `https://integrate.api.nvidia.com/v1/chat/completions`
- Gemini: `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`
- Cohere: `https://api.cohere.com/v2/chat`

Model ID tidak di-hardcode. Dashboard memuat katalog dari endpoint resmi masing-masing provider.

## Task graph

Setiap task memiliki ID, project/run ID, dependency, agent, kapabilitas, status, input/output, error, attempt, durasi, dan timestamp. Task Developer memiliki `owned_paths`. Dua task Developer dijalankan paralel pada worktree berbeda. Integration hanya menggabungkan file yang berubah dan menolak hash berbeda pada path yang sama.

## Orchestrator

- Menjalankan task yang dependency-nya selesai.
- Menjalankan maksimal tiga task independen secara paralel.
- Menyimpan checkpoint setelah setiap task.
- Memeriksa pause/cancel/stop pada batas aman.
- Menjalankan repair loop: debugging → analisis ulang → review ulang.
- Menghentikan proses jika budget, iteration limit, atau no-progress detection tercapai.
- Tidak pernah menaikkan status menjadi siap rilis tanpa quality gate.

## Persistent memory

SQLite menyimpan project, task, event, research item, test run, bug, provider usage, file version, artefak, dan checkpoint. Workspace berada di `data/projects/{id}/workspace`; worktree berada di `data/runs/{id}/{run}/worktrees`.

## Execution

Tidak ada lapisan eksekusi. Pipeline tidak pernah memasang dependensi, menjalankan test, membangun, atau menyalakan aplikasi hasil build:

- **Analisis statis deterministik** (`TestingEngineerAgent`): parse AST untuk syntax Python, parse JSON, deteksi file source kosong, heuristik keseimbangan kurung JS/CSS, pemeriksaan viewport/responsive, dan marker fitur spesifikasi. Semua berjalan in-process tanpa subprocess.
- **Analisis mendalam AI** (bila route `review` tersedia): seluruh source file dikirim ke model dengan instruksi membaca per fungsi, melogika alur data, dan memprediksi error/bug; temuan disimpan sebagai bug berseverity.
- **Loop perbaikan**: temuan critical/high memicu debugging → analisis ulang → review ulang sampai tidak ada temuan blocking atau budget iterasi habis.
- **Quality gate** mengevaluasi bukti analisis (bukan hasil eksekusi) dan selalu mencatat bahwa verifikasi runtime manual oleh pengguna diperlukan.
- Git preparation (commit lokal) dijalankan dengan `subprocess` biasa pada workspace; ini bukan eksekusi kode generated dan tidak memiliki akses jaringan.

## Frontend

Dashboard vanilla JavaScript memakai SSE untuk event dan polling ringan untuk state. Semua angka progress, status agent, hasil analisis, usage, dan quality gate berasal dari API backend. Release Center hanya menawarkan unduhan source ZIP; pengguna yang menjalankan aplikasi untuk verifikasi.
