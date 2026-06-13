"""Proposals example vertical — import explicitly in tests or custom deployments."""

from apps.examples.proposals.synonyms import (
    PROPOSAL_SYNONYM_VARIANTS,
    PROPOSAL_TEMPLATE_TRIGGERS,
    proposal_template_variants,
)
from local_rag.query_expansion import register_domain_templates, register_synonym_variants

register_synonym_variants(PROPOSAL_SYNONYM_VARIANTS)
register_domain_templates(PROPOSAL_TEMPLATE_TRIGGERS, proposal_template_variants)
