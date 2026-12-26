"""Chạy S08 MOCK, REPLAY hoặc đối soát kho ngoại tuyến. Không mở cổng hay gửi dữ liệu."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if Path.cwd().resolve()!=ROOT:
    raise SystemExit("Chạy từ thư mục V2")
sys.path.insert(0,str(ROOT))

from backend.app.kho import Database, Fault
from backend.app.mo_phong import FULL, PARTIAL
from backend.app.worker import Worker

DB_PATH = ROOT / "runtime" / "m03" / "mock.sqlite"


def load_capture(root,key,stream):
    """Chỉ đọc theo mã băm tại hai thư mục cố định do người vận hành kiểm soát."""
    from backend.app.ban_chup import ArchiveSearch, read_json
    from backend.app.doi_soat_nguon import Receipt
    from backend.app.hop_dong import AnalysisRequest
    from backend.app.van_ban import read_text
    if not re.fullmatch("[0-9a-f]{64}",key):
        raise ValueError("INVALID_ID")

    def read(folder,limit):
        path=root/folder/(key+".json")
        if path.resolve(strict=True)!=path or not path.is_file():
            raise ValueError("CAPTURE_PATH")
        with path.open("rb") as source:
            data=source.read(limit+1)
        if len(data)>limit:
            raise ValueError("CAPTURE_SIZE")
        return data

    receipt=read_json(Receipt,read("phep",65536))
    if receipt.archive_sha256!=key:
        raise ValueError("RECEIPT_MISMATCH")
    raw=read("ban_chup",8_000_000)
    content=stream.read(30001)
    doc=read_text(AnalysisRequest(request_id="offline",input_type="text",content=content,
                                  execution_mode=receipt.mode))
    return ArchiveSearch(raw,receipt,doc),doc


def source_report(key, root=None):
    from backend.app.doi_soat_nguon import inspect_archive
    from backend.app.hop_dong import digest
    from backend.app.mo_phong import offline_example
    archive,doc=offline_example() if key is None else load_capture(root or DB_PATH.parent,key,sys.stdin)
    runs=inspect_archive(archive,doc)

    def summary(row):
        return dict(claim_id=row.pool.claim_id,queries=[q.status for q in row.pool.queries],
            summary=row.pool.summary.model_dump(),document_id=row.pool.document_id,
            excluded=row.pool.excluded,warnings=row.warnings,
            copy_signals=[pair.model_dump() for pair in row.pool.copy_signals],
            evidence=[dict(id=a.evidence.evidence_id,source=a.evidence.source_id,
                span=a.evidence.passage_span.model_dump(),group=a.evidence.evidence_group_id,
                hc=a.hard_checks,eq=a.quality,tier=a.tier,eligibility=a.eligibility,
                reason=a.reason) for a in row.assessments],
            links=[link.model_dump() for link in row.links])

    return dict(execution_mode=archive.mode,capture_id=archive.data.capture_id,
        captured_at=archive.data.captured_at.isoformat(),archive_sha256=archive.grant.archive_sha256,
        receipt_sha256=digest(archive.grant.model_dump_json()),
        configuration_id="m03-h5-v1",claims=len(archive.claim_set.claims),selected=len(archive.selected),
        search_events=len(archive.data.searches),network_calls=0,s05_status="NOT_RUN",
        document_score=None,results={k:[summary(r) for r in v] for k,v in runs.items()})


def archive_report(key, ranker="TFIDF", *, root=None):
    """Chạy xuyên các biên S01–06 trên kho riêng; S05 báo thiếu mô hình đủ quyền."""
    from backend.app.dieu_phoi import run_archive
    from backend.app.hop_dong import digest
    from backend.app.mo_phong import offline_example
    archive, doc = offline_example() if key is None else load_capture(root or DB_PATH.parent,key,sys.stdin)
    result, traces = run_archive("ANL"+uuid4().hex, archive, doc, ranker)
    return dict(execution_mode=archive.mode, archive_sha256=archive.grant.archive_sha256,
        receipt_sha256=digest(archive.grant.model_dump_json()), network_calls=0,
        report=result.model_dump(mode="json"), traces=[dict(claim_id=t.candidates.claim_id,
            error_code=t.error_code, summary=t.candidates.summary.model_dump(),
            queries=[dict(id=q.query_id,status=q.status,attempt=q.attempt) for q in t.candidates.queries],
            excluded=t.candidates.excluded,
            evidence=[dict(id=x.evidence.evidence_id,source_id=x.evidence.source_id,
                           span=x.evidence.passage_span.model_dump(),tier=x.tier,reason=x.reason,
                           verification=v.model_dump(mode="json"))
                       for x,v in zip(t.assessments,t.verifications,strict=True)]) for t in traces])


def api_call(client, method, url, **kwargs):
    response = client.request(method, "/api/v1"+url, **kwargs)
    if not response.is_success:
        raise SystemExit(response.json()["error_code"])
    return response.json()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("demo","partial","text","status","confirm","cancel","report","worker","nguon","kho","phat-lai"))
    parser.add_argument("analysis_id", nargs="?")
    parser.add_argument("--token")
    parser.add_argument("--phien-thu", help="Mã phiên ngoại tuyến tách biệt, ví dụ H15")
    parser.add_argument("--ban-chup", help="SHA256 do máy chủ cấp, dùng cho mọi thao tác REPLAY")
    args = parser.parse_args(argv)
    db_path = DB_PATH
    replay = request = None
    worker_args = []
    if args.phien_thu is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", args.phien_thu):
            parser.error("Mã phiên không hợp lệ")
        candidate = DB_PATH.parent / ("kiem-"+args.phien_thu) / "mock.sqlite"
        if candidate.resolve() != candidate:
            parser.error("Đường dẫn phiên không hợp lệ")
        db_path = candidate
        worker_args = ["--phien-thu", args.phien_thu]
    if args.action == "phat-lai" and (not args.ban_chup or args.analysis_id):
        parser.error("Dùng phat-lai --ban-chup với đúng mã được cấp")
    if args.ban_chup is not None:
        from backend.app.phat_lai import Replay
        if (args.action not in ("phat-lai","confirm","cancel","status","report","worker")
                or not re.fullmatch(r"[a-f0-9]{64}", args.ban_chup)):
            parser.error("Lệnh hoặc mã bản chụp không hợp lệ")
        replay = Replay(db_path.parent, args.ban_chup)
        db_path = replay.root / "phat_lai" / (replay.key+".sqlite")
        if db_path.resolve() != db_path:
            parser.error("Đường dẫn phát lại không hợp lệ")
        if args.action == "phat-lai":
            request = replay.open().request(uuid4().hex)
        elif not db_path.is_file():
            raise Fault("REPLAY_UNAVAILABLE",403)
        worker_args.extend(["--ban-chup", replay.key])
    if args.action in ("nguon","kho"):
        try:
            if args.action=="nguon":
                return source_report(args.analysis_id, db_path.parent)
            return archive_report(args.analysis_id, root=db_path.parent)
        except (OSError,ValueError,RecursionError,OverflowError,RuntimeError):
            # Không in giá trị bị lỗi do có thể chứa nội dung bài hoặc thông tin quyền.
            raise SystemExit("SOURCE_CHECK_FAILED") from None
    if args.action in ("confirm","cancel","status","report"):
        if not re.fullmatch("ANL[0-9a-f]{32}",args.analysis_id or ""):
            parser.error("Cần analysis_id hợp lệ")
    if args.action=="confirm" and not args.token:
        parser.error("Cần --token từ đúng nội dung đã đọc để xác nhận phạm vi một phần")
    store = Database(db_path)
    if args.action=="worker":
        with Worker(store,replay=replay).session() as w:
            return {"processed":w.tick()}
    from backend.app.api import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(store,replay=replay)) as client:
        base = "/analyses"
        if args.action in ("demo","partial","text","phat-lai"):
            if request is not None:
                req = request.model_dump(mode="json")
            else:
                text = args.action=="text"
                req = dict(input_type="text" if text else "url",request_id=uuid4().hex,
                           content=sys.stdin.read(30001) if text else (PARTIAL if args.action=="partial" else FULL))
            created = api_call(client,"POST",base,json=req)
            path = base+"/"+created["analysis_id"]
        else:
            path = base+"/"+args.analysis_id
            if args.action=="status":
                return api_call(client,"GET",path)
            if args.action=="cancel":
                return api_call(client,"POST",path+"/cancel")
            if args.action=="report":
                return api_call(client,"GET",path+"/report")
            api_call(client,"POST",path+"/confirm",
                     json=dict(token=args.token,accept_limited_scope=True))
        # Chỉ chạy một lượt. Không lặp tự động sau crash hoặc timeout.
        print(("REPLAY" if replay else "MOCK")+" · "+path.split("/")[-1], file=sys.stderr, flush=True)
        proc = subprocess.run([sys.executable,"-I","-B","-X","utf8",__file__,"worker",*worker_args],
                              stdout=subprocess.DEVNULL, cwd=ROOT, check=False)
        state = api_call(client,"GET",path)
        if proc.returncode:
            state["worker_failed"] = True
        if state["report_available"]:
            bundle = api_call(client,"GET",path+"/report")
            report = bundle["report"]
            state["notice"] = bundle["disclaimer"]
            for key in ("coverage","assessed_content_score","document_score","verdict","unavailable_reasons"):
                state[key] = report[key]
        return state


if __name__=="__main__":
    try:
        print(json.dumps(main(),ensure_ascii=False,indent=2))
    except Fault as exc:
        raise SystemExit(exc.code)
