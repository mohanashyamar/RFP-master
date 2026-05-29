"""Tests for optional vector DB at-rest encryption."""

from __future__ import annotations

import base64
import os
import unittest
from unittest.mock import patch

from local_rag.db_crypto import (
    DbEncryptionError,
    decrypt_text,
    encrypt_text,
    is_encrypted_payload,
    prepare_storage_batch,
    reset_key_cache_for_tests,
)


def _test_key_b64() -> str:
    return base64.b64encode(b"x" * 32).decode("ascii")


class TestDbCrypto(unittest.TestCase):
    def setUp(self) -> None:
        reset_key_cache_for_tests()

    def tearDown(self) -> None:
        reset_key_cache_for_tests()

    @patch.dict(os.environ, {"SMARTD_DB_ENCRYPTION_KEY": ""}, clear=False)
    def test_plaintext_roundtrip_when_disabled(self) -> None:
        from local_rag import config

        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", ""):
            reset_key_cache_for_tests()
            plain = "ISO-27001 certification details"
            self.assertEqual(encrypt_text(plain), plain)
            self.assertEqual(decrypt_text(plain), plain)

    @patch.dict(os.environ, {}, clear=False)
    def test_encrypt_decrypt_roundtrip(self) -> None:
        from local_rag import config

        key = _test_key_b64()
        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", key):
            reset_key_cache_for_tests()
            plain = "Confidential RFP pricing table row 42"
            enc = encrypt_text(plain)
            self.assertTrue(is_encrypted_payload(enc))
            self.assertNotEqual(enc, plain)
            self.assertEqual(decrypt_text(enc), plain)

    @patch.dict(os.environ, {}, clear=False)
    def test_prepare_storage_batch_sets_metadata_flag(self) -> None:
        from local_rag import config

        key = _test_key_b64()
        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", key):
            reset_key_cache_for_tests()
            docs, metas = prepare_storage_batch(
                ["hello"],
                [{"source": "a.pdf", "rerank_text": "snippet"}],
            )
            self.assertTrue(is_encrypted_payload(docs[0]))
            self.assertEqual(metas[0].get("db_encrypted"), "true")

    @patch.dict(os.environ, {}, clear=False)
    def test_wrong_key_raises(self) -> None:
        from local_rag import config

        key = _test_key_b64()
        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", key):
            reset_key_cache_for_tests()
            enc = encrypt_text("secret")
        other = base64.b64encode(b"y" * 32).decode("ascii")
        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", other):
            reset_key_cache_for_tests()
            with self.assertRaises(DbEncryptionError):
                decrypt_text(enc)

    @patch.dict(os.environ, {}, clear=False)
    def test_invalid_key_length_raises(self) -> None:
        from local_rag import config

        bad = base64.b64encode(b"short").decode("ascii")
        with patch.object(config, "SMARTD_DB_ENCRYPTION_KEY", bad):
            reset_key_cache_for_tests()
            with self.assertRaises(DbEncryptionError):
                encrypt_text("x")
