"""API v1 ngoại tuyến. Không nhận nhãn, tệp, checkpoint, bí mật hoặc hạn mức từ client."""
import sqlite3

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field

from .hop_dong import AnalysisRequest, Contract, Snapshot
from .kho import Database, Fault
from .tac_vu import Queue


class Confirmation(Contract):
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    accept_limited_scope: bool


def create_app(store: Database, *, replay=None):
    mode = "REPLAY" if replay else "MOCK"
    app = FastAPI(title="DATTNT V2 · "+mode, docs_url=None,redoc_url=None,openapi_url=None)
    queue = Queue(store, replay=replay)

    @app.exception_handler(Fault)
    async def on_error(_, exc):
        return JSONResponse({"error_code":exc.code}, status_code=exc.http)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return JSONResponse({"error_code":"INVALID_INPUT"}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def storage(_, exc):
        return JSONResponse({"error_code":"STORAGE_UNAVAILABLE"}, status_code=503)

    @app.post("/api/v1/analyses", status_code=202)
    def submit(req: AnalysisRequest):
        return queue.submit(req)

    @app.get("/api/v1/analyses/{aid}")
    def get(aid: str):
        return queue.get(aid)

    @app.get("/api/v1/analyses/{aid}/report")
    def report(aid: str):
        return queue.report(aid)

    @app.post("/api/v1/analyses/{aid}/cancel")
    def cancel(aid: str):
        return queue.cancel(aid)

    @app.post("/api/v1/analyses/{aid}/confirm", status_code=202)
    def confirm(aid: str, confirmation: Confirmation):
        if not confirmation.accept_limited_scope:
            raise Fault("NOT_CONFIRMED",422)
        return queue.confirm(aid,confirmation.token)

    @app.get("/api/v1/models")
    def models():
        if replay is not None:
            available, default = [], None
            if replay.registry is not None:
                for i in range(1,11):
                    try:
                        item = replay.registry.resolve(f"M{i:02d}")
                    except ValueError:
                        continue
                    available.append(dict(model_id=item.model_id, architecture=item.architecture))
                    if item.is_default:
                        default = item.model_id
            return dict(models=available, default_model_id=default, execution_mode=mode)
        return {"models":[], "default_model_id":None,"execution_mode":"MOCK",
                "simulation_id":Snapshot().model_id}

    @app.get("/api/v1/health")
    def health():
        with store.connect(False) as db:
            db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone()
        return {"storage":"OK","execution_mode":mode,"live_enabled":False}

    return app
