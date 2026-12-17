"""Infrastructure: sends email over SMTP. Real network I/O, so tests must patch it out."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage


class SmtpEmailer:
    def __init__(self, host: str = "localhost", sender: str = "rooms@example.com") -> None:
        self.host = host
        self.sender = sender

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.sender, to, subject
        message.set_content(body)
        with smtplib.SMTP(self.host) as smtp:
            smtp.send_message(message)
