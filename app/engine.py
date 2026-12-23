# -*- coding: utf-8 -*-
"""采集引擎：任务编排、线程池并发、ASIN 去重、统计与停止控制。"""

import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from urllib.parse import quote_plus

from .config import (
    COLUMNS,
    SITES,
    TASK_PRODUCT,
    TASK_REVIEW,
    TASK_SEARCH,
)
from .exporter import export_all
from .fetcher import Fetcher
from .parsers import parse_product, parse_reviews, parse_search


@dataclass
class TaskConfig:
    task_type: str
    site_key: str
    keywords: list = field(default_factory=list)
    asins: list = field(default_factory=list)
    pages: int = 1
    proxies: list = field(default_factory=list)
    cookie: str = ""
    workers: int = 4
    timeout: int = 25
    retries: int = 3
    delay_min: float = 1.0
    delay_max: float = 3.0
    qps: float = 0
    engine: str = "http"
    camoufox_path: str = ""
    currency: str = "自动（跟随 IP）"
    output_dir: str = "."
    formats: list = field(default_factory=lambda: ["CSV"])
    filename: str = "amazon_data"


_ASIN_RE = re.compile(r"[A-Za-z0-9]{10}")
_ASIN_PATH_RE = re.compile(
    r"/(?:dp|gp/product|gp/aw/d|product-reviews|exec/obidos/ASIN)/([A-Z0-9]{10})", re.I)
_ASIN_QUERY_RE = re.compile(
    r"[?&](?:s|asin|dp|product|item|pid|th)=([A-Z0-9]{10})(?:[&#]|$)", re.I)
_B0_QUERY_RE = re.compile(r"[?&][^=&#]+=(B0[A-Z0-9]{8})(?:[&#]|$)")


def normalize_asins(lines):
    """支持纯 ASIN 或各类亚马逊链接，返回去重后的 ASIN 列表。"""
    result, seen = [], set()
    for line in lines:
        line = (line or "").strip()
        if not line:
            continue
        asin = ""
        for pattern in (_ASIN_PATH_RE, _ASIN_QUERY_RE, _B0_QUERY_RE):
            m = pattern.search(line)
            if m:
                asin = m.group(1).upper()
                break
        if not asin and _ASIN_RE.fullmatch(line):
            asin = line.upper()
        if asin and asin not in seen:
            seen.add(asin)
            result.append(asin)
    return result


