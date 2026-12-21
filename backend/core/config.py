"""Pengaturan aplikasi dari environment / file .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Student Agent"

    #: SQLite -- satu file, tanpa server.
    database_path: str = "storage/app.db"

    llm_provider: str = "mock"
    llm_model: str = "openai/gpt-oss-120b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr | None = None

    # ── pencarian & sinkronisasi katalog beasiswa ────────────────────
    #: Tavily hanya dipakai untuk MENEMUKAN halaman beasiswa (discovery).
    tavily_api_key: SecretStr | None = None

    # ── notifikasi email (SMTP) ─────────────────────────────────────
    #: Contoh: smtp.gmail.com (Gmail butuh App Password, bukan password akun).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr | None = None
    smtp_from: str = ""
    #: True untuk port 587 (STARTTLS), False untuk port 465 (SSL langsung).
    smtp_starttls: bool = True
    #: Matikan untuk berhenti mengirim email tanpa menghapus konfigurasi.
    notifikasi_email_aktif: bool = True
    #: Kirim pengingat otomatis dari dalam aplikasi (tanpa klik tombol).
    notifikasi_otomatis: bool = True
    #: Jeda pemeriksaan (menit). Pengiriman tetap maksimal sekali per item/hari.
    notifikasi_interval_menit: int = 180
    #: Pengingat HARIAN untuk kegiatan: dikirim tiap hari selama sisa <= N hari,
    #: sampai hari-H (termasuk hari-H). 0 = matikan pengingat harian.
    notifikasi_harian_kegiatan: int = 7
    #: Bila True, katalog dicek ulang otomatis saat user minta rekomendasi.
    scholarship_sync_enabled: bool = True
    #: Umur cache; dalam rentang ini katalog dianggap masih segar.
    scholarship_sync_ttl_hours: int = 12
    #: Batas halaman yang diproses sekali jalan (hemat kuota).
    scholarship_sync_max_sources: int = 5
    #: Task harian di lifespan (opsional; butuh backend hidup terus).
    scholarship_daily_sync: bool = False

    cors_origins: str = "http://localhost:5173,http://localhost:5174"

    @property
    def cors_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def db_file(self) -> Path:
        path = Path(self.database_path)
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def data_dir(self) -> Path:
        return PROJECT_ROOT / "data"

    @property
    def smtp_ready(self) -> bool:
        """True bila konfigurasi SMTP cukup untuk mengirim email."""
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def alamat_pengirim(self) -> str:
        return self.smtp_from or self.smtp_user

    @property
    def tavily_ready(self) -> bool:
        return bool(self.tavily_api_key and self.tavily_api_key.get_secret_value())

    @property
    def llm_ready(self) -> bool:
        return (
            self.llm_provider.strip().lower() != "mock"
            and bool(self.llm_base_url)
            and bool(self.llm_api_key and self.llm_api_key.get_secret_value())
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    """Dipakai di test yang mengganti environment."""
    get_settings.cache_clear()
    return get_settings()
