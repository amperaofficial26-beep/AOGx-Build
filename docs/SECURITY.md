# Keamanan

## Credential

- API key disimpan di SQLite dalam bentuk ciphertext Fernet.
- Key enkripsi diambil dari `AOGI_ENCRYPTION_KEY` atau file lokal `data/.encryption_key` dengan permission `0600`.
- API provider tidak pernah mengembalikan key ke browser; hanya `configured`, `enabled`, status, dan hint.
- Generated file ditolak bila mengandung pola key yang dikenali.

## Filesystem

- Semua path file API divalidasi dengan resolusi symlink dan pengecekan batas workspace.
- Patch/model tidak boleh menggunakan absolute path atau `..`.
- Worktree task dibuat di bawah direktori run AOGI.
- File di luar workspace tidak diekspos melalui API file.

## Execution

- Docker: network optional, read-only root, tmpfs 2 GB, cap drop, no-new-privileges, CPU/RAM/PID limit; server smoke memakai port yang dipublikasikan hanya ke loopback host.
- bubblewrap: root filesystem minimal, `/usr` read-only, workspace bind, PID/IPC/UTS namespace, dan network namespace untuk test/build.
- Linux rootless namespaces: chroot minimal, `/usr` read-only, workspace read-write, PID namespace, capability drop + `no_new_privs`, network namespace untuk test/build, tmpfs 2 GB, serta relay Unix-to-TCP yang hanya mengekspos port smoke di loopback host.
- Restricted-local: proses terpisah, environment bersih, CPU/RAM/FSIZE/NOFILE/core limit, timeout, process-group kill. Backend ini opt-in dan **bukan security boundary** untuk kode tidak tepercaya.
- Install dependency memakai network karena unduhan paket diperlukan; environment kredensial host tetap dibersihkan. Test/build dan smoke server tidak memiliki akses jaringan eksternal pada backend namespace.

## External actions

- Tidak ada push GitHub otomatis.
- Tidak ada deployment otomatis.
- Release manager hanya membuat commit Git lokal pada workspace generated.
- Preview mengikat server ke `127.0.0.1` dan diproxy melalui API AOGI.

## Operational requirements

- Pasang reverse proxy dengan autentikasi sebelum expose AOGI.
- Biarkan `AOGI_ALLOW_LOCAL_SANDBOX=0`; aktifkan hanya untuk test lokal yang tepercaya.
- Terapkan cgroup CPU/RAM/PID dan quota disk/filesystem pada host atau container produksi.
- Backup `AOGI_DATA_DIR` dan encryption key bersama-sama.
- Rotasi credential jika pernah terekspos.
- Batasi ukuran data, CPU, RAM, dan durasi pada level container/orchestrator produksi.
