"""Router profil mahasiswa (Agent 1)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.profile_agent.resources import (
    cari_sumber_pengembangan,
    sumber_tersimpan,
)
from agents.profile_agent import perubahan
from agents.profile_agent.tools import analyze_profile
from backend.db import repositories as repo
from shared.exceptions import NotFoundError, ValidationProblem
from shared.keterampilan_pilihan import (
    MAKS_KETERAMPILAN,
    nilai_keterampilan,
    pilihan_keterampilan,
    saran_keterampilan,
)
from shared.minat_pilihan import MAKS_MINAT, pilihan_minat, saring_minat
from shared.negara_pilihan import pilihan_negara
from shared.schemas import ProfileChangeRequest, SkillCheckRequest, Skill, StudentProfile

router = APIRouter(prefix="/students", tags=["students"])


@router.get("", summary="Daftar profil mahasiswa")
async def list_students() -> list[dict[str, Any]]:
    return [profil.model_dump() for profil in repo.list_students()]


@router.get("/current", summary="Profil yang sedang aktif")
async def current_student() -> dict[str, Any]:
    profil = repo.get_student()
    if profil is None:
        return {"student": None}
    return {"student": profil.model_dump()}


@router.get("/minat-options", summary="Daftar bidang minat yang boleh dipilih")
async def minat_options() -> dict[str, Any]:
    return pilihan_minat()


@router.get("/keterampilan-options", summary="Daftar keterampilan yang bisa dipilih")
async def keterampilan_options() -> dict[str, Any]:
    return pilihan_keterampilan()


@router.post("/keterampilan/cek", summary="Cek keterampilan tambahan sendiri")
async def keterampilan_cek(payload: SkillCheckRequest) -> dict[str, Any]:
    """Boleh menambah keterampilan di luar daftar asal masuk akal.

    Bila ditolak, kirim juga saran yang mirip dari daftar resmi.
    """
    hasil = await nilai_keterampilan(payload.nama)
    if not hasil["ok"]:
        hasil["saran"] = saran_keterampilan(payload.nama)[0][:8]
    return hasil


@router.get("/negara-options", summary="Daftar negara tujuan yang boleh dipilih")
async def negara_options() -> dict[str, Any]:
    return pilihan_negara()


# ── Chatbot perubahan profil (profil yang sudah dikunci) ───────────
@router.post("/changes/propose", summary="Ajukan perubahan profil lewat chat")
async def change_propose(payload: ProfileChangeRequest) -> dict[str, Any]:
    return await perubahan.usulkan(payload.message)


@router.post("/changes/{change_id}/confirm", summary="Setujui usulan perubahan profil")
async def change_confirm(change_id: str) -> dict[str, Any]:
    return perubahan.konfirmasi(change_id)


@router.post("/changes/{change_id}/cancel", summary="Batalkan usulan perubahan profil")
async def change_cancel(change_id: str) -> dict[str, Any]:
    return perubahan.batalkan(change_id)


@router.get("/changes", summary="Riwayat perubahan profil + sisa jatah")
async def change_history(limit: int = 10) -> dict[str, Any]:
    return perubahan.riwayat(limit=limit)


def periksa_minat(profile: StudentProfile) -> None:
    """Minat hanya boleh dari daftar resmi (tidak bisa diketik asal)."""
    sah, ditolak = saring_minat(profile.field_interest)
    if ditolak:
        raise ValidationProblem(
            "Bidang minat tidak ada di daftar: "
            + ", ".join(f"\"{item}\"" for item in ditolak)
            + ". Pilih dari daftar minat yang tersedia."
        )
    if len(sah) > MAKS_MINAT:
        raise ValidationProblem(f"Bidang minat maksimal {MAKS_MINAT}.")
    profile.field_interest = sah


async def periksa_keterampilan(profile: StudentProfile) -> None:
    """Keterampilan dari daftar, atau tambahan sendiri yang lolos pengecekan."""
    sah: list[Skill] = []
    ditolak: list[str] = []
    for skill in profile.skills:
        if not skill.name.strip():
            continue
        cek = await nilai_keterampilan(skill.name)
        if not cek["ok"]:
            ditolak.append(str(cek["alasan"]))
            continue
        nama = str(cek["nama"])
        if all(s.name.casefold() != nama.casefold() for s in sah):
            sah.append(Skill(name=nama, level=skill.level))
    if ditolak:
        raise ValidationProblem("Keterampilan belum sesuai: " + " ".join(ditolak))
    if len(sah) > MAKS_KETERAMPILAN:
        raise ValidationProblem(f"Keterampilan maksimal {MAKS_KETERAMPILAN}.")
    profile.skills = sah


@router.post("", summary="Simpan profil (buat baru atau perbarui)")
async def save_student(profile: StudentProfile) -> dict[str, Any]:
    """Simpan profil lalu KUNCI: setelah disimpan, profil tidak bisa diubah lagi."""
    if repo.is_student_locked(profile.id):
        raise ValidationProblem(
            "Profil sudah dikunci dan tidak bisa diubah lagi.",
            code="profile_locked",
            status_code=409,
        )
    periksa_minat(profile)
    await periksa_keterampilan(profile)
    tersimpan = repo.upsert_student(profile)
    repo.lock_student(tersimpan.id)
    terkunci = repo.get_student(tersimpan.id) or tersimpan
    return {"student": terkunci.model_dump()}


@router.delete("/{student_id}", summary="Hapus profil")
async def delete_student(student_id: str) -> dict[str, Any]:
    dihapus = repo.delete_student(student_id)
    if not dihapus:
        raise NotFoundError(f"Profil '{student_id}' tidak ditemukan.")
    return {"deleted": True, "student_id": student_id}


@router.post("/analyze", summary="Analisis profil + rencana pengembangan")
async def analyze(student_id: str | None = None) -> dict[str, Any]:
    return await analyze_profile(student_id=student_id)


@router.get("/resources", summary="Sumber belajar (kursus/sertifikasi) tersimpan")
async def resources(
    limit: int = 12,
    jurusan: str | None = None,
    minat: str | None = None,
) -> dict[str, Any]:
    return sumber_tersimpan(limit=limit, jurusan=jurusan, minat=minat)


@router.post("/resources/search", summary="Cari kursus/pelatihan di internet")
async def resources_search(limit: int = 8) -> dict[str, Any]:
    return await cari_sumber_pengembangan(limit=limit)


@router.get("/analyses", summary="Riwayat analisis profil")
async def analyses(student_id: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
    return repo.list_analyses(student_id, limit=limit)
