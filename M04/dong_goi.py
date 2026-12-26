"""Dựng gói chạy được cho người ngoài nhóm: giải nén rồi bấm Mo-Kiem-Tin.cmd.

Chỉ lấy đúng tệp chương trình nạp khi chạy. Không kèm bài báo và nhãn ViFactCheck, khóa, tài liệu nội bộ, ca kiểm.
Cách dùng, từ gốc kho: python -B -X utf8 M04/dong_goi.py <thư mục chưa có>/KiemTin [--zip <tệp chưa có>.zip]
"""
import argparse
from hashlib import file_digest
from importlib.metadata import distribution
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WHEEL = "torch-2.11.0+cpu-cp313-cp313-win_amd64.whl"
APP = ("ban_chup bao_truc_tuyen chi_muc_bao doc_doan hop_dong ket_luan_tin kho_bao khop_tin kiem_tin nguon_html nguon_tin nli_demo "
       "phobert_demo so_lieu_mo so_sanh tach_y tham_dinh than_bai tim_tavily tong_hop truy_hoi url_demo van_ban").split()
CODE = [*(f"backend/app/{n}.py" for n in APP), "M02/lab/nli.json", "M02/verify09/Segment.java", "M02/verify09/inputs.json",
        "M02/verify09/segmentation.json", "M03/demo.py", "M03/so_lieu_vn.json", "M03/so_lieu_nso.json",
        "M04/kiem_tin.html", "M04/mo_hinh.json", "M04/mo_hinh_doc.json"]
MODELS = ["runtime/lab/nli", "runtime/mo-hinh", "runtime/mo-hinh-doc", "runtime/f09/vnc",
          "runtime/env/hf-auth/models--vinai--phobert-base/snapshots"]
LIBRARIES = ["torch", "transformers", "safetensors", "sentencepiece", "tokenizers", "httpx", "pydantic", "numpy", "certifi", "tzdata"]
SKIP_STD = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__", "lib2to3"}
JAVA = "java.base,java.logging,java.xml,jdk.compiler,jdk.zipfs"

RUN = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title Kiem Tin
if not exist "runtime\python\python.exe" goto unpack
if not exist "runtime\mo-hinh-doc" goto unpack
set "PATH=%~dp0runtime\java\bin;%PATH%"
echo Dang mo Kiem Tin. Trinh duyet se tu mo sau it giay.
echo Lan dau nap AI co the mat vai phut. Hay giu cua so nay trong luc dung.
"runtime\python\python.exe" -I -X utf8 M03\demo.py --m04 %*
if errorlevel 1 (
    echo.
    echo Chuong trinh dung vi loi. Xem muc Xu ly loi trong HUONG_DAN.txt.
    pause
    exit /b 1
)
exit /b 0
:unpack
echo Chua giai nen day du. Hay bam chuot phai vao tep zip, chon Extract All, roi mo lai trong thu muc vua giai nen.
pause
exit /b 1
"""
KEY = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Khong bat buoc. Khoa Tavily giup tim them bai tren mang.
echo Lay khoa mien phi tai https://app.tavily.com
"runtime\python\python.exe" -I -X utf8 backend\app\tim_tavily.py %*
pause
"""


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def library_files():
    """Đúng các thư viện chương trình cần cùng phụ thuộc bắt buộc. torch lấy từ bản CPU."""
    from packaging.requirements import Requirement
    seen, todo = set(), list(LIBRARIES)
    while todo:
        name = todo.pop().lower().replace("_", "-")
        if name in seen:
            continue
        seen.add(name)
        dist = distribution(name)
        for text in dist.requires or ():
            need = Requirement(text)
            if not need.marker or need.marker.evaluate({"extra": ""}):
                todo.append(need.name)
        if name == "torch":
            continue
        for file in dist.files:
            if ".." in file.parts or "__pycache__" in file.parts or file.name in ("direct_url.json", "RECORD", "INSTALLER", "REQUESTED"):
                continue
            yield dist.locate_file(file), PurePosixPath(file.as_posix())


