"""Best-effort security alert emails for auth lifecycle events.

All helpers in this module are strictly non-blocking: if SMTP is unconfigured
or email delivery fails, they log a warning and return False so auth flows
never break due to an email hiccup.
"""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from api.services.auth_email_service import (
    EmailDeliveryError,
    _send_email,
    is_smtp_configured,
)
from local_rag.branding import app_display_name
from local_rag.logger import log

if TYPE_CHECKING:
    from fastapi import Request
    from local_rag.security.user_store import User


def _render_alert_html(title: str, greeting: str, paragraphs: list[str], footer: str) -> str:
    safe_title = html.escape(title)
    safe_greeting = html.escape(greeting)
    body_html = "".join(
        f'<p style="font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;">{html.escape(p)}</p>'
        for p in paragraphs
    )
    safe_footer = html.escape(footer)
    return (
        '<!doctype html><html><body style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;'
        'background:#f8fafc;color:#0f172a;padding:24px;">'
        '<div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:12px;padding:28px;">'
        f'<div style="font-weight:600;font-size:15px;color:#4f46e5;margin-bottom:12px;">{app_display_name()}</div>'
        f'<h1 style="font-size:20px;margin:0 0 12px 0;color:#0f172a;">{safe_title}</h1>'
        f'<p style="font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;">{safe_greeting}</p>'
        f"{body_html}"
        f'<p style="font-size:12px;line-height:1.5;margin:0;color:#64748b;">{safe_footer}</p>'
        "</div></body></html>"
    )


def _send_best_effort(*, to_email: str, subject: str, text_body: str, html_body: str, kind: str) -> bool:
    if not to_email or not is_smtp_configured():
        return False
    try:
        _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
        return True
    except (EmailDeliveryError, Exception) as exc:
        log.warning("[auth-alert] Failed to send %s alert to %s: %s", kind, to_email, exc)
        return False


def send_password_changed_alert_email(
    *,
    to_email: str,
    display_name: str | None = None,
    reason: str = "changed",
    ip_address: str | None = None,
) -> bool:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    action_desc = {
        "set": f"A local password was added to your {app_display_name()} account.",
        "reset": f"Your {app_display_name()} account password was reset.",
    }.get(reason, f"Your {app_display_name()} account password was changed.")
    subject = f"Security alert: Your {app_display_name()} password was updated"
    paragraphs = [action_desc, "All other active sessions have been signed out for your security."]
    if ip_address and ip_address != "unknown":
        paragraphs.append(f"Request IP address: {ip_address}")
    footer = "If you did not make this change, reset your password immediately and contact support."
    text_body = f"{greeting}\n\n" + "\n\n".join(paragraphs) + f"\n\n{footer}\n"
    html_body = _render_alert_html("Password updated", greeting, paragraphs, footer)
    return _send_best_effort(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        kind="password_changed",
    )


def send_social_link_alert_email(
    *,
    to_email: str,
    provider_label: str,
    action: str = "linked",
    display_name: str | None = None,
    ip_address: str | None = None,
) -> bool:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    verb = "disconnected from" if action == "unlinked" else "connected to"
    subject = f"Security alert: {provider_label} was {verb} your {app_display_name()} account"
    paragraphs = [f"Your {provider_label} account was just {verb} your {app_display_name()} account."]
    if ip_address and ip_address != "unknown":
        paragraphs.append(f"Request IP address: {ip_address}")
    footer = "If you did not authorize this change, review your Account Security settings right away."
    text_body = f"{greeting}\n\n" + "\n\n".join(paragraphs) + f"\n\n{footer}\n"
    html_body = _render_alert_html("Connected account updated", greeting, paragraphs, footer)
    return _send_best_effort(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        kind=f"social_{action}",
    )


def send_new_device_login_alert_email(
    *,
    to_email: str,
    display_name: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Security alert: New sign-in to your {app_display_name()} account"
    device = (user_agent or "").strip()[:160] or "Unknown device"
    ip_text = (ip_address or "").strip() or "Unknown IP"
    paragraphs = [
        f"We noticed a new sign-in to your {app_display_name()} account from a device or location we have not seen in your active sessions.",
        f"IP address: {ip_text}",
        f"Device / browser: {device}",
    ]
    footer = "If this was you, no action is needed. Otherwise, change your password and sign out all devices immediately."
    text_body = f"{greeting}\n\n" + "\n\n".join(paragraphs) + f"\n\n{footer}\n"
    html_body = _render_alert_html("New sign-in detected", greeting, paragraphs, footer)
    return _send_best_effort(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        kind="new_device_login",
    )


def send_account_deleted_alert_email(
    *,
    to_email: str,
    display_name: str | None = None,
) -> bool:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Your {app_display_name()} account has been deleted"
    paragraphs = [
        f"Your {app_display_name()} account has been permanently deleted as requested.",
        "All active sessions, connected social accounts, and passkeys have been removed.",
    ]
    footer = "If you did not request this deletion, please contact your administrator immediately."
    text_body = f"{greeting}\n\n" + "\n\n".join(paragraphs) + f"\n\n{footer}\n"
    html_body = _render_alert_html("Account deleted", greeting, paragraphs, footer)
    return _send_best_effort(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        kind="account_deleted",
    )


def notify_if_new_device_login(
    user: User,
    *,
    request: Request | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    """Best-effort check whether this sign-in comes from an unseen IP/UA fingerprint.

    Call BEFORE issuing the new refresh token so active sessions reflect prior devices.
    Only sends when the user already has at least one active session (avoids spamming
    first-ever login after signup) and none match the incoming (ip, user_agent).
    """
    if not user.email or not is_smtp_configured():
        return False
    try:
        from api.deps.client_ip import resolve_client_ip
        from local_rag.security.session_store import list_active_sessions

        effective_ip = ip_address or (resolve_client_ip(request) if request is not None else "")
        effective_ua = (
            user_agent
            if user_agent is not None
            else (request.headers.get("user-agent", "") if request is not None else "")
        ).strip()
        active_sessions = list_active_sessions(user.id)
        if not active_sessions:
            return False
        for session in active_sessions:
            same_ip = (session.ip_address or "").strip() == effective_ip.strip()
            same_ua = (session.user_agent or "").strip() == effective_ua
            if same_ip and same_ua:
                return False
        return send_new_device_login_alert_email(
            to_email=user.email,
            display_name=user.display_name,
            ip_address=effective_ip,
            user_agent=effective_ua,
        )
    except Exception as exc:
        log.warning("[auth-alert] New-device login check failed user_id=%s: %s", user.id, exc)
        return False
