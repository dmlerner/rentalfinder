# tests/unit/test_email_sender.py
from unittest.mock import MagicMock, Mock, patch


def test_email_sender_sends_html():
    """EmailSender should send HTML email."""
    with patch("src.email_sender.smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__ = Mock(return_value=mock_server)
        mock_smtp.return_value.__exit__ = Mock(return_value=False)

        from src.email_sender import EmailSender

        sender = EmailSender(test_mode=True)

        result = sender.send_recommendations(
            subject="Test Subject",
            body_html="<h1>Test</h1>",
            recipient_override="test@example.com",
        )

        mock_server.send_message.assert_called_once()
        assert result == True


def test_email_sender_uses_test_recipient_in_test_mode():
    """In test mode, email should go to Alex, not Dana."""
    with patch("src.email_sender.smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__ = Mock(return_value=mock_server)
        mock_smtp.return_value.__exit__ = Mock(return_value=False)

        from src.email_sender import EmailSender

        sender = EmailSender(test_mode=True)

        sender.send_recommendations(subject="Test", body_html="<p>Test</p>")

        call_args = mock_server.send_message.call_args
        msg = call_args[0][0]
        assert msg["To"] == "you@example.com"


def test_email_sender_always_routes_to_alex_in_prod_mode():
    """In PROD mode (test_mode=False), email still goes to Alex — never to a
    per-user address. Guard against accidental sends to dana/kim/alex.
    """
    with patch("src.email_sender.smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__ = Mock(return_value=mock_server)
        mock_smtp.return_value.__exit__ = Mock(return_value=False)

        from src.email_sender import ALEX_EMAIL, EmailSender

        sender = EmailSender(test_mode=False)
        # The sender is hard-coded to ALEX_EMAIL even in prod.
        assert sender.recipient == ALEX_EMAIL == "you@example.com"
        sender.send_recommendations(subject="Prod", body_html="<p>Prod</p>")
        msg = mock_server.send_message.call_args[0][0]
        assert msg["To"] == "you@example.com"


def test_email_sender_adds_test_prefix():
    """In test mode, subject should have [RENTAL-TEST] prefix."""
    with patch("src.email_sender.smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__ = Mock(return_value=mock_server)
        mock_smtp.return_value.__exit__ = Mock(return_value=False)

        from src.email_sender import EmailSender

        sender = EmailSender(test_mode=True)

        sender.send_recommendations(subject="Weekly Picks", body_html="<p>Test</p>")

        call_args = mock_server.send_message.call_args
        msg = call_args[0][0]
        assert msg["Subject"].startswith("[RENTAL-TEST]")


def test_email_sender_prod_mode_uses_alex():
    """In prod mode, email should go to Alex (Dana's email temporarily removed)."""
    with patch("src.email_sender.smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__ = Mock(return_value=mock_server)
        mock_smtp.return_value.__exit__ = Mock(return_value=False)

        from src.email_sender import EmailSender

        sender = EmailSender(test_mode=False)

        sender.send_recommendations(subject="Weekly Picks", body_html="<p>Test</p>")

        call_args = mock_server.send_message.call_args
        msg = call_args[0][0]
        assert msg["To"] == "you@example.com"
        assert not msg["Subject"].startswith("[RENTAL-TEST]")
