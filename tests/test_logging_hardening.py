"""Unit tests for production logging hardening (JSON dedup, redaction, levels, async queue)."""

from __future__ import annotations

import logging
import sys
from logging.handlers import QueueHandler
from pathlib import Path

import pytest
from rich.logging import RichHandler

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def test_redact_sensitive_log_message_covers_jwt_cookies_oauth_and_secrets() -> None:
    from local_rag.logger import redact_sensitive_log_message

    jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyLTEyMyJ9.sig_Part-99"
    raw = (
        f"jwt={jwt} "
        "Bearer supersecret.bearer.tok "
        "user alice@example.com "
        "api_key=sk_live_12345 "
        "https://app.example.com/callback?code=oauthCode123&state=st456&access_token=at789&refresh_token=rt000&id_token=id111\n"
        "Cookie: session=abc123; sid=xyz\n"
        "Set-Cookie: session=abc123; HttpOnly; Secure"
    )
    out = redact_sensitive_log_message(raw)
    assert jwt not in out
    assert "[REDACTED_JWT]" in out
    assert "supersecret.bearer.tok" not in out
    assert "Bearer [REDACTED]" in out
    assert "alice@example.com" not in out
    assert "ali***@***" in out
    assert "sk_live_12345" not in out
    assert "oauthCode123" not in out
    assert "st456" not in out
    assert "at789" not in out
    assert "rt000" not in out
    assert "id111" not in out
    assert "?code=[REDACTED]&state=[REDACTED]&access_token=[REDACTED]&refresh_token=[REDACTED]&id_token=[REDACTED]" in out
    assert "session=abc123" not in out
    assert "Cookie: [REDACTED]" in out
    assert "Set-Cookie: [REDACTED]" in out


def test_json_payload_and_filter_redact_exc_info() -> None:
    from local_rag.logger import SensitiveDataFilter, build_json_log_payload

    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI0MiJ9.secretSig123"
    try:
        raise RuntimeError(f"boom for bob@example.com with {jwt} and ?code=leak999")
    except RuntimeError:
        exc_info = sys.exc_info()

    record = logging.LogRecord("smartd", logging.ERROR, __file__, 10, "failed", (), exc_info)
    payload = build_json_log_payload(record)
    assert "exc" in payload
    assert "bob@example.com" not in payload["exc"]
    assert jwt not in payload["exc"]
    assert "leak999" not in payload["exc"]
    assert "[REDACTED_JWT]" in payload["exc"]

    record2 = logging.LogRecord("smartd", logging.ERROR, __file__, 11, "failed", (), exc_info)
    SensitiveDataFilter().filter(record2)
    assert record2.exc_text is not None
    assert "bob@example.com" not in record2.exc_text
    assert jwt not in record2.exc_text


def test_json_mode_suppresses_rich_handler_and_dev_mode_redacts_rich(tmp_path, monkeypatch) -> None:
    import local_rag.logger as logger_mod

    monkeypatch.setattr(logger_mod, "LOG_FILE", tmp_path / "app.log")
    test_logger = logging.getLogger("smartd.test.modes")
    try:
        monkeypatch.setenv("LOG_FORMAT", "json")
        monkeypatch.setenv("LOG_LEVEL", "WARNING")
        logger_mod.configure_logger_handlers(test_logger)
        assert any(isinstance(h, logger_mod.JsonStdoutHandler) for h in test_logger.handlers)
        assert not any(isinstance(h, RichHandler) for h in test_logger.handlers)
        assert any(isinstance(h, QueueHandler) for h in test_logger.handlers)
        for h in test_logger.handlers:
            assert h.level == logging.WARNING

        monkeypatch.setenv("LOG_FORMAT", "text")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        logger_mod.configure_logger_handlers(test_logger)
        rich_handlers = [h for h in test_logger.handlers if isinstance(h, RichHandler)]
        assert len(rich_handlers) == 1
        assert any(isinstance(f, logger_mod.SensitiveDataFilter) for f in rich_handlers[0].filters)
        assert not any(isinstance(h, logger_mod.JsonStdoutHandler) for h in test_logger.handlers)
        for h in test_logger.handlers:
            assert h.level == logging.DEBUG
    finally:
        logger_mod.configure_logger_handlers(logger_mod.log)


def test_queue_listener_flushes_and_rotates_app_log(tmp_path, monkeypatch) -> None:
    import local_rag.logger as logger_mod

    app_log = tmp_path / "app.log"
    monkeypatch.setattr(logger_mod, "LOG_FILE", app_log)
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    try:
        logger_mod.configure_logger_handlers(logger_mod.log)
        logger_mod.log.info("hello alice@example.com api_key=topsecret")
        logger_mod.flush_app_log_queue()
        content = app_log.read_text(encoding="utf-8")
        assert "ali***@***" in content
        assert "alice@example.com" not in content
        assert "topsecret" not in content
        assert logger_mod.rotate_app_log_file() is True
        assert (tmp_path / "app.log.1").exists()
    finally:
        logger_mod.configure_logger_handlers(logger_mod.log)


def test_attach_and_detach_project_file_handler_works(tmp_path, monkeypatch) -> None:
    import local_rag.logger as logger_mod
    from local_rag.logging_config import (
        attach_project_file_handler,
        detach_project_file_handler,
    )

    monkeypatch.setattr(logger_mod, "_cached_log_dir", tmp_path)
    project_id = "proj-hardening-test"
    try:
        attach_project_file_handler(project_id)
        proj_log = tmp_path / "projects" / f"{project_id}.log"
        assert proj_log.exists()
    finally:
        detach_project_file_handler(project_id)
