"""Exercise the demo desk and customer UI without using a TMS account."""

import os
import secrets
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

import httpx
from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

import dialog


def check_browser(url, password):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        desk = browser.new_page(
            http_credentials={"username": "desk", "password": password}
        )
        customer = browser.new_page(viewport={"width": 375, "height": 800})
        desk.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        desk.goto(url)
        expect(desk.locator("#seed")).to_be_visible()
        expect(desk.locator("#source")).to_be_hidden()
        desk.locator("#seed").click()
        expect(desk.locator("#contact")).to_have_text("5")
        desk.locator("#lang").select_option("ta")
        expect(desk.locator("#total")).to_have_text("1")
        desk.locator("#reason").select_option("CUSTOMER_REFUSED")
        expect(desk.locator("#summary")).to_contain_text("Arc")
        desk.locator(".brand-rules summary").click()
        expect(desk.locator("#policy")).to_have_text(
            "Opening tone: formal · Languages: தமிழ் · Allowed changes: new slot · STOP always applies."
        )
        desk.locator("#cost").fill("18")
        expect(desk.locator("#budget")).to_contain_text("Waiting for a verified booking")
        desk.locator("#cost").fill("")
        desk.locator("#take").click()
        expect(desk.locator("#operator")).to_be_visible()
        customer.goto(url + desk.locator("#chat").get_attribute("href"))
        expect(customer.locator(".bubble")).to_have_count(1)
        assert customer.evaluate("document.body.scrollWidth <= innerWidth")

        def send(text):
            customer.locator("textarea").fill(text)
            customer.locator("button").click()
            expect(customer.locator("textarea")).to_be_enabled()
            expect(customer.locator(".mine").last).to_contain_text(text)

        def operator(action, text):
            desk.locator("#operator textarea").fill(text)
            desk.locator(f'button[value="{action}"]').click()

        send("<b>help</b>")
        expect(desk.locator("#events")).to_contain_text("<b>help</b>")
        expect(desk.locator("#events b")).to_have_count(0)
        expect(customer.locator(".bubble")).to_have_count(2)
        operator("send", "I can help.")
        expect(customer.locator("#events")).to_contain_text("I can help.")
        day = dialog.today()
        if not dialog.allowed(day):
            day += dialog.timedelta(days=1)
        operator("propose", f"{day} evening")
        expect(customer.locator("#events")).to_contain_text(str(day))
        send("ஆம்")
        expect(desk.locator("#apply")).to_be_visible()
        expect(desk.locator("#resolved")).to_have_text("0")
        desk.locator("#apply").click()
        expect(desk.locator("#resolved")).to_have_text("1")
        expect(desk.locator("#proxy")).to_have_text("20.0%")
        expect(desk.locator("#median")).to_contain_text("sec")
        expect(desk.locator("#estimate")).to_have_text("—")
        desk.locator("#cost").fill("18")
        expect(desk.locator("#estimate")).to_contain_text("₹18.00")
        desk.locator("#channelCost").fill("2.55")
        desk.locator("#modelCost").fill("0.45")
        expect(desk.locator("#estimate")).to_contain_text("₹21.00")
        expect(desk.locator("#budget")).to_contain_text("₹11.00 above")
        desk.locator("#cost").fill("7")
        expect(desk.locator("#budget")).to_contain_text("At the ₹10 threshold")
        desk.locator("#cost").fill("6")
        expect(desk.locator("#budget")).to_contain_text("₹1.00 below")
        desk.locator("#modelCost").fill("-1")
        expect(desk.locator("#estimate")).to_have_text("—")
        desk.locator("#modelCost").fill("0.45")
        desk.locator("#lang").select_option("")
        desk.locator("#reason").select_option("")
        desk.locator("#state").select_option("resolved")
        expect(desk.locator("#total")).to_have_text("1")
        expect(desk.locator("#estimate")).to_contain_text("₹9.00")
        expect(desk.locator("#cohort")).to_contain_text("5 contacted")
        desk.locator("#timeline").click()
        expect(desk.locator("#events")).to_contain_text("Desk takeover")
        expect(desk.locator("#events")).not_to_contain_text("<b>help</b>")
        expect(desk.locator("#events")).not_to_contain_text("<b>help</b>")
        expect(desk.locator("#events")).to_contain_text("Verified reattempt")
        desk.locator("#state").select_option("")
        desk.locator("#review").check()
        expect(desk.locator("#total")).to_have_text("4")
        desk.locator("#query").fill("Indigo")
        expect(desk.locator("#total")).to_have_text("1")
        expect(desk.locator("#estimate")).to_contain_text("₹9.00")
        expect(desk.locator("#cohort")).to_contain_text("5 contacted")
        desk.locator("#timeline").click()
        expect(desk.locator("#events")).to_contain_text("No response")
        expect(desk.locator("#events small").filter(has_text="Reminder")).to_have_count(
            1
        )
        browser.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        password = secrets.token_hex(18)
        env = dict(
            os.environ,
            OPS_PASSWORD=password,
            GROQ_API_KEY="",
            DATA_KEY=Fernet.generate_key().decode(),
            DB_PATH=tmp + "/desk.db",
            TMS_API_KEY="",
            BRANDS_JSON='{"Arc":{"tone":"formal","languages":["ta"],"allowed":["reattempt"]}}',
            REMINDER_SECONDS="3",
            ENABLE_EVAL_ROUTES="0",
        )
        url = "http://127.0.0.1:18377"
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:create",
                "--factory",
                "--port",
                "18377",
                "--no-access-log",
            ],
            env=env,
        ) as server:
            try:
                for _ in range(50):
                    if server.poll() is not None:
                        raise RuntimeError("Local server exited")
                    try:
                        if httpx.get(url + "/health", timeout=1).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError("Server startup timed out")
                check_browser(url, password)
                print(
                    "Desk, mobile, takeover, consent, metrics, filters and worker verified"
                )
            finally:
                server.terminate()
