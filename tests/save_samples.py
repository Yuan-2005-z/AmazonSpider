# -*- coding: utf-8 -*-
"""保存真实页面样本，便于线下分析选择器。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.fetcher import Fetcher  # noqa: E402
from app.parsers import parse_search  # noqa: E402

BASE = "https://www.amazon.com"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")
os.makedirs(OUT, exist_ok=True)


def dump(name, html):
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html or "")
    print("saved", path, len(html or ""))


def main():
    f = Fetcher("en-US,en;q=0.9", retries=2, delay_min=0.4, delay_max=1.0,
                log=lambda m, l="info": print(f"[{l}] {m}"))
    f.warmup(BASE + "/")

    shtml, err = f.get(BASE + "/s?k=usb+cable&page=1", expect="search", referer=BASE + "/")
    dump("search.html", shtml)
    items = parse_search(shtml or "", BASE)
    asin = items[0]["ASIN"] if items else "B07DC5PPFV"

    dhtml, derr = f.get(f"{BASE}/dp/{asin}", expect="product", referer=BASE + "/")
    dump("product.html", dhtml)
    print("detail err:", derr)

    rhtml, rerr = f.get(
        f"{BASE}/product-reviews/{asin}/?reviewerType=all_reviews",
        expect="review", referer=f"{BASE}/dp/{asin}")
    dump("reviews.html", rhtml)
    print("reviews err:", rerr)

    # 额外尝试：不带 pageNumber、带 ie=UTF8
    rhtml2, rerr2 = f.get(
        f"{BASE}/product-reviews/{asin}/?ie=UTF8&reviewerType=all_reviews&sortBy=recent",
        expect="review", referer=f"{BASE}/dp/{asin}")
    dump("reviews_alt.html", rhtml2)
    print("reviews_alt err:", rerr2, "len:", len(rhtml2 or ""))

    f.close()


if __name__ == "__main__":
    main()
