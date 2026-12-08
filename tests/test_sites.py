# -*- coding: utf-8 -*-
"""多站点可用性测试：每个站点抓 1 页搜索，间隔冷却。"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import SITES  # noqa: E402
from app.fetcher import Fetcher  # noqa: E402
from app.parsers import page_kind, parse_search  # noqa: E402

TARGETS = [
    "美国 (amazon.com)",
    "日本 (amazon.co.jp)",
    "德国 (amazon.de)",
    "英国 (amazon.co.uk)",
    "加拿大 (amazon.ca)",
]


def main():
    for site in TARGETS:
        domain, lang = SITES[site]
        base = f"https://{domain}"
        print(f"\n=== {site} ({domain}) ===")
        f = Fetcher(lang, retries=2, timeout=45, delay_min=1.0, delay_max=2.0,
                    log=lambda m, l="info": print(f"  [{l}] {m}"),
                    warmup_url=base + "/")
        try:
            f.warmup(base + "/")
            html, err = f.get(f"{base}/s?k=usb+cable&page=1", expect="search",
                              referer=base + "/")
            kind = page_kind(html or "")
            items = parse_search(html or "", base) if html else []
            print(f"  err={err!r} len={len(html or '')} kind={kind} 解析={len(items)}")
            for it in items[:2]:
                print(f"    {it['ASIN']} {it['标题'][:50]} | {it['价格']} | {it['评分']} | {it['评论数']}")
        except Exception as exc:
            print("  异常:", type(exc).__name__, exc)
        finally:
            f.close()
        time.sleep(6)


if __name__ == "__main__":
    main()
