"""Single-process orchestration. SQLite transactions never span provider I/O."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import ExitStack, contextmanager, nullcontext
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
    def __init__(self, path, provider, interpreter=None):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.guard = RLock()
        self.locks = [RLock() for _ in range(256)]
        self.live = provider
        self.interpreter = interpreter
        self.brands = json.loads(os.getenv("BRANDS_JSON", "{}"))
        for profile in self.brands.values():
            if (
                profile.get("language", "en") not in ("en", "hinglish", "hi", "ta")
                or profile.get("tone", "standard")
                not in ("standard", "friendly", "formal")
                or not isinstance(
                    profile.get("languages", dialog.LANGUAGES), (list, tuple)
                )
                or not profile.get("languages", dialog.LANGUAGES)
                or not set(profile.get("languages", dialog.LANGUAGES))
                <= set(dialog.LANGUAGES)
                or (
                    "language" in profile
                    and profile["language"]
                    not in profile.get("languages", dialog.LANGUAGES)
                )
                or not set(profile.get("allowed", dialog.STEPS)) <= dialog.STEPS
            ):
                raise ValueError("Check brand preferences")
        self.demo = Demo()
        self.cipher = Fernet(os.environ.get("DATA_KEY") or Fernet.generate_key())
        self.trust_phones = os.getenv("TRUST_CUSTOMER_PHONES", "0").lower() in (
            "1",
            "true",
        )
        self.delay = int(os.getenv("REMINDER_SECONDS", "1800"))
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS cases(
          id TEXT PRIMARY KEY, tenant TEXT, ndr TEXT, secret BLOB, data TEXT,
          UNIQUE(tenant,ndr));
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY, cid TEXT, at REAL, kind TEXT, text TEXT);
        CREATE TABLE IF NOT EXISTS messages(
          seq INTEGER PRIMARY KEY REFERENCES events(seq), body BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS contacts(
          cid TEXT PRIMARY KEY REFERENCES cases(id), fingerprint BLOB NOT NULL);
        CREATE INDEX IF NOT EXISTS by_contact ON contacts(fingerprint);
        CREATE INDEX IF NOT EXISTS by_case ON events(cid,seq);
        CREATE INDEX IF NOT EXISTS shipment ON cases(tenant,json_extract(data,'$.awb'));
        CREATE TABLE IF NOT EXISTS eval_links(id TEXT PRIMARY KEY, cid TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS cursor(tenant TEXT PRIMARY KEY,page INTEGER);
        """)

        # Migrate legacy chat bodies atomically, keeping the original sequence.
        with self.tx() as db:
            legacy = db.execute(
                """SELECT seq,text FROM events WHERE text!=''
                   AND NOT EXISTS (SELECT 1 FROM messages WHERE messages.seq=events.seq)"""
            ).fetchall()
            for row in legacy:
                self.store_message(db, row["seq"], row["text"])
                db.execute(
                    "UPDATE events SET text='[masked]' WHERE seq=?", (row["seq"],)
                )

    def store_message(self, db, seq, text):
        db.execute(
            "INSERT INTO messages(seq,body) VALUES(?,?)",
            (seq, self.cipher.encrypt(text.encode())),
        )

    @contextmanager
    def tx(self):
        with self.guard:
            # Nested timeline entries commit with the surrounding state change.
            with nullcontext() if self.db.in_transaction else self.db:
                yield self.db

    def contact_id(self, key, customer):
        # Sandbox NDRs can share a dummy phone. Enable only for verified feeds.
        if not self.trust_phones:
            return None
        number = re.sub(r"[ ()-]", "", str(customer.get("phone", "")))
        match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", number)
        if not match:
            return None
        return hmac.digest(key.encode(), ("opt-out:" + match[1]).encode(), "sha256")

    def lock(self, cid):
        with self.tx() as db:
            row = db.execute(
                """SELECT tenant,json_extract(data,'$.awb'),fingerprint FROM cases
                   LEFT JOIN contacts ON contacts.cid=cases.id WHERE cases.id=?""",
                (cid,),
            ).fetchone()
        if not row:
            raise HTTPException(404)
        return self.shipment_lock(*row)

    @contextmanager
    def shipment_lock(self, scope, awb, contact):
        # Always acquire in stripe order to avoid deadlocks across shipments.
        keys = {(scope, awb)}
        if contact:
            keys.add((scope, contact))
        with ExitStack() as stack:
            for index in sorted({hash(k) % len(self.locks) for k in keys}):
                stack.enter_context(self.locks[index])
            yield

    def log(self, c, kind, text=""):
        with self.tx() as db:
            event = db.execute(
                "INSERT INTO events(cid,at,kind,text) VALUES(?,?,?,?)",
                (c["id"], time.time(), kind, "[masked]" if text else ""),
            )
            if text:
                self.store_message(db, event.lastrowid, text)
            db.execute("UPDATE cases SET data=? WHERE id=?", (json.dumps(c), c["id"]))

    def get(self, cid):
        with self.tx() as db:
            row = db.execute("SELECT data FROM cases WHERE id=?", (cid,)).fetchone()
            if not row:
                raise HTTPException(404)
            return json.loads(row[0])

    def history(self, c):
        with self.tx() as db:
            rows = db.execute(
                """SELECT seq,at,kind,text,body FROM events LEFT JOIN messages USING(seq)
                   WHERE cid=? ORDER BY seq""",
                (c["id"],),
            ).fetchall()
        events = []
        for row in rows:
            event = dict(row)
            body = event.pop("body")
            if body:
                event["text"] = self.cipher.decrypt(body).decode()
            events.append(event)
        return events

    def suppress_related(self, db, c):
        # The carrier write targets this AWB. Related chats are suppressed locally.
        others = db.execute(
            """SELECT data FROM cases WHERE tenant=(SELECT tenant FROM cases WHERE id=?)
               AND (json_extract(data,'$.awb')=? OR id IN (
                   SELECT cid FROM contacts WHERE fingerprint=(SELECT fingerprint FROM contacts WHERE cid=?)))
               AND id!=?
               AND json_extract(data,'$.stopped')=0""",
            (c["id"], c["awb"], c["id"], c["id"]),
        ).fetchall()
        for row in others:
            other = json.loads(row[0])
            self.suppress(other, "Suppressed by related opt-out")

    def suppress(self, c, reason):
        if c["op"]:
            c.update(review=True, previous_operation=c["op"], op=None)
        c.update(
            stopped=True,
            state="stopped",
            behavior="opt_out",
            proposal=[],
            approved=[],
            draft={},
        )
        self.log(c, reason)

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
        contact = self.contact_id(key, event["customer"])
        with self.shipment_lock(scope, event["awb"], contact), self.tx() as db:
            existing = db.execute(
                "SELECT data FROM cases WHERE tenant=? AND ndr=?",
                (scope, event["ndr_id"]),
            ).fetchone()
            if existing:
                current = json.loads(existing[0])
                if current["awb"] != event["awb"]:
                    raise Failure(409)
                if event.get("opted_out") and not current["stopped"]:
                    db.execute("BEGIN")
                    self.suppress_related(db, current)
                    self.suppress(current, "Provider reported opt-out")
                return current
            opted_out = db.execute(
                """SELECT 1 FROM cases WHERE tenant=? AND
                (json_extract(data,'$.awb')=? OR id IN
                    (SELECT cid FROM contacts WHERE fingerprint=?))
                AND json_extract(data,'$.stopped')=1 LIMIT 1""",
                (scope, event["awb"], contact),
            ).fetchone()
            profile = self.brands.get(event["brand"], {})
            lang = event["customer"].get("preferred_language") or profile.get(
                "language"
            )
            if lang == "en-IN":
                lang = "en"
            languages = profile.get("languages", dialog.LANGUAGES)
            if lang not in languages:
                lang = profile.get("language", languages[0])
            c = dict(
                tone=profile.get("tone", "standard"),
                languages=languages,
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
                lang=lang,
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
            if contact:
                db.execute("INSERT INTO contacts VALUES(?,?)", (c["id"], contact))
            opening = dialog.opening(c)
            if opening.endswith(dialog.say(c, "review")):
                c.update(review=True, state="review")
            self.log(c, "Ingested")
            if opted_out or event.get("opted_out"):
                c.update(stopped=True, state="stopped", contacted=False)
                self.suppress_related(db, c)
                self.log(c, "Opening suppressed by prior opt-out")
            else:
                self.log(c, "Opening", opening)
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

    def stage(self, c, plan: list[dialog.Step]):
        c.update(
            op={"id": token(), "steps": plan, "index": 0},
            proposal=[],
            draft={},
            state="pending",
        )
        self.log(c, "Opt-out requested" if c["stopped"] else "Confirmed")

    def enqueue(self, c, plan):
        self.stage(c, plan)
        return self.execute(c)

    def execute(self, c):
        op = c["op"]

        def trace(kind):
            self.log(c, kind)

        # A crash can leave the last verified index committed before completion.
        action = op["steps"][-1]["action"]
        while op["index"] < len(op["steps"]):
            step = op["steps"][op["index"]]
            action, body = step["action"], step["body"]
            operation = f"{op['id']}-{op['index']}"
            previously_sent = op.get("sent", False)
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
                if result.get("awb", c["awb"]) != c["awb"] or not verified(
                    action, body, result
                ):
                    raise Failure(502, True)
            except Failure as exc:
                uncertain = previously_sent or exc.uncertain
                c.update(state="uncertain" if uncertain else "failed", review=True)
                trace("Verification inconclusive" if uncertain else "Write failed")
                if c["stopped"]:
                    return ""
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
        return dialog.describe(c, op["steps"], completed=True)

    def turn(self, cid, text):
        with self.lock(cid):
            c = self.get(cid)
            if c["stopped"]:
                return ""
            lang = dialog.language(dialog.normalize(text), c["lang"])
            c["replied"] = True
            if lang in c.get("languages", dialog.LANGUAGES):
                c["lang"] = lang
            if dialog.stop(text):
                c.update(
                    stopped=True, proposal=[], approved=[], draft={}, behavior="opt_out"
                )
                if c["op"]:
                    c["review"] = True
                    c["previous_operation"] = c["op"]
                # Persist suppression and the pending opt-out together.
                with self.tx() as db:
                    db.execute("BEGIN")
                    self.suppress_related(db, c)
                    self.log(c, "Customer", "STOP")
                    self.stage(c, [dict(action="opt-out", body={})])
                return self.execute(c)
            # Keep payment credentials out of the transcript.
            if dialog.sensitive(text):
                text = "[redacted]"
            # Invalidate consent durably before a correction can hit network I/O.
            confirmed = dialog.yes(text)
            if not confirmed:
                c.update(proposal=[], approved=[])
            self.log(c, "Customer", text)
            if c["state"] in ("closed", "failed", "pending", "uncertain"):
                return ""
            if c["owner"]:
                if c["proposal"] and confirmed:
                    c["approved"] = c["proposal"]
                    self.log(c, "Consent recorded")
                else:
                    c.update(approved=[], proposal=[])
                    self.log(c, "Waiting for desk")
                return ""
            if c.get("handoff"):
                return ""
            if "reattempt" in c["done"] or "rto" in c["done"]:
                if not dialog.yes(text):
                    c["review"] = True
                    self.log(c, "Post-resolution follow-up")
                return ""
            if c["state"] == "resolved" and dialog.yes(text):
                return ""
            if c["proposal"] and confirmed:
                reply = self.enqueue(c, c["proposal"])
            else:
                c["state"] = "open"
                reply = self.prepare(c, text)
                c["misses"] = c.get("misses", 0) + 1 if c.pop("unclear", False) else 0
                if c["misses"] >= 2:
                    c.update(
                        review=True, state="review", handoff=True, draft={}, proposal=[]
                    )
                    self.log(c, "Repeated misunderstanding")
                    reply = dialog.say(c, "review")
            self.log(c, "Agent", reply)
            return reply

    def prepare(self, c, text):
        c["allowed"] = self.brands.get(c["brand"], {}).get(
            "allowed", sorted(dialog.STEPS)
        )

        def interpret(message):
            draft = c["draft"]
            return self.interpreter.classify(
                message,
                lambda event: self.log(c, event),
                has_date="date" in draft,
                slot=draft.get("slot"),
            )

        try:
            return dialog.propose(
                c,
                text,
                lambda pin: self.provider(c).serves(self.key(c), pin),
                interpret=interpret if self.interpreter and not c["owner"] else None,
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
                c.update(owner=True, handoff=False, proposal=[], approved=[], draft={})
                self.log(c, "Desk takeover")
                return
            if not c["owner"]:
                raise HTTPException(409)
            if action in ("send", "propose") and (
                dialog.sensitive(text) or dialog.blocked(text)
            ):
                raise HTTPException(422)
            if action == "send":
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

    def opening_text(self, c):
        if c["stopped"] or c["state"] == "closed" or c["owner"] or c.get("handoff"):
            return ""
        with self.tx() as db:
            row = db.execute(
                """SELECT body FROM events JOIN messages USING(seq)
                   WHERE cid=? AND kind='Opening' ORDER BY seq LIMIT 1""",
                (c["id"],),
            ).fetchone()
            return self.cipher.decrypt(row[0]).decode() if row else ""

    def eval_id(self, c):
        with self.tx() as db:
            # Existing evaluator sessions retain their original opaque ID.
            capability = c["id"] if c["source"] == "eval" else token()
            db.execute(
                "INSERT OR IGNORE INTO eval_links VALUES(?,?)", (capability, c["id"])
            )
            return db.execute(
                "SELECT id FROM eval_links WHERE cid=?", (c["id"],)
            ).fetchone()[0]

    def eval_case(self, capability):
        with self.tx() as db:
            row = db.execute(
                "SELECT cid FROM eval_links WHERE id=?", (capability,)
            ).fetchone()
            if row:
                return row[0]
            if self.get(capability)["source"] == "eval":
                return capability
            raise HTTPException(404)

    def eval_reviews(self):
        """Only operational evidence is shared with the desk across evaluator tenants."""
        with self.tx() as db:
            return [
                dict(row)
                for row in db.execute("""
                SELECT json_extract(data,'$.op.id') AS reference,
                       json_extract(data,'$.state') AS state,
                       json_extract(data,'$.op.index') AS step
                FROM cases WHERE json_extract(data,'$.source')='eval'
                 AND json_extract(data,'$.review')=1
                 AND json_extract(data,'$.op') IS NOT NULL
            """)
            ]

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
