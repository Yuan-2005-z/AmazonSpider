# -*- coding: utf-8 -*-
"""AmazonSpider Web 版入口。

双击 `启动Web版.bat` 或在命令行运行：
    python web_main.py [--port 8765] [--no-browser]
"""

import argparse
import os
import socket
import sys
import threading
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _port_free(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def _pick_port(host, start, tries=30):
    for port in range(start, start + tries):
        if _port_free(host, port):
            return port
    raise SystemExit(f"端口 {start}-{start + tries - 1} 都被占用，请用 --port 指定其他端口")


def main():
    parser = argparse.ArgumentParser(description="AmazonSpider 本地 Web 版")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--strict-port", action="store_true", help="端口被占用时直接报错")
    args = parser.parse_args()

    if args.strict_port:
        if not _port_free(args.host, args.port):
            raise SystemExit(f"端口 {args.port} 已被占用")
        port = args.port
    else:
        port = _pick_port(args.host, args.port)

    url = f"http://{args.host}:{port}/"
    print("=" * 56)
    print("  AmazonSpider Web 版")
    print(f"  地址: {url}")
    print("  关闭窗口或按 Ctrl+C 停止服务")
    print("=" * 56)

    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    from app.web import run_server
    run_server(host=args.host, port=port)


if __name__ == "__main__":
    main()
