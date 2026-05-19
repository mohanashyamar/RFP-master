"""Context formatters for tool and LLM output."""

from local_rag.formatting.xml_delimited import XmlDelimitedFormatter, compile_xml_context

__all__ = ["XmlDelimitedFormatter", "compile_xml_context"]
