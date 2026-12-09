# -*- coding: utf-8 -*-
"""Cookie 导入：浏览器数据库 / Netscape cookies.txt / JSON / 原始 Cookie 串。

返回统一的 {"cookie": "a=1; b=2", "count": N, "names": [...], "source": "..."}。
"""

import json
import os
import re


def _domain_match(cookie_domain: str, domain: str) -> bool:
    cd = (cookie_domain or "").lstrip(".").lower()
    d = (domain or "").lstrip(".").lower()
    if not d:
        return True
    return cd == d or cd.endswith("." + d) or d.endswith("." + cd)


def _join(cookies):
    seen, parts, names = set(), [], []
    for name, value in cookies:
        if not name or name in seen:
            continue
        seen.add(name)
        parts.append(f"{name}={value}")
        names.append(name)
    return {
        "cookie": "; ".join(parts),
        "count": len(parts),
        "names": names,
    }


def parse_cookie_text(text: str, domain: str = ""):
    """解析 cookies.txt（Netscape）/ JSON / 原始 Cookie 请求头。"""
    text = (text or "").lstrip("﻿").strip()
    if not text:
        raise ValueError("文件内容为空")

    # JSON：EditThisCookie / Playwright storageState / 自定义数组
    if text[0] in "[{":
        data = json.loads(text)
        if isinstance(data, dict):
            if isinstance(data.get("cookies"), list):
                data = data["cookies"]
            elif "name" in data and "value" in data:
                data = [data]
            else:
                data = []
        pairs = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value", "")
            cdomain = item.get("domain", "")
            if name and _domain_match(cdomain, domain):
                pairs.append((name, value))
        if not pairs:
            raise ValueError("JSON 里没有可用的 Cookie")
        result = _join(pairs)
        result["source"] = "json"
        return result

    pairs = []
    # Netscape cookies.txt：domain \t flag \t path \t secure \t expiry \t name \t value
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) >= 7:
            cdomain, _flag, _path, _secure, _expiry, name, value = fields[:7]
            if _domain_match(cdomain, domain):
                pairs.append((name, value))
        elif "=" in line and ";" not in line:
            name, value = line.split("=", 1)
            pairs.append((name.strip(), value.strip()))
    if pairs:
        result = _join(pairs)
        result["source"] = "netscape"
        return result

    # 原始请求头：a=1; b=2
    for chunk in re.split(r"[;\n]+", text):
        if "=" not in chunk:
            continue
        name, value = chunk.split("=", 1)
        name = name.strip()
        if name.lower() in ("cookie", "set-cookie"):
            value = value.strip()
        if name:
            pairs.append((name, value.strip()))
    if not pairs:
        raise ValueError("无法识别的 Cookie 格式")
    result = _join(pairs)
    result["source"] = "header"
    return result


def import_from_file(path: str, domain: str = ""):
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return parse_cookie_text(raw.decode(enc), domain)
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码无法识别")


def _load_browser_jar(browser: str):
    try:
        import browser_cookie3
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("缺少 browser-cookie3，请先 pip install browser-cookie3") from exc

    loaders = {
        "chrome": browser_cookie3.chrome,
        "edge": browser_cookie3.edge,
        "firefox": browser_cookie3.firefox,
        "brave": browser_cookie3.brave,
    }
    loader = loaders.get((browser or "chrome").lower())
    if loader is None:
        raise ValueError(f"不支持的浏览器：{browser}")
    try:
        return loader()
    except Exception as exc:
        raise RuntimeError(
            f"读取 {browser} Cookie 失败：{type(exc).__name__}: {exc}。"
            "请关闭浏览器后重试，或在浏览器扩展里导出 cookies.txt 后再导入。"
        ) from exc


def import_from_browser(browser: str = "chrome", domain: str = ""):
    jar = _load_browser_jar(browser)
    pairs = []
    for cookie in jar:
        if cookie.name and _domain_match(cookie.domain, domain):
            pairs.append((cookie.name, cookie.value))
    if not pairs:
        raise ValueError(
            f"没有找到 {domain or '目标站点'} 的 Cookie。"
            "请先在浏览器登录该站点，或确认选对了浏览器。"
        )
    result = _join(pairs)
    result["source"] = f"browser:{browser}"
    return result


def mask(cookie: str, keep: int = 2) -> str:
    """日志里只显示 Cookie 名称，不打印值。"""
    names = []
    for part in (cookie or "").split(";"):
        if "=" in part:
            names.append(part.split("=", 1)[0].strip())
    head = ", ".join(names[:6])
    return f"{len(names)} 项（{head}{'…' if len(names) > 6 else ''}）" if names else "空"


def cookie_file_candidates():
    """给前端提示：本机常见的 Cookie 导出文件位置。"""
    home = os.path.expanduser("~")
    return [
        os.path.join(home, "Downloads", "cookies.txt"),
        os.path.join(home, "Desktop", "cookies.txt"),
    ]
