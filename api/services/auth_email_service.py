"""SMTP-ready transactional email delivery for 6-digit auth OTP codes."""

from __future__ import annotations

import html
import os
import smtplib
from email.message import EmailMessage

from local_rag.branding import app_display_name
from local_rag.logger import log


class EmailDeliveryError(RuntimeError):
    """Raised when SMTP is configured but sending the email fails."""


def is_smtp_configured() -> bool:
    """Return True when outbound SMTP delivery is configured via SMTP_HOST."""
    return bool(os.getenv("SMTP_HOST", "").strip())


def _smtp_settings() -> dict[str, object]:
    host = os.getenv("SMTP_HOST", "").strip()
    port_raw = os.getenv("SMTP_PORT", "587").strip() or "587"
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    user = (os.getenv("SMTP_USER", "") or os.getenv("SMTP_USERNAME", "")).strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    from_addr = (
        os.getenv("SMTP_FROM", "")
        or os.getenv("SMTP_SENDER", "")
        or user
        or "noreply@ragstudio.local"
    ).strip()
    tls_raw = (
        os.getenv("SMTP_USE_TLS", "")
        or os.getenv("SMTP_STARTTLS", "1")
    ).strip().lower()
    use_tls = tls_raw in {"1", "true", "yes", "on"}
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_addr": from_addr,
        "use_tls": use_tls,
    }


