"""Komponen HTML untuk chat console: panel live penulisan file."""

from __future__ import annotations

from html import escape

from .live_log import loader_html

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
