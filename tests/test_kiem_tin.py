"""Thử ngoại tuyến giao điểm S01, WDI và NLI, không tải mô hình hoặc gọi mạng."""
from decimal import Decimal

import pytest

from backend.app import kiem_tin as demo, so_lieu_mo as wdi


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(wdi, "current", lambda *a: pytest.fail("Unexpected request"))
    monkeypatch.setattr(demo.nli_demo, "predict", lambda *a: pytest.fail("Unexpected inference"))
    monkeypatch.setattr(demo.kho_bao, "find", lambda *_: None)
    monkeypatch.setattr(demo.bao_truc_tuyen, "refresh", lambda: False)
    monkeypatch.setattr(demo.bao_truc_tuyen, "find", lambda groups, own: demo.bao_truc_tuyen.Found({}, {}, 1))


@pytest.mark.parametrize("text", [
    "GDP thực của Việt Nam năm 2024 là 476 tỷ USD.",
    "GDP Việt Nam năm 2023 tính theo giá cố định là 433 tỷ USD.",
    "Tốc độ tăng GDP Việt Nam quý II năm 2023 đạt 5%.",
    "Năm 2023, tổng dân số Việt Nam đạt 99 triệu người?",
    "Năm 2020, GDP Việt Nam giảm 3%.",
    "Dân số trẻ em Việt Nam năm 2022 là 30 triệu người.",
])
def test_unsupported_scope(text):
    assert wdi.parse(text)[0] is None
    out = demo.check(text, online=True)
    assert all(r["label"] == "UNASSESSED" and not r["evidence"] for r in out["claims"])


def test_real_growth_vs_current_prices():
    prop, _ = wdi.parse("GDP thực của Việt Nam năm 2024 tăng 7%.")
    assert prop.code == wdi.GROWTH and prop.compare(Decimal("7.04"))[0] == "SUPPORTED"
    prop, _ = wdi.parse("GDP theo giá hiện hành của Việt Nam năm 2024 là 476 tỷ USD.")
    assert prop.code == wdi.GDP


def test_downstream_failures_are_visible(monkeypatch):
    def unavailable(*args):
        raise TimeoutError
    def missing(*args):
        raise RuntimeError
    monkeypatch.setattr(wdi, "current", unavailable)
    monkeypatch.setattr(demo.nli_demo, "predict", missing)
    out = demo.check("Dân số Việt Nam năm 2021 là 98,94 triệu người.", online=True)
    row, = out["claims"]
    assert out["mode"] == "OFFLINE" and row["label"] == "SUPPORTED"
    assert row["evidence"][0]["origin"] == "OFFLINE" and row["model_label"] is None
    assert len(out["warnings"]) == 2


def test_online_sends_only_code_and_keeps_disagreement(monkeypatch):
    seen = []
    def fetch(code):
        seen.append(code)
        return wdi.local_data()[0][code], "2026-12-16"
    monkeypatch.setattr(wdi, "current", fetch)
    monkeypatch.setattr(demo.nli_demo, "predict", lambda *a: (0.05, 0.9, 0.05))
    data = demo.check("GDP thực của Việt Nam năm 2024 tăng 7,04%.", online=True)
    assert seen == [wdi.GROWTH] and data["mode"] == "ONLINE"
    row, = data["claims"]
    assert row["evidence"][0]["origin"] == "ONLINE"
    assert row["model_label"] == "REFUTED" and row["label"] == "SUPPORTED"


def test_pin_and_confirmation_fail_closed(tmp_path, monkeypatch):
    corrupt = tmp_path / "broken"
    corrupt.write_bytes(b"{}")
    monkeypatch.setattr(wdi, "FILE", corrupt)
    with pytest.raises(ValueError, match="thay đổi"):
        demo.check("Năm 2019, Việt Nam có 90 triệu người.")
    with pytest.raises(ValueError, match="chỉ dùng"):
        demo.check("Nội dung.", True, "a"*64)
    with pytest.raises(ValueError, match="Lựa chọn"):
        demo.check("https://baochinhphu.vn/bai.htm", True, True)
