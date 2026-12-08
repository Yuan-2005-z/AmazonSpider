# -*- coding: utf-8 -*-
"""端到端测试：引擎 → 解析 → 去重 → 导出（CSV/Excel/JSON/SQLite）。"""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import DEFAULT_SITE, TASK_PRODUCT, TASK_SEARCH  # noqa: E402
from app.engine import ScrapeEngine, TaskConfig  # noqa: E402
from app.fetcher import auto_detect_camoufox  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def run_case(name, cfg):
    done = threading.Event()
    holder = {}

    def on_done(summary, files):
        holder["summary"] = summary
        holder["files"] = files
        done.set()

    engine = ScrapeEngine(
        cfg,
        on_log=lambda m, l="info": print(f"  [{l}] {m}"),
        on_progress=lambda d, t: None,
        on_items=lambda items, task: None,
        on_done=on_done,
    )
    t0 = time.time()
    engine.start()
    if not done.wait(timeout=600):
        print(f"{name}: 超时")
        engine.stop()
        return False
    s = holder["summary"]
    print(f"{name}: {time.time()-t0:.1f}s | 数据 {s.get('items')} | 失败 {s.get('failed')} "
          f"| 重复 {s.get('duplicates')} | 验证码 {s.get('blocked')} | 文件 {len(holder['files'])}")
    for f in holder["files"]:
        print("   ", f, os.path.getsize(f), "bytes")
    return s.get("items", 0) > 0


def main():
    os.makedirs(OUT, exist_ok=True)
    base = dict(
        site_key=DEFAULT_SITE,
        workers=2,
        timeout=60,
        retries=2,
        delay_min=0.5,
        delay_max=1.2,
        output_dir=OUT,
        formats=["CSV", "EXCEL", "JSON", "SQLITE"],
    )

    print("=== 1. HTTP 引擎：搜索 ===")
    ok1 = run_case("HTTP 搜索", TaskConfig(
        task_type=TASK_SEARCH, keywords=["usb cable"], pages=1,
        engine="http", filename="e2e_http_search", **base))

    print("\n=== 2. HTTP 引擎：详情 ===")
    ok2 = run_case("HTTP 详情", TaskConfig(
        task_type=TASK_PRODUCT, asins=["B07DC5PPFV"], pages=1,
        engine="http", filename="e2e_http_product", **base))

    print("\n=== 3. Camoufox 引擎：搜索 ===")
    ok3 = run_case("Camoufox 搜索", TaskConfig(
        task_type=TASK_SEARCH, keywords=["usb cable"], pages=1,
        engine="camoufox", camoufox_path=auto_detect_camoufox(),
        workers=1, delay_min=0.5, delay_max=1.0,
        site_key=DEFAULT_SITE, timeout=60, retries=2,
        output_dir=OUT, formats=["CSV", "EXCEL"], filename="e2e_camoufox_search"))

    print("\n结果:", {"http_search": ok1, "http_product": ok2, "camoufox_search": ok3})


if __name__ == "__main__":
    main()
