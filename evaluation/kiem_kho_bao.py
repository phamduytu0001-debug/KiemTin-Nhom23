"""H-25. Đo tìm bằng chứng và xác minh đầu cuối trên dev, chỉ in số tổng hợp.

Mỗi câu dev được viết từ một bài có trong kho nên phép đo dễ hơn tin mới ngoài kho.
Cặp quá dài được đếm riêng ở failures, không gán nhãn thay.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend.app import kho_bao, nli_demo, phobert_demo
from backend.app.hop_dong import LABELS
from backend.app.truy_hoi import words
from evaluation import toan_bo
from evaluation.chi_so import fingerprint, pair_metrics

BUDGETS = (0, 120, 200)  # 0 là chỉ dùng đoạn đứng đầu.


def overlap(reference, text):
    a, b = Counter(words(reference)), Counter(words(text))
    return sum((a & b).values()) / a.total()


def retrieval(pairs, hits):
    ranks = [next((i for i, h in enumerate(row) if h["url"] == p.source_id), None)
             for p, row in zip(pairs, hits, strict=True)]
    n = len(pairs)
    return dict(n=n, **{f"article_hit_{k}": sum(r is not None and r < k for r in ranks) / n for k in (1, 3, 5)},
                mrr_5=sum(1 / (r + 1) for r in ranks if r is not None) / n)


def verify(pairs, texts, predict):
    """Số đúng tính trên toàn bộ câu. Lỗi là câu chưa đánh giá, tính là không đúng."""
    rows = []
    for p, text in zip(pairs, texts, strict=True):
        try:
            rows.append((p.pair_id, list(predict(p.claim, text))))
        except ValueError as exc:
            rows.append((p.pair_id, str(exc)))
    truth = [(p.pair_id, p.label) for p in pairs]
    m = pair_metrics(truth, rows, label_order=LABELS, expected_hash=fingerprint(dict(truth)))
    matrix = m["confusion_on_valid"]
    f1 = [c["f1"] for c in m["per_class_on_valid"].values()]
    return dict(n=m["n"], predicted=m["predicted"], failures=dict(Counter(m["failures"].values())),
                correct=sum(matrix[i][i] for i in range(3)),
                accuracy_all=sum(matrix[i][i] for i in range(3)) / m["n"],
                f1_macro_on_valid=sum(f1) / 3, confusion_on_valid=matrix)


def gate(pairs, predict):
    """Đúng cấu hình đang chạy. Câu không qua ngưỡng liên quan là chưa kiểm chứng."""
    found = [(p, kho_bao.find(p.claim)) for p in pairs]
    kept = [(p, e) for p, e in found if e]
    # Bỏ chính bài gốc để mô phỏng tin không có trong kho.
    absent = [kho_bao.find(p.claim, [p.source_id]) for p in pairs]
    result = verify([p for p, _ in kept], [e["passage"] for _, e in kept], predict)
    return dict(threshold=kho_bao.RELEVANCE, answered=len(kept), total=len(pairs),
                right_article=sum(e["url"] == p.source_id for p, e in kept),
                rejected_without_source=sum(e is None for e in absent), verdict=result)


def run(engine):
    predict, model = engine.predict, engine.info()["name"]
    _, data = toan_bo.load()
    dev = data["dev"]
    store = kho_bao.store()
    hits = [store.search(p.claim) for p in dev]
    result = dict(scope="DEV_ONLY", labels="Theo nhãn ViFactCheck", model=model, product=gate(dev, predict), store=kho_bao.info(), retrieval=retrieval(dev, hits),
                  given=verify(dev, [p.evidence for p in dev], predict), retrieved={})
    for budget in (BUDGETS if engine is nli_demo else BUDGETS[:1]):
        texts = [kho_bao.evidence(row, budget)["passage"] for row in hits]
        result["retrieved"][str(budget)] = dict(
            evidence_overlap=sum(overlap(p.evidence, t) for p, t in zip(dev, texts, strict=True)) / len(dev),
            **verify(dev, texts, predict))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mdeberta", action="store_true", help="Đo mô hình tham chiếu thay cho M09")
    parser.add_argument("--ghi", action="store_true", help="Ghi tệp kết quả, không thay bản khác nội dung")
    parser.add_argument("--cai", action="store_true", help="Mở gói M09 đã chọn vào runtime/mo-hinh rồi dừng")
    args = parser.parse_args()
    if args.cai:
        raise SystemExit("Đã mở gói " + phobert_demo.install())
    result = run(nli_demo if args.mdeberta else phobert_demo)
    if args.ghi:
        toan_bo.publish(Path(__file__).with_name(f"ket_qua_kho_bao{'_mdeberta' if args.mdeberta else ''}.json"), toan_bo.encode(result))
    print(json.dumps(result, ensure_ascii=False, indent=1))
