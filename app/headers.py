# -*- coding: utf-8 -*-
"""请求头生成：随机 UA、地区语言、浏览器指纹相关头。"""

import random

# 近年真实 Chrome UA 池（Windows / macOS / Linux）
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
]

# UA 与 sec-ch-ua 的粗略对应（Chrome 大版本）
_CHROME_VERSIONS = ["131", "130", "129", "128", "127"]


def random_ua():
    return random.choice(_USER_AGENTS)


def _is_chrome(ua: str) -> bool:
    return "Chrome/" in ua and "Firefox/" not in ua


def build_headers(accept_language: str, cookie: str = "", ua: str = None) -> dict:
    """构造一套模拟真实浏览器的请求头。"""
    ua = ua or random_ua()
    headers = {
        "User-Agent": ua,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,image/apng,*/*;q=0.8,"
            "application/signed-exchange;v=b3;q=0.7"
        ),
        "Accept-Language": accept_language,
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "DNT": "1",
    }
    if _is_chrome(ua):
        major = random.choice(_CHROME_VERSIONS)
        headers["sec-ch-ua"] = (
            f'"Chromium";v="{major}", "Google Chrome";v="{major}", "Not?A_Brand";v="24"'
        )
        headers["sec-ch-ua-mobile"] = "?0"
        headers["sec-ch-ua-platform"] = (
            '"Windows"' if "Windows" in ua else ('"macOS"' if "Macintosh" in ua else '"Linux"')
        )
    if cookie:
        headers["Cookie"] = cookie.strip()
    return headers


# 判定被反爬拦截的特征
BLOCK_MARKERS = [
    "Enter the characters you see below",
    "Type the characters you see in this image",
    "api-services-support@amazon.com",
    "Sorry, we just need to make sure you're not a robot",
    "/errors/validateCaptcha",
    "Robot Check",
    "To discuss automated access to Amazon data",
]


def is_blocked(html: str) -> bool:
    if not html:
        return True
    lowered = html[:6000]
    return any(marker in lowered for marker in BLOCK_MARKERS)
