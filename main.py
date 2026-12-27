import os
import secrets
import threading
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBasic
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from groq_intent import Groq
from service import Desk, tenant, token
from tms import TMS, Failure


class Start(BaseModel):
    awb: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    tms_api_key: SecretStr = Field(min_length=1, max_length=512)


class Message(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)


def messages(text):
    return {"messages": [{"text": text}] if text else []}


def create(provider=None, workers=True):
    default = os.getenv("TMS_API_KEY", "")
    password = os.environ["OPS_PASSWORD"]
    if not password or not os.environ.get("DATA_KEY"):
        raise RuntimeError("Supply OPS_PASSWORD and DATA_KEY")
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    desk = Desk(
        os.getenv("DB_PATH", "rescue.db"),
        provider or TMS(),
        interpreter=Groq(groq_key) if groq_key else None,
    )

    def worker():
        next_poll = 0
        while not stop.is_set():
            try:
                desk.tick()
                if default and time.time() >= next_poll:
                    next_poll = time.time() + int(os.getenv("POLL_SECONDS", "10"))
                    desk.poll(default)
            except Failure:
                print("Worker provider failure. Retrying on next scan.", flush=True)
            except Exception:
                print("Worker error. Check DB and configuration.", flush=True)
            stop.wait(2)

    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        thread = threading.Thread(target=worker, daemon=True)
        if workers:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if workers:
                thread.join(timeout=2)
            if not thread.is_alive():
                desk.db.close()
                if provider is None:
                    desk.live.http.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.desk = desk

    @app.middleware("http")
    async def private(request: Request, call_next):
        try:
            r = await call_next(request)
        except Exception:
            r = JSONResponse({"detail": "Request failed"}, 500)
        r.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            }
        )
        return r

    @app.exception_handler(422)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Check input"}, 422)

    app.add_exception_handler(RequestValidationError, invalid)

    @app.exception_handler(Failure)
    async def unavailable(request, exc):
        return JSONResponse(
            {"detail": "Shipment or service unavailable"},
            exc.status if exc.status in (401, 403, 404, 422) else 503,
        )

    if os.getenv("ENABLE_EVAL_ROUTES", "").lower() in ("true", "1"):

        @app.post("/api/eval/conversations")
        def start(body: Start):
            key = body.tms_api_key.get_secret_value()
            if key == "demo" or not all(33 <= ord(ch) <= 126 for ch in key):
                raise HTTPException(422)
            c = desk.ingest(key, desk.live.lookup(key, body.awb), "eval")
            opening = desk.opening_text(c)
            return {
                "conversation_id": desk.eval_id(c),
                **messages(opening),
            }

        @app.post("/api/eval/conversations/{id}/messages")
        def message(id: str, body: Message):
            return messages(desk.turn(desk.eval_case(id), body.text))

    def chat(cid: str, x_chat: str = Header("")):
        c = desk.get(cid)
        if not x_chat.isascii() or not secrets.compare_digest(c["chat"], x_chat):
            raise HTTPException(404)
        return c

    @app.get("/api/chat/{cid}")
    def transcript(c=Depends(chat)):
        return {
            "messages": [
                e
                for e in desk.history(c)
                if e["kind"]
                in (
                    "Opening",
                    "Agent",
                    "Customer",
                    "Reminder",
                    "Operator",
                    "Operator proposal",
                    "Operator outcome",
                )
            ],
            "closed": c["stopped"] or c["state"] == "closed",
        }

    @app.post("/api/chat/{cid}")
    def customer(body: Message, c=Depends(chat)):
        return messages(desk.turn(c["id"], body.text))

    def auth(cred=Depends(HTTPBasic())):
        if cred.username != "desk" or not secrets.compare_digest(
            cred.password.encode(), password.encode()
        ):
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

    def scope():
        return tenant(default or "demo")

    def own(cid):
        c = desk.get(cid)
        if c["source"] == "eval" or not desk.belongs(cid, scope()):
            raise HTTPException(404)
        return c

    @app.get("/api/ops", dependencies=[Depends(auth)])
    def queue():
        cases = desk.all(scope())
        return {
            "demo": not default,
            "alerts": desk.eval_reviews(),
            "cases": [
                {
                    "confirming": bool(c["proposal"]),
                    "contacted": c.get("contacted", True),
                    **{
                        k: c[k]
                        for k in (
                            "id",
                            "brand",
                            "awb",
                            "lang",
                            "state",
                            "owner",
                            "reason",
                            "review",
                            "resolved",
                            "created",
                            "done",
                            "reminder",
                            "replied",
                        )
                    },
                }
                for c in cases
            ],
        }

    @app.post("/api/ops/seed", dependencies=[Depends(auth)])
    def seed():
        if default:
            raise HTTPException(409)
        for i, (reason, lang) in enumerate(
            [
                ("ADDRESS_ISSUE", "hinglish"),
                ("CUSTOMER_NOT_REACHABLE", "hi"),
                ("CUSTOMER_REFUSED", "ta"),
                ("COD_NOT_READY", "en"),
                ("FUTURE_DELIVERY_REQUESTED", "en"),
            ]
        ):
            desk.ingest(
                "demo",
                dict(
                    ndr_id=token(),
                    awb=f"DEMO{secrets.randbelow(1000000):06}",
                    brand=["Indigo", "Paper Tree", "Arc", "Mango", "Salt"][i],
                    reason_code=reason,
                    customer={"preferred_language": lang},
                    address={"city": "Bengaluru"},
                ),
                "demo",
            )
        return queue()

    @app.get("/api/ops/{cid}", dependencies=[Depends(auth)])
    def detail(cid: str):
        c = own(cid)
        c["allowed"] = desk.allowed_actions(c["brand"])
        return {"case": c, "events": desk.history(c)}

    @app.post("/api/ops/{cid}/{action}", dependencies=[Depends(auth)])
    def operator(cid: str, action: str, body: Message):
        own(cid)
        desk.operator(cid, action, body.text)
        return detail(cid)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/", dependencies=[Depends(auth)])
    def index():
        return FileResponse("web/index.html")

    @app.get("/chat")
    def page():
        return FileResponse("web/chat.html")

    app.mount("/assets", StaticFiles(directory="web"))
    return app
