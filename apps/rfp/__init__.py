"""RFP reference product on local_rag."""

from apps.rfp.synonyms import RFP_SYNONYM_VARIANTS
from local_rag.query_expansion import register_synonym_variants

register_synonym_variants(RFP_SYNONYM_VARIANTS)
