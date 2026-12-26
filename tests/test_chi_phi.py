"""Chỉ thử con số giả định, không có API ngoài."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from backend.app.hop_dong import AnalysisRequest
from backend.app.kho import Budget, Database, Fault, totals
from backend.app.tac_vu import Queue
from backend.app.worker import Worker

PROVIDER="MOCK_SEARCH"


@pytest.fixture
def running(tmp_path):
    store=Database(tmp_path/"ledger.sqlite")
    aid=Queue(store).submit(AnalysisRequest(input_type="text",content="Bài thử.",request_id="test"))["analysis_id"]
    with Worker(store).session() as worker:
        worker.claim()
        yield store,aid,Budget(store,approved_vnd=100)


def costs(store):
    with store.connect(False) as db:
        return totals(db)


def test_lock_funding(running):
    store,aid,budget=running
    for limit in (-1,300000,True,10.5):
        with pytest.raises(ValueError):
            Budget(store,approved_vnd=limit)
    with pytest.raises(Fault,match="DISABLED"):
        Budget(store).reserve(aid,PROVIDER,1)
    with pytest.raises(Fault,match="DISABLED"):
        budget.reserve(aid,"Tavily",10)
    for value in (0, -1, True, 3.5, 101):
        with pytest.raises(Fault):
            budget.reserve(aid,PROVIDER,value)
    assert costs(store)==(0,0)


def test_atomic_reservations(running):
    store,aid,budget=running
    def reserve(_):
        try:
            return budget.reserve(aid,PROVIDER,51)
        except Fault as exc:
            assert exc.code=="BUDGET_EXCEEDED"
            return None
    with ThreadPoolExecutor(6) as pool:
        assert sum(bool(uid) for uid in pool.map(reserve,range(6)))==1
    assert costs(store)==(0,51)


def test_settle_once_and_retry(running):
    store,aid,budget=running
    one=budget.reserve(aid,PROVIDER,80)
    budget.reconcile(one,80,"BILL1")
    two=budget.reserve(aid,PROVIDER,12)
    budget.pending(two)
    with pytest.raises(Fault,match="EXCEEDED"):
        budget.reserve(aid,PROVIDER,9,parent=two)
    assert costs(store)==(80,12)
    three=budget.reserve(aid,PROVIDER,8,parent=two)
    budget.pending(three)
    assert costs(store)==(80,20)
    budget.reconcile(two,10,"BILL2")
    budget.reconcile(three,0,"VOID3")
    assert costs(store)==(90,0)
    with pytest.raises(Fault):
        budget.reconcile(two,0,"VOID2")
    for parent in (two,three,"other"):
        with pytest.raises(Fault,match="INVALID_RETRY"):
            budget.reserve(aid,PROVIDER,1,parent=parent)


def test_cancel_does_not_release(running):
    store,aid,budget=running
    uid=budget.reserve(aid,PROVIDER,60)
    Queue(store).cancel(aid)
    with pytest.raises(Fault,match="INACTIVE"):
        budget.reserve(aid,PROVIDER,1)
    with pytest.raises(Fault,match="EVIDENCE_REQUIRED"):
        budget.reconcile(uid,0," ")
    assert costs(store)==(0,60)


def test_request_cap_counts_retries(running):
    store,aid,budget=running
    for _ in range(5):
        first=budget.reserve(aid,PROVIDER,1)
        budget.pending(first)
        budget.reserve(aid,PROVIDER,1,parent=first)
    with pytest.raises(Fault,match="REQUEST_LIMIT"):
        budget.reserve(aid,PROVIDER,1)
    assert costs(store)==(0,10)