def python(target):
    base = Path(sys.base_prefix)
    for name in ("python.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        copy(base / name, target / name)
    shutil.copytree(base / "DLLs", target / "DLLs", ignore=shutil.ignore_patterns("_test*", "tcl*", "tk*", "_tkinter*", "*.ico"))
    shutil.copytree(base / "Lib", target / "Lib", ignore=lambda folder, names: SKIP_STD & set(names))
    packages = target / "Lib/site-packages"
    for source, name in library_files():
        if source.is_file():
            copy(source, packages / name)
    with ZipFile(ROOT / "TAI_NGUYEN/dung_goi/wheels" / WHEEL) as wheel:
        for name in wheel.namelist():
            if not name.startswith(("torch/include/", "torch/share/", "torch/bin/")) and not name.endswith((".lib", "/RECORD")):
                wheel.extract(name, packages)


def java(target):
    home = Path(re.search(r"java\.home = (.+)", subprocess.run(["java", "-XshowSettings:properties", "-version"],
                          capture_output=True, text=True).stderr).group(1).strip())
    subprocess.run([home / "bin/jlink.exe", "--add-modules", JAVA, "--strip-debug", "--no-header-files", "--no-man-pages",
                    "--compress", "zip-6", "--output", target], check=True)


def runtime_dll(target):
    """Thư viện C++ của Microsoft mà torch cần. Máy mới cài Windows có thể chưa có."""
    copy(Path("C:/Windows/System32/msvcp140.dll"), target / "msvcp140.dll")


def build(target):
    if target.exists():
        raise SystemExit("Đích đã có, hãy chọn thư mục khác.")
    target.mkdir(parents=True)
    for name in CODE:
        copy(ROOT / name, target / name)
    for folder in MODELS:
        shutil.copytree(ROOT / folder, target / folder)
    from backend.app import kho_bao
    kho_bao.write_frequencies(target / "runtime/kho-bao/tan_suat.json")
    index = target / "runtime/bao/chi_muc.sqlite"
    index.parent.mkdir(parents=True)
    db = sqlite3.connect((ROOT / "runtime/bao/chi_muc.sqlite").as_uri() + "?mode=ro", uri=True)
    db.execute("VACUUM INTO ?", (str(index),))
    db.close()
    shutil.copystat(ROOT / "runtime/bao/chi_muc.sqlite", index)  # ngày tệp cho biết chỉ mục cũ hay mới
    python(target / "runtime/python")
    java(target / "runtime/java")
    runtime_dll(target / "runtime/python")
    for name, text in (("Mo-Kiem-Tin.cmd", RUN), ("Nhap-Khoa-Tavily.cmd", KEY)):
        (target / name).write_bytes(text.replace("\n", "\r\n").encode("ascii"))
    guide = (ROOT / "M04/HUONG_DAN.txt").read_text("utf-8")
    (target / "HUONG_DAN.txt").write_bytes(b"\xef\xbb\xbf" + guide.replace("\n", "\r\n").encode())


def check(target):
    """Dừng khi thấy thứ không được giao ra ngoài."""
    files = [p for p in target.rglob("*") if p.is_file()]
    names = [p.relative_to(target).as_posix() for p in files]
    if banned := [n for n in names if n.endswith((".parquet", ".dpapi", ".env", ".log")) or n.startswith(("tests/", "TAI_NGUYEN/", "THANH_PHAM/", "runtime/access"))]:
        raise SystemExit(f"Tệp bị cấm: {banned[:5]}")
    own = [p for p, n in zip(files, names) if not n.startswith(("runtime/python/", "runtime/java/")) and p.stat().st_size < 5e6]
    for p in own:
        raw = p.read_bytes()
        if re.search(rb"tvly-(?!dev-x)[A-Za-z0-9-]{16,}|hf_[A-Za-z0-9]{20,}|[A-Za-z]:[\\/]+Users[\\/]+(?!Public)|D:[\\/]code", raw):
            raise SystemExit(f"Có khóa hoặc đường dẫn riêng: {p.relative_to(target)}")
    return dict(files=len(files), bytes=sum(p.stat().st_size for p in files), longest=max(map(len, names)))


def pack(target, file):
    if file.exists():
        raise SystemExit("Tệp zip đã có.")
    file.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(file, "w", ZIP_DEFLATED, compresslevel=6, allowZip64=True) as bundle:
        for p in sorted(target.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                # Trọng số gần như không nén thêm được, mức thấp nhanh hơn nhiều.
                bundle.write(p, Path(target.name) / p.relative_to(target), compresslevel=1 if p.suffix == ".safetensors" else 6)
    with file.open("rb") as stream:
        return dict(zip=file.name, bytes=file.stat().st_size, sha256=file_digest(stream, "sha256").hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--pack-only", action="store_true", help="Chỉ nén thư mục đã dựng và đã thử.")
    args = parser.parse_args()
    if not args.pack_only:
        build(args.target.resolve())
    print(json.dumps(check(args.target.resolve())))
    if args.zip:
        print(json.dumps(pack(args.target.resolve(), args.zip.resolve())))
