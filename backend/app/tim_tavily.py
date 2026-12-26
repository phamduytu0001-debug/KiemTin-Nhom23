"""H-30. Tìm địa chỉ bài qua Tavily trong gói miễn phí, bổ sung cho chỉ mục địa chỉ bài trên máy.

Chỉ nhận địa chỉ. Không dùng câu trả lời hay đoạn trích của dịch vụ làm bằng chứng. Khóa do người giữ
tài khoản tự nhập trên máy, mã hóa bằng DPAPI cho tài khoản Windows hiện tại, nằm ngoài Git.
"""
import asyncio
import ctypes
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
from threading import Lock
from urllib.parse import urldefrag, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
KEY = ROOT / "runtime" / "access" / "tavily.dpapi"
USED = ROOT / "runtime" / "access" / "tavily_dung.sqlite"
PAUSED = ROOT / "runtime" / "access" / "tavily_tat"   # có tệp này thì giữ khóa nhưng không gọi, để dành lượt
API = "https://api.tavily.com/search"
MONTHLY = 950     # gói miễn phí có 1.000 lượt mỗi tháng, dừng sớm để không chạm mức trả phí
KEEP = timedelta(days=3)   # câu hỏi lại trong thời gian này dùng địa chỉ đã nhớ, không tốn lượt
RESULTS = 10
SECONDS = 10
# Báo có giấy phép và cổng thông tin nhà nước. Không tìm trên mạng xã hội, diễn đàn hay blog.
TRUSTED = (
    "vietnamplus.vn nhandan.vn tienphong.vn dantri.com.vn vietnamnet.vn tuoitre.vn thanhnien.vn vtv.vn vnexpress.net "
    "nld.com.vn baochinhphu.vn vov.vn qdnd.vn znews.vn laodong.vn sggp.org.vn cand.com.vn baotintuc.vn hanoimoi.vn "
    "cand.vn baoquocte.vn plo.vn vneconomy.vn vtcnews.vn suckhoedoisong.vn kinhtedothi.vn baophapluat.vn daibieunhandan.vn cafef.vn "
    "chinhphu.vn quochoi.vn nso.gov.vn moh.gov.vn moet.gov.vn mic.gov.vn mst.gov.vn mof.gov.vn moit.gov.vn mofa.gov.vn moha.gov.vn moj.gov.vn "
    "bvhttdl.gov.vn bocongan.gov.vn sbv.gov.vn nchmf.gov.vn vff.org.vn").split()
_lock = Lock()
_state = dict(off=None)


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(raw, protect):
    """Mã hóa hoặc giải mã theo tài khoản Windows đang đăng nhập."""
    source, target = _Blob(len(raw), ctypes.create_string_buffer(raw, len(raw))), _Blob()
    call = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError("KEY_STORE")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(target.data, ctypes.c_void_p))


def save(key):
    key = key.strip()
    if not key.startswith("tvly-") or not key.isascii() or not key.isprintable() or " " in key or not 12 <= len(key) <= 200:
        raise ValueError("Khóa Tavily bắt đầu bằng tvly- và không có dấu cách.")
    KEY.parent.mkdir(parents=True, exist_ok=True)
    KEY.write_bytes(_dpapi(key.encode("ascii"), True))
    _state["off"] = None


def _key():
    if PAUSED.exists():
        return None
    if value := os.environ.get("TAVILY_API_KEY"):
        return value.strip()
    try:
        return _dpapi(KEY.read_bytes(), False).decode("ascii")
    except (OSError, ValueError, AttributeError):
        return None


def _month():
    return datetime.now(UTC).strftime("%Y-%m")


