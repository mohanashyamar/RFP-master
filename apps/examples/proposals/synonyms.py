"""Proposals example vertical — synonym variants for query expansion."""

from __future__ import annotations

PROPOSAL_SYNONYM_VARIANTS: dict[str, tuple[str, ...]] = {
    "certification": (
        "ISO 27001 SOC 2 security compliance certifications",
        "industry compliance certifications standards",
    ),
    "certifications": (
        "ISO 27001 SOC 2 security compliance certifications",
        "industry compliance certifications standards",
    ),
    "compliance": (
        "security risk compliance regulatory requirements",
        "ISO SOC GDPR PCI HIPAA compliance standards",
    ),
    "security": (
        "information security risk compliance controls",
        "security certifications audits penetration testing",
    ),
    "soc": ("SOC 2 Type II audit compliance report",),
    "iso": ("ISO 27001 information security management certification",),
    "gdpr": ("GDPR data protection privacy compliance",),
    "hipaa": ("HIPAA healthcare data compliance",),
    "pci": ("PCI DSS payment card compliance",),
    "audit": ("security audit compliance assessment",),
    "penetration": ("penetration testing security assessment",),
    "disaster": ("disaster recovery business continuity",),
    "recovery": ("disaster recovery backup business continuity",),
    "sla": ("service level agreement uptime support",),
    "offshore": ("offshore delivery model governance security",),
    "remote": ("remote work security VPN access controls",),
}

PROPOSAL_TEMPLATE_TRIGGERS = frozenset({
    "compliance", "certification", "security", "soc", "iso", "gdpr",
    "hipaa", "pci", "audit", "sla", "policy", "proposal", "requirement",
})


def proposal_template_variants(query: str) -> list[str]:
    """Domain templates for proposal-style knowledge bases."""
    return [
        f"company policy on {query}",
        f"previous proposal answer about {query}",
        f"compliance certification requirement {query}",
        f"technical specification {query}",
    ]
