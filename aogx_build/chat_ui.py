"""Komponen HTML untuk chat console: kartu interaksi build & panel live penulisan file."""

from __future__ import annotations

from html import escape
from typing import Any

from .live_log import loader_html

# ---------------------------------------------------------------------------
# Panel live penulisan file
# ---------------------------------------------------------------------------
LINE_DELAY = 0.1   # jarak antar baris saat "menulis"
LINE_ANIM = 0.4    # durasi animasi fade per baris
HOLD = 1.0         # jeda setelah baris terakhir sebelum panel tertutup
CLOSE = 0.6        # durasi animasi panel tertutup
MAX_LINES = 14     # batas baris yang ditampilkan di panel


def write_panel_html(path: str, lines: list[str]) -> tuple[str, float] | None:
    """Bangun panel "AI sedang menulis <path>".

    Baris muncul bergiliran dengan animasi fade-blur, lalu panel menutup
    sendiri di akhir animasi CSS (``aogi-write-life``) — memberi tahu user
    bahwa AI benar-benar sedang menulis file/kode tersebut.

    Mengembalikan ``(html, durasi_detik)``; durasi dipakai pemanggil untuk
    menentukan kapan panel boleh dihapus dari render. ``None`` bila tidak
    ada baris untuk ditampilkan.
    """
    shown = [str(line) for line in lines[:MAX_LINES]]
    if not path or not shown:
        return None
    duration = round(max(2.4, (len(shown) - 1) * LINE_DELAY + LINE_ANIM + HOLD + CLOSE), 2)
    body = "".join(
        f'<div class="aogi-write-line" style="animation-delay:{index * LINE_DELAY:.2f}s">'
        f"{escape(line) if line.strip() else '&nbsp;'}</div>"
        for index, line in enumerate(shown)
    )
    html = (
        f'<div class="aogi-write" style="--aogi-write-dur:{duration}s">'
        f'{loader_html("Writing", path)}'
        f'<div class="aogi-write-body">{body}</div></div>'
    )
    return html, duration


BLOCKING_SEVERITIES = {"critical", "high"}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
SEVERITY_LABELS = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}


def is_blocking(bug: dict[str, Any]) -> bool:
    return str(bug.get("severity") or "").lower() in BLOCKING_SEVERITIES


