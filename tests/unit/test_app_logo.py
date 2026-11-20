"""Unit tests for the ShiokMart CS Assist light/dark mode header logos."""

from pathlib import Path
from PIL import Image


ASSETS_DIR = Path(__file__).resolve().parents[2] / "shiokmart" / "assets"
APP_FILE = Path(__file__).resolve().parents[2] / "shiokmart" / "app.py"


def test_logo_assets_exist_with_transparent_backgrounds():
    """Both light and dark logo PNGs must exist, be RGBA, and have transparent corners."""
    light_path = ASSETS_DIR / "logo_light.png"
    dark_path = ASSETS_DIR / "logo_dark.png"
    assert light_path.exists(), f"Missing {light_path}"
    assert dark_path.exists(), f"Missing {dark_path}"

    with Image.open(light_path) as light_img, Image.open(dark_path) as dark_img:
        assert light_img.mode == "RGBA"
        assert dark_img.mode == "RGBA"
        assert light_img.size == dark_img.size
        assert light_img.width > light_img.height
        assert light_img.getpixel((0, 0))[3] == 0
        assert dark_img.getpixel((0, 0))[3] == 0


def test_dark_and_light_logos_have_theme_appropriate_wordmark_contrast():
    """Light logo uses dark slate text; dark logo uses crisp off-white text."""
    with Image.open(ASSETS_DIR / "logo_light.png") as light_img, Image.open(
        ASSETS_DIR / "logo_dark.png"
    ) as dark_img:
        light_dark_pixels = sum(
            1
            for r, g, b, a in light_img.getdata()
            if a > 200 and r < 80 and g < 80 and b < 90
        )
        dark_white_pixels = sum(
            1
            for r, g, b, a in dark_img.getdata()
            if a > 200 and r > 220 and g > 220 and b > 220
        )
        assert light_dark_pixels > 1000
        assert dark_white_pixels > 1000


def test_app_wires_theme_aware_logo_with_title_fallback():
    """app.py selects logo_dark.png for internal mode, logo_light.png for external mode."""
    source = APP_FILE.read_text(encoding="utf-8")
    assert 'filename = "logo_dark.png" if internal_mode else "logo_light.png"' in source
    assert "get_logo_path(bool(st.session_state.internal_review_mode))" in source
    assert 'st.title("ShiokMart CS Assist")' in source


def test_favicon_asset_and_page_config_wiring():
    """shiokmart-icon.ico exists as a square ICO and is wired into set_page_config."""
    favicon_path = ASSETS_DIR / "shiokmart-icon.ico"
    assert favicon_path.exists(), f"Missing {favicon_path}"

    with Image.open(favicon_path) as fav_img:
        assert fav_img.format == "ICO"
        assert fav_img.width == fav_img.height

    source = APP_FILE.read_text(encoding="utf-8")
    assert 'FAVICON_PATH = ASSETS_DIR / "shiokmart-icon.ico"' in source
    assert 'page_icon=str(FAVICON_PATH) if FAVICON_PATH.exists() else "🛒"' in source