class ScrapeEngine:
    def __init__(self, cfg: TaskConfig, on_log=None, on_progress=None,
                 on_items=None, on_done=None):
        self.cfg = cfg
        self.on_log = on_log or (lambda msg, level="info": None)
        self.on_progress = on_progress or (lambda done, total: None)
        self.on_items = on_items or (lambda items, task: None)
        self.on_done = on_done or (lambda summary, files: None)
        self.stop_event = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._seen = set()
        self._items = []
        self.stats = {"total": 0, "done": 0, "failed": 0, "items": 0,
                      "duplicates": 0, "blocked": 0, "shell": 0, "login_wall": 0}
        self._failures = []

    # ---------- 控制 ----------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="scrape-engine", daemon=True)
        self._thread.start()

    def stop(self):
        self.stop_event.set()
        self.on_log("正在停止，等待进行中的请求返回…", "warn")

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    # ---------- 主流程 ----------
    def _run(self):
        cfg = self.cfg
        try:
            domain, lang = SITES[cfg.site_key]
        except KeyError:
            self.on_done({**self.stats, "error": f"未知站点：{cfg.site_key}"}, [])
            return

        base_url = f"https://{domain}"
        workers = max(1, int(cfg.workers))
        if cfg.engine in ("stealth", "camoufox"):
            workers = 1
            self.on_log("隐身浏览器引擎为单线程，速度会明显变慢", "warn")
        locale = lang.split(",")[0]

        cookie = cfg.cookie
        currency = (getattr(cfg, "currency", "") or "").strip()
        if currency and currency not in ("自动（跟随 IP）", "auto") and "i18n-prefs" not in cookie:
            cookie = (cookie + f"; i18n-prefs={currency}").strip("; ")
            self.on_log(f"已固定货币偏好：{currency}")

        fetcher = Fetcher(
            accept_language=lang,
            proxies=cfg.proxies,
            cookie=cookie,
            timeout=cfg.timeout,
            retries=cfg.retries,
            delay_min=cfg.delay_min,
            delay_max=cfg.delay_max,
            qps=cfg.qps,
            log=self.on_log,
            stop_event=self.stop_event,
            engine=cfg.engine,
            locale=locale,
            warmup_url=base_url + "/",
            camoufox_path=cfg.camoufox_path,
        )
        self.fetcher = fetcher

        engine_names = {"http": "标准 HTTP", "scrapling": "Scrapling HTTP",
                        "stealth": "Patchright 隐身浏览器", "camoufox": "Camoufox 隐身浏览器"}
        self.on_log(f"引擎：{engine_names.get(fetcher.engine, fetcher.engine)} | 站点：{domain} | "
                    f"并发：{workers} | QPS：{cfg.qps or '不限'} | 代理：{len(cfg.proxies) or '直连'}")
        if cfg.task_type == TASK_REVIEW and not cfg.cookie:
            self.on_log("评论任务未填写 Cookie：亚马逊已对未登录访问关闭公开评论，可能抓不到数据", "warn")
        fetcher.warmup(base_url + "/")

        jobs = self._build_jobs()
        self.stats["total"] = len(jobs)
        if not jobs:
            self.on_done({**self.stats, "error": "没有可执行的任务，请检查关键词/ASIN"}, [])
            return

        self.on_log(f"共 {len(jobs)} 个采集任务，开始执行…")
        self.on_progress(0, len(jobs))

        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(self._run_job, job, base_url): job for job in jobs}
                for fut in as_completed(futures):
                    job = futures[fut]
                    try:
                        new_items = fut.result()
                    except Exception as exc:
                        new_items = []
                        self._record_failure(job, f"{type(exc).__name__}: {exc}")
                        self.on_log(f"任务异常 {job[1]}：{exc}", "error")
                    if new_items:
                        self._handle_items(new_items, job[0])
                    with self._lock:
                        self.stats["done"] += 1
                        done = self.stats["done"]
                    self.on_progress(done, len(jobs))
                    if self.stop_event.is_set():
                        # 取消尚未开始的任务
                        for f2 in futures:
                            if not f2.running() and not f2.done():
                                f2.cancel()
        finally:
            fetcher.close()

        # 同步请求层统计
        self.stats["blocked"] = fetcher.stats.get("blocked", 0)
        self.stats["shell"] = fetcher.stats.get("shell", 0)
        self.stats["login_wall"] = fetcher.stats.get("login_wall", 0)

        files = []
        summary = dict(self.stats)
        summary["failures"] = self._failures[:30]
        if self._items:
            try:
                columns = COLUMNS[self.cfg.task_type]
                base_name = self.cfg.filename or f"amazon_{self.cfg.task_type}"
                files = export_all(self._items, columns, self.cfg.task_type,
                                   self.cfg.output_dir, base_name, self.cfg.formats)
                self.on_log(f"已导出 {len(self._items)} 条 → " +
                            "；".join(files), "ok")
            except Exception as exc:
                summary["error"] = f"导出失败：{exc}"
                self.on_log(f"导出失败：{exc}", "error")
        else:
            self.on_log("没有采集到数据，未生成导出文件", "warn")

        summary["stopped"] = self.stop_event.is_set()
        self.on_done(summary, files)

    # ---------- 任务构造 ----------
    def _build_jobs(self):
        cfg = self.cfg
        pages = max(1, int(cfg.pages))
        if cfg.task_type == TASK_SEARCH:
            keywords = [k.strip() for k in cfg.keywords if k and k.strip()]
            return [(TASK_SEARCH, kw, page) for kw in keywords for page in range(1, pages + 1)]
        asins = normalize_asins(cfg.asins)
        if cfg.task_type == TASK_PRODUCT:
            return [(TASK_PRODUCT, asin, 1) for asin in asins]
        if cfg.task_type == TASK_REVIEW:
            return [(TASK_REVIEW, asin, page) for asin in asins for page in range(1, pages + 1)]
        return []

    # ---------- 单任务 ----------
    def _run_job(self, job, base_url):
        if self.stop_event.is_set():
            return []
        task, key, page = job
        if task == TASK_SEARCH:
            return self._job_search(base_url, key, page)
        if task == TASK_PRODUCT:
            return self._job_product(base_url, key)
        if task == TASK_REVIEW:
            return self._job_review(base_url, key, page)
        return []

    def _job_search(self, base_url, keyword, page):
        url = f"{base_url}/s?k={quote_plus(keyword)}&page={page}"
        html, err = self.fetcher.get(url, expect="search", referer=base_url + "/")
        if not html:
            self._record_failure(("search", keyword, page), err)
            return []
        items = parse_search(html, base_url)
        self.on_log(f"搜索「{keyword}」第 {page} 页：{len(items)} 个商品")
        return items

    def _job_product(self, base_url, asin):
        url = f"{base_url}/dp/{asin}"
        html, err = self.fetcher.get(url, expect="product", referer=base_url + "/")
        if not html:
            self._record_failure(("product", asin, 1), err)
            return []
        item = parse_product(html, base_url, asin)
        if not item:
            self._record_failure(("product", asin, 1), "详情页解析失败（可能改版）")
            return []
        self.on_log(f"详情 {asin}：{item['标题'][:60]}")
        return [item]

    def _job_review(self, base_url, asin, page):
        url = (f"{base_url}/product-reviews/{asin}/"
               f"?reviewerType=all_reviews&pageNumber={page}")
        html, err = self.fetcher.get(url, expect="review", referer=f"{base_url}/dp/{asin}")
        items = []
        if html:
            items = parse_reviews(html, base_url, asin, page)
        # 登录墙或零结果时，降级抓商品页底部评论（仅首页有意义）
        if not items and page == 1 and not self.stop_event.is_set():
            if err == "LOGIN_WALL" or html:
                self.on_log(f"评论列表不可用，降级抓取 {asin} 详情页评论", "warn")
            html2, err2 = self.fetcher.get(f"{base_url}/dp/{asin}", expect="product",
                                           referer=base_url + "/")
            if html2:
                items = parse_reviews(html2, base_url, asin, page=1)
                if not items:
                    self._record_failure(("review", asin, page), err2 or "详情页无评论")
                    return []
        elif not items:
            if err:
                self._record_failure(("review", asin, page), err)
            return []
        self.on_log(f"评论 {asin} 第 {page} 页：{len(items)} 条")
        return items

    # ---------- 去重与统计 ----------
    def _handle_items(self, items, task):
        fresh = []
        with self._lock:
            for item in items:
                if task == TASK_REVIEW:
                    key = (item.get("ASIN", ""), item.get("评论ID", ""))
                else:
                    key = item.get("ASIN", "")
                if not key or (isinstance(key, tuple) and not key[1]):
                    continue
                if key in self._seen:
                    self.stats["duplicates"] += 1
                    continue
                self._seen.add(key)
                item.pop("_position", None)
                item.pop("_bsr", None)
                fresh.append(item)
            self._items.extend(fresh)
            self.stats["items"] = len(self._items)
        if fresh:
            self.on_items(fresh, task)

    def _record_failure(self, job, error):
        with self._lock:
            self.stats["failed"] += 1
            self._failures.append({"task": job[0], "key": job[1],
                                   "page": job[2], "error": error})
        self.on_log(f"失败 [{'/'.join(str(x) for x in job)}]：{error}", "error")
