from __future__ import annotations

import base64
from pathlib import Path

from streamlit.testing.v1 import AppTest

from aogx_build.api.routes import list_projects

ROOT = Path(__file__).resolve().parents[1]


def submission(text, *, mode="auto", target="static-web", files=None, id="first", regen=False):
    data = {"id": id, "text": text, "mode": mode, "target": target, "files": files or []}
    if regen:
        data["regen"] = True
    return data


def test_streamlit_chat_console_loads_without_exception():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert not app.exception
    assert len(app.get("component_instance")) == 1
    assert any("Want to build an app or design something today?" in item.value for item in app.markdown)


def test_normal_chat_does_not_create_project():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = len(list_projects())
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?")
    app.run()
    assert not app.exception
    assert len(list_projects()) == before
    assert [m["role"] for m in app.session_state["aogi_messages"]] == ["user", "assistant"]


def test_capability_question_is_answered_as_chat_not_build():
    """Bug: "kamu bisa buat aplikasi nggak?" langsung membangun aplikasi.

    Pertanyaan kemampuan harus dijawab sebagai chat biasa: tidak ada proyek
    baru, tidak ada kartu build, dan balasan menjelaskan bahwa build bisa
    diminta dengan menyebut aplikasi yang diinginkan.
    """
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = len(list_projects())
    app.session_state["aogx_composer"] = submission("kamu bisa buat aplikasi nggak?")
    app.run()
    assert not app.exception
    assert len(list_projects()) == before
    last = app.session_state["aogi_messages"][-1]
    assert last["role"] == "assistant"
    assert "Bisa!" in last["content"]


def test_chat_mode_and_attachment_context():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = len(list_projects())
    files = [{"name": "notes.txt", "type": "text/plain", "data": base64.b64encode(b"project details").decode()}]
    app.session_state["aogx_composer"] = submission("buat aplikasi web", mode="chat", files=files)
    app.run()
    assert not app.exception
    assert len(list_projects()) == before
    assert "project details" in app.session_state["aogi_messages"][0]["context"]
    app.run()
    assert len(app.session_state["aogi_messages"]) == 2  # no duplicate submission on rerun


def test_binary_attachment_is_not_claimed_to_be_read():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    files = [{"name": "data.pdf", "type": "application/pdf", "data": base64.b64encode(b"test").decode()}]
    app.session_state["aogx_composer"] = submission("Apa isi file ini?", files=files)
    app.run()
    assert not app.exception
    assert "belum dapat dianalisis" in app.session_state["aogi_messages"][-1]["content"]


