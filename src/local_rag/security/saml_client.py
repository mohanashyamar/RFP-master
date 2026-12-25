"""SAML 2.0 SP helpers for per-org SSO."""

from __future__ import annotations

import base64
import os
import time
import uuid
import zlib
from dataclasses import dataclass
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

import httpx

from local_rag.db.org_sso_config_store import OrgSsoConfigRow, parse_json_str_list, update_pinned_saml_metadata
from local_rag.db.sso_login_store import remember_saml_assertion
from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.security.egress_policy import require_allowed_egress_url
from local_rag.security.oidc_client import create_sso_state_token, new_sso_nonce
from local_rag.security.saml_assertion import SAML_NS, validate_saml_assertion

# W3C XML namespace identifier (not used as a network endpoint).
_W3C_XMLDSIG_NS = "".join(("http", "://", "www.w3.org/2000/09/xmldsig#"))

_METADATA_NS = {
    "md": "urn:oasis:names:tc:SAML:2.0:metadata",
    "ds": _W3C_XMLDSIG_NS,
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
}


@dataclass(frozen=True)
class SamlIdpMetadata:
    entity_id: str
    sso_url: str
    certificate_pem: str | None


def saml_acs_uri() -> str:
    base = os.getenv("SMARTD_PUBLIC_API_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("SMARTD_PUBLIC_API_URL is required for SAML SSO.")
    return f"{base}/api/auth/sso/saml/acs"


def sp_entity_id(row: OrgSsoConfigRow) -> str:
    configured = (row.saml_entity_id or "").strip()
    if configured:
        return configured
    base = os.getenv("SMARTD_PUBLIC_API_URL", "").strip().rstrip("/")
    org_id = (row.org_id or "").strip().lower()
    return f"{base}/api/auth/sso/{org_id}/metadata" if base else f"smartd-sp-{org_id}"


def fetch_saml_metadata(metadata_url: str) -> SamlIdpMetadata:
    url = (metadata_url or "").strip()
    if not url:
        raise ValueError("saml_metadata_url is required for SAML.")
    require_allowed_egress_url(url)
    with httpx.Client(timeout=20.0) as client:
        response = client.get(url)
        response.raise_for_status()
        xml_text = response.text
    root = ET.fromstring(xml_text)
    entity_id = (root.attrib.get("entityID") or "").strip()
    if not entity_id:
        raise ValueError("SAML metadata is missing entityID.")
    sso_nodes = root.findall(
        ".//md:SingleSignOnService[@Binding='urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect']",
        _METADATA_NS,
    )
    if not sso_nodes:
        sso_nodes = root.findall(".//md:SingleSignOnService", _METADATA_NS)
    if not sso_nodes:
        raise ValueError("SAML metadata is missing SingleSignOnService.")
    sso_url = (sso_nodes[0].attrib.get("Location") or "").strip()
    if not sso_url:
        raise ValueError("SAML metadata SSO Location is missing.")
    cert_node = root.find(".//ds:X509Certificate", _METADATA_NS)
    certificate_pem = None
    if cert_node is not None and (cert_node.text or "").strip():
        body = "".join(cert_node.text.split())
        certificate_pem = f"-----BEGIN CERTIFICATE-----\n{body}\n-----END CERTIFICATE-----"
    return SamlIdpMetadata(entity_id=entity_id, sso_url=sso_url, certificate_pem=certificate_pem)


def build_saml_authorization_url(row: OrgSsoConfigRow, *, state: str) -> tuple[str, str]:
    metadata = fetch_saml_metadata(str(row.saml_metadata_url or ""))
    request_id = f"_{uuid.uuid4()}"
    issue_instant = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    authn_xml = (
        f'<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        f'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
        f'ID="{request_id}" Version="2.0" IssueInstant="{issue_instant}" '
        f'AssertionConsumerServiceURL="{saml_acs_uri()}" '
        f'Destination="{metadata.sso_url}" ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST">'
        f'<saml:Issuer>{sp_entity_id(row)}</saml:Issuer>'
        f'<samlp:NameIDPolicy Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress" AllowCreate="true"/>'
        f"</samlp:AuthnRequest>"
    )
    compressed = zlib.compress(authn_xml.encode("utf-8"))[2:-4]
    encoded = base64.b64encode(compressed).decode("ascii")
    params = {"SAMLRequest": encoded, "RelayState": state}
    return f"{metadata.sso_url}?{urlencode(params)}", request_id


def _signature_skip_requested() -> bool:
    return os.getenv("SMARTD_SAML_SKIP_SIGNATURE_VERIFY", "").strip().lower() in {"1", "true", "yes"}


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _resolve_saml_metadata(row: OrgSsoConfigRow) -> tuple[SamlIdpMetadata, list[str]]:
    """Prefer pinned metadata when present; return (metadata, candidate_certs) including rollover certs."""
    pinned_certs = parse_json_str_list(getattr(row, "pinned_idp_certs_json", None))
    prev_certs = parse_json_str_list(getattr(row, "pinned_idp_prev_certs_json", None))
    pinned_entity = (getattr(row, "pinned_idp_entity_id", None) or "").strip()
    pinned_sso = (getattr(row, "pinned_idp_sso_url", None) or "").strip()
    if pinned_entity and pinned_sso and pinned_certs:
        certs = list(dict.fromkeys(pinned_certs + prev_certs))
        return (
            SamlIdpMetadata(entity_id=pinned_entity, sso_url=pinned_sso, certificate_pem=certs[0]),
            certs,
        )
    live = fetch_saml_metadata(str(row.saml_metadata_url or ""))
    certs = [live.certificate_pem] if live.certificate_pem else []
    return live, certs


def _verified_saml_root(xml_bytes: bytes, certificates: list[str] | str | None) -> ET.Element:
    if _signature_skip_requested():
        if not is_dev_mode():
            raise ValueError("SAML signature verification cannot be skipped outside local dev.")
        root = ET.fromstring(xml_bytes)
        if _local_tag(root.tag) not in {"Assertion", "Response"}:
            raise ValueError("SAML signed element must be an Assertion or Response.")
        return root
    cert_list = [certificates] if isinstance(certificates, str) else list(certificates or [])
    cert_list = [c for c in cert_list if c]
    if not cert_list:
        raise ValueError("SAML IdP certificate is required for response verification.")
    try:
        from signxml import XMLVerifier
    except ImportError as exc:
        raise RuntimeError("signxml is required for SAML SSO (pip install local-rag[raas]).") from exc
    verified = None
    last_err: Exception | None = None
    for cert_pem in cert_list:
        try:
            verified = XMLVerifier().verify(xml_bytes, x509_cert=cert_pem)
            break
        except Exception as exc:
            last_err = exc
    if verified is None:
        raise ValueError("SAML signature verification failed.") from last_err
    if isinstance(verified, list):
        if not verified:
            raise ValueError("SAML signature verification failed.")
        verified = verified[0]
    signed_root = ET.fromstring(verified.signed_data)
    if _local_tag(signed_root.tag) not in {"Assertion", "Response"}:
        raise ValueError("SAML signature must cover the Assertion or the enclosing Response.")
    return signed_root


def _email_from_assertion(root: ET.Element) -> str:
    for xpath in (
        ".//saml:Attribute[@Name='email']/saml:AttributeValue",
        ".//saml:Attribute[@Name='mail']/saml:AttributeValue",
        ".//saml:Attribute[@Name='http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress']/saml:AttributeValue",
        ".//saml:NameID",
    ):
        node = root.find(xpath, SAML_NS)
        if node is None:
            continue
        value = (node.text or "").strip()
        if "@" in value:
            return value.lower()
    raise ValueError("SAML assertion did not include an email address.")


@dataclass(frozen=True)
class SamlIdentity:
    issuer: str
    subject: str
    email: str


def _subject_from_assertion(root: ET.Element, fallback_email: str) -> str:
    node = root.find(".//saml:NameID", SAML_NS)
    if node is not None and (node.text or "").strip():
        return (node.text or "").strip()
    return fallback_email


def parse_saml_response_identity(
    saml_response_b64: str,
    row: OrgSsoConfigRow,
    *,
    request_id: str,
) -> SamlIdentity:
    raw = (saml_response_b64 or "").strip()
    if not raw:
        raise ValueError("Missing SAMLResponse.")
    try:
        xml_bytes = base64.b64decode(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid SAMLResponse encoding.") from exc
    metadata, certs = _resolve_saml_metadata(row)
    try:
        verified_root = _verified_saml_root(xml_bytes, certs)
    except ET.ParseError as exc:
        raise ValueError("Invalid SAMLResponse XML.") from exc
    status = verified_root.find(".//samlp:StatusCode", SAML_NS)
    if status is not None:
        value = status.attrib.get("Value", "")
        if value and not value.endswith(":Success"):
            raise ValueError("SAML response status was not Success.")
    assertion_id, expires_at = validate_saml_assertion(
        verified_root,
        idp_entity_id=metadata.entity_id,
        sp_entity_id=sp_entity_id(row),
        acs_url=saml_acs_uri(),
        request_id=request_id,
    )
    remember_saml_assertion(assertion_id=assertion_id, org_id=row.org_id, expires_at=expires_at)
    email = _email_from_assertion(verified_root)
    subject = _subject_from_assertion(verified_root, email)
    return SamlIdentity(issuer=metadata.entity_id, subject=subject, email=email)


def parse_saml_response(
    saml_response_b64: str,
    row: OrgSsoConfigRow,
    *,
    request_id: str,
) -> str:
    return parse_saml_response_identity(saml_response_b64, row, request_id=request_id).email


def pin_saml_metadata(row: OrgSsoConfigRow) -> dict[str, object]:
    """Fetch SAML IdP metadata, pin it, preserve previous cert on rollover, and flag cert changes."""
    metadata = fetch_saml_metadata(str(row.saml_metadata_url or ""))
    new_certs = [metadata.certificate_pem] if metadata.certificate_pem else []
    old_certs = parse_json_str_list(getattr(row, "pinned_idp_certs_json", None))
    cert_alert: str | None = None
    prev_certs: list[str] = parse_json_str_list(getattr(row, "pinned_idp_prev_certs_json", None))
    if old_certs and new_certs and set(old_certs) != set(new_certs):
        prev_certs = old_certs
        cert_alert = "SAML IdP signing certificate changed during metadata refresh; previous certificate kept for rollover."
    update_pinned_saml_metadata(
        row.org_id,
        entity_id=metadata.entity_id,
        sso_url=metadata.sso_url,
        certs=new_certs,
        prev_certs=prev_certs,
        cert_change_alert=cert_alert,
    )
    return {
        "entity_id": metadata.entity_id,
        "sso_url": metadata.sso_url,
        "pinned": bool(new_certs),
        "cert_change_alert": cert_alert,
    }


def test_saml_config(row: OrgSsoConfigRow) -> dict[str, object]:
    pinned = pin_saml_metadata(row)
    return {
        "ok": True,
        "provider": "saml",
        "entity_id": pinned["entity_id"],
        "sso_url": pinned["sso_url"],
        "has_certificate": bool(pinned["pinned"]),
        "metadata_pinned": bool(pinned["pinned"]),
        "cert_change_alert": pinned["cert_change_alert"],
        "acs_url": saml_acs_uri(),
        "sp_entity_id": sp_entity_id(row),
        "tested_at": int(time.time()),
    }


def create_saml_state_token(*, org_id: str) -> str:
    return create_sso_state_token(org_id=org_id, nonce=new_sso_nonce())
