# -*- coding: utf-8 -*-
"""本地 Web 版：Flask 服务 + 任务管理 + Cookie 导入。

只监听 127.0.0.1，不对外网开放。
"""

import os
import socket
import threading
import time
import uuid
from datetime import datetime

from flask import Flask, jsonify, request, send_file, send_from_directory

from .config import (
    COLUMNS,
    CURRENCIES,
    ENGINES,
    SITES,
    TASKS,
    TASK_PRODUCT,
    TASK_REVIEW,
    TASK_SEARCH,
    TASK_TIKTOK,
)
from .cookies import import_from_browser, mask, parse_cookie_text
from .engine import ScrapeEngine, TaskConfig, normalize_asins
from .exporter import export_all
from .tiktok import run_tiktok_task

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, "web", "dist")
OUTPUT_ROOT = os.path.join(ROOT, "output", "web")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0


class WebTask:
    def __init__(self, platform: str, title: str, columns):
        self.id = uuid.uuid4().hex[:12]
        self.platform = platform
        self.title = title
        self.columns = list(columns)
        self.status = "queued"          # queued / running / done / stopped / error
        self.items = []
        self.logs = []
        self.files = []
        self.progress = {"done": 0, "total": 0}
        self.summary = {}
        self.error = ""
        self.stop_event = threading.Event()
        self.engine = None
        self.started_at = time.time()
        self.finished_at = None
        self.lock = threading.Lock()

    def log(self, msg, level="info"):
        with self.lock:
            self.logs.append({
                "t": datetime.now().strftime("%H:%M:%S"),
                "msg": str(msg),
                "level": level,
            })
            if len(self.logs) > 4000:
                del self.logs[:1000]

    def add_items(self, items):
        with self.lock:
            self.items.extend(items)

    def set_files(self, files):
        with self.lock:
            self.files = [{
                "name": os.path.basename(path),
                "size": os.path.getsize(path) if os.path.isfile(path) else 0,
            } for path in files]
        return files

    def stop(self):
        self.stop_event.set()
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:
                pass

    def snapshot(self, after_items=0, after_logs=0):
        with self.lock:
            return {
                "id": self.id,
                "platform": self.platform,
                "title": self.title,
                "status": self.status,
                "columns": self.columns,
                "items": self.items[after_items:],
                "item_total": len(self.items),
                "logs": self.logs[after_logs:],
                "log_total": len(self.logs),
                "progress": dict(self.progress),
                "files": list(self.files),
                "summary": dict(self.summary),
                "error": self.error,
                "elapsed": round((self.finished_at or time.time()) - self.started_at, 1),
            }


