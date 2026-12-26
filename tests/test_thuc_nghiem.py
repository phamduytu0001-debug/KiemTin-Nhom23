"""S05, S07, D216. Tất cả nhãn, dự đoán, dấu duyệt và byte checkpoint tự tạo trong tmp_path."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from backend.app.hop_dong import LABELS
from backend.app.tong_hop import pair_hash
from evaluation.chi_so import METRICS, fingerprint, pair_metrics
from evaluation.thuc_nghiem import MODELS, compare_dev, main


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode()


def save(folder, manifest):
    data = encode(manifest)
    path = folder / "manifest.json"
    path.write_bytes(data)
    return path, sha256(data).hexdigest()


def evaluate(folder, manifest):
    path, digest = save(folder, manifest)
    return compare_dev(path, expected_hash=digest)


def bundle(folder):
    (folder / "runs").mkdir()
    (folder / "checkpoints").mkdir()
    labels = dict(zip("abc", LABELS))
    pairs = {k: pair_hash("mệnh đề " + k, "đoạn " + k) for k in labels}
    return dict(protocol=dict(side="dev", task="CONTROLLED", evidence_mode="synthetic",
                              dataset_version="fixture", processed_data_hash=fingerprint("demo"),
                              split_manifest_hash=fingerprint("groups"), reference_hash=fingerprint(labels),
                              inputs_hash=fingerprint(pairs), data_gate="PASS", data_approval_ref="fixture-only"),
                reference=[dict(pair_id=k, pair_hash=pairs[k], label=v) for k, v in labels.items()],
                runs=[], approvals={}, default_model_id=None)


def trial(folder, m, model_id, *, approved=False, compare=True, change=None):
    checkpoint = b"offline-test-" + model_id.encode()
    digest = sha256(checkpoint).hexdigest()
    (folder / "checkpoints" / (digest + ".bin")).write_bytes(checkpoint)
    config = dict(preprocessing="demo", hyperparameters={"batch": 1})
    run_id = model_id + "-R" + str(len(m["runs"]))
    calibration = dict(method="softmax" if model_id >= "M07" else "native")
    if model_id == "M03":
        calibration = dict(method="platt", fit="train_group_oof", fit_manifest_hash=fingerprint("folds"))
    run = dict(model_id=model_id, architecture=MODELS[model_id], run_id=run_id, seed=42,
               protocol_hash=fingerprint(m["protocol"]), label_order=list(LABELS),
               started_at="2026-12-20T00:20:00+07:00", environment_lock_hash=fingerprint("env"),
               adapter="synthetic", config=config, config_hash=fingerprint(config),
               status="SUCCESS", checkpoint_version="test", checkpoint_sha256=digest,
               resources=dict(train_seconds=1, inference_seconds=0.03, peak_ram_bytes=20,
                              peak_vram_bytes=0, device="cpu"), calibration=calibration,
               predictions=[dict(pair_id=p["pair_id"], pair_hash=p["pair_hash"], integrity_preserved=True,
                                 value=v) for p, v in zip(m["reference"], [[.6,.3,.1],[0,.7,.3],[.55,.2,.25]])])
    if change:
        change(run)
    data = encode(run)
    pin = sha256(data).hexdigest()
    (folder / "runs" / (pin + ".json")).write_bytes(data)
    m["runs"].append(dict(model_id=model_id, run_id=run_id, compare=compare, run_sha256=pin))
    if approved:
        m["approvals"][model_id] = dict(deployment_status="APPROVED", run_sha256=pin,
                                        checkpoint_sha256=digest, approval_ref="fixture-only",
                                        calibration_review_ref="fixture-review", devices=["cpu"])
    return run


def test_no_args_never_reports_mock_results(capsys):
    assert main([]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["completed"] == 0 and result["d216"]["shortfall"] == 4
    assert len(result["models"]) == 10
    for row in result["models"]:
        assert row["status"] == "NOT_RUN" and row["metrics"] == dict.fromkeys(METRICS)


def test_registry_is_lazy_pinned_and_has_no_reference_data(tmp_path):
    from backend.app.xac_minh import ModelRegistry, Prediction
    from backend.app.kho import Database
    from backend.app.hop_dong import digest
    from backend.app.mo_phong import offline_example
    from backend.app.dieu_phoi import run_archive
    from evaluation.thuc_nghiem import deployment_catalog

    m = bundle(tmp_path)
    for mid in ("M01","M02","M03"):
        trial(tmp_path, m, mid, approved=mid != "M03")
    m["default_model_id"] = "M01"
    path, sha = save(tmp_path,m)
    catalog = deployment_catalog(path,expected_hash=sha)
    pin = digest(catalog.model_dump_json())
    assert [c.model_id for c in catalog.models] == ["M01","M02"]
    assert not any(k in catalog.model_dump_json() for k in ("predictions","pair_id","label","reference_hash"))
    store = Database(tmp_path/"test.sqlite")
    log = []
    def loader(stream, model, device):
        assert stream.read() == b"offline-test-" + model.model_id.encode() and device == "cpu"
        log.append(model.model_id)
        def infer(a,b):
            return Prediction(model.model_id, model.checkpoint_sha256, pair_hash(a,b), LABELS, (.91,.06,.03), True)
        infer.close = lambda: log.append("release")
        return infer
    loaders = {(model.model_id, model.adapter):loader for model in catalog.models}
    registry = ModelRegistry(store, tmp_path/"checkpoints",pin,loaders,"cpu")
    with pytest.raises(ValueError,match="UNAPPROVED"):
        registry.register(store,catalog,approved_sha256="0"*64)
    with pytest.raises(ValueError,match="UNAVAILABLE"):
        registry.resolve()
    registry.register(store,catalog,approved_sha256=pin)
    assert registry.resolve().model_id == "M01" and not log
    with pytest.raises(ValueError,match="UNAVAILABLE"):
        registry.resolve("M03")
    with pytest.raises(ValueError,match="UNAVAILABLE"):
        registry.resolve("../M01")
    with pytest.raises(ValueError,match="DEVICE"):
        ModelRegistry(store,tmp_path/"checkpoints",pin,loaders,"cuda").resolve()
    archive, doc = offline_example()
    first, rows = run_archive("A",archive,doc,registry=registry)
    assert first.execution_mode == "MOCK" and first.coverage.verified == 1
    assert log == ["M01"] and first.config.checkpoint_id == catalog.models[0].checkpoint_sha256
    assert [v.status for v in rows[0].verifications].count("SUCCESS") == 2
    second,_ = run_archive("B",archive,doc,registry=registry,model_id="M02")
    assert second.config.model_id == "M02" and log == ["M01","release","M02"]
    (tmp_path/"checkpoints"/(first.config.checkpoint_id+".bin")).write_bytes(b"changed")
    failed, rows = run_archive("C",archive,doc,registry=registry)
    assert failed.document_score is None and log[-1] == "release"
    assert all(v.probabilities is None for v in rows[0].verifications)
    with store.connect() as db:
        db.execute("UPDATE model_registry SET catalog='{}'")
    with pytest.raises(ValueError,match="REGISTRY_DRIFT"):
        registry.resolve()


@pytest.fixture
def device_case(tmp_path):
    """TC-S08-14–17. Chỉ nạp byte thử trong thư mục tạm, không cần CUDA."""
    from backend.app.hop_dong import digest
    from backend.app.kho import Database
    from backend.app.xac_minh import Catalog, GPUOutOfMemory, ModelRegistry, Prediction
    from evaluation.thuc_nghiem import deployment_catalog

    manifest = bundle(tmp_path)
    trial(tmp_path, manifest, "M09", approved=True)
    manifest["default_model_id"] = "M09"
    manifest["approvals"]["M09"]["devices"] = ["cuda:0", "cpu"]
    path, pin = save(tmp_path, manifest)
    catalog = deployment_catalog(path, expected_hash=pin)
    assert "cpu_fallback" not in catalog.model_dump_json()
    m, = catalog.models
    checkpoint = tmp_path/"checkpoints"/(m.checkpoint_sha256+".bin")
    approval = dict(model_id=m.model_id, adapter=m.adapter, checkpoint_sha256=m.checkpoint_sha256,
                    gpu_device="cuda:0", cpu_smoke_status="PASS", gpu_smoke_status="PASS",
                    cpu_smoke_sha256=digest("smoke-cpu"), gpu_smoke_sha256=digest("smoke-gpu"),
                    approval_ref="synthetic-only")
    store = Database(tmp_path/"usage.sqlite")
    log = []

    def registry(*, permit=True, error="inference", device="cuda:0", cpu_error=None):
        data = catalog.model_dump()
        if permit:
            data["models"][0]["cpu_fallback"] = approval
        trusted = Catalog.model_validate(data)
        fingerprint = digest(trusted.model_dump_json())
        ModelRegistry.register(store, trusted, approved_sha256=fingerprint)

        def loader(stream, model, actual):
            assert stream.read() == b"offline-test-M09"
            assert model.checkpoint_sha256 == m.checkpoint_sha256 and model.adapter == m.adapter
            log.append(("load", actual))
            if actual != "cpu" and error == "load":
                raise GPUOutOfMemory("private")

            def infer(one, two):
                log.append(("predict", actual))
                if actual != "cpu":
                    if error == "inference":
                        raise GPUOutOfMemory("private")
                    if error == "other":
                        raise RuntimeError("GPU out of memory: private")
                    if error == "drift":
                        checkpoint.write_bytes(b"changed-after-load")
                        raise GPUOutOfMemory("private")
                if actual == "cpu" and cpu_error == "oom":
                    raise MemoryError("private")
                reported = "cuda:1" if cpu_error == "device" else actual
                return Prediction(m.model_id, m.checkpoint_sha256, pair_hash(one,two),
                                  LABELS, (.9,.05,.05), True, device=reported)
            infer.close = lambda: log.append(("close", actual))
            return infer

        return ModelRegistry(store,checkpoint.parent,fingerprint,{(m.model_id,m.adapter):loader},device)

    return registry, approval, checkpoint, log


def _exercise(registry):
    from backend.app.dieu_phoi import run_archive
    from backend.app.mo_phong import offline_example
    archive, doc = offline_example()
    report, (row,) = run_archive("A",archive,doc,registry=registry)
    assert report.execution_mode == "MOCK" and report.config.model_id == "M09"
    assert all(v.device is None and v.fallback_from is None and v.probabilities is None
               for v in row.verifications if v.status == "SKIPPED")
    return report, [v for v in row.verifications if v.status != "SKIPPED"]


@pytest.mark.parametrize("stage", ["load","inference"])
def test_cpu_fallback_bound_to_model_and_job(device_case, stage):
    from backend.app.hop_dong import Verification
    registry, _, checkpoint, log = device_case
    worker = registry(error=stage)
    report, rows = _exercise(worker)
    assert len(rows) == 2 and report.coverage.verified == 1
    assert [x for x in log if x[0] == "load"] == [("load","cuda:0"),("load","cpu")]
    if stage == "inference":
        assert log.index(("close","cuda:0")) < log.index(("load","cpu"))
    for item in rows:
        assert item.status == "SUCCESS" and item.device == "cpu" and item.fallback_from == "cuda:0"
        assert item.model_id == "M09" and item.checkpoint_id == checkpoint.stem
        assert "Thời gian" in item.reason and "private" not in item.reason
        assert Verification.model_validate_json(item.model_dump_json()) == item
        with pytest.raises(ValueError):
            Verification.model_validate(dict(item, device="cuda:1"))
    # Chính sách chuyển chỉ có hiệu lực trong lượt đang chạy.
    assert worker.device == "cuda:0"
    _exercise(worker)
    assert log.count(("load","cuda:0")) == 2


@pytest.mark.parametrize("permit", [True, False], ids=["approved", "no-permission"])
def test_replay_queue_gpu_oom_and_reload(tmp_path, device_case, permit):
    from dataclasses import replace
    from backend.app.kho import Database
    from backend.app.tac_vu import Queue
    from backend.app.xac_minh import ModelRegistry
    from test_phat_lai import fixture, tick

    registry, _, checkpoint, log = device_case
    models = registry(permit=permit, error="inference")
    store, replay, request = fixture(tmp_path, registry=models)
    queue = Queue(store, replay=replay)
    aid = queue.submit(request)["analysis_id"]
    tick(store, replay)
    state = queue.get(aid)
    assert state["status"] == ("COMPLETED_WITH_WARNING" if permit else "PARTIAL_RESULT")
    assert state["warnings"].count("CPU_FALLBACK_LATENCY") == int(permit)
    expected = [("load", "cuda:0"), ("predict", "cuda:0"), ("close", "cuda:0")]
    if permit:
        expected.extend([("load", "cpu"), ("predict", "cpu")])
    assert log == expected
    result = queue.report(aid)
    assert result["execution_mode"] == "REPLAY" and result["network_calls"] == 0
    report = result["report"]
    trace, = result["traces"]
    item, = trace["verifications"]
    assert item["model_id"] == report["config"]["model_id"] == "M09"
    assert item["checkpoint_id"] == report["config"]["checkpoint_id"] == checkpoint.stem
    if permit:
        assert item["status"] == "SUCCESS" and item["label"] == "SUPPORTED"
        assert item["device"] == "cpu" and item["fallback_from"] == "cuda:0"
        assert report["coverage"]["verified"] == 1
    else:
        assert item["status"] == "FAILED" and item["reason"] == "GPU_OUT_OF_MEMORY"
        assert item["device"] == "cuda:0" and "fallback_from" not in item
        assert item["probabilities"] is item["label"] is item["confidence"] is None
        assert report["coverage"]["verified"] == 0
        assert report["document_score"] is report["assessed_content_score"] is None

    # Đọc lại từ SQLite với registry mới, không dùng mô hình còn trong bộ nhớ.
    fresh = ModelRegistry(Database(models.store.path), models.folder, models.pin, models.loaders, models.device)
    loaded = Queue(Database(store.path), replay=replace(replay, registry=fresh))
    assert loaded.get(aid) == state
    assert loaded.report(aid) == result
    assert log == expected


@pytest.mark.parametrize("mode,expected", [
    ({"permit": False}, "GPU_OUT_OF_MEMORY"),
    ({"error": "other"}, "MODEL_OR_INPUT_ERROR"),
    ({"error": "drift"}, "CHECKPOINT_DRIFT"),
    ({"cpu_error": "oom"}, "HOST_OUT_OF_MEMORY"),
    ({"cpu_error": "device"}, "DEVICE_MISMATCH"),
])
def test_no_substitute_model_no_fake_nei(device_case, mode, expected):
    registry, _, _, log = device_case
    report, rows = _exercise(registry(**mode))
    assert report.document_score is None and report.coverage.verified == 0
    assert len(rows) == 2 and all(v.status == "FAILED" and v.probabilities is None
                                  and v.reason == expected for v in rows)
    assert ("load","cpu") not in log or "cpu_error" in mode
    if mode.get("error") != "other":
        assert log.count(("predict","cuda:0")) == 1


@pytest.mark.parametrize("change", [
    {"model_id":"M01"}, {"checkpoint_sha256":"0"*64}, {"adapter":"new"},
    {"gpu_device":"cuda:1"}, {"cpu_smoke_status":"BLOCKED"}, {"gpu_smoke_status":"NOT_RUN"},
    {"approval_ref":""}, {"cpu_smoke_sha256":None},
])
def test_reject_cpu_policy_before_any_loading(device_case, change):
    registry, approval, _, log = device_case
    approval.update(change)
    with pytest.raises(ValueError):
        registry()
    assert not log


def test_missing_checkpoint_and_invalid_device_never_fall_back(device_case):
    registry, _, checkpoint, log = device_case
    with pytest.raises(ValueError,match="DEVICE"):
        registry(device="cuda:7").resolve()
    checkpoint.rename(checkpoint.with_suffix(".unavailable"))
    report, rows = _exercise(registry())
    assert report.document_score is None and not log
    assert all(v.reason == "MISSING_CHECKPOINT" and v.probabilities is None for v in rows)


def test_verified_gpu_keeps_device_and_rejects_adapter_drift(device_case):
    registry, _, _, log = device_case
    worker = registry(error=None)
    _, rows = _exercise(worker)
    assert len(rows) == 2 and all(v.status == "SUCCESS" and v.device == "cuda:0"
                                  and v.fallback_from is None for v in rows)
    model = worker.resolve()
    predict = worker.predictor(model)
    worker.loaders[model.model_id, model.adapter] = lambda *args: pytest.fail("Đổi adapter")
    with pytest.raises(ValueError, match="MODEL_DRIFT"):
        predict("a","b")
    assert log.count(("load","cuda:0")) == 1 and ("load","cpu") not in log


def test_ten_dev_same_five_metrics_independent_registry(tmp_path, capsys):
    m = bundle(tmp_path)
    ids = list(MODELS)
    for mid in reversed(ids):
        run = trial(tmp_path, m, mid, approved=mid in ids[:4])
    m["default_model_id"] = ids[0]
    path, digest = save(tmp_path, m)
    assert main(["--manifest", str(path), "--sha256", digest.upper()]) == 0
    result = json.loads(capsys.readouterr().out)
    expected = pair_metrics([(p["pair_id"], p["label"]) for p in m["reference"]],
                            [(p["pair_id"], p["value"]) for p in run["predictions"]],
                            label_order=LABELS, expected_hash=m["protocol"]["reference_hash"])
    assert result["completed"] == len(result["attempts"]) == 10
    assert result["d216"]["eligible"] == ids[:4] and result["d216"]["default_eligible"]
    assert result["d216"]["selection_covered"]
    assert result["d216"]["shortfall"] == 0 and result["models"][4]["deployment"] == "NO_APPROVAL"
    assert result["manifest_sha256"] == digest and result["n"] == 3
    for mid, row in zip(ids, result["models"], strict=True):
        assert row["model_id"] == mid and row["metrics"] == expected["metrics"]
        assert row["metrics"]["accuracy"] == 2 / 3 and tuple(row["metrics"]) == METRICS
    record = result["attempts"][-1]
    assert record["evaluation"]["confusion_on_valid"] == expected["confusion_on_valid"]
    assert record["evaluation"]["per_class_on_valid"]["SUPPORTED"]["precision"] == .5
    assert record["config_hash"] == run["config_hash"] and record["checkpoint_bytes"] > 0


def test_chosen_run_is_not_replaced_by_retry(tmp_path, capsys):
    m = bundle(tmp_path)
    trial(tmp_path, m, "M01", change=lambda r: r.update(status="FAILED", error="OUT_OF_MEMORY",
          predictions=[], checkpoint_sha256=None, checkpoint_version=None))
    trial(tmp_path, m, "M01", approved=True, compare=False)
    path, digest = save(tmp_path, m)
    assert main(["--manifest", str(path), "--sha256", digest]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["completed"] == 0 and result["d216"]["eligible"] == []
    assert result["models"][0]["reason"] == "OUT_OF_MEMORY"
    assert result["attempts"][1]["status"] == "COMPLETE_DEV"
    m["runs"][1]["compare"] = True
    with pytest.raises(ValueError, match="DUPLICATE"):
        evaluate(tmp_path, m)


@pytest.mark.parametrize("change,reason", [
    (lambda r: r.update(architecture="PhoBERT-base"), "RUN_IDENTITY_MISMATCH"),
    (lambda r: r.update(run_id="other"), "RUN_IDENTITY_MISMATCH"),
    (lambda r: r["config"].update(batch=99), "CONFIG_MISMATCH"),
    (lambda r: r.update(protocol_hash=fingerprint("other")), "PROTOCOL_MISMATCH"),
    (lambda r: r.update(label_order=list(reversed(LABELS))), "CLASS_ORDER"),
    (lambda r: r["predictions"][0].update(pair_hash=fingerprint("other")), "PAIR_MISMATCH"),
    (lambda r: r["predictions"].append(r["predictions"][0]), "INVALID_OR_DUPLICATE_ID"),
    (lambda r: r.update(calibration=dict(method="native")), "CALIBRATION_REQUIRED"),
    (lambda r: r.update(calibration=dict(method="platt")), "CALIBRATION_REQUIRED"),
    (lambda r: r["calibration"].update(fit="test"), "INVALID_RUN"),
    (lambda r: r.update(checkpoint_version=None), "INCOMPLETE_METADATA"),
    (lambda r: r.update(checkpoint_sha256="../x"), "INVALID_RUN"),
    (lambda r: r.update(side="test"), "INVALID_RUN"),
])
def test_one_invalid_run_does_not_mask_the_others(tmp_path, change, reason):
    m = bundle(tmp_path)
    trial(tmp_path, m, "M03", approved=True, change=change)
    trial(tmp_path, m, "M01")
    m["default_model_id"] = "M03"
    result = evaluate(tmp_path, m)
    assert result["completed"] == 1 and result["models"][0]["status"] == "COMPLETE_DEV"
    assert not result["d216"]["default_eligible"]
    row = result["models"][2]
    assert row["reason"] == reason and row["metrics"] == dict.fromkeys(METRICS)


def test_q5_invalid_partial_and_lost_input_remain_in_denominator(tmp_path):
    def change(run):
        a, b, c = run["predictions"]
        a["value"] = [0, True, 0]
        b["integrity_preserved"] = False
        run["predictions"].remove(c)

    m = bundle(tmp_path)
    trial(tmp_path, m, "M01", change=change)
    trial(tmp_path, m, "M02", change=lambda r: r["predictions"][0].update(value="TIMEOUT"))
    result = evaluate(tmp_path, m)
    a, b = [r["evaluation"] for r in result["attempts"]]
    assert a["failures"] == {"a":"RANGE_OR_NONFINITE", "b":"INPUT_INTEGRITY_LOST", "c":"MISSING"}
    assert a["coverage"] == 0 and b["coverage"] == 2/3 and a["n"] == b["n"] == 3
    assert b["failures"] == {"a":"TIMEOUT"} and b["metrics"] == dict.fromkeys(METRICS)
    assert result["completed"] == 0


def test_reference_pin_duplicate_runs_and_dev_only(tmp_path):
    m = bundle(tmp_path)
    trial(tmp_path, m, "M01")
    path, digest = save(tmp_path, m)
    with pytest.raises(ValueError, match="MANIFEST_HASH_MISMATCH"):
        compare_dev(path, expected_hash="0"*64)
    path.write_text('{"side":"dev","side":"test"}', encoding="utf8")
    with pytest.raises(ValueError, match="INVALID_MANIFEST"):
        compare_dev(path, expected_hash=sha256(path.read_bytes()).hexdigest())
    for change in [lambda x: x["protocol"].update(side="test"),
                   lambda x: x["protocol"].update(data_gate="NEED_REMEDIATION"),
                   lambda x: x["reference"][0].update(label="NEI"),
                   lambda x: x["reference"][0].update(pair_hash=fingerprint("other")),
                   lambda x: x["runs"].append(x["runs"][0]),
                   lambda x: x["runs"][0].update(model_id="M11")]:
        invalid = deepcopy(m)
        change(invalid)
        with pytest.raises(ValueError):
            evaluate(tmp_path, invalid)
    m["protocol"]["split_manifest_hash"] = fingerprint("changed")
    assert evaluate(tmp_path, m)["attempts"][0]["reason"] == "PROTOCOL_MISMATCH"


def test_damaged_files_stale_approvals_and_no_default_substitution(tmp_path):
    m = bundle(tmp_path)
    runs = [trial(tmp_path, m, mid, approved=True) for mid in list(MODELS)[:5]]
    (tmp_path / "runs" / (m["runs"][0]["run_sha256"] + ".json")).write_bytes(b"bad")
    (tmp_path / "checkpoints" / (runs[1]["checkpoint_sha256"] + ".bin")).write_bytes(b"bad")
    (tmp_path / "checkpoints" / (runs[2]["checkpoint_sha256"] + ".bin")).rename(tmp_path / "other.bin")
    m["approvals"]["M04"]["run_sha256"] = fingerprint("stale")
    m["default_model_id"] = "M04"
    result = evaluate(tmp_path, m)
    assert result["completed"] == 2
    assert [r["reason"] for r in result["models"][:3]] == [
        "RUN_HASH_MISMATCH", "CHECKPOINT_HASH_MISMATCH", "MISSING_OR_REDIRECTED_CHECKPOINTS"]
    assert result["d216"]["eligible"] == ["M05"] and not result["d216"]["default_eligible"]
    assert result["d216"]["shortfall"] == 3 and result["models"][3]["deployment"] == "APPROVAL_MISMATCH"


def test_absent_true_class_excludes_model_from_complete_table(tmp_path):
    m = bundle(tmp_path)
    m["reference"].pop()
    m["protocol"].update(reference_hash=fingerprint({"a":"SUPPORTED","b":"REFUTED"}),
                         inputs_hash=fingerprint({p["pair_id"]: p["pair_hash"] for p in m["reference"]}))
    trial(tmp_path, m, "M01", approved=True)
    result = evaluate(tmp_path, m)
    assert result["models"][0]["reason"] == "MISSING_CLASS"
    assert result["models"][0]["metrics"] == dict.fromkeys(METRICS)
    assert result["d216"]["shortfall"] == 4


def test_same_checkpoint_under_two_models_is_not_counted_twice(tmp_path):
    m = bundle(tmp_path)
    one = trial(tmp_path, m, "M01", approved=True)
    digest = one["checkpoint_sha256"]
    trial(tmp_path, m, "M02", approved=True, change=lambda r: r.update(checkpoint_sha256=digest))
    m["approvals"]["M02"]["checkpoint_sha256"] = digest
    result = evaluate(tmp_path, m)
    assert result["completed"] == 0 and result["d216"]["shortfall"] == 4
    assert [row["reason"] for row in result["models"][:2]] == ["SHARED_CHECKPOINT"] * 2


def test_four_approvals_do_not_supply_a_missing_default(tmp_path):
    m = bundle(tmp_path)
    for mid in list(MODELS)[:4]:
        trial(tmp_path, m, mid, approved=True)
    trial(tmp_path, m, "M05", approved=True, compare=False)
    result = evaluate(tmp_path, m)
    assert result["completed"] == 4 and result["models"][4]["reason"] == "NO_SELECTED_RUN"
    assert result["d216"]["shortfall"] == 0 and not result["d216"]["selection_covered"]
    assert result["d216"]["default_model_id"] is None
