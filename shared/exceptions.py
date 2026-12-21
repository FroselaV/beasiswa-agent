"""Exception aplikasi dengan pesan siap tampil ke user."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Kesalahan yang aman ditampilkan ke user."""

    code = "app_error"
    status_code = 400

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"error": self.message, "code": self.code}
        if self.details:
            data["details"] = self.details
        return data


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404


class ValidationProblem(AppError):
    code = "invalid_input"
    status_code = 422


class AgentExecutionError(AppError):
    code = "agent_error"
    status_code = 500


class LLMError(AppError):
    code = "llm_error"
    status_code = 502
