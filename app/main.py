"""Public evidence-only OpsLens portfolio, synthetic fixture only."""
from __future__ import annotations
from collections import deque
from time import monotonic
from contextlib import asynccontextmanager
import re
from threading import Lock
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4
import logging
import os
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from app.triage import TriageEngine,TOOL_ALLOWLIST
from app.model_files import ROOT

STATIC=ROOT/"app"/"static"
LOG=logging.getLogger("opslens")
HOST_PATTERN=re.compile(r"^(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?$",re.I)
PORT=8137
MAX_BODY=8192


class AskRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    scenario_id:str=Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")
    question:str=Field(min_length=3,max_length=500)
    mode:Literal["evidence_only"]="evidence_only"


class BrowserBoundary:
    """Reject foreign hosts/origins and cross-site requests before dispatch.

    Only loopback by default; no CORS. Host check also mitigates DNS rebinding.
    Content stream is bounded, not trusted solely on Content-Length.
    """
    def __init__(self,app,allow_test_host=False):
        self.app=app;self.allow_test_host=allow_test_host

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        pairs=scope["headers"];headers={k.decode("latin1").lower():v.decode("latin1") for k,v in pairs}
        host=headers.get("host","");client=(scope.get("client") or ("",0))[0]
        test=self.allow_test_host and host=="testserver" and client=="testclient"
        # Explicit container test runner remains local; Docker recipe publishes loopback only.
        public_host=os.environ.get("OPSLENS_PUBLIC_HOST",os.environ.get("RENDER_EXTERNAL_HOSTNAME",""))
        public=bool(public_host)
        trusted_host=(host==public_host if public else bool(HOST_PATTERN.fullmatch(host))) or test
        origin=headers.get("origin")
        allowed_origin=f"{'https' if public else scope.get('scheme','http')}://{host}"
        cross=headers.get("sec-fetch-site") not in (None,"same-origin","none")
        # Default server is loopback. In Docker the explicitly configured proxy
        # has a non-loopback peer but Host is loopback and publish is loopback only.
        local_peer=client in ("127.0.0.1","::1","::ffff:127.0.0.1") or test
        container_preview=os.environ.get("OPSLENS_CONTAINER_LOOPBACK_PUBLISH")=="1"
        if not trusted_host or (not local_peer and not public and not container_preview) or (origin is not None and origin!=allowed_origin) or (cross and scope["path"].startswith("/api/")):
            return await JSONResponse({"detail":"Foreign browser origin or Host denied."},status_code=403)(scope,receive,send)
        if len([1 for k,_ in pairs if k.lower()==b"host"])!=1 and not test:
            return await JSONResponse({"detail":"Invalid Host header"},status_code=403)(scope,receive,send)
        if scope["method"] in ("POST","PUT","PATCH"):
            content_length=headers.get("content-length")
            if content_length is not None:
                try:
                    if not 0<=int(content_length)<=MAX_BODY: raise ValueError()
                except ValueError:
                    return await JSONResponse({"detail":"Request body too large or invalid"},status_code=413)(scope,receive,send)
            parts=[];size=0
            while True:
                entry=await receive()
                if entry["type"]=="http.disconnect":return
                body=entry.get("body",b"");size+=len(body)
                if size>MAX_BODY:
                    return await JSONResponse({"detail":"Request body too large"},status_code=413)(scope,receive,send)
                parts.append(body)
                if not entry.get("more_body",False):break
            payload=b"".join(parts);delivered=False
            original_receive=receive
            async def buffered_receive():
                nonlocal delivered
                if not delivered:
                    delivered=True;return {"type":"http.request","body":payload,"more_body":False}
                return await original_receive()
            receive=buffered_receive
        async def secured_send(message):
            if message["type"]=="http.response.start":
                message["headers"] += [
                    (b"x-content-type-options",b"nosniff"),(b"x-frame-options",b"DENY"),
                    (b"referrer-policy",b"no-referrer"),
                    (b"cache-control",b"no-store"),
                    (b"content-security-policy",b"default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"),
                ]
            await send(message)
        return await self.app(scope,receive,secured_send)