class TaskManager:
    def __init__(self):
        self.tasks = {}
        self.lock = threading.Lock()

    def get(self, task_id):
        return self.tasks.get(task_id)

    def create(self, platform, title, columns):
        task = WebTask(platform, title, columns)
        with self.lock:
            self.tasks[task.id] = task
            # 只保留最近 30 个任务
            if len(self.tasks) > 30:
                oldest = sorted(self.tasks.values(), key=lambda t: t.started_at)[:5]
                for old in oldest:
                    if old.status in ("done", "stopped", "error"):
                        self.tasks.pop(old.id, None)
        return task

    def start_amazon(self, task, payload):
        task_type = payload.get("task_type") or TASK_SEARCH
        if task_type not in (TASK_SEARCH, TASK_PRODUCT, TASK_REVIEW):
            raise ValueError("不支持的任务类型")
        lines = [x.strip() for x in (payload.get("lines") or []) if x.strip()]
        if not lines:
            raise ValueError("请填写关键词或 ASIN")
        if task_type == TASK_SEARCH:
            keywords, asins = lines, []
        else:
            asins = normalize_asins(lines)
            if not asins:
                raise ValueError("没有有效的 ASIN")
            keywords = []

        formats = [f for f in (payload.get("formats") or ["CSV"]) if f in ("CSV", "EXCEL", "JSON", "SQLITE")]
        if not formats:
            formats = ["CSV"]
        out_dir = os.path.join(OUTPUT_ROOT, task.id)
        cfg = TaskConfig(
            task_type=task_type,
            site_key=payload.get("site") or next(iter(SITES)),
            keywords=keywords,
            asins=asins,
            pages=max(1, int(payload.get("pages") or 1)),
            proxies=[x.strip() for x in (payload.get("proxies") or []) if x.strip()],
            cookie=(payload.get("cookie") or "").strip(),
            workers=max(1, int(payload.get("workers") or 4)),
            timeout=max(5, int(payload.get("timeout") or 25)),
            retries=max(1, int(payload.get("retries") or 3)),
            delay_min=max(0.0, float(payload.get("delay_min") if payload.get("delay_min") is not None else 1.0)),
            delay_max=max(0.0, float(payload.get("delay_max") if payload.get("delay_max") is not None else 3.0)),
            qps=max(0.0, float(payload.get("qps") or 0)),
            engine=ENGINES.get(payload.get("engine") or "", "http"),
            camoufox_path=payload.get("camoufox_path") or "",
            currency=payload.get("currency") or "自动（跟随 IP）",
            output_dir=out_dir,
            formats=formats,
            filename=payload.get("filename") or "amazon_data",
        )

        def on_log(msg, level="info"):
            task.log(msg, level)

        def on_progress(done, total):
            task.progress = {"done": done, "total": total}

        def on_items(items, _task_type):
            task.add_items(items)

        def on_done(summary, files):
            task.summary = summary
            task.set_files(files)
            failed = summary.get("failed") or 0
            error = summary.get("error") or ""
            if not error and not task.items and failed:
                first = (summary.get("failures") or [{}])[0]
                error = first.get("error") or f"{failed} 个子任务失败"
            if summary.get("stopped"):
                task.status = "stopped"
            elif error and not task.items:
                task.status = "error"
            else:
                task.status = "done"
            task.error = error
            task.finished_at = time.time()

        engine = ScrapeEngine(cfg, on_log=on_log, on_progress=on_progress,
                              on_items=on_items, on_done=on_done)
        task.engine = engine
        task.log(f"任务已创建：{task_type} · {cfg.site_key}")
        if cfg.cookie:
            task.log(f"已加载 Cookie：{mask(cfg.cookie)}")
        task.status = "running"
        engine.start()

        def wait():
            while engine.is_running():
                time.sleep(0.25)
            if task.finished_at is None:
                task.status = "done"
                task.finished_at = time.time()

        threading.Thread(target=wait, daemon=True).start()

    def start_tiktok(self, task, payload):
        keywords = [x.strip() for x in (payload.get("lines") or []) if x.strip()]
        if not keywords:
            raise ValueError("请填写 TikTok Shop 搜索关键词")
        formats = [f for f in (payload.get("formats") or ["CSV"]) if f in ("CSV", "EXCEL", "JSON", "SQLITE")]
        if not formats:
            formats = ["CSV"]
        pages = max(1, min(50, int(payload.get("pages") or 1)))
        proxies = [x.strip() for x in (payload.get("proxies") or []) if x.strip()]
        cookie = (payload.get("cookie") or "").strip()
        timeout = max(8, int(payload.get("timeout") or 30))
        retries = max(1, int(payload.get("retries") or 3))
        filename = payload.get("filename") or "tiktok_shop"
        out_dir = os.path.join(OUTPUT_ROOT, task.id)

        def worker():
            task.status = "running"
            task.log("TikTok Shop 美区搜索启动")
            if cookie:
                task.log(f"已加载 Cookie：{mask(cookie)}")
            if not proxies:
                task.log("未配置代理：需要美国出口，否则会 404 或触发 Security Check", "warn")
            try:
                items, stats = run_tiktok_task(
                    keywords, pages, cookie=cookie, proxies=proxies,
                    timeout=timeout, retries=retries,
                    on_log=lambda msg, level="info": task.log(msg, level),
                    on_items=lambda rows: task.add_items(rows),
                    on_progress=lambda done, total: setattr(task, "progress", {"done": done, "total": total}),
                    stop_event=task.stop_event,
                )
                if task.stop_event.is_set():
                    task.status = "stopped"
                files = export_all(items, COLUMNS[TASK_TIKTOK], TASK_TIKTOK,
                                   out_dir, filename, formats)
                task.set_files(files)
                task.summary = {"items": len(items), **stats}
                task.progress = {"done": len(keywords), "total": len(keywords)}
                task.log(f"已导出 {len(items)} 条商品到 {len(files)} 个文件", "ok")
                if task.status != "stopped":
                    task.status = "done"
            except Exception as exc:
                task.status = "error"
                task.error = f"{type(exc).__name__}: {exc}"
                task.log(f"任务失败：{task.error}", "error")
            finally:
                task.finished_at = time.time()

        threading.Thread(target=worker, name=f"tiktok-{task.id}", daemon=True).start()


manager = TaskManager()

_PROXY_PORTS = (
    ("http", 7890), ("http", 7897), ("http", 7891), ("http", 10809),
    ("socks5", 10808), ("socks5", 1080), ("http", 2080), ("http", 8080),
    ("http", 8888), ("http", 3128),
)


def detect_local_proxies():
    """自动识别代理：Windows 系统代理 -> 环境变量 -> 本机常见代理端口。"""
    found = []

    def add(proxy):
        proxy = (proxy or "").strip()
        if not proxy:
            return
        if "://" not in proxy:
            proxy = "http://" + proxy
        if proxy not in found:
            found.append(proxy)

    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
                enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
                if enabled:
                    server, _ = winreg.QueryValueEx(key, "ProxyServer")
                    for part in str(server).split(";"):
                        add(part.split("=", 1)[-1])
        except OSError:
            pass

    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY",
                 "https_proxy", "http_proxy", "all_proxy"):
        add(os.environ.get(name) or "")

    for scheme, port in _PROXY_PORTS:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.05):
                add(f"{scheme}://127.0.0.1:{port}")
        except OSError:
            pass

    return found


