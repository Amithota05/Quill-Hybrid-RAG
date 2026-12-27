"""Optional Playwright acceptance test, run from a separate development environment."""

import os
import secrets
from pathlib import Path

from playwright.sync_api import sync_playwright


def exercise(browser, width, height):
    base = os.getenv("ORIGIN", "http://localhost:8080")
    page = browser.new_page(viewport={"width": width, "height": height})
    page.set_default_timeout(25000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base)
    password = secrets.token_urlsafe()
    page.fill("#handle", "ui_" + secrets.token_hex(6))
    page.fill("#pass", password)
    page.click("#enterBtn")
    page.click("#demo")
    page.click("#ideas button:first-child")
    page.wait_for_selector("#messages details")
    page.locator("#messages summary").first.click()
    assert "30 days" in page.inner_text("#messages")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.wait_for_selector("#send:enabled")
    page.fill("#question", "How often are they taken?")
    page.press("#question", "Enter")
    page.wait_for_selector("#messages details:nth-of-type(4)")
    assert "6 hours" in page.locator(".answer").last.inner_text()
    page.wait_for_selector("#send:enabled")
    page.fill("#question", "<em>What about backups?</em>")
    page.press("#question", "Enter")
    page.wait_for_selector("#messages details:nth-of-type(5)")
    page.wait_for_selector("#send:enabled")
    assert page.locator(".question").last.inner_text() == "<em>What about backups?</em>"
    assert not page.locator("#messages em").count()
    data = Path(__file__).parent / "challenge_data"
    page.set_input_files("#file", [data / "Continuity.pdf", data / "Access handbook.docx"])
    page.wait_for_function(
        "document.querySelectorAll('#docs .doc span').length === 6 && [...document.querySelectorAll('#docs .doc span')].every(el=>el.textContent.startsWith('Indexed'))"
    )
    page.fill(
        "#question",
        "How long are Atlas production snapshots retained?\nWho owns Northwind deployment keys?\nWhich team handles PAY-999 for Atlas?",
    )
    page.press("#question", "Enter")
    page.wait_for_selector(".responsePart .muted")
    page.wait_for_selector("#send:enabled")
    assert page.locator(".responsePart").count() == 3
    assert "35 days" in page.locator(".responsePart").first.inner_text()
    assert "Page 1" in page.inner_text("#messages")
    assert "Table 1, row 3" in page.inner_text("#messages")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.reload()
    if width < 740:
        page.click("#menu")
    page.click("#threads button:first-child")
    page.wait_for_selector(".responsePart .muted")
    assert page.locator(".responsePart").count() == 3
    if width < 740:
        page.click("#menu")
    page.click("#mfa")
    page.fill("#confirm", password)
    page.click("#activate")
    page.wait_for_selector("#qr")
    page.click("#cancel")
    profile = page.request.get(base + "/api/me").json()
    cookie = page.context.cookies()
    if not page.locator("#logout").is_visible():
        page.click("#menu")
    page.click("#logout")
    page.wait_for_selector("#handle")
    page.click("#toggle")
    page.fill("#handle", profile["handle"])
    page.fill("#pass", password)
    page.click("#enterBtn")
    page.wait_for_selector("#new", state="attached")
    page.wait_for_selector("#workspace", state="visible")
    refreshed = page.request.get(base + "/api/me").json()
    assert page.context.cookies() != cookie
    assert page.request.post(
        base + "/api/account/delete",
        headers={"X-CSRF": refreshed["csrf"], "Origin": base, "X-Quill": "1"},
        data={"password": password},
    ).ok
    assert not errors, errors
    print("PASS browser", width)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), headless=True)
        for size in [(1380, 850), (390, 844)]:
            exercise(browser, *size)
        browser.close()
