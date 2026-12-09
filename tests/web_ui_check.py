# -*- coding: utf-8 -*-
"""用 Playwright 驱动本机 Edge，验证 Web 版表单 -> 任务 -> 结果/下载的完整链路。

前置：先启动 `python web_main.py --port 8765 --no-browser`
运行：python tests/web_ui_check.py [--url http://127.0.0.1:8765/] [--shot docs/web-live.png]
"""

import argparse
import sys
import time

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8765/")
    parser.add_argument("--shot", default="docs/web-live.png")
    parser.add_argument("--keyword", default="phone case")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        page.goto(args.url, wait_until="networkidle")
        page.wait_for_function(
            "() => document.querySelector('#taskType').options.length > 0", timeout=15000)

        # Cookie 弹窗
        page.click("#cookieImportBtn")
        page.wait_for_selector("#cookieModal:not(.hidden)", timeout=5000)
        page.wait_for_timeout(500)
        modal_shot = args.shot.replace(".png", "-cookie.png")
        page.screenshot(path=modal_shot)
        print("cookie modal ->", modal_shot)
        page.click("#cookieClose")

        # 填写表单并启动
        page.fill("#lines", args.keyword)
        page.select_option("#engine", label="Scrapling HTTP（指纹伪装）")
        page.click("#startBtn")
        print("task started")

        deadline = time.time() + args.timeout
        status = ""
        while time.time() < deadline:
            status = page.inner_text("#statusBadge")
            if status in ("已完成", "失败", "已停止"):
                break
            page.wait_for_timeout(1000)

        page.wait_for_timeout(1200)
        page.screenshot(path=args.shot)
        print("status:", status)
        print("items:", page.inner_text("#statItems"))
        print("downloads:", page.is_visible("#downloads"))
        print("console errors:", errors or "none")

        ok = status == "已完成" and int(page.inner_text("#statItems") or 0) > 0
        browser.close()
        if not ok:
            print("FAILED")
            return 1
        print("OK")
        return 0


if __name__ == "__main__":
    sys.exit(main())
