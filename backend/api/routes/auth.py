"""Registrasi, login, dan sesi akun mahasiswa."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.db import repositories as repo

router = APIRouter(prefix="/auth", tags=["auth"])
MASA_SESI_HARI = 30


class RegisterInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginInput(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


def _email(value: str) -> str:
    value = value.strip().casefold()
    if value.count("@") != 1 or "." not in value.rsplit("@", 1)[-1] or any(c.isspace() for c in value):
        raise HTTPException(status_code=422, detail="Masukkan alamat email yang valid.")
    return value


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _new_session(account: dict[str, str]) -> dict[str, object]:
    token = secrets.token_urlsafe(40)
    expires = datetime.now() + timedelta(days=MASA_SESI_HARI)
    repo.create_auth_session(hashlib.sha256(token.encode()).hexdigest(), account["id"], expires.isoformat(timespec="seconds"))
    profile = repo.get_student(account["student_id"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(timespec="seconds"),
        "user": {"id": account["id"], "name": profile.name if profile else "Mahasiswa", "email": account["email"]},
        "student": profile.model_dump() if profile else None,
    }


@router.post("/register", summary="Buat akun mahasiswa")
def register(payload: RegisterInput) -> dict[str, object]:
    email = _email(payload.email)
    salt = secrets.token_bytes(16)
    account = repo.create_user_account(
        email=email,
        salt=salt.hex(),
        password_hash=_hash_password(payload.password, salt).hex(),
        name=payload.name.strip(),
    )
    if account is None:
        raise HTTPException(status_code=409, detail="Email ini sudah terdaftar. Silakan masuk.")
    return _new_session(account)


@router.post("/login", summary="Masuk ke akun mahasiswa")
def login(payload: LoginInput) -> dict[str, object]:
    account = repo.get_user_account(_email(payload.email))
    if not account:
        raise HTTPException(status_code=401, detail="Email atau kata sandi tidak cocok.")
    try:
        salt = bytes.fromhex(account["password_salt"])
        stored = bytes.fromhex(account["password_hash"])
    except ValueError:
        raise HTTPException(status_code=401, detail="Email atau kata sandi tidak cocok.") from None
    if not hmac.compare_digest(_hash_password(payload.password, salt), stored):
        raise HTTPException(status_code=401, detail="Email atau kata sandi tidak cocok.")
    return _new_session(account)


@router.get("/me", summary="Akun yang sedang masuk")
def me(request: Request) -> dict[str, object]:
    session = getattr(request.state, "auth_session", None)
    if not session:
        raise HTTPException(status_code=401, detail="Sesi tidak valid. Silakan masuk kembali.")
    profile = repo.get_student(session["student_id"])
    return {
        "user": {"id": session["account_id"], "name": profile.name if profile else "Mahasiswa", "email": session["email"]},
        "student": profile.model_dump() if profile else None,
    }


@router.post("/logout", summary="Keluar dari akun")
def logout(request: Request) -> dict[str, bool]:
    session = getattr(request.state, "auth_session", None)
    if session:
        repo.delete_auth_session(session["token_hash"])
    return {"ok": True}
