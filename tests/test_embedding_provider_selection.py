import unittest

from local_rag.index.embedding_functions import get_selected_embedding_model
from local_rag.project.manifest import new_project_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.runtime_config.snapshot import RuntimeSnapshot


class EmbeddingProviderSelectionTestCase(unittest.TestCase):
    def test_embedding_model_uses_config_embedding_model(self) -> None:
        from local_rag import config
        self.assertEqual(get_selected_embedding_model(), config.EMBEDDING_MODEL)

    def test_embedding_model_uses_request_snapshot(self) -> None:
        from local_rag import config

        manifest = new_project_manifest("scoped-kb", org_id="test-org")
        manifest.merge_stack_slice({
            "embedding": {
                "provider": "model_server",
                "model": "BAAI/bge-base-en-v1.5",
                "family": "bge",
            },
        })
        snapshot = RuntimeSnapshot.from_values({
            "EMBEDDING_MODEL": "BAAI/bge-base-en-v1.5",
        })
        with project_runtime_scope(manifest, snapshot):
            self.assertEqual(
                get_selected_embedding_model(),
                "BAAI/bge-base-en-v1.5",
            )
        self.assertEqual(get_selected_embedding_model(), config.EMBEDDING_MODEL)


if __name__ == "__main__":
    unittest.main()
