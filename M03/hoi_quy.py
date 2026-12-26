"""Hồi quy toàn luồng trong khoảng một phút, so từng câu với mốc đã chốt để thấy phần tốt bị ảnh hưởng.

  P=runtime/env/py/Scripts/python.exe -B -X utf8
  $P M03/hoi_quy.py              ca kiểm tự động, bộ ca QA ngoại tuyến và 705 câu phát triển
  $P M03/hoi_quy.py --chot       như trên rồi lấy kết quả này làm mốc mới, chỉ khi không có câu nào xấu đi

Nhãn của 705 câu nằm ngoài Git ở TAI_NGUYEN/nghien_cuu/kiem_thu/hoi-quy. Bộ này đã xem nên chỉ là hồi quy, không phải số độc lập. Không đụng tập kiểm tra cuối.
"""
from concurrent.futures import ThreadPoolExecutor
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import pickle
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "TAI_NGUYEN/nghien_cuu/kiem_thu/hoi-quy"
QA = ROOT / "TAI_NGUYEN/nghien_cuu/kiem_thu/qa-H32/chay_ca.py"
GIVEN = ("SUPPORTED", "REFUTED")
PARTS = 2       # số phần của 705 câu
TEST_PARTS = 4
MODEL_GB = 4.2  # bộ nhớ một tiến trình nạp mô hình cần, đo trên máy dự án
LEAST_GB = 1.5  # mức chừa tối thiểu khi chỉ chạy một tiến trình, không kèm ca kiểm
SPARE_GB = 2.5  # chừa cho ca kiểm tự động và phần còn lại của máy


