"""Trang demo trên máy cá nhân. Chỉ M04 mở thêm thao tác theo dõi và hủy."""
import argparse
from base64 import b64encode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import import_module
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import secrets
import socket
import sys
from threading import Lock, Thread, Timer
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
PAGE = ROOT / "M03/demo.html"
M04 = ROOT / "M04/kiem_tin.html"
MAX_BYTES = 384 * 1024  # Kể cả ký tự Unicode được JSON mã hóa thành cặp UTF-16.
MAX_CHARS = 30_000
FAILED = "Không thể xử lý yêu cầu lúc này. Vui lòng thử lại."


def _scripts(html):
    # Trình duyệt chuẩn hóa xuống dòng trước khi đối chiếu từng đoạn JS nội tuyến.
    page = html.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    blocks = re.findall(b"<script>(.*?)</script>", page, re.DOTALL)
    return " ".join("'sha256-" + b64encode(sha256(js).digest()).decode("ascii") + "'"
                    for js in blocks) or "'none'"


def _unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError
        data[key] = value
    return data


def _parse(body):
    data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.keys() - {"content", "online", "accept_excerpt"}:
        raise ValueError
    content = data.get("content")
    online, excerpt = data.get("online", False), data.get("accept_excerpt", False)
    if (not isinstance(content, str) or not content.strip() or type(online) is not bool
            or (excerpt is not False and
                (not isinstance(excerpt, str) or not re.fullmatch("[0-9a-f]{64}", excerpt)))):
        raise ValueError
    content.encode("utf-8")  # Không chuyển mã Unicode lỗi vào bộ phân tích.
    return dict(content=content, online=online, accept_excerpt=excerpt)


def _invoke(args):
    try:
        api = import_module("backend.app.kiem_tin")
        if args is None:
            result = api.info()
        else:
            try:
                result = api.check(**args)
            except ValueError as exc:
                # Chỉ check được phép chuyển thông báo nghiệp vụ đã kiểm soát cho người đọc.
                return 400, {"detail": str(exc) or FAILED}
        if isinstance(result, dict):
            return 200, result
    except Exception:
        pass
    return 500, {"detail": FAILED}


class Stopped(Exception):
    """Chỉ thoát ở ranh giới an toàn, không ngắt luồng đang dùng mô hình."""


class LocalTask:
    """Một lượt M04 trong RAM. Không ghi nội dung hoặc mã tác vụ ra đĩa."""
    def __init__(self):
        self.token = secrets.token_hex(32)
        self.lock = Lock()
        self.state = dict(status="RUNNING", stage="STARTING")
        self.timer = None

    def progress(self, stage, **counts):
        with self.lock:
            if self.state["status"] == "CANCEL_REQUESTED":
                raise Stopped
            self.state.update(stage=stage, **counts)

    def forget(self):
        with self.lock:
            self.state = dict(status="EXPIRED")
            if self.timer:
                self.timer.cancel()

    def read(self, cancel=False):
        with self.lock:
            if cancel and self.state["status"] == "RUNNING":
                self.state["status"] = "CANCEL_REQUESTED"
            snapshot = self.state.copy()
            if cancel:
                snapshot.pop("result", None)
            elif snapshot.get("result", {}).get("input_type") == "url":
                # CHG-17C chỉ cho chuyển phần trích trong phiên, không phát lại.
                self.state = dict(status="EXPIRED")
            return snapshot

    def execute(self, args, worker_lock):
        try:
            status, data = _invoke(dict(args, progress=self.progress))
            with self.lock:
                if self.state["status"] == "CANCEL_REQUESTED":
                    self.state = dict(status="CANCELLED")
                elif status != 200:
                    self.state = dict(status="FAILED", detail=data["detail"])
                else:
                    self.state = dict(status="COMPLETED", result=data)
                # TEXT có thể xem lại sau reload. URL chỉ chờ chuyển tới tab đang mở.
                self.timer = Timer(15 if data.get("input_type") == "url" else 300, self.forget)
                self.timer.daemon = True
                try:
                    self.timer.start()
                except RuntimeError:
                    self.state = dict(status="FAILED", detail=FAILED)
        finally:
            with self.lock:
                if self.state["status"] in ("RUNNING", "CANCEL_REQUESTED"):
                    self.state = dict(status="INTERRUPTED")
            worker_lock.release()


