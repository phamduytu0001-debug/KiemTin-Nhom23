"""S07 §17, §28 và Q4–Q5. Công cụ ngoại tuyến, không phụ thuộc dữ liệu hoặc đường dẫn."""
from collections import Counter
from hashlib import sha256
from math import fsum, log, isfinite
from sys import float_info
import json

from backend.app.hop_dong import LABELS

EPS = float_info.epsilon
METRICS = ("accuracy","precision_macro","recall_macro","f1_macro","log_loss")


def index(rows):
    out={}
    for key, value in rows:
        if not isinstance(key,str) or not key.strip() or key in out:
            raise ValueError("INVALID_OR_DUPLICATE_ID")
        out[key]=value
    return out


def fingerprint(roster):
    text=json.dumps(roster,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    return sha256(text.encode()).hexdigest()


def division(x,n):
    return x/n if n else None


def error(p):
    if not isinstance(p,(tuple,list)) or len(p)!=3:
        return "SHAPE"
    if any(type(v) not in (int,float) or not 0<=v<=1 or not isfinite(v) for v in p):
        return "RANGE_OR_NONFINITE"
    if abs(fsum(p)-1)>=1e-6:
        return "SUM"


def pair_metrics(reference, predictions, *, label_order, expected_hash):
    """reference là các (id, nhãn chuẩn). predictions là các (id, xác suất hoặc mã lỗi)."""
    truth=index(reference)
    pred=index(predictions)
    if (not truth or fingerprint(truth)!=expected_hash or not set(truth.values())<=set(LABELS)
            or not pred.keys()<=truth.keys()):
        raise ValueError("REFERENCE_MISMATCH")
    if tuple(label_order)!=LABELS:
        raise ValueError("CLASS_ORDER")
    failures={}
    confusion=[[0]*3 for _ in LABELS]
    losses=[]
    for key, target in truth.items():
        if key not in pred:
            failures[key]="MISSING"
            continue
        p=pred[key]
        if isinstance(p,str) and p.strip():
            failures[key]=p
            continue
        invalid=error(p)
        if invalid:
            failures[key]=invalid
            continue
        i=LABELS.index(target)
        j=p.index(max(p))
        confusion[i][j]+=1
        losses.append(-log(max(EPS,min(1-EPS,float(p[i])))))
    n,m=len(truth),len(losses)
    warnings=[]
    per_class={}
    for i,name in enumerate(LABELS):
        tp=confusion[i][i]
        true=sum(confusion[i])
        guessed=sum(row[i] for row in confusion)
        if not true:
            warnings.append(name+":ABSENT_IN_VALID_TARGETS")
        if not guessed:
            warnings.append(name+":NO_PREDICTED_POSITIVE")
        per_class[name]=dict(support=true,predicted=guessed,precision=tp/guessed if guessed else 0.,
            recall=tp/true if true else 0.,f1=2*tp/(true+guessed) if true+guessed else 0.)
    if failures:
        warnings.append("INCOMPLETE_RUN")
    complete=not failures
    metrics={metric:None for metric in METRICS}
    if complete:
        metrics["accuracy"]=sum(confusion[i][i] for i in range(3))/n
        for key in ("precision","recall","f1"):
            metrics[key+"_macro"]=fsum(item[key] for item in per_class.values())/3
        metrics["log_loss"]=fsum(losses)/n
    return dict(n=n,predicted=m,coverage=m/n,failures=failures,reference_hash=expected_hash,
                labels=LABELS,epsilon=EPS,metrics=metrics,confusion_on_valid=confusion,
                per_class_on_valid=per_class,warnings=warnings,
                full_three_class=complete and set(truth.values())==set(LABELS))


def document_metrics(reference,observed,*,expected_hash):
    """Danh sách (ID, URL/TEXT) cố định. observed chứa gói báo cáo truy xuất được hoặc mã lỗi."""
    roster=index(reference)
    runs=index(observed)
    if (not roster or fingerprint(roster)!=expected_hash or not set(roster.values())<={"URL","TEXT"}
            or not runs.keys()<=roster.keys()):
        raise ValueError("ROSTER_MISMATCH")
    output={"reference_hash":expected_hash,"execution_mode":None}
    config=None
    seen=set()
    for kind in ("URL","TEXT"):
        counts=Counter()
        reasons={}
        for key,mode in roster.items():
            if kind!=mode:
                continue
            r=runs.get(key)
            if key not in runs:
                counts["missing"]+=1
                reasons[key]=("MISSING",)
            elif isinstance(r,str) and r.strip():
                counts["failed"]+=1
                reasons[key]=(r,)
            elif not hasattr(r,"audit") or r.document.input_type.upper()!=kind or r.report.analysis_id in seen:
                raise ValueError("INVALID_OR_DUPLICATE_REPORT")
            else:
                r=r.audit().report
                if config is not None and r.config!=config:
                    raise ValueError("MIXED_CONFIG")
                config=r.config
                output["execution_mode"]=r.execution_mode
                seen.add(r.analysis_id)
                if r.document_score is not None:
                    if (r.scope.extraction_completeness!="FULL" or r.unavailable_reasons
                            or r.document_score!=r.assessed_content_score):
                        raise ValueError("INCONSISTENT_SCORE")
                    counts["whole"]+=1
                else:
                    counts["none" if r.assessed_content_score is None else "partial"]+=1
                    reasons[key]=r.unavailable_reasons or (r.verdict,)
        n=counts.total()
        output[kind]=dict(n=n,available=counts["whole"],rate=division(counts["whole"],n),
                          counts=dict(counts),reasons=reasons)
    return output
