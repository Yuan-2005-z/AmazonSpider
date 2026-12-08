# -*- coding: utf-8 -*-
"""页面解析层。

设计依据（调研结论）：
- 搜索页容器 div[data-component-type="s-search-result"] 跨站点最稳定
- 每个字段提供多级 fallback 选择器（借鉴 ecom-scraper / Selectorlib）
- 选择器与流程代码分离，集中在 SELECTORS 常量
- 兼容 2024-2026 新旧版页面结构
"""

import re

from bs4 import BeautifulSoup

# ---------------- 选择器表 ----------------
SEARCH_CARD = [
    'div[data-component-type="s-search-result"]',
    "div.s-result-item[data-asin]",
]

SELECTORS = {
    "search": {
        "title": ["h2 span", "h2 a span", "h2 a", "a h2 span", "span.a-size-medium.a-color-base.a-text-normal"],
        "price": [".a-price .a-offscreen", ".a-price-whole", "span.a-price > span.a-offscreen"],
        "rating": ["i.a-icon-star-small span.a-icon-alt", "i.a-icon-star span.a-icon-alt", "span.a-icon-alt"],
        "reviews": ["span.a-size-base.s-underline-text", "a[href*='customerReviews'] span", "span.a-size-base"],
        "reviews_aria": ["a[aria-label*='rating']", "[aria-label*='rating']", "[aria-label*='Bewertung']"],
        "image": ["img.s-image", "img"],
        "link": ["h2 a", "a.a-link-normal.s-no-outline", "a.a-link-normal"],
    },
    "product": {
        "title": ["#productTitle", "#title", "h1#title span"],
        "price": [
            "#corePrice_feature_div .a-offscreen",
            "#corePriceDisplay_desktop_feature_div .a-offscreen",
            "#priceblock_ourprice",
            "#priceblock_dealprice",
            "#price_inside_buybox",
            ".a-price .a-offscreen",
        ],
        "rating": ["#acrPopover", "span[data-hook='rating-out-of-text']", "i.a-icon-star span.a-icon-alt"],
        "reviews": ["#acrCustomerReviewText", "span[data-hook='total-review-count']"],
        "brand": ["#bylineInfo", "tr.po-brand td.a-span9 span", "tr.po-brand .a-span9",
                  "#brand", "a#bylineInfo"],
        "availability": ["#availability span", "#availability"],
        "seller": ["#sellerProfileTriggerId", "#merchant-info", "#tabular-buybox .tabular-buybox-text"],
        "image": ["#landingImage", "#imgTagWrapperId img", "#main-image-container img"],
    },
    "review": {
        "title": ["[data-hook='review-title'] span:not(.a-icon-alt)", "[data-hook='review-title']"],
        "rating": ["[data-hook='review-star-rating'] span.a-icon-alt", "i.review-rating span.a-icon-alt", "span.a-icon-alt"],
        "date": ["[data-hook='review-date']"],
        "author": [".a-profile-name"],
        "verified": ["[data-hook='avp-badge']"],
        "body": ["[data-hook='review-body'] span", "[data-hook='review-body']"],
        "helpful": ["[data-hook='helpful-vote-statement']"],
    },
}

_INVISIBLE = re.compile(r"[‎‏⁦-⁩ ]")


def _clean(text):
    if not text:
        return ""
    text = _INVISIBLE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _first_text(node, selectors):
    for sel in selectors:
        try:
            el = node.select_one(sel)
        except Exception:
            continue
        if el is not None:
            txt = _clean(el.get_text(" ", strip=True))
            if txt:
                return txt
    return ""


def _first_attr(node, selectors, attr):
    for sel in selectors:
        try:
            el = node.select_one(sel)
        except Exception:
            continue
        if el is not None:
            val = el.get(attr)
            if isinstance(val, list):
                val = " ".join(val)
            if val:
                return val.strip()
    return ""


