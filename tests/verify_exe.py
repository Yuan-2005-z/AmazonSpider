# -*- coding: utf-8 -*-
"""验证打包后的 exe：体积、自检依赖、解析器。"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(ROOT, "dist", "AmazonSpider.exe")
SELFTEST = os.path.join(ROOT, "dist", "selftest.txt")


def main():
    if not os.path.isfile(EXE):
        print("EXE 不存在:", EXE)
        return 1
    size_mb = os.path.getsize(EXE) / 1024 / 1024
    print(f"EXE: {EXE}\n体积: {size_mb:.1f} MB")

    if os.path.exists(SELFTEST):
        os.remove(SELFTEST)

    print("运行 --selftest …")
    try:
        proc = subprocess.run([EXE, "--selftest"], timeout=180,
                              capture_output=True, text=True)
        print("退出码:", proc.returncode)
    except subprocess.TimeoutExpired:
        print("自检超时")
        return 1

    if os.path.isfile(SELFTEST):
        with open(SELFTEST, encoding="utf-8") as fh:
            text = fh.read()
        print(text)
        return 0 if "RESULT: PASS" in text else 1
    print("未生成 selftest.txt")
    return 1


if __name__ == "__main__":
    sys.exit(main())
