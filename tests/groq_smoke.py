"""Optional live Groq check. Uses a temporary in-memory demo carrier."""

import os
from datetime import timedelta

import dialog
from groq_intent import Groq
from service import Desk


def run():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise SystemExit("Set GROQ_API_KEY in the environment before this check.")
    desk = Desk(":memory:", None, interpreter=Groq(key))
    event = {
        "awb": "DEMO",
        "ndr_id": "groq-check",
        "brand": "Sample",
        "customer": {"preferred_language": "en"},
        "address": {"city": "Pune"},
        "reason_code": "CUSTOMER_NOT_REACHABLE",
    }
    case = desk.ingest("demo", event, "demo")
    cid = case["id"]
    day = dialog.today() + timedelta(days=1)
    relative = "tomorrow"
    if not dialog.allowed(day):
        day = dialog.today()
        relative = "today"
    try:
        desk.turn(cid, f"Could you swing by {relative} after lunch?")
        events = [e["kind"] for e in desk.history(case)]
        if "Groq classification · reattempt" not in events:
            raise SystemExit(
                "No reattempt classification. Check key, model access and quota."
            )
        proposal = desk.get(cid)["proposal"]
        assert len(proposal) == 1 and not desk.demo.results
        assert proposal[0]["action"] == "reattempt"
        assert proposal[0]["body"]["date"] == day.isoformat()
        assert proposal[0]["body"]["slot"] == "afternoon"
        desk.turn(cid, "yes")
        assert desk.get(cid)["done"] == ["reattempt"]
        print(
            "Groq interpreted the slot. One simulated booking followed explicit consent."
        )
    finally:
        desk.db.close()


if __name__ == "__main__":
    run()
