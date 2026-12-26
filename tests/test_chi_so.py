"""S07. Tất cả đầu vào tự tạo, đối chiếu chéo với sklearn trên dữ liệu số."""
import ast
from datetime import datetime, UTC
from math import log
from pathlib import Path
import random
import sys

import pytest

from backend.app.dieu_phoi import run
from backend.app.hop_dong import AnalysisRequest, Snapshot, Scope, LABELS
from backend.app.mo_phong import FULL, PARTIAL
from evaluation.chi_so import pair_metrics, document_metrics, fingerprint


def pairs(truth,pred):
    return pair_metrics(truth.items(),pred.items(),label_order=LABELS,expected_hash=fingerprint(truth))


def test_sklearn_reference():
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support, log_loss, confusion_matrix
    rng=random.Random(20261219)
    truth={str(i):rng.choice(LABELS) for i in range(97)}
    pred={}
    for k in truth:
        x=[rng.random() for _ in range(3)]
        pred[k]=[v/sum(x) for v in x]
    pred["0"]=[0,1,0]
    actual=pairs(truth,pred)
    y=[LABELS.index(x) for x in truth.values()]
    labels=[p.index(max(p)) for p in pred.values()]
    macro=precision_recall_fscore_support(y,labels,labels=[0,1,2],average="macro",zero_division=0)
    assert actual["metrics"]==pytest.approx(dict(
        accuracy=accuracy_score(y,labels),precision_macro=macro[0],recall_macro=macro[1],
        f1_macro=macro[2],log_loss=log_loss(y,list(pred.values()),labels=[0,1,2])))
    assert actual["confusion_on_valid"]==confusion_matrix(y,labels,labels=[0,1,2]).tolist()
    assert actual["full_three_class"] and not actual["warnings"]


def test_fixed_macro_absent_and_zero():
    r=pairs({"x":"REFUTED"},{"x":[.98,.01,.01]})
    assert r["metrics"]["log_loss"]==pytest.approx(-log(.01))
    assert r["metrics"]["accuracy"]==0 and not r["full_three_class"]
    z=pairs({"x":"REFUTED"},{"x":[1,0,0]})
    assert z["metrics"]["log_loss"]==pytest.approx(-log(sys.float_info.epsilon))
    correct=pairs({"x":"REFUTED"},{"x":[0,1,0]})
    assert correct["metrics"]["f1_macro"]==pytest.approx(1/3)
    assert "NEI:ABSENT_IN_VALID_TARGETS" in correct["warnings"]


def test_q5_no_replacement():
    bad={"a":[0, .5, .5],"b":[.3,.8,-.1],"d":[1,0],"e":[1,0,.1],
         "f":[True,0,0],"g":[float("nan"),0,0],"h":[0,float("inf"),0],"i":"TIMEOUT"}
    result=pairs({c:"NEI" for c in "abcdefghi"},bad)
    assert (result["predicted"],result["n"])==(1,9)
    assert result["failures"]["c"]=="MISSING" and result["failures"]["i"]=="TIMEOUT"
    assert result["failures"]["e"]=="SUM" and set(result["metrics"].values())=={None}
    assert not result["full_three_class"]


def test_roster_guards():
    truth=[("id","NEI")]
    pin=fingerprint(dict(truth))
    for rows,pred,order in [(truth*2,[],LABELS),(truth,[("extra",None)],LABELS),
                            (truth,[("id",None)]*2,LABELS),(truth,[],LABELS[::-1]),
                            ([("id","SUPPORTED")],[],LABELS)]:
        with pytest.raises(ValueError):
            pair_metrics(rows,pred,label_order=order,expected_hash=pin)


def article(i,kind="url",content=FULL):
    req=AnalysisRequest(request_id="a"+str(i),input_type=kind,content=content)
    x=run(str(i),req,Snapshot())
    if content==PARTIAL:
        scope=Scope(**{**x.scope.model_dump(),"user_confirmed":True,
                      "confirmation_ref":"c","confirmed_at":datetime.now(UTC)})
        x=run(str(i),req,Snapshot(),confirmed=x.model_copy(update={"scope":scope}))
    return x


def test_dspr_separate_rosters_and_failures():
    roster={str(i):"URL" for i in range(20)}
    roster["t"]="TEXT"
    runs={str(i):article(i,content=FULL if i<8 else PARTIAL) for i in range(17)}
    runs["17"]="TIMEOUT"
    runs["18"]="EXTRACTION_FAILED"
    runs["t"]=article("t","text","Tỉnh A có 25 trạm.")
    pin=fingerprint(roster)
    scores=document_metrics(roster.items(),runs.items(),expected_hash=pin)
    assert scores["execution_mode"]=="MOCK"
    assert scores["URL"]["rate"]==.4 and scores["URL"]["n"]==20
    assert scores["URL"]["counts"]==dict(whole=8,partial=9,failed=2,missing=1)
    assert scores["URL"]["reasons"]["19"]==("MISSING",)
    assert scores["TEXT"]["rate"]==0 and scores["TEXT"]["counts"]=={"none":1}
    assert document_metrics([("a","URL")],[],expected_hash=fingerprint({"a":"URL"}))["TEXT"]["rate"] is None
    for bad in ({"0":runs["t"]},{"0":runs["1"],"1":runs["1"]},{"x":"ERROR"}):
        with pytest.raises(ValueError):
            document_metrics(roster.items(),bad.items(),expected_hash=pin)


def test_no_runtime_import_of_evaluation_or_training():
    root=Path(__file__).resolve().parents[1]/"backend"
    for path in root.rglob("*.py"):
        tree=ast.parse(path.read_text(encoding="utf8"))
        for node in ast.walk(tree):
            names=[]
            if isinstance(node,ast.Import):
                names=[alias.name for alias in node.names]
            if isinstance(node,ast.ImportFrom):
                names=[node.module or ""]
            assert not {n.split(".")[0] for n in names}&{"evaluation","training","experiments","benchmarks","M02","tests"}


def test_d55_offline():
    from evaluation.truy_hoi import synthetic
    out=synthetic()
    for method in ("TFIDF","BM25"):
        m=out[method]
        assert m["first_usable"]==dict(a=1,b=6,c=8,d=None)
        assert m["with_reference"]==3 and m["n"]==4
        assert m["hit_at_5"]==m["macro_recall_at_5"]==m["mrr_at_5"]==1/3
        assert m["precision_at_5"]==1/15
        assert m["extra_checked"]==5 and m["recovery_rate"]==2/3 and m["overall_gain"]==.5


def test_d55_missing_or_zero():
    from evaluation.truy_hoi import metrics,Trial
    key=("s",0,1)
    trial=Trial((key,),1,0,0,0)
    full=metrics([("x",{key})],[("x",trial)])
    assert full["recovery_rate"] is None and full["overall_gain"]==0
    assert full["precision_at_5"]==.2 and full["macro_recall_at_5"]==1
    missing=metrics([("x",{key}),("y",{key})],[("x",trial)])
    assert missing["hit_at_5"]==.5 and missing["missing"]==["y"]
    assert missing["overall_gain"] is None and missing["recovery_rate"] is None
    absent=metrics([("x",None)],[("x",trial)])
    assert absent["macro_recall_at_5"] is None and absent["hit_at_5"] is None
    with pytest.raises(ValueError):
        metrics([("x",[key,key])],[("x",trial)])
