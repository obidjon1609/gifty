"""Container entry point: the API plus, in live mode, the worker and the poller.

SQLite is a local file, so every process that shares it runs in one container.
If the API stops, the container stops. A stopped bot or worker is restarted.
"""

import os
import signal
import subprocess
import sys
import time
import urllib.request

from .config import Settings

RESTART_SECONDS = 5
MAX_RESTART_SECONDS = 60


def restart_delay(previous, uptime):
    if uptime >= MAX_RESTART_SECONDS:
        return RESTART_SECONDS
    return min(MAX_RESTART_SECONDS, max(RESTART_SECONDS, 2 * previous))


def background(cfg):
    if cfg.mode != "live":
        return []
    # In webhook mode updates arrive through the API, so there is no poller.
    bot = ["app.bot"] if cfg.transport == "polling" else []
    return bot + ["app.worker"]


def environment(source):
    env = dict(source)
    # Railway's edge terminates TLS and reaches the container from a non-local
    # address. Without this uvicorn ignores X-Forwarded-Proto and every page is 403.
    if env.get("RAILWAY_ENVIRONMENT_ID"):
        env.setdefault("FORWARDED_ALLOW_IPS", "*")
    return env


def python(*args):
    return subprocess.Popen([sys.executable, "-m", *args], env=environment(os.environ))


def healthy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2):
            return True
    except OSError:
        return False


def main():
    cfg = Settings()
    cfg.check()
    port = os.getenv("PORT") or "8000"
    api = python(
        "uvicorn",
        "app.main:create_app",
        "--factory",
        "--host",
        "0.0.0.0",
        "--port",
        port,
        "--proxy-headers",
        "--no-access-log",
    )
    children = {}
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True
        for child in [api, *children.values()]:
            child.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    # The API creates and upgrades the database before the others open it.
    while not stopping and api.poll() is None and not healthy(port):
        time.sleep(0.5)
    names = background(cfg)
    print(
        f"GIFTY_SERVE | transport={cfg.transport} | fon: {', '.join(names) or 'yo‘q'}",
        flush=True,
    )
    started = {}
    delays = {}
    retry_at = {}
    while api.poll() is None:
        for name in names:
            if stopping:
                break
            now = time.monotonic()
            child = children.get(name)
            if child:
                status = child.poll()
                if status is None:
                    continue
                del children[name]
                delay = restart_delay(delays.get(name, 0), now - started[name])
                delays[name] = delay
                retry_at[name] = now + delay
                print(
                    f"GIFTY_SERVE | {name} to‘xtadi | exit={status} | "
                    f"{delay} s dan keyin qayta ishga tushadi",
                    flush=True,
                )
            if now < retry_at.get(name, 0):
                continue
            started[name] = now
            children[name] = python(name)
        time.sleep(1)
    stop()
    for child in children.values():
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            child.kill()
    # A requested stop is a clean exit; anything else reports the API's failure.
    return 0 if api.returncode in (0, -signal.SIGTERM, -signal.SIGINT) else 1


if __name__ == "__main__":
    sys.exit(main())