def _table():
    USED.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(USED, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS thang(thang TEXT PRIMARY KEY, luot INTEGER NOT NULL)")
    return db


def used():
    if not USED.is_file():
        return 0
    db = _table()
    try:
        return (db.execute("SELECT luot FROM thang WHERE thang=?", (_month(),)).fetchone() or (0,))[0]
    finally:
        db.close()


def _memory(body, urls=None):
    """Đọc hoặc ghi các địa chỉ đã tìm. Chỉ giữ mã băm của câu hỏi, không giữ nguyên văn. Lỗi tệp thì coi như chưa nhớ."""
    name, now = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(), datetime.now(UTC)
    try:
        db = _table()
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS nho(ma TEXT PRIMARY KEY, dia_chi TEXT NOT NULL, luc TEXT NOT NULL)")
                if urls:
                    db.execute("INSERT OR REPLACE INTO nho VALUES(?,?,?)", (name, json.dumps(urls), now.isoformat()))
                    return urls
                found = db.execute("SELECT dia_chi FROM nho WHERE ma=? AND luc>?", (name, (now - KEEP).isoformat())).fetchone()
                return json.loads(found[0]) if found else None
        finally:
            db.close()
    except (OSError, sqlite3.Error, ValueError):
        return None


def _reserve():
    """Trừ trước khi gọi. Lượt lỗi vẫn tính để không bao giờ đếm thiếu."""
    with _lock:
        db = _table()
        try:
            with db:
                db.execute("INSERT OR IGNORE INTO thang VALUES(?,0)", (_month(),))
                return db.execute("UPDATE thang SET luot=luot+1 WHERE thang=? AND luot<?", (_month(), MONTHLY)).rowcount == 1
        finally:
            db.close()


def info():
    """Không trả khóa, chỉ cho biết có dùng được không."""
    try:
        return dict(ready=_key() is not None and _state["off"] is None, used=used(), limit=MONTHLY)
    except (OSError, sqlite3.Error):
        return dict(ready=False, used=0, limit=MONTHLY)


def trusted(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == d or host.endswith("." + d) for d in TRUSTED)


async def search(text, *, transport=None):
    """Trả (địa chỉ, lỗi). Lỗi là câu cho người dùng, không chứa khóa hay phản hồi của dịch vụ."""
    key = _key()
    if not key or _state["off"]:
        return [], _state["off"]
    body = dict(query=text[:380], topic="general", search_depth="basic", auto_parameters=False, max_results=RESULTS,
                include_answer=False, include_raw_content=False, include_domains=list(TRUSTED))
    if known := _memory(body):
        return known, None
    if not _reserve():
        return [], "Đã hết lượt Tavily miễn phí của tháng này."
    try:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=SECONDS, transport=transport) as http:
            reply = await http.post(API, json=body, headers={"Authorization": "Bearer " + key})
        if reply.status_code in (401, 403):
            _state["off"] = "Khóa Tavily không đúng hoặc đã bị khóa. Hãy nhập lại bằng Mo-Nhap-Khoa-Tavily.cmd."
            return [], _state["off"]
        if reply.status_code in (432, 433):
            _state["off"] = "Đã hết lượt Tavily miễn phí của tháng này."
            return [], _state["off"]
        if reply.status_code != 200:
            return [], "Tavily đang bận hoặc gặp lỗi."
        rows = reply.json()["results"]
        urls = [urldefrag(r["url"]).url for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str)]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return [], "Không kết nối được Tavily."
    urls = [u for u in dict.fromkeys(urls) if trusted(u)]
    _memory(body, urls)
    return urls, None


def _clipboard():
    """Chữ trong bộ nhớ tạm của Windows, rỗng nếu không đọc được."""
    from ctypes import wintypes as w
    from time import sleep
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.OpenClipboard.argtypes = [w.HWND]
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [w.UINT], w.HANDLE
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [w.HGLOBAL], w.LPVOID
    kernel.GlobalUnlock.argtypes = [w.HGLOBAL]
    for _ in range(10):     # chương trình khác có thể đang giữ
        if user.OpenClipboard(None):
            break
        sleep(.05)
    else:
        return ""
    try:
        handle = user.GetClipboardData(13)      # CF_UNICODETEXT
        place = kernel.GlobalLock(handle) if handle else None
        if not place:
            return ""
        try:
            return ctypes.wstring_at(place)
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()


def ask(prompt, read=None, paste=_clipboard):
    """Đọc khóa, chỉ hiện dấu sao. getpass không dán được bằng Ctrl+V nên tự xử lý phím đó.

    Nhấn Enter khi chưa gõ gì thì lấy khóa từ bộ nhớ tạm.
    """
    if read is None:
        if not sys.stdin.isatty():
            return sys.stdin.readline().strip()
        from msvcrt import getwch as read
    print(prompt, end="", flush=True)
    typed = ""
    while True:
        key = read()
        if key in "\r\n":
            break
        if key == "\x03":
            print()
            raise KeyboardInterrupt
        if key in "\x00\xe0":      # phím mũi tên, phím chức năng gồm hai mã. Shift+Insert là dán
            key = "\x16" if read() == "\x52" else ""
        if key == "\x08":
            if typed:
                typed = typed[:-1]
                print("\b \b", end="", flush=True)
            continue
        new = paste().strip() if key == "\x16" else key
        new = "".join(c for c in new if c.isprintable())
        typed += new
        print("*" * len(new), end="", flush=True)
    print()
    return (typed or paste()).strip().strip("\"'")


def main():
    if "--xoa" in sys.argv:
        KEY.unlink(missing_ok=True)
        print("Đã xóa khóa Tavily trên máy này.")
        return
    print("Sao chép khóa trên trang Tavily, quay lại cửa sổ này rồi nhấn Enter.")
    print("Cũng có thể dán bằng Ctrl+V hoặc chuột phải rồi nhấn Enter. Khóa chỉ hiện dấu sao và được lưu mã hóa trên máy này.")
    for left in (2, 1, 0):
        try:
            key = ask("Khóa: ")
            save(key)
            break
        except ValueError as error:
            print(f"Nhận được {len(key)} ký tự nhưng không phải khóa. {error}")
            if not left:
                raise SystemExit("Chưa lưu khóa. Hãy sao chép lại khóa rồi mở lại tệp này.") from None
        except KeyboardInterrupt:
            raise SystemExit("Đã dừng, chưa lưu khóa.") from None
    print(f"Đã lưu khóa {len(key)} ký tự. Đang tìm thử một lượt.")
    urls, problem = asyncio.run(search("Việt Nam vô địch AFF Cup 2024"))
    print(problem or f"Khóa dùng được. Lượt thử tìm thấy {len(urls)} bài.")
    print(f"Đã dùng {used()}/{MONTHLY} lượt trong tháng, đếm trên máy này.")
    print("Nếu trang Kiểm Tin đang mở, hãy đóng cửa sổ lệnh của trang rồi mở lại.")


if __name__ == "__main__":
    main()
