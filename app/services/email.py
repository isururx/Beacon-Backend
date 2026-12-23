from email.message import EmailMessage
import asyncio
import smtplib
import ssl

from app.core.config import settings


def smtp_is_configured() -> bool:
    return bool(
        settings.SMTP_USERNAME.strip()
        and settings.SMTP_APP_PASSWORD.strip()
        and settings.SMTP_FROM_EMAIL.strip()
    )


def _send_email_sync(to_email: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    if not smtp_is_configured():
        raise RuntimeError("Gmail SMTP is not configured")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    message["To"] = to_email
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(settings.SMTP_USERNAME, settings.SMTP_APP_PASSWORD.replace(" ", ""))
        server.send_message(message)


async def send_email(to_email: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    """Send an email through configured SMTP without blocking the async event loop."""
    await asyncio.to_thread(_send_email_sync, to_email, subject, text_body, html_body)
