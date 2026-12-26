"""Tên miền mẫu dùng trong ca kiểm được coi là các tòa soạn khác nhau. Danh mục thật không đổi."""
import pytest

from backend.app import nguon_tin

SAMPLES = [f"{x}.vn" for x in "abcd"] + [f"b{n}.vn" for n in range(10)]


@pytest.fixture(autouse=True)
def sample_publishers(monkeypatch):
    for host in SAMPLES:
        monkeypatch.setitem(nguon_tin.PUBLISHERS, host, nguon_tin.Publisher("báo " + host, nguon_tin.PRESS, "Tòa soạn " + host))
