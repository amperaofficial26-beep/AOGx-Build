# Skill Plugin Packs

Taruh berkas skill Markdown (`*.md`) atau **folder skill** (subfolder berisi
`SKILL.md`) di folder ini untuk menambah kemampuan agent secara **plug-in** —
tanpa mengubah kode. Semua skill dimuat otomatis saat registry dibangun;
berkas tanpa frontmatter yang valid dan `README.md` dilewati.

## Format satu berkas

```markdown
---
id: my-skill
name: My Skill
description: Satu kalimat tentang apa yang dijaga skill ini
category: code_quality
roles: developer, code_reviewer
targets: *
---

- Aturan profesional pertama yang harus diterapkan agent.
- Aturan kedua, sekonkret mungkin.
```

## Format folder skill + file referensi

Struktur **satu skill utama + file referensi per kategori** (gudang efek):

```
packs/
  my-skill/
    SKILL.md            <- aturan utama (wajib)
    reference/
      01-topik-a.md     <- file referensi per kategori
      02-topik-b.md
```

`SKILL.md` menarik file referensinya lewat frontmatter `includes`
(path relatif, dipisah koma — isi file digabungkan ke panduan skill):

```markdown
---
id: interactive-effects
name: Interactive Effects Selector
description: ...
category: ui_ux
roles: developer
targets: *
includes: reference/01-scroll.md, reference/02-cursor.md
---

Aturan pemilihan utama ...
```

Contoh nyata: `interactive-effects/` — satu skill berisi **aturan memilih
efek menurut jenis aplikasi** (alat/kalkulator, landing page, dashboard,
game/acara, form), ditambah **gudang efek** interaktif di `reference/`
(delapan kategori: scroll, kursor, teks, visual, transisi, komponen, sensor,
teknik). Agent memilih dan menerapkan efeknya sendiri tanpa bertanya ke user.

## Keterangan field

- `id` — slug huruf kecil, unik (`[a-z0-9][a-z0-9_-]*`).
- `roles` — peran agent yang memuat skill ini (`developer`, `code_reviewer`,
  `testing_engineer`, `debugging`, atau `*` untuk semua).
- `targets` — target build yang berlaku (`streamlit`, `flask`, `fastapi`,
  `static_web`, `*`, dst.).
- `includes` — file referensi relatif terhadap folder skill (opsional).
- Isi badan berkas = panduan profesional yang dilampirkan ke system prompt.
