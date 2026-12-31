"""Tests for site-idea email helper."""

from __future__ import annotations

from stork.effects import FakeEnv, FakeSmtpTransport
from stork.mail import mailto_url, send_idea_email, smtp_configured


def test_mailto_fallback_when_smtp_unset() -> None:
    env = FakeEnv({"STORK_IDEAS_TO": "idobkin@gmail.com"})
    smtp = FakeSmtpTransport()

    assert smtp_configured(env=env) is False
    result = send_idea_email(
        idea="Add dark stickers",
        from_name="Ira",
        board_id="b_x",
        env=env,
        smtp=smtp,
    )
    assert result["sent"] is False
    assert result["via"] == "mailto"
    assert "mailto:idobkin@gmail.com" in str(result["mailto"])
    assert "Add%20dark%20stickers" in str(result["mailto"]) or "dark" in str(result["mailto"])
    assert smtp.sent == []


def test_smtp_send() -> None:
    env = FakeEnv(
        {
            "STORK_SMTP_HOST": "mail.levkine.ca",
            "STORK_SMTP_PORT": "587",
            "STORK_SMTP_USER": "alerts@levkine.ca",
            "STORK_SMTP_PASSWORD": "secret",
            "STORK_IDEAS_TO": "idobkin@gmail.com",
        }
    )
    smtp = FakeSmtpTransport()

    result = send_idea_email(
        idea="Bigger help dialog",
        from_name="Ilia",
        board_url="https://stork.levkin.ca/b/x",
        env=env,
        smtp=smtp,
    )
    assert result["sent"] is True
    assert result["via"] == "smtp"
    assert len(smtp.sent) == 1
    sent = smtp.sent[0]
    assert sent.host == "mail.levkine.ca"
    assert sent.port == 587
    assert sent.user == "alerts@levkine.ca"
    assert sent.password == "secret"
    assert sent.msg["To"] == "idobkin@gmail.com"
    assert "Bigger help dialog" in sent.msg.get_content()


def test_mailto_url_encodes() -> None:
    url = mailto_url(subject="Hi", body="Line one\nLine two", to="ilia@levkine.ca")
    assert url.startswith("mailto:ilia@levkine.ca?")
    assert "subject=Hi" in url
