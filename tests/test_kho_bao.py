"""S03 kho báo trên máy và phần tổng hợp, dùng bài tự tạo và mô hình giả."""
import pytest

from backend.app import kho_bao, kiem_tin as demo
from backend.app.truy_hoi import rankings

ARTICLES = [
    dict(url="https://a.vn/1", host="a.vn", text="Hội Hoa Sen trồng 40 cây xanh tại xã Bình Minh vào tháng 3. Buổi lễ có nhiều học sinh tham gia. "
         "Hội Hoa Sen dự kiến trồng thêm cây vào mùa thu."),
    dict(url="https://b.vn/2", host="b.vn", text="Thư viện Mặt Trời mở cửa miễn phí cho thiếu nhi. Thư viện có hai tầng và một phòng đọc."),
]
TEXT = "Hội Hoa Sen trồng 40 cây xanh tại xã Bình Minh vào tháng 3."


@pytest.fixture
def store(monkeypatch):
    s = kho_bao.Store(ARTICLES)
    monkeypatch.setattr(kho_bao, "_store", s)
    monkeypatch.setattr(demo.wdi, "current", lambda *a: pytest.fail("Không gọi mạng"))
    monkeypatch.setattr(demo.bao_truc_tuyen, "find", lambda *a: pytest.fail("Không gọi mạng"))
    return s


def check(text=TEXT):
    return demo.check(text, progress=lambda *a, **k: None)


def test_index_matches_s03_formula_and_spans(store):
    texts = [ARTICLES[a]["text"][i:j] for a, i, j in store.passages]
    for query in ("Hội Hoa Sen trồng cây", "thư viện thiếu nhi", "không liên quan"):
        ranked = dict(store.rank(query))
        for i, (_, expected) in enumerate(rankings(query, texts)):
            assert ranked.get(i, 0.) == pytest.approx(expected)
    for hit in store.search("Hội Hoa Sen trồng cây"):
        assert ARTICLES[hit["article"]]["text"][hit["start"]:hit["end"]] == hit["passage"]


def test_windows_do_not_repeat_and_evidence_stays_in_one_article(store):
    hits = store.search("Hội Hoa Sen trồng cây thư viện")
    spans = [(h["article"], h["start"], h["end"]) for h in hits]
    assert not any(a == b and i < y and x < j for n, (a, i, j) in enumerate(spans) for b, x, y in spans[n+1:])
    assert kho_bao.evidence(hits, 0)["passage"] == hits[0]["passage"]
    assert kho_bao.evidence(hits, 500)["url"] == hits[0]["url"]
    assert kho_bao.evidence([], 100) is None


def test_unrelated_claim_is_rejected(store):
    assert kho_bao.find("Hội Hoa Sen trồng 90 cây xanh tại xã Bình Minh.")["url"] == "https://a.vn/1"
    assert kho_bao.find("Hội Hoa Sen trồng 90 cây xanh tại xã Bình Minh.", ["https://a.vn/1"]) is None
    assert kho_bao.find("Tàu vũ trụ hạ cánh xuống sao Hỏa sáng nay.") is None


@pytest.mark.parametrize("scores,label", [
    ((.9, .05, .05), "SUPPORTED"), ((.05, .9, .05), "REFUTED"), ((.1, .1, .8), "NEI"), ((.6, .3, .1), "NEI")])
def test_one_paper_gives_a_relation_but_no_score(store, monkeypatch, scores, label):
    """S06 §24 và §31: một nguồn thứ cấp là căn cứ hạn chế nên không có điểm, dù AI chắc đến đâu (H-36)."""
    seen = []
    monkeypatch.setattr(demo.nli_demo, "predict", lambda claim, passage, **_: seen.append(passage) or scores)
    monkeypatch.setattr(demo.second_reader, "predict", lambda claim, passage: scores)
    # Câu mẫu gần trùng nguyên văn đoạn, mà điểm bác bỏ là điểm giả. Tắt chốt "đoạn viết đúng như mệnh đề" của H-35.
    monkeypatch.setattr("backend.app.khop_tin.stated", lambda *_: False)
    out = check()
    row, = out["claims"]
    assert row["label"] == label and row["model_label"] == demo.LABELS[scores.index(max(scores))] and ("AI nhận định" in row["reason"]) == (label != "NEI")
    assert seen == [row["evidence"][0]["passage"]] and row["evidence"][0]["kind"] == "NEWS"
    assert out["content_score"] is out["document_score"] is None
    assert row["basis"]["sufficiency"] == ("INSUFFICIENT" if label == "NEI" else "LIMITED")


