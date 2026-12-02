"""Optional SMTP email delivery. Silently does nothing when credentials are missing."""
import logging
import smtplib
import threading
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger(__name__)


def is_configured():
    cfg = current_app.config
    return bool(cfg.get('MAIL_USERNAME') and cfg.get('MAIL_PASSWORD'))


def _deliver(settings, to, subject, body):
    try:
        msg = EmailMessage()
        msg['Subject'] = subject
        msg['From'] = settings['sender'] or settings['username']
        msg['To'] = to
        msg.set_content(body)
        with smtplib.SMTP(settings['server'], settings['port'], timeout=15) as smtp:
            smtp.starttls()
            smtp.login(settings['username'], settings['password'])
            smtp.send_message(msg)
    except Exception as exc:  # noqa: BLE001 - email must never break the app
        log.warning('Email delivery failed: %s', exc)


def send_email(to, subject, body):
    """Send an email in a background thread. Returns False when email is disabled."""
    cfg = current_app.config
    if not to or cfg.get('TESTING') or not is_configured():
        return False
    settings = {'server': cfg['MAIL_SERVER'], 'port': cfg['MAIL_PORT'], 'username': cfg['MAIL_USERNAME'],
                'password': cfg['MAIL_PASSWORD'], 'sender': cfg.get('MAIL_DEFAULT_SENDER')}
    threading.Thread(target=_deliver, args=(settings, to, subject, body), daemon=True).start()
    return True
