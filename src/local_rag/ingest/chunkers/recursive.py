"""LangChain-compatible splitter backed by RecursiveCharacterTextSplitter."""

from __future__ import annotations

from langchain_core.documents import Document

from local_rag.ingest.chunking_helpers import make_token_splitter


class RecursiveDocumentSplitter:
    """Default prose splitter (header-aware documents via LangChain)."""

    def split_text(self, text: str) -> list[str]:
        return make_token_splitter().split_text(text)

    def split_documents(self, documents: list[Document]) -> list[Document]:
        return make_token_splitter().split_documents(documents)
