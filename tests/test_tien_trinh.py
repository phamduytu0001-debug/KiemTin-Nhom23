"""M04 · S09 UI02–03. Chỉ chạy loopback, dữ liệu ví dụ và mô hình giả."""
from http.client import HTTPConnection
import json
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from M03 import demo
from backend.app import kiem_tin as api


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    api.kho_bao.store()  # nạp trước, lần đầu mất hơn hai giây nên ca đo thời điểm không được phụ thuộc vào nó
    monkeypatch.setattr(api.wdi, "current", lambda *_: pytest.fail("Không gọi mạng"))
    monkeypatch.setattr(api.nli_demo, "_engine", None)
    monkeypatch.setattr(api.kho_bao, "find", lambda *_: None)
    monkeypatch.setattr(api.nli_demo, "_Engine", lambda: pytest.fail("Không nạp mô hình thật"))


@pytest.fixture
def local():
    with demo.make() as server:
        server.page = demo.M04
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)


def post(server, action, payload, origin=None):
    client = HTTPConnection(*server.server_address, timeout=3)
    try:
        client.request("POST", "/demo/" + action, json.dumps(payload).encode(), {
            "Content-Type": "application/json", "Origin": origin or server.origin})
        response = client.getresponse()
        assert response.headers["Cache-Control"] == "no-store"
        return response.status, json.loads(response.read())
    finally:
        client.close()


def idle(server):
    assert server.check_lock.acquire(timeout=3)
    server.check_lock.release()


def test_local_routes_reject_wrong_origin_invalid_token_or_h17(local):
    for action in ("start", "progress", "cancel"):
        assert post(local, action, {}, "null")[0] == 403
    for payload in ({}, {"task": False}, {"task": "g"*64}, {"task": "a"*64, "extra": True}):
        assert post(local, "progress", payload)[0] == 400
    assert post(local, "progress", {"task": "a"*64}) == (200, {"status": "EXPIRED"})
    local.page = demo.PAGE
    for action in ("start", "progress", "cancel"):
        assert post(local, action, {})[0] == 404


def test_cancel_during_load_keeps_worker_until_safe_point(local, monkeypatch):
    loading, release = Event(), Event()

    def engine():
        loading.set()
        assert release.wait(3)
        return SimpleNamespace(device="cpu", scores=lambda *_: pytest.fail("Đã hủy trước suy luận"))

    monkeypatch.setattr(api.nli_demo, "_Engine", engine)
    payload = {"content": api.EXAMPLES[-1]["text"]}
    try:
        status, token = post(local, "start", payload)
        assert status == 202 and loading.wait(2)
        state = post(local, "progress", token)[1]
        assert state == dict(status="RUNNING", stage="LOADING", detected=3, selected=3, compared=1, predicted=0)
        assert post(local, "cancel", {"task": "f"*64})[1]["status"] == "EXPIRED"
        assert post(local, "progress", token)[1] == state
        for _ in range(2):
            assert post(local, "cancel", token)[1]["status"] == "CANCEL_REQUESTED"
        for path in ("start", "check"):
            assert post(local, path, payload)[0] == 409
    finally:
        release.set()
    idle(local)
    assert post(local, "progress", token) == (200, {"status": "CANCELLED"})


def test_cancel_during_read_does_not_start_extraction(local, monkeypatch):
    reading, release = Event(), Event()
    document = api._document

    def read(*args):
        reading.set()
        assert release.wait(3)
        return document(*args)

    monkeypatch.setattr(api, "_document", read)
    monkeypatch.setattr(api, "extract", lambda *_: pytest.fail("Không được bắt đầu bước sau"))
    try:
        status, token = post(local, "start", {"content": "văn bản chưa xử lý"})
        assert status == 202 and reading.wait(2)
        assert post(local, "cancel", token)[1] == dict(status="CANCEL_REQUESTED", stage="READING")
    finally:
        release.set()
    idle(local)
    assert post(local, "progress", token)[1] == {"status": "CANCELLED"}


