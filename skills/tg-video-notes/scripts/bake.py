#!/usr/bin/env python3
"""Render a deterministic HTML page to PNG frames in headless Chromium (SwiftShader, no GPU).

Page contract: window.bake(t) draws time t in seconds and returns a PNG data URL;
window.baked === true once assets are loaded. The page's folder (or --root) is served over
local HTTP so ES modules load. Needs Playwright:

  uv run --with playwright python bake.py page.html frames/ --size 1280 --fps 30 --dur 3.4
"""
import argparse
import base64
import functools
import json
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="window.bake(t) -> PNG frames")
    ap.add_argument("page")
    ap.add_argument("out")
    ap.add_argument("--size", type=int, default=1280)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--dur", type=float, required=True)
    ap.add_argument("--root", help="folder to serve; default: the page's folder")
    ap.add_argument("--query", default="", help="extra query string for the page, e.g. size=1280")
    ap.add_argument("--chromium", help="browser executable when Playwright's own build is missing")
    a = ap.parse_args(argv)
    page_path = Path(a.page).resolve()
    root = Path(a.root).resolve() if a.root else page_path.parent
    url_path = "/" + page_path.relative_to(root).as_posix()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    n = int(round(a.fps * a.dur))
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path=a.chromium,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": a.size, "height": a.size})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}{url_path}?{a.query}")
            page.wait_for_function("window.baked === true", timeout=120000)
            if errors:
                raise RuntimeError(errors[0])
            for i in range(n):
                data = page.evaluate(f"window.bake({i / a.fps})")
                (out / f"{i:04d}.png").write_bytes(base64.b64decode(data.split(",", 1)[1]))
            browser.close()
    finally:
        server.shutdown()
    print(json.dumps({"frames": n, "out": str(out), "secs": round(time.time() - t0, 1)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