def create_app(allow_test_host=False)->FastAPI:
    @asynccontextmanager
    async def lifespan(application):
        application.state.engine=None;application.state.startup_error=None
        try:
            application.state.engine=TriageEngine()
        except Exception as exc:
            # Do not fall back to fake vectors or silently show results.
            LOG.error("OpsLens startup evidence unavailable (%s)",type(exc).__name__)
            application.state.startup_error=f"Evidence engine unavailable ({type(exc).__name__}); verify local preparation."
        yield
    application=FastAPI(title="OpsLens AI",version="1.0.0",lifespan=lifespan,
        docs_url=None,redoc_url=None,openapi_url="/api/openapi.json")
    application.add_middleware(BrowserBoundary,allow_test_host=allow_test_host)
    application.mount("/static",StaticFiles(directory=STATIC),name="static")
    recent=deque(maxlen=20);lock=Lock();ask_lock=Lock()

    def get_engine(request:Request)->TriageEngine:
        if request.app.state.engine is None: raise HTTPException(503,request.app.state.startup_error or "No verified evidence")
        return request.app.state.engine

    @application.get("/",include_in_schema=False)
    def home(): return FileResponse(STATIC/"index.html")

    @application.get("/api/health")
    def health(request:Request):
        engine=request.app.state.engine
        if not engine:
            return JSONResponse(status_code=503,content={"status":"unavailable","classification":"SYNTHETIC_PORTFOLIO_ONLY",
                "reason":request.app.state.startup_error,"embedding":"unavailable","llm":{"available":False},"production":False})
        return {"status":"ready","classification":"SYNTHETIC_PORTFOLIO_ONLY","production":False,
                "execution_enabled":False,"embedding":engine.retrieval.index_info(),
                "anomaly":{"name":"IsolationForest","reference_training_rows":{s:len(x) for s,x in engine.dataset["training"].items()},
                           "purpose":"Unusual metric observations, not root cause"},
                "llm":engine.selector.status(),"tools":list(TOOL_ALLOWLIST)}

    @application.get("/api/scenarios")
    def scenarios(request:Request):
        return {"classification":"SYNTHETIC_PORTFOLIO_ONLY","items":get_engine(request).list_scenarios()}

    @application.get("/api/scenarios/{scenario_id}")
    def scenario(request:Request,scenario_id:str):
        engine=get_engine(request)
        if scenario_id not in engine.scenarios: raise HTTPException(404,"Scenario not found")
        return engine.detail(scenario_id)

    @application.get("/api/runbooks")
    def runbooks(request:Request):
        engine=get_engine(request)
        return {"index":engine.retrieval.index_info(),"documents":engine.retrieval.docs,
                "chunks":[c.as_evidence() for c in engine.retrieval.chunks]}

    @application.post("/api/ask")
    def ask(request:Request,body:AskRequest):
        engine=get_engine(request)
        if body.scenario_id not in engine.scenarios: raise HTTPException(404,"Scenario not found")
        with lock:
            now=monotonic()
            while recent and now-recent[0]>=60: recent.popleft()
            if len(recent)>=20: raise HTTPException(429,"Demo request limit reached. Please wait one minute.")
            recent.append(now)
        if not ask_lock.acquire(blocking=False): raise HTTPException(429,"An analysis is already running. Please try again.")
        try:
            result=engine.ask(body.scenario_id,body.question,body.mode)
        except ValueError:
            raise HTTPException(422,"Invalid bounded question or scenario")
        except Exception as exc:
            LOG.error("Read-only analysis failed (%s)",type(exc).__name__)
            raise HTTPException(503,"Evidence analysis unavailable; no answer invented")
        finally:
            ask_lock.release()
        # No shared visitor audit history or question persistence.
        return result

    @application.get("/api/evaluation")
    def evaluation():
        path=ROOT/"artifacts"/"evaluation.json"
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size>100000:
                raise ValueError()
            report=json.loads(path.read_text(encoding="utf-8"))
            if report.get("classification")!="LOCAL_SYNTHETIC_PORTFOLIO_PILOT_ONLY":
                raise ValueError()
            return report
        except (OSError,ValueError):
            raise HTTPException(404,"Pilot evaluation not available")

    @application.get("/api/audit")
    def audit_events():
        return {"classification":"PUBLIC_DEMO_AUDIT_DISABLED","events":[]}

    return application

app=create_app()
