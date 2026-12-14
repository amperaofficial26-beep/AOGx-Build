# Skill Plugin Packs

Taruh berkas skill Markdown (`*.md`) di folder ini untuk menambah kemampuan
agent secara **plug-in** — tanpa mengubah kode. Setiap berkas dimuat otomatis
saat registry skill dibangun; berkas tanpa frontmatter yang valid dilewati.

## Format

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

- `id` — slug huruf kecil, unik (`[a-z0-9][a-z0-9_-]*`).
- `roles` — peran agent yang memuat skill ini (`developer`, `code_reviewer`,
  `testing_engineer`, `debugging`, atau `*` untuk semua).
- `targets` — target build yang berlaku (`streamlit`, `flask`, `fastapi`,
  `static_web`, `*`, dst.).
- Isi badan berkas = panduan profesional yang dilampirkan ke system prompt.
