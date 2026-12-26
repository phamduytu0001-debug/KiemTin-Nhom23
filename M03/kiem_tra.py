"""Kiểm M03 từ Git root. --phuc-hoi kiểm tệp đã lưu, sau đó chạy pytest trên dữ liệu giả."""
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
if Path.cwd().resolve() != ROOT:
    raise SystemExit("Mở tại V2")
sys.path.insert(0, str(ROOT))


def inventory(path):
    """Không mở worker, không chạy lại tác vụ, không in nội dung người dùng."""
    if not path.exists():
        print("Chưa có DB MOCK cục bộ. Có thể chạy demo sau khi kiểm tra.")
        return
    from backend.app.hop_dong import digest
    from backend.app.kho import totals
    from backend.app.tac_vu import RESULTS, checked_report
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise SystemExit("Cần kiểm tra tính toàn vẹn SQLite")
        print("MOCK",dict(db.execute("SELECT status,count(*) FROM jobs GROUP BY status")),
              "ledger C/R",totals(db))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='free_search'").fetchone():
            print("Tavily Basic", dict(db.execute("SELECT state,count(*) FROM free_search GROUP BY state")))
        for row in db.execute("SELECT * FROM jobs"):
            aid=row["analysis_id"]
            if row["status"] in RESULTS:
                checked_report(db,row)
            elif row["status"] in ("RUNNING","CANCEL_REQUESTED","QUEUED","WAITING_USER"):
                print("Kiểm tra tiến trình và trạng thái trước khi tiếp tục",aid,row["status"])
        for row in db.execute("SELECT * FROM artifacts"):
            if digest(row["data"])!=row["sha256"]:
                raise SystemExit("Sai dấu công đoạn "+row["analysis_id"])
        if db.execute("""SELECT 1 FROM events e LEFT JOIN artifacts a ON e.analysis_id=a.analysis_id
            AND e.stage=a.stage WHERE e.event='STAGE_SAVED' AND (a.sha256 IS NULL OR e.ref!=a.sha256)""").fetchone():
            raise SystemExit("Thiếu kết quả hoặc sai liên kết công đoạn")
    finally:
        db.close()


def recover():
    changed=subprocess.check_output(["git","status","--porcelain","--","M03","backend","evaluation","tests"])
    if changed:
        raise SystemExit("Kiểm tra git status và diff của M03 trước khi đối chiếu checkpoint")
    base=[sys.executable,"-I","-B","-X","utf8"]
    subprocess.run(base+["M02/recover.py"],check=True)
    subprocess.run(base+[".agents/skills/tu-project-layout/scripts/check_map.py",
                         "--root",".","--all-tracked"],check=True)
    inventory(ROOT/"runtime/m03/mock.sqlite")


if __name__ == "__main__":
    if sys.argv[1:]==["--d55"]:
        import json
        from evaluation.truy_hoi import synthetic
        print(json.dumps(synthetic(),indent=2))
        raise SystemExit(0)
    if sys.argv[1:]==["--phuc-hoi"]:
        recover()
        sys.argv.pop()
    import pytest
    # Không để pytest tự dò toàn V2 và thu cả các bản sao V1 khi chỉ truyền cờ.
    args = sys.argv[1:]
    if not any(Path(arg.split("::",1)[0]).exists() for arg in args if arg and not arg.startswith("-")):
        args = ["tests", *args]
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "--disable-warnings", *args]))
