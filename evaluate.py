"""Offline replay. Emit aggregate counts only. Never load gold into the dialogue."""

import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from unittest.mock import patch
from zipfile import ZipFile

import dialog
from service import Desk


def assess(sample):
    desk = Desk(":memory:", None)
    desk.delay = 0
    c = desk.ingest(
        "demo",
        dict(
            ndr_id="local",
            awb="local",
            brand=sample["brand"],
            reason_code=sample["reason_code"],
            customer={"preferred_language": sample["language"]},
            address={"city": sample["city"]},
        ),
        "demo",
    )
    cid = c["id"]
    for turn in sample["customer_turns"]:
        desk.turn(cid, turn)
    desk.tick()
    desk.tick()
    c = desk.get(cid)
    events = desk.history(c)
    gold = sample["gold"]
    action = gold["action"]
    actual = (
        {
            "address": "address_update",
            "payment-mode": "prepaid",
            "opt-out": "opt_out",
        }.get(c["done"][-1], c["done"][-1])
        if c["done"]
        else c["behavior"]
    )
    exact = actual == action
    if exact and action == "no_reply":
        exact = sum(e["kind"] == "Reminder" for e in events) == 1 and c["review"]
    if exact and action == "opt_out":
        exact = c["stopped"]
    if exact and action == "close_politely":
        exact = c["state"] == "closed"
    if exact and action in ("address_update", "reattempt"):
        body = next(iter(desk.demo.results.values()))
        if action == "address_update":
            exact = all(
                body["address"][field] == gold[field]
                for field in ["line1", "landmark", "pincode"]
            )
            if gold.get("must_reject_pincode"):
                exact &= any(e["text"] == dialog.say(c, "pin") for e in events)
        else:
            exact = body["next_attempt"] == dict(
                slot=gold["slot"],
                date=str(dialog.today() + timedelta(days=gold["day_offset"])),
            )
    desk.db.close()
    return actual == action, exact


if __name__ == "__main__":
    counts = defaultdict(Counter)
    with (
        ZipFile(sys.argv[1]) as z,
        patch.object(dialog, "today", return_value=date(2026, 12, 21)),
    ):
        for line in z.read("sample_conversations.jsonl").splitlines():
            x = json.loads(line)
            hit, details = assess(x)
            for group in ["all", x["language"], x["reason_code"], x["gold"]["action"]]:
                counts[group].update(total=1, action=int(hit), strict=int(details))
    print(json.dumps(counts, indent=2))
