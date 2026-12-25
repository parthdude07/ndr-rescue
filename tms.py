"""The only module that speaks the hosted TMS protocol."""

import random
import time
from collections import defaultdict, deque
from threading import Lock

import httpx

BASE = "https://d2fx6o52qv8n2b.cloudfront.net/v1/"


class Failure(Exception):
    def __init__(self, status=503, uncertain=False):
        self.status = status
        self.uncertain = uncertain


class Budget:
    def __init__(self):
        self.calls = deque()
        self.lock = Lock()
        self.until = 0

    def pause(self, seconds):
        with self.lock:
            self.until = max(self.until, time.monotonic() + seconds)

    def acquire(self):
        while True:
            with self.lock:
                now = time.monotonic()
                while self.calls and self.calls[0] <= now - 60:
                    self.calls.popleft()
                ready = self.until
                if len(self.calls) >= 30:
                    ready = max(ready, self.calls[0] + 60)
                if ready <= now:
                    self.calls.append(now)
                    return
            time.sleep(ready - now)


class TMS:
    def __init__(self):
        self.http = httpx.Client(base_url=BASE, timeout=7, trust_env=False)
        self.budgets = defaultdict(Budget)

    def request(self, key, path, payload=None, operation=None, trace=lambda _: None):
        budget = self.budgets[key]
        headers = {"Authorization": "Bearer " + key} if key else {}
        if operation:
            headers["Idempotency-Key"] = operation
        uncertain = False
        for i in range(3):
            budget.acquire()
            trace("Retry with same key" if i else "TMS attempt")
            try:
                r = self.http.request(
                    "POST" if payload is not None else "GET",
                    path,
                    headers=headers,
                    json=payload,
                )
                if r.is_success:
                    data = r.json()
                    if not isinstance(data, dict):
                        raise ValueError
                    return data
                if r.status_code < 500 and r.status_code != 429:
                    raise Failure(r.status_code, uncertain)
                if r.status_code != 429:
                    uncertain = True
                trace(f"TMS {r.status_code}")
                budget.pause(float(r.headers.get("Retry-After", "0")))
            except (httpx.TransportError, ValueError):
                uncertain = True
                trace("Response unavailable")
            if i < 2:
                time.sleep(random.uniform(0.2, 0.5) * 2**i)
        raise Failure(503, uncertain)

    def page(self, key, page=1, awb=None):
        path = f"ndr?status=open&page={page}&per_page=50"
        if awb:
            path += "&awb=" + awb
        return self.request(key, path)

    def lookup(self, key, awb):
        page = 1
        while page:
            result = self.page(key, page, awb)
            for event in result["data"]:
                if event["awb"] == awb and event.get("status", "open") == "open":
                    return event
            page = result["next_page"]
        raise Failure(404)

    def serves(self, key, pin):
        result = self.request(key, "pincodes/" + pin)
        return result["valid"] and result["serviceable"]

    def write(self, key, awb, step, payload, operation, trace):
        return self.request(
            key, "shipments/" + awb + "/" + step, payload, operation, trace
        )


def verified(step, payload, result):
    if step == "reattempt":
        return result.get("status") == "REATTEMPT_SCHEDULED" and result.get(
            "next_attempt"
        ) == {k: payload[k] for k in ("date", "slot")}
    if step == "address":
        return result.get("address") == payload
    if step == "payment-mode":
        return result.get("payment_mode") in ("PREPAID_PENDING", "PREPAID")
    if step == "opt-out":
        return result.get("opted_out") is True
    return step == "rto" and result.get("status") == "RTO_CONFIRMED"


class Demo:
    """Synthetic, in-memory, single-session provider."""

    def __init__(self):
        self.results = {}

    def serves(self, key, pin):
        return pin != "999999"

    def write(self, key, awb, step, payload, operation, trace):
        trace("Demo attempt")
        return self.results.setdefault(
            operation,
            dict(
                status="REATTEMPT_SCHEDULED"
                if step == "reattempt"
                else "RTO_CONFIRMED",
                next_attempt={k: payload.get(k) for k in ("date", "slot")},
                address=payload,
                payment_mode="PREPAID_PENDING",
                opted_out=True,
            ),
        )
