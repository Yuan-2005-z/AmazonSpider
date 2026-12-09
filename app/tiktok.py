# -*- coding: utf-8 -*-
"""TikTok Shop（美区）商品搜索。

路线参考了 GitHub 上的若干开源实现后自行实现：
- 页面数据链路：`GET https://shop.tiktok.com/us/s?q=...&__loader=(region)/(route_page_name)/page`
  直接返回页面同款 JSON，不需要 X-Bogus 签名。
- 商品在 `page_config.components_map[component_name=feed_list_search_word].component_data.products`。
- 翻页用 `load_more_params` 里的 offset / page_token（能力有限，拿不到就停）。
- 亚马逊式的 5 条兜底结果会被识别并重试；非美区出口会 404 或返回验证页。
"""

import json
import random
import re
import threading
import time
from urllib.parse import urlencode

from .config import COLUMNS_TIKTOK, TASK_TIKTOK
from .fetcher import HAS_CURL_CFFI, ProxyPool, curl_requests, parse_cookie_string, std_requests

SITE = "https://shop.tiktok.com"
STOREFRONT = SITE + "/us"
SEARCH_PATH = "/us/s"
ROUTE_SEARCH = "(region)/(route_page_name)/page"
FEED_COMPONENT = "feed_list_search_word"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
]

PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,"
               "image/webp,image/apng,*/*;q=0.8"),
    "accept-language": "en-US,en;q=0.9",
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}


class TikTokError(RuntimeError):
    """业务失败：返回了验证页 / 非美区 / 结构变化。"""


class TikTokBlocked(TikTokError):
    """Security Check 或非美区 HTML。"""


