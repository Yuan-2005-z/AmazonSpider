# -*- coding: utf-8 -*-
"""请求层：四种引擎 + 代理池 + 限速 + 风控识别。

引擎：
- http      curl_cffi 直连（Chrome TLS 指纹），最快，默认
- scrapling Scrapling Fetcher（HTTP + stealthy headers + 指纹伪装）
- stealth   Scrapling StealthySession（Patchright 隐身浏览器）
- camoufox  本地 Camoufox（Firefox 定制指纹），可自动通过亚马逊软验证页

共用：随机 UA、站点语言、代理轮换、QPS 限速、验证码/空壳/登录墙检测、退避重试。
"""

import glob
import os
import random
import threading
import time

from .headers import build_headers, is_blocked, random_ua
from .parsers import page_kind

try:
    from curl_cffi import requests as curl_requests
    HAS_CURL_CFFI = True
except Exception:  # pragma: no cover
    curl_requests = None
    HAS_CURL_CFFI = False

try:
    import requests as std_requests
except Exception:  # pragma: no cover
    std_requests = None

try:
    from scrapling.fetchers import Fetcher as ScraplingFetcher
    HAS_SCRAPLING = True
except Exception:  # pragma: no cover
    ScraplingFetcher = None
    HAS_SCRAPLING = False

try:
    from scrapling.fetchers import StealthySession
    HAS_STEALTHY = True
except Exception:  # pragma: no cover
    StealthySession = None
    HAS_STEALTHY = False

try:
    from camoufox.sync_api import Camoufox
    HAS_CAMOUFOX = True
except Exception:  # pragma: no cover
    Camoufox = None
    HAS_CAMOUFOX = False


def auto_detect_camoufox() -> str:
    """自动查找本机 Camoufox 可执行文件。"""
    env = os.environ.get("CAMOUFOX_EXECUTABLE", "")
    if env and os.path.isfile(env):
        return env
    patterns = [
        r"C:\tools\camoufox\*\camoufox.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "camoufox", "**", "camoufox.exe"),
        os.path.join(os.environ.get("USERPROFILE", ""), ".cache", "camoufox", "**", "camoufox.exe"),
        os.path.join(os.environ.get("APPDATA", ""), "camoufox", "**", "camoufox.exe"),
    ]
    for pattern in patterns:
        try:
            hits = glob.glob(pattern, recursive=True)
        except Exception:
            hits = []
        if hits:
            return hits[0]
    return ""


def parse_cookie_string(cookie: str) -> dict:
    result = {}
    for part in (cookie or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                result[k.strip()] = v.strip()
    return result


def parse_proxy(proxy: str):
    """把 http://user:pass@host:port 解析为 playwright 的 proxy dict。"""
    if not proxy:
        return None
    from urllib.parse import urlparse
    p = urlparse(proxy)
    if p.scheme in ("http", "https", "socks5", "socks5h") and p.hostname:
        info = {"server": f"{p.scheme}://{p.hostname}:{p.port or 80}"}
        if p.username:
            info["username"] = p.username
        if p.password:
            info["password"] = p.password
        return info
    return {"server": proxy}


class ProxyPool:
    """线程安全的代理轮换池。"""

    def __init__(self, proxies=None):
        self._proxies = [p.strip() for p in (proxies or []) if p and p.strip()]
        self._idx = 0
        self._lock = threading.Lock()

    def __bool__(self):
        return bool(self._proxies)

    def __len__(self):
        return len(self._proxies)

    def next_url(self):
        if not self._proxies:
            return None
        with self._lock:
            proxy = self._proxies[self._idx % len(self._proxies)]
            self._idx += 1
        return proxy

    def next(self):
        proxy = self.next_url()
        if not proxy:
            return None
        return {"http": proxy, "https": proxy}


class RateLimiter:
    """全局 QPS 限速：固定间隔放行。"""

    def __init__(self, qps: float):
        self.qps = float(qps or 0)
        self.interval = (1.0 / self.qps) if self.qps > 0 else 0.0
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self, stop_event):
        if self.interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self.interval
        delay = start - now
        if delay > 0:
            stop_event.wait(delay)


