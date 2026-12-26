"""H-27. Quy tắc chọn cấu hình và chốt chặn, không cần GPU hay dữ liệu thật."""
import json
from types import SimpleNamespace

import pytest

from evaluation import xlmr_h27 as x


def put(folder, name, f1, pin="pin"):
    (folder / f"do-{name}.json").write_text(json.dumps(dict(protocol_sha256=pin, history=[dict(f1_macro=f1)])))


def test_first_passing_config_wins_and_original_is_never_eligible(tmp_path, monkeypatch):
    monkeypatch.setattr(x, "WORK", tmp_path)
    monkeypatch.setattr(x, "locked", lambda: "pin")
    put(tmp_path, "GOC", .9)
    with pytest.raises(ValueError, match="EXPLORE_A_FIRST"):
        x.chosen()
    put(tmp_path, "A", .6)
    assert x.chosen() == "A"
    put(tmp_path, "A", .2)
    put(tmp_path, "B", .7)
    assert x.chosen() == "B"
    put(tmp_path, "B", .49)
    with pytest.raises(ValueError, match="NO_CONFIG_PASSED"):
        x.chosen()
    put(tmp_path, "A", .6, "khác")
    with pytest.raises(ValueError, match="PROTOCOL_CHANGED"):
        x.chosen()


def test_holdout_keeps_whole_groups_apart():
    rows = [SimpleNamespace(group_id=f"g{i // 5}") for i in range(3000)]
    train, held = x.split(rows)
    assert len(held) == x.HOLDOUT and not {p.group_id for p in train} & {p.group_id for p in held}


def test_protocol_matches_lock():
    x.locked()
    assert json.loads(x.LOCK.read_bytes())["test"] == "Không đọc"
