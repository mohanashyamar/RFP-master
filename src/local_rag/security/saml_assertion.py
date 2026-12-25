"""SAML assertion condition checks after signature verification."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from xml.etree import ElementTree as ET

SAML_NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
}
_CLOCK_SKEW = timedelta(seconds=60)


def _parse_saml_time(value: str) -> datetime:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("SAML time value is missing.")
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("SAML time value is invalid.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _require_time_window(*, not_before: str | None, not_on_or_after: str | None, now: datetime) -> datetime | None:
    expires_at = None
    if not_before and now + _CLOCK_SKEW < _parse_saml_time(not_before):
        raise ValueError("SAML assertion is not yet valid.")
    if not_on_or_after:
        expires_at = _parse_saml_time(not_on_or_after)
        if now - _CLOCK_SKEW >= expires_at:
            raise ValueError("SAML assertion has expired.")
    return expires_at


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def assertion_element(root: ET.Element) -> ET.Element:
    if root.find(".//saml:EncryptedAssertion", SAML_NS) is not None:
        raise ValueError(
            "Encrypted SAML assertions are not supported. Configure your IdP to send signed, unencrypted assertions."
        )
    if _local(root.tag) == "Assertion":
        return root
    if _local(root.tag) != "Response":
        raise ValueError("SAML signed element must be an Assertion or Response.")
    # Signature-wrapping guard: only accept a direct Assertion child of the signed Response
    direct_assertions = [child for child in root if _local(child.tag) == "Assertion"]
    if len(direct_assertions) != 1:
        raise ValueError("SAML response must contain exactly one direct Assertion element.")
    return direct_assertions[0]


def _validate_response_binding(root: ET.Element, *, acs_url: str, request_id: str) -> None:
    if _local(root.tag) != "Response":
        return
    destination = (root.attrib.get("Destination") or "").strip()
    if not destination or destination != acs_url:
        raise ValueError("SAML destination mismatch.")
    response_in_response_to = (root.attrib.get("InResponseTo") or "").strip()
    if not response_in_response_to or response_in_response_to != request_id:
        raise ValueError("SAML InResponseTo mismatch.")


def _validate_assertion_identity(assertion: ET.Element, *, idp_entity_id: str, sp_entity_id: str) -> str:
    assertion_id = (assertion.attrib.get("ID") or "").strip()
    if not assertion_id:
        raise ValueError("SAML assertion id is missing.")
    issuer = assertion.find("saml:Issuer", SAML_NS)
    issuer_value = (issuer.text or "").strip() if issuer is not None else ""
    if issuer_value != idp_entity_id:
        raise ValueError("SAML issuer mismatch.")
    audiences = [
        (node.text or "").strip()
        for node in assertion.findall(".//saml:AudienceRestriction/saml:Audience", SAML_NS)
    ]
    if sp_entity_id not in audiences:
        raise ValueError("SAML audience mismatch.")
    return assertion_id


def _validate_subject_confirmation(
    assertion: ET.Element,
    *,
    acs_url: str,
    request_id: str,
    now: datetime,
) -> datetime:
    confirmation = assertion.find(".//saml:SubjectConfirmationData", SAML_NS)
    if confirmation is None:
        raise ValueError("SAML subject confirmation is missing.")
    recipient = (confirmation.attrib.get("Recipient") or "").strip()
    if recipient != acs_url:
        raise ValueError("SAML recipient mismatch.")
    in_response_to = (confirmation.attrib.get("InResponseTo") or "").strip()
    if in_response_to != request_id:
        raise ValueError("SAML InResponseTo mismatch.")
    conditions = assertion.find("saml:Conditions", SAML_NS)
    if conditions is None:
        raise ValueError("SAML conditions are missing.")
    condition_expiry = _require_time_window(
        not_before=conditions.attrib.get("NotBefore"),
        not_on_or_after=conditions.attrib.get("NotOnOrAfter"),
        now=now,
    )
    confirmation_expiry = _require_time_window(
        not_before=confirmation.attrib.get("NotBefore"),
        not_on_or_after=confirmation.attrib.get("NotOnOrAfter"),
        now=now,
    )
    expires_at = confirmation_expiry or condition_expiry
    if expires_at is None:
        raise ValueError("SAML assertion expiry is missing.")
    return expires_at


def validate_saml_assertion(
    root: ET.Element,
    *,
    idp_entity_id: str,
    sp_entity_id: str,
    acs_url: str,
    request_id: str,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Validate issuer, audience, recipient, destination, times, and InResponseTo.

    Returns the assertion id and the time after which it must not be accepted again.
    """
    current = now or datetime.now(UTC)
    expected_request = (request_id or "").strip()
    if not expected_request:
        raise ValueError("SAML request id is missing.")
    _validate_response_binding(root, acs_url=acs_url, request_id=expected_request)
    assertion = assertion_element(root)
    assertion_id = _validate_assertion_identity(
        assertion,
        idp_entity_id=idp_entity_id,
        sp_entity_id=sp_entity_id,
    )
    expires_at = _validate_subject_confirmation(
        assertion,
        acs_url=acs_url,
        request_id=expected_request,
        now=current,
    )
    return assertion_id, expires_at