class Fetcher:
    def __init__(self, accept_language: str, proxies=None, cookie: str = "",
                 timeout: float = 25, retries: int = 3,
                 delay_min: float = 1.0, delay_max: float = 3.0,
                 qps: float = 0, log=None, stop_event=None,
                 engine: str = "http", locale: str = "en-US",
                 warmup_url: str = "", camoufox_path: str = ""):
        self.accept_language = accept_language
        self.proxy_pool = ProxyPool(proxies)
        self.cookie = (cookie or "").strip()
        self.cookies_dict = parse_cookie_string(self.cookie)
        self.timeout = max(5.0, float(timeout))
        self.retries = max(1, int(retries))
        self.delay_min = max(0.0, float(delay_min))
        self.delay_max = max(self.delay_min, float(delay_max))
        self.rate_limiter = RateLimiter(qps)
        self.log = log or (lambda msg, level="info": None)
        self.stop_event = stop_event or threading.Event()
        self.engine = engine if engine in ("http", "scrapling", "stealth", "camoufox") else "http"
        self.locale = locale
        self.warmup_url = warmup_url
        self.camoufox_path = camoufox_path or auto_detect_camoufox()
        self._local = threading.local()
        self._stealth = None
        self._camoufox = None
        self._camoufox_browser = None
        self._camoufox_context = None
        self._browser_lock = threading.Lock()
        self.stats = {"requests": 0, "blocked": 0, "shell": 0, "login_wall": 0}

        if self.engine == "scrapling" and not HAS_SCRAPLING:
            self.log("未安装 Scrapling，自动回退到标准 HTTP 引擎", "warn")
            self.engine = "http"
        if self.engine == "stealth" and not HAS_STEALTHY:
            self.log("Scrapling 隐身浏览器不可用，自动回退到标准 HTTP 引擎", "warn")
            self.engine = "http"
        if self.engine == "camoufox":
            if not HAS_CAMOUFOX:
                self.log("未安装 camoufox 包，自动回退到标准 HTTP 引擎", "warn")
                self.engine = "http"
            elif not self.camoufox_path or not os.path.isfile(self.camoufox_path):
                self.log("未找到 Camoufox 浏览器，请在高级设置中填写 camoufox.exe 路径；已回退到标准 HTTP", "warn")
                self.engine = "http"

    # ---------- 会话 ----------
    def _session(self):
        sess = getattr(self._local, "session", None)
        if sess is None:
            if HAS_CURL_CFFI:
                sess = curl_requests.Session(impersonate="chrome")
            elif std_requests is not None:
                sess = std_requests.Session()
            else:
                raise RuntimeError("未安装 curl_cffi 或 requests，无法发送请求")
            self._local.session = sess
        return sess

    def _reset_session(self):
        self._local.session = None

    def _sleep(self):
        if self.delay_max > 0:
            self.stop_event.wait(random.uniform(self.delay_min, self.delay_max))

    def _thread_warmup(self):
        if not self.warmup_url or getattr(self._local, "warmed", False):
            return
        self._local.warmed = True
        try:
            headers = build_headers(self.accept_language, self.cookie, random_ua())
            kwargs = {"headers": headers, "timeout": self.timeout, "allow_redirects": True}
            proxies = self.proxy_pool.next()
            if proxies:
                kwargs["proxies"] = proxies
            self._session().get(self.warmup_url, **kwargs)
        except Exception:
            pass

    # ---------- 公开 ----------
    def warmup(self, base_url: str):
        self.warmup_url = self.warmup_url or base_url
        if self.engine != "http":
            return True
        try:
            headers = build_headers(self.accept_language, self.cookie, random_ua())
            kwargs = {"headers": headers, "timeout": self.timeout, "allow_redirects": True}
            proxies = self.proxy_pool.next()
            if proxies:
                kwargs["proxies"] = proxies
            if HAS_CURL_CFFI:
                sess = curl_requests.Session(impersonate="chrome")
            else:
                sess = std_requests.Session()
            sess.get(base_url, **kwargs)
            self._local.session = sess
            self._local.warmed = True
            return True
        except Exception as exc:
            self.log(f"预热首页失败（不影响继续）：{exc}", "warn")
            return False

    def get(self, url: str, expect: str = None, referer: str = None):
        """返回 (html, error)。error == "LOGIN_WALL" 表示评论页被登录墙拦截。"""
        if self.engine == "stealth":
            return self._get_stealth(url, expect)
        if self.engine == "camoufox":
            return self._get_camoufox(url, expect)
        if self.engine == "scrapling":
            return self._get_scrapling(url, expect, referer)
        return self._get_http(url, expect, referer)

    def close(self):
        with self._browser_lock:
            if self._stealth is not None:
                try:
                    self._stealth.__exit__(None, None, None)
                except Exception:
                    pass
                self._stealth = None
            if self._camoufox is not None:
                try:
                    self._camoufox.__exit__(None, None, None)
                except Exception:
                    pass
                self._camoufox = None
                self._camoufox_browser = None
                self._camoufox_context = None

    # ---------- 软验证页（checkpoint/validate） ----------
    @staticmethod
    def _is_soft_challenge(html: str) -> bool:
        if not html:
            return False
        return ("Continue shopping" in html and
                ("checkpoint/validate" in html or "validateCaptcha" in html)) or \
               ("Click the button below to continue shopping" in html)

    def _solve_soft_challenge(self, sess, html, page_url, headers):
        """解析并提交亚马逊软验证表单，返回 (new_html, new_url)。"""
        try:
            from urllib.parse import urljoin
            from bs4 import BeautifulSoup
            try:
                soup = BeautifulSoup(html, "lxml")
            except Exception:
                soup = BeautifulSoup(html, "html.parser")
            for form in soup.select("form"):
                action = form.get("action") or ""
                if "checkpoint/validate" not in action and "validateCaptcha" not in action:
                    continue
                data = {}
                for inp in form.select("input"):
                    name = inp.get("name")
                    if name:
                        data[name] = inp.get("value", "")
                method = (form.get("method") or "post").upper()
                target = urljoin(page_url, action)
                h = dict(headers)
                h["Referer"] = page_url
                h["Content-Type"] = "application/x-www-form-urlencoded"
                if method == "POST":
                    resp = sess.post(target, data=data, headers=h,
                                     timeout=self.timeout, allow_redirects=True)
                else:
                    resp = sess.get(target, params=data, headers=h,
                                    timeout=self.timeout, allow_redirects=True)
                new_html = resp.text or ""
                if new_html and not self._is_soft_challenge(new_html):
                    self.log("已通过亚马逊软验证页")
                    return new_html, str(resp.url)
        except Exception as exc:
            self.log(f"软验证处理失败：{exc}", "warn")
        return None, None

    # ---------- 引擎 1：curl_cffi ----------
    def _get_http(self, url: str, expect: str, referer: str = None):
        last_error = ""
        for attempt in range(1, self.retries + 1):
            if self.stop_event.is_set():
                return None, "已停止"
            self.rate_limiter.wait(self.stop_event)
            self._sleep()
            if self.stop_event.is_set():
                return None, "已停止"
            self._thread_warmup()

            headers = build_headers(self.accept_language, self.cookie, random_ua())
            if referer:
                headers["Referer"] = referer
                headers["Sec-Fetch-Site"] = "same-origin"

            try:
                sess = self._session()
                kwargs = {"headers": headers, "timeout": self.timeout, "allow_redirects": True}
                proxies = self.proxy_pool.next()
                if proxies:
                    kwargs["proxies"] = proxies

                resp = sess.get(url, **kwargs)
                self.stats["requests"] += 1
                status = resp.status_code
                html = resp.text or ""
                final_url = str(getattr(resp, "url", url))

                if status == 200:
                    if self._is_soft_challenge(html):
                        solved_html, solved_url = self._solve_soft_challenge(
                            sess, html, final_url, headers)
                        if solved_html:
                            html = solved_html
                            final_url = solved_url or final_url
                    if is_blocked(html) or "validateCaptcha" in final_url:
                        self.stats["blocked"] += 1
                        last_error = "验证码/机器人页"
                        self.log(f"触发验证码页（{self.stats['blocked']}），第 {attempt}/{self.retries} 次重试", "warn")
                        self._reset_session()
                    elif "/ap/signin" in final_url or "/ap/register" in final_url:
                        self.stats["login_wall"] += 1
                        self.log("命中登录墙（评论页需登录）", "warn")
                        self._reset_session()
                        return None, "LOGIN_WALL"
                    else:
                        kind = page_kind(html)
                        if self._kind_ok(kind, expect):
                            return html, ""
                        if kind == "shell":
                            self.stats["shell"] += 1
                            last_error = "空壳页面（200 但无内容）"
                            self.log(f"检测到 200 空壳页（{self.stats['shell']}），重试", "warn")
                        elif len(html) > 15000 and expect is None:
                            return html, ""
                        else:
                            last_error = f"页面内容异常({kind})"
                            self.log(f"{last_error}，第 {attempt}/{self.retries} 次重试", "warn")
                elif status in (429, 503):
                    last_error = f"HTTP {status} 限流"
                    self.log(f"被限流 HTTP {status}，第 {attempt}/{self.retries} 次", "warn")
                    self._reset_session()
                elif status in (404, 410):
                    return None, f"HTTP {status} 页面不存在"
                else:
                    last_error = f"HTTP {status}"
                    self.log(f"请求失败 HTTP {status}，第 {attempt}/{self.retries} 次", "warn")
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                self.log(f"请求异常，第 {attempt}/{self.retries} 次：{last_error}", "warn")
                self._reset_session()

            self._backoff(attempt)
        return None, last_error or "请求失败"

    # ---------- 引擎 2：Scrapling HTTP ----------
    def _get_scrapling(self, url: str, expect: str, referer: str = None):
        last_error = ""
        for attempt in range(1, self.retries + 1):
            if self.stop_event.is_set():
                return None, "已停止"
            self.rate_limiter.wait(self.stop_event)
            self._sleep()
            if self.stop_event.is_set():
                return None, "已停止"

            headers = build_headers(self.accept_language, self.cookie, random_ua())
            if referer:
                headers["Referer"] = referer
            proxy = self.proxy_pool.next_url()
            try:
                kwargs = {
                    "impersonate": "chrome",
                    "headers": headers,
                    "timeout": int(self.timeout),
                    "stealthy_headers": True,
                }
                if proxy:
                    kwargs["proxy"] = proxy
                page = ScraplingFetcher.get(url, **kwargs)
                self.stats["requests"] += 1
                status = getattr(page, "status", 0)
                html = page.html_content or ""
                final_url = str(getattr(page, "url", url))

                if status == 200:
                    if is_blocked(html) or "validateCaptcha" in final_url:
                        self.stats["blocked"] += 1
                        last_error = "验证码/机器人页"
                        self.log(f"Scrapling 触发验证码页（{self.stats['blocked']}），重试", "warn")
                    elif "/ap/signin" in final_url:
                        self.stats["login_wall"] += 1
                        return None, "LOGIN_WALL"
                    else:
                        kind = page_kind(html)
                        if self._kind_ok(kind, expect):
                            return html, ""
                        if kind == "shell":
                            self.stats["shell"] += 1
                            last_error = "空壳页面"
                            self.log("Scrapling 检测到空壳页，重试", "warn")
                        elif len(html) > 15000 and expect is None:
                            return html, ""
                        else:
                            last_error = f"页面内容异常({kind})"
                elif status in (404, 410):
                    return None, f"HTTP {status} 页面不存在"
                else:
                    last_error = f"HTTP {status}"
                    self.log(f"Scrapling HTTP {status}，第 {attempt}/{self.retries} 次", "warn")
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                self.log(f"Scrapling 异常，第 {attempt}/{self.retries} 次：{last_error}", "warn")

            self._backoff(attempt)
        return None, last_error or "请求失败"

    # ---------- 引擎 3：Scrapling 隐身浏览器（Patchright） ----------
    def _ensure_stealth(self):
        with self._browser_lock:
            if self._stealth is None:
                kwargs = {
                    "headless": True,
                    "locale": self.locale,
                    "timezone_id": "America/New_York",
                    "google_search": False,
                }
                proxy = self.proxy_pool.next_url()
                if proxy:
                    kwargs["proxy"] = proxy
                if self.cookies_dict:
                    kwargs["cookies"] = self.cookies_dict
                self._stealth = StealthySession(**kwargs)
                self._stealth.__enter__()
                self.log("Patchright 隐身浏览器已启动")
            return self._stealth

    @staticmethod
    def _scroll(page, times=8):
        try:
            page.wait_for_timeout(1200)
            for _ in range(times):
                page.mouse.wheel(0, 2600)
                page.wait_for_timeout(550)
        except Exception:
            pass

    def _get_stealth(self, url: str, expect: str = None):
        if self.stop_event.is_set():
            return None, "已停止"
        self.rate_limiter.wait(self.stop_event)
        self._sleep()
        try:
            session = self._ensure_stealth()
            kwargs = {"timeout": max(60, int(self.timeout)) * 1000,
                      "network_idle": False, "wait": 2000}
            if expect == "review":
                kwargs["page_action"] = self._scroll
                kwargs["wait_selector"] = '[data-hook="review"], #customer-reviews_feature_div'
            page = session.fetch(url, **kwargs)
            self.stats["requests"] += 1
            html = page.html_content or ""
            final_url = str(getattr(page, "url", url))
            if "/ap/signin" in final_url:
                self.stats["login_wall"] += 1
                return None, "LOGIN_WALL"
            if is_blocked(html) or "validateCaptcha" in final_url:
                self.stats["blocked"] += 1
                self.log("Patchright 遇到验证页（建议换代理或改用 Camoufox）", "warn")
                return None, "验证码页"
            if self._kind_ok(page_kind(html), expect) or len(html) > 15000:
                return html, ""
            return None, "隐身浏览器返回内容异常"
        except Exception as exc:
            self.log(f"Patchright 异常：{type(exc).__name__}: {exc}", "error")
            self.close()
            return None, f"{type(exc).__name__}: {exc}"

    # ---------- 引擎 4：Camoufox ----------
    def _ensure_camoufox(self):
        with self._browser_lock:
            if self._camoufox is None:
                kwargs = {
                    "headless": True,
                    "executable_path": self.camoufox_path,
                    "humanize": True,
                    "geoip": False,
                    "locale": self.locale,
                    "os": "windows",
                }
                proxy = self.proxy_pool.next_url()
                if proxy:
                    kwargs["proxy"] = parse_proxy(proxy)
                self._camoufox = Camoufox(**kwargs)
                self._camoufox_browser = self._camoufox.__enter__()
                # 使用独立 context：Cookie 跨页面共享，且避免默认 context 被风控页污染
                context = self._camoufox_browser.new_context(
                    locale=self.locale, viewport={"width": 1920, "height": 1080})
                if self.cookies_dict:
                    try:
                        context.add_cookies([
                            {"name": k, "value": v, "domain": ".amazon.com", "path": "/"}
                            for k, v in self.cookies_dict.items()
                        ])
                    except Exception:
                        pass
                self._camoufox_context = context
                self.log(f"Camoufox 已启动：{os.path.basename(self.camoufox_path)}")
            return self._camoufox_context

    @staticmethod
    def _bypass_soft_validation(page):
        """亚马逊软验证页：直接提交 validateCaptcha / checkpoint 表单。"""
        for _ in range(3):
            try:
                html = page.content()
            except Exception:
                return
            if "Click the button below to continue shopping" not in html and \
                    "/errors_page/validateCaptcha" not in html and \
                    "checkpoint/validate" not in html:
                return
            try:
                submitted = page.evaluate("""() => {
                    const forms = Array.from(document.querySelectorAll('form'));
                    for (const f of forms) {
                        const a = (f.getAttribute('action') || '').toLowerCase();
                        if (a.includes('validatecaptcha') || a.includes('checkpoint/validate')) {
                            f.submit();
                            return true;
                        }
                    }
                    return false;
                }""")
                if not submitted:
                    loc = page.locator("form button[type='submit'], form input[type='submit']")
                    if loc.count():
                        loc.first.click(timeout=6000)
                    else:
                        page.get_by_text("Continue shopping", exact=False).first.click(timeout=6000)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(2500)
            except Exception:
                return

    def _get_camoufox(self, url: str, expect: str = None):
        if self.stop_event.is_set():
            return None, "已停止"
        self.rate_limiter.wait(self.stop_event)
        self._sleep()
        wait_map = {
            "search": 'div[data-component-type="s-search-result"], .s-result-item',
            "product": "#productTitle",
            "review": '[data-hook="review"], #customer-reviews_feature_div',
        }
        last_error = ""
        page = None
        try:
            context = self._ensure_camoufox()
            page = context.new_page()
            # 新会话先访问首页建立 Cookie，显著降低软验证触发率
            if not getattr(self, "_camoufox_homed", False) and self.warmup_url \
                    and url != self.warmup_url:
                self._camoufox_homed = True
                try:
                    page.goto(self.warmup_url, wait_until="domcontentloaded",
                              timeout=max(60, int(self.timeout)) * 1000)
                    page.wait_for_timeout(1200)
                    self._bypass_soft_validation(page)
                    page.wait_for_timeout(800)
                except Exception:
                    pass

            for attempt in range(2):
                page.goto(url, wait_until="domcontentloaded",
                          timeout=max(60, int(self.timeout)) * 1000)
                page.wait_for_timeout(1500)
                self._bypass_soft_validation(page)

                selector = wait_map.get(expect)
                if selector:
                    try:
                        page.wait_for_selector(selector, timeout=12000)
                    except Exception:
                        pass
                if expect == "review":
                    self._scroll(page, 10)
                    page.wait_for_timeout(1000)
                self._bypass_soft_validation(page)
                page.wait_for_timeout(700)

                self.stats["requests"] += 1
                html = page.content()
                final_url = page.url
                if "/ap/signin" in final_url:
                    self.stats["login_wall"] += 1
                    return None, "LOGIN_WALL"
                if is_blocked(html) or "validateCaptcha" in final_url:
                    self.stats["blocked"] += 1
                    last_error = "验证码页"
                    self.log("Camoufox 仍被验证页拦截（建议使用代理）", "warn")
                else:
                    kind = page_kind(html)
                    if self._kind_ok(kind, expect):
                        return html, ""
                    if len(html) > 15000:
                        return html, ""
                    last_error = f"页面内容异常({kind})"
                if attempt == 0:
                    self.log(f"Camoufox 结果异常（{last_error}），重试一次", "warn")
                    page.wait_for_timeout(2500)
            return None, last_error or "页面内容异常"
        except Exception as exc:
            self.log(f"Camoufox 异常：{type(exc).__name__}: {exc}", "error")
            self.close()
            return None, f"{type(exc).__name__}: {exc}"
        finally:
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass

    # ---------- 公共 ----------
    @staticmethod
    def _kind_ok(kind: str, expect: str) -> bool:
        if expect is None:
            return kind not in ("empty", "shell")
        if expect == "search":
            return kind in ("search", "search-empty")
        if expect == "product":
            return kind == "product"
        if expect == "review":
            return kind in ("review", "review-empty")
        return True

    def _backoff(self, attempt: int):
        wait = min(30.0, (2 ** attempt) + random.uniform(0, 1.5))
        end = time.time() + wait
        while time.time() < end:
            if self.stop_event.is_set():
                return
            time.sleep(0.2)
