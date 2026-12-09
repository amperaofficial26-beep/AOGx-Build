# Keamanan

Prinsip utama: **AOGI tidak pernah menjalankan aplikasi hasil build.** Tidak ada sandbox yang dibutuhkan karena tidak ada kode generated yang dieksekusi; pengguna yang men-download dan menjalankannya sendiri.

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

- **Tidak ada eksekusi kode generated.** Pipeline AOGI tidak pernah memasang dependensi, menjalankan test, membangun, menyalakan server, atau mengeksekusi perintah apa pun dari aplikasi hasil build.
- Karena itu tidak ada sandbox, container, namespace, atau preview server; kode berbahaya dari model tidak punya titik eksekusi di host AOGI.
- Seluruh pemeriksaan berjalan in-process: pembacaan file, parsing AST/JSON, heuristik teks, dan permintaan analisis ke provider AI.
- Git preparation hanya menjalankan `git` lokal pada workspace (init/add/commit) tanpa shell dan tanpa jaringan; ini bukan eksekusi kode aplikasi.
- Verifikasi runtime (menjalankan, menguji, smoke test) sepenuhnya dilakukan pengguna di mesinnya sendiri setelah mengunduh source ZIP.

## External actions

- Tidak ada push GitHub otomatis.
- Tidak ada deployment otomatis.
- Tidak ada preview atau run aplikasi oleh server AOGI.
- Release manager hanya membuat commit Git lokal pada workspace generated.

## Operational requirements

- Pasang reverse proxy dengan autentikasi sebelum expose AOGI.
- Backup `AOGI_DATA_DIR` dan encryption key bersama-sama.
- Rotasi credential jika pernah terekspos.
- Batasi ukuran data, CPU, RAM, dan durasi pada level container/orchestrator produksi.
- Ingat bahwa hasil analisis kode bukan pengganti pengujian runtime; verifikasi aplikasi tetap dilakukan pengguna.
