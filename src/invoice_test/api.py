"""Local-only API and static review desk."""

import json
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .domain import ImportedCase, Receipt
from .store import Conflict, Store

ROOT = Path(__file__).resolve().parents[2]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_hash: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    action: Literal["APPROVE", "HOLD", "ESCALATE", "VOID"]
    reviewer: Annotated[str, Field(min_length=1, max_length=80)]
    rationale: Annotated[str, Field(min_length=1, max_length=1000)]
    explanation_id: str | None = None


class EvidenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_hash: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    receipt: Receipt


def create_app(database: Path | None = None, seed: bool = True) -> FastAPI:
    store = Store(database or ROOT / "runtime" / "review.duckdb")
    if seed and not store.list_cases():
        from .scenarios import demo_cases

        for case in demo_cases():
            store.import_case(case)
    app = FastAPI(title="Invoice Approval Test", version="0.1.0")
    app.state.store = store
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def local_boundaries(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin and origin != expected:
                return JSONResponse({"detail": "Cross-origin writes are not allowed."}, status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Cross-site writes are not allowed."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        return response

    @app.exception_handler(Conflict)
    async def conflict_handler(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(KeyError)
    async def missing_handler(request, exc):
        return JSONResponse({"detail": "Case not found."}, status_code=404)

    @app.exception_handler(ValueError)
    async def value_handler(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "policy": "receipt-backed-v1"}

    @app.get("/api/cases")
    def cases():
        return store.list_cases()

    @app.get("/api/cases/{case_id}")
    def case(case_id: str):
        return {**store.snapshot(case_id), "history": store.history(case_id)}

    @app.post("/api/cases")
    def import_case(case: ImportedCase):
        return {"created": store.import_case(case), "case_id": case.id}

    @app.post("/api/cases/{case_id}/decisions")
    def decide(case_id: str, decision: Decision):
        return store.decide(case_id, decision.snapshot_hash, decision.action, decision.reviewer,
                            decision.rationale, decision.explanation_id)

    @app.post("/api/cases/{case_id}/receipts")
    def receipt(case_id: str, update: EvidenceUpdate):
        store.add_receipt(case_id, update.receipt, update.snapshot_hash)
        return store.snapshot(case_id)

    @app.get("/api/cases/{case_id}/export")
    def export(case_id: str):
        return JSONResponse({**store.snapshot(case_id), "history": store.history(case_id)}, headers={
            "Content-Disposition": 'attachment; filename="invoice-review.json"'})

    @app.get("/api/evaluation")
    def evaluation():
        path = ROOT / "reports" / "evaluation.json"
        if not path.exists():
            raise HTTPException(404, "Run the offline evaluation to create the report.")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/")
    def index():
        return FileResponse(ROOT / "web" / "index.html")

    app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
    return app