def _extract_rating(text):
    if not text:
        return ""
    m = re.search(r"([\d.,]+)\s*(?:out of|von|sur|su|de|/)\s*5", text, re.I)
    if m:
        return m.group(1).replace(",", ".")
    m = re.search(r"([\d.,]+)", text)
    return m.group(1).replace(",", ".") if m else ""


def _extract_count(text):
    if not text:
        return ""
    m = re.search(r"([\d][\d.,\s]*)", text)
    if not m:
        return ""
    digits = re.sub(r"[^\d]", "", m.group(1))
    return digits or ""


def _abs_url(base: str, href: str) -> str:
    if not href:
        return ""
    if href.startswith("http"):
        return href.split("?")[0]
    if href.startswith("/"):
        return base + href
    return base + "/" + href


def _parse_product_asin(text: str) -> str:
    m = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", text or "")
    return m.group(1) if m else ""


def make_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


# ---------------- 搜索页 ----------------
def parse_search(html: str, base_url: str):
    soup = make_soup(html)
    cards = []
    seen_nodes = set()
    for sel in SEARCH_CARD:
        for card in soup.select(sel):
            if id(card) in seen_nodes:
                continue
            seen_nodes.add(id(card))
            cards.append(card)

    items = []
    position = 0
    for card in cards:
        asin = (card.get("data-asin") or "").strip()
        if not asin:
            asin = _parse_product_asin(
                _first_attr(card, SELECTORS["search"]["link"], "href")
            )
        if not asin or len(asin) != 10:
            continue

        title = _first_text(card, SELECTORS["search"]["title"])
        if not title:
            continue

        position += 1
        card_text = card.get_text(" ", strip=True)
        sponsored = any(
            marker in card_text
            for marker in ("Sponsored", "Gesponsert", "Sponsorisé", "Patrocinado", "スポンサー")
        ) or bool(card.select(".s-sponsored-label-text, .puis-sponsored-label-text"))

        price = _first_text(card, SELECTORS["search"]["price"])
        rating_text = _first_attr(card, SELECTORS["search"]["rating"], "title") or _first_text(
            card, SELECTORS["search"]["rating"]
        )
        # 评论数：优先取 aria-label="150,794 ratings"，显示文本 "(150.7K)" 会丢精度
        reviews_text = ""
        for el in card.select("[aria-label]"):
            aria = el.get("aria-label", "")
            m = re.search(r"([\d.,]+)\s*(?:ratings?|Bewertungen|évaluations|valoraciones)",
                          aria, re.I)
            if m and "out of" not in aria.lower():
                reviews_text = m.group(1)
                break
        if not reviews_text:
            reviews_text = _first_text(card, SELECTORS["search"]["reviews"])

        # 统一规范化为商品详情链接，避免 /ref= 跟踪参数造成重复
        link = f"{base_url}/dp/{asin}"

        items.append({
            "ASIN": asin,
            "标题": title,
            "价格": price,
            "评分": _extract_rating(rating_text),
            "评论数": _extract_count(reviews_text),
            "广告": "是" if sponsored else "否",
            "图片": _first_attr(card, SELECTORS["search"]["image"], "src"),
            "链接": link,
            "_position": position,
        })
    return items