def test_build_mode_uses_target_and_file_context(monkeypatch):
    from aogx_build.api import routes

    captured = {}

    def fake_create(project):
        captured["project"] = project
        raise RuntimeError("stop before starting a build")

    monkeypatch.setattr(routes, "create_project", fake_create)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogi_think_seconds"] = 0  # lewati jeda thinking 3 detik di test
    files = [{"name": "spec.md", "type": "text/plain", "data": base64.b64encode(b"Feature A").decode()}]
    app.session_state["aogx_composer"] = submission("Dashboard untuk toko", mode="build", target="react", files=files)
    app.run()
    assert not app.exception
    # Build kini lewat kartu interaksi — proyek belum dibuat sampai kartu selesai.
    assert "project" not in captured

    def dock_markdown(apptest):
        # Blok <style> juga memuat teks ".aogi-card-dock", jadi patokannya class
        # lengkap dock kartu (bukan dock fase thinking).
        marker = 'class="aogi-card-dock aogi-card-dock--card"'
        return [item.value for item in apptest.markdown if marker in item.value]

    # Kartu tampil sebagai dock mengambang di atas kolom chat, BUKAN pesan chat.
    wizard = app.session_state["aogi_wizard"]
    assert wizard["step"] == "format"
    dock = dock_markdown(app)[-1]
    assert 'data-step="format"' in dock
    assert 'data-aogi-card="' in dock  # token animasi masuk
    # Posisi inline: kartu tidak boleh jatuh ke dalam alur kolom chat.
    assert "position:fixed" in dock and "data-aogi-dock" in dock
    # z-index tinggi: kartu harus menang di atas kontainer komposer.
    assert "z-index:999999" in dock
    assert all(not message.get("card") for message in app.session_state["aogi_messages"])
    cards = [
        {"step": "format", "value": "webapp"},
        {"step": "stack", "value": "react"},
        {"step": "features", "value": "__confirm"},
        {"step": "backend", "value": "local"},
    ]
    next_steps = ["stack", "features", "backend", None]
    token = wizard["card_token"]
    for index, card in enumerate(cards, start=1):
        app.session_state["aogx_composer"] = {"id": f"card-{index}", "files": [], "card": card}
        app.run()
        assert not app.exception
        expected = next_steps[index - 1]
        current = app.session_state.get("aogi_wizard")
        if expected is None:
            assert current is None  # wizard selesai → dock diturunkan
            assert not dock_markdown(app)
            continue
        # Kartu langkah berikutnya WAJIB tampil (bug: kartu kedua tidak muncul),
        # dengan token baru supaya Streamlit membuat elemen (dan animasi) baru.
        assert current is not None and current["step"] == expected
        assert current["card_token"] != token
        token = current["card_token"]
        docks = dock_markdown(app)
        assert docks and f'data-step="{expected}"' in docks[-1]
        assert token in docks[-1]
    # Preselect format == pilihan pengguna → target eksplisit (react) dipertahankan.
    assert captured["project"].target == "react"
    instruction = captured["project"].instruction
    assert "Feature A" in instruction  # konteks lampiran tetap ikut
    assert "Format hasil: Web Application" in instruction
    assert "Stack teknologi: React + Vite" in instruction
    assert "Prioritas fitur:" in instruction
    assert "Penyimpanan data: Local Storage" in instruction


def test_large_text_attachment_is_bounded_and_warned():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    files = [{"name": "long.txt", "type": "text/plain", "data": base64.b64encode(b"x" * 25000).decode()}]
    app.session_state["aogx_composer"] = submission("Ringkas", files=files)
    app.run()
    assert not app.exception
    assert len(app.session_state["aogi_messages"][0]["attachments"][0]["text"]) == 20000
    assert "20.000 karakter" in app.session_state["aogi_messages"][-1]["content"]


def test_assistant_messages_carry_reveal_marker_and_action_bar():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?")
    app.run()
    assert not app.exception
    values = [item.value for item in app.markdown]
    assert any('class="aogi-msg aogi-reveal"' in value for value in values)
    assert any('data-role="user"' in value for value in values)
    assert any('class="aogi-actions"' in value for value in values)
    assert any("aogi-ts" in value for value in values)


def test_regenerate_reuses_last_user_message():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?", id="first")
    app.run()
    assert not app.exception
    assert [m["role"] for m in app.session_state["aogi_messages"]] == ["user", "assistant"]
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?", id="second", regen=True)
    app.run()
    assert not app.exception
    roles = [m["role"] for m in app.session_state["aogi_messages"]]
    assert roles == ["user", "assistant"]  # tidak ada pesan user duplikat