def _clean(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _first_image(value) -> str:
    if isinstance(value, dict):
        for link in value.get("url_list") or []:
            if isinstance(link, str) and link.startswith("http"):
                return link
    return ""


def _num(value):
    if value is None or value == "":
        return ""
    try:
        number = float(str(value).replace(",", ""))
        return int(number) if number.is_integer() else number
    except (TypeError, ValueError):
        return _clean(value)


def parse_product_row(row: dict, query: str, page: int) -> dict:
    """一条搜索商品 -> 导出列。字段名取自页面 JSON。"""
    row = row or {}
    pid = _clean(row.get("product_id"))
    price = row.get("product_price_info") or {}
    rate = row.get("rate_info") or {}
    sold = row.get("sold_info") or {}
    seller = row.get("seller_info") or {}
    seo = row.get("seo_url") or {}
    link = ""
    if isinstance(seo, dict):
        link = seo.get("canonical_url") or ""
    if not link and pid:
        link = f"{STOREFRONT}/pdp/{pid}"
    return {
        "商品ID": pid,
        "标题": _clean(row.get("title")),
        "品牌": _clean((row.get("brand_info") or {}).get("brand_name")),
        "价格": _clean(price.get("sale_price_decimal") or price.get("sale_price_format")),
        "原价": _clean(price.get("origin_price_decimal") or price.get("origin_price_format")),
        "折扣": _clean(price.get("discount_format")),
        "币种": _clean(price.get("currency_name")),
        "评分": _num(rate.get("score")),
        "评论数": _num(rate.get("review_count")),
        "销量": _num(sold.get("sold_count")),
        "店铺": _clean(seller.get("shop_name") or seller.get("nick_name")),
        "店铺ID": _clean(seller.get("seller_id")),
        "图片": _first_image(row.get("image")),
        "链接": link,
        "关键词": query,
        "页码": page,
    }


class TikTokShopClient:
    def __init__(self, cookie: str = "", proxies=None, timeout: float = 30,
                 retries: int = 3, search_tries: int = 4, log=None,
                 stop_event=None):
        self.cookie = (cookie or "").strip()
        self.cookies = parse_cookie_string(self.cookie)
        self.proxy_pool = ProxyPool(proxies or [])
        self.timeout = max(8.0, float(timeout))
        self.retries = max(1, int(retries))
        self.search_tries = max(1, int(search_tries))
        self.log = log or (lambda msg, level="info": None)
        self.stop_event = stop_event or threading.Event()
        self._local = threading.local()

    # ---------- 传输 ----------
    def _session(self):
        sess = getattr(self._local, "session", None)
        if sess is None:
            if HAS_CURL_CFFI and curl_requests is not None:
                sess = curl_requests.Session(impersonate="chrome")
            elif std_requests is not None:
                sess = std_requests.Session()
            else:
                raise RuntimeError("未安装 curl_cffi 或 requests")
            if self.cookies:
                try:
                    sess.cookies.update(self.cookies)
                except Exception:
                    pass
            self._local.session = sess
        return sess

    def _reset_session(self):
        try:
            sess = getattr(self._local, "session", None)
            if sess is not None:
                sess.close()
        except Exception:
            pass
        self._local.session = None

    def _get_search(self, query: str, cursor: dict) -> dict:
        params = {"q": query, "__loader": ROUTE_SEARCH}
        if cursor:
            params.update(cursor)
        url = STOREFRONT + SEARCH_PATH
        headers = dict(PAGE_HEADERS)
        headers["user-agent"] = random.choice(USER_AGENTS)
        headers["referer"] = STOREFRONT + SEARCH_PATH
        if self.cookie:
            headers["cookie"] = self.cookie
        proxy = self.proxy_pool.next_url()
        kwargs = {"headers": headers, "timeout": self.timeout}
        if proxy:
            kwargs["proxies"] = {"http": proxy, "https": proxy}

        last_exc = None
        for attempt in range(self.retries):
            if self.stop_event.is_set():
                raise TikTokError("已停止")
            try:
                resp = self._session().get(url, params=params, **kwargs)
                status = resp.status_code
                text = resp.text or ""
            except Exception as exc:
                last_exc = exc
                self._reset_session()
                if attempt + 1 < self.retries:
                    time.sleep(1.5 * (2 ** attempt) + random.random())
                    continue
                raise TikTokError(f"请求失败：{type(exc).__name__}: {exc}") from exc

            if status == 404:
                raise TikTokBlocked(
                    "TikTok Shop 返回 404：美区商店只对美国出口开放，请配置美国代理")
            if status in (403, 429):
                last_exc = TikTokBlocked(f"HTTP {status}")
                self._reset_session()
                time.sleep(2.0 * (2 ** attempt) + random.random())
                continue
            if status != 200:
                last_exc = TikTokError(f"HTTP {status}")
                time.sleep(1.2 * (2 ** attempt))
                continue

            head = text.lstrip()[:1]
            if head != "{":
                title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
                title = _clean(title.group(1)) if title else ""
                raise TikTokBlocked(
                    f"TikTok Shop 返回了 HTML 而不是数据（{title or '无标题'}）；"
                    "通常是出口 IP 不在美国或触发了 Security Check")
            try:
                payload = json.loads(text)
            except ValueError as exc:
                last_exc = TikTokError("返回的 JSON 无法解析")
                continue
            if not isinstance(payload, dict):
                raise TikTokError("返回结构不是对象")
            if "page_config" not in payload and "basic_info" not in payload:
                message = _clean(payload.get("message") or payload.get("msg"))
                raise TikTokError(f"TikTok Shop 返回异常：{message or str(payload)[:100]}")
            return payload

        raise last_exc or TikTokError("请求失败")

    # ---------- 解析 ----------
    @staticmethod
    def _feed(payload: dict) -> dict:
        for part in (payload.get("page_config") or {}).get("components_map") or []:
            if isinstance(part, dict) and part.get("component_name") == FEED_COMPONENT:
                return part.get("component_data") or {}
        return {}

    @staticmethod
    def _is_full(feed: dict) -> bool:
        return bool(feed.get("filter_sections") or
                    (feed.get("load_more_params") or {}).get("page_token"))

    def search(self, query: str, pages: int = 1, on_items=None) -> list:
        """搜索一个关键词，返回去重后的商品列表。

        on_items(items, page_no) 每页回调一次（用于 Web 实时显示）。
        """
        pages = max(1, min(50, int(pages)))
        cursor = {}
        seen = set()
        collected = []
        empty_streak = 0

        for page in range(1, pages + 1):
            if self.stop_event.is_set():
                break
            payload = None
            feed = {}
            for attempt in range(1, self.search_tries + 1):
                payload = self._get_search(query, cursor)
                feed = self._feed(payload)
                products = feed.get("products") or []
                if self._is_full(feed) or attempt == self.search_tries:
                    break
                self.log(
                    f"「{query}」第 {page} 页只返回 {len(products)} 条兜底结果，"
                    f"重试 {attempt}/{self.search_tries}", "warn")
                time.sleep(1.2 + random.random())

            products = feed.get("products") or []
            if not products:
                self.log(f"「{query}」第 {page} 页无商品，停止翻页", "warn")
                break

            page_items, fresh = [], 0
            for row in products:
                item = parse_product_row(row, query, page)
                pid = item.get("商品ID")
                if pid and pid in seen:
                    continue
                if pid:
                    seen.add(pid)
                page_items.append(item)
                fresh += 1

            if page_items:
                collected.extend(page_items)
                if on_items:
                    on_items(page_items, page)
            self.log(
                f"搜索「{query}」第 {page} 页：{fresh} 个新商品"
                f"（本页 {len(products)} 条）", "ok" if fresh else "warn")

            empty_streak = empty_streak + 1 if fresh == 0 else 0
            if empty_streak >= 2:
                break

            params = feed.get("load_more_params") or {}
            token = params.get("page_token")
            if not token or not feed.get("has_more"):
                break
            cursor = {
                "offset": int(params.get("offset") or 0) + len(products),
                "page_token": token,
                "api_source": "2",
            }
            time.sleep(1.0 + random.random())

        return collected


def run_tiktok_task(keywords, pages, cookie="", proxies=None, timeout=30,
                    retries=3, on_log=None, on_items=None, on_progress=None,
                    stop_event=None):
    """给 Web 后台用的高层封装：多关键词顺序执行，返回 (items, stats)。"""
    client = TikTokShopClient(cookie=cookie, proxies=proxies, timeout=timeout,
                              retries=retries, log=on_log, stop_event=stop_event)
    items = []
    stopped = False
    for index, keyword in enumerate(keywords, start=1):
        if stop_event and stop_event.is_set():
            stopped = True
            break
        if on_log:
            on_log(f"开始搜索「{keyword}」（{index}/{len(keywords)}）", "info")
        try:
            found = client.search(keyword, pages=pages,
                                  on_items=(lambda rows, page: on_items(rows) if on_items else None))
            items.extend(found)
        except TikTokBlocked as exc:
            if on_log:
                on_log(str(exc), "error")
            raise
        except TikTokError as exc:
            if on_log:
                on_log(f"「{keyword}」失败：{exc}", "error")
        if on_progress:
            on_progress(index, len(keywords))
    return items, {"stopped": stopped, "keywords": len(keywords)}


__all__ = [
    "TikTokShopClient", "TikTokError", "TikTokBlocked",
    "run_tiktok_task", "parse_product_row",
    "TASK_TIKTOK", "COLUMNS_TIKTOK",
]