# ---------------- 商品详情 ----------------
def parse_product(html: str, base_url: str, asin: str = ""):
    soup = make_soup(html)
    title = _first_text(soup, SELECTORS["product"]["title"])
    if not title:
        return None

    price = _first_text(soup, SELECTORS["product"]["price"])

    rating_el = soup.select_one("#acrPopover")
    rating_text = ""
    if rating_el is not None:
        rating_text = rating_el.get("title") or _clean(rating_el.get_text(" ", strip=True))
    if not rating_text:
        rating_text = _first_text(soup, ["span[data-hook='rating-out-of-text']", "i.a-icon-star span.a-icon-alt"])

    reviews_text = _first_text(soup, SELECTORS["product"]["reviews"])

    bullets = []
    for li in soup.select("#feature-bullets li span.a-list-item, #feature-bullets li"):
        txt = _clean(li.get_text(" ", strip=True))
        if txt and txt not in bullets:
            bullets.append(txt)
    bullets = bullets[:8]

    imgs = []
    img_el = soup.select_one("#landingImage")
    if img_el is not None:
        for key in ("data-old-hires", "data-a-dynamic-image", "src"):
            val = img_el.get(key)
            if val:
                if key == "data-a-dynamic-image":
                    m = re.search(r'"(https://[^"]+)"', val)
                    if m:
                        imgs.append(m.group(1))
                else:
                    imgs.append(val)
                if imgs:
                    break

    # 畅销排名：兼容 th.prodDetSectionEntry 表格与 detailBullets 列表两种结构
    bsr = ""
    rank_keys = ("Best Sellers Rank", "Bestseller-Rang", "Classement des meilleures ventes",
                 "排名", "ランキング")
    for node in soup.select("th.prodDetSectionEntry, #detailBullets_feature_div li span.a-text-bold"):
        txt = _clean(node.get_text(" ", strip=True))
        if any(k in txt for k in rank_keys):
            tr = node.find_parent("tr")
            bsr = _clean(tr.get_text(" ", strip=True)) if tr else txt
            bsr = re.sub(r"\s+", " ", bsr).replace("Best Sellers Rank", "", 1).strip(" :")
            break
    if not bsr:
        for node in soup.select("#detailBullets_feature_div li"):
            txt = _clean(node.get_text(" ", strip=True))
            if any(k in txt for k in rank_keys):
                bsr = txt
                break

    link = f"{base_url}/dp/{asin}" if asin else ""

    return {
        "ASIN": asin or _parse_product_asin(html),
        "标题": title,
        "价格": price,
        "评分": _extract_rating(rating_text),
        "评论数": _extract_count(reviews_text),
        "品牌": _first_text(soup, SELECTORS["product"]["brand"]),
        "库存状态": _first_text(soup, SELECTORS["product"]["availability"]),
        "卖家": _first_text(soup, SELECTORS["product"]["seller"]),
        "主图": imgs[0] if imgs else "",
        "五点描述": " | ".join(bullets),
        "链接": link,
        "_bsr": bsr,
    }


# ---------------- 评论页 ----------------
def parse_reviews(html: str, base_url: str, asin: str, page: int = 1):
    soup = make_soup(html)
    reviews = soup.select("[data-hook='review']")
    items = []
    for r in reviews:
        body = _first_text(r, SELECTORS["review"]["body"])
        title = _first_text(r, SELECTORS["review"]["title"])
        if not body and not title:
            continue
        rid = (r.get("id") or "").replace("review_", "").strip()
        if not rid:
            rid = f"{asin}-{page}-{len(items)}"
        items.append({
            "ASIN": asin,
            "评论ID": rid,
            "标题": title,
            "评分": _extract_rating(_first_text(r, SELECTORS["review"]["rating"])),
            "日期": _first_text(r, SELECTORS["review"]["date"]),
            "作者": _first_text(r, SELECTORS["review"]["author"]),
            "已验证": "是" if r.select_one("[data-hook='avp-badge']") else "否",
            "有用数": _extract_count(_first_text(r, SELECTORS["review"]["helpful"])),
            "页码": page,
            "内容": body,
            "链接": f"{base_url}/gp/customer-reviews/{rid}" if rid and not rid.startswith(asin) else f"{base_url}/dp/{asin}",
        })
    return items


# ---------------- 页面有效性判断 ----------------
def page_kind(html: str) -> str:
    """判断返回页面属于哪种类型，用于空壳检测（扫描全文，兼容超长详情页）。"""
    if not html:
        return "empty"
    if 'data-component-type="s-search-result"' in html:
        return "search"
    if 'id="productTitle"' in html or 'id=\'productTitle\'' in html:
        return "product"
    if 'data-hook="review"' in html:
        return "review"
    if "No results for" in html or "did not match any products" in html:
        return "search-empty"
    if "There are no reviews" in html or "No customer reviews" in html:
        return "review-empty"
    if len(html) < 8000:
        return "shell"
    return "unknown"