def test_report_keeps_unselected_and_actual_pair(local, monkeypatch):
    engine = SimpleNamespace(device="cpu", scores=lambda *_: (.12, .18, .70))
    monkeypatch.setattr(api.nli_demo, "_Engine", lambda: engine)
    payload = {"content": " ".join(f"Dân số Việt Nam năm {year} là 101 triệu người."
                                   for year in range(2019, 2025)) + " Hôm nay trời đẹp."}
    status, token = post(local, "start", payload)
    assert status == 202
    idle(local)
    state = post(local, "progress", token)[1]
    assert state["status"] == "COMPLETED"
    report = state["result"]
    # Câu có dạng số liệu luôn được đối chiếu, kể cả khi vượt giới hạn năm câu (H-32).
    assert report["counts"] == dict(detected=7, selected=6, compared=6, predicted=6)
    assert report["document_score"] is None and report["completeness"] == "FULL"
    assert any("trọng tâm" in text for text in report["warnings"])
    for row in report["claims"]:
        if row["selected"]:
            assert row["model_input_ref"] == row["evidence"][0]["evidence_id"] + "-" + report["model"]["revision"]
            assert row["model_label"] == "REFUTED" and row["probabilities"] == [.12, .70, .18]
        else:
            assert row["label"] == "UNASSESSED" and not row["evidence"] and not row["model_label"]
    assert post(local, "cancel", token)[1] == {"status": "COMPLETED"}
    assert post(local, "progress", token)[1] == state
    local.task.forget()
    assert post(local, "progress", token)[1] == {"status": "EXPIRED"}


def test_model_failure_keeps_numeric_assessments(monkeypatch):
    def unavailable():
        raise OSError("không được lộ thông báo hệ thống")

    monkeypatch.setattr(api.nli_demo, "_Engine", unavailable)
    stages = []
    report = api.check(api.EXAMPLES[-1]["text"], progress=lambda stage, **_: stages.append(stage))
    assert stages.count("LOADING") == 1 and "PREDICTING" not in stages and stages[-1] == "REPORT"
    assert report["counts"] == dict(detected=3, selected=3, compared=2, predicted=0)
    assert [row["label"] for row in report["claims"]] == ["SUPPORTED", "REFUTED", "UNASSESSED"]
    assert all("model_input_ref" not in row for row in report["claims"])
    assert "không được lộ" not in str(report) and report["warnings"]


def test_preview_or_url_result_delivered_once(local, monkeypatch):
    for preview in (True, False):
        result = dict(input_type="url", text="Ví dụ kiểm thử")
        if preview:
            result.update(status="NEED_USER_ACTION", excerpt_token="b"*64)
        monkeypatch.setattr(api, "check", lambda **kwargs: result)
        status, token = post(local, "start", {"content": "bài thử nghiệm"})
        assert status == 202
        idle(local)
        assert post(local, "progress", token)[1] == dict(status="COMPLETED", result=result)
        assert post(local, "progress", token)[1] == {"status": "EXPIRED"}


def test_url_scope_and_single_use_after_confirmation(local, monkeypatch):
    from backend.app import bao_truc_tuyen, nguon_html, url_demo

    async def permitted(*_):
        return True

    monkeypatch.setattr(url_demo, "permitted", permitted)
    monkeypatch.setattr(bao_truc_tuyen, "refresh", lambda: False)
    monkeypatch.setattr(bao_truc_tuyen, "find", lambda groups, own: bao_truc_tuyen.Found({}, {}, 1))
    url = "https://baochinhphu.vn/vi-du.htm"
    calls = []
    async def download(address, *_):
        calls.append(address)
        return "<article><p>Việt Nam có 5 trạm.</p></article>".encode()

    monkeypatch.setattr(nguon_html, "_download", download)
    payload = {"content": url, "online": True}
    _, token = post(local, "start", payload)
    idle(local)
    preview = post(local, "progress", token)[1]["result"]
    assert preview["status"] == "NEED_USER_ACTION"
    assert post(local, "progress", token)[1] == {"status": "EXPIRED"}
    payload["accept_excerpt"] = preview["excerpt_token"]
    _, token = post(local, "start", payload)
    idle(local)
    report = post(local, "progress", token)[1]["result"]
    assert report["completeness"] == "PARTIAL" and report["input_type"] == "url"
    assert report["document_score"] is None and "phần trích" in report["scope"]
    assert payload["accept_excerpt"] not in str(report)
    assert post(local, "progress", token)[1] == {"status": "EXPIRED"}
    _, token = post(local, "start", payload)
    idle(local)
    assert post(local, "progress", token)[1]["status"] == "FAILED"
    assert calls == [url]


def test_server_errors_do_not_leak_input(local, monkeypatch):
    def error(**kwargs):
        raise RuntimeError(kwargs["content"])
    monkeypatch.setattr(api, "check", error)
    _, token = post(local, "start", {"content": "Không trả văn bản nếu lỗi"})
    idle(local)
    assert post(local, "progress", token)[1] == {"status": "FAILED", "detail": demo.FAILED}


def test_empty_selection_preserves_h17_response():
    content = "Dân số Việt Nam là bao nhiêu?"
    report = api.check(content, progress=lambda *a, **kw: None)
    assert report["counts"] == dict(detected=1, selected=0, compared=0, predicted=0)
    assert not report["claims"][0]["selected"]
    legacy = api.check(content)
    assert "counts" not in legacy and "selected" not in legacy["claims"][0]
    assert legacy["claims"][0]["label"] == "UNASSESSED"
