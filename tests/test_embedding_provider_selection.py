import unittest

from local_rag.index.embedding_functions import (
    get_selected_embedding_model,
    get_selected_embedding_provider,
)


class EmbeddingProviderSelectionTestCase(unittest.TestCase):
    def test_embedding_provider_is_always_local(self) -> None:
        self.assertEqual(get_selected_embedding_provider(), "local")

    def test_embedding_model_uses_config_embedding_model(self) -> None:
        from local_rag import config
        self.assertEqual(get_selected_embedding_model(), config.EMBEDDING_MODEL)


if __name__ == "__main__":
    unittest.main()
