# -*- coding: utf-8 -*-
"""AmazonSpider 程序入口。"""

import os
import sys
import traceback


def _set_dpi():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _crash_path():
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "crash.log")


def _selftest():
    """打包后自检：依赖是否随包、解析器是否可用。结果写入 selftest.txt。"""
    lines = []
    ok = True
    for mod in ["bs4", "lxml", "openpyxl", "curl_cffi", "requests"]:
        try:
            __import__(mod)
            lines.append(f"{mod}: OK")
        except Exception as exc:
            ok = False
            lines.append(f"{mod}: FAIL {type(exc).__name__}: {exc}")
    for mod in ["scrapling", "camoufox", "patchright", "playwright"]:
        try:
            __import__(mod)
            lines.append(f"{mod}: OK")
        except Exception as exc:
            tb = traceback.format_exc().strip().splitlines()
            lines.append(f"{mod}: MISSING {type(exc).__name__}: {exc}")
            lines.extend("    " + row for row in tb[-6:])
    try:
        from app.fetcher import auto_detect_camoufox
        path = auto_detect_camoufox()
        lines.append(f"camoufox_browser: {'OK ' + path if path else 'NOT FOUND'}")
    except Exception as exc:
        lines.append(f"camoufox_browser: FAIL {type(exc).__name__}")

    try:
        from app.parsers import parse_search
        html = ('<div data-component-type="s-search-result" data-asin="B0TEST0001">'
                '<h2><a><span>测试商品</span></a></h2>'
                '<span class="a-price"><span class="a-offscreen">$1.99</span></span></div>')
        items = parse_search(html, "https://www.amazon.com")
        if items and items[0]["ASIN"] == "B0TEST0001":
            lines.append("parser: OK")
        else:
            ok = False
            lines.append("parser: FAIL empty result")
    except Exception as exc:
        ok = False
        lines.append(f"parser: FAIL {type(exc).__name__}: {exc}")

    lines.append("RESULT: " + ("PASS" if ok else "FAIL"))
    text = "\n".join(lines)
    for path in (os.path.join(os.path.dirname(sys.executable), "selftest.txt"),
                 os.path.join(os.getcwd(), "selftest.txt")):
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            break
        except Exception:
            continue
    return 0 if ok else 1


def main():
    _set_dpi()
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    try:
        import tkinter as tk
        from app.gui import AmazonSpiderApp
        root = tk.Tk()
        AmazonSpiderApp(root)
        root.mainloop()
    except Exception:
        try:
            with open(_crash_path(), "a", encoding="utf-8") as fh:
                fh.write("\n=== crash ===\n")
                fh.write(traceback.format_exc())
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
