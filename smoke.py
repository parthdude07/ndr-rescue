"""Run only against a private sandbox tenant. Creates disposable NDRs."""

import os
from datetime import timedelta

import httpx

import dialog
from tms import TMS


def check_response(response, *, opening=False):
    assert response.status_code == 200, response.status_code
    data = response.json()
    assert set(data) == ({"conversation_id", "messages"} if opening else {"messages"})
    assert isinstance(data["messages"], list)
    if opening:
        assert isinstance(data["conversation_id"], str) and data["conversation_id"]
        assert data["messages"]
    for m in data["messages"]:
        assert set(m) == {"text"} and isinstance(m["text"], str) and m["text"].strip()
    return data


def smoke(url, key):
    tms = TMS()
    day = dialog.today() + timedelta(days=1)
    if not dialog.allowed(day):
        day += timedelta(days=1)
    with httpx.Client(base_url=url, timeout=100) as client:
        for reason, language, turns, action in [
            (
                "ADDRESS_ISSUE",
                "hinglish",
                [
                    "Flat 5, Main Road, near Park, pincode 56003",
                    "Sorry, 560038 hai",
                    "Haan",
                    f"{day} shaam",
                    "haan",
                    "haan",
                ],
                "REATTEMPT_SCHEDULED",
            ),
            ("CUSTOMER_REFUSED", "en", ["I didn't order this", "yes"], "RTO_CONFIRMED"),
            ("COD_NOT_READY", "hi", ["ऑनलाइन भुगतान करना है", "हाँ"], "PREPAID_PENDING"),
            ("CUSTOMER_NOT_REACHABLE", "ta", ["STOP", "ஆம்"], "opt"),
            (
                "CUSTOMER_NOT_REACHABLE",
                "ta",
                [f"{day} காலை", "ஆம்"],
                "REATTEMPT_SCHEDULED",
            ),
        ]:
            event = tms.request(
                key,
                "sandbox/ndr",
                dict(reason_code=reason, language=language, customer_name="Pilot"),
            )
            awb = event["awb"]
            path = "/api/eval/conversations"
            start = client.post(path, json=dict(awb=awb, tms_api_key=key))
            data = check_response(start, opening=True)
            before = tms.request(key, "shipments/" + awb)
            for index, turn in enumerate(turns):
                r = client.post(
                    path + "/" + data["conversation_id"] + "/messages",
                    json={"text": turn},
                )
                messages = check_response(r)["messages"]
                if action == "opt":
                    assert not messages
                elif index == 0:
                    assert messages
                    assert (
                        tms.request(key, "shipments/" + awb)["timeline"]
                        == before["timeline"]
                    )
            shipment = tms.request(key, "shipments/" + awb)
            if action == "opt":
                assert shipment["opted_out"]
            elif action == "PREPAID_PENDING":
                assert shipment["payment_mode"] == action
            else:
                assert shipment["status"] == action
            if reason == "ADDRESS_ISSUE":
                assert shipment["address"]["line1"] == "Flat 5, Main Road"
                assert shipment["address"]["pincode"] == "560038"
            if action == "REATTEMPT_SCHEDULED":
                assert shipment["next_attempt"] == {
                    "date": str(day),
                    "slot": "evening" if language == "hinglish" else "morning",
                }
                assert sum(e["event"] == action for e in shipment["timeline"]) == 1
            print(language, action, "verified", flush=True)


if __name__ == "__main__":
    smoke(os.environ["APP_URL"], os.environ["SMOKE_KEY"])
