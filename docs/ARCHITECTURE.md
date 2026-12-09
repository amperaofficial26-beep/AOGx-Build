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
Sandbox Manager ◄──── Target Adapters
        │
SQLite Memory + Project Workspace + Run Worktrees
```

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
- Menjalankan repair loop: debugging → regression testing → regression review.
- Menghentikan proses jika budget, iteration limit, atau no-progress detection tercapai.
- Tidak pernah menaikkan status menjadi siap rilis tanpa quality gate.

## Persistent memory

SQLite menyimpan project, task, event, research item, test run, bug, provider usage, file version, artefak, dan checkpoint. Workspace berada di `data/projects/{id}/workspace`; worktree berada di `data/runs/{id}/{run}/worktrees`.

## Execution

`SandboxManager` mendukung Docker, bubblewrap, Linux rootless namespaces, dan restricted-local opt-in. Command dijalankan tanpa shell, dengan environment minimal, timeout, process group, dan resource limit. Backend namespace memakai chroot minimal, `/usr` read-only, workspace bind, PID/network namespace, capability drop, dan relay Unix-to-TCP untuk smoke server. Install dependency memakai jaringan; test/build memakai network namespace tanpa akses eksternal. Server preview disimpan sebagai process terkelola dan dihentikan saat run selesai atau pengguna menekan Stop. Backend yang tidak tersedia gagal tertutup.

## Frontend

Dashboard vanilla JavaScript memakai SSE untuk event dan polling ringan untuk state. Semua angka progress, status agent, test, usage, dan quality gate berasal dari API backend.
