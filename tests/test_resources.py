"""Test pencarian kursus/pelatihan (sumber belajar) dari internet."""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import resources as res
from backend.db import repositories as repo
from shared.schemas import Experience, Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _profil(major: str = "Ilmu Hukum", **overrides) -> StudentProfile:
    data = {
        "name": "Mahasiswa Uji",
        "major": major,
        "degree": "S1",
        "gpa": 3.5,
        "destination_countries": ["Indonesia"],
        "field_interest": ["Hukum Internasional"],
        "skills": [Skill(name="Legal drafting", level=4)],
        "experiences": [Experience(kind="organisasi", title="BEM")],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


class FakeSearcher:
    def __init__(self, hasil: list[dict] | None = None) -> None:
        self.queries: list[str] = []
        self.hasil = hasil or [
            {
                "url": "https://contoh.test/kursus-legal-drafting",
                "title": "Kursus Legal Drafting Bersertifikat",
                "content": "Kursus online bersertifikat untuk mahasiswa hukum.",
            },
            {
                "url": "https://contoh.test/sertifikasi-bnsp",
                "title": "Sertifikasi BNSP Manajemen Risiko",
                "content": "Sertifikasi resmi BNSP.",
            },
            {
                "url": "https://contoh.test/lomba-moot-court",
                "title": "Lomba Moot Court Nasional 2027",
                "content": "Kompetisi peradilan semu untuk mahasiswa.",
            },
        ]

    async def search(self, query: str, *, max_results: int = 5, depth: str = "basic"):  # noqa: ANN001
        self.queries.append(query)
        return self.hasil[:max_results]


class SearcherGagal:
    def __init__(self) -> None:
        from backend.integrations.tavily import TavilyError

        self.error = TavilyError("Kuota Tavily habis (429).")

    async def search(self, query: str, **kwargs):  # noqa: ANN001, ANN003
        raise self.error


# ── klasifikasi jenis ──────────────────────────────────────────────
@pytest.mark.parametrize(
    ("judul", "jenis"),
    [
        ("Kursus Online Data Analytics", "kursus"),
        ("Pelatihan Legal Drafting", "pelatihan"),
        ("Sertifikasi BNSP", "sertifikasi"),
        ("Lomba Moot Court Nasional", "lomba"),
        ("Program Magang Kemenkeu", "beasiswa_riset"),
        ("Halaman Tanpa Kata Kunci", "lainnya"),
    ],
)
def test_jenis_sumber_dikenali(judul: str, jenis: str) -> None:
    assert res._jenis({"title": judul, "url": "https://contoh.test", "content": ""}) == jenis


# ── pencarian ──────────────────────────────────────────────────────
def test_pencarian_menyimpan_sumber(siapkan_database) -> None:
    _profil()
    searcher = FakeSearcher()

    hasil = _jalankan(res.cari_sumber_pengembangan(searcher=searcher, limit=10))

    assert hasil["action"] == "resources"
    assert hasil["count"] >= 3
    assert searcher.queries, "harus ada query yang dijalankan"
    assert any("hukum" in q.lower() for q in searcher.queries)
    assert repo.count_resources() >= 3


def test_pencarian_tidak_duplikat(siapkan_database) -> None:
    _profil()
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))
    pertama = repo.count_resources()
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))

    assert repo.count_resources() == pertama, "URL yang sama tidak boleh tersimpan dua kali"


def test_pencarian_tanpa_profil() -> None:
    hasil = _jalankan(res.cari_sumber_pengembangan(student_id="tidak-ada", searcher=FakeSearcher()))
    assert hasil["action"] == "no_profile"
    assert "profil" in hasil["error"].lower()


def test_pencarian_tanpa_tavily(siapkan_database, monkeypatch) -> None:
    """Tanpa TAVILY_API_KEY harus memberi pesan jelas, bukan error teknis."""
    from backend.core import config

    settings = config.get_settings().model_copy(update={"tavily_api_key": None})
    monkeypatch.setattr(res, "get_settings", lambda: settings)

    hasil = _jalankan(res.cari_sumber_pengembangan())

    assert hasil["action"] == "no_search"
    assert "TAVILY_API_KEY" in hasil["error"]


