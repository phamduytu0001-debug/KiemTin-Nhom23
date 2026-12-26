"""Hành vi trang Kiểm Tin theo S09. Dữ liệu MOCK chặn trong trình duyệt, không gọi mạng hay nạp mô hình.

Ghi bộ mẫu để chụp ảnh: python tests/test_giao_dien_s09.py <tệp.json>
"""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "M04" / "kiem_tin.html"
TOOLS = Path(os.environ.get("KIEM_TIN_NODE", Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node"))
NODE, PLAYWRIGHT = TOOLS / "bin/node.exe", TOOLS / "node_modules/playwright"
REVISION = "c32383ed05be79515a3ca187982a90bbc1c5e2f0dbc039beb829c7bfbe5c0e6f"
MODEL = dict(name="PhoBERT-base (M09)", device="cpu", revision=REVISION, loaded=True,
             labels=["SUPPORTED", "REFUTED", "NEI"])
WDI = dict(title="World Bank · Dân số · 2019", url="https://data.worldbank.org/indicator/SP.POP.TOTL?locations=VN",
           passage="Dân số của Việt Nam năm 2019 là 97.173.776 người.", origin="OFFLINE", date="2026-12-16", license="CC BY 4.0")
LONG = "Ban tổ chức cho biết giải đấu mẫu năm nay có nhiều đội tham dự hơn năm trước. " * 14


def news(host, verdict=None, passage="Đội mẫu A thắng đội mẫu B với tỷ số 2-1 trong trận chung kết tối 5/1.", **more):
    item = dict(kind="NEWS", host=host, title="Bài mẫu trên " + host, url=f"https://{host}/bai-mau.html", date="2025-01-05",
                origin="ONLINE", passage=passage) | more
    if verdict:  # máy chủ không trả kind trong sources
        del item["kind"]
        item["verdict"] = verdict
    return item


def row(text, label, evidence=None, scores=None, **more):
    """Một mệnh đề cùng dạng backend.app.kiem_tin trả về."""
    names = MODEL["labels"]
    return dict(text=text, label=label, reason="Lý do mẫu cho mệnh đề này.", evidence=[dict(evidence)] if evidence else [],
                probabilities=scores, confidence=max(scores) if scores else None,
                model_label=names[scores.index(max(scores))] if scores else None,
                selected=True, critical=False, critical_reason="Chưa đủ dấu hiệu để xác định vai trò trong toàn bài.") | more


def report(rows, score=None, kind="text", mode="MIXED", warnings=()):
    for i, r in enumerate(rows, 1):
        r.update(claim_id=f"C{i:04}", original=r.get("original", r["text"]))
        if r["evidence"]:
            r["evidence"][0]["evidence_id"] = f"C{i:04}-E01"
            if r["model_label"]:
                r["model_input_ref"] = f"C{i:04}-E01-{REVISION}"
    # Cùng câu cảnh báo máy chủ thêm trong _present.
    notes = [f"Mệnh đề {i} có thể là trọng tâm và " + ("bị bằng chứng bác bỏ." if r["label"] == "REFUTED" else
             "chưa có kết quả đối chiếu.") for i, r in enumerate(rows, 1) if r["critical"] and r["label"] != "SUPPORTED"]
    return dict(mode=mode, input_type=kind, text=" ".join(r["text"] for r in rows) or "Bạn nghĩ sao?",
                scope="Dữ liệu MOCK để thử giao diện. Chỉ đối chiếu " + ("phần trích được từ URL." if kind == "url" else "văn bản đã nhập."),
                model=MODEL, elapsed_ms=1234, warnings=[*warnings, *notes], claims=rows,
                counts=dict(detected=len(rows), selected=sum(r["selected"] for r in rows),
                            compared=sum(bool(r["evidence"]) for r in rows), predicted=sum(bool(r["model_label"]) for r in rows)),
                checked_at="2026-12-25T14:11:32+00:00", completeness="PARTIAL" if kind == "url" else "FULL",
                document_score=None, content_score=score)


def quality(use, tier, limits=(), **more):
    return dict(type="PRESS_CITED", type_name="Tin báo chí, có dẫn nguồn", role="SECONDARY", tier=tier, use=use, group="G1", direct=True, complete=True,
                checks={f"HC{i:02}": "FAIL" if use == "REJECTED" and i == 4 else "PASS" for i in range(1, 8)}, scores={f"EQ{i:02}": 2 for i in range(1, 6)},
                reasons=["Báo mẫu."], limits=list(limits)) | more


def ground(sufficiency, reason, **more):
    return dict(sufficiency=sufficiency, conclusion="LIMITED_SUPPORT", documents=2, groups=1, independent=False, method="MODEL", used=[],
                reason=reason, limits=["Báo chí là nguồn thứ cấp mẫu."]) | more


def samples():
    up, down, unsure = [.9, .05, .05], [.05, .92, .03], [.1, .1, .8]
    supported = lambda: row("Đội mẫu A thắng đội mẫu B trong trận chung kết.", "SUPPORTED", news("bao-mau.vn"), up,
                            sources=[news("bao-mau.vn", "SUPPORTED"), news("tin-mau.vn", "SUPPORTED", date=None)])
    conflict = lambda **k: row("Đội mẫu A thắng đội mẫu B với tỷ số 3-1.", "NEI", news("bao-mau.vn"), up,
        sources=[news("bao-mau.vn", "SUPPORTED"), news("tin-mau.vn", "REFUTED", "Trận chung kết khép lại với tỷ số 2-1, không phải 3-1."),
                 news("vi.wikipedia.org", "NEI", date=None)], **k)
    refuted = lambda: row("Dân số của Việt Nam năm 2019 trên 97,5 triệu người.", "REFUTED", WDI, down, critical=True)
    empty = lambda: row("Năm 2030, dân số Việt Nam là 110 triệu người.", "UNASSESSED",
                        near=[news("bao-mau.vn", passage=LONG)])
    failed = lambda: row("Giải chạy mẫu thu hút hơn 1.000 người.", "UNASSESSED", news("bao-mau.vn"))
    parts = lambda: row("Đội mẫu A vô địch và huấn luyện viên mẫu từ chức.", "NEI", news("bao-mau.vn"), unsure, model_text="Đội mẫu A vô địch.",
        parts=[dict(text="Đội mẫu A vô địch.", label="SUPPORTED", reason="Lý do mẫu của ý 1.", sources=[news("bao-mau.vn", "SUPPORTED")]),
               dict(text="Huấn luyện viên mẫu từ chức.", label="NEI", reason="Lý do mẫu của ý 2.",
                    sources=[news("bao-mau.vn", "SUPPORTED"), news("tin-mau.vn", "REFUTED")])])
    bad = "<img src=x onerror=\"window.hacked=1\"><script>window.hacked=1</script>"
    many = [refuted(), supported(), conflict(), *(row(f"Câu mẫu số {i} của một bài dài.", "UNASSESSED", selected=False,
            reason="Ngoài giới hạn số mệnh đề của một lượt.") for i in range(4, 41)),
            row("Câu mẫu trọng tâm nằm ngoài lượt chọn.", "UNASSESSED", selected=False, critical=True)]
    return {
        "nhieu-trang-thai": report([refuted(), supported(), conflict(), parts(), empty(), failed()],
                                   dict(value=61.3, coverage=.4, claims=2), warnings=["Lưu ý mẫu về nguồn trực tuyến."]),
        "mot-cau": report([supported()], dict(value=95., coverage=1., claims=1)),
        "trai-chieu": report([conflict(critical=True)]),
        "can-cu": report([
            supported() | dict(evidence=[news("bao-mau.vn", quality=quality("LIMITED", "B", ["Báo chí là nguồn thứ cấp mẫu."]))],
                               basis=ground("LIMITED", "Căn cứ hạn chế. Hai bài mẫu có chung nguồn gốc.")),
            refuted() | dict(critical=False, basis=ground("SUFFICIENT", "Đủ căn cứ. Bảng số liệu mẫu.", method="STATISTICS")),
            row("Đội mẫu A vô địch năm 2024.", "NEI", news("bao-mau.vn", quality=quality("REJECTED", "D", ["Bài đăng trước sự việc mẫu."])), up,
                basis=ground("INSUFFICIENT", "Chưa có đoạn nào đủ điều kiện làm căn cứ."))],
            dict(value=0., coverage=.4, claims=1)),
        "han-che": report([supported() | dict(basis=ground("LIMITED", "Căn cứ hạn chế. Chỉ có một nguồn mẫu."))]),
        "khong-can-cu": report([empty()], warnings=["Chưa có bằng chứng phù hợp."]),
        "khong-menh-de": report([]),
        "bai-dai": report(many, dict(value=48., coverage=.05, claims=2)),
        "chi-tiet-sai": report([supported() | {"critical": True}, refuted() | {"critical": False}, empty()],
                               dict(value=60., coverage=.7, claims=2)),
        "ung-ho-mot-phan": report([supported() | {"critical": True}, empty()], dict(value=95., coverage=.6, claims=1)),
        "url": report([refuted(), supported()], dict(value=40., coverage=1., claims=2), kind="url"),
        "hieu-chinh": report([row("Đội mẫu A thắng đội mẫu B trong trận chung kết.", "SUPPORTED", news("bao-mau.vn"), [.55, .4, .05],
                                  reader="Người đọc mẫu", calibrated=[.84, .1, .06],
                                  sources=[news("bao-mau.vn", "SUPPORTED", calibrated=[.84, .1, .06]), news("tin-mau.vn", "NEI", calibrated=[.2, .1, .7])])],
                             dict(value=92., coverage=1., claims=1)),
        # Trường mới máy chủ có thể thêm sau này không được làm hỏng trang.
        "doc-hai": report([row(bad, "SUPPORTED", news("bao-mau.vn", passage=bad, title=bad, url="javascript:window.hacked=1"), up,
                               calibrated_confidence=.7)], dict(value=95., coverage=1., claims=1)),
    }


INFO = dict(model=MODEL, sources=48, indicators=8, updated="2026-12-16", live=True,
            examples=[dict(title="Dân số Việt Nam", text="Năm 2024, dân số Việt Nam là 101 triệu người.")],
            news=dict(ready=True, articles=1000), web=dict(ready=True, articles=5000, hosts=8, tavily=dict(ready=False)))

DRIVER = r"""
const [,,lib,mau,trang]=process.argv,fs=require('fs'),crypto=require('crypto'),{chromium}=require(lib);
const {info,samples}=JSON.parse(fs.readFileSync(mau,'utf8')),html=fs.readFileSync(trang,'utf8').replace(/\r\n/g,'\n');
const sha=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m=>"'sha256-"+crypto.createHash('sha256').update(m[1]).digest('base64')+"'").join(' ');
const csp=`default-src 'none'; connect-src 'self'; script-src ${sha}; style-src 'unsafe-inline'; img-src 'self' data:`;
const out={errors:[],pages:{}};
(async()=>{
 const b=await chromium.launch({channel:'chrome',headless:true});
 const open=async(state,size={width:1366,height:768})=>{
  const p=await b.newPage({viewport:size,reducedMotion:'reduce'});p.setDefaultTimeout(8000);p.on('pageerror',e=>out.errors.push(e.message));
  await p.route('**/*',r=>{const u=new URL(r.request().url()).pathname;
   if(u==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html,headers:{'Content-Security-Policy':csp}});
   if(state.down)return r.abort();
   if(u==='/demo/info')return r.fulfill({json:info});
   if(u==='/demo/start')return r.fulfill({json:{task:'a'.repeat(64)}});
   if(u==='/demo/cancel')state.now={status:'CANCELLED'};
   if(u==='/demo/progress'||u==='/demo/cancel')return r.fulfill({json:u==='/demo/cancel'?{status:'CANCEL_REQUESTED'}:state.now});
   return r.abort()});
  await p.goto('http://127.0.0.1:9/');await p.waitForSelector('#opposite-pair:not([disabled])');return p};
 const ask=async(p,url)=>{if(url){await p.click('#by-url');await p.check('#online');await p.fill('#url','https://bao-mau.vn/x')}else await p.fill('#text','Câu mẫu.');await p.click('#submit')};
 const look=p=>p.evaluate(()=>{const t=(q,r=document)=>[...r.querySelectorAll(q)].map(e=>e.innerText.trim());return {
  verdict:t('.verdict h3')[0],verdictClass:document.querySelector('.verdict')?.className,jumps:t('.jump'),score:t('.score dd'),notes:t('.warnings li'),
  text:document.querySelector('#result').innerText,rows:t('.overview .badge'),filters:t('.filters button'),
  cards:[...document.querySelectorAll('article.claim')].map(e=>({status:e.dataset.status,badge:t('.badge',e)[0],meta:t('.meta',e),sides:t('.sides>div',e),links:[...e.querySelectorAll('h4 a')].map(a=>a.href)})),
  skipped:document.querySelectorAll('.skipped li').length,skippedOpen:document.querySelector('.skipped')?.open,coverage:t('.coverage dd'),
  over:document.documentElement.scrollWidth-innerWidth,hacked:window.hacked===1}});
 for(const name of Object.keys(samples)){
  const p=await open({now:{status:'COMPLETED',result:samples[name]}});await ask(p,name==='url');await p.waitForSelector('#result:not([hidden])');
  out.pages[name]=await look(p);
  for(const width of [1920,390,320]){await p.setViewportSize({width,height:844});out.pages[name]['over'+width]=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth)}
  await p.close()}
 // Bàn phím, lọc và mở đúng mệnh đề.
 let p=await open({now:{status:'COMPLETED',result:samples['bai-dai']}});
 await p.keyboard.press('Tab');out.skip=await p.evaluate(()=>document.activeElement.className);
 await ask(p);await p.waitForSelector('.filters');
 const shown=()=>p.evaluate(()=>[...document.querySelectorAll('article.claim')].filter(e=>e.offsetParent).map(e=>e.id));
 await p.getByRole('button',{name:/^Nguồn trái chiều \(/}).press('Enter');out.filtered=await shown();out.live=await p.locator('.filters + [role=status]').textContent();
 await p.locator('.overview button').first().press('Enter');out.jumped=await p.evaluate(()=>document.activeElement.id);out.afterJump=await shown();
 await p.getByRole('button',{name:/^Chưa chọn kiểm \(/}).press('Enter');out.group=await p.evaluate(()=>document.querySelector('.skipped').open&&document.querySelectorAll('.skipped li:not([hidden])').length);
 await p.close();
 p=await open({now:{status:'COMPLETED',result:samples['khong-can-cu']}});await ask(p);const more=p.locator('.more');await more.press('Enter');
 out.more=[await more.getAttribute('aria-expanded'),await p.locator('blockquote').first().evaluate(e=>e.scrollHeight<=e.clientHeight+1)];await p.close();
 // Tiến trình thật, mất kết nối, nối lại, hủy, quá dài.
 const s={now:{status:'RUNNING',stage:'LOADING'}};p=await open(s);await ask(p);
 const step=()=>p.evaluate(()=>[document.querySelector('#steps [aria-current]')?.textContent,document.querySelectorAll('#steps .done').length]);
 await p.waitForSelector('#steps:not([hidden])');out.stepEarly=await step();
 s.now={status:'RUNNING',stage:'PREDICTING',detected:6,selected:5,compared:2,predicted:1};await p.waitForTimeout(1300);out.step=await step();
 out.elapsed=await p.locator('#elapsed').innerText();out.cancelSeen=await p.locator('#cancel').evaluate(e=>e.getBoundingClientRect().bottom<=innerHeight);
 s.down=true;await p.waitForSelector('#retry:not([hidden])',{timeout:15000});out.lost=await p.locator('#error-text').innerText();
 s.down=false;await p.click('#retry');await p.waitForSelector('#cancel:not([hidden])');await p.click('#cancel');
 await p.waitForFunction(()=>document.querySelector('#error-text').textContent.startsWith('Đã hủy'));
 out.cancel=[await p.locator('#error').getAttribute('class'),await p.locator('#text').inputValue()];
 await p.fill('#text','a'.repeat(30005));out.tooLong=await p.locator('#chars').innerText();await p.close();
 // Tải lại trang giữ nguyên cảnh báo. Tệp tải về dùng cùng tên trạng thái.
 p=await open({now:{status:'COMPLETED',result:samples['nhieu-trang-thai']}});await ask(p);await p.waitForSelector('.verdict');
 const [d]=await Promise.all([p.waitForEvent('download'),p.click('.download')]);out.file=fs.readFileSync(await d.path(),'utf8');
 await p.reload();await p.waitForSelector('.verdict');out.reload=(await look(p)).verdict;
 // Tương phản chữ của mọi phần tử có chữ trong kết quả, nền đặc gần nhất.
 out.contrast=await p.evaluate(()=>{const rgb=c=>c.match(/[\d.]+/g).map(Number),lum=c=>{const [r,g,b]=c.map(v=>(v/=255)<=.03928?v/12.92:((v+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*b};
  let low=[];for(const e of document.querySelectorAll('#result *')){if(!e.offsetParent||![...e.childNodes].some(n=>n.nodeType===3&&n.data.trim()))continue;
   let n=e,bg;while(n){const c=rgb(getComputedStyle(n).backgroundColor);if(c.length<4||c[3]===1){bg=c;break}n=n.parentElement}
   const [x,y]=[lum(rgb(getComputedStyle(e).color).slice(0,3)),lum((bg||[255,255,255]).slice(0,3))].sort((a,b)=>b-a),r=(x+.05)/(y+.05);if(r<4.5)low.push(e.textContent.slice(0,30)+' '+r.toFixed(2))}return low});
 await b.close();
})().catch(e=>{out.fail=String(e.stack);process.exitCode=1}).finally(()=>{process.stdout.write(JSON.stringify(out),()=>process.exit())});
"""


@pytest.fixture(scope="module")
def seen(tmp_path_factory):
    if not (NODE.exists() and PLAYWRIGHT.exists()):
        pytest.skip("Máy này không có Node và Playwright")
    folder = tmp_path_factory.mktemp("s09")
    (folder / "mau.json").write_text(json.dumps(dict(info=INFO, samples=samples())), encoding="utf-8")
    (folder / "chay.cjs").write_text(DRIVER, encoding="utf-8")
    run = subprocess.run([str(NODE), str(folder / "chay.cjs"), str(PLAYWRIGHT), str(folder / "mau.json"), str(PAGE)],
                         capture_output=True, text=True, encoding="utf-8", timeout=150)
    out = json.loads(run.stdout)
    assert "fail" not in out, out["fail"]
    return out


def test_no_script_error_overflow_or_injection(seen):
    assert seen["errors"] == [] and seen["contrast"] == []
    for name, page in seen["pages"].items():
        assert [page[k] for k in ("over", "over1920", "over390", "over320")] == [0] * 4, name
        assert not page["hacked"]
    assert seen["pages"]["doc-hai"]["cards"][0]["links"] == []


def test_every_state_is_distinct(seen):
    page = seen["pages"]["nhieu-trang-thai"]
    names = ["Bác bỏ", "Ủng hộ", "Nguồn trái chiều", "Chưa đủ bằng chứng", "Chưa kiểm chứng", "AI chưa đọc được"]
    assert page["rows"] == names == [c["badge"] for c in page["cards"]]
    assert [c["status"] for c in page["cards"]] == ["REFUTED", "SUPPORTED", "CONFLICT", "NEI", "UNASSESSED", "FAILED"]
    assert "Chưa đủ bằng chứng (1)" in page["filters"]


def test_ground_is_separate_from_ai_confidence(seen):
    page = seen["pages"]["can-cu"]
    assert page["rows"] == ["Có dấu hiệu ủng hộ", "Bác bỏ", "Chưa đủ bằng chứng"] and page["cards"][0]["status"] == "LEAN_SUPPORTED"
    assert page["verdict"] == "1/3 mệnh đề bị bằng chứng bác bỏ" and "trong đó 1 căn cứ còn hạn chế" in page["score"][3]
    for text in ("Căn cứ còn hạn chế", "Hai bài mẫu có chung nguồn gốc.", "Không tính vào điểm", "Dựa trên 2 bài thuộc 1 nhóm nguồn gốc",
                 "Bằng chứng loại B · Dùng được, kèm giới hạn", "Bằng chứng loại D · Không dùng làm căn cứ"):
        assert text in page["text"], text
    alone = seen["pages"]["han-che"]
    assert alone["verdict"] == "Có dấu hiệu ủng hộ, căn cứ còn hạn chế" and alone["score"][0] == "Chưa xác lập"
    # Máy chủ không trả đánh giá thì trang không tự dựng ra.
    assert "Bằng chứng loại" not in seen["pages"]["mot-cau"]["text"]
    assert "Đánh giá nguồn" not in seen["pages"]["mot-cau"]["text"] and "Căn cứ còn hạn chế" not in seen["pages"]["mot-cau"]["text"]


def test_guide_explains_the_four_classes_as_the_rules_apply_them():
    from backend.app.tham_dinh import rank
    from backend.app.tong_hop import sufficiency
    page = PAGE.read_text(encoding="utf-8")
    guide = page[page.index('id="evidence-classes"'):]
    for tier in "ABCD":
        assert f'<span class="tier {tier}">{tier}</span>' in guide
    ok, full, kind = ("PASS",) * 7, (2,) * 5, dict(direct=True, complete=True, suitable=True)
    assert rank(ok, full, "", primary=True, **kind)[1] == "A" and rank(ok, full, "", primary=False, **kind)[1] == "B"
    assert rank(("UNKNOWN",) + ok[1:], full, "", primary=True, **kind)[1] == rank(ok, (0,) + full[1:], "", primary=True, **kind)[1] == "C"
    assert rank(("FAIL",) + ok[1:], full, "", primary=True, **kind)[1] == "D"
    b = ("B", True, True)
    assert sufficiency([("A", True, True)], None)[0] == sufficiency([b, b], lambda i, j: True)[0] == "SUFFICIENT"
    assert sufficiency([b, b], lambda i, j: False)[0] == "LIMITED" and sufficiency([("C", True, True)], None)[0] == "INSUFFICIENT"


def test_critical_warning_leads_and_survives_reload(seen):
    page = seen["pages"]["nhieu-trang-thai"]
    assert page["verdict"] == seen["reload"] == "Nội dung có thể là trọng tâm bị bằng chứng bác bỏ"
    assert "REFUTED" in page["verdictClass"] and page["jumps"] == ["Xem mệnh đề 1"]
    assert page["text"].index(page["verdict"]) < page["text"].index("61,3")
    assert page["notes"] == ["Lưu ý mẫu về nguồn trực tuyến."]


def test_headline_without_critical_problem(seen):
    mixed, partial = seen["pages"]["chi-tiet-sai"], seen["pages"]["ung-ho-mot-phan"]
    assert mixed["verdict"] == "1/3 mệnh đề bị bằng chứng bác bỏ" and "REFUTED" in mixed["verdictClass"]
    assert partial["verdict"] == "1/2 mệnh đề được bằng chứng ủng hộ" and "PARTIAL" in partial["verdictClass"]
    assert mixed["jumps"] == partial["jumps"] == []


def test_score_keeps_scope_and_null_is_not_a_number(seen):
    page = seen["pages"]["nhieu-trang-thai"]
    assert page["score"][0].replace("\n", "") == "61,3/100" and page["score"][2] == "40%"
    assert "2/6 mệnh đề có kết luận" in page["score"][3] and page["coverage"][3].replace("\n", "") == "2 / 6"
    for name in ("trai-chieu", "khong-can-cu"):
        empty = seen["pages"][name]
        assert empty["score"][0] == empty["score"][2] == "Chưa xác lập"
        assert "Chưa kết luận được không có nghĩa là tin sai." in empty["text"]
    assert "Chưa tìm thấy mệnh đề" in seen["pages"]["khong-menh-de"]["verdict"]
    assert "Không xác định được độ phủ toàn bài" in seen["pages"]["url"]["text"]


def test_conflicting_sources_are_shown_side_by_side(seen):
    page = seen["pages"]["trai-chieu"]
    assert "CONFLICT" in page["verdictClass"]
    support, refute = page["cards"][0]["sides"]
    assert "bao-mau.vn" in support and "tin-mau.vn" in refute and "bao-mau.vn" not in refute


def test_sources_show_date_and_open_at_passage(seen):
    cards = seen["pages"]["nhieu-trang-thai"]["cards"]
    assert "Số liệu cập nhật 16/12/2026" in cards[0]["meta"][0] and "#" not in cards[0]["links"][0]
    assert "Ngày 05/01/2025" in cards[1]["meta"][0]
    assert cards[1]["links"][0].startswith("https://bao-mau.vn/bai-mau.html#:~:text=%C4%90%E1%BB%99i")


def test_long_text_groups_unselected_but_keeps_critical(seen):
    page = seen["pages"]["bai-dai"]
    assert len(page["cards"]) == 4 and page["skipped"] == 37 and page["skippedOpen"] is False
    assert page["jumps"] == ["Xem mệnh đề 1", "Xem mệnh đề 41"]
    assert seen["group"] == 37


def test_keyboard_filter_and_jump(seen):
    assert seen["skip"] == "skip"
    assert seen["filtered"] == ["claim-3"] and seen["live"] == "Đang hiện 1/41 mệnh đề."
    assert seen["jumped"] == "claim-1" and len(seen["afterJump"]) == 4
    assert seen["more"] == ["true", True]


def test_progress_cancel_and_lost_connection(seen):
    assert seen["stepEarly"] == ["Đọc nội dung", 0] and seen["step"] == ["Đối chiếu và AI đọc", 3]
    assert seen["elapsed"].startswith("Đã chạy ") and seen["cancelSeen"]
    assert "Máy chủ có thể vẫn đang xử lý" in seen["lost"]
    assert seen["cancel"] == ["alert calm", "Câu mẫu."]
    assert seen["tooLong"].endswith("Dài quá 5 ký tự")


def test_download_uses_the_same_states(seen):
    for text in ("Mệnh đề 3 · Nguồn trái chiều", "Mệnh đề 6 · AI chưa đọc được", "không đo xác suất tin đúng",
                 "Mệnh đề 1 có thể là trọng tâm và bị bằng chứng bác bỏ."):
        assert text in seen["file"]


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(json.dumps(dict(info=INFO, samples=samples()), ensure_ascii=False), encoding="utf-8")


def test_calibrated_confidence_comes_from_the_deciding_reader(seen):
    text = seen["pages"]["hieu-chinh"]["text"]
    assert "Độ tự tin của AI · Ủng hộ · 84% (đã hiệu chỉnh)" in text
    assert "Đọc chính: Người đọc mẫu" in text and "Đọc chính" not in seen["pages"]["mot-cau"]["text"]
    assert "Dự đoán của mô hình · Ủng hộ" in seen["pages"]["mot-cau"]["text"]      # thiếu trường mới thì giữ cách cũ
