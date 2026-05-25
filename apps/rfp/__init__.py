"""RFP reference product on local_rag."""

from apps.rfp.synonyms import RFP_SYNONYM_VARIANTS, RFP_TEMPLATE_TRIGGERS, rfp_template_variants
from local_rag.query_expansion import register_rfp_templates, register_synonym_variants

register_synonym_variants(RFP_SYNONYM_VARIANTS)
register_rfp_templates(RFP_TEMPLATE_TRIGGERS, rfp_template_variants)