def _send_email(*, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    cfg = _smtp_settings()
    host = str(cfg["host"])
    if not host:
        raise EmailDeliveryError("SMTP_HOST is not configured.")
    port = int(cfg["port"])
    user = str(cfg["user"])
    password = str(cfg["password"])
    from_addr = str(cfg["from_addr"])
    use_tls = bool(cfg["use_tls"])

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(host, port, timeout=10) as client:
            if use_tls:
                client.starttls()
            if user and password:
                client.login(user, password)
            client.send_message(msg)
    except Exception as exc:
        log.warning("[auth_email] SMTP delivery failed to=%s err=%s", to_email, exc)
        raise EmailDeliveryError("Unable to send verification email right now. Please try again.") from exc


def _render_otp_html(*, heading: str, greeting: str, intro: str, code: str, footer: str) -> str:
    safe_heading = html.escape(heading)
    safe_greeting = html.escape(greeting)
    safe_intro = html.escape(intro)
    safe_code = html.escape(code)
    safe_footer = html.escape(footer)
    return (
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "background:#f8fafc;padding:24px;color:#0f172a;\">"
        "<div style=\"max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;"
        "border-radius:12px;padding:28px;\">"
        f"<div style=\"font-weight:600;font-size:15px;color:#4f46e5;margin-bottom:12px;\">{app_display_name()}</div>"
        f"<h1 style=\"font-size:20px;margin:0 0 12px 0;color:#0f172a;\">{safe_heading}</h1>"
        f"<p style=\"font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;\">{safe_greeting}</p>"
        f"<p style=\"font-size:14px;line-height:1.5;margin:0 0 20px 0;color:#334155;\">{safe_intro}</p>"
        "<div style=\"background:#f1f5f9;border-radius:10px;padding:16px;text-align:center;"
        "letter-spacing:0.35em;font-size:28px;font-weight:700;color:#0f172a;margin:0 0 20px 0;\">"
        f"{safe_code}</div>"
        "<p style=\"font-size:12px;line-height:1.5;margin:0;color:#64748b;\">"
        f"{safe_footer}</p></div></body></html>"
    )


def send_signup_otp_email(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Verify your {app_display_name()} email address"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit verification code to finish creating your {app_display_name()} account:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not request an account, you can safely ignore this email.\n"
    )
    html_body = _render_otp_html(
        heading="Verify your email address",
        greeting=greeting,
        intro=f"Enter this 6-digit code to verify your email address and create your {app_display_name()} workspace:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request this, ignore this email.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_password_reset_otp_email(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Your {app_display_name()} password reset code"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit verification code to reset your {app_display_name()} password:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not request a password reset, you can safely ignore this email.\n"
    )
    html_body = _render_otp_html(
        heading="Reset your password",
        greeting=greeting,
        intro=f"Enter this 6-digit code to choose a new password for your {app_display_name()} account:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request a reset, ignore this email.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_account_exists_email(*, to_email: str, display_name: str | None = None) -> None:
    """Notify an existing account holder that someone attempted to sign up with their email."""
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Sign-up attempt for your {app_display_name()} account"
    text_body = (
        f"{greeting}\n\n"
        f"Someone tried to create a new {app_display_name()} account using your email address.\n\n"
        "You already have an account with us. You can sign in directly, or use Forgot password "
        "on the sign-in page if you need to reset your password.\n\n"
        "If this wasn't you, no action is needed — your account remains secure.\n"
    )
    safe_greeting = html.escape(greeting)
    html_body = (
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "background:#f8fafc;padding:24px;color:#0f172a;\">"
        "<div style=\"max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;"
        "border-radius:12px;padding:28px;\">"
        f"<div style=\"font-weight:600;font-size:15px;color:#4f46e5;margin-bottom:12px;\">{app_display_name()}</div>"
        "<h1 style=\"font-size:20px;margin:0 0 12px 0;color:#0f172a;\">You already have an account</h1>"
        f"<p style=\"font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;\">{safe_greeting}</p>"
        "<p style=\"font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;\">"
        f"Someone tried to create a new {app_display_name()} account with your email address. "
        "Sign in with your existing account, or use Forgot password if you need to reset your password.</p>"
        "<p style=\"font-size:12px;line-height:1.5;margin:0;color:#64748b;\">"
        "If this wasn't you, you can safely ignore this email.</p></div></body></html>"
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)

def send_social_email_otp_email(
    *,
    to_email: str,
    code: str,
    provider_label: str,
    display_name: str | None = None,
) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    label = (provider_label or "social").strip()
    subject = f"Verify your email to finish {label} sign-in"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit verification code to confirm your email address and finish signing in with {label}:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not attempt to sign in, you can safely ignore this email.\n"
    )
    html_body = _render_otp_html(
        heading="Verify your email address",
        greeting=greeting,
        intro=f"Enter this 6-digit code to verify your email and complete your {label} sign-in:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request this, ignore this email.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
def send_verify_email_otp_email(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Verify your {app_display_name()} email address"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit verification code to confirm your {app_display_name()} email address:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once.\n"
    )
    html_body = _render_otp_html(
        heading="Verify your email address",
        greeting=greeting,
        intro=f"Enter this 6-digit code in {app_display_name()} to verify your email address:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_email_change_otp_email(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Confirm your new {app_display_name()} email address"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit verification code to confirm changing your {app_display_name()} email to this address:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not request an email change, you can safely ignore this message.\n"
    )
    html_body = _render_otp_html(
        heading="Confirm your new email address",
        greeting=greeting,
        intro="Enter this 6-digit code in Account Security to finish changing your email address:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request this, ignore this email.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_email_change_notice_email(*, to_email: str, new_email: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Your {app_display_name()} email address was changed"
    text_body = (
        f"{greeting}\n\n"
        f"Your {app_display_name()} account email was just changed to {new_email}. "
        "All existing sessions have been signed out.\n\n"
        "If you did not make this change, contact your administrator immediately.\n"
    )
    safe_greeting = html.escape(greeting)
    safe_new = html.escape(new_email)
    html_body = (
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "background:#f8fafc;color:#0f172a;padding:24px;\">"
        "<div style=\"max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;"
        "border-radius:12px;padding:28px;\">"
        f"<div style=\"font-weight:600;font-size:15px;color:#4f46e5;margin-bottom:12px;\">{app_display_name()}</div>"
        "<h1 style=\"font-size:20px;margin:0 0 12px 0;color:#0f172a;\">Email address changed</h1>"
        f"<p style=\"font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;\">{safe_greeting}</p>"
        f"<p style=\"font-size:14px;line-height:1.5;margin:0 0 12px 0;color:#334155;\">"
        f"Your {app_display_name()} account email was changed to <strong>{safe_new}</strong>. "
        "All existing sessions have been signed out.</p>"
        "<p style=\"font-size:12px;line-height:1.5;margin:0;color:#64748b;\">"
        "If you did not make this change, contact your administrator immediately.</p></div></body></html>"
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)

def send_email_otp_login_code(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Your {app_display_name()} sign-in code"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit code to sign in to your {app_display_name()} account:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not request a sign-in code, you can safely ignore this email.\n"
    )
    html_body = _render_otp_html(
        heading=f"Sign in to {app_display_name()}",
        greeting=greeting,
        intro=f"Enter this 6-digit code to sign in to your {app_display_name()} account:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request this, ignore this email.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_account_delete_otp_email(*, to_email: str, code: str, display_name: str | None = None) -> None:
    greeting = f"Hi {display_name.strip()}," if (display_name or "").strip() else "Hi,"
    subject = f"Confirm deletion of your {app_display_name()} account"
    text_body = (
        f"{greeting}\n\n"
        f"Use this 6-digit code to confirm permanent deletion of your {app_display_name()} account:\n\n"
        f"    {code}\n\n"
        "This code expires in 10 minutes and can only be used once. "
        "If you did not request account deletion, ignore this email and secure your account.\n"
    )
    html_body = _render_otp_html(
        heading="Confirm account deletion",
        greeting=greeting,
        intro=f"Enter this 6-digit code to permanently delete your {app_display_name()} account:",
        code=code,
        footer="This code expires in 10 minutes and can only be used once. If you didn't request this, secure your account.",
    )
    _send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