def test_pencarian_gagal_sebagian_tetap_jalan(siapkan_database) -> None:
    _profil()
    hasil = _jalankan(res.cari_sumber_pengembangan(searcher=SearcherGagal(), limit=5))

    assert hasil["action"] == "resources"
    assert hasil["count"] == 0
    assert hasil["errors"], "kegagalan harus dilaporkan"


def test_cache_tersimpan_tanpa_internet(siapkan_database) -> None:
    _profil()
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))

    cache = res.sumber_tersimpan(limit=10)
    assert cache["count"] >= 3
    assert all(item["url"] for item in cache["items"])


# ── render ─────────────────────────────────────────────────────────
def test_render_menyertakan_label_belum_diverifikasi(siapkan_database) -> None:
    _profil()
    fakta = _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=5))
    teks = res.render(fakta)

    assert "BELUM diverifikasi" in teks
    assert "contoh.test" in teks


def test_render_pencarian_kosong(siapkan_database) -> None:
    teks = res.render({"action": "resources", "items": [], "count": 0})
    assert "Belum ada" in teks


# ── endpoint ───────────────────────────────────────────────────────
def test_endpoint_resources_tersimpan(client, siapkan_database) -> None:
    _profil()
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))

    data = client.get("/api/students/resources").json()
    assert data["count"] >= 1
    assert data["items"][0]["url"]


def test_endpoint_resources_search(client, siapkan_database, monkeypatch) -> None:
    _profil()

    async def fake_cari(student_id=None, *, limit=8, searcher=None):  # noqa: ANN001
        return {"action": "resources", "count": 1, "items": [{"url": "https://x.test", "title": "T"}], "tersimpan_total": 1}

    monkeypatch.setattr("backend.api.routes.students.cari_sumber_pengembangan", fake_cari)

    data = client.post("/api/students/resources/search").json()
    assert data["count"] == 1


def test_tool_agent_memakai_cache(siapkan_database) -> None:
    from agents.profile_agent import tools as profile_tools

    _profil()
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))

    fakta = _jalankan(profile_tools.cari_pengembangan_online(limit=5, pakai_cache=True))
    assert fakta["action"] == "resources"
    assert fakta["count"] >= 1


def test_detect_intent_mencari_kursus() -> None:
    from agents.profile_agent import tools as profile_tools

    for kalimat in ("carikan kursus untuk saya", "rekomendasi pelatihan", "ada sertifikasi apa"):
        call = profile_tools.detect_intent(kalimat)
        assert call is not None
        assert call.name == "cari_pengembangan_online"


# ── 7. cache difilter per jurusan (agar tidak salah tampil) ────────
def _tambah_sumber_lain(jurusan: str, url: str) -> None:
    repo.insert_resources(
        [
            {
                "url": url,
                "title": f"Kursus {jurusan}",
                "snippet": "contoh",
                "kind": "kursus",
                "jurusan": jurusan,
            }
        ]
    )


def test_cache_difilter_per_jurusan(siapkan_database) -> None:
    _profil("Ilmu Hukum")
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))
    _tambah_sumber_lain("Akuntansi", "https://contoh.test/kursus-akuntansi")

    hukum = res.sumber_tersimpan(limit=20, jurusan="Ilmu Hukum")
    akuntansi = res.sumber_tersimpan(limit=20, jurusan="Akuntansi")

    assert hukum["items"]
    assert {item["jurusan"] for item in hukum["items"]} == {"Ilmu Hukum"}
    assert akuntansi["items"]
    assert {item["jurusan"] for item in akuntansi["items"]} == {"Akuntansi"}
    assert hukum["count"] == len(hukum["items"])


def test_jurusan_tanpa_cache_kosong(siapkan_database) -> None:
    _profil("Ilmu Hukum")
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))

    hasil = res.sumber_tersimpan(limit=20, jurusan="Kedokteran Gigi")

    assert hasil["items"] == []
    assert hasil["count"] == 0


