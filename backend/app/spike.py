"""Spike-only additions for the desktop runtime comparison (#32). Installed only when TRINETRA_SPIKE=true."""

import json
import os
import time
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.api.contract import Page, page_params, set_total
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.db.models import CanonicalRecord
from backend.app.services.overview import _count, _record_filter, evidence_records

SHELL_ORIGINS = [
    "tauri://localhost", "http://tauri.localhost",
    "trinetra-app://localhost", "http://trinetra-app.localhost",
    "app://trinetra",
]
DEV_ORIGIN = "http://localhost:3000"
MAX_REPORT_BYTES = 64 * 1024


class SpikeReport(BaseModel):
    kind: Literal["perf", "probe", "secrets"]
    run_id: str
    payload: dict


def _flag(name: str) -> bool:
    return os.getenv(name, "false").lower() == "true"


def install_spike(app: FastAPI) -> None:
    from backend.app.main import current_user  # deferred: main imports this module

    origins = SHELL_ORIGINS + ([DEV_ORIGIN] if _flag("TRINETRA_SPIKE_DEV") else [])
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"], allow_credentials=False,
    )
    router = APIRouter(prefix=settings.api_v1_prefix + "/spike")

    @router.get("/evidence-records")
    def spike_evidence_records(response: Response, page: Page = Depends(page_params),
                               db: Session = Depends(get_db), user=Depends(current_user)):
        set_total(response, _count(db, CanonicalRecord, *_record_filter(user)))
        return evidence_records(db, user, limit=page.limit, offset=page.offset)

    @router.post("/report", status_code=204)
    async def spike_report(request: Request):
        path = os.getenv("SPIKE_REPORT_PATH")
        if not path:
            raise HTTPException(503, "SPIKE_REPORT_PATH is not set")
        # Only JSON: any other type is a CORS "simple" request a cross-site page can send without a preflight (#121).
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise HTTPException(415, "Content-Type must be application/json")
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > MAX_REPORT_BYTES:
            raise HTTPException(413, "Report too large")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_REPORT_BYTES:
                raise HTTPException(413, "Report too large")
        try:
            report = SpikeReport.model_validate_json(bytes(body))
        except ValueError as exc:
            raise HTTPException(422, "Invalid report body") from exc
        line = json.dumps({**report.model_dump(), "received_at_ms": int(time.time() * 1000)}, separators=(",", ":"))
        with open(path, "a", encoding="utf-8") as sink:
            sink.write(line + "\n")

    app.include_router(router)
