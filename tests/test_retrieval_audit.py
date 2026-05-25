"""Tests for structured retrieval audit logging."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local_rag.retrieval_audit import log_retrieval_event


class TestRetrievalAudit(unittest.TestCase):
    def test_writes_jsonl_when_enabled(self) -> None:
        from local_rag import config

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "retrieval_audit.jsonl"
            with patch.object(config, "RETRIEVAL_AUDIT_ENABLED", True):
                with patch.object(config, "LOG_DIR", Path(tmp)):
                    log_retrieval_event(
                        tool="search_rfp_knowledge",
                        query="security policy encryption",
                        status="ok",
                        result_count=2,
                        sources=["policy.pdf"],
                        top_score=0.82,
                    )
            lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            entry = json.loads(lines[0])
            self.assertEqual(entry["tool"], "search_rfp_knowledge")
            self.assertEqual(entry["result_count"], 2)
            self.assertEqual(entry["sources"], ["policy.pdf"])
            self.assertNotIn("security policy", entry.get("query", ""))

    def test_skips_when_disabled(self) -> None:
        from local_rag import config

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(config, "RETRIEVAL_AUDIT_ENABLED", False):
                with patch.object(config, "LOG_DIR", Path(tmp)):
                    log_retrieval_event(
                        tool="search_rfp_knowledge",
                        query="q",
                        status="ok",
                        result_count=0,
                        sources=[],
                    )
            self.assertFalse((Path(tmp) / "retrieval_audit.jsonl").exists())
