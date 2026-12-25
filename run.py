#!/usr/bin/env python3
"""RecallOS launcher — starts the FastAPI backend and Next.js frontend together.

Usage:
    python run.py                  # install deps, start both, open browser
    python run.py --no-install     # skip install (fast restart, deps present)
    python run.py --no-browser     # same, without opening a browser tab
    python run.py --backend-port 8001 --frontend-port 3001

A first-time user needs nothing but Python, uv, and Node.js installed:
dependencies are installed automatically (and `.env` is created from
`.env.example` if missing) before the servers start.

Stop everything with Ctrl+C. No extra terminal windows are opened; both
services log into this one console, colour-coded by source.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
API_DIR = ROOT / "apps" / "api"
WEB_DIR = ROOT / "apps" / "web"

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# --- ANSI colours -----------------------------------------------------------
RESET = "\033[0m"
DIM = "\033[2m"
BOLD = "\033[1m"
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
CYAN = "\033[96m"
WHITE = "\033[97m"
GRAY = "\033[90m"

PRINT_LOCK = threading.Lock()
STOP_EVENT = threading.Event()
STOP_LOCK = threading.Lock()
STOPPED = False
PROCESSES: list[tuple[str, subprocess.Popen]] = []
WIDTH = 68


def enable_ansi() -> None:
    """Enable ANSI colours + UTF-8 output in the Windows console."""
    for stream in (sys.stdout, sys.stderr):
        # Best-effort: redirected/legacy streams may not support reconfigure.
        with suppress(AttributeError, OSError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    if not IS_WINDOWS:
        return
    # Best-effort: Windows Terminal / modern PowerShell handle ANSI anyway.
    with suppress(AttributeError, OSError):
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleOutputCP(
            65001
        )  # UTF-8 so box-drawing renders in legacy consoles too
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)


def emit(tag: str, message: str, color: str = WHITE) -> None:
    with PRINT_LOCK:
        stamp = datetime.now().strftime("%H:%M:%S")
        print(f"{DIM}{stamp}{RESET} {color}[{tag:<8}]{RESET} {message}", flush=True)


def system(message: str, color: str = WHITE) -> None:
    emit("SYSTEM", message, color)


def panel(title: str, lines: list[tuple[str, str]], accent: str = CYAN) -> None:
    """Print a bordered box. `lines` is a list of (label, value) pairs."""
    print(f"{accent}{BOLD}╔{'═' * WIDTH}╗{RESET}")
    print(f"{accent}{BOLD}║ {title[: WIDTH - 1]:<{WIDTH - 1}}║{RESET}")
    print(f"{accent}╠{'═' * WIDTH}╣{RESET}")
    for label, value in lines:
        text = f"  {label:<12} {value}"[:WIDTH]
        print(f"{accent}║{RESET}{text:<{WIDTH}}{accent}║{RESET}")
    print(f"{accent}╚{'═' * WIDTH}╝{RESET}")


def print_banner(args: argparse.Namespace) -> None:
    frontend_url = f"http://localhost:{args.frontend_port}"
    backend_url = f"http://{args.host}:{args.backend_port}"
    print(f"{BOLD}{CYAN}")
    print("╔" + "═" * WIDTH + "╗")
    print("║" + "  RecallOS — Development Server".ljust(WIDTH) + "║")
    print("║" + "  Read in any language · Think in your own words".ljust(WIDTH) + "║")
    print("╚" + "═" * WIDTH + "╝")
    print(RESET, end="")
    panel(
        "HOW TO USE",
        [
            ("1. OPEN", frontend_url),
            ("2. SIGN UP", "Register → complete onboarding"),
            ("3. LIBRARY", "Upload a PDF, then press Read"),
            ("4. STOP", "Press Ctrl+C — stops both servers"),
        ],
    )
    panel(
        "URLS",
        [
            ("Frontend", frontend_url),
            ("Backend", backend_url),
            ("API docs", f"{backend_url}/docs"),
            ("Health", f"{backend_url}/api/v1/health/ready"),
        ],
        accent=GREEN,
    )
    print(
        f"  {DIM}Backend logs CYAN · Frontend logs BLUE · "
        f"Errors RED · Warnings YELLOW{RESET}\n"
    )


# --- Pre-flight checks ------------------------------------------------------


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def check_setup(args: argparse.Namespace) -> None:
    if not API_DIR.is_dir():
        raise RuntimeError(f"Backend folder not found: {API_DIR}")
    if not WEB_DIR.is_dir():
        raise RuntimeError(f"Frontend folder not found: {WEB_DIR}")
    if not shutil.which("uv"):
        raise RuntimeError(
            "'uv' not found on PATH. Install it: https://docs.astral.sh/uv/"
        )
    if not shutil.which("npm"):
        raise RuntimeError(
            "'npm' not found on PATH. Install Node.js: https://nodejs.org/"
        )
    for label, port, flag in (
        ("Backend", args.backend_port, "--backend-port"),
        ("Frontend", args.frontend_port, "--frontend-port"),
    ):
        if port_in_use(port):
            raise RuntimeError(
                f"Port {port} ({label.lower()}) is already in use — close that "
                f"program or pass {flag} <free port>."
            )
    env_file, env_example = ROOT / ".env", ROOT / ".env.example"
    if not env_file.is_file() and env_example.is_file():
        shutil.copyfile(env_example, env_file)
        system(
            "Created .env from .env.example (mock AI mode by default — "
            "add your Sarvam key there to go live).",
            GREEN,
        )
    if args.frontend_port != 3000:
        system(
            "Custom frontend port: the API's CORS allows only :3000, "
            "so browser calls from this port may be blocked.",
            YELLOW,
        )


# --- Log streaming ----------------------------------------------------------


def classify_line(service: str, line: str) -> str:
    lower = line.lower()
    if any(
        w in lower
        for w in ("traceback", "exception", " error", "error:", "failed", "fatal")
    ):
        return RED
    if any(w in lower for w in ("warning", "warn:", "deprecated")):
        return YELLOW
    if '"' in line and any(
        c in line for c in ('" 2', '" 3')
    ):  # uvicorn 2xx/3xx access log
        return GREEN
    if '"' in line and any(c in line for c in ('" 4', '" 5')):
        return RED
    if service == "BACKEND":
        if any(
            w in lower
            for w in ("startup complete", "started server process", "running on")
        ):
            return GREEN
        return CYAN
    if any(w in lower for w in ("ready", "compiled", "✓", "local:")):
        return GREEN
    return BLUE


def stream_output(service: str, process: subprocess.Popen) -> None:
    assert process.stdout is not None
    try:
        for raw in iter(process.stdout.readline, ""):
            if STOP_EVENT.is_set():
                break
            line = raw.rstrip("\r\n")
            if line:
                emit(service, line, classify_line(service, line))
    except (OSError, ValueError):
        pass
    finally:
        with suppress(OSError, ValueError):
            process.stdout.close()


# --- Process management -----------------------------------------------------


def start_service(
    service: str, folder: Path, command: str, extra_env: dict[str, str]
) -> subprocess.Popen:
    """Run `command` in `folder`, merging its output into this console."""
    system(f"Starting {service.lower()} in {folder}", YELLOW)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", **extra_env}
    kwargs: dict[str, Any] = {
        "cwd": str(folder),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
        "env": env,
    }
    if IS_WINDOWS:
        # uv/npm are .cmd shims on Windows; cmd.exe resolves them reliably.
        kwargs["creationflags"] = CREATE_NO_WINDOW
        argv = ["cmd.exe", "/d", "/s", "/c", command]
    else:
        kwargs["start_new_session"] = True
        argv = ["sh", "-c", command]
    process = subprocess.Popen(argv, **kwargs)
    PROCESSES.append((service, process))
    threading.Thread(
        target=stream_output,
        args=(service, process),
        name=f"{service.lower()}-log-reader",
        daemon=True,
    ).start()
    return process


def stop_services() -> None:
    global STOPPED
    with STOP_LOCK:
        if STOPPED:
            return
        STOPPED = True
    STOP_EVENT.set()
    system("Stopping frontend and backend…", YELLOW)
    for _service, process in reversed(PROCESSES):
        if process.poll() is not None:
            continue
        try:
            if IS_WINDOWS:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    creationflags=CREATE_NO_WINDOW,
                )
            else:
                os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            with suppress(OSError):
                process.terminate()
    for _service, process in PROCESSES:
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            with suppress(OSError):
                process.kill()
    system("All services stopped. Bye!", GREEN)


def wait_ready(name: str, url: str, process: subprocess.Popen, timeout: int) -> bool:
    """Poll `url` until it answers or the child process dies."""
    system(f"Waiting for {name.lower()} at {url} …", GRAY)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not STOP_EVENT.is_set():
        if process.poll() is not None:
            emit(
                name,
                f"process exited early (code {process.returncode}) — see log above.",
                RED,
            )
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    system(f"{name} is ready ✓", GREEN)
                    return True
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(1)
    system(f"{name} did not become ready within {timeout}s.", RED)
    return False


# --- Main -------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="run.py", description="Start the RecallOS backend + frontend together."
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="Backend bind host (default: 127.0.0.1)"
    )
    parser.add_argument(
        "--backend-port", type=int, default=8000, help="Backend port (default: 8000)"
    )
    parser.add_argument(
        "--frontend-port", type=int, default=3000, help="Frontend port (default: 3000)"
    )
    parser.add_argument(
        "--no-install",
        action="store_true",
        help="Skip `uv sync` + `npm install` (only when dependencies "
        "are already installed — a first run must install them)",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not open the browser when ready"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Seconds to wait for each service, install included (default: 600)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    enable_ansi()
    print_banner(args)

    try:
        check_setup(args)
    except RuntimeError as exc:
        system(f"Setup error: {exc}", RED)
        return 1

    signal.signal(signal.SIGTERM, lambda *_: STOP_EVENT.set())

    # Always install by default so a brand-new clone (no .venv / node_modules)
    # just works; --no-install is the explicit fast-restart opt-out.
    install_backend = install_frontend = not args.no_install
    if install_backend:
        system(
            "Installing dependencies — first run can take a few minutes "
            "(uv sync + npm install)…",
            YELLOW,
        )
    backend_url = f"http://{args.host}:{args.backend_port}"
    frontend_url = f"http://localhost:{args.frontend_port}"

    backend_cmd = (
        ("uv sync --extra dev && " if install_backend else "")
        + f"uv run uvicorn app.main:app --host {args.host} --port {args.backend_port} "
        "--reload --access-log"
    )
    backend = start_service("BACKEND", API_DIR, backend_cmd, {})
    if not wait_ready(
        "Backend", f"{backend_url}/api/v1/health/ready", backend, args.timeout
    ):
        stop_services()
        return 1

    frontend_cmd = ("npm install && " if install_frontend else "") + "npm run dev"
    if args.frontend_port != 3000:  # package.json already pins :3000
        frontend_cmd += f" -- --port {args.frontend_port}"
    # Point the browser-side API calls at this backend unless the user set one.
    web_env = {
        "NEXT_PUBLIC_API_URL": os.environ.get("NEXT_PUBLIC_API_URL", backend_url)
    }
    frontend = start_service("FRONTEND", WEB_DIR, frontend_cmd, web_env)
    if not wait_ready("Frontend", frontend_url, frontend, args.timeout):
        stop_services()
        return 1

    panel(
        "RECALL OS IS READY",
        [
            ("Open app", frontend_url),
            ("API docs", f"{backend_url}/docs"),
            ("Stop", "Ctrl+C"),
        ],
        accent=GREEN,
    )
    if not args.no_browser:
        system(f"Opening {frontend_url} in your browser…", BLUE)
        webbrowser.open(frontend_url)

    reported: set[str] = set()
    try:
        while not STOP_EVENT.is_set():
            time.sleep(0.5)
            for service, process in PROCESSES:
                code = process.poll()
                if code is not None and service not in reported:
                    reported.add(service)
                    system(
                        f"{service} exited with code {code} — "
                        "shutting down the other service.",
                        RED if code else YELLOW,
                    )
                    stop_services()
                    return code or 1
    except KeyboardInterrupt:
        print()
        system("Ctrl+C received.", YELLOW)
    finally:
        stop_services()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
