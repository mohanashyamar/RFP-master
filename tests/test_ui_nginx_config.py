"""UI nginx template serves compressed, cacheable hashed assets."""

from pathlib import Path

_TEMPLATE = Path(__file__).resolve().parents[1] / "docker" / "ui" / "nginx.conf.template"


def test_ui_nginx_enables_gzip_and_hashed_asset_caching() -> None:
    text = _TEMPLATE.read_text(encoding="utf-8")
    assert "gzip on;" in text
    assert "application/javascript" in text
    assert 'Cache-Control "public, max-age=31536000, immutable"' in text
    assert "location /assets/" in text
    assert 'Cache-Control "no-cache"' in text
