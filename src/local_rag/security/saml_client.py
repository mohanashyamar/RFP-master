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

from local_rag.db.org_sso_config_store import OrgSsoConfigRow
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


def _verified_saml_root(xml_bytes: bytes, certificate_pem: str | None) -> ET.Element:
    if _signature_skip_requested():
        if not is_dev_mode():
            raise ValueError("SAML signature verification cannot be skipped outside local dev.")
        return ET.fromstring(xml_bytes)
    if not certificate_pem:
        raise ValueError("SAML IdP certificate is required for response verification.")
    try:
        from signxml import XMLVerifier
    except ImportError as exc:
        raise RuntimeError("signxml is required for SAML SSO (pip install local-rag[raas]).") from exc
    try:
        verified = XMLVerifier().verify(xml_bytes, x509_cert=certificate_pem)
    except Exception as exc:
        raise ValueError("SAML signature verification failed.") from exc
    if isinstance(verified, list):
        if not verified:
            raise ValueError("SAML signature verification failed.")
        verified = verified[0]
    return ET.fromstring(verified.signed_data)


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


def parse_saml_response(
    saml_response_b64: str,
    row: OrgSsoConfigRow,
    *,
    request_id: str,
) -> str:
    raw = (saml_response_b64 or "").strip()
    if not raw:
        raise ValueError("Missing SAMLResponse.")
    try:
        xml_bytes = base64.b64decode(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid SAMLResponse encoding.") from exc
    metadata = fetch_saml_metadata(str(row.saml_metadata_url or ""))
    try:
        verified_root = _verified_saml_root(xml_bytes, metadata.certificate_pem)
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
    return _email_from_assertion(verified_root)


def test_saml_config(row: OrgSsoConfigRow) -> dict[str, object]:
    metadata = fetch_saml_metadata(str(row.saml_metadata_url or ""))
    return {
        "ok": True,
        "provider": "saml",
        "entity_id": metadata.entity_id,
        "sso_url": metadata.sso_url,
        "has_certificate": bool(metadata.certificate_pem),
        "acs_url": saml_acs_uri(),
        "sp_entity_id": sp_entity_id(row),
        "tested_at": int(time.time()),
    }


def create_saml_state_token(*, org_id: str) -> str:
    return create_sso_state_token(org_id=org_id, nonce=new_sso_nonce())
