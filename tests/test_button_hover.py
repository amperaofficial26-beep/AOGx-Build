from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_hover_elevation_is_loaded_for_app_and_composer_buttons():
    app_styles = (ROOT / "aogx_build" / "button_hover.css").read_text(encoding="utf-8")
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")
    composer_source = (ROOT / "aogx_build" / "composer" / "index.html").read_text(encoding="utf-8")

    assert "button_hover.css" in app_source
    assert ".stApp button:not(:disabled):hover" in app_styles
    assert "transform:translateY(-2px) scale(1.015)" in app_styles
    assert "prefers-reduced-motion:reduce" in app_styles
    assert "button:not(:disabled):hover{transform:translateY(-2px) scale(1.015)" in composer_source
