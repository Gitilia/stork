"""Send site-idea notes via Mailcow SMTP (levkine.ca)."""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote


def ideas_to_address() -> str:
    return (os.environ.get("STORK_IDEAS_TO") or "idobkin@gmail.com").strip()


def smtp_configured() -> bool:
    host = (os.environ.get("STORK_SMTP_HOST") or "").strip()
    user = (os.environ.get("STORK_SMTP_USER") or "").strip()
    password = os.environ.get("STORK_SMTP_PASSWORD") or ""
    return bool(host and user and password)


def mailto_url(*, subject: str, body: str, to: str | None = None) -> str:
    addr = (to or ideas_to_address()).strip()
    return f"mailto:{addr}?subject={quote(subject)}&body={quote(body)}"


def send_idea_email(
    *,
    idea: str,
    from_name: str,
    board_id: str = "",
    board_url: str = "",
) -> dict[str, str | bool]:
    """Email an idea to STORK_IDEAS_TO. Returns {sent, via, mailto?}."""
    idea = (idea or "").strip()
    from_name = (from_name or "").strip() or "Someone"
    if not idea:
        raise ValueError("idea required")

    subject = f"Stork site idea from {from_name}"
    lines = [
        f"From: {from_name}",
        f"Board: {board_id or '(none)'}",
    ]
    if board_url:
        lines.append(f"URL: {board_url}")
    lines.extend(["", idea.strip(), "", "— sent from Stork"])
    body = "\n".join(lines)
    to_addr = ideas_to_address()
    fallback = mailto_url(subject=subject, body=body, to=to_addr)

    if not smtp_configured():
        return {"sent": False, "via": "mailto", "mailto": fallback}

    host = (os.environ.get("STORK_SMTP_HOST") or "mail.levkine.ca").strip()
    port = int((os.environ.get("STORK_SMTP_PORT") or "587").strip() or "587")
    user = (os.environ.get("STORK_SMTP_USER") or "").strip()
    password = os.environ.get("STORK_SMTP_PASSWORD") or ""
    from_addr = (os.environ.get("STORK_SMTP_FROM") or user).strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Reply-To"] = from_addr
    msg.set_content(body)

    context = ssl.create_default_context()
    with smtplib.SMTP(host, port, timeout=20) as smtp:
        smtp.ehlo()
        smtp.starttls(context=context)
        smtp.ehlo()
        smtp.login(user, password)
        smtp.send_message(msg)

    return {"sent": True, "via": "smtp", "mailto": fallback}
