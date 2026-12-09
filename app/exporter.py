# -*- coding: utf-8 -*-
"""导出层：CSV / Excel / JSON / SQLite。"""

import csv
import json
import os
import re
import sqlite3
from datetime import datetime

from .config import TASK_PRODUCT, TASK_REVIEW, TASK_SEARCH, TASK_TIKTOK

TASK_TABLE = {
    TASK_SEARCH: ("search_results", ["ASIN"]),
    TASK_PRODUCT: ("product_details", ["ASIN"]),
    TASK_REVIEW: ("reviews", ["ASIN", "评论ID"]),
    TASK_TIKTOK: ("tiktok_products", ["商品ID"]),
}


def safe_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return name or "amazon_data"


def _rows(items, columns):
    for item in items:
        yield [str(item.get(col, "") or "") for col in columns]


def export_csv(items, columns, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        writer.writerows(_rows(items, columns))
    return path


def export_json(items, columns, path):
    clean = [{col: (item.get(col, "") or "") for col in columns} for item in items]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, ensure_ascii=False, indent=2)
    return path


def export_excel(items, columns, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "数据"
    ws.append(columns)

    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    widths = [max(10, min(60, len(str(c)) * 2 + 4)) for c in columns]
    for item in items:
        ws.append([item.get(col, "") or "" for col in columns])
        for idx, col in enumerate(columns):
            val = str(item.get(col, "") or "")
            widths[idx] = max(widths[idx], min(70, len(val) + 4))
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=False)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    return path


def export_sqlite(items, columns, task_type, path):
    table, keys = TASK_TABLE.get(task_type, ("items", ["ASIN"]))
    conn = sqlite3.connect(path)
    try:
        cur = conn.cursor()
        col_defs = ", ".join(f'"{c}" TEXT' for c in columns)
        cur.execute(f'CREATE TABLE IF NOT EXISTS "{table}" ({col_defs})')
        # 去重索引
        if keys:
            idx_cols = ", ".join(f'"{k}"' for k in keys)
            cur.execute(
                f'CREATE UNIQUE INDEX IF NOT EXISTS "idx_{table}_key" '
                f'ON "{table}" ({idx_cols})'
            )
        placeholders = ", ".join("?" for _ in columns)
        cols_sql = ", ".join(f'"{c}"' for c in columns)
        sql = f'INSERT OR REPLACE INTO "{table}" ({cols_sql}) VALUES ({placeholders})'
        cur.executemany(sql, list(_rows(items, columns)))
        conn.commit()
    finally:
        conn.close()
    return path


def export_all(items, columns, task_type, output_dir, base_name, formats):
    """按指定格式导出，返回生成的文件路径列表。"""
    os.makedirs(output_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = safe_filename(f"{base_name}_{stamp}")
    files = []

    for fmt in formats:
        fmt = fmt.upper()
        try:
            if fmt == "CSV":
                files.append(export_csv(items, columns, os.path.join(output_dir, stem + ".csv")))
            elif fmt == "EXCEL":
                files.append(export_excel(items, columns, os.path.join(output_dir, stem + ".xlsx")))
            elif fmt == "JSON":
                files.append(export_json(items, columns, os.path.join(output_dir, stem + ".json")))
            elif fmt == "SQLITE":
                files.append(export_sqlite(items, columns, task_type,
                                           os.path.join(output_dir, stem + ".db")))
        except Exception as exc:
            raise RuntimeError(f"{fmt} 导出失败：{exc}") from exc
    return files