# ---------------- 页面 ----------------
@app.get("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(WEB_DIR, filename)


@app.get("/<path:filename>")
def web_assets(filename):
    """让 index.html 里的相对路径 app.css / app.js 也能直接访问。"""
    return send_from_directory(WEB_DIR, filename)


# ---------------- 元数据 ----------------
@app.get("/api/meta")
def api_meta():
    return jsonify({
        "tasks": TASKS,
        "sites": list(SITES.keys()),
        "engines": list(ENGINES.keys()),
        "currencies": CURRENCIES,
        "columns": {k: v for k, v in COLUMNS.items()},
        "tiktok": {"region": "美国（US）", "columns": COLUMNS[TASK_TIKTOK]},
        "defaults": {
            "site": next(iter(SITES)),
            "engine": "Scrapling HTTP（指纹伪装）",
            "currency": "USD",
        },
    })


# ---------------- 任务 ----------------
@app.post("/api/tasks")
def api_create_task():
    payload = request.get_json(silent=True) or {}
    platform = (payload.get("platform") or "amazon").lower()
    if platform not in ("amazon", "tiktok"):
        return jsonify({"error": "未知平台"}), 400

    if platform == "amazon":
        task_type = payload.get("task_type") or TASK_SEARCH
        columns = COLUMNS.get(task_type, COLUMNS[TASK_SEARCH])
        task = manager.create("amazon", f"Amazon · {task_type}", columns)
        try:
            manager.start_amazon(task, payload)
        except Exception as exc:
            task.status = "error"
            task.error = str(exc)
            return jsonify({"error": str(exc)}), 400
    else:
        task = manager.create("tiktok", "TikTok Shop · 商品搜索", COLUMNS[TASK_TIKTOK])
        try:
            manager.start_tiktok(task, payload)
        except Exception as exc:
            task.status = "error"
            task.error = str(exc)
            return jsonify({"error": str(exc)}), 400

    return jsonify({"id": task.id}), 201


@app.get("/api/tasks/<task_id>")
def api_task(task_id):
    task = manager.get(task_id)
    if task is None:
        return jsonify({"error": "任务不存在"}), 404
    after_items = max(0, int(request.args.get("items") or 0))
    after_logs = max(0, int(request.args.get("logs") or 0))
    return jsonify(task.snapshot(after_items, after_logs))


@app.post("/api/tasks/<task_id>/stop")
def api_stop(task_id):
    task = manager.get(task_id)
    if task is None:
        return jsonify({"error": "任务不存在"}), 404
    task.stop()
    task.log("收到停止请求…", "warn")
    return jsonify({"ok": True})


@app.get("/api/tasks/<task_id>/download/<path:filename>")
def api_download(task_id, filename):
    task = manager.get(task_id)
    if task is None:
        return jsonify({"error": "任务不存在"}), 404
    safe = os.path.basename(filename)
    path = os.path.join(OUTPUT_ROOT, task.id, safe)
    if not os.path.isfile(path):
        return jsonify({"error": "文件不存在"}), 404
    return send_file(path, as_attachment=True, download_name=safe)


# ---------------- Cookie ----------------
@app.post("/api/cookie/browser")
def api_cookie_browser():
    payload = request.get_json(silent=True) or {}
    browser = (payload.get("browser") or "chrome").lower()
    domain = payload.get("domain") or ""
    try:
        result = import_from_browser(browser, domain)
        result["preview"] = mask(result["cookie"])
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/cookie/file")
def api_cookie_file():
    domain = request.form.get("domain", "")
    if "file" in request.files:
        upload = request.files["file"]
        raw = upload.read()
        if not raw:
            return jsonify({"error": "文件为空"}), 400
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return jsonify({"error": "文件编码无法识别"}), 400
    else:
        payload = request.get_json(silent=True) or {}
        text = payload.get("content") or ""
        domain = payload.get("domain", domain)
    try:
        result = parse_cookie_text(text, domain)
        result["preview"] = mask(result["cookie"])
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/cookie/raw")
def api_cookie_raw():
    payload = request.get_json(silent=True) or {}
    try:
        result = parse_cookie_text(payload.get("content") or "", payload.get("domain") or "")
        result["preview"] = mask(result["cookie"])
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/proxy/detect")
def api_proxy_detect():
    return jsonify({"ok": True, "proxies": detect_local_proxies()})


@app.get("/api/health")
def api_health():
    return jsonify({"ok": True, "time": datetime.now().isoformat(timespec="seconds")})


def run_server(host="127.0.0.1", port=8765, debug=False):
    os.makedirs(OUTPUT_ROOT, exist_ok=True)
    app.run(host=host, port=port, debug=debug, threaded=True, use_reloader=False)


__all__ = ["app", "run_server", "manager"]
