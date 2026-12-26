"""Ràng buộc của trang M04 khi phục vụ qua Demo. Không truy cập mạng hay nạp mô hình."""
from html.parser import HTMLParser
from pathlib import Path
import re

from M03 import demo


PAGE = Path(__file__).resolve().parents[1] / "M04" / "kiem_tin.html"


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.ids = {}
        self.source = PAGE.read_text(encoding="utf-8")
        self.feed(self.source)
        self.close()

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        self.elements.append((tag, props))
        if "id" in props:
            key = props["id"]
            assert key not in self.ids, key
            self.ids[key] = props


def test_local_assets_and_script_policy():
    doc = Document()
    for tag, props in doc.elements:
        assert not {"src", "srcset", "action", "xlink:href"}.intersection(props), tag
        if "href" in props:
            assert props["href"].startswith("#")
            assert props["href"][1:] in doc.ids
        assert not any(key.startswith("on") for key in props)
    for value in re.findall(r"url\((.*?)\)", doc.source):
        assert value.startswith("#") and value[1:] in doc.ids
    body = doc.source.encode()
    assert demo._scripts(body).startswith("'sha256-")
    assert demo._scripts(body) == demo._scripts(body.replace(b"\n", b"\r\n"))


def test_navigation_and_input_references():
    doc = Document()
    for _, props in doc.elements:
        for key in ("aria-controls", "aria-describedby", "aria-labelledby"):
            for target in props.get(key, "").split():
                if target == "result-title":
                    assert 'title.id = "result-title"' in doc.source
                else:
                    assert target in doc.ids
    assert set(re.findall(r'\$\("([\w-]+)"\)', doc.source)).issubset(doc.ids)
    assert doc.ids["error"]["role"] == "alert"
    assert doc.ids["busy"]["role"] == "status"
    assert doc.ids["text"]["aria-label"] and doc.ids["url"]["aria-label"]
    assert "maxlength" not in doc.ids["text"]  # Không tự cắt văn bản.
    assert f"Array.from(content).length > {demo.MAX_CHARS}" in doc.source


def test_initial_state_requires_user_action():
    ids = Document().ids
    assert ids["by-text"]["aria-pressed"] == "true"
    assert ids["by-url"]["aria-pressed"] == "false"
    assert "hidden" not in ids["text-block"]
    for key in ("url-block", "preview", "consent", "result", "error", "live-option"):
        assert "hidden" in ids[key]
    for key in ("online", "accept"):
        assert ids[key]["type"] == "checkbox"
        assert "checked" not in ids[key]
    assert "disabled" in ids["accept"]
    assert "disabled" in ids["submit"]


def test_opposite_pair_is_local_user_triggered_and_unlabelled():
    doc = Document()
    button = doc.ids["opposite-pair"]
    assert button["type"] == "button" and "disabled" in button
    assert button["aria-controls"] == "text"
    assert "Control+Enter" in doc.ids["text"]["aria-keyshortcuts"]
    pair = re.search(r'const oppositePair = "([^"]+)";', doc.source).group(1)
    assert pair == " ".join(
        f"Dân số của Việt Nam năm 2019 {word} 97,5 triệu người."
        for word in ("trên", "dưới")
    )
    fill = doc.source.split("function fillExample(text) {", 1)[1].split("\n}", 1)[0]
    assert 'if (sending || !info) return;' in fill
    assert 'switchInput(false)' in fill and "request" not in fill
    switch = doc.source.split("function switchInput(toUrl) {", 1)[1].split("\n}", 1)[0]
    # Chỉ gói không kèm kho báo mới bật sẵn tra cứu trực tuyến, máy dự án vẫn tắt.
    assert '$("online").checked = onlineFirst()' in switch and 'info.news?.ready === false;' in doc.source
    assert '$("opposite-pair").onclick = () => fillExample(oppositePair);' in doc.source


