"""Send site-idea notes via Mailcow SMTP (levkine.ca)."""

from __future__ import annotations

from email.message import EmailMessage
from urllib.parse import quote

from stork.effects import DEFAULT_ENV, DEFAULT_SMTP, Env, SmtpTransport


def ideas_to_address(*, env: Env = DEFAULT_ENV) -> str:
    return (env.get("STORK_IDEAS_TO") or "idobkin@gmail.com").strip()


def smtp_configured(*, env: Env = DEFAULT_ENV) -> bool:
    host = (env.get("STORK_SMTP_HOST") or "").strip()
    user = (env.get("STORK_SMTP_USER") or "").strip()
    password = env.get("STORK_SMTP_PASSWORD") or ""
    return bool(host and user and password)


def mailto_url(
    *,
    subject: str,
    body: str,
    to: str | None = None,
    env: Env = DEFAULT_ENV,
) -> str:
    addr = (to or ideas_to_address(env=env)).strip()
    return f"mailto:{addr}?subject={quote(subject)}&body={quote(body)}"


def send_idea_email(
    *,
    idea: str,
    from_name: str,
    board_id: str = "",
    board_url: str = "",
    env: Env = DEFAULT_ENV,
    smtp: SmtpTransport = DEFAULT_SMTP,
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
    to_addr = ideas_to_address(env=env)
    fallback = mailto_url(subject=subject, body=body, to=to_addr, env=env)

    if not smtp_configured(env=env):
        return {"sent": False, "via": "mailto", "mailto": fallback}

    host = (env.get("STORK_SMTP_HOST") or "mail.levkine.ca").strip()
    port = int((env.get("STORK_SMTP_PORT") or "587").strip() or "587")
    user = (env.get("STORK_SMTP_USER") or "").strip()
    password = env.get("STORK_SMTP_PASSWORD") or ""
    from_addr = (env.get("STORK_SMTP_FROM") or user).strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Reply-To"] = from_addr
    msg.set_content(body)

    smtp.send(host=host, port=port, user=user, password=password, msg=msg)
    return {"sent": True, "via": "smtp", "mailto": fallback}
