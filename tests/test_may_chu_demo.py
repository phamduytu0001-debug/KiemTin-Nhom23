"""Chỉ dùng loopback, trang và mô-đun kiểm tin giả. Không nạp mô hình."""
from http.client import HTTPConnection
import json
import sys
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from M03 import demo


@pytest.fixture(autouse=True)
def no_preload(monkeypatch):
    """Không để luồng nạp mô hình chạy lẫn sang ca khác."""
    monkeypatch.setattr("backend.app.kiem_tin.warm", lambda: None)


@pytest.fixture
def local(monkeypatch):
    calls = []

    def check(**kwargs):
        calls.append(kwargs)
        return {"result": "đã nhận"}

    api = SimpleNamespace(info=lambda: {"loaded": False}, check=check, calls=calls)
    monkeypatch.setitem(sys.modules, "backend.app.kiem_tin", api)
    monkeypatch.setattr(demo, "PAGE", SimpleNamespace(read_bytes=lambda: b"<script>abc</script>"))
    with demo.make() as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        try:
            yield server, api
        finally:
            server.shutdown()
            thread.join(2)


def request(server, method="GET", path="/", body=None, **headers):
    if method == "POST":
        headers = {"Content-Type": "application/json; charset=utf-8", "Origin": server.origin, **headers}
    if isinstance(body, dict):
        body = json.dumps(body, ensure_ascii=False).encode()
    connection = HTTPConnection(*server.server_address, timeout=3)
    try:
        connection.request(method, path, body, {k: v for k, v in headers.items() if v is not None})
        result = connection.getresponse()
        data = result.read()
        assert result.headers["Cache-Control"] == "no-store"
        assert "Access-Control-Allow-Origin" not in result.headers
        policy = result.headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in policy and "script-src 'unsafe-inline'" not in policy
        if result.headers.get_content_type() == "application/json":
            data = json.loads(data)
        else:
            assert "script-src 'sha256-ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0='" in policy
        if result.status >= 400:
            assert list(data) == ["detail"] and isinstance(data["detail"], str)
        return result.status, data
    finally:
        connection.close()


def test_loopback_page_info_and_defaults(local):
    server, api = local
    assert server.server_address == ("127.0.0.1", server.server_port)
    assert server.origin == f"http://127.0.0.1:{server.server_port}"
    assert request(server) == (200, b"<script>abc</script>")
    assert request(server, path="/demo/info") == (200, {"loaded": False})
    assert request(server, path="/demo.py")[0] == 404
    assert request(server, path="/demo/check")[0] == 404
    payload = {"content": "  Nội dung tiếng Việt.  "}
    assert request(server, "POST", "/demo/check", payload) == (200, {"result": "đã nhận"})
    accepted = dict(content="https://baochinhphu.vn/tin.htm", online=True, accept_excerpt="a"*64)
    for invalid in (True, 0, None, "a"*63, "g"*64):
        assert request(server, "POST", "/demo/check", dict(accepted, accept_excerpt=invalid))[0] == 400
    assert request(server, "POST", "/demo/check", accepted)[0] == 200
    assert api.calls == [dict(payload, online=False, accept_excerpt=False), accepted]


