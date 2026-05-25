"""Gemini embeddings send API key in header, not URL."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.cloud.embeddings import gemini as gemini_mod


def test_embed_gemini_uses_header_not_query_key() -> None:
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"embeddings": [{"values": [1.0, 0.0]}]}
    with (
        patch.object(
            gemini_mod,
            "runtime_str",
            lambda key, default="": "secret-key" if key == "GEMINI_API_KEY" else default,
        ),
        patch("httpx.post", return_value=mock_resp) as post_mock,
    ):
        vectors = gemini_mod.embed_gemini(["hello"], is_query=False, gemini_model="text-embedding-004")
    assert len(vectors) == 1
    post_mock.assert_called_once()
    url = post_mock.call_args.args[0]
    headers = post_mock.call_args.kwargs["headers"]
    assert "key=" not in url
    assert headers["x-goog-api-key"] == "secret-key"
