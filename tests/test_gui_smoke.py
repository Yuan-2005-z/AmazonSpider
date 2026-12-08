# -*- coding: utf-8 -*-
"""GUI 冒烟测试：创建窗口、切换任务类型与引擎，然后自动关闭。"""

import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import TASK_PRODUCT, TASK_REVIEW, TASKS  # noqa: E402
from app.gui import AmazonSpiderApp  # noqa: E402


def main():
    root = tk.Tk()
    app = AmazonSpiderApp(root)

    results = []

    def step():
        try:
            for task in TASKS:
                app.cmb_task.set(task)
                app._on_task_change()
                results.append((task, list(app.tree_columns)))
            app.cmb_task.set(TASK_REVIEW)
            app._on_task_change()

            # 引擎切换
            for label in app.cmb_engine["values"]:
                app.cmb_engine.set(label)
                app._on_engine_change()
                results.append((label, str(app.ent_camoufox.cget("state"))))
            app.cmb_engine.set("Camoufox 隐身浏览器（最稳）")
            app._on_engine_change()

            print("任务列数:", [(t, len(c)) for t, c in results[:3]])
            print("引擎状态:", [r for r in results[3:]])
            print("Camoufox 路径:", app.ent_camoufox.get() or "(未检测到)")
            print("GUI_SMOKE_OK")
        finally:
            root.destroy()

    root.after(300, step)
    root.mainloop()


if __name__ == "__main__":
    main()
