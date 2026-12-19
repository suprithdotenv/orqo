"""Pluggable mail delivery. No SMTP is configured in the MVP: messages are logged (dev only)."""
import logging

log = logging.getLogger("orqo.mail")


def send_mail(to: str, subject: str, body: str) -> None:
    # TODO-free note: production deployments must replace this with a real SMTP/SES sender.
    log.warning("MAIL (not delivered; no SMTP configured) to=%s subject=%s body=%s", to, subject, body)
