"""Requires a disposable sandbox tenant and Playwright Chromium."""

import os
import secrets
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

import httpx
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright

import dialog
import tms

with TemporaryDirectory() as tmp:
    key = os.environ["SMOKE_KEY"]
    api = tms.TMS()
    fresh = api.request(
        key,
        "sandbox/ndr",
        dict(reason_code="ADDRESS_ISSUE", language="hinglish", customer_name="QA"),
    )
    # Use the same authorized ingest code with a disposable DB to skip the full seed scan.
    os.environ.update(
        GROQ_API_KEY="",
        DATA_KEY=Fernet.generate_key().decode(),
        OPS_PASSWORD=secrets.token_hex(18),
        TMS_API_KEY=key,
        POLL_SECONDS="300",
        DB_PATH=tmp + "/browser.db",
    )
    from service import Desk

    d = Desk(os.environ["DB_PATH"], api)
    d.ingest(key, api.lookup(key, fresh["awb"]), "sandbox")
    d.db.close()
    url = "http://127.0.0.1:18376"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "main:create",
            "--factory",
            "--port",
            "18376",
            "--no-access-log",
        ]
    )
    try:
        for _ in range(40):
            try:
                if httpx.get(url + "/health", timeout=1).is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.25)
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--no-sandbox"])
            desk = b.new_page(
                http_credentials=dict(
                    username="desk", password=os.environ["OPS_PASSWORD"]
                ),
                viewport={"width": 1360, "height": 850},
            )
            desk.goto(url)
            desk.get_by_placeholder("Search AWB or brand").fill(fresh["awb"])
            desk.locator("#chat").wait_for()
            customer = b.new_page(viewport={"width": 380, "height": 790})
            customer.goto(url + desk.locator("#chat").get_attribute("href"))
            customer.locator(".bubble").first.wait_for()

            def send(text):
                with customer.expect_response(
                    lambda r: r.request.method == "POST", timeout=30000
                ) as resp:
                    customer.locator("textarea").fill(text)
                    customer.locator("button").click()
                assert resp.value.status == 200
                customer.wait_for_function(
                    "() => !document.querySelector('textarea').disabled", timeout=10000
                )
                return [dict(text=customer.locator(".bubble").last.inner_text())]

            assert (
                "6"
                in send(
                    "Address galat hai. Flat 8, Lake Road, Park ke paas, pincode 56003"
                )[0]["text"]
            )
            assert "560038" in send("Sorry, 560038 hai")[0]["text"]
            send("haan")
            day = dialog.today()
            if not dialog.allowed(day):
                day += dialog.timedelta(days=1)
            send(str(day) + " shaam")
            send("haan")
            desk.locator("#timeline").click()
            desk.get_by_text("Verified reattempt", exact=False).first.wait_for(
                timeout=15000
            )
            x = api.request(key, "shipments/" + fresh["awb"])
            assert x["address"]["pincode"] == "560038"
            assert x["next_attempt"] == dict(date=str(day), slot="evening")
            print("Browser -> live TMS -> timeline verified", flush=True)
            send("STOP")
            customer.locator("form").wait_for(state="hidden")
            assert api.request(key, "shipments/" + fresh["awb"])["opted_out"]
            print("STOP verified", flush=True)
            b.close()
    finally:
        proc.terminate()
        proc.wait()
