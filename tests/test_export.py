# -*- coding: utf-8 -*-
"""导出格式测试：CSV / Excel / JSON / SQLite 内容一致性。"""

import csv
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import COLUMNS, TASK_REVIEW, TASK_SEARCH  # noqa: E402
from app.exporter import export_all  # noqa: E402

SEARCH_ITEMS = [
    {"ASIN": "B0TEST0001", "标题": "商品一", "价格": "$1.99", "评分": "4.5",
     "评论数": "123", "广告": "否", "图片": "http://img/1.jpg",
     "链接": "https://x/dp/B0TEST0001"},
    {"ASIN": "B0TEST0002", "标题": "商品二", "价格": "$2.99", "评分": "4.0",
     "评论数": "45", "广告": "是", "图片": "http://img/2.jpg",
     "链接": "https://x/dp/B0TEST0002"},
]

REVIEW_ITEMS = [
    {"ASIN": "B0TEST0001", "评论ID": "R1", "标题": "好", "评分": "5",
     "日期": "2026-01-01", "作者": "张三", "已验证": "是", "有用数": "3",
     "页码": 1, "内容": "很好用", "链接": "https://x/dp/B0TEST0001"},
    {"ASIN": "B0TEST0001", "评论ID": "R2", "标题": "一般", "评分": "3",
     "日期": "2026-01-02", "作者": "李四", "已验证": "否", "有用数": "0",
     "页码": 1, "内容": "还行", "链接": "https://x/dp/B0TEST0001"},
]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        files = export_all(SEARCH_ITEMS, COLUMNS[TASK_SEARCH], TASK_SEARCH,
                           tmp, "t", ["CSV", "EXCEL", "JSON", "SQLITE"])
        print("生成:", [os.path.basename(f) for f in files])
        assert len(files) == 4

        csv_path = [f for f in files if f.endswith(".csv")][0]
        with open(csv_path, encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        assert rows[0] == COLUMNS[TASK_SEARCH], rows[0]
        assert len(rows) == 3, len(rows)
        assert rows[1][0] == "B0TEST0001"

        json_path = [f for f in files if f.endswith(".json")][0]
        with open(json_path, encoding="utf-8") as fh:
            data = json.load(fh)
        assert len(data) == 2 and data[1]["ASIN"] == "B0TEST0002"
        assert set(data[0].keys()) == set(COLUMNS[TASK_SEARCH])

        db_path = [f for f in files if f.endswith(".db")][0]
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute('SELECT COUNT(*) FROM "search_results"').fetchone()[0]
            assert count == 2, count
            title = conn.execute(
                'SELECT "标题" FROM "search_results" WHERE "ASIN"=?', ("B0TEST0002",)
            ).fetchone()[0]
            assert title == "商品二", title
        finally:
            conn.close()

        # Excel 再导入校验
        from openpyxl import load_workbook
        xlsx_path = [f for f in files if f.endswith(".xlsx")][0]
        wb = load_workbook(xlsx_path)
        ws = wb.active
        assert ws.max_row == 3 and ws.max_column == len(COLUMNS[TASK_SEARCH])
        assert ws.cell(2, 1).value == "B0TEST0001"

        # 评论表主键去重
        rfiles = export_all(REVIEW_ITEMS, COLUMNS[TASK_REVIEW], TASK_REVIEW,
                            tmp, "r", ["SQLITE"])
        conn = sqlite3.connect(rfiles[0])
        try:
            count = conn.execute('SELECT COUNT(*) FROM "reviews"').fetchone()[0]
            assert count == 2, count
        finally:
            conn.close()

    print("EXPORT_OK")


if __name__ == "__main__":
    main()