class Demo(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def _send(self, status, body, mime="application/json"):
        self.close_connection = True
        scripts = _scripts(body) if mime == "text/html" else "'none'"
        self.send_response_only(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; "
                         f"script-src {scripts}; style-src 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        try:
            body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            status, body = 500, json.dumps({"detail": FAILED}).encode()
        self._send(status, body)

    def _error(self, status, message):
        self._json(status, {"detail": message})
        if getattr(self, "command", None) == "POST" and not getattr(self, "taken", False):
            self._drain()

    def _drain(self):
        """Đọc bỏ phần gửi lên chưa đọc. Đóng ngay thì Windows cắt kết nối và trình duyệt mất luôn lời báo lỗi."""
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(.5)
            for _ in range(2 * MAX_BYTES // 65536):
                if not self.connection.recv(65536):
                    break
        except OSError:
            pass

    def send_error(self, code, message=None, explain=None):
        self._error(code, "Yêu cầu không được hỗ trợ.")

    def _allowed(self):
        origin = self.headers.get_all("Origin")
        return (self.headers.get_all("Host") == [self.server.host] and
                (origin == [self.server.origin] or (origin is None and self.command == "GET")))

    def _run(self, args):
        lock = self.server.info_lock if args is None else self.server.check_lock
        if not lock.acquire(blocking=False):
            return self._error(409, "Đang xử lý một yêu cầu khác. Vui lòng chờ.")
        if self.server.closing:
            lock.release()
            return self._error(503, FAILED)
        reply = Queue(maxsize=1)

        def execute():
            # Khi khách hết thời gian đợi, chỉ nhả khóa sau khi tác vụ thật kết thúc.
            try:
                response = _invoke(args)
            finally:
                lock.release()
            reply.put(response)

        try:
            Thread(target=execute, daemon=True).start()
        except RuntimeError:
            lock.release()
            return self._error(503, FAILED)
        try:
            status, obj = reply.get(timeout=self.server.wait_seconds)
        except Empty:
            return self._error(504, "Đã hết thời gian chờ. Tác vụ có thể vẫn đang chạy.")
        if args is None and status == 200 and self.server.offline:
            obj = dict(obj, live=False)
        self._json(status, obj)

    def do_GET(self):
        if not self._allowed():
            return self._error(403, "Hãy mở đúng địa chỉ demo trên máy này.")
        if self.path == "/demo/info":
            return self._run(None)
        if self.path != "/":
            return self._error(404, "Không tìm thấy trang.")
        try:
            body = getattr(self.server, "page", PAGE).read_bytes()
        except OSError:
            return self._error(503, "Không đọc được trang demo.")
        self._send(200, body, "text/html")

    def _start(self, args):
        worker = self.server.check_lock
        if not worker.acquire(blocking=False):
            return self._error(409, "Đang xử lý một yêu cầu khác. Vui lòng chờ.")
        task = LocalTask()
        previous = self.server.task
        self.server.task = task
        if self.server.closing:
            self.server.task = previous
            worker.release()
            return self._error(503, FAILED)
        try:
            Thread(target=task.execute, args=(args, worker), daemon=True).start()
        except RuntimeError:
            self.server.task = previous
            worker.release()
            return self._error(503, FAILED)
        if previous:
            previous.forget()
        self._json(202, {"task": task.token})

    def _progress(self, body):
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if (not isinstance(data, dict) or data.keys() != {"task"}
                or not isinstance(data["task"], str) or not re.fullmatch("[0-9a-f]{64}", data["task"])):
            raise ValueError
        task = self.server.task
        if not task or not secrets.compare_digest(task.token, data["task"]):
            return self._json(200, {"status": "EXPIRED"})
        self._json(200, task.read(cancel=self.path == "/demo/cancel"))

    def do_POST(self):
        if not self._allowed():
            return self._error(403, "Hãy mở đúng địa chỉ demo trên máy này.")
        m04 = getattr(self.server, "page", None) == M04
        if self.path != "/demo/check" and not (
                m04 and self.path in ("/demo/start", "/demo/progress", "/demo/cancel")):
            return self._error(404, "Không tìm thấy trang.")
        if (len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json" or "Content-Encoding" in self.headers):
            return self._error(415, "Cần gửi dữ liệu JSON UTF-8.")
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) != 1 or len(lengths[0]) > 10
                or not lengths[0].isascii() or not lengths[0].isdecimal()):
            return self._error(400, "Độ dài yêu cầu không hợp lệ.")
        size = int(lengths[0])
        if size > MAX_BYTES:
            return self._error(413, "Yêu cầu quá lớn.")
        try:
            body, self.taken = self.rfile.read(size), True
            if len(body) != size:
                raise ValueError
            if self.path in ("/demo/progress", "/demo/cancel"):
                return self._progress(body)
            args = _parse(body)
        except TimeoutError:
            return self._error(408, "Đã hết thời gian nhận dữ liệu.")
        except (ValueError, RecursionError):
            return self._error(400, "Kiểm tra nội dung và các tùy chọn.")
        if len(args["content"]) > MAX_CHARS:
            return self._error(413, "Nội dung vượt quá 30.000 ký tự.")
        if self.server.offline and (args["online"] or args["accept_excerpt"] or
                                    re.match(r"(?i)^https?://", args["content"].strip())):
            return self._error(400, "Bản ngoại tuyến chỉ kiểm văn bản với số liệu lưu trên máy.")
        if self.path == "/demo/start":
            return self._start(args)
        self._run(args)


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    wait_seconds = 180
    task = None
    offline = False
    closing = False

    def server_close(self):
        self.closing = True
        super().server_close()
        # HTTPServer cũng gọi server_close nếu bind lỗi trước khi tạo khóa.
        if not hasattr(self, "check_lock"):
            return
        if self.task:
            self.task.read(cancel=True)
        # Không ngắt Python trong lúc torch đang nạp hoặc chạy suy luận.
        with self.check_lock, self.info_lock:
            if self.task:
                self.task.forget()

    def handle_error(self, request, client_address):
        # Trình duyệt có thể đóng kết nối giữa lượt. Không in traceback hay dữ liệu nhận.
        pass


def make(port=0):
    server = LocalServer(("127.0.0.1", port), Demo)
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.host
    server.check_lock, server.info_lock = Lock(), Lock()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--m04", action="store_true", help="Mở giao diện số 7 của M04.")
    parser.add_argument("--offline", action="store_true",
                        help="Chỉ dùng kho số liệu cục bộ, từ chối URL và tra cứu trực tuyến.")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Cổng phải từ 0 đến 65535.")
    if args.offline:
        # Cố định chế độ trước cả lần nạp lười mô hình đầu tiên.
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        status, _ = _invoke(None)
        if status != 200:
            parser.error("Không đọc được kho số liệu hoặc thư viện của bản ngoại tuyến. "
                         "Hãy giải nén đầy đủ gói và chạy lại bằng Mo-Kiem-Tin.cmd.")
    try:
        server = make(args.port)
    except OSError:
        parser.error("Không mở được cổng nội bộ. Hãy thử lại với --port 0.")
    with server:
        server.offline = args.offline
        if args.m04:
            server.page = M04
            if not server.page.is_file():
                parser.error("Thiếu giao diện M04. Hãy kiểm tra tệp M04/kiem_tin.html trong bản giải nén.")
            Thread(target=import_module("backend.app.kiem_tin").warm, daemon=True).start()
        mode = "ngoại tuyến" if args.offline else "cục bộ"
        print(f"Mở {server.origin}/ để kiểm tra tin ({mode}). Nhấn Ctrl+C để đóng.", flush=True)
        if not args.no_browser:
            Thread(target=webbrowser.open, args=(server.origin + "/",), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if server.check_lock.locked():
                print("Đang chờ bước xử lý hiện tại dừng an toàn…", flush=True)


if __name__ == "__main__":
    main()
