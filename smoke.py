"""Run only against a private sandbox tenant. Creates disposable NDRs."""

import os
from datetime import timedelta

import httpx

import dialog
from tms import TMS


def smoke(url, key):
    tms = TMS()
    day = dialog.today() + timedelta(days=1)
    if not dialog.allowed(day):
        day += timedelta(days=1)
    with httpx.Client(base_url=url, timeout=100) as client:
        for reason, turns, action in [
            (
                "ADDRESS_ISSUE",
                [
                    "Flat 5, Main Road, near Park, pincode 56003",
                    "Sorry, 560038 hai",
                    "Haan",
                    f"{day} evening",
                    "yes",
                ],
                "REATTEMPT_SCHEDULED",
            ),
            ("CUSTOMER_REFUSED", ["return it", "yes"], "RTO_CONFIRMED"),
            ("COD_NOT_READY", ["online payment", "yes"], "PREPAID_PENDING"),
            ("CUSTOMER_NOT_REACHABLE", ["STOP"], "opt"),
        ]:
            event = tms.request(
                key,
                "sandbox/ndr",
                dict(reason_code=reason, language="hinglish", customer_name="Pilot"),
            )
            awb = event["awb"]
            path = "/api/eval/conversations"
            start = client.post(path, json=dict(awb=awb, tms_api_key=key))
            assert start.status_code == 200, start.status_code
            data = start.json()
            assert (
                set(data) == {"conversation_id", "messages"}
                and data["messages"][0]["text"]
            )
            for turn in turns:
                r = client.post(
                    path + "/" + data["conversation_id"] + "/messages",
                    json={"text": turn},
                )
                assert r.status_code == 200, r.status_code
                assert set(r.json()) == {"messages"}
            shipment = tms.request(key, "shipments/" + awb)
            if action == "opt":
                assert shipment["opted_out"]
            elif action == "PREPAID_PENDING":
                assert shipment["payment_mode"] == action
            else:
                assert shipment["status"] == action
            if reason == "ADDRESS_ISSUE":
                assert shipment["address"]["line1"] == "Flat 5, Main Road"
                assert sum(e["event"] == action for e in shipment["timeline"]) == 1
            print(action, "verified", flush=True)


if __name__ == "__main__":
    smoke(os.environ["APP_URL"], os.environ["SMOKE_KEY"])
