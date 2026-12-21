"""Pengirim email sederhana lewat SMTP (tanpa dependensi tambahan).

Dirancang untuk dua keadaan:
  - SMTP dikonfigurasi  -> benar-benar mengirim lewat smtplib
  - SMTP belum diisi    -> pemanggil mencatat status "simulasi" (fitur tetap
                           berjalan dan bisa didemokan tanpa akun email)
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from shared.exceptions import AppError

logger = logging.getLogger(__name__)


class EmailError(AppError):
    code = "email_error"
    status_code = 502


class EmailSender:
    """Klien SMTP minimal: satu pesan teks + opsional HTML."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        user: str = "",
        password: str = "",
        pengirim: str = "",
        starttls: bool = True,
        timeout: float = 20.0,
    ) -> None:
        self.host = host
        self.port = int(port or 587)
        self.user = user
        self.password = password
        self.pengirim = pengirim or user
        self.starttls = bool(starttls)
        self.timeout = timeout

    @property
    def siap(self) -> bool:
        return bool(self.host and self.user and self.password)

    def kirim(
        self,
        ke: str,
        subjek: str,
        teks: str,
        html: str | None = None,
    ) -> None:
        """Kirim satu email. Melempar EmailError bila gagal."""
        if not self.siap:
            raise EmailError("SMTP belum dikonfigurasi (SMTP_HOST/USER/PASSWORD).")
        if not ke or "@" not in ke:
            raise EmailError(f"Alamat email tujuan tidak sah: {ke!r}")

        pesan = EmailMessage()
        pesan["Subject"] = subjek
        pesan["From"] = formataddr(("Beasiswa Agent", self.pengirim))
        pesan["To"] = ke
        pesan.set_content(teks)
        if html:
            pesan.add_alternative(html, subtype="html")

        try:
            if self.starttls:
                with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(self.user, self.password)
                    server.send_message(pesan)
            else:
                with smtplib.SMTP_SSL(
                    self.host, self.port, timeout=self.timeout
                ) as server:
                    server.login(self.user, self.password)
                    server.send_message(pesan)
        except (smtplib.SMTPException, OSError) as exc:
            raise EmailError(f"Gagal mengirim email: {exc}") from exc

        logger.info("Email terkirim ke %s (%s)", ke, subjek)


def buat_sender() -> EmailSender:
    """Bangun EmailSender dari pengaturan aplikasi."""
    from backend.core.config import get_settings

    settings = get_settings()
    return EmailSender(
        host=settings.smtp_host,
        port=settings.smtp_port,
        user=settings.smtp_user,
        password=(
            settings.smtp_password.get_secret_value() if settings.smtp_password else ""
        ),
        pengirim=settings.alamat_pengirim,
        starttls=settings.smtp_starttls,
    )
