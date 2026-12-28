"""Optional browser regression check. Run after a local web build (docs/testing.md)."""

import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = "http://127.0.0.1:3416"
API = "http://127.0.0.1:8000"

# The Windows venv launcher spawns another process. Closing stdin lets the
# actual server release SQLite before we clean up the temporary directory.
SERVE = """
import sys
import threading
import uvicorn

server = uvicorn.Server(uvicorn.Config("app.main:app", port=8000, log_level="warning"))
def stop_on_eof():
    sys.stdin.read()
    server.should_exit = True

threading.Thread(target=stop_on_eof, daemon=True).start()
server.run()
"""


@contextmanager
def servers():
    routes = json.loads((ROOT / "apps/web/.next/routes-manifest.json").read_text("utf-8"))
    rewrites = routes["rewrites"]["afterFiles"]
    if not any(
        r["source"] == "/api/v1/:path*" and r["destination"] == API + "/api/v1/:path*" for r in rewrites
    ):
        raise RuntimeError("Rebuild the web app with the default local API before testing.")
    for port in (3416, 8000):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))

    python = ROOT / "apps/api/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "test.sqlite"
        env = {
            **os.environ,
            "AI_PROVIDER_MODE": "mock",
            "APP_ENV": "development",
            "DATABASE_URL": "sqlite:///" + db.as_posix(),
            "STORAGE_DIR": str(db.parent / "files"),
        }
        processes = []
        try:
            for app, cmd, url in [
                (
                    "api",
                    [str(python), "-c", SERVE],
                    API + "/api/v1/health/ready",
                ),
                (
                    "web",
                    [
                        "node",
                        "node_modules/next/dist/bin/next",
                        "start",
                        "--hostname",
                        "127.0.0.1",
                        "--port",
                        "3416",
                    ],
                    WEB,
                ),
            ]:
                proc = subprocess.Popen(
                    cmd,
                    cwd=ROOT / "apps" / app,
                    env=env,
                    stdin=subprocess.PIPE if app == "api" else None,
                    stdout=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                processes.append(proc)
                for _ in range(80):
                    if proc.poll() is not None:
                        raise RuntimeError(app + " exited during startup")
                    try:
                        with urllib.request.urlopen(url, timeout=2) as response:
                            if response.status == 200:
                                break
                    except OSError:
                        time.sleep(0.25)
                else:
                    raise RuntimeError(app + " startup timed out")
            yield
        finally:
            for process in reversed(processes):
                if process.stdin:
                    process.stdin.close()
                else:
                    process.terminate()
                process.wait(timeout=10)


def check(p: Page):
    errors = []

    def console_message(msg):
        expected = ("ERR_INTERNET_DISCONNECTED", "401 (Unauthorized)", "409 (Conflict)")
        if msg.type == "error" and not any(reason in msg.text for reason in expected):
            errors.append("unexpected console error")

    def response_status(response):
        expected = {(409, WEB + "/api/v1/auth/register"), (401, WEB + "/api/v1/auth/login")}
        if response.status >= 400 and (response.status, response.url) not in expected:
            errors.append(response.status)

    p.on("pageerror", lambda error: errors.append(error.name))
    p.on("console", console_message)
    p.on("response", response_status)

    def request_failed(request):
        # Chromium can cancel body reads on navigation after a 204 logout.
        if request.failure == "net::ERR_ABORTED" and request.url.endswith(("/auth/logout", "/health/live")):
            return
        if request.failure == "net::ERR_INTERNET_DISCONNECTED" and request.method in ("DELETE", "POST"):
            return
        if "/api/v1/" in request.url:
            errors.append(request.failure)

    p.on("requestfailed", request_failed)

    def local_only(route):
        if route.request.url.startswith(WEB + "/"):
            route.continue_()
        else:
            errors.append("unexpected external request")
            route.abort()

    p.route("**/*", local_only)

    def button(name):
        return p.get_by_role("button", name=name, exact=True)

    def visit(path):
        p.goto(WEB + path, wait_until="networkidle")

    def creds(email="reader@example.org", password="test-only-credential"):
        p.locator("input[type=email]").fill(email)
        p.locator("input[type=password]").fill(password)

    visit("/register")
    route = WEB + "/api/v1/auth/register"
    creds("invalid", "short")
    button("Create account").click()
    expect(p.locator("input[type=email]:invalid")).to_have_count(1)
    expect(p.locator("input[type=password]:invalid")).to_have_count(1)
    creds()

    def offline(r):
        assert r.request.method == "POST"
        assert button("Creating account…").is_disabled()
        assert p.locator("input[type=email]").is_disabled()
        r.abort("internetdisconnected")

    p.route(route, offline, times=1)
    button("Create account").click()
    expect(p.get_by_text("Unable to reach the server", exact=False)).to_be_visible()
    expect(button("Create account")).to_be_enabled()
    p.route(
        route,
        lambda r: r.fulfill(status=200, body="<html>bad response</html>"),
        times=1,
    )
    button("Create account").click()
    expect(p.get_by_text("confirm your session", exact=False)).to_be_visible()
    with p.expect_response(route) as registered:
        button("Create account").click()
    assert registered.value.status == 201
    p.wait_for_url("**/onboarding")
    expect(p.get_by_role("dialog")).to_have_count(0)

    def step(index):
        expect(p.get_by_text(f"Step {index} of 5")).to_be_visible()
        p.wait_for_function(
            "() => document.querySelector('dialog')?.getAnimations({subtree:true}).length === 0"
        )
        box = p.get_by_role("dialog").bounding_box()
        size = p.viewport_size
        assert (
            box["x"] >= 0
            and box["y"] >= 0
            and box["x"] + box["width"] <= size["width"]
            and box["y"] + box["height"] <= size["height"]
        ), box
        ring = p.locator(".tour-highlight").bounding_box()
        assert ring and (
            ring["x"] + ring["width"] < box["x"]
            or ring["y"] + ring["height"] < box["y"]
            or ring["y"] > box["y"] + box["height"]
        )

    def logout():
        if button("Navigation").is_visible():
            button("Navigation").click()
        with p.expect_response(WEB + "/api/v1/auth/logout") as logout_response:
            button("Log out").click()
        assert logout_response.value.status == 204
        p.wait_for_url("**/login")

    def dashboard():
        expect(p.get_by_role("navigation", name="Your progress")).to_be_visible()
        expect(p.get_by_role("dialog")).to_have_count(0)

    def replay():
        visit("/settings")
        button("Restart tour").click()
        step(1)

    p.get_by_label("I usually read in").select_option("mr-IN")
    button("Continue to dashboard").click()
    step(1)
    p.keyboard.press("Tab")
    assert p.locator("dialog :focus").count() == 1
    button("Next").click()
    step(2)
    button("Previous").click()
    step(1)
    for i in range(2, 6):
        button("Next").click()
        step(i)
    button("Finish").click()
    dashboard()
    expect(p.get_by_role("link", name="Open library")).to_be_focused()
    p.get_by_role("link", name="Open library").click()
    expect(p.get_by_label("PDF language")).to_have_value("mr-IN")
    p.get_by_label("PDF language").select_option("bn-IN")
    button("Add text").click()
    p.get_by_label("Title", exact=True).fill("Test chapter")
    p.locator("textarea").fill("माझ्या अभ्यासासाठी ही मराठी भाषेतील एक छोटी नोंद आहे. अभ्यासानंतर उजळणी करूया.")
    with p.expect_response(
        lambda r: r.url.endswith("/api/v1/books") and r.request.method == "POST"
    ) as result:
        button("Create book").click()
    assert result.value.ok and result.value.json()["language"] == "mr-IN"
    expect(p.get_by_label("PDF language")).to_have_value("bn-IN")

    def disconnect(r):
        if r.request.method == "DELETE":
            r.abort("internetdisconnected")
        else:
            r.continue_()

    p.route(WEB + "/api/v1/books/*", disconnect)
    p.route(WEB + "/api/v1/me", disconnect)
    p.once("dialog", lambda dialog: dialog.accept())
    button("Delete Test chapter").click()
    expect(p.get_by_text("Couldn’t confirm deletion", exact=False)).to_be_visible()
    expect(button("Delete Test chapter")).to_be_enabled()
    visit("/settings")
    p.once("dialog", lambda dialog: dialog.accept())
    button("Delete account").click()
    expect(p.get_by_text("Couldn’t confirm account deletion", exact=False)).to_be_visible()
    expect(button("Delete account")).to_be_enabled()
    visit("/dashboard")
    p.reload(wait_until="networkidle")
    dashboard()
    logout()
    visit("/register")
    creds()
    button("Create account").click()
    expect(p.get_by_text("An account with this email already exists")).to_be_visible()
    visit("/login")
    creds(password="wrong-credential")
    button("Log in").click()
    expect(p.get_by_text("Invalid email or password")).to_be_visible()
    expect(p.get_by_role("dialog")).to_have_count(0)
    creds()
    button("Log in").click()
    dashboard()
    p.set_viewport_size({"width": 1280, "height": 820})
    replay()
    button("Next").click()
    step(2)
    button("Skip tour").click()
    dashboard()
    replay()
    # A hidden navigation target must still leave the guide usable.
    p.locator('[data-tour="navigation"]').evaluate_all(
        "(items) => items.forEach(item => item.style.display = 'none')"
    )
    button("Next").click()
    expect(p.get_by_text("Step 2 of 5")).to_be_visible()
    expect(p.locator(".tour-highlight")).to_be_hidden()
    p.keyboard.press("Escape")
    dashboard()
    replay()
    button("Close tour").click()
    dashboard()
    p.set_viewport_size({"width": 320, "height": 568})
    replay()
    for i in range(2, 6):
        button("Next").click()
        step(i)
    button("Finish").click()
    logout()
    visit("/register")
    creds("other@example.org")
    button("Create account").click()
    button("Continue to dashboard").click()
    step(1)
    p.reload(wait_until="networkidle")
    dashboard()
    assert not errors, errors


if __name__ == "__main__":
    with servers(), sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            check(browser.new_page(viewport={"width": 390, "height": 800}))
        finally:
            browser.close()
    print("Registration, first login, library, recovery and replay passed.")