def test_comparison_requires_each_model_input_and_uses_both_actual_labels():
    source = Document().source
    block = source.split("function comparison(data) {", 1)[1].split("\n}", 1)[0]
    assert 'data.input_type !== "text"' in block
    assert "if (!validPair(claim,data.model)) return;" in block
    assert "if (count<2) return null;" in block
    assert "claim.label" in block and "claim.model_label" in block
    assert "oppositePair" not in block


def test_model_list_matches_official_registry():
    from evaluation.thuc_nghiem import MODELS
    source = Document().source
    data = re.findall(r'<th scope="row"><span>(M\d\d)</span>([^<]+)</th>', source)
    assert len(data) == 10 and dict(data) == MODELS
    assert re.findall(r'<th scope="col">([^<]+)</th>', source) == [
        "Mô hình", "Accuracy", "Precision Macro", "Recall Macro", "F1 Macro", "Log Loss"]
    assert source.count("<td>—</td>" * 5) == 10


def test_h25_metrics_match_dev_result():
    import json
    result = json.loads((PAGE.parents[1] / "evaluation/ket_qua_h25.json").read_bytes())
    assert result["scope"] == "DEV_ONLY" and not result["test_opened"]
    source = Document().source
    page = {name: json.loads(re.search(rf"const {name} = (.+);", source).group(1))
            for name in ("devScores", "devDetail", "devInfo")}
    assert len(page["devScores"]) == len(page["devDetail"]) == 10
    for code, scores in page["devScores"].items():
        row = result["results"][code]
        assert scores == [row["metrics"][m] for m in result["metrics"]]
        assert page["devDetail"][code][0] == row["confusion"]
        assert sum(map(sum, row["confusion"])) == result["n"] == page["devInfo"]["n"]
    assert page["devInfo"]["best"] == result["chosen_on_dev"]
    assert "showDev(true)" in source and "showDev(false)" in source


def test_h28_metrics_match_test_result():
    import json
    result = json.loads((PAGE.parents[1] / "evaluation/ket_qua_h28.json").read_bytes())
    assert result["scope"] == "TEST"
    source = Document().source
    page = {name: json.loads(re.search(rf"const {name} = (.+);", source).group(1))
            for name in ("testScores", "testDetail", "testInfo", "devDetail")}
    assert len(page["testScores"]) == len(page["testDetail"]) == 10
    for code, scores in page["testScores"].items():
        row = result["results"][code]
        assert scores == [row["metrics"][m] for m in result["metrics"]]
        assert page["testDetail"][code][0] == row["confusion"]
        assert page["testDetail"][code][1:] == page["devDetail"][code][1:]
        assert sum(map(sum, row["confusion"])) == result["n"] == page["testInfo"]["n"]
    assert f"Kiểm tra cuối · {result['n']:,} cặp".replace(",", ".") in source
    extra = f"{100 * result['results']['M10_H27']['metrics']['f1_macro']:.2f}%".replace(".", ",")
    assert f"lượt bổ sung của M10 đạt F1 Macro {extra}" in source


def test_tracking_and_download_are_user_scoped():
    doc = Document()
    assert "hidden" in doc.ids["cancel"] and doc.ids["cancel"]["type"] == "button"
    assert "localStorage" not in doc.source and "innerHTML" not in doc.source
    assert 'sessionStorage.setItem(sessionKey, token)' in doc.source
    assert 'if (!urlMode) remember(taskId)' in doc.source
    assert 'download.onclick = () => saveReport(data)' in doc.source
    assert 'data.input_type!=="text" || data.completeness!=="FULL" || !data.counts.compared' in doc.source
    assert 'document_score' not in doc.source


def test_m04_switch_keeps_old_page_and_serves_only_selected_file(monkeypatch):
    monkeypatch.setattr("backend.app.kiem_tin.warm", lambda: None)
    import sys
    pages = []
    def capture(server):
        pages.append(getattr(server, "page", demo.PAGE))
    monkeypatch.setattr(demo.LocalServer, "serve_forever", capture)
    for extra in (["--m04"], []):
        monkeypatch.setattr(sys, "argv", ["demo.py", "--no-browser", *extra])
        demo.main()
    assert pages == [PAGE, demo.ROOT / "M03/demo.html"]
