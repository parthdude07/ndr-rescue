"""Single-process orchestration. SQLite transactions never span provider I/O."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from threading import RLock

from cryptography.fernet import Fernet
from fastapi import HTTPException

import dialog
from tms import Demo, Failure, verified


def token():
    return secrets.token_urlsafe(28)


def tenant(key):
    return hashlib.sha256(key.encode()).hexdigest()


class Desk:
    def __init__(self, path, provider):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.guard = RLock()
        self.locks = [RLock() for _ in range(256)]
        self.live = provider
        self.brands = json.loads(os.getenv("BRANDS_JSON", "{}"))
        for profile in self.brands.values():
            if (
                profile.get("language", "en") not in ("en", "hinglish", "hi", "ta")
                or not set(profile.get("allowed", dialog.STEPS)) <= dialog.STEPS
            ):
                raise ValueError("Check brand preferences")
        self.demo = Demo()
        self.cipher = Fernet(os.environ.get("DATA_KEY") or Fernet.generate_key())
        self.delay = int(os.getenv("REMINDER_SECONDS", "1800"))
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS cases(
          id TEXT PRIMARY KEY, tenant TEXT, ndr TEXT, secret BLOB, data TEXT,
          UNIQUE(tenant,ndr));
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY, cid TEXT, at REAL, kind TEXT, text TEXT);
        CREATE INDEX IF NOT EXISTS by_case ON events(cid,seq);
        CREATE TABLE IF NOT EXISTS cursor(tenant TEXT PRIMARY KEY,page INTEGER);
        """)

    @contextmanager
    def tx(self):
        with self.guard, self.db:
            yield self.db

    def lock(self, cid):
        return self.locks[hash(cid) % len(self.locks)]

    def log(self, c, kind, text=""):
        with self.tx() as db:
            db.execute(
                "INSERT INTO events(cid,at,kind,text) VALUES(?,?,?,?)",
                (c["id"], time.time(), kind, text),
            )
            db.execute("UPDATE cases SET data=? WHERE id=?", (json.dumps(c), c["id"]))

    def get(self, cid):
        with self.tx() as db:
            row = db.execute("SELECT data FROM cases WHERE id=?", (cid,)).fetchone()
            if not row:
                raise HTTPException(404)
            return json.loads(row[0])

    def history(self, c):
        with self.tx() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT seq,at,kind,text FROM events WHERE cid=? ORDER BY seq",
                    (c["id"],),
                )
            ]

    def key(self, c):
        if c["source"] == "demo":
            return "demo"
        with self.tx() as db:
            secret = db.execute(
                "SELECT secret FROM cases WHERE id=?", (c["id"],)
            ).fetchone()[0]
        return self.cipher.decrypt(secret).decode()

    def provider(self, c):
        return self.demo if c["source"] == "demo" else self.live

    def ingest(self, key, event, source):
        scope = tenant(key)
        with self.tx() as db:
            existing = db.execute(
                "SELECT data FROM cases WHERE tenant=? AND ndr=?",
                (scope, event["ndr_id"]),
            ).fetchone()
            if existing:
                return json.loads(existing[0])
            profile = self.brands.get(event["brand"], {})
            lang = event["customer"].get("preferred_language") or profile.get(
                "language"
            )
            if lang == "en-IN":
                lang = "en"
            c = dict(
                id=token(),
                chat=token(),
                awb=event["awb"],
                ndr=event["ndr_id"],
                brand=event["brand"],
                city=event["address"]["city"],
                reason=event["reason_code"],
                source=source,
                allowed=profile.get("allowed", sorted(dialog.STEPS)),
                denied="not order" in event.get("courier_remark", "").lower(),
                lang=lang if lang in ("hi", "ta", "hinglish") else "en",
                state="open",
                owner=False,
                draft={},
                proposal=[],
                done=[],
                op=None,
                created=time.time(),
                replied=False,
                reminder=None,
                stopped=False,
                review=False,
                behavior=None,
                resolved=None,
            )
            db.execute(
                "INSERT INTO cases VALUES(?,?,?,?,?)",
                (
                    c["id"],
                    scope,
                    c["ndr"],
                    self.cipher.encrypt(key.encode()),
                    json.dumps(c),
                ),
            )
            self.log(c, "Ingested")
            self.log(c, "Opening", dialog.opening(c))
            return c

    def poll(self, key):
        scope = tenant(key)
        with self.tx() as db:
            saved = db.execute(
                "SELECT page FROM cursor WHERE tenant=?", (scope,)
            ).fetchone()
        page = saved[0] if saved else 1
        result = self.live.page(key, page)
        for event in result["data"]:
            if event.get("status", "open") == "open":
                self.ingest(key, event, "sandbox")
        with self.tx() as db:
            db.execute(
                "INSERT OR REPLACE INTO cursor VALUES(?,?)",
                (scope, result["next_page"] or 1),
            )

    def enqueue(self, c, plan):
        c.update(
            op={"id": token(), "steps": plan, "index": 0},
            proposal=[],
            draft={},
            state="pending",
        )
        self.log(c, "Opt-out requested" if c["stopped"] else "Confirmed")
        return self.execute(c)

    def execute(self, c):
        op = c["op"]
        trace = lambda kind: self.log(c, kind)
        while op["index"] < len(op["steps"]):
            step = op["steps"][op["index"]]
            action, body = step["action"], step["body"]
            operation = f"{op['id']}-{op['index']}"
            try:
                if action != "opt-out" and action not in self.brands.get(
                    c["brand"], {}
                ).get("allowed", dialog.STEPS):
                    raise Failure(403, op.get("sent", False))
                if action == "reattempt" and not dialog.allowed(
                    dialog.date.fromisoformat(body["date"])
                ):
                    raise Failure(422, op.get("sent", False))
                if action == "address" and not self.provider(c).serves(
                    self.key(c), body["pincode"]
                ):
                    raise Failure(422, op.get("sent", False))
                op["sent"] = True
                trace("Submitting " + action)
                result = self.provider(c).write(
                    self.key(c), c["awb"], action, body, operation, trace
                )
                if not verified(action, body, result):
                    raise Failure(502, True)
            except Failure as exc:
                c.update(state="uncertain" if exc.uncertain else "failed", review=True)
                trace("Verification inconclusive" if exc.uncertain else "Write failed")
                return dialog.say(c, "fail")
            op["index"] += 1
            op["sent"] = False
            c["done"].append(action)
            if not c["resolved"] and action != "opt-out":
                c["resolved"] = time.time()
            trace("Verified " + action)
        c["state"] = "stopped" if c["stopped"] else "resolved"
        c["op"] = None
        if not c["stopped"]:
            c["review"] = False
        trace("Completed")
        if action == "opt-out":
            return ""
        if action == "payment-mode":
            return dialog.say(c, "paid")
        return (
            dialog.say(c, "done") + " · " + dialog.describe(c, op["steps"]).rstrip("?")
        )

    def turn(self, cid, text):
        with self.lock(cid):
            c = self.get(cid)
            if c["stopped"]:
                return ""
            c.update(replied=True, lang=dialog.language(text.lower(), c["lang"]))
            if dialog.stop(text):
                c.update(stopped=True, proposal=[], draft={}, behavior="opt_out")
                self.log(c, "Customer", "STOP")
                if c["op"]:
                    c["review"] = True
                    self.log(c, "Previous operation requires review")
                return self.enqueue(c, [dict(action="opt-out", body={})])
            # Keep payment credentials out of the transcript.
            if dialog.sensitive(text):
                text = "[redacted]"
            if c["state"] == "review":
                c["review"] = True
            self.log(c, "Customer", text)
            if c["state"] in ("closed", "failed", "pending", "uncertain"):
                return ""
            if c["owner"]:
                if c["proposal"] and dialog.yes(text):
                    c["approved"] = c["proposal"]
                    self.log(c, "Consent recorded")
                else:
                    c.update(approved=[], proposal=[])
                    self.log(c, "Waiting for desk")
                return ""
            if "reattempt" in c["done"] or "rto" in c["done"]:
                if not dialog.yes(text):
                    c["review"] = True
                    self.log(c, "Post-resolution follow-up")
                return ""
            if c["state"] == "resolved" and dialog.yes(text):
                return ""
            if c["proposal"] and dialog.yes(text):
                reply = self.enqueue(c, c["proposal"])
            else:
                c["state"] = "open"
                reply = self.prepare(c, text)
            if reply:
                self.log(c, "Agent", reply)
            return reply

    def prepare(self, c, text):
        try:
            return dialog.propose(
                c, text, lambda pin: self.provider(c).serves(self.key(c), pin)
            )
        except Failure:
            self.log(c, "Pincode lookup failed")
            return dialog.say(c, "check")

    def operator(self, cid, action, text):
        with self.lock(cid):
            c = self.get(cid)
            if c["stopped"] or c["state"] in ("closed", "pending"):
                raise HTTPException(409)
            if action == "take":
                c.update(owner=True, proposal=[], approved=[], draft={})
                self.log(c, "Desk takeover")
                return
            if not c["owner"]:
                raise HTTPException(409)
            if action == "send":
                if dialog.sensitive(text) or dialog.blocked(text):
                    raise HTTPException(422)
                c.update(approved=[], proposal=[])
                self.log(c, "Operator", text)
            elif (
                action == "propose"
                and not c["op"]
                and not {"rto", "reattempt"}.intersection(c["done"])
            ):
                c.update(approved=[], state="open")
                reply = self.prepare(c, text)
                self.log(c, "Operator proposal", reply)
            elif (
                action == "apply"
                and c.get("approved")
                and c["approved"] == c["proposal"]
            ):
                c["approved"] = []
                reply = self.enqueue(c, c["proposal"])
                self.log(c, "Operator outcome", reply)
            else:
                raise HTTPException(409)

    def belongs(self, cid, scope):
        with self.tx() as db:
            return (
                db.execute(
                    "SELECT 1 FROM cases WHERE id=? AND tenant=?", (cid, scope)
                ).fetchone()
                is not None
            )

    def all(self, scope):
        with self.tx() as db:
            return [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT data FROM cases WHERE tenant=? AND json_extract(data,'$.source')!='eval' ORDER BY rowid DESC",
                    (scope,),
                )
            ]

    def tick(self):
        with self.tx() as db:
            ids = [
                r[0]
                for r in db.execute(
                    """SELECT id FROM cases WHERE json_extract(data,'$.state') IN ('pending','open')"""
                )
            ]
        for cid in ids:
            with self.lock(cid):
                c = self.get(cid)
                if c["state"] == "pending":
                    self.log(c, "Restart reconciliation")
                    reply = self.execute(c)
                    if reply and not c["stopped"] and not c["owner"]:
                        self.log(c, "Agent", reply)
                elif c["state"] == "open" and not (
                    c["replied"] or c["stopped"] or c["owner"]
                ):
                    if time.time() - (c["reminder"] or c["created"]) >= self.delay:
                        if c["reminder"]:
                            c.update(state="review", review=True, behavior="no_reply")
                            self.log(c, "No response · handed to desk")
                        else:
                            c["reminder"] = time.time()
                            self.log(c, "Reminder", dialog.say(c, "remind"))
