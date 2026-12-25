"""Phase A SSO rejection, local OIDC provider, and signed SAML fixture tests."""

from __future__ import annotations

import base64
import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from jwt.algorithms import RSAAlgorithm
from lxml import etree
from signxml import XMLSigner

from local_rag.db.org_sso_config_types import OrgSsoConfigRow, SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML
from local_rag.db.sso_login_store import SsoLoginAttempt, consume_sso_login_attempt
from local_rag.security.oidc_client import (
    OidcDiscovery,
    build_authorization_url,
    exchange_oidc_code,
    fetch_oidc_discovery,
    pkce_s256_challenge,
    resolve_oidc_email,
    verify_oidc_id_token,
)
from local_rag.security.saml_client import SamlIdpMetadata, parse_saml_response


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unsigned_token(claims: dict[str, Any], *, alg: str = "none") -> str:
    header = _b64url(json.dumps({"alg": alg, "typ": "JWT"}).encode("utf-8"))
    payload = _b64url(json.dumps(claims).encode("utf-8"))
    return f"{header}.{payload}."


def _oidc_row(discovery_url: str) -> OrgSsoConfigRow:
    return OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_OIDC,
        discovery_url=discovery_url,
        client_id="studio-client",
        client_secret_enc=None,
        saml_metadata_url=None,
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )


def _saml_row() -> OrgSsoConfigRow:
    return OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_SAML,
        discovery_url=None,
        client_id=None,
        client_secret_enc=None,
        saml_metadata_url="https://idp.example.com/metadata.xml",
        saml_entity_id="https://api.example.com/sp",
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )


class _LocalOidcProvider:
    def __init__(self) -> None:
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "local-oidc"
        self.nonce = ""
        self.code_challenge = ""
        self.code = "auth-code-1"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def issuer(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def issue_id_token(self, *, nonce: str, email: str = "user@example.com") -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "iss": self.issuer,
                "aud": "studio-client",
                "sub": "user-1",
                "email": email,
                "nonce": nonce,
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=5)).timestamp()),
            },
            self.private_key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )

    def _jwks(self) -> dict[str, Any]:
        public_jwk = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        public_jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [public_jwk]}

    def _handler(self):
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def _send(self, payload: dict[str, Any], status: int = 200) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/.well-known/openid-configuration":
                    self._send(
                        {
                            "issuer": provider.issuer,
                            "authorization_endpoint": f"{provider.issuer}/authorize",
                            "token_endpoint": f"{provider.issuer}/token",
                            "jwks_uri": f"{provider.issuer}/jwks",
                            "userinfo_endpoint": f"{provider.issuer}/userinfo",
                        }
                    )
                    return
                if self.path == "/jwks":
                    self._send(provider._jwks())
                    return
                self._send({"error": "not_found"}, status=404)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                form = parse_qs(self.rfile.read(length).decode("utf-8"))
                verifier = (form.get("code_verifier") or [""])[0]
                code = (form.get("code") or [""])[0]
                if (
                    self.path != "/token"
                    or code != provider.code
                    or pkce_s256_challenge(verifier) != provider.code_challenge
                ):
                    self._send({"error": "invalid_grant"}, status=400)
                    return
                self._send(
                    {
                        "token_type": "Bearer",
                        "access_token": "access-1",
                        "id_token": provider.issue_id_token(nonce=provider.nonce),
                    }
                )

        return Handler