def test_missing_model_or_store_never_becomes_a_verdict(store, monkeypatch):
    def missing(*a, **k):
        raise RuntimeError("NLI_UNAVAILABLE")
    monkeypatch.setattr(demo.nli_demo, "predict", missing)
    out = check()
    assert out["claims"][0]["label"] == "UNASSESSED" and out["content_score"] is None and out["warnings"]

    def broken():
        raise OSError("đường dẫn riêng")
    monkeypatch.setattr(kho_bao, "store", broken)
    out = check()
    assert not out["claims"][0]["evidence"] and "đường dẫn riêng" not in str(out)
    assert any("kho báo" in w for w in out["warnings"])
    assert kho_bao.info() == dict(ready=False, articles=0, passages=0)


def test_package_without_articles_keeps_scores_and_says_so(store, monkeypatch, tmp_path):
    full = kho_bao.store()
    small = kho_bao.Frequencies(len(full.passages), {w: len(rows) for w, rows in full.postings.items()})
    claim, passage = full.articles[0]["text"][:80], full.articles[0]["text"]
    assert small.relevance(claim, passage) == full.relevance(claim, passage)
    assert small.idf("từkhôngcó") == full.idf("từkhôngcó") and small.search(claim) == []
    monkeypatch.setattr(kho_bao, "store", lambda: small)
    assert kho_bao.info() == dict(ready=False, articles=0, passages=0)
    out = check()
    assert not out["claims"][0]["evidence"] and "bật tra cứu trực tuyến" in out["claims"][0]["reason"]
    assert not any("kho báo" in w or "kho trên máy" in w for w in out["warnings"])


def test_accented_folder_gives_java_a_plain_copy(tmp_path):
    from backend.app.phobert_demo import _plain
    def lay(root):
        java, folder, harness = root / "java/bin/java.exe", root / "vnc/62bbc58fe5", root / "Segment.java"
        for file in (java, folder / "a.jar", harness):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("x")
        return java, folder, harness
    same = lay(tmp_path / "goi")
    assert _plain(*same, tmp_path) == same
    java, *_ = spaced = lay(tmp_path / "Do an (1)")
    moved = _plain(*spaced, tmp_path)
    assert moved[0] == java and all(" " not in str(p) and p.exists() for p in moved[1:])
    for _ in range(2):
        moved = _plain(*lay(tmp_path / "Đồ án"), tmp_path)
        assert all(str(p).isascii() and p.exists() for p in moved) and (moved[1] / "a.jar").read_text() == "x"
    assert sorted(p.name for p in (tmp_path / "KiemTin-62bbc58f").iterdir()) == ["Segment.java", "java", "vnc"]


def test_failed_plain_copy_does_not_block_the_next_try(tmp_path, monkeypatch):
    """Nghiệm thu H-39: một lần chép hỏng từng làm PhoBERT hỏng tới khi mở lại chương trình."""
    from backend.app import phobert_demo as p
    source, target, real = tmp_path / "nguon", tmp_path / "kho/vnc", p.shutil.copytree
    source.mkdir()
    (source / "a").write_text("x")
    def broken(a, b):
        real(a, b)
        raise PermissionError
    monkeypatch.setattr(p.shutil, "copytree", broken)
    with pytest.raises(PermissionError):
        p._once(source, target)
    assert not list(target.parent.iterdir())
    monkeypatch.setattr(p.shutil, "copytree", real)
    rename, tries = p.Path.rename, []
    def busy(self, to):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError
        return rename(self, to)
    monkeypatch.setattr(p, "sleep", lambda _: None)
    monkeypatch.setattr(p.Path, "rename", busy)
    assert (p._once(source, target) / "a").read_text() == "x" and len(tries) == 3
    assert [x.name for x in target.parent.iterdir()] == ["vnc"]


def test_store_moves_to_the_copy_when_the_old_folder_is_gone(tmp_path):
    """Ngày 26/12/2026 thư mục V1 không còn và trang báo không đọc được kho."""
    old, copy = tmp_path / "V1", tmp_path / "ban-sao"
    copy.mkdir()
    (copy / "manifest.json").write_text("{}", "utf-8")
    assert kho_bao.home((old, copy)) == copy
    old.mkdir()
    (old / "manifest.json").write_text("{}", "utf-8")
    assert kho_bao.home((old, copy)) == old
    assert kho_bao.home((tmp_path / "x", tmp_path / "y")) == tmp_path / "x"
