"""Starter platform + library design templates."""

from __future__ import annotations

from typing import Any

from local_rag.design.schema import default_platform_design

TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "corporate-kb",
        "label": "Corporate knowledge base",
        "description": "Single org, general division, default local models.",
        "platform": None,
    },
    {
        "id": "rfp-desk",
        "label": "RFP response desk",
        "description": "Org with proposals library and balanced quality defaults.",
        "platform": None,
    },
]


def get_template(template_id: str) -> dict[str, Any] | None:
    for item in TEMPLATES:
        if item["id"] == template_id:
            design = default_platform_design(item["label"].split()[0])
            if template_id == "rfp-desk":
                struct = design.blocks["structure"]
                struct["nodes"].append({
                    "id": "lib-rfp",
                    "type": "collection",
                    "display_name": "Proposals",
                    "parent_id": "org-root",
                    "sort_order": 0,
                    "project_id": "proposals",
                })
            return {
                "id": item["id"],
                "label": item["label"],
                "description": item["description"],
                "platform_design": design.to_dict(),
            }
    return None


def list_templates() -> list[dict[str, Any]]:
    return [{"id": t["id"], "label": t["label"], "description": t["description"]} for t in TEMPLATES]
