# -*- coding: utf-8 -*-
"""图形界面：深色卡片式布局 / 任务设置 / 高级设置 / 输出 / 日志 / 结果表。"""

import os
import queue
import sys
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from .config import (
    APP_TITLE,
    APP_VERSION,
    COLUMNS,
    DEFAULT_DELAY_MAX,
    DEFAULT_DELAY_MIN,
    CURRENCIES,
    CURRENCY_AUTO,
    DEFAULT_ENGINE_LABEL,
    DEFAULT_PAGES,
    DEFAULT_RETRIES,
    DEFAULT_SITE,
    DEFAULT_TIMEOUT,
    DEFAULT_WORKERS,
    ENGINES,
    SITES,
    TASK_PRODUCT,
    TASK_REVIEW,
    TASK_SEARCH,
    TASKS,
)
from .engine import ScrapeEngine, TaskConfig, normalize_asins
from .fetcher import auto_detect_camoufox

MAX_TREE_ROWS = 3000

# ---------------- 配色 ----------------
BG = "#0f1116"
HEADER_BG = "#141823"
CARD = "#1a1e27"
CARD_ALT = "#222736"
BORDER = "#2a3040"
INPUT_BG = "#232836"
FIELD_BORDER = "#2e3545"
ACCENT = "#ff9900"
ACCENT_HOVER = "#ffb340"
TEXT = "#e6e9f0"
TEXT_MUTED = "#8f97a9"
TEXT_DIM = "#6a7285"
LOG_BG = "#0f1218"
TABLE_BG = "#141821"
TABLE_ALT = "#171c26"

FONT = "Microsoft YaHei UI"
MONO = "Cascadia Mono"