def sort_findings(bugs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Temuan blocking lebih dulu, lalu berdasarkan tingkat keparahan."""
    return sorted(
        bugs,
        key=lambda bug: (
            0 if is_blocking(bug) else 1,
            SEVERITY_ORDER.get(str(bug.get("severity") or "").lower(), 9),
            str(bug.get("created_at") or ""),
        ),
    )


def findings_html(bugs: list[dict[str, Any]], *, limit: int = 12) -> str:
    """Daftar temuan ringkas: status blocking, judul, berkas, penjelasan singkat."""
    if not bugs:
        return ""
    ordered = sort_findings([bug for bug in bugs if str(bug.get("status") or "open") == "open"])
    if not ordered:
        return ""
    blocking = sum(1 for bug in ordered if is_blocking(bug))
    rows = []
    for bug in ordered[:limit]:
        severity = str(bug.get("severity") or "medium").lower()
        kind = "blocking" if is_blocking(bug) else "note"
        title = " ".join(str(bug.get("title") or "Temuan").split())
        path = str(bug.get("file_path") or "").strip()
        line = bug.get("line_number")
        location = f"{path}:{line}" if path and line else path
        detail = " ".join(str(bug.get("description") or "").split())
        if len(detail) > 180:
            detail = detail[:177].rstrip() + "…"
        rows.append(
            f'<div class="aogi-finding aogi-finding--{kind}">'
            f'<span class="aogi-finding-badge">{escape("Blocking" if kind == "blocking" else "Non-blocking")}</span>'
            f'<span class="aogi-finding-sev">{escape(SEVERITY_LABELS.get(severity, severity.title()))}</span>'
            f'<span class="aogi-finding-title">{escape(title)}</span>'
            f'<span class="aogi-finding-file">{escape(location) if location else "—"}</span>'
            f'<span class="aogi-finding-desc">{escape(detail) if detail else "—"}</span>'
            f"</div>"
        )
    more = len(ordered) - limit
    footer = f'<div class="aogi-finding-more">+{more} temuan lain ada di BUG_REPORT.md</div>' if more > 0 else ""
    return (
        '<div class="aogi-findings">'
        f'<div class="aogi-findings-head">Temuan terbuka · {len(ordered)}'
        f'<span class="aogi-findings-sub">{blocking} blocking</span></div>'
        + "".join(rows)
        + footer
        + "</div>"
    )


def bugs_markdown(project_name: str, bugs: list[dict[str, Any]]) -> str:
    """BUG_REPORT.md yang selalu bisa diunduh, walau release belum pernah jalan."""
    ordered = sort_findings([bug for bug in bugs if str(bug.get("status") or "open") == "open"])
    blocking = [bug for bug in ordered if is_blocking(bug)]
    lines = [
        f"# BUG_REPORT — {project_name}",
        "",
        f"Total temuan terbuka: **{len(ordered)}** · blocking: **{len(blocking)}**",
        "",
    ]
    if not ordered:
        lines.append("Tidak ada temuan terbuka.")
    else:
        lines.extend(
            [
                "| # | Tingkat | Blocking | Berkas | Judul |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for index, bug in enumerate(ordered, start=1):
            location = str(bug.get("file_path") or "—")
            if bug.get("line_number"):
                location = f"{location}:{bug['line_number']}"
            title = " ".join(str(bug.get("title") or "").split()).replace("|", "\|")
            lines.append(
                f"| {index} | {SEVERITY_LABELS.get(str(bug.get('severity') or '').lower(), bug.get('severity'))} "
                f"| {'ya' if is_blocking(bug) else 'tidak'} | {location} | {title} |"
            )
        lines.append("")
        for index, bug in enumerate(ordered, start=1):
            detail = " ".join(str(bug.get("description") or "").split()) or "—"
            fix = " ".join(str(bug.get("solution") or "").split())
            lines.extend([f"## {index}. {bug.get('title') or 'Temuan'}", "", detail, ""])
            if fix:
                lines.extend([f"**Saran perbaikan:** {fix}", ""])
    lines.extend(
        [
            "---",
            "",
            "AOGI.Build tidak menjalankan aplikasi hasil build; verifikasi runtime manual tetap diperlukan.",
        ]
    )
    return "\n".join(lines) + "\n"


def alert_html(text: str, *, kind: str = "warning", label: str | None = None) -> str:
    """Notifikasi ringkas (chip) untuk status run — bukan kotak besar.

    Kotak `st.error`/`st.warning` selebar halaman terlihat seperti kegagalan
    besar; chip kecil lebih jujur dan tidak menutupi log.
    """
    kind = "error" if kind == "error" else "warning"
    body = " ".join(str(text or "").split())
    short = body if len(body) <= 120 else body[:117].rstrip() + "…"
    prefix = label or ("Gagal" if kind == "error" else "Catatan")
    return (
        f'<div class="aogi-alert aogi-alert--{kind}" role="status" title="{escape(body)}">'
        f'<span class="aogi-alert-dot" aria-hidden="true"></span>'
        f'<span class="aogi-alert-label">{escape(prefix)}</span>'
        f'<span class="aogi-alert-text">{escape(short)}</span></div>'
    )


# ---------------------------------------------------------------------------
# Kartu interaksi build (A. Output, B. Stack, E. Fitur, F. Backend, lanjutan)
# ---------------------------------------------------------------------------
_SVG_ATTRS = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"'
_ICONS = {
    "code": f'<svg {_SVG_ATTRS}><path d="m8 6-6 6 6 6"/><path d="m16 6 6 6-6 6"/></svg>',
    "globe": f'<svg {_SVG_ATTRS}><circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a15 15 0 0 1 0 18a15 15 0 0 1 0-18"/></svg>',
    "chart": f'<svg {_SVG_ATTRS}><path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-7"/><path d="M22 20H2"/></svg>',
    "github": f'<svg {_SVG_ATTRS}><path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 5v-3.5a3 3 0 0 0-.9-2.6c3-.3 6.1-1.5 6.1-6.6a5 5 0 0 0-1.4-3.5 4.6 4.6 0 0 0-.1-3.5s-1.1-.3-3.7 1.4a12.6 12.6 0 0 0-6.6 0C6.4 1.1 5.3 1.4 5.3 1.4a4.6 4.6 0 0 0-.1 3.5A5 5 0 0 0 3.8 8.4c0 5.1 3.1 6.3 6.1 6.6a3 3 0 0 0-.9 2.6V21"/></svg>',
    "db": f'<svg {_SVG_ATTRS}><ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/><path d="M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></svg>',
    "spark": f'<svg {_SVG_ATTRS}><path d="M12 3v4"/><path d="M12 17v4"/><path d="M3 12h4"/><path d="M17 12h4"/><path d="m6.3 6.3 2.8 2.8"/><path d="m14.9 14.9 2.8 2.8"/><path d="m17.7 6.3-2.8 2.8"/><path d="m9.1 14.9-2.8 2.8"/></svg>',
}

# A. Output Application Card (Wajib)
# GitHub tidak lagi jadi pilihan di sini — integrasi repository akan menjadi
# fitur tersendiri, bukan format output aplikasi.
FORMAT_OPTIONS: list[tuple[str, str, str, str]] = [
    ("html", "HTML Chrome", "HTML, CSS, dan JavaScript murni yang berjalan di browser. Cocok untuk website statis dan aplikasi sederhana.", "code"),
    ("webapp", "Web Application", "Aplikasi web dengan frontend, backend, API, database, dan fitur kompleks.", "globe"),
    ("streamlit", "Python", "Dashboard, aplikasi data, AI tools, dan aplikasi berbasis Python.", "chart"),
    ("source", "Raw Source Code", "Hanya kode sumber sesuai permintaan, tanpa harus membuat paket aplikasi lengkap.", "code"),
]
FORMAT_LABELS = {value: label for value, label, _, _ in FORMAT_OPTIONS}
# Peta target backend → format yang dipreselect di kartu A.
FORMAT_FOR_TARGET = {
    "static-web": "html",
    "streamlit-github": "streamlit",
    "flask": "webapp",
    "fastapi": "webapp",
    "react": "webapp",
    "nextjs": "webapp",
}
# Format terpilih → target build bila pengguna tidak memilih teknologi sendiri.
A_TARGET_MAP = {"html": "static-web", "webapp": "react", "streamlit": "streamlit-github", "source": "static-web"}
# Format yang sudah menentukan hasilnya sendiri: kartu teknologi tidak perlu
# ditampilkan (memilih "HTML Chrome" sudah jelas HTML/CSS/JS).
FORMATS_WITHOUT_STACK = {"html"}

# B. Technology Stack Card
STACK_OPTIONS: list[tuple[str, str]] = [
    ("ai", "AI menentukan teknologi terbaik."),
    ("react", "React + Vite."),
    ("nextjs", "Next.js."),
    ("htmlcss", "HTML + CSS + JavaScript."),
    ("streamlit", "Python."),
    ("custom", "Custom stack."),
]
STACK_LABELS = dict(STACK_OPTIONS)
STACK_REASONS = {
    "ai": "AI menilai kebutuhan aplikasi Anda lalu memilih stack yang paling langsung untuk format terpilih.",
    "react": "React + Vite cocok untuk aplikasi web interaktif dengan banyak komponen dan siklus pengembangan cepat.",
    "nextjs": "Next.js memberi routing siap pakai, SSR, dan SEO kuat untuk aplikasi web produksi.",
    "htmlcss": "HTML + CSS + JavaScript paling langsung untuk format HTML Chrome — cepat, statis, tanpa dependensi.",
    "streamlit": "Python paling pas untuk dashboard, pengolahan data, dan tool internal.",
    "custom": "Custom stack dipakai bila instruksi Anda menyebut teknologi spesifik yang wajib dipakai.",
}
STACK_FOR_FORMAT = {"html": "htmlcss", "webapp": "react", "streamlit": "streamlit", "source": "htmlcss"}
# Stack terpilih → target generator yang benar-benar menghasilkan kode stack itu.
# Hanya stack yang punya generator nyata yang boleh muncul di kartu.
STACK_TARGET_MAP = {"react": "react", "nextjs": "nextjs", "htmlcss": "static-web", "streamlit": "streamlit-github"}

# E. Feature Scope Card
PRIORITY_OPTIONS = [("wajib", "Wajib"), ("diinginkan", "Diinginkan"), ("nanti", "Nanti")]
FEATURE_HINTS = [
    ("login", "Sistem login dan registrasi"),
    ("registrasi", "Sistem login dan registrasi"),
    ("dashboard", "Dashboard pengguna"),
    ("dark", "Dark / Light mode"),
    ("tema", "Dark / Light mode"),
    ("notifikasi", "Notifikasi real-time"),
    ("pembayaran", "Sistem pembayaran"),
    ("bayar", "Sistem pembayaran"),
    ("keranjang", "Keranjang belanja"),
    ("checkout", "Keranjang belanja"),
    ("cari", "Pencarian data"),
    ("search", "Pencarian data"),
    ("admin", "Panel admin"),
    ("grafik", "Grafik dan analitik"),
    ("chart", "Grafik dan analitik"),
    ("ekspor", "Ekspor data (CSV/PDF)"),
    ("export", "Ekspor data (CSV/PDF)"),
    ("chat", "Fitur chat"),
    ("komentar", "Komentar pengguna"),
    ("profil", "Profil pengguna"),
]
FEATURE_FALLBACK = ["Fitur utama sesuai instruksi", "Validasi input", "Tampilan responsif"]

# F. Backend & Database Card
BACKEND_OPTIONS: list[tuple[str, str]] = [
    ("none", "Tidak membutuhkan database."),
    ("local", "Local Storage."),
    ("sqlite", "SQLite."),
    ("postgres", "PostgreSQL."),
    ("mysql", "MySQL."),
    ("firebase", "Firebase."),
    ("supabase", "Supabase."),
    ("ai", "AI menentukan sendiri."),
]
BACKEND_LABELS = dict(BACKEND_OPTIONS)
# Kartu lanjutan (muncul untuk backend terpilih)
EXTRA_OPTIONS: list[tuple[str, str]] = [
    ("auth", "Autentikasi"),
    ("storage", "Penyimpanan file"),
    ("relational", "Database relasional"),
]
EXTRA_LABELS = dict(EXTRA_OPTIONS)

# Cara menjalankan tiap target — dipakai penjelasan akhir proyek.
RUN_STEPS = {
    "static-web": "Buka file `index.html` langsung di browser (double-click), atau jalankan `python -m http.server 8000` di folder proyek lalu buka http://localhost:8000.",
    "react": "Jalankan `npm install` lalu `npm run dev`, kemudian buka http://localhost:5173 di browser.",
    "nextjs": "Jalankan `npm install` lalu `npm run dev`, kemudian buka http://localhost:3000 di browser.",
    "streamlit-github": "Jalankan `streamlit run app.py`, kemudian buka http://localhost:8501 di browser.",
    "flask": "Jalankan `python app.py`, kemudian buka http://localhost:5000 di browser.",
    "fastapi": "Jalankan `uvicorn main:app --reload`, kemudian buka http://localhost:8000/docs di browser.",
}


def run_guide_text(target: str) -> str:
    """Penjelasan akhir proyek: cara menjalankan sampai langkah berikutnya."""
    step = RUN_STEPS.get(str(target), RUN_STEPS["static-web"])
    return (
        "**Cara menjalankan:**\n"
        f"{step}\n\n"
        "**Langkah selanjutnya:**\n"
        "1. Unduh source code (ZIP) lewat panel di atas, lalu ekstrak ke folder baru.\n"
        "2. Coba jalankan sesuai cara di atas untuk melihat hasilnya.\n"
        "3. Kalau ada yang ingin diubah (tampilan, fitur, warna, teks), tulis saja perubahannya ke saya.\n"
        "4. Kalau hasilnya sudah sesuai, upload ke GitHub / Netlify / Vercel agar bisa diakses online — saya bisa bantu kalau perlu."
    )


def extract_features(request: str) -> list[dict[str, str]]:
    """Ekstrak kandidat fitur dari instruksi pengguna (deterministik)."""
    lower = request.lower()
    names: list[str] = []
    for keyword, label in FEATURE_HINTS:
        if keyword in lower and label not in names:
            names.append(label)
    for label in FEATURE_FALLBACK:
        if len(names) >= 6:
            break
        if label not in names:
            names.append(label)
    names = names[:6]
    return [{"name": name, "priority": "wajib" if index == 0 else "diinginkan"} for index, name in enumerate(names)]


def recommend_stack(fmt: str) -> str:
    """Rekomendasi stack berdasarkan format aplikasi terpilih."""
    return STACK_FOR_FORMAT.get(fmt, "htmlcss")


def resolve_target(fmt: str, stack: str = "", *, explicit: str | None = None) -> str:
    """Target build ditentukan teknologi yang dipilih, bukan sekadar teks instruksi.

    Dulu pilihan kartu teknologi hanya ditempel sebagai kalimat di instruksi,
    jadi memilih Next.js tetap menghasilkan aplikasi HTML. Sekarang stack
    memilih generator yang sesuai; ``explicit`` (prefix seperti ``/flask``)
    hanya dipakai kalau pengguna tidak menentukan teknologi di kartu.
    """
    mapped = STACK_TARGET_MAP.get(str(stack or ""))
    if mapped:
        return mapped
    if explicit:
        return explicit
    return A_TARGET_MAP.get(str(fmt or ""), "static-web")


def stack_label_reason(value: str) -> tuple[str, str]:
    label = STACK_LABELS.get(value, STACK_LABELS["ai"])
    reason = STACK_REASONS.get(value, STACK_REASONS["ai"])
    return label, reason


def _actions(step: str, *, confirm_label: str, enabled: bool, done: bool, recommend: bool = False) -> str:
    if done:
        return ""
    rec = (
        f'<button type="button" class="aogi-card-rec" data-step="{step}" data-act="recommend">'
        "✨ Rekomendasikan untuk saya</button>"
        if recommend
        else ""
    )
    confirm = (
        f'<button type="button" class="aogi-card-confirm" data-step="{step}" data-act="confirm"'
        f'{"" if enabled else " disabled"}>{escape(confirm_label)}</button>'
    )
    skip = f'<button type="button" class="aogi-card-skip" data-step="{step}" data-act="skip">Lewati</button>'
    return f'<div class="aogi-card-actions">{rec}{confirm}{skip}</div>'


def _format_body(answers: dict[str, Any], done: bool) -> str:
    selected = answers.get("format")
    options = "".join(
        f'<button type="button" class="aogi-card-opt{" selected" if selected == value else ""}" '
        f'data-step="format" data-value="{value}"{"" if not done else " disabled"}>'
        f'<span class="aogi-card-ico">{_ICONS[icon]}</span>'
        f'<span class="aogi-card-name">{escape(label)}</span>'
        f'<span class="aogi-card-desc">{escape(desc)}</span></button>'
        for value, label, desc, icon in FORMAT_OPTIONS
    )
    return (
        '<div class="aogi-card-title">Pilih format aplikasi</div>'
        '<div class="aogi-card-sub">Pertanyaan dari AI: &ldquo;Aplikasi ini ingin dibuat dalam bentuk apa?&rdquo;</div>'
        f'<div class="aogi-card-grid">{options}</div>'
        + _actions("format", confirm_label="Konfirmasi format", enabled=bool(selected), done=done)
        + '<div class="aogi-card-note">Wajib. Pilih bentuk hasil yang paling dekat dengan kebutuhan aplikasi Anda; '
        "pilihan ini menentukan kode yang dibuat.</div>"
    )


def _stack_body(answers: dict[str, Any], done: bool) -> str:
    selected = answers.get("stack")
    rows = "".join(
        f'<button type="button" class="aogi-card-li{" selected" if selected == value else ""}" '
        f'data-step="stack" data-value="{value}"{"" if not done else " disabled"}>'
        f'<span class="aogi-card-dot"></span>{escape(label)}</button>'
        for value, label in STACK_OPTIONS
    )
    return (
        '<div class="aogi-card-title">Pilih teknologi</div>'
        '<div class="aogi-card-sub">Pertanyaan: &ldquo;Teknologi apa yang ingin digunakan?&rdquo;</div>'
        f'<div class="aogi-card-list">{rows}</div>'
        + _actions("stack", confirm_label="Konfirmasi stack", enabled=bool(selected), done=done, recommend=True)
        + '<div class="aogi-card-note">AI memberikan alasan pemilihan stack berdasarkan kebutuhan aplikasi Anda.</div>'
    )


def _features_body(state: dict[str, Any], done: bool) -> str:
    features = state.get("features") or []
    priorities = state.get("priorities") or {}
    rows = []
    for feature in features:
        name = str(feature.get("name") or "")
        if not name:
            continue
        segments = "".join(
            f'<button type="button" class="aogi-prio{" selected" if priorities.get(name) == value else ""}" '
            f'data-step="features" data-feature="{escape(name)}" data-value="{value}"{"" if not done else " disabled"}>'
            f"{escape(label)}</button>"
            for value, label in PRIORITY_OPTIONS
        )
        rows.append(f'<div class="aogi-feat"><div class="aogi-feat-name">{escape(name)}</div><div class="aogi-feat-seg">{segments}</div></div>')
    return (
        '<div class="aogi-card-title">Prioritas fitur aplikasi</div>'
        '<div class="aogi-card-sub">Pertanyaan: &ldquo;Fitur apa saja yang ingin dimasukkan?&rdquo;</div>'
        '<div class="aogi-card-hint">AI menampilkan daftar fitur berdasarkan permintaan Anda — atur prioritasnya.</div>'
        f'{"".join(rows)}'
        + _actions("features", confirm_label="Konfirmasi prioritas", enabled=True, done=done)
    )


def _backend_body(answers: dict[str, Any], done: bool) -> str:
    selected = answers.get("backend")
    rows = "".join(
        f'<button type="button" class="aogi-card-li{" selected" if selected == value else ""}" '
        f'data-step="backend" data-value="{value}"{"" if not done else " disabled"}>'
        f'<span class="aogi-card-dot"></span>{escape(label)}</button>'
        for value, label in BACKEND_OPTIONS
    )
    return (
        '<div class="aogi-card-title">Penyimpanan data</div>'
        '<div class="aogi-card-sub">Pertanyaan: &ldquo;Apakah aplikasi membutuhkan penyimpanan data?&rdquo;</div>'
        f'<div class="aogi-card-list">{rows}</div>'
        + _actions("backend", confirm_label="Konfirmasi penyimpanan", enabled=bool(selected), done=done)
        + '<div class="aogi-card-note">Kartu lanjutan bisa muncul sesuai pilihan Anda.</div>'
    )


def _extras_body(answers: dict[str, Any], done: bool) -> str:
    selected = answers.get("extras") or []
    chips = "".join(
        f'<button type="button" class="aogi-card-chip{" selected" if value in selected else ""}" '
        f'data-step="extras" data-value="{value}"{"" if not done else " disabled"}>{escape(label)}</button>'
        for value, label in EXTRA_OPTIONS
    )
    backend_label = BACKEND_LABELS.get(str(answers.get("backend") or ""), "database")
    return (
        f'<div class="aogi-card-title">Kebutuhan tambahan — {escape(backend_label)}</div>'
        '<div class="aogi-card-sub">Pilih kebutuhan tambahan (boleh lebih dari satu), lalu mulai build.</div>'
        f'<div class="aogi-card-chips">{chips}</div>'
        + _actions("extras", confirm_label="Konfirmasi & mulai build", enabled=True, done=done)
    )


def card_html(step: str, state: dict[str, Any], *, done: bool = False) -> str:
    """Bangun HTML kartu interaksi (satu baris, aman dirender st.markdown).

    ``done=True`` membekukan kartu: pilihan tetap terlihat, tanpa tombol aksi.
    """
    answers = state.get("answers") or {}
    if step == "format":
        body = _format_body(answers, done)
    elif step == "stack":
        body = _stack_body(answers, done)
    elif step == "features":
        body = _features_body(state, done)
    elif step == "backend":
        body = _backend_body(answers, done)
    elif step == "extras":
        body = _extras_body(answers, done)
    else:
        return ""
    root_cls = "aogi-card" + (" done" if done else "")
    return f'<div class="{root_cls}" data-step="{escape(step)}">{body}</div>'
