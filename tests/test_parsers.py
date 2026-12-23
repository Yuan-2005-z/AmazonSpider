# -*- coding: utf-8 -*-
"""解析器离线测试：用合成 HTML 验证字段提取，不需要联网。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.parsers import page_kind, parse_product, parse_reviews, parse_search  # noqa: E402
from app.engine import normalize_asins  # noqa: E402

SEARCH_HTML = """
<html><body>
<div data-component-type="s-search-result" data-asin="B0TEST0001">
  <h2><a class="a-link-normal" href="/dp/B0TEST0001/ref=sr_1_1"><span>测试商品一号</span></a></h2>
  <span class="a-price"><span class="a-offscreen">$19.99</span></span>
  <i class="a-icon a-icon-star-small"><span class="a-icon-alt">4.5 out of 5 stars</span></i>
  <span class="a-size-base s-underline-text">1,234</span>
  <img class="s-image" src="https://m.media-amazon.com/images/I/aaa.jpg">
  <span class="s-sponsored-label-text">Sponsored</span>
</div>
<div data-component-type="s-search-result" data-asin="B0TEST0002">
  <h2><a href="https://www.amazon.com/dp/B0TEST0002"><span>测试商品二号</span></a></h2>
  <span class="a-price"><span class="a-offscreen">€25,50</span></span>
  <i class="a-icon-star-small"><span class="a-icon-alt">3 out of 5 stars</span></i>
  <span class="a-size-base s-underline-text">8</span>
  <img class="s-image" src="https://m.media-amazon.com/images/I/bbb.jpg">
</div>
<div data-component-type="s-search-result" data-asin="">广告横幅无ASIN</div>
</body></html>
"""

PRODUCT_HTML = """
<html><body>
<span id="productTitle">  测试详情商品  </span>
<div id="corePrice_feature_div"><span class="a-price"><span class="a-offscreen">$99.00</span></span></div>
<span id="acrPopover" title="4.7 out of 5 stars"><span class="a-icon-alt">4.7 out of 5 stars</span></span>
<span id="acrCustomerReviewText">2,345 ratings</span>
<a id="bylineInfo">Brand: TestBrand</a>
<div id="availability"><span>In Stock</span></div>
<span id="sellerProfileTriggerId">TestSeller</span>
<img id="landingImage" data-old-hires="https://m.media-amazon.com/images/I/main.jpg" src="small.jpg">
<ul id="feature-bullets">
  <li><span class="a-list-item">卖点一</span></li>
  <li><span class="a-list-item">卖点二</span></li>
</ul>
<div id="detailBullets_feature_div">
  <li>Best Sellers Rank: #1,234 in Electronics</li>
</div>
</body></html>
"""

REVIEW_HTML = """
<html><body>
<div data-hook="review" id="review_R1ABC">
  <span class="a-profile-name">张三</span>
  <i data-hook="review-star-rating"><span class="a-icon-alt">5.0 out of 5 stars</span></i>
  <a data-hook="review-title"><span>很好用</span></a>
  <span data-hook="review-date">Reviewed in the United States on January 1, 2026</span>
  <span data-hook="avp-badge">Verified Purchase</span>
  <span data-hook="review-body"><span>产品符合预期，物流很快。</span></span>
  <span data-hook="helpful-vote-statement">12 people found this helpful</span>
</div>
<div data-hook="review" id="review_R2ABC">
  <span class="a-profile-name">李四</span>
  <i data-hook="review-star-rating"><span class="a-icon-alt">2.0 out of 5 stars</span></i>
  <a data-hook="review-title"><span>一般</span></a>
  <span data-hook="review-date">Reviewed in Germany on 2026-02-02</span>
  <span data-hook="review-body"><span>价格偏高。</span></span>
</div>
</body></html>
"""


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    base = "https://www.amazon.com"

    kind = page_kind(SEARCH_HTML)
    check(kind == "search", f"搜索页类型错误: {kind}")
    items = parse_search(SEARCH_HTML, base)
    check(len(items) == 2, f"搜索应解析 2 条，实际 {len(items)}")
    a = items[0]
    check(a["ASIN"] == "B0TEST0001", a)
    check(a["标题"] == "测试商品一号", a)
    check(a["价格"] == "$19.99", a)
    check(a["评分"] == "4.5", a)
    check(a["评论数"] == "1234", a)
    check(a["广告"] == "是", a)
    check(a["链接"].endswith("/dp/B0TEST0001"), a["链接"])
    b = items[1]
    check(b["广告"] == "否", b)
    check(b["评分"] == "3", b)
    check(b["评论数"] == "8", b)

    kind = page_kind(PRODUCT_HTML)
    check(kind == "product", f"详情页类型错误: {kind}")
    p = parse_product(PRODUCT_HTML, base, "B0TEST0001")
    check(p is not None, "详情解析为空")
    check(p["标题"] == "测试详情商品", p)
    check(p["价格"] == "$99.00", p)
    check(p["评分"] == "4.7", p)
    check(p["评论数"] == "2345", p)
    check(p["品牌"].startswith("Brand"), p)
    check(p["库存状态"] == "In Stock", p)
    check(p["卖家"] == "TestSeller", p)
    check(p["主图"].endswith("main.jpg"), p)
    check("卖点一" in p["五点描述"] and "卖点二" in p["五点描述"], p)
    check("Best Sellers Rank" in p["_bsr"], p)
    check(p["链接"] == "https://www.amazon.com/dp/B0TEST0001", p)

    kind = page_kind(REVIEW_HTML)
    check(kind == "review", f"评论页类型错误: {kind}")
    reviews = parse_reviews(REVIEW_HTML, base, "B0TEST0001", page=2)
    check(len(reviews) == 2, f"评论应解析 2 条，实际 {len(reviews)}")
    r = reviews[0]
    check(r["评论ID"] == "R1ABC", r)
    check(r["标题"] == "很好用", r)
    check(r["评分"] == "5.0", r)
    check(r["作者"] == "张三", r)
    check(r["已验证"] == "是", r)
    check(r["有用数"] == "12", r)
    check(r["页码"] == 2, r)
    check(reviews[1]["已验证"] == "否", reviews[1])

    check(page_kind("<html><body>&nbsp;</body></html>") == "shell", "空壳页未识别")
    check(page_kind("") == "empty", "空页未识别")
    check(page_kind("<html><body>No results for xyz</body></html>") == "search-empty", "空结果未识别")

    asins = normalize_asins([
        "B003H3DHEI",
        "https://www.amazon.com/mh/?_encoding=UTF8&s=B003H3DHEI&ip=false",
        "https://www.amazon.com/Some-Title/dp/B0TEST0001/ref=x",
        "https://www.amazon.com/gp/aw/d/B0TEST0002?psc=1",
        "https://www.amazon.com/product-reviews/B0TEST0003/?pageNumber=1",
        "https://www.amazon.com/gp/product/B0TEST0004",
        "https://www.amazon.com/anything?foo=B0TEST0005&bar=1",
        "invalid-line",
    ])
    check(asins == ["B003H3DHEI", "B0TEST0001", "B0TEST0002", "B0TEST0003", "B0TEST0004", "B0TEST0005"], asins)

    print("全部解析测试通过：搜索 2 条 / 详情 11 字段 / 评论 2 条 / 类型判定 6 项 / ASIN 6 种格式")


if __name__ == "__main__":
    main()