def free_gb():
    """Bộ nhớ còn cấp được, tính cả tệp phân trang. Hết phần này thì Python báo MemoryError dù RAM còn trống."""
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [(n, ctypes.c_uint64) for n in "ram ram_free page page_free own own_free extra".split()]
    status = Status(size=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.page_free / 2**30


def weights():
    """Dấu của trọng số và mã đọc hai mô hình."""
    files = ("M04/mo_hinh.json", "M04/mo_hinh_doc.json", "backend/app/doc_doan.py", "backend/app/phobert_demo.py")
    return sha256(b"".join((ROOT / f).read_bytes() for f in files)).hexdigest()[:12]


def dev(part):
    """Chạy phần part của 705 câu, cả tìm trong kho và tách ý, ghi nhãn ra tệp."""
    sys.path.insert(0, str(ROOT))
    import backend.app.kiem_tin as flow
    from evaluation import toan_bo
    # Điểm mô hình cho cùng câu và đoạn không đổi, nên nhớ theo dấu trọng số. Đổi luật thì chỉ cần đọc cặp mới.
    stamp, memory = weights(), {}
    for file in OUT.glob(f"diem_{stamp}_*.pkl"):
        memory.update(pickle.loads(file.read_bytes()))
    fresh = {}

    def predict(model, text, passage):
        key = model.__name__, text, passage
        if key not in memory:
            try:
                fresh[key] = memory[key] = model.predict(text, passage)
            except ValueError:
                fresh[key] = memory[key] = None
        return memory[key]

    def find(text):
        found = flow.kho_bao.find(text)
        return [dict(found)] if found else []

    rows = []
    for pair in toan_bo.load()[1]["dev"][part::PARTS]:
        row, items = flow._row(pair.claim, ""), find(pair.claim)
        if items:
            flow._judge_news(row, items, predict)
        if len(ideas := flow.ideas(pair.claim)) > 1:
            flow._judge_ideas(row, [(i, find(i)) for i in ideas], predict)
        rows.append([pair.label, row["label"], pair.claim])
    if fresh:
        file = OUT / f"diem_{stamp}_{part}.pkl"
        file.write_bytes(pickle.dumps((pickle.loads(file.read_bytes()) if file.exists() else {}) | fresh))
    print("cặp đọc mới:", len(fresh))
    (OUT / f"phan_{part}.json").write_text(json.dumps(rows, ensure_ascii=False), "utf8")


def main(args):
    OUT.mkdir(parents=True, exist_ok=True)
    run = [sys.executable, "-B", "-X", "utf8"]
    files = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("test_*.py"))
    jobs = {f"kiem_{i}": [*run, "M03/kiem_tra.py", *files[i::TEST_PARTS]] for i in range(TEST_PARTS)}
    jobs |= {f"cau_{i}": [*run, "M03/hoi_quy.py", "--phan", str(i)] for i in range(PARTS)}
    if QA.exists():
        jobs["qa"] = [*run, str(QA)]
    slots = int((free_gb() - SPARE_GB) / MODEL_GB)
    # Bộ nhớ sát mức thì chạy ca kiểm xong mới nạp mô hình, mỗi lúc một tiến trình.
    turns = slots < 1 and free_gb() >= MODEL_GB + LEAST_GB
    if slots < 1 and not turns:
        raise SystemExit(f"Chỉ còn cấp được {free_gb():.1f} GB bộ nhớ, không đủ nạp mô hình. Chờ việc khác xong rồi chạy lại.")
    for i in range(PARTS):
        (OUT / f"phan_{i}.json").unlink(missing_ok=True)

    def start(name):
        with (OUT / f"{name}.log").open("w", encoding="utf8") as log:
            return name, subprocess.run(jobs[name], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode

    light = [n for n in jobs if n.startswith("kiem_")]
    heavy = [n for n in reversed(jobs) if n not in light]  # bộ ca QA lâu nhất nên chạy đầu
    with ThreadPoolExecutor(TEST_PARTS) as tests, ThreadPoolExecutor(max(1, slots)) as models:
        first = tests.map(start, light)
        codes = dict(first) if turns else {}
        codes |= dict([*models.map(start, heavy), *([] if turns else first)])
    said = {name: (OUT / f"{name}.log").read_text("utf8", errors="replace") for name in jobs}

    bad = 0
    tests = "\n".join(said[n] for n in jobs if n.startswith("kiem_"))
    passed = sum(map(int, re.findall(r"(\d+) passed", tests)))
    failed = re.findall(r"^(?:FAILED|ERROR) .*", tests, re.M)
    crashed = [n for n in jobs if codes[n] and not (n.startswith("kiem_") and failed)]
    print(f"Ca kiểm tự động: {passed} đạt, {len(failed)} trượt")
    print("\n".join("  " + x for x in [*failed, *(f"Tiến trình {n} hỏng, xem {OUT / (n + '.log')}" for n in crashed)]))
    bad += len(failed) + len(crashed)
    if "qa" in jobs:
        missed = re.findall(r"^TRƯỢT .*", said["qa"], re.M)
        print(f"Bộ ca QA ngoại tuyến: {len(missed)} trượt")
        print("\n".join("  " + x[:200] for x in missed))
        bad += len(missed)

    parts = [OUT / f"phan_{i}.json" for i in range(PARTS)]
    if not all(p.exists() for p in parts):
        raise SystemExit("Thiếu kết quả 705 câu.")
    rows = sum((json.loads(p.read_text("utf8")) for p in parts), [])
    given = [r for r in rows if r[1] in GIVEN]
    right = sum(r[0] == r[1] for r in given)
    print(f"{len(rows)} câu phát triển: kết luận {len(given)}, đúng {right}, sai {len(given) - right}")
    base, worse = OUT / "moc_705.json", 0
    if base.exists():
        old = {c: label for _, label, c in json.loads(base.read_text("utf8"))}
        grade = lambda truth, label: 0 if label not in GIVEN else 1 if label == truth else -1
        for truth, label, claim in rows:
            change = grade(truth, label) - grade(truth, old[claim])
            if change:
                print(f"  {'tốt hơn' if change > 0 else 'XẤU ĐI '} {old[claim]} → {label}, nhãn gốc {truth}: {claim[:150]}")
                worse += change < 0
        bad += worse
    if "--chot" in args:
        # Chấp nhận một câu xấu đi phải nêu lý do, ghi cạnh mốc để người sau đọc được.
        why = args[args.index("--ly-do") + 1] if "--ly-do" in args[:-1] else ""
        if worse and bad == worse and why:
            with (OUT / "chap_nhan.txt").open("a", encoding="utf8") as note:
                note.write(f"{worse} câu xấu đi: {why}\n")
            bad = 0
        if bad:
            raise SystemExit("Chưa chốt mốc vì còn mục trượt hoặc xấu đi.")
        base.write_text(json.dumps(rows, ensure_ascii=False), "utf8")
        print("Đã chốt mốc mới.")
    print("ĐẠT" if not bad else f"CẦN XEM {bad} mục")
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--phan"]:
        dev(int(sys.argv[2]))
    else:
        main(sys.argv[1:])