def test_browser_only_on_default_launch(monkeypatch):
    opened, served = [], []
    monkeypatch.setattr(demo.webbrowser, "open", opened.append)
    monkeypatch.setattr(demo, "Thread", lambda target, args, daemon:
                        SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(demo.LocalServer, "serve_forever", lambda self: served.append(self.origin))
    for flags in ([], ["--no-browser", "--port", "0"]):
        monkeypatch.setattr(sys, "argv", ["M03/demo.py", *flags])
        demo.main()
    assert len(served) == 2 and opened == [served[0] + "/"]


def test_exact_origin_host_and_size(local):
    server, api = local
    body = {"content": "bài viết"}
    assert request(server, Host="localhost")[0] == 403
    assert request(server, path="/demo/info", Origin="null")[0] == 403
    for origin in (None, "null", server.origin + "/", server.origin.replace("127.0.0.1", "localhost")):
        assert request(server, "POST", "/demo/check", body, Origin=origin)[0] == 403
    for headers, expected in [({"Host": "example.invalid"}, 403), ({"Content-Type": "text/plain"}, 415),
                              ({"Content-Length": str(demo.MAX_BYTES + 1)}, 413),
                              ({"Transfer-Encoding": "chunked", "Content-Length": "12"}, 400)]:
        assert request(server, "POST", "/demo/check", body, **headers)[0] == expected
    assert request(server, "POST", "/demo/check", {"content": "x" * 30_001})[0] == 413
    assert not api.calls


def test_invalid_inputs_do_not_call_backend(local):
    server, api = local
    for body in (b"[]", b"broken", b'{"content":"a","content":"b"}', b'{"content":"\\ud800"}',
                 {}, {"content": 1}, {"content": "  "}, {"content": "a", "online": 1},
                 {"content": "a", "accept_excerpt": "true"}, {"content": "a", "extra": 1}):
        assert request(server, "POST", "/demo/check", body)[0] == 400
    assert not api.calls


def test_only_check_exposes_approved_messages(local, capsys):
    server, api = local

    def fail(**kwargs):
        raise RuntimeError("dữ liệu riêng")

    def invalid(**kwargs):
        raise ValueError("Không đọc được bài.")

    body = {"content": "dữ liệu riêng"}
    api.check = fail
    assert request(server, "POST", "/demo/check", body) == (500, {"detail": demo.FAILED})
    api.info = api.check = invalid
    assert request(server, path="/demo/info") == (500, {"detail": demo.FAILED})
    assert request(server, "POST", "/demo/check", body) == (400, {"detail": "Không đọc được bài."})
    output = capsys.readouterr()
    assert "dữ liệu riêng" not in output.err + output.out


def test_timeout_keeps_lock_while_backend_still_works(local):
    server, api = local
    started, release = Event(), Event()

    def slow(**kwargs):
        started.set()
        release.wait(3)
        return {}

    api.check = slow
    server.wait_seconds = .05
    body = {"content": "tin"}
    try:
        assert request(server, "POST", "/demo/check", body)[0] == 504
        assert started.wait(1)
        assert request(server, "POST", "/demo/check", body)[0] == 409
        server.wait_seconds = 2
        assert request(server, path="/demo/info")[0] == 200
    finally:
        release.set()
    assert server.check_lock.acquire(timeout=2)
    server.check_lock.release()
    assert request(server, "POST", "/demo/check", body)[0] == 200


def test_offline_denies_online_before_dispatch(local):
    server, api = local
    server.page, server.offline = demo.M04, True
    api.info = lambda: {"live": True, "sources": 48}
    assert request(server, path="/demo/info") == (200, {"live": False, "sources": 48})
    for path in ("/demo/start", "/demo/check"):
        for body in ({"content": "văn bản", "online": True},
                     {"content": "   HTTPS://example.invalid/"},
                     {"content": "văn bản", "accept_excerpt": "a"*64}):
            status, error = request(server, "POST", path, body)
            assert status == 400 and "ngoại tuyến" in error["detail"]
    assert not api.calls
    assert request(server, "POST", "/demo/start", {"content": "văn bản"})[0] == 202


def test_offline_preflight_before_listener(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["M03/demo.py", "--offline", "--m04"])
    monkeypatch.setattr(demo, "make", lambda *_: pytest.fail("Không chạy máy chủ khi thiếu kho"))
    monkeypatch.setattr(demo, "_invoke", lambda _: (500, {"detail": "private"}))
    monkeypatch.setattr(demo.os, "environ", {})
    with pytest.raises(SystemExit):
        demo.main()
    assert demo.os.environ["HF_HUB_OFFLINE"] == "1"
    message = capsys.readouterr().err
    assert "kho số liệu" in message and "private" not in message


def test_server_close_waits_for_safe_point_and_forgets(monkeypatch):
    started, release, cancelled = Event(), Event(), Event()

    def fake(args):
        started.set()
        assert release.wait(3)
        with pytest.raises(demo.Stopped):
            args["progress"]("PREDICTING")
        return 200, {"result": "Dữ liệu cục bộ"}

    monkeypatch.setattr(demo, "_invoke", fake)
    server = demo.make()
    task = server.task = demo.LocalTask()
    read = task.read

    def observe(cancel=False):
        snapshot = read(cancel)
        if cancel:
            cancelled.set()
        return snapshot

    monkeypatch.setattr(task, "read", observe)
    server.check_lock.acquire()
    worker = Thread(target=task.execute, args=({}, server.check_lock))
    worker.start()
    closing = Thread(target=server.server_close)
    closing.start()
    try:
        assert started.wait(1) and cancelled.wait(1)
        assert closing.is_alive() and read()["status"] == "CANCEL_REQUESTED"
    finally:
        release.set()
        worker.join(3)
        closing.join(3)
    assert not closing.is_alive() and not worker.is_alive()
    assert task.read() == {"status": "EXPIRED"}
    assert task.timer.finished.is_set()
