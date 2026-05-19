"""Smoke tests for framework package surface (no model download)."""

import unittest


class TestFrameworkImports(unittest.TestCase):
    def test_public_exports(self) -> None:
        import local_rag
        self.assertTrue(hasattr(local_rag, "RetrievalEngine"))
        self.assertTrue(hasattr(local_rag, "IngestPipeline"))
        self.assertEqual(local_rag.__version__, "0.1.0")

    def test_settings_schema(self) -> None:
        from local_rag.settings_schema import ALLOWED_CONFIG_KEYS, BUILTIN_DEFAULTS
        self.assertIn("COLLECTION_NAME", ALLOWED_CONFIG_KEYS)
        self.assertEqual(BUILTIN_DEFAULTS["COLLECTION_NAME"], "rfp_knowledge")

    def test_xml_formatter_neutral(self) -> None:
        from local_rag.formatting.xml_delimited import XmlDelimitedFormatter
        fmt = XmlDelimitedFormatter(root_tag="test_root")
        out = fmt.format([])
        self.assertIn("<test_root>", out)


if __name__ == "__main__":
    unittest.main()