def test_chat_message_shows_before_provider_reply(monkeypatch):
    """Bug: pesan chat kedua dan seterusnya tidak muncul.

    Dulu jawaban provider diminta di run yang sama *sebelum* riwayat dirender,
    jadi selama provider berpikir (bisa puluhan detik, plus retry antar
    provider) layar tidak berubah sama sekali — pesan pengguna maupun AI belum
    tampil. Sekarang pesan pengguna masuk riwayat + ``st.rerun()`` lebih dulu,
    lalu provider dipanggil di run berikutnya (``process_chat_pending``) dengan
    loader di dock atas kolom input.

    Bonus regresi: komposer harus sudah dirender sebelum provider dipanggil —
    kalau tidak, elemen transien mengambil alih posisi komposer dan kolom input
    ikut berubah jadi "Thinking…" selama menunggu.
    """
    import streamlit as st
    import streamlit.components.v1 as components

    from aogx_build.chat import provider_manager
    from aogx_build.providers.base import ChatResponse

    runs: list[list[str]] = []
    seen: dict[str, object] = {}
    composer_renders: list[int] = []
    original_markdown = st.markdown
    original_config = st.set_page_config
    original_declare = components.declare_component

    def declare_spy(name: str, path: str | None = None, **kwargs: object) -> object:
        # app.py memanggil declare_component tiap script run; bungkus hasilnya
        # supaya kita tahu komposer sudah dirender pada run yang sedang jalan.
        func = original_declare(name, path=path, **kwargs)

        def wrapper(*args: object, **kwargs2: object) -> object:
            composer_renders.append(1)
            return func(*args, **kwargs2)

        return wrapper

    def config_spy(*args: object, **kwargs: object) -> object:
        runs.append([])
        composer_renders.clear()
        return original_config(*args, **kwargs)

    def markdown_spy(body: object, *args: object, **kwargs: object) -> object:
        if isinstance(body, str) and runs:
            runs[-1].append(body)
        return original_markdown(body, *args, **kwargs)

    def complete_spy(capability: str, messages: list[dict[str, object]], **kwargs: object) -> ChatResponse:
        current = runs[-1]
        seen["last_message_indexed"] = "id" in st.session_state["aogi_messages"][-1]
        seen["user_marker_rendered"] = any('data-role="user"' in body for body in current)
        seen["pending_dock_rendered"] = any("aogi-card-dock--think" in body for body in current)
        # Kolom input harus SUDAH dirender sebelum provider dipanggil. Dulu
        # gelembung chat transien diambil alih di posisi komposer sehingga
        # kolom input ikut berubah menjadi "Thinking…" selama menunggu.
        seen["composer_rendered"] = bool(composer_renders)
        return ChatResponse(text="jawaban uji", provider="uji", model="uji")

    monkeypatch.setattr(st, "set_page_config", config_spy)
    monkeypatch.setattr(st, "markdown", markdown_spy)
    monkeypatch.setattr(components, "declare_component", declare_spy)
    monkeypatch.setattr(provider_manager, "complete", complete_spy)

    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = submission("halo pertama", id="chat-1")
    app.run()
    app.session_state["aogx_composer"] = submission("halo kedua", id="chat-2")
    app.run()

    assert not app.exception
    # Saat provider dipanggil, pesan pengguna sudah dirender (punya id) dan
    # dock 'Thinking' sudah dikirim ke browser.
    assert seen["last_message_indexed"] is True
    assert seen["user_marker_rendered"] is True
    assert seen["pending_dock_rendered"] is True
    assert seen["composer_rendered"] is True
    assert [m["role"] for m in app.session_state["aogi_messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    # Flag tertunda tidak boleh tertinggal (kalau tertinggal, jawaban dobel).
    assert "aogi_chat_pending" not in app.session_state
    assert "jawaban uji" in app.session_state["aogi_messages"][-1]["content"]
    # Dock loader hanya selama menunggu — setelah dijawab harus hilang.
    assert not any('aogi-card-dock--think"' in item.value for item in app.markdown)


def test_write_panel_html_streams_lines_then_closes():
    from aogx_build.chat_ui import write_panel_html

    result = write_panel_html("app.py", ["def hi():", "", "<script>x</script>"])
    assert result is not None
    html, duration = result
    assert "\n" not in html  # satu baris agar aman dirender st.markdown
    assert "--aogi-write-dur:" in html
    assert "app.py" in html  # logo loading + nama file di kepala panel
    assert html.count("aogi-write-line") == 3
    assert "animation-delay:0.00s" in html and "animation-delay:0.20s" in html
    assert "&lt;script&gt;" in html and "<script>" not in html  # konten di-escape
    assert duration >= 2.4
    assert write_panel_html("app.py", []) is None


def test_card_html_builders_are_safe_and_single_line():
    from aogx_build.chat_ui import card_html

    state = {
        "answers": {"format": "html", "stack": "htmlcss", "backend": "sqlite", "extras": ["auth"]},
        "features": [{"name": "Login <b>x</b>", "priority": "wajib"}],
        "priorities": {"Login <b>x</b>": "diinginkan"},
    }
    for step in ("format", "stack", "features", "backend", "extras"):
        html = card_html(step, state)
        assert html and "\n" not in html  # satu baris agar aman dirender st.markdown
        assert 'class="aogi-card"' in html
    features_html = card_html("features", state)
    assert "<b>x</b>" not in features_html and "&lt;b&gt;x&lt;/b&gt;" in features_html
    assert "Wajib" in features_html and "Diinginkan" in features_html and "Nanti" in features_html
    assert "selected" in card_html("format", state)  # pilihan tersimpan tampil terpilih
    done = card_html("format", state, done=True)
    assert "aogi-card done" in done and "data-act" not in done  # kartu terjawab tanpa tombol
    assert card_html("unknown-step", state) == ""


def test_composer_kit_injection_cannot_deadlock_on_kit_flag():
    """Regresi bug 'kartu & tombol tidak bisa dipencet'.

    Composer sempat menyetel ``window.parent.__aogiChatUi = true`` SEBELUM
    menyuntik skrip kit, lalu kit langsung ``if(window.__aogiChatUi) return;`` —
    kit selalu keluar tanpa memasang listener click sehingga kartu interaksi
    dan action bar mati total di browser (pytest tetap lulus karena sisi Python
    tidak memakai JS). Kontraknya: composer memakai flag suntiknya sendiri
    (``__aogiKitInjected``), kit memakai guard versi sendiri.
    """
    composer = (ROOT / "aogx_build" / "composer" / "index.html").read_text(encoding="utf-8")
    # Composer tidak boleh menyentuh flag milik kit (akar deadlock lama).
    assert "parent.__aogiChatUi" not in composer
    # Flag suntik punya composer, terpisah dari guard kit.
    assert "parent.__aogiKitInjected" in composer
    assert "if(window.__aogiKitInjected" not in composer  # composer tidak membaca guard kit
    # Guard kit harus versi-bernilai (menyembuhkan halaman yang masih stale).
    assert "if(window.__aogiChatUi === 'v7') return;" in composer
    assert "window.__aogiChatUi = 'v7';" in composer
    # Kontrak pembacaan kit terhadap markup kartu (lihat tests/js/kit_harness.js).
    assert "aogiCardSend" in composer
    assert ".aogi-card-opt, .aogi-card-li, .aogi-card-chip" in composer
    assert "closest('[data-act]')" in composer
    # Animasi masuk dikendalikan JS per token kartu, bukan atribut sekali-pakai
    # (atribut lama bisa hilang sebelum animasi jalan → kartu kedua tak muncul).
    assert "data-aogi-card" in composer
    assert "aogi-dock-in" in composer
    # Debu rontok ke bawah saat kartu dijawab.
    assert "aogi-dust-layer" in composer
    assert "--fall" in composer
    # Komposer melaporkan posisi kotak input (bukan kontainer komponen) ke kit.
    assert "__aogiComposerBox" in composer
    # Skrip komposer di dalam iframe tidak boleh menyentuh DOM Streamlit induk;
    # hanya kit yang boleh membaca struktur halaman (stMarkdown/stElementContainer).
    composer_main = composer.rsplit("<script>", 1)[-1]
    assert "stElementContainer" not in composer_main
    # Action bar: teks pesan dicari dari struktur DOM Streamlit yang sebenarnya.
    assert "function bodyAfter(" in composer
    assert "bodyAfter" in composer
    assert "aogi-toast" in composer


def test_composer_padding_is_click_through_while_dock_is_open():
    """Bug: tombol kartu di atas kolom input tidak bisa diklik.

    Komposer adalah iframe dengan padding transparan 124px di atas kotak input
    (tempat panel lampiran/pengaturan). Iframe tetap menangkap klik di seluruh
    rect-nya, jadi tombol kartu yang menumpang di area itu mati. Solusinya:
    potong area itu dengan ``clip-path`` (memotong hit-test juga) selama ada
    dock, dan biarkan utuh saat panel komposer terbuka.
    """
    from aogx_build.sidebar import _css

    css = _css(True)
    assert "html.aogi-dock-open:not(.aogi-composer-panel)" in css
    assert 'iframe{clip-path:inset(var(--aogi-composer-padtop,124px) 0 0 0)}' in css
    # Kontainer elemen komposer juga harus ikut dipotong: div pembungkus iframe
    # tetap menangkap klik walau iframe-nya sudah dipotong.
    assert ':has(iframe[title$="aogx_composer"]),' in css
    # Nilai padding tidak boleh di-hardcode: komposer melaporkan posisi kotak input.
    assert "--aogi-composer-padtop" in css
    composer = (ROOT / "aogx_build" / "composer" / "index.html").read_text(encoding="utf-8")
    assert "--aogi-composer-padtop" in composer
    assert "aogi-composer-panel" in composer
    # Kit menandai halaman induk selama dock tampil.
    assert "aogi-dock-open" in composer


def test_main_container_reserves_room_for_floating_composer():
    """Bug: baris log/status build terakhir tertutup kolom input.

    Kolom input melayang di dasar viewport setinggi ±300px (124px area panel
    lampiran/pengaturan + 146px kotak input + jeda), sedangkan area scroll hanya
    punya padding bawah bawaan. Akibatnya baris log terakhir tidak pernah bisa
    digulir ke atas kolom input — tertutup selamanya.
    """
    from aogx_build.sidebar import _css

    css = _css(True)
    # Padding bawah area scroll memakai tinggi kolom input yang dilaporkan kit,
    # dengan 300px sebagai cadangan bila JS belum jalan.
    assert (
        '[data-testid="stMainBlockContainer"]{padding-bottom:var(--aogi-composer-space,300px)!important}'
        in css
    )
    # Kit mengikuti pertumbuhan konten (log build bertambah tanpa pesan baru).
    composer = (ROOT / "aogx_build" / "composer" / "index.html").read_text(encoding="utf-8")
    assert "function contentHeight(" in composer
    assert "lastScrollHeight" in composer
    # Ruang dihitung dari posisi kotak input sebenarnya, bukan angka tetap.
    assert "function reportSpace(" in composer
    assert "--aogi-composer-space" in composer


def test_thinking_phase_hides_hero_before_card_dock(monkeypatch):
    """Bug: logo + judul masih tampil saat 'Thinking…' menimpanya.

    Jeda thinking dulu berjalan di run yang sama dengan render hero, sehingga
    loader melayang di atas logo & judul. Sekarang fase thinking punya run
    sendiri: hero tidak dirender selama loader tampil.
    """
    import streamlit as st

    # app.py memanggil st.set_page_config di awal setiap script run, jadi bisa
    # dipakai sebagai penanda batas run untuk memeriksa "run yang sama".
    runs: list[list[str]] = []
    original_markdown = st.markdown
    original_config = st.set_page_config

    def config_spy(*args: object, **kwargs: object) -> object:
        runs.append([])
        return original_config(*args, **kwargs)

    def markdown_spy(body: object, *args: object, **kwargs: object) -> object:
        if isinstance(body, str) and runs:
            runs[-1].append(body)
        return original_markdown(body, *args, **kwargs)

    monkeypatch.setattr(st, "set_page_config", config_spy)
    monkeypatch.setattr(st, "markdown", markdown_spy)

    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogi_think_seconds"] = 0.05  # fase thinking tetap berjalan
    app.session_state["aogx_composer"] = submission(
        "Dashboard untuk toko kelontong", mode="build", target="react", id="think"
    )
    app.run()
    assert not app.exception

    hero_mark = "Want to build an app or design something today?"
    think_mark = 'class="aogi-card-dock aogi-card-dock--think"'
    hero_runs = [index for index, run in enumerate(runs) if any(hero_mark in body for body in run)]
    think_runs = [index for index, run in enumerate(runs) if any(think_mark in body for body in run)]
    assert hero_runs, "hero tampil saat layar belum punya pesan"
    assert think_runs, "fase thinking harus tampil sebagai dock"
    # Bug: hero (logo + judul) masih dirender pada run yang sama dengan loader.
    assert not (set(hero_runs) & set(think_runs))
    # Sesudah fase thinking, kartu pertama menggantikan loader.
    assert "aogi_think" not in app.session_state
    assert app.session_state["aogi_wizard"]["step"] == "format"
    assert not any('aogi-card-dock--think"' in item.value for item in app.markdown)


def test_card_messages_render_as_html_not_raw_text(monkeypatch):
    """Kartu (aktif & beku) harus dirender dengan unsafe_allow_html.

    Kartu terjawab dipindah oleh ``_freeze_card`` ke ``content`` dengan key
    ``card`` dilepas — tanpa ``unsafe_allow_html``, ``st.markdown`` menescape
    HTML-nya dan kartu tampil sebagai kode mentah di chat ("semua kartu
    interaktifnya malah jadi kode"). Pesan teks biasa tetap aman (di-escape).
    """
    import streamlit as st

    from aogx_build.chat_ui import card_html

    calls: list[tuple[str, dict[str, object]]] = []
    original = st.markdown

    def spy(body: object, *args: object, **kwargs: object) -> object:
        if isinstance(body, str):
            calls.append((body, dict(kwargs)))
        return original(body, *args, **kwargs)

    monkeypatch.setattr(st, "markdown", spy)

    frozen = card_html("stack", {"answers": {"format": "html", "stack": "react"}}, done=True)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30)
    app.session_state["aogi_wizard"] = {
        "step": "format",
        "instruction": "buat web",
        "target": "react",
        "preselect": "html",
        "answers": {},
        "features": [],
        "priorities": {},
    }
    app.session_state["aogi_messages"] = [
        {"role": "assistant", "content": frozen, "id": "m-frozen", "ts": 1.0},
        {"role": "assistant", "content": "", "card": "format", "id": "m-active", "ts": 2.0},
        {"role": "assistant", "content": "jawaban biasa", "id": "m-text", "ts": 3.0},
    ]
    app.run()
    assert not app.exception

    card_calls = [(body, kwargs) for body, kwargs in calls if "aogi-card" in body]
    assert len(card_calls) >= 2, "kartu beku + kartu aktif harus ikut dirender"
    for body, kwargs in card_calls:
        assert kwargs.get("unsafe_allow_html") is True, body[:80]
    text_calls = [kwargs for body, kwargs in calls if body == "jawaban biasa"]
    assert text_calls and not any(kwargs.get("unsafe_allow_html") for kwargs in text_calls)
    # Kartu beku memakai HTML tersimpan (pilihan selected tetap ada), bukan rebuild kosong.
    frozen_body = next(body for body, _ in card_calls if 'data-step="stack"' in body)
    assert "aogi-card done" in frozen_body and "selected" in frozen_body


def test_project_name_is_derived_from_request_not_command_slug(client):
    """Nama proyek harus "Kalkulator", bukan slug perintah (buatkan-saya-...)."""
    response = client.post(
        "/api/projects",
        json={"instruction": "buatkan saya aplikasi kalkulator", "target": "static-web", "auto_start": False},
    )
    assert response.status_code == 201
    assert response.json()["name"] == "Kalkulator"
    explicit = client.post(
        "/api/projects",
        json={"name": "Kalkulatorku", "instruction": "buatkan aplikasi kalkulator", "target": "static-web", "auto_start": False},
    )
    assert explicit.status_code == 201
    assert explicit.json()["name"] == "Kalkulatorku"  # nama eksplisit tetap dipakai


def test_derive_project_name_cases():
    from aogx_build.utils import derive_project_name

    assert derive_project_name("buatkan aplikasi kalkulator") == "Kalkulator"
    assert derive_project_name("Buat website profil sekolah") == "Profil Sekolah"
    assert derive_project_name("buatkan saya aplikasi toko online dengan login") == "Toko Online Login"
    assert derive_project_name("") == "Aplikasi Saya"
    # Nama harus berupa nama aplikasi, bukan instruksi/perintah yang ditempel.
    assert derive_project_name("buatkan saya aplikasi chatbot") == "Chatbot"
    assert derive_project_name("/react buatkan aplikasi kasir") == "Kasir"
    assert derive_project_name("buatkan dashboard keuangan dengan SQLite") == "Dashboard Keuangan SQLite"
    # Kata pengisi/pertanyaan tidak boleh jadi nama (dulu menjadi "Nggak").
    assert derive_project_name("bisa buat aplikasi nggak") == "Aplikasi Saya"
    assert derive_project_name("kamu bisa buat aplikasi nggak?") == "Aplikasi Saya"


def test_progress_step_counter_texts_are_removed():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "Menampilkan langkah" not in source
    assert "Proses berikutnya" not in source


def test_run_guide_text_covers_cara_jalankan_and_langkah_berikutnya():
    from aogx_build.chat_ui import RUN_STEPS, run_guide_text

    assert set(RUN_STEPS) == {"static-web", "streamlit-github", "flask", "fastapi", "react", "nextjs"}
    guide = run_guide_text("static-web")
    assert "**Cara menjalankan:**" in guide and "index.html" in guide
    assert "**Langkah selanjutnya:**" in guide and "Unduh source code" in guide
    assert "streamlit run app.py" in run_guide_text("streamlit-github")
    assert "npm run dev" in run_guide_text("react")
    assert "index.html" in run_guide_text("unknown-target")  # fallback


def test_status_notifications_are_compact_chips_not_big_boxes():
    """Notifikasi merah/kuning harus chip kecil, bukan kotak selebar halaman."""
    from aogx_build.chat_ui import alert_html

    long_error = (
        "Tidak ada patch otomatis yang aman untuk 14 temuan terbuka; "
        "perbaikan manual diperlukan dan detailnya tersimpan di daftar bug."
    )
    error = alert_html(long_error, kind="error")
    assert 'class="aogi-alert aogi-alert--error"' in error
    assert "role=\"status\"" in error
    assert 'title="' in error  # teks lengkap tetap tersedia
    # Teks tampilan dipotong supaya chip tetap satu baris.
    assert len(error) < len(long_error) + 400
    assert "…" in error

    warning = alert_html("Run berakhir: Needs Attention", kind="warning", label="Status")
    assert 'aogi-alert--warning' in warning
    assert ">Status<" in warning

    # HTML dari luar aplikasi tidak boleh lolos mentah.
    injected = alert_html('<script>alert(1)</script>', kind="error")
    assert "<script>" not in injected

    css = (ROOT / "aogx_build" / "chat_ui.css").read_text()
    assert ".aogi-alert{" in css and ".aogi-alert--error" in css and ".aogi-alert--warning" in css
    # Chip pakai ukuran font kecil dan inline-flex (bukan blok penuh).
    assert "inline-flex" in css.split(".aogi-alert{")[1].split("}")[0]


def _sample_bugs():
    return [
        {"title": "Kemungkinan SQL interpolation", "severity": "medium", "status": "open", "file_path": "app.py", "line_number": 36, "description": "Pola berisiko ditemukan pada baris 36."},
        {"title": "Logika saldo salah", "severity": "high", "status": "open", "file_path": "src/App.jsx", "line_number": 12, "description": "Total tidak dijumlahkan saat item dihapus."},
        {"title": "Sudah diperbaiki", "severity": "critical", "status": "resolved", "file_path": "x.py", "description": "abaikan"},
    ]


def test_findings_list_puts_blocking_first_with_file_and_detail():
    from aogx_build.chat_ui import findings_html

    html = findings_html(_sample_bugs())

    assert "Temuan terbuka · 2" in html  # temuan resolved tidak ikut
    assert "1 blocking" in html
    # Blocking dirender lebih dulu daripada temuan medium.
    assert html.index("Logika saldo salah") < html.index("Kemungkinan SQL interpolation")
    assert "Blocking" in html and "Non-blocking" in html
    assert "src/App.jsx:12" in html and "app.py:36" in html
    assert "Total tidak dijumlahkan saat item dihapus." in html
    assert "Sudah diperbaiki" not in html


def test_findings_html_escapes_untrusted_text():
    from aogx_build.chat_ui import findings_html

    html = findings_html(
        [{"title": "<script>alert(1)</script>", "severity": "high", "status": "open", "file_path": "a.js", "description": "<img src=x>"}]
    )
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<img" not in html


def test_bug_report_markdown_lists_every_open_finding():
    from aogx_build.chat_ui import bugs_markdown

    report = bugs_markdown("Kasir", _sample_bugs())

    assert report.startswith("# BUG_REPORT — Kasir")
    assert "Total temuan terbuka: **2**" in report
    assert "| 1 | High | ya | src/App.jsx:12 | Logika saldo salah |" in report
    assert "**Saran perbaikan:**" not in report  # tidak mengarang saran
    assert "AOGI.Build tidak menjalankan aplikasi" in report


def test_finished_run_shows_findings_panel_below_log(client):
    """Temuan + tombol unduh muncul di pesan status akhir, bukan cuma di log."""
    from aogx_build.db import db
    from aogx_build.utils import new_id, now_iso

    project_id = client.post(
        "/api/projects", json={"instruction": "buatkan aplikasi kasir", "auto_start": False}
    ).json()["id"]
    db.insert(
        "bugs",
        {
            "id": new_id("bug"),
            "project_id": project_id,
            "title": "Logika saldo salah",
            "description": "Total tidak dijumlahkan saat item dihapus.",
            "severity": "high",
            "status": "open",
            "file_path": "src/App.jsx",
            "line_number": 12,
            "created_at": now_iso(),
        },
    )

    from aogx_build.config import settings

    workspace = settings.projects_dir / project_id / "workspace" / "src"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "App.jsx").write_text("export default function App() { return null; }\n", encoding="utf-8")

    app = AppTest.from_file(ROOT / "app.py", default_timeout=30)
    app.session_state["aogi_active_project_id"] = project_id
    app.session_state["aogi_messages"] = [
        {
            "role": "assistant",
            "id": "m-finish",
            "content": "Status: **Needs Attention**",
            "log_html": '<div class="aogi-log">log</div>',
            "findings": True,
            "project_id": project_id,
        }
    ]
    app.run()
    assert not app.exception

    rendered = " ".join(str(item.value) for item in app.markdown)
    assert "aogi-findings" in rendered
    assert "Logika saldo salah" in rendered and "src/App.jsx:12" in rendered
    labels = {str(getattr(button, "label", "")) for button in app.get("download_button")}
    assert any("BUG_REPORT.md" in label for label in labels)
    assert any("ZIP" in label for label in labels)