@pytest.fixture
def local_oidc(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.example.com")
    provider = _LocalOidcProvider()
    provider.start()
    try:
        yield provider
    finally:
        provider.stop()


def test_local_oidc_provider_login_succeeds(local_oidc: _LocalOidcProvider) -> None:
    row = _oidc_row(local_oidc.issuer)
    discovery = fetch_oidc_discovery(local_oidc.issuer)
    assert discovery.issuer == local_oidc.issuer
    nonce = "nonce-ok"
    verifier = "v" * 64
    local_oidc.nonce = nonce
    local_oidc.code_challenge = pkce_s256_challenge(verifier)
    url = build_authorization_url(
        row,
        state="state-1",
        nonce=nonce,
        code_challenge=local_oidc.code_challenge,
    )
    query = parse_qs(urlparse(url).query)
    assert query["nonce"] == [nonce]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == [local_oidc.code_challenge]
    tokens = exchange_oidc_code(row, code=local_oidc.code, code_verifier=verifier)
    email = resolve_oidc_email(tokens, row, nonce=nonce)
    assert email == "user@example.com"


def test_forged_id_token_is_rejected(local_oidc: _LocalOidcProvider) -> None:
    discovery = fetch_oidc_discovery(local_oidc.issuer)
    forged = local_oidc.issue_id_token(nonce="nonce-ok")
    header, payload, _signature = forged.split(".")
    tampered = f"{header}.{payload}.{'a' * 20}"
    with pytest.raises(ValueError, match="verification failed"):
        verify_oidc_id_token(
            tampered,
            discovery=discovery,
            client_id="studio-client",
            nonce="nonce-ok",
        )


def test_alg_none_id_token_is_rejected(local_oidc: _LocalOidcProvider) -> None:
    discovery = fetch_oidc_discovery(local_oidc.issuer)
    token = _unsigned_token(
        {
            "iss": discovery.issuer,
            "aud": "studio-client",
            "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
            "nonce": "nonce-ok",
            "email": "user@example.com",
        }
    )
    with pytest.raises(ValueError, match="algorithm is not allowed|verification failed"):
        verify_oidc_id_token(
            token,
            discovery=discovery,
            client_id="studio-client",
            nonce="nonce-ok",
        )


def test_missing_nonce_is_rejected(local_oidc: _LocalOidcProvider) -> None:
    discovery = fetch_oidc_discovery(local_oidc.issuer)
    token = local_oidc.issue_id_token(nonce="nonce-ok")
    with pytest.raises(ValueError, match="nonce is missing"):
        verify_oidc_id_token(
            token,
            discovery=discovery,
            client_id="studio-client",
            nonce="",
        )


def test_mismatched_nonce_is_rejected(local_oidc: _LocalOidcProvider) -> None:
    discovery = fetch_oidc_discovery(local_oidc.issuer)
    token = local_oidc.issue_id_token(nonce="nonce-ok")
    with pytest.raises(ValueError, match="nonce mismatch"):
        verify_oidc_id_token(
            token,
            discovery=discovery,
            client_id="studio-client",
            nonce="other-nonce",
        )


def test_oidc_discovery_rejects_blocked_metadata_url() -> None:
    with pytest.raises(ValueError, match="blocked|not allowed"):
        fetch_oidc_discovery("http://169.254.169.254/latest")


class _AttemptResult:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._row = row

    def fetchone(self) -> tuple[object, ...] | None:
        return self._row


class _AttemptConnection:
    def __init__(self) -> None:
        self.consumed = False

    def execute(self, sql: str, params: tuple[object, ...] | None = None) -> _AttemptResult:
        if "UPDATE sso_login_attempts" in sql:
            if self.consumed:
                return _AttemptResult(None)
            self.consumed = True
            return _AttemptResult(("acme", "oidc", "nonce-1", None, None))
        return _AttemptResult(None)

    def commit(self) -> None:
        return None


def test_reused_sso_state_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _AttemptConnection()

    class _Ctx:
        def __enter__(self) -> _AttemptConnection:
            return conn

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("local_rag.db.sso_login_store.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr("local_rag.db.sso_login_store.ensure_schema", lambda _conn: None)
    monkeypatch.setattr("local_rag.db.sso_login_store.get_postgres_connection", lambda **kwargs: _Ctx())
    first = consume_sso_login_attempt("state-1")
    assert first == SsoLoginAttempt(
        org_id="acme",
        provider="oidc",
        nonce="nonce-1",
        code_verifier=None,
        saml_request_id=None,
    )
    with pytest.raises(ValueError, match="Invalid SSO state"):
        consume_sso_login_attempt("state-1")


def _saml_certificate() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "idp.test")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(days=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    return cert_pem, key_pem


def _signed_saml_response(
    *,
    audience: str,
    request_id: str,
    cert_pem: str,
    key_pem: str,
    assertion_id: str = "_assert1",
) -> str:
    now = datetime.now(UTC)
    not_before = (now - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    not_on_or_after = (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    acs = "https://api.example.com/api/auth/sso/saml/acs"
    xml = f"""<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"
        xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion"
        ID="_resp1" Version="2.0" IssueInstant="{not_before}"
        Destination="{acs}" InResponseTo="{request_id}">
      <saml:Issuer>https://idp.example.com/metadata</saml:Issuer>
      <samlp:Status>
        <samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/>
      </samlp:Status>
      <saml:Assertion ID="{assertion_id}" Version="2.0" IssueInstant="{not_before}">
        <saml:Issuer>https://idp.example.com/metadata</saml:Issuer>
        <saml:Subject>
          <saml:NameID>user@example.com</saml:NameID>
          <saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">
            <saml:SubjectConfirmationData Recipient="{acs}" InResponseTo="{request_id}"
              NotOnOrAfter="{not_on_or_after}"/>
          </saml:SubjectConfirmation>
        </saml:Subject>
        <saml:Conditions NotBefore="{not_before}" NotOnOrAfter="{not_on_or_after}">
          <saml:AudienceRestriction>
            <saml:Audience>{audience}</saml:Audience>
          </saml:AudienceRestriction>
        </saml:Conditions>
        <saml:AttributeStatement>
          <saml:Attribute Name="email">
            <saml:AttributeValue>user@example.com</saml:AttributeValue>
          </saml:Attribute>
        </saml:AttributeStatement>
      </saml:Assertion>
    </samlp:Response>"""
    signed = XMLSigner().sign(
        etree.fromstring(xml.encode("utf-8")),
        key=key_pem,
        cert=cert_pem,
        reference_uri="#_resp1",
        id_attribute="ID",
    )
    return base64.b64encode(etree.tostring(signed)).decode("ascii")


@pytest.fixture
def saml_fixture(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.example.com")
    cert_pem, key_pem = _saml_certificate()
    monkeypatch.setattr(
        "local_rag.security.saml_client.fetch_saml_metadata",
        lambda url: SamlIdpMetadata(
            entity_id="https://idp.example.com/metadata",
            sso_url="https://idp.example.com/sso",
            certificate_pem=cert_pem,
        ),
    )
    seen: set[str] = set()

    def _remember(*, assertion_id: str, org_id: str, expires_at: datetime) -> None:
        if assertion_id in seen:
            raise ValueError("SAML assertion was already used.")
        seen.add(assertion_id)

    monkeypatch.setattr("local_rag.security.saml_client.remember_saml_assertion", _remember)
    return cert_pem, key_pem


def test_signed_saml_fixture_is_accepted(saml_fixture: tuple[str, str]) -> None:
    cert_pem, key_pem = saml_fixture
    response = _signed_saml_response(
        audience="https://api.example.com/sp",
        request_id="_req1",
        cert_pem=cert_pem,
        key_pem=key_pem,
    )
    email = parse_saml_response(response, _saml_row(), request_id="_req1")
    assert email == "user@example.com"


def test_saml_assertion_with_wrong_audience_is_rejected(saml_fixture: tuple[str, str]) -> None:
    cert_pem, key_pem = saml_fixture
    response = _signed_saml_response(
        audience="https://other.example.com/sp",
        request_id="_req1",
        cert_pem=cert_pem,
        key_pem=key_pem,
    )
    row = _saml_row()
    with pytest.raises(ValueError, match="audience mismatch"):
        parse_saml_response(response, row, request_id="_req1")


def test_saml_assertion_replay_is_rejected(saml_fixture: tuple[str, str]) -> None:
    cert_pem, key_pem = saml_fixture
    response = _signed_saml_response(
        audience="https://api.example.com/sp",
        request_id="_req1",
        cert_pem=cert_pem,
        key_pem=key_pem,
    )
    row = _saml_row()
    assert parse_saml_response(response, row, request_id="_req1") == "user@example.com"
    with pytest.raises(ValueError, match="already used"):
        parse_saml_response(response, row, request_id="_req1")


def test_saml_signature_skip_is_refused_outside_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_SAML_SKIP_SIGNATURE_VERIFY", "true")
    monkeypatch.setattr("local_rag.security.saml_client.is_dev_mode", lambda: False)
    monkeypatch.setattr(
        "local_rag.security.saml_client.fetch_saml_metadata",
        lambda url: SamlIdpMetadata(
            entity_id="https://idp.example.com/metadata",
            sso_url="https://idp.example.com/sso",
            certificate_pem=None,
        ),
    )
    encoded = base64.b64encode(b"<Response/>").decode("ascii")
    row = _saml_row()
    with pytest.raises(ValueError, match="cannot be skipped"):
        parse_saml_response(encoded, row, request_id="_req1")


def test_saml_metadata_fetch_rejects_blocked_url() -> None:
    from local_rag.security.saml_client import fetch_saml_metadata

    with pytest.raises(ValueError, match="blocked|not allowed"):
        fetch_saml_metadata("http://169.254.169.254/metadata")