ENGINE_HINTS = {
    "http": "curl_cffi · 模拟 Chrome TLS 指纹，速度最快，适合轻量任务。",
    "scrapling": "Scrapling Fetcher · 隐身请求头，比裸请求更耐风控。",
    "stealth": "Patchright 浏览器 · 自动处理软验证，单线程运行，速度较慢。",
    "camoufox": "Camoufox 定制 Firefox · 抗封最强，约 20–40 秒/页，建议配合代理。",
}


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AmazonSpiderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.engine = None
        self.q = queue.Queue()
        self.item_urls = {}
        self.displayed = 0
        self.total_items = 0
        self.log_fh = None
        self.tree_columns = list(COLUMNS[TASK_SEARCH])

        self.root.title(f"{APP_TITLE}  v{APP_VERSION}")
        self.root.geometry("1360x1080")
        self.root.minsize(1120, 880)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._style()
        self._build_ui()
        self._on_task_change()
        self._on_engine_change()
        self._center_window()
        self._append_log("界面已就绪，选择任务类型、站点与关键词后点击「开始采集」。", "info")
        self.root.after(120, self._pump)

    # ---------------- 样式 ----------------
    def _style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        body = (FONT, 9)
        small = (FONT, 8)
        bold = (FONT, 9, "bold")

        self.root.option_add("*Font", body)
        self.root.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#33415c")
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.font", body)

        style.configure(".", background=CARD, foreground=TEXT, font=body,
                        borderwidth=0, focuscolor=CARD)
        style.configure("TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", foreground=TEXT_MUTED)
        style.configure("Hint.TLabel", foreground=TEXT_DIM, font=small)
        style.configure("Section.TLabel", font=(FONT, 10, "bold"), foreground="#ffffff")

        # 输入类控件
        for name in ("TEntry", "TCombobox", "TSpinbox"):
            style.configure(name, fieldbackground=INPUT_BG, background=INPUT_BG,
                            foreground=TEXT, insertcolor=ACCENT,
                            bordercolor=FIELD_BORDER, lightcolor=INPUT_BG,
                            darkcolor=INPUT_BG, arrowcolor=TEXT_MUTED,
                            padding=5, relief="flat")
            style.map(name,
                      bordercolor=[("focus", ACCENT), ("!focus", FIELD_BORDER)],
                      fieldbackground=[("readonly", INPUT_BG), ("disabled", "#1b1f29")],
                      foreground=[("readonly", TEXT), ("disabled", TEXT_DIM)],
                      arrowcolor=[("active", ACCENT)])
        style.configure("TSpinbox", arrowcolor=TEXT_MUTED)

        # 复选框
        style.configure("TCheckbutton", background=CARD, foreground=TEXT,
                        indicatorbackground=INPUT_BG, indicatorforeground=ACCENT,
                        upperbordercolor=FIELD_BORDER, lowerbordercolor=FIELD_BORDER)
        style.map("TCheckbutton",
                  background=[("active", CARD)],
                  foreground=[("active", "#ffffff")],
                  indicatorbackground=[("selected", ACCENT), ("!selected", INPUT_BG)],
                  indicatorforeground=[("selected", "#1b1405")])

        # 按钮
        style.configure("TButton", background=CARD_ALT, foreground=TEXT,
                        bordercolor=BORDER, lightcolor=CARD_ALT, darkcolor=CARD_ALT,
                        padding=(14, 6), relief="flat", font=body)
        style.map("TButton",
                  background=[("active", "#2c3342"), ("pressed", "#262c3a"),
                              ("disabled", "#1d212b")],
                  foreground=[("disabled", TEXT_DIM)],
                  bordercolor=[("active", BORDER)])

        style.configure("Ghost.TButton", background="#252b38", foreground="#c7cedb",
                        padding=(10, 5))
        style.map("Ghost.TButton",
                  background=[("active", "#303748")],
                  foreground=[("active", "#ffffff")])

        style.configure("Accent.TButton", background=ACCENT, foreground="#1b1405",
                        font=(FONT, 10, "bold"), padding=(22, 8),
                        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Accent.TButton",
                  background=[("active", ACCENT_HOVER), ("pressed", "#e68a00"),
                              ("disabled", "#4a3d25")],
                  foreground=[("disabled", "#8b7c60")],
                  bordercolor=[("active", ACCENT_HOVER)])

        # 进度条
        style.configure("Horizontal.TProgressbar", troughcolor=INPUT_BG,
                        background=ACCENT, bordercolor=INPUT_BG,
                        lightcolor=ACCENT, darkcolor=ACCENT, thickness=7)

        # 笔记本
        style.configure("TNotebook", background=BG, borderwidth=0,
                        tabmargins=(0, 0, 0, 0))
        style.configure("TNotebook.Tab", background=HEADER_BG, foreground=TEXT_MUTED,
                        padding=(22, 9), borderwidth=0, font=body)
        style.map("TNotebook.Tab",
                  background=[("selected", CARD)],
                  foreground=[("selected", "#ffffff")],
                  expand=[("selected", (0, 0, 0, 0))])

        # 表格
        style.configure("Treeview", background=TABLE_BG, fieldbackground=TABLE_BG,
                        foreground="#cfd6e3", borderwidth=0, rowheight=26,
                        font=body)
        style.map("Treeview",
                  background=[("selected", "#2b3a55")],
                  foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background="#20242f",
                        foreground="#9aa3b5", relief="flat", font=bold,
                        padding=(8, 7), borderwidth=0)
        style.map("Treeview.Heading",
                  background=[("active", "#262c3a")],
                  foreground=[("active", "#ffffff")])

        # 滚动条
        style.configure("TScrollbar", background="#2a3040", troughcolor=BG,
                        bordercolor=BG, arrowcolor="#7d8598", relief="flat",
                        width=10)
        style.map("TScrollbar",
                  background=[("active", "#3a4254"), ("pressed", "#465068")],
                  arrowcolor=[("active", ACCENT)])

    # ---------------- 组件辅助 ----------------
    def _card(self, parent, title, subtitle=""):
        card = tk.Frame(parent, bg=CARD, highlightbackground=BORDER,
                        highlightthickness=1)
        head = tk.Frame(card, bg=CARD)
        head.pack(fill="x", padx=14, pady=(12, 0))
        tk.Frame(head, bg=ACCENT, width=3, height=14).pack(side="left", pady=1)
        tk.Label(head, text=title, bg=CARD, fg="#ffffff",
                 font=(FONT, 10, "bold")).pack(side="left", padx=(8, 0))
        if subtitle:
            tk.Label(head, text=subtitle, bg=CARD, fg=TEXT_DIM,
                     font=(FONT, 8)).pack(side="right")
        body = tk.Frame(card, bg=CARD)
        body.pack(fill="both", expand=True, padx=14, pady=(10, 14))
        return card, body

    def _label(self, parent, text, muted=False, small=False):
        font = (FONT, 8) if small else (FONT, 9)
        return tk.Label(parent, text=text, bg=CARD,
                        fg=TEXT_MUTED if muted else TEXT, font=font)

    def _text(self, parent, height, mono=True, wrap="none"):
        return tk.Text(parent, height=height, wrap=wrap, undo=True,
                       font=((MONO if mono else FONT), 9),
                       bg="#181c25", fg="#d7dce6", insertbackground=ACCENT,
                       selectbackground="#33415c", selectforeground="#ffffff",
                       relief="flat", bd=0, highlightthickness=1,
                       highlightbackground=FIELD_BORDER,
                       highlightcolor=ACCENT, padx=8, pady=6)

    def _scroll_text(self, parent, text, row=0, col=0, sticky="nsew"):
        text.grid(row=row, column=col, sticky=sticky)
        sb = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
        sb.grid(row=row, column=col + 1, sticky="ns")
        text.configure(yscrollcommand=sb.set)
        return sb

    def _center_window(self):
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w = min(1360, sw - 80)
        h = min(1080, sh - 100)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - 20)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ---------------- 布局 ----------------
    def _build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1, minsize=210)

        self._build_header().grid(row=0, column=0, sticky="ew")
        self._build_body().grid(row=1, column=0, sticky="nsew",
                                padx=16, pady=(12, 0))
        self._build_actionbar().grid(row=2, column=0, sticky="ew",
                                     padx=16, pady=(10, 8))
        self.notebook = ttk.Notebook(root)
        self.notebook.grid(row=3, column=0, sticky="nsew",
                           padx=16, pady=(0, 14))
        self._build_log_tab(self.notebook)
        self._build_result_tab(self.notebook)

    def _build_header(self):
        bar = tk.Frame(self.root, bg=HEADER_BG, height=68)
        bar.grid_propagate(False)
        bar.columnconfigure(1, weight=1)

        logo = tk.Canvas(bar, width=38, height=38, bg=HEADER_BG,
                         highlightthickness=0, bd=0)
        logo.grid(row=0, column=0, padx=(18, 12), pady=15)
        logo.create_polygon(8, 2, 30, 2, 36, 8, 36, 30, 30, 36, 8, 36,
                            2, 30, 2, 8, smooth=True, fill=ACCENT, outline="")
        logo.create_text(19, 19, text="A", fill="#1b1405",
                         font=(FONT, 16, "bold"))

        brand = tk.Frame(bar, bg=HEADER_BG)
        brand.grid(row=0, column=1, sticky="w")
        tk.Label(brand, text="AmazonSpider", bg=HEADER_BG, fg="#ffffff",
                 font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(brand, text="亚马逊多站点数据采集器", bg=HEADER_BG,
                 fg=TEXT_MUTED, font=(FONT, 9)).pack(anchor="w")

        right = tk.Frame(bar, bg=HEADER_BG)
        right.grid(row=0, column=2, sticky="e", padx=(0, 18))
        tk.Label(right, text="●  Windows 桌面版", bg=HEADER_BG, fg="#6f7a8f",
                 font=(FONT, 8)).pack(side="left", padx=(0, 10))
        tk.Label(right, text=f"v{APP_VERSION}", bg="#232836", fg="#aeb6c6",
                 font=(FONT, 8, "bold"), padx=10, pady=3).pack(side="left")
        return bar

    def _build_body(self):
        body = tk.Frame(self.root, bg=BG)
        body.columnconfigure(0, weight=3, minsize=600)
        body.columnconfigure(1, weight=2, minsize=350)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)

        task_card, task_body = self._card(left, "任务设置", "TASK")
        task_card.grid(row=0, column=0, sticky="ew")
        self._build_task_body(task_body)

        adv_card, adv_body = self._card(left, "高级设置", "OPTIONAL")
        adv_card.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._build_adv_body(adv_body)

        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)

        eng_card, eng_body = self._card(right, "采集引擎", "ENGINE")
        eng_card.grid(row=0, column=0, sticky="ew")
        self._build_engine_body(eng_body)

        out_card, out_body = self._card(right, "输出设置", "OUTPUT")
        out_card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self._build_out_body(out_body)
        return body

    def _build_task_body(self, body):
        body.columnconfigure(3, weight=1)
        body.rowconfigure(2, weight=1)

        self._label(body, "任务类型").grid(row=0, column=0, sticky="w")
        self.cmb_task = ttk.Combobox(body, values=TASKS, state="readonly", width=13)
        self.cmb_task.set(TASK_SEARCH)
        self.cmb_task.grid(row=0, column=1, sticky="w", padx=(6, 14))
        self.cmb_task.bind("<<ComboboxSelected>>", lambda e: self._on_task_change())

        self._label(body, "站点").grid(row=0, column=2, sticky="w")
        self.cmb_site = ttk.Combobox(body, values=list(SITES.keys()),
                                     state="readonly", width=20)
        self.cmb_site.set(DEFAULT_SITE)
        self.cmb_site.grid(row=0, column=3, sticky="ew", padx=(6, 14))

        self._label(body, "页数").grid(row=0, column=4, sticky="w")
        self.spn_pages = ttk.Spinbox(body, from_=1, to=100, width=5)
        self.spn_pages.set(DEFAULT_PAGES)
        self.spn_pages.grid(row=0, column=5, sticky="w", padx=(6, 0))

        self.input_label = self._label(body, "关键词（每行一个）")
        self.input_label.grid(row=1, column=0, columnspan=4, sticky="w",
                              pady=(14, 4))
        tk.Label(body, text="详情/评论页数自动忽略", bg=CARD, fg=TEXT_DIM,
                 font=(FONT, 8)).grid(row=1, column=4, columnspan=2,
                                       sticky="e", pady=(14, 4))

        wrap = tk.Frame(body, bg=CARD)
        wrap.grid(row=2, column=0, columnspan=6, sticky="nsew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        self.txt_input = self._text(wrap, height=5)
        self._scroll_text(wrap, self.txt_input)

    def _build_adv_body(self, body):
        body.columnconfigure(0, weight=1)

        head = tk.Frame(body, bg=CARD)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        self._label(head, "代理列表").grid(row=0, column=0, sticky="w")
        tk.Label(head, text="自动轮换 · 每行一个",
                 bg=CARD, fg=TEXT_DIM, font=(FONT, 8)).grid(row=0, column=1, sticky="e")

        wrap = tk.Frame(body, bg=CARD)
        wrap.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        wrap.columnconfigure(0, weight=1)
        self.txt_proxy = self._text(wrap, height=2)
        self._scroll_text(wrap, self.txt_proxy)

        row = tk.Frame(body, bg=CARD)
        row.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        row.columnconfigure(1, weight=1)
        self._label(row, "Cookie").grid(row=0, column=0, sticky="w")
        self.ent_cookie = ttk.Entry(row)
        self.ent_cookie.grid(row=0, column=1, sticky="ew", padx=(10, 0))

        opts = tk.Frame(body, bg=CARD)
        opts.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.spn_workers = self._spin(opts, 0, 0, "并发", DEFAULT_WORKERS, 1, 16, 3)
        self.spn_delay_min = self._spin(opts, 0, 2, "最小延迟(秒)", DEFAULT_DELAY_MIN, 0, 60, 3, 0.5)
        self.spn_delay_max = self._spin(opts, 0, 4, "最大延迟(秒)", DEFAULT_DELAY_MAX, 0, 60, 3, 0.5)
        self.spn_qps = self._spin(opts, 1, 0, "QPS 上限", 0, 0, 100, 3, 0.5)
        self.spn_timeout = self._spin(opts, 1, 2, "超时(秒)", DEFAULT_TIMEOUT, 5, 120, 3)
        self.spn_retries = self._spin(opts, 1, 4, "重试次数", DEFAULT_RETRIES, 1, 10, 3)

        self._label(opts, "货币").grid(row=2, column=0, sticky="w", padx=(0, 6), pady=(8, 0))
        self.cmb_currency = ttk.Combobox(opts, values=CURRENCIES, state="readonly",
                                         width=12)
        self.cmb_currency.set(CURRENCY_AUTO)
        self.cmb_currency.grid(row=2, column=1, sticky="w", pady=(8, 0))

        tk.Label(body,
                 text="代理格式：http://ip:port 或 socks5://user:pass@ip:port\n"
                      "提示：评论任务需要登录后的 Cookie；并发越高越容易被风控，建议 2–4。",
                 bg=CARD, fg=TEXT_DIM, font=(FONT, 8), wraplength=620,
                 justify="left").grid(row=4, column=0, sticky="w", pady=(12, 0))

    def _build_engine_body(self, body):
        body.columnconfigure(0, weight=1)

        self.cmb_engine = ttk.Combobox(body, values=list(ENGINES.keys()),
                                       state="readonly")
        self.cmb_engine.set(DEFAULT_ENGINE_LABEL)
        self.cmb_engine.grid(row=0, column=0, sticky="ew")
        self.cmb_engine.bind("<<ComboboxSelected>>", lambda e: self._on_engine_change())

        self.engine_hint = tk.Label(body, text="", bg=CARD, fg=TEXT_MUTED,
                                    font=(FONT, 8), wraplength=320,
                                    justify="left")
        self.engine_hint.grid(row=1, column=0, sticky="w", pady=(8, 0))

        self._label(body, "Camoufox 路径").grid(row=2, column=0, sticky="w",
                                                 pady=(12, 4))
        prow = tk.Frame(body, bg=CARD)
        prow.grid(row=3, column=0, sticky="ew")
        prow.columnconfigure(0, weight=1)
        self.ent_camoufox = ttk.Entry(prow)
        detected = ""
        try:
            detected = auto_detect_camoufox()
        except Exception:
            pass
        if detected:
            self.ent_camoufox.insert(0, detected)
        self.ent_camoufox.grid(row=0, column=0, sticky="ew")
        ttk.Button(prow, text="浏览", style="Ghost.TButton",
                   command=self._choose_camoufox).grid(row=0, column=1, padx=(6, 0))

        tk.Label(body, text="HTTP 快但易被风控；Camoufox 最稳但较慢。",
                 bg=CARD, fg=TEXT_DIM, font=(FONT, 8), wraplength=320,
                 justify="left").grid(row=4, column=0, sticky="w", pady=(10, 0))

    def _build_out_body(self, body):
        body.columnconfigure(0, weight=1)

        self._label(body, "输出目录").grid(row=0, column=0, sticky="w")
        drow = tk.Frame(body, bg=CARD)
        drow.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        drow.columnconfigure(0, weight=1)
        self.ent_outdir = ttk.Entry(drow)
        self.ent_outdir.insert(0, os.path.join(app_dir(), "output"))
        self.ent_outdir.grid(row=0, column=0, sticky="ew")
        ttk.Button(drow, text="浏览", style="Ghost.TButton",
                   command=self._choose_dir).grid(row=0, column=1, padx=(6, 0))

        self._label(body, "导出格式").grid(row=2, column=0, sticky="w",
                                            pady=(14, 2))
        fmt = tk.Frame(body, bg=CARD)
        fmt.grid(row=3, column=0, sticky="w")
        self.var_csv = tk.BooleanVar(value=True)
        self.var_xlsx = tk.BooleanVar(value=True)
        self.var_json = tk.BooleanVar(value=False)
        self.var_sqlite = tk.BooleanVar(value=False)
        ttk.Checkbutton(fmt, text="CSV", variable=self.var_csv).grid(row=0, column=0, padx=(0, 14), sticky="w")
        ttk.Checkbutton(fmt, text="Excel", variable=self.var_xlsx).grid(row=0, column=1, padx=(0, 14), sticky="w")
        ttk.Checkbutton(fmt, text="JSON", variable=self.var_json).grid(row=1, column=0, padx=(0, 14), pady=(6, 0), sticky="w")
        ttk.Checkbutton(fmt, text="SQLite", variable=self.var_sqlite).grid(row=1, column=1, padx=(0, 14), pady=(6, 0), sticky="w")

        self._label(body, "文件名前缀").grid(row=4, column=0, sticky="w",
                                              pady=(14, 4))
        self.ent_name = ttk.Entry(body)
        self.ent_name.insert(0, "amazon_data")
        self.ent_name.grid(row=5, column=0, sticky="ew")

    def _build_actionbar(self):
        bar = tk.Frame(self.root, bg=HEADER_BG, highlightbackground=BORDER,
                       highlightthickness=1)
        bar.columnconfigure(4, weight=1)

        self.btn_start = ttk.Button(bar, text="开始采集", style="Accent.TButton",
                                    command=self._start)
        self.btn_start.grid(row=0, column=0, padx=(12, 8), pady=9)
        self.btn_stop = ttk.Button(bar, text="停止", style="TButton",
                                   command=self._stop, state="disabled")
        self.btn_stop.grid(row=0, column=1, padx=(0, 16), pady=9)

        tk.Label(bar, text="进度", bg=HEADER_BG, fg=TEXT_DIM,
                 font=(FONT, 8)).grid(row=0, column=2, padx=(0, 8))
        self.progress = ttk.Progressbar(bar, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=3, sticky="ew", ipadx=60)
        self.progress.configure(length=260)

        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bar, textvariable=self.status_var, bg=HEADER_BG, fg=TEXT_MUTED,
                 font=(FONT, 9)).grid(row=0, column=4, sticky="e", padx=16)
        return bar

    def _on_engine_change(self):
        engine = ENGINES.get(self.cmb_engine.get(), "http")
        self.ent_camoufox.configure(state="normal" if engine == "camoufox" else "disabled")
        self.engine_hint.configure(text=ENGINE_HINTS.get(engine, ""))

    def _choose_camoufox(self):
        path = filedialog.askopenfilename(
            title="选择 camoufox.exe",
            filetypes=[("Camoufox", "camoufox.exe"), ("可执行文件", "*.exe")])
        if path:
            self.ent_camoufox.configure(state="normal")
            self.ent_camoufox.delete(0, "end")
            self.ent_camoufox.insert(0, path)

    def _spin(self, parent, row, col, label, value, frm, to, width, step=1):
        self._label(parent, label).grid(row=row, column=col, padx=(0, 6),
                                        pady=(0, 8), sticky="w")
        spn = ttk.Spinbox(parent, from_=frm, to=to, width=width, increment=step)
        spn.set(value)
        spn.grid(row=row, column=col + 1, padx=(0, 18), pady=(0, 8), sticky="w")
        return spn

    def _build_log_tab(self, notebook):
        tab = tk.Frame(notebook, bg=LOG_BG)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.txt_log = tk.Text(tab, state="disabled", wrap="word",
                               font=(MONO, 9), background=LOG_BG,
                               foreground="#d7dce6", insertbackground=ACCENT,
                               selectbackground="#33415c", relief="flat",
                               bd=0, highlightthickness=0, padx=12, pady=10)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tab, orient="vertical", command=self.txt_log.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.tag_configure("warn", foreground="#e5c07b")
        self.txt_log.tag_configure("error", foreground="#e06c75")
        self.txt_log.tag_configure("ok", foreground="#98c379")
        self.txt_log.tag_configure("info", foreground="#d7dce6")
        notebook.add(tab, text="  运行日志  ")

    def _build_result_tab(self, notebook):
        tab = tk.Frame(notebook, bg=TABLE_BG)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(tab, columns=self.tree_columns, show="headings",
                                 selectmode="extended")
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb = ttk.Scrollbar(tab, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(tab, orient="horizontal", command=self.tree.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.bind("<Double-1>", self._open_selected)
        self._apply_tree_columns(self.tree_columns)
        notebook.add(tab, text="  结果数据  ")

    def _apply_tree_columns(self, columns):
        widths = {
            "ASIN": 105, "标题": 320, "价格": 90, "评分": 60, "评论数": 75,
            "广告": 55, "图片": 180, "链接": 200, "评论ID": 110, "日期": 120,
            "作者": 120, "已验证": 60, "有用数": 60, "页码": 55, "内容": 420,
            "品牌": 120, "库存状态": 130, "卖家": 140, "主图": 180, "五点描述": 420,
        }
        self.tree.configure(columns=columns)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=widths.get(col, 120), minwidth=50,
                             anchor="w", stretch=False)
        self.tree_columns = list(columns)

    # ---------------- 事件 ----------------
    def _on_task_change(self):
        task = self.cmb_task.get()
        if task == TASK_SEARCH:
            self.input_label.configure(text="关键词（每行一个）")
        elif task == TASK_PRODUCT:
            self.input_label.configure(text="ASIN（每行一个，也可直接粘贴商品链接）")
        else:
            self.input_label.configure(text="ASIN（每行一个，评论任务建议配合 Cookie 使用）")
        self._apply_tree_columns(COLUMNS[task])

    def _choose_dir(self):
        path = filedialog.askdirectory(initialdir=self.ent_outdir.get() or app_dir())
        if path:
            self.ent_outdir.delete(0, "end")
            self.ent_outdir.insert(0, path)

    def _open_selected(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        url = self.item_urls.get(sel[0])
        if url:
            webbrowser.open(url)

    # ---------------- 采集控制 ----------------
    def _collect_config(self):
        task = self.cmb_task.get()
        text = self.txt_input.get("1.0", "end").strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

        if task == TASK_SEARCH:
            if not lines:
                messagebox.showwarning("提示", "请至少输入一个关键词")
                return None
            keywords, asins = lines, []
        else:
            asins = normalize_asins(lines)
            if not asins:
                messagebox.showwarning("提示", "请至少输入一个有效的 ASIN（10 位）或商品链接")
                return None
            keywords = []

        formats = []
        if self.var_csv.get():
            formats.append("CSV")
        if self.var_xlsx.get():
            formats.append("EXCEL")
        if self.var_json.get():
            formats.append("JSON")
        if self.var_sqlite.get():
            formats.append("SQLITE")
        if not formats:
            messagebox.showwarning("提示", "请至少选择一种导出格式")
            return None

        try:
            cfg = TaskConfig(
                task_type=task,
                site_key=self.cmb_site.get(),
                keywords=keywords,
                asins=asins,
                pages=int(float(self.spn_pages.get())),
                proxies=[ln.strip() for ln in self.txt_proxy.get("1.0", "end").splitlines() if ln.strip()],
                cookie=self.ent_cookie.get().strip(),
                workers=int(float(self.spn_workers.get())),
                timeout=int(float(self.spn_timeout.get())),
                retries=int(float(self.spn_retries.get())),
                delay_min=float(self.spn_delay_min.get()),
                delay_max=float(self.spn_delay_max.get()),
                qps=float(self.spn_qps.get()),
                engine=ENGINES.get(self.cmb_engine.get(), "http"),
                camoufox_path=self.ent_camoufox.get().strip(),
                currency=self.cmb_currency.get(),
                output_dir=self.ent_outdir.get().strip() or os.path.join(app_dir(), "output"),
                formats=formats,
                filename=self.ent_name.get().strip() or "amazon_data",
            )
        except ValueError:
            messagebox.showwarning("提示", "数字参数格式不正确，请检查并发/延迟/超时等设置")
            return None
        if cfg.pages < 1:
            cfg.pages = 1
        return cfg

    def _start(self):
        if self.engine is not None and self.engine.is_running():
            return
        cfg = self._collect_config()
        if cfg is None:
            return

        self._clear_results()
        self._clear_log()
        self._open_log_file(cfg)

        self.engine = ScrapeEngine(
            cfg,
            on_log=self._on_log,
            on_progress=self._on_progress,
            on_items=self._on_items,
            on_done=self._on_done,
        )
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.progress.configure(value=0)
        self.status_var.set("启动中…")
        self.engine.start()

    def _stop(self):
        if self.engine is not None and self.engine.is_running():
            self.btn_stop.configure(state="disabled")
            self.status_var.set("正在停止…")
            self.engine.stop()

    # ---------------- 引擎回调（非主线程） ----------------
    def _on_log(self, msg, level="info"):
        self.q.put(("log", msg, level))

    def _on_progress(self, done, total):
        self.q.put(("progress", done, total))

    def _on_items(self, items, task):
        self.q.put(("items", items, task))

    def _on_done(self, summary, files):
        self.q.put(("done", summary, files))

    # ---------------- 主线程事件泵 ----------------
    def _pump(self):
        try:
            while True:
                event = self.q.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._append_log(event[1], event[2])
                elif kind == "progress":
                    self._update_progress(event[1], event[2])
                elif kind == "items":
                    self._append_items(event[1], event[2])
                elif kind == "done":
                    self._finish(event[1], event[2])
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _update_progress(self, done, total):
        pct = (done / total * 100) if total else 0
        self.progress.configure(value=pct)
        self.status_var.set(f"进度 {done}/{total}  |  数据 {self.total_items} 条")

    def _append_log(self, msg, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", line, level)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")
        if self.log_fh:
            try:
                self.log_fh.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
                self.log_fh.flush()
            except Exception:
                pass

    def _append_items(self, items, task):
        if task != self.cmb_task.get() and self.displayed == 0:
            self._apply_tree_columns(COLUMNS[task])
        self.total_items += len(items)
        for item in items:
            if self.displayed >= MAX_TREE_ROWS:
                continue
            tag = "even" if self.displayed % 2 == 0 else "odd"
            iid = self.tree.insert("", "end", tags=(tag,),
                                   values=[item.get(c, "") for c in self.tree_columns])
            if item.get("链接"):
                self.item_urls[iid] = item["链接"]
            self.displayed += 1
        self.tree.tag_configure("even", background=TABLE_BG)
        self.tree.tag_configure("odd", background=TABLE_ALT)
        if self.displayed >= MAX_TREE_ROWS and self.total_items > MAX_TREE_ROWS:
            self.status_var.set(f"数据 {self.total_items} 条（表格仅显示前 {MAX_TREE_ROWS} 条，导出含全部）")
        else:
            self.status_var.set(f"数据 {self.total_items} 条")

    def _finish(self, summary, files):
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        if summary.get("total"):
            self.progress.configure(value=100)
        if self.log_fh:
            try:
                self.log_fh.close()
            except Exception:
                pass
            self.log_fh = None

        msg = (
            f"任务数：{summary.get('total', 0)}    完成：{summary.get('done', 0)}\n"
            f"数据条数：{summary.get('items', 0)}    重复跳过：{summary.get('duplicates', 0)}\n"
            f"失败：{summary.get('failed', 0)}    验证码：{summary.get('blocked', 0)}    "
            f"空壳页：{summary.get('shell', 0)}    登录墙：{summary.get('login_wall', 0)}\n"
        )
        if summary.get("stopped"):
            msg += "\n（已手动停止，已采集部分已导出）\n"
        if files:
            msg += "\n导出文件：\n" + "\n".join(files)
        if summary.get("error"):
            msg += f"\n\n错误：{summary['error']}"
        if summary.get("failures"):
            msg += "\n\n失败示例：\n" + "\n".join(
                f"  {f['task']}/{f['key']} p{f['page']}: {f['error']}"
                for f in summary["failures"][:5]
            )
        self.status_var.set("完成" if not summary.get("stopped") else "已停止")
        if files or summary.get("items"):
            messagebox.showinfo("采集完成", msg)
        else:
            messagebox.showwarning("采集结束", msg)

    # ---------------- 辅助 ----------------
    def _clear_results(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.item_urls.clear()
        self.displayed = 0
        self.total_items = 0

    def _clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _open_log_file(self, cfg):
        try:
            os.makedirs(cfg.output_dir, exist_ok=True)
            stem = cfg.filename or "amazon_data"
            path = os.path.join(cfg.output_dir, f"{stem}_log.txt")
            self.log_fh = open(path, "w", encoding="utf-8")
        except Exception:
            self.log_fh = None

    def _on_close(self):
        if self.engine is not None and self.engine.is_running():
            if not messagebox.askyesno("退出", "采集仍在进行，确定退出吗？"):
                return
            self.engine.stop()
            time.sleep(0.2)
        if self.log_fh:
            try:
                self.log_fh.close()
            except Exception:
                pass
        self.root.destroy()


def run():
    root = tk.Tk()
    AmazonSpiderApp(root)
    root.mainloop()
