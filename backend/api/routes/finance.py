from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from agents.finance_agent.tools import (
    atur_anggaran_bulanan,
    catat_pengeluaran,
    estimasi_biaya_negara,
    hapus_pengeluaran,
    ringkasan_keuangan,
    simulasi_dana_beasiswa,
)

router = APIRouter(prefix="/finance", tags=["finance"])


class BudgetInput(BaseModel):
    anggaran_bulanan: float = Field(..., ge=0)
    mata_uang: str = "IDR"


class ExpenseInput(BaseModel):
    deskripsi: str = Field(..., min_length=1, max_length=200)
    kategori: str = "pokok"
    jumlah: float = Field(..., gt=0)
    tanggal: str | None = None


class SimulationInput(BaseModel):
    nama_target: str = Field(..., min_length=1, max_length=120)
    target_biaya: float = Field(..., gt=0)
    dana_terkumpul: float = Field(0, ge=0)
    nabung_per_bulan: float = Field(0, ge=0)
    deadline_bulan: int | None = Field(None, ge=1, le=60)


@router.get("/summary")
def get_finance_summary():
    return ringkasan_keuangan()


@router.post("/budget")
def set_finance_budget(payload: BudgetInput):
    res = atur_anggaran_bulanan(
        anggaran_bulanan=payload.anggaran_bulanan,
        mata_uang=payload.mata_uang,
    )
    if res.get("action") == "invalid":
        raise HTTPException(status_code=400, detail=res.get("error", "Anggaran tidak valid."))
    return res


@router.post("/expenses")
def add_finance_expense(payload: ExpenseInput):
    res = catat_pengeluaran(
        deskripsi=payload.deskripsi,
        jumlah=payload.jumlah,
        kategori=payload.kategori,
        tanggal=payload.tanggal,
    )
    if res.get("action") == "invalid":
        raise HTTPException(status_code=400, detail=res.get("error", "Pengeluaran tidak valid."))
    return res


@router.delete("/expenses/{expense_id}")
def delete_finance_expense(expense_id: str):
    res = hapus_pengeluaran(expense_id)
    if res.get("action") == "not_found":
        raise HTTPException(
            status_code=404,
            detail=res.get("error", "Catatan pengeluaran tidak ditemukan."),
        )
    return res


@router.post("/simulate")
def simulate_scholarship_fund(payload: SimulationInput):
    res = simulasi_dana_beasiswa(
        nama_target=payload.nama_target,
        target_biaya=payload.target_biaya,
        dana_terkumpul=payload.dana_terkumpul,
        nabung_per_bulan=payload.nabung_per_bulan,
        deadline_bulan=payload.deadline_bulan,
    )
    if res.get("action") == "invalid":
        raise HTTPException(status_code=400, detail=res.get("error", "Data simulasi tidak valid."))
    return res


@router.get("/country-cost")
def get_country_cost(negara: str | None = None):
    return estimasi_biaya_negara(negara=negara)