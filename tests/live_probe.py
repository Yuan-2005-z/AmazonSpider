# -*- coding: utf-8 -*-
"""真实网络探测：验证请求层与解析器在线上页面的表现。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.fetcher import Fetcher  # noqa: E402
from app.parsers import page_kind, parse_product, parse_reviews, parse_search  # noqa: E402

BASE = "https://www.amazon.com"
UA_LANG = "en-US,en;q=0.9"


def main():
    def log(msg, level="info"):
        print(f"[{level}] {msg}")

    f = Fetcher(UA_LANG, retries=2, delay_min=0.5, delay_max=1.2, log=log)
    print("curl_cffi:", f.__class__.__module__)

    print("\n--- 预热首页 ---")
    f.warmup(BASE + "/")

    print("\n--- 搜索页 ---")
    html, err = f.get(BASE + "/s?k=usb+cable&page=1", expect="search", referer=BASE + "/")
    print("err:", err, "| 长度:", len(html or ""), "| 类型:", page_kind(html or ""))
    if html:
        items = parse_search(html, BASE)
        print("解析条数:", len(items))
        for it in items[:3]:
            print("  ", it)

        if items:
            asin = items[0]["ASIN"]
            print("\n--- 详情页", asin, "---")
            phtml, perr = f.get(f"{BASE}/dp/{asin}", expect="product", referer=BASE + "/")
            print("err:", perr, "| 类型:", page_kind(phtml or ""))
            if phtml:
                p = parse_product(phtml, BASE, asin)
                if p:
                    print({k: (v[:80] if isinstance(v, str) else v) for k, v in p.items()})
                else:
                    print("详情解析为空")

            print("\n--- 评论页", asin, "---")
            rhtml, rerr = f.get(
                f"{BASE}/product-reviews/{asin}/?reviewerType=all_reviews&pageNumber=1",
                expect="review", referer=f"{BASE}/dp/{asin}")
            print("err:", rerr, "| 类型:", page_kind(rhtml or ""))
            if rhtml:
                reviews = parse_reviews(rhtml, BASE, asin, 1)
                print("评论条数:", len(reviews))
                for r in reviews[:2]:
                    print("  ", {k: (v[:60] if isinstance(v, str) else v) for k, v in r.items()})
            elif rerr == "LOGIN_WALL":
                print("评论页登录墙，测试详情页降级…")
                if phtml:
                    reviews = parse_reviews(phtml, BASE, asin, 1)
                    print("详情页评论条数:", len(reviews))

    f.close()


if __name__ == "__main__":
    main()
