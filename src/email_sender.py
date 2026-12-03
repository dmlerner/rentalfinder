# src/email_sender.py
"""Send recommendation emails via local Postfix."""

import logging
import smtplib
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate
from pathlib import Path

logger = logging.getLogger(__name__)

ALEX_EMAIL = "you@example.com"
FROM_EMAIL = "you@example.com"


class EmailSender:
    def __init__(self, test_mode: bool = False):
        self.test_mode = test_mode
        # Always send to Alex for now - Dana's email removed to prevent accidental sends
        self.recipient = ALEX_EMAIL

    def send_recommendations(
        self,
        subject: str,
        body_html: str,
        image_paths: list[str] | None = None,
        recipient_override: str | None = None,
    ) -> bool:
        """
        Send the weekly recommendations email.

        Args:
            subject: Email subject line
            body_html: HTML body content
            image_paths: Optional list of image paths to embed inline
            recipient_override: Override recipient (for testing)

        Returns:
            True if sent successfully, False otherwise
        """
        recipient = recipient_override or self.recipient

        # Prefix subject in test mode
        if self.test_mode and not subject.startswith("[RENTAL-TEST]"):
            subject = f"[RENTAL-TEST] {subject}"

        msg = MIMEMultipart("related")
        msg["Subject"] = subject
        msg["From"] = FROM_EMAIL
        msg["To"] = recipient
        msg["Date"] = formatdate(localtime=True)

        # Create HTML part
        html_part = MIMEMultipart("alternative")

        # Plain text fallback
        plain_text = "Please view this email in an HTML-capable client."
        html_part.attach(MIMEText(plain_text, "plain"))

        # HTML content
        html_part.attach(MIMEText(body_html, "html"))
        msg.attach(html_part)

        # Attach inline images
        if image_paths:
            for i, img_path in enumerate(image_paths):
                try:
                    with open(img_path, "rb") as f:
                        img_data = f.read()

                    img = MIMEImage(img_data)
                    img.add_header("Content-ID", f"<image{i}>")
                    img.add_header(
                        "Content-Disposition", "inline", filename=Path(img_path).name
                    )
                    msg.attach(img)
                except Exception as e:
                    logger.warning(f"Failed to attach image {img_path}: {e}")

        try:
            with smtplib.SMTP("localhost") as server:
                server.send_message(msg)
            logger.info(f"Email sent to {recipient}")
            return True
        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False

    def send_error_alert(self, error_message: str, severity: str = "ERROR") -> bool:
        """Send error alert to Alex."""
        subject = f"[RENTAL-{severity}] Pipeline Issue"
        body = f"""
        <html>
        <body>
        <h2>Rental Pipeline {severity}</h2>
        <pre>{error_message}</pre>
        </body>
        </html>
        """

        return self.send_recommendations(
            subject=subject, body_html=body, recipient_override=ALEX_EMAIL
        )