def test_pencarian_mengembalikan_seluruh_cache_jurusan(siapkan_database) -> None:
    _profil("Ilmu Hukum")
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))
    pertama = res.sumber_tersimpan(limit=20, jurusan="Ilmu Hukum")["count"]

    # Pencarian kedua dengan searcher berbeda; hasil lama harus tetap tampil.
    searcher = FakeSearcher(
        hasil=[
            {
                "url": "https://contoh.test/kursus-baru",
                "title": "Pelatihan Baru",
                "content": "pelatihan baru",
            }
        ]
    )
    hasil = _jalankan(res.cari_sumber_pengembangan(searcher=searcher, limit=10))

    assert hasil["count"] == 1
    assert len(hasil["items"]) == pertama + 1


def test_endpoint_menyaring_jurusan(client, siapkan_database) -> None:
    _profil("Ilmu Hukum")
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcher(), limit=10))
    _tambah_sumber_lain("Akuntansi", "https://contoh.test/kursus-akuntansi-2")

    hukum = client.get("/api/students/resources?jurusan=Ilmu Hukum").json()
    akuntansi = client.get("/api/students/resources?jurusan=Akuntansi").json()

    assert {item["jurusan"] for item in hukum["items"]} == {"Ilmu Hukum"}
    assert {item["jurusan"] for item in akuntansi["items"]} == {"Akuntansi"}


def test_filter_tahan_salah_ketik_jurusan(siapkan_database) -> None:
    # Cache lama bisa tersimpan dengan ejaan keliru; tetap harus tampil.
    _tambah_sumber_lain("akutansi", "https://contoh.test/kursus-akutansi")

    hasil = res.sumber_tersimpan(limit=20, jurusan="Akuntansi")

    assert hasil["items"]
    assert "akutansi" in {item["jurusan"] for item in hasil["items"]}


# ── 8. sumber dipisah: JURUSAN vs MINAT ───────────────────────────
class FakeSearcherUnik:
    """Searcher yang hasilnya berbeda untuk setiap query (mirip Tavily)."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, query: str, *, max_results: int = 5, depth: str = "basic"):  # noqa: ANN001
        self.queries.append(query)
        token = abs(hash(query)) % 100000
        return [
            {
                "url": f"https://contoh.test/{token}-{i}",
                "title": f"Sumber untuk {query[:40]}",
                "content": f"isi {query[:40]}",
            }
            for i in range(2)
        ]


def test_pencarian_memisahkan_jurusan_dan_minat(siapkan_database) -> None:
    _profil("Ilmu Hukum", field_interest=["video making"])
    searcher = FakeSearcherUnik()

    hasil = _jalankan(res.cari_sumber_pengembangan(searcher=searcher, limit=10))

    assert hasil["jurusan"] == "Ilmu Hukum"
    assert hasil["minat"] == "video making"
    assert hasil["items"] and all(item["asal"] == "jurusan" for item in hasil["items"])
    assert hasil["minat_items"]
    assert all(item["asal"] == "minat" for item in hasil["minat_items"])
    # query minat ikut dijalankan
    assert any("video" in q.lower() or "minat" in q.lower() for q in searcher.queries)


def test_sumber_tersimpan_memisahkan_minat(siapkan_database) -> None:
    _profil("Ilmu Hukum", field_interest=["video making"])
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcherUnik(), limit=10))

    hasil = res.sumber_tersimpan(limit=20, jurusan="Ilmu Hukum", minat="video making")

    assert hasil["count"] == len(hasil["items"])
    assert hasil["minat_count"] == len(hasil["minat_items"])
    assert hasil["items"] and hasil["minat_items"]
    assert not ({i["url"] for i in hasil["items"]} & {i["url"] for i in hasil["minat_items"]})


def test_endpoint_mengembalikan_dua_kelompok(client, siapkan_database) -> None:
    _profil("Ilmu Hukum", field_interest=["video making"])
    _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcherUnik(), limit=10))

    data = client.get(
        "/api/students/resources?jurusan=Ilmu Hukum&minat=video making"
    ).json()

    assert data["minat"] == "video making"
    assert data["items"] and data["minat_items"]
    assert all(item["asal"] == "jurusan" for item in data["items"])
    assert all(item["asal"] == "minat" for item in data["minat_items"])


def test_tanpa_minat_hanya_kelompok_jurusan(siapkan_database) -> None:
    _profil("Ilmu Hukum", field_interest=[])
    hasil = _jalankan(res.cari_sumber_pengembangan(searcher=FakeSearcherUnik(), limit=10))

    assert hasil["items"]
    assert hasil["minat_items"] == []
