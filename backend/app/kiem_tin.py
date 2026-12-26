"""H17, H25, H29. Đối chiếu từng mệnh đề với số liệu WDI, kho báo trên máy và báo trực tuyến khi được bật."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock
from time import perf_counter
import re
import httpx

from . import bao_truc_tuyen, chi_muc_bao, doc_doan as second_reader, kho_bao, phobert_demo as nli_demo, so_lieu_mo as wdi, tim_tavily
from .hop_dong import AnalysisRequest, LABELS, Snapshot
from .url_demo import PreviewRequired, document_from_url
from .ket_luan_tin import MISSING_NAMES, NOT_SAME, by_date, by_figure, by_number, closer, disputed, doubted, examine, judge, off_topic, weigh
from .khop_tin import anchors, bounds, digits, headline, missing_names, misspelt, numbers, same_figure, same_words, strayed, timeless, uncalled, unmatched
from .tach_y import ideas, tangled
from .tham_dinh import OFFICIAL_FIGURE, appraise, connect, national, part_of
from .tong_hop import basis
from .van_ban import AMBIGUOUS, extract, read_text

VERDICTS = {
    "SUPPORTED": "AI nhận định đoạn báo của {host} ủng hộ mệnh đề này. Hãy đọc đoạn nguồn để kiểm lại.",
    "REFUTED": "AI nhận định đoạn báo của {host} trái với mệnh đề này. Hãy đọc đoạn nguồn để kiểm lại.",
    "NEI": "Đoạn báo của {host} cùng chủ đề nhưng chưa đủ dấu hiệu nói về cùng sự việc để kết luận.",
    "OTHER_NUMBER": "Đoạn báo của {host} không có con số {numbers} trong mệnh đề. Có thể khác thời điểm hoặc khác "
                    "sự việc nên hệ thống chưa kết luận. Hãy đọc con số trong đoạn nguồn.",
    "CONFLICT": "Các báo tìm được đưa thông tin trái nhau nên hệ thống không kết luận. Hãy đọc từng nguồn bên dưới.",
}
ONLINE_CLAIMS = 8
REREAD = 4  # số đoạn tối đa được đọc lại cho mỗi mệnh đề
SWAP = str.maketrans(",.", ".,")
CAPTION = re.compile(r"(?:Ảnh|Nguồn|Video|Clip)\s*:|^(?:Theo )?[\w .]{1,30}$")
EXAMPLES = [
    # Câu do nhóm tự viết từ bài trong kho, không chép mệnh đề của ViFactCheck.
    dict(title="Tin tức đúng và sai", text="Giải chạy bộ Bước chân xanh lần thứ 2 tại TPHCM thu hút hơn 1.000 người tham gia. "
         "Năm trung tâm đăng kiểm ở Hà Nội hoạt động trở lại từ sáng 13/3, nâng tổng số đơn vị hoạt động lên 30."),
    dict(title="Dân số Việt Nam", text="Năm 2024, dân số Việt Nam là 101 triệu người."),
    dict(title="Tốc độ tăng GDP", text="GDP của Việt Nam năm 2024 tăng 12%."),
    dict(title="Kiểm nhiều câu", text="Lạm phát Việt Nam năm 2023 là 3,25%. Dân số Việt Nam năm 2023 là 85 triệu người. Dân số Việt Nam năm 2030 là 110 triệu người."),
]

# Bản không kèm kho báo cần ví dụ mà báo trực tuyến trả lời được.
WEB_EXAMPLE = dict(title="Tin tức đúng và sai", text="Đội tuyển Việt Nam vô địch AFF Cup 2024. Đội tuyển Thái Lan vô địch AFF Cup 2024.")


def info():
    data, stamp = wdi.local_data()
    news = kho_bao.info()
    return dict(model=nli_demo.info(),examples=EXAMPLES if news["ready"] else [WEB_EXAMPLE, *EXAMPLES[1:]],sources=sum(map(len,data.values()))+sum(map(len,wdi.official().values())),
                indicators=len(data),updated=stamp,live=True,news=news,web=chi_muc_bao.info() | {"tavily": tim_tavily.info()})


_warming = Lock()


def warm():
    """Nạp trước kho và hai mô hình để lượt đầu không phải chờ. Không gọi mạng, lỗi để lượt kiểm báo."""
    with _warming:
        try:
            kho_bao.store()
            text = "Đội tuyển Việt Nam thắng trận mở màn vào tối thứ bảy tại Hà Nội."
            for model in (nli_demo, second_reader):
                model.predict(text, text)
        except (OSError,ValueError,KeyError,IndexError,ImportError,RuntimeError,MemoryError):
            pass


def _document(content, online, accept_excerpt):
    if type(content) is not str or not 0<len(content.strip())<=30000 or any(0xd800<=ord(c)<=0xdfff for c in content):
        raise ValueError("Hãy nhập một đoạn văn hoặc một đường dẫn hợp lệ.")
    content = content.strip()
    if not re.match(r"(?i)^https?://",content):
        if accept_excerpt is not False:
            raise ValueError("Xác nhận phần trích chỉ dùng với URL.")
        if "://" in content:
            raise ValueError("Chỉ nhập một URL HTTPS hoặc văn bản không kèm URL.")
        try:
            return read_text(AnalysisRequest(input_type="text",content=content,request_id="demo"))
        except (ValueError,TypeError):
            raise ValueError("Chưa đọc được nội dung. Hãy thử một câu đầy đủ.") from None
    return document_from_url(content, online, accept_excerpt)


def _online(code):
    try:
        return wdi.current(code)
    except (ValueError,TypeError,KeyError,IndexError,OSError,httpx.HTTPError,ArithmeticError,RecursionError):
        return None


def _row(text, reason):
    return dict(text=text,label="UNASSESSED",model_label=None,reason=reason,confidence=None,
                probabilities=None,evidence=[],basis=basis("UNASSESSED"))


def _open(item, *drop):
    """Bỏ trường nội bộ trước khi đưa ra báo cáo."""
    return {k: v for k, v in item.items() if not k.startswith("_") and k not in drop}


def _score(claims, rows, config):
    """S06 §§16–31 cho phần đã kiểm. Chỉ mệnh đề đủ căn cứ mới có điểm, xác suất AI cao không bù được căn cứ hạn chế.

    Số liệu chính thức khớp hoặc lệch là 100 hoặc 0. Hai nguồn báo độc lập thì tín hiệu nhân trọng số tầng B.
    Không phải xác suất tin đúng hay điểm toàn bài.
    """
    weights = dict(zip(("HIGH","MEDIUM","LOW"),config.weights,strict=True))
    total = covered = value = 0.
    count = 0
    for claim, row in zip(claims, rows, strict=True):
        if claim.checkability_status == "NON_CHECKABLE" or "DENIED_IN_TEXT" in claim.warnings:
            continue
        if claim.importance_level is None:
            return None
        weight = weights[claim.importance_level]
        total += weight
        if row["label"] not in ("SUPPORTED","REFUTED") or row["basis"]["sufficiency"] != "SUFFICIENT":
            continue
        strength = 1. if "strength" not in row else row["strength"]
        if strength < config.confidence:
            continue
        covered += weight
        count += 1
        strength *= 1. if row["evidence"][0]["quality"]["tier"] == "A" else config.tier_b
        value += weight * (50 + 50*strength if row["label"] == "SUPPORTED" else 50 - 50*strength)
    return dict(value=round(value/covered,1), coverage=round(covered/total,4), claims=count) if covered else None


def _present(report, doc, claims, selected_rows):
    """M04 giữ cả các câu chưa xử lý. Đếm phép đối chiếu số, không suy ra điểm S06."""
    explanations = {
        "CHECKABLE": "Ngoài giới hạn số mệnh đề của một lượt.",
        "CONTEXT_REQUIRED": "Câu cần thêm ngữ cảnh để đối chiếu.",
        "NON_CHECKABLE": "Câu hỏi hoặc ý kiến chưa thể đối chiếu bằng số liệu.",
        "UNSUPPORTED": "Dạng câu chưa được hỗ trợ.",
    }
    selected = iter(selected_rows)
    rows = []
    for i, claim in enumerate(claims, 1):
        row = next(selected) if claim.selected else _row(
            claim.normalized_claim, explanations[claim.checkability_status])
        row.update(claim_id=claim.claim_id, selected=claim.selected,
                   original=claim.original_text, critical=claim.is_critical_claim,
                   critical_reason=claim.criticality_reason)
        if "DENIED_IN_TEXT" in claim.warnings:
            row["denied"] = True
            row["reason"] += " Văn bản đã nhập đính chính rằng câu này sai."
            report["warnings"].append(f"Văn bản nói mệnh đề {i} là sai. Nhãn chỉ chấm nội dung mệnh đề đó và không tính vào điểm.")
        if row["evidence"]:
            evidence_id = claim.claim_id + "-E01"
            row["evidence"][0]["evidence_id"] = evidence_id
            if row["model_label"]:
                # Một đoạn WDI duy nhất, không cắt. Mã chỉ dùng trong báo cáo này.
                row["model_input_ref"] = evidence_id + "-" + report["model"]["revision"]
        if claim.is_critical_claim and not row.get("denied") and row["label"] != "SUPPORTED":
            reason = ("bị bằng chứng bác bỏ" if row["label"] == "REFUTED"
                      else "chưa có kết quả đối chiếu")
            report["warnings"].append(f"Mệnh đề {i} có thể là trọng tâm và {reason}.")
        if not claim.selected:
            row["basis"] = row["basis"] | dict(conclusion="NOT_VERIFIED", reason="Mệnh đề chưa được đưa vào lượt kiểm này.")
        elif row["evidence"] and row["label"] == "UNASSESSED":
            row["basis"] = row["basis"] | dict(conclusion="PROCESSING_FAILED", reason="Tìm được nguồn nhưng AI chưa đọc được.")
        rows.append(row)
    counts = dict(detected=len(rows), selected=sum(r["selected"] for r in rows),
                  compared=sum(bool(r["evidence"]) for r in rows),
                  predicted=sum(bool(r["model_label"]) for r in rows))
    report.update(claims=rows, counts=counts, checked_at=datetime.now(UTC).isoformat(),
                  completeness=doc.scope.extraction_completeness, document_score=None,
                  content_score=_score(claims, rows, Snapshot()))
    return report


def _widen(claims):
    """Tra trực tuyến nhận tới tám câu, gồm câu kể không có dấu hiệu số liệu nhưng đủ chủ thể."""
    room = ONLINE_CLAIMS - sum(c.selected for c in claims)
    spare = [c for c in claims if not c.selected and not CAPTION.search(c.normalized_claim) and "SECTION_LABEL" not in c.warnings and (
        c.checkability_status == "CHECKABLE" or c.checkability_status == "CONTEXT_REQUIRED"
        and "UNRESOLVED_REFERENCE" not in c.warnings and not AMBIGUOUS.search(c.normalized_claim) and len(c.normalized_claim.split()) >= 6)]
    # Theo thứ tự trong bài: phần đầu thường là ý chính mà báo khác cũng đưa.
    added = {c.claim_id for c in spare[:max(0, room)]}
    return tuple(c.model_copy(update={"selected": True}) if c.claim_id in added else c for c in claims)


def _with_statistics(claims):
    """Câu khớp dạng số liệu luôn được đối chiếu, kể cả ngoài giới hạn số mệnh đề, vì chỉ tra bảng (H-32)."""
    return tuple(c if c.selected or c.checkability_status != "CHECKABLE" or not wdi.parse(c.normalized_claim)[0]
                 else c.model_copy(update={"selected": True}) for c in claims)


def _raw(first, second):
    """Dự đoán thô của từng mô hình, giữ nguyên trước mọi luật."""
    return [dict(name=name, label=LABELS[scores.index(max(scores))], probabilities=[round(p, 4) for p in scores])
            for name, scores in ((nli_demo.info()["name"], first), (second_reader.META["name"], second)) if scores]


def _settle(item, text, read, first, second, code, why):
    """S04 sau phần đọc: chấm bằng chứng, rồi giữ nhãn quan hệ riêng với việc đoạn có được dùng hay không."""
    item["quality"] = appraise(text, dict(item, passage=item["reread"]["text"], _reread=True) if item.get("reread") else item, item["verdict"], code, why,
                               item["number"]["text"] if item.get("number") else read)
    item["relation"], item["_ruled"], item["_why"], item["_code"] = item["verdict"], bool(code) and why != NOT_SAME, why, code
    if item["quality"]["use"] not in ("MAIN", "LIMITED"):
        item["verdict"] = "NEI"
    # Độ tự tin đã hiệu chỉnh của người đọc quyết định, cho đúng cặp câu và đoạn này.
    item["reader"] = (second_reader.META["name"] if second else nli_demo.info()["name"]) if first else None
    item["calibrated"] = second_reader.calibrated(second or first, None if second else second_reader.META["temperature_m09"]) if first else None
    # Khi phép toán quyết định, độ mạnh là mức AI chắc rằng đoạn nói về đúng sự việc.
    item["strength"] = 1. if (item.get("number") or {}).get("exact") else item["calibrated"][0 if item.get("number") else LABELS.index(item["verdict"])] if first else 0.


def _torn(items):
    """Tựa và thân của cùng một bài được đọc ra hai chiều ngược nhau thì bài đó chưa dùng được, và cũng không tính là nguồn trái chiều (H-37)."""
    for item in [i for i in items if headline(i) and i["verdict"] != "NEI"]:
        body = [i for i in items if i["url"] == item["url"] and not headline(i) and i["verdict"] not in ("NEI", item["verdict"])]
        for one in [item, *body] if body else ():
            one["verdict"], one["_why"], one["_code"] = "NEI", "Tựa bài và thân bài được AI đọc ra hai chiều ngược nhau, cần tự đọc cả bài.", "TORN"
            one["quality"]["limits"].insert(0, one["_why"])


def _typed(items, text, predict):
    """Câu có thể gõ nhầm một chữ thì đọc lại bằng câu đã sửa. Đoạn không còn trái với câu đã sửa thì chỉ trái vì chữ gõ nhầm, không dùng để bác bỏ (H-38).

    "Tây Ban Nha vô định World Cup" từng bị bác bỏ vì các luật về chức vô địch không nhận ra câu. Câu đã sửa chỉ để gợi ý, không thay câu của người dùng.
    """
    against = [i for i in items if i["verdict"] == "REFUTED"]
    better = against and misspelt(text, [(i["host"], i["passage"] + " . " + (i.get("title") or "")) for i in items])
    for item in against if better else ():
        read = same_words(timeless(better, item["passage"], item.get("date")), item["passage"])
        first = predict(nli_demo, read, item["passage"])
        second = predict(second_reader, read, item["passage"]) if first else None
        if first and examine(read, item, first, second, [i["passage"] for i in items if i is not item])[0] != "REFUTED":
            item["verdict"], item["number"] = "NEI", None
            _settle(item, text, item["_read"], item["probabilities"], item["_second"], "AI", "Câu có thể gõ nhầm một chữ. Đọc theo chữ đã sửa thì đoạn này không trái với câu.")


def _again(items, text, predict):
    """Đọc lại vài đoạn sát mệnh đề mà AI chưa đọc ra, kèm tựa bài. Vẫn đủ hai mô hình, cùng ngưỡng và cùng luật (H-37).

    Chỉ chạy khi các nguồn đều đạt điều kiện mà chưa có kết luận. Trên 296 câu cũ cách này thêm kết luận đúng, còn hạ ngưỡng thì thêm cả kết luận sai.
    """
    ready = [i for i in items if i["relation"] == "NEI" and i["_code"] in ("", "AI") and "FAIL" not in i["quality"]["checks"].values() and i["probabilities"]]
    for item in ready[:REREAD]:
        read = item["_read"]
        wider = closer(read, item, kho_bao.store().relevance)
        if not wider:
            continue
        view = dict(item, passage=wider, similarity=round(kho_bao.store().relevance(read, wider), 5))
        first = predict(nli_demo, read, wider)
        second = predict(second_reader, read, wider) if first else None
        verdict, _, _ = examine(read, view, first, second, [i["passage"] for i in items if i is not item])
        # Đọc lại để rõ hơn, không để đảo chiều: mô hình nào từng nghiêng về phía ngược lại thì giữ là chưa kết luận.
        if verdict == "NEI" or {"SUPPORTED": "REFUTED", "REFUTED": "SUPPORTED"}[verdict] in {m["label"] for m in item["models"]}:
            continue
        item.update(verdict=verdict, probabilities=first, reread=dict(text=wider, models=_raw(first, second)))
        _settle(item, text, read, first, second, "", "Đọc riêng đoạn thì AI chưa chắc. Đọc lại kèm tựa bài, hai mô hình và các luật cho ra nhận định này.")


def _judge_news(row, items, predict, anchor=()):
    """Chấm mọi nguồn, giữ nguồn tiêu biểu ở evidence và tất cả ở sources. anchor là tên riêng của các câu trước."""
    text = row["text"]
    for item in items:
        # Bài đăng đúng tháng, năm trong câu mà đoạn không nhắc lại thì AI đọc câu đã bỏ mốc đó.
        read = same_words(timeless(text, item["passage"], item.get("date")), item["passage"])
        if digits(read) != read and digits(item["passage"]) == item["passage"]:
            read = digits(read)  # "hai mươi hai" và "22"
        if read != text:
            # Mốc thời gian đã khớp bằng ngày đăng thì không trừ điểm liên quan vì đoạn không nhắc lại.
            item["similarity"] = max(item["similarity"], round(kho_bao.store().relevance(read, item["passage"]), 5))
        first = item["probabilities"] = predict(nli_demo, read, item["passage"])
        second = predict(second_reader, read, item["passage"]) if first else None
        item["models"], item["_read"], item["_second"] = _raw(first, second), read, second
    for item in items:
        read, first, second = item["_read"], item["probabilities"], item["_second"]
        # Nguồn làm chứng cho con số của mệnh đề phải là nguồn AI không đọc ra điều ngược lại và nói đúng mốc, đúng giải: "2 huy chương bạc" của kỳ thi khác thì không (H-37).
        others = [i["passage"] for i in items if i is not item and not (i["_second"] and i["_second"][1] > max(i["_second"][0], i["_second"][2])) and not off_topic(read, i)]
        item["verdict"], code, why = examine(read, item, first, second, others)

        def ask(sentence):
            a = predict(nli_demo, sentence, item["passage"])
            b = predict(second_reader, sentence, item["passage"]) if a else None
            return a, b, judge(sentence, item, a, b, others)

        def ask_moved(sentence):
            # Ngày hay con số nói sai không thể có trong đoạn đúng, nên độ sát phải đo bằng câu đã thay.
            a = predict(nli_demo, sentence, item["passage"])
            b = predict(second_reader, sentence, item["passage"]) if a else None
            near = round(kho_bao.store().relevance(sentence, item["passage"]), 5)
            return a, b, judge(sentence, item | dict(similarity=max(item["similarity"], near)), a, b, others)

        if first and second:
            before = item["verdict"]
            item["verdict"], item["number"] = by_number(read, item, before, ask)
            if item["verdict"] != before or item["number"]:
                code, why = ("HC06", "Con số trong đoạn chưa cho phép so với điều kiện trong mệnh đề.") if item["verdict"] == "NEI" else (
                    "", "AI nhận ra cùng sự việc, phép so số cho ra nhận định.")
            if item["verdict"] == "NEI" and (moved := by_date(text, item, ask_moved)):
                item["verdict"], item["number"] = "REFUTED", moved | dict(date=True)
                code, why = "", f"AI nhận ra cùng sự việc, đoạn ghi mốc {moved['said']}."
            elif item["verdict"] == "NEI" and (moved := by_figure(text, item, ask_moved)):
                item["verdict"], item["number"] = "REFUTED", moved
                code, why = "", f"AI nhận ra cùng sự việc, đoạn ghi {moved['said']}."
            if national(text) and (exact := same_figure(text, item["passage"], item.get("title") or "", item.get("date") or "")):
                # Con số thống kê khớp đủ mọi thuộc tính thì phép so quyết định, như khi đối chiếu World Bank. Dự đoán thô vẫn giữ ở models (H-38).
                item["verdict"] = "SUPPORTED" if exact[0] else "REFUTED"
                item["number"] = dict(text=read, said=exact[1], exact=True, holds=exact[0], first=first, second=second)
                code, why = "", "Hai bên nêu cùng chỉ tiêu, kỳ, năm và gốc so sánh. Phép so số cho ra nhận định, không dùng nhãn AI."
            if item["number"]:
                first, second = item["number"].pop("first"), item["number"].pop("second")
                item["probabilities"] = first
        # Báo gọi "nhà thơ", người dùng viết "nhà văn": không vì cách gọi mà bác bỏ cả sự việc.
        if item["verdict"] == "REFUTED" and not item.get("number") and (bare := uncalled(read)) != read and ask(bare)[2] == "SUPPORTED":
            item["verdict"], code, why = "NEI", "", "Hai bên chỉ khác cách gọi nên không coi là trái nhau."
        if strayed(anchor, item["passage"], item.get("title") or "", strict=bool(item.get("number") or numbers(text)), claim=text, day=item.get("date") or ""):
            item["verdict"], item["number"] = "NEI", None
            code, why = "HC03", "Đoạn không nhắc chủ thể của các câu trước nên có thể là việc khác."
        # Đoạn không đạt điều kiện bắt buộc hoặc nguồn chưa rõ thì chỉ để tham khảo, dù AI chắc đến đâu.
        _settle(item, text, read, first, second, code, why)
    _torn(items)
    _typed(items, text, predict)
    if weigh(items) == "NEI" and not anchor:
        _again(items, text, predict)
    connect(items)
    for item in items:
        item["quality"]["group"] = item["group"]
    result = weigh(items)
    if result == "SUPPORTED" and disputed(items) or result == "REFUTED" and tangled(text) and doubted(items):
        result = "NEI"
    agree = sorted((i for i in items if i["verdict"] == result), key=headline) if result in ("SUPPORTED", "REFUTED") else []
    ground = basis(result, agree, connect([dict(i) for i in agree]), conflict=result == "CONFLICT",
                   method="NUMBER" if any(i.get("number") for i in agree) else "MODEL")
    for item in items:
        item["part"], item["part_why"] = part_of(item, result, ground)
    # Đoạn đạt điều kiện, nói sát mệnh đề mà AI chưa đọc ra. Khi chưa kết luận thì đưa đoạn này lên cho người đọc tự xem.
    near = next((i for i in items if i["_code"] in ("", "AI") and i["quality"]["tier"] in ("A", "B") and i["quality"]["checks"]["HC07"] == "PASS"), None)
    main = next((i for i in agree if i["url"] in ground["used"]), None) or (near if result == "NEI" and near and not any(
        i["relation"] != "NEI" for i in items) else None) or next((i for i in items if i["verdict"] == result), items[0])
    scores = main["probabilities"]
    row["evidence"] = [_open(main, "probabilities", "verdict", "strength", "reader", "calibrated", "number", "group")]
    # Mỗi báo hiện một đoạn cho mỗi chiều. Đoạn chưa kết luận chỉ hiện khi báo đó không có đoạn nào khác.
    # Bài có tựa trái thân thì hiện đủ các đoạn, để người đọc thấy chỗ trái nhau.
    shown = {}
    for item in sorted(items, key=lambda i: (i is not main, i["verdict"] == "NEI")):
        if item["_code"] == "TORN":
            shown[item["url"], item["passage"]] = item
        elif item["verdict"] != "NEI" or all(i["host"] != item["host"] for i in shown.values()):
            shown.setdefault((item["host"], item["verdict"]), item)
    row["sources"] = [{k: i[k] for k in ("host", "title", "url", "date", "origin", "passage", "verdict", "relation", "quality", "models", "part", "part_why")} | {
                          "reread": i.get("reread"), "calibrated": i["calibrated"]} for i in shown.values()] if len(shown) > 1 else []
    if not scores:
        return False
    second_seen = any(i["reader"] == second_reader.META["name"] for i in items)
    agreed = list(dict.fromkeys(i["host"] for i in items if i["verdict"] == result)) or [main["host"]]
    hosts = " và ".join(filter(None, (", ".join(agreed[:-1]), agreed[-1])))
    # "Hơn 100 km" không đòi đoạn phải có đúng số 100, nên không nêu là thiếu con số.
    limits = {x for b in bounds(text) for x in (b.low, b.high)}
    missing = [n for n in unmatched(text, main["passage"]) if not re.search(rf"(?:năm |tháng |mùa |/|-){n[0]}(?!\d)", text.lower()) and n[0] not in limits
               ] if result == "NEI" else []
    row.update(probabilities=list(scores), model_label=LABELS[scores.index(max(scores))], confidence=max(scores),
               label="NEI" if result == "CONFLICT" else result, strength=main["strength"], conflict=result == "CONFLICT",
               reader=main["reader"], calibrated=main["calibrated"], basis=ground,
               reason=VERDICTS["OTHER_NUMBER" if missing else result].format(
                   host=main["host"] if missing else hosts, numbers=", ".join(map(_figure, missing))))
    # AI nghiêng về một chiều nhưng đoạn không đủ điều kiện thì nói rõ vì sao không dùng.
    if result == "NEI" and (idle := next((i for i in items if i["relation"] != "NEI" and i["verdict"] == "NEI"), None)):
        row["reason"] = (f"AI đọc đoạn của {idle['host']} thấy {'ủng hộ' if idle['relation'] == 'SUPPORTED' else 'bác bỏ'} mệnh đề, "
                         f"nhưng hệ thống không dùng đoạn này để kết luận. " + (idle["quality"]["limits"] or ["Đoạn chưa đủ điều kiện làm căn cứ."])[0])
        row["gap"] = "QUALITY"
    elif result == "CONFLICT":
        row["gap"] = "CONFLICT"
    elif result == "NEI" and any(i["verdict"] != "NEI" for i in items):
        row["gap"] = "DOUBT"
        row["reason"] = "Có nguồn nghiêng về một chiều, nhưng nguồn khác về cùng sự việc lại nghiêng về chiều ngược lại. Hệ thống chưa kết luận, hãy đọc từng nguồn."
    # Bằng chứng tốt mà AI chưa đọc ra là giới hạn của AI, không phải do nguồn thiếu thông tin (H-37).
    elif result == "NEI" and near:
        row["gap"] = "MODEL"
        row["reason"] = (f"Đoạn của {near['host']} đạt điều kiện và nói sát mệnh đề, nhưng AI chưa xác định chắc đoạn ủng hộ hay bác bỏ. "
                         "Đây là giới hạn của AI, không có nghĩa là nguồn thiếu thông tin. Hãy đọc đoạn bên dưới.")
    elif result == "NEI":
        row["gap"] = "TOPIC"
    if result == "NEI" and (better := misspelt(text, [(i["host"], i["passage"] + " . " + (i.get("title") or "")) for i in items])):
        row["suggest"] = better
    if not second_seen:
        row.pop("gap", None)
        row["reason"] = "Người đọc chính không chạy được nên hệ thống không kết luận từ bài báo. Đoạn gần nhất ở bên dưới."
    if (rule := main.get("number")) and result in ("SUPPORTED", "REFUTED"):
        if rule.get("exact"):
            row["by_figure"] = True
            row["reason"] = (f"{main['host']} ghi {rule['said']} cho đúng chỉ tiêu, kỳ và năm này, " + ("khớp" if result == "SUPPORTED" else "khác") +
                             " với con số trong câu. Phép so số quyết định nhãn, không dùng nhãn AI.")
            return True
        row.update(model_text=rule["text"], number_rule=dict(phrase=rule.get("phrase"), said=rule["said"]),
                   reason=f"Đoạn báo của {main['host']} cho biết việc này ứng với {rule['said']}, khác mốc nêu trong câu. "
                          "AI nhận ra cùng sự việc, phép so ngày quyết định nhãn." if rule.get("date") else
                   f"Đoạn báo của {main['host']} ghi “{rule['said']}”. Con số này " + (
                       f"thỏa điều kiện “{rule['phrase']}” trong câu." if result == "SUPPORTED" else
                       f"trái với “{rule['phrase']}” trong câu.") + " AI nhận ra cùng sự việc, phép so số quyết định nhãn.")
    return True


def _figure(row):
    """Số hiển thị. Năm viết liền, không thành 2.018."""
    value, _, unit = row
    return str(int(value)) if value == int(value) and 1900 <= value <= 2100 and not unit else f"{value.normalize():,f}".translate(SWAP)


def _judge_ideas(row, parts, predict, anchor=()):
    """Câu ghép chưa kết luận được cả câu thì xét từng ý. Mọi ý được ủng hộ mới ủng hộ cả câu, một ý bị bác bỏ thì bác bỏ.

    parts là [(ý, các đoạn)] hoặc [(ý, dòng đã đối chiếu số liệu)]. Trả số cặp AI đã đọc thêm cho dòng này, 0 hoặc 1.
    """
    before = bool(row["evidence"] and row["model_label"])
    rows = []
    for text, items in parts:
        if isinstance(items, dict):
            rows.append(items)
            continue
        part = _row(text, "Chưa tìm thấy bài đủ liên quan cho ý này.")
        if items:
            part["reason"] = f"Tìm thấy đoạn liên quan trong bài của {items[0]['host']}. Chưa có dự đoán AI cho cặp này."
            _judge_news(part, items, predict, anchor)
        rows.append(part)
    row["parts"] = [{k: p[k] for k in ("text", "label", "reason", "basis")} | {k: p[k] for k in ("gap", "suggest") if k in p} |
                    {"sources": p.get("sources") or [
                        {k: e.get(k) for k in ("host", "title", "url", "date", "origin", "passage", "quality", "relation", "models", "part", "part_why", "reread")} | {"verdict": p["label"]}
                        for e in p["evidence"]]} for p in rows]
    labels = [p["label"] for p in rows]
    # Mọi ý đều có nguồn riêng ủng hộ thì cả câu đúng. Đoạn từng bác bỏ cả câu thường chỉ nói về một ý (H-35).
    if row["label"] in ("SUPPORTED", "REFUTED") and set(labels) != {"SUPPORTED"}:
        read = row["evidence"][0]["passage"] if row["evidence"] else ""
        against = ("REFUTED" in labels or any(p["label"] != "SUPPORTED" and missing_names(p["text"], read) > MISSING_NAMES for p in rows)
                   ) if row["label"] == "SUPPORTED" else "REFUTED" not in labels
        if against:
            row.update(label="NEI", reason="Kết quả cho cả câu và cho từng ý không khớp nhau nên hệ thống không kết luận. Hãy đọc nguồn của từng ý.",
                       basis=basis("NEI", method="PARTS") | dict(reason="Kết quả cả câu và từng ý không khớp nhau."))
        return 0
    result = "REFUTED" if "REFUTED" in labels else "SUPPORTED" if set(labels) == {"SUPPORTED"} else "NEI"
    pool = [p for p in rows if p["evidence"] and p["label"] == result] or [p for p in rows if p["evidence"]]
    if not pool:
        return 0
    # Cả câu chỉ chắc bằng ý yếu nhất. Bác bỏ thì theo ý bị bác bỏ có căn cứ tốt nhất.
    rate = lambda p: (p["basis"]["sufficiency"] == "SUFFICIENT", p.get("strength", 1))
    main = min(pool, key=rate) if result == "SUPPORTED" else max(pool, key=lambda p: rate(p)[0]) if result == "REFUTED" else pool[0]
    if result != "NEI" or not row["evidence"]:
        row.update({k: main[k] for k in ("evidence", "probabilities", "model_label", "confidence")}, model_text=main.get("model_text", main["text"]),
                   reader=main.get("reader"), calibrated=main.get("calibrated"), conflict=False)
        row["sources"] = main.get("sources", [])
        row.pop("number_rule", None)
        if "number_rule" in main:
            row["number_rule"] = main["number_rule"]
        if "strength" in main:
            row["strength"] = main["strength"]
    row["label"] = result
    row.pop("gap", None)  # nguyên nhân nằm ở từng ý
    if result == "NEI":
        row["basis"] = basis("NEI", conflict=any(p["basis"]["sufficiency"] == "CONFLICTED" for p in rows), method="PARTS")
    else:
        row["basis"] = main["basis"] | dict(method="PARTS", reason=f"Theo ý {rows.index(main) + 1}. " + main["basis"]["reason"])
    said = {"SUPPORTED": "được ủng hộ", "REFUTED": "bị bác bỏ", "NEI": "chưa đủ bằng chứng", "UNASSESSED": "chưa tìm thấy bài"}
    row["reason"] = f"Câu có {len(rows)} ý. " + ", ".join(f"ý {i} {said[x]}" for i, x in enumerate(labels, 1)).capitalize() + (
        "." if result != "NEI" else ". Hệ thống chỉ kết luận cả câu khi mọi ý đều có căn cứ.")
    return int(not before and bool(row["model_label"]))


def check(content,online=False,accept_excerpt=False, *, progress=None):
    started = perf_counter()
    def tick(stage, **counts):
        if progress is not None:
            progress(stage, **counts)

    if type(online) is not bool or (accept_excerpt is not False and
           (not isinstance(accept_excerpt,str) or not re.fullmatch("[0-9a-f]{64}",accept_excerpt))):
        raise ValueError("Lựa chọn không hợp lệ.")
    tick("READING")
    try:
        doc = _document(content,online,accept_excerpt)
    except PreviewRequired as exc:
        return exc.preview
    if _warming.locked():
        tick("LOADING")
    with _warming:  # hai luồng cùng nạp thư viện có thể hỏng cả hai
        pass
    tick("EXTRACTING")
    data, stamp = wdi.local_data()
    try:
        claims = extract(doc,Snapshot()).claims
    except (TypeError,ValueError):
        raise ValueError("Không tách được mệnh đề. Hãy nhập từng câu ngắn.") from None
    if online:
        claims = _widen(claims)
    claims = _with_statistics(claims)
    selected = [c.normalized_claim for c in claims if c.selected]
    anchor = anchors([c.normalized_claim for c in claims])
    tick("LOOKUP", detected=len(claims), selected=len(selected))
    is_url = doc.input_type=="url"
    warnings = []
    if len(selected)<len(claims):
        warnings.append(f"Đã chọn {len(selected)}/{len(claims)} mệnh đề. Câu cần thêm ngữ cảnh hoặc ngoài giới hạn có thể bị bỏ qua.")
    prepared = [(s,*wdi.parse(s)) for s in selected]
    split = {t: found for t,p,_ in prepared if not p and len(found := ideas(t)) > 1}
    # Ý nào của câu ghép có dạng số liệu thì đối chiếu số, ý còn lại mới tìm báo.
    figures = {i: found for part in split.values() for i in part if (found := wdi.parse(i)[0])}
    codes = list(dict.fromkeys(p.code for p in [*(p for _,p,_ in prepared if p), *figures.values()]))
    fresh = {}
    if online and codes:
        tick("FETCHING", indicators=len(codes))
        def fetch_indicator(code):
            # Không bắt đầu mã còn nằm trong hàng đợi khi người dùng đã hủy.
            tick("FETCHING")
            return _online(code)

        with ThreadPoolExecutor(max_workers=3) as pool:
            fresh = dict(zip(codes,pool.map(fetch_indicator,codes),strict=True))
        if any(not r for r in fresh.values()):
            warnings.append("Không lấy được một số chỉ tiêu trực tuyến. Các mục đó dùng bản lưu World Bank ngày "+stamp+".")
    own = [u for u in (doc.source_url,doc.original_url) if u]
    web, near, pages = {}, {}, 0
    if online and (texts := [t for t,p,_ in prepared if not p and not (t in split and all(i in figures for i in split[t]))]):
        tick("SEARCHING", claims=len(texts))
        try:
            bao_truc_tuyen.refresh()
            tick("SEARCHING", claims=len(texts))
            found = bao_truc_tuyen.find({t: [i for i in split.get(t, [t]) if i not in figures] for t in texts}, own)
            web, near, pages = found.passages, found.near, found.pages
            if found.note:
                warnings.append(found.note + " Hệ thống vẫn tìm trên chỉ mục các trang báo và trang chính thức.")
        except (OSError,ValueError,KeyError,ImportError,RuntimeError,httpx.HTTPError):
            pages = 0
        if not pages:
            warnings.append("Không đọc được báo trực tuyến. Hãy kiểm tra kết nối mạng. " + (
                "Hệ thống đang dùng kho báo trên máy." if kho_bao.info()["ready"] else "Hệ thống chỉ đối chiếu được số liệu thống kê đã lưu."))
    any_live = any(fresh.values()) or bool(pages)
    all_live = any_live and all(fresh.values()) and not (codes and not fresh)
    mode = "ONLINE" if all_live else "MIXED" if any_live or is_url else "OFFLINE"
    rows = []
    model_failed = store_failed = False
    stocked = kho_bao.info()["ready"]

    def predict(model, text, passage):
        """Điểm của một mô hình, hoặc None kèm cảnh báo. Không đưa lỗi máy lên trang."""
        nonlocal model_failed
        if model_failed and model is nli_demo:
            return None
        options = {}
        if progress is not None and model is nli_demo:
            tick("READY" if nli_demo.info()["loaded"] else "LOADING", compared=compared)
            options["on_ready"] = lambda: tick("PREDICTING")
        try:
            return model.predict(text, passage, **options)
        except (RuntimeError,ValueError,MemoryError) as exc:
            code = "NLI_OOM" if isinstance(exc, MemoryError) else str(exc)
            if model is not nli_demo:
                warning = "Người đọc chính không chạy được với một số cặp nên hệ thống không kết luận từ các cặp đó."
            else:
                model_failed = code != "NLI_OVERFLOW"
                warning = {
                    "NLI_UNAVAILABLE": "Không nạp được AI. Hãy kiểm tra gói mô hình và thư viện trên máy.",
                    "NLI_OOM": "Máy thiếu bộ nhớ để chạy AI. Hãy đóng bớt ứng dụng rồi thử lại.",
                    "NLI_OVERFLOW": "Có cặp văn bản quá dài hoặc có ký tự AI không đọc trọn vẹn. Hãy thử tách câu ngắn hơn.",
                }.get(code, "Không có dự đoán mô hình cho một số câu.")
                warning += " Câu có số liệu thống kê vẫn được đối chiếu nếu đủ căn cứ."
            if warning not in warnings:
                warnings.append(warning)
            return None

    published = wdi.official()

    def look_up(row, text, prop):
        """Đối chiếu số với World Bank và Cục Thống kê."""
        target = fresh.get(prop.code)
        values, version = target or (data[prop.code],stamp)
        raw, evidence = wdi.retrieve(text,prop,values,version,bool(target))
        row["label"], row["reason"], chosen, rest = prop.verify(
            [wdi.Figure("World Bank", raw, True, "", evidence), *published.get((prop.code, prop.year), ())])
        row["evidence"] = [dict(chosen.evidence, quality=OFFICIAL_FIGURE)]
        row["figures"] = [dict(f.evidence, quality=OFFICIAL_FIGURE) for f in rest]
        done = row["label"] in ("SUPPORTED", "REFUTED")
        row["basis"] = basis(row["label"], row["evidence"] if done else (), conflict=not done and "hai phía" in row["reason"], method="STATISTICS")
        return row

    compared = predicted = 0
    for text,prop,reason in prepared:
        tick("COMPARING", compared=compared, predicted=predicted)
        row = _row(text,reason)
        rows.append(row)
        if prop:
            look_up(row, text, prop)
        else:
            def gather(part):
                """Đoạn từ báo trực tuyến và kho trên máy cho một câu hoặc một ý."""
                nonlocal store_failed
                evidence = None
                try:
                    evidence = None if store_failed else kho_bao.find(part, own)
                except (OSError,ValueError,KeyError,ImportError):
                    store_failed = True
                    warnings.append("Không đọc được kho báo trên máy. Chỉ đối chiếu được số liệu World Bank.")
                items = [dict(i) for i in web.get(part, ())]
                if evidence and all(i["url"] != evidence["url"] for i in items):
                    items.append(evidence)
                return sorted(items, key=lambda i: -i["similarity"])

            parts = [(part, look_up(_row(part, ""), part, figures[part]) if part in figures else gather(part)) for part in split.get(text, ())]
            items = [] if parts and all(isinstance(found, dict) for _, found in parts) else gather(text)
            if not items and not any(found for _, found in parts):
                row["near"] = [{k: n[k] for k in ("host", "title", "url", "date", "origin", "passage")} for n in near.get(text, ())]
                row["reason"] = ("Đã đọc các bài gần nhất nhưng chưa bài nào đủ liên quan để kết luận." if row["near"] else
                                 "Chưa tìm thấy bài đủ liên quan trên các báo đã tra." if pages and not stocked else
                                 "Chưa tìm thấy bài đủ liên quan trên các báo đã tra và kho trên máy." if pages else
                                 "Không đọc được bài báo nào cho câu này. Hãy kiểm tra kết nối mạng rồi thử lại." if online and not stocked else
                                 "Bản này tìm bài trên các báo trực tuyến. Hãy bật tra cứu trực tuyến để kiểm câu này." if not stocked else
                                 "Chưa tìm thấy bài đủ liên quan trong kho báo trên máy." if online else
                                 "Chưa tìm thấy bài đủ liên quan trong kho báo trên máy. Hãy bật tra cứu trực tuyến để tìm trên các báo.")
                if store_failed and not pages:
                    row["reason"] = "Không đọc được kho báo trên máy nên chưa tìm được bài nào cho câu này."
                elif wdi.about(text):
                    row["reason"] = f"Câu nói về một chỉ tiêu thống kê nhưng chưa đối chiếu được. {reason} " + row["reason"]
                continue
            compared += 1
            if items:
                row["reason"] = f"Tìm thấy đoạn liên quan trong bài của {items[0]['host']}. Chưa có dự đoán AI cho cặp này."
                predicted += _judge_news(row, items, predict, anchor.get(text, ()))
            if parts:
                predicted += _judge_ideas(row, parts, predict, anchor.get(text, ()))
            continue
        compared += 1
        if scores := predict(nli_demo, text, row["evidence"][0]["passage"]):
            row.update(probabilities=list(scores),model_label=LABELS[scores.index(max(scores))],
                       confidence=max(scores))
            predicted += 1
    if not compared:
        warnings.append("Chưa có bằng chứng phù hợp. " + (
            f"Hệ thống đã đọc {pages} bài báo trực tuyến{' và kho trên máy' if stocked else ''}." if pages else
            "Kho gồm số liệu World Bank và Cục Thống kê về Việt Nam 2019–2024" + (", cùng các bài báo lưu trên máy." if stocked else ".")))
    tick("REPORT", compared=compared, predicted=predicted)
    if not rows and progress is None:
        rows.append(_row(doc.normalized_text[:400],"Chưa có mệnh đề đủ thông tin để kiểm tra."))
    scope = ("Chỉ đối chiếu phần trích được từ URL. " if is_url else "Chỉ đối chiếu văn bản đã nhập. ")
    scope += "Câu nêu chỉ tiêu thống kê được so con số với World Bank và Cục Thống kê. Câu khác được so với "
    scope += f"{pages} bài báo tìm trực tuyến và kho trên máy" if pages else "đoạn báo gần nhất trong kho trên máy"
    scope += ". Kết luận từ báo là dự đoán của AI, có thể sai. Độ tự tin là của AI với từng cặp câu và đoạn, không phải xác suất tin đúng."
    report = dict(mode=mode,input_type=doc.input_type,text=doc.normalized_text,scope=scope,
                  model=nli_demo.info(),elapsed_ms=round((perf_counter()-started)*1000),
                  claims=rows,warnings=warnings)
    return _present(report, doc, claims, rows) if progress is not None else report
