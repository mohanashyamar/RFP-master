# Extending local_rag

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

## Settings

```python
from local_rag import RetrievalEngine, Settings

engine = RetrievalEngine.from_settings(Settings(collection_name="legal_kb"))
engine.bootstrap()
```

Tuning profiles: `local_rag.runtime_profiles.profile_env_updates("strict")`.

## Ingest

Call `IngestPipeline.from_env().run([paths], clean_first=False)` from CLI, API, or jobs — no subprocess required.

## MCP adapter

```python
from local_rag.adapters.mcp import create_mcp_server
from local_rag.engine import RetrievalEngine

engine = RetrievalEngine.from_env()
mcp = create_mcp_server("My KB", instructions="...", tools=[my_search_tool])
```

See `examples/minimal/mcp_server.py`.
