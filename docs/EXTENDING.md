# Extending local_rag

## Application lifecycle (0.2+)

```python
from local_rag import RAGApp, RetrievalEngine

app = RAGApp()
app.startup()  # merges config, builds RAGContext, preloads models
engine = app.retrieval_engine()
outcome = engine.search("your question")
app.shutdown()
```

FastAPI apps created via `create_bench_app()` call `RAGApp.startup()` in lifespan automatically.

## Custom parser (plugins)

```python
from pathlib import Path
from local_rag.contracts.parser import Chunk
from local_rag.plugins.decorators import register_parser

@register_parser(".rtf")
class RtfParser:
    def parse(self, path: Path) -> list[Chunk]:
        return [Chunk(text=path.read_text(encoding="utf-8", errors="ignore"), metadata={"source": path.name})]

    def supported_extensions(self) -> frozenset[str]:
        return frozenset({".rtf"})
```

Register in your package `pyproject.toml`:

```toml
[project.entry-points."local_rag.parsers"]
rtf = "my_pkg.parsers:RtfParser"
```

## ContextFormatter

Use `XmlDelimitedFormatter` with custom `root_tag` and `preamble_lines`:

```python
from local_rag.formatting.xml_delimited import XmlDelimitedFormatter

formatter = XmlDelimitedFormatter(root_tag="legal_reference_materials")
text = formatter.format(results)
```

## Query synonyms

Register at app import:

```python
from local_rag.query_expansion import register_synonym_variants

register_synonym_variants({"gdpr": ("GDPR privacy compliance",)})
```

RFP reference: `apps/rfp/synonyms.py`.

## Settings and RAGConfig

```python
from local_rag import RAGApp, RetrievalEngine, Settings

engine = RetrievalEngine.from_settings(Settings(collection_name="legal_kb"))
engine.bootstrap()
```

Frozen config: `from local_rag.core.config_builder import RAGConfigBuilder` → `RAGConfigBuilder.from_env()`.

## Ingest

```python
from local_rag import RAGApp, IngestPipeline

app = RAGApp()
app.startup()
app.ingest_pipeline().run([paths], clean_first=False)
```

## MCP adapter

```python
from local_rag.adapters.mcp import create_mcp_server
from local_rag import RAGApp

app = RAGApp()
app.startup()
mcp = create_mcp_server("My KB", instructions="...", engine=app.retrieval_engine())
```

See `examples/minimal/mcp_server.py`.

## Stable contracts

Implement against `local_rag.contracts` (`EmbeddingProvider`, `VectorStore`, `Reranker`, etc.). Provider code under `local_rag.providers/` is internal and may change between minor versions.
