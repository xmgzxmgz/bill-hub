# -*- coding: utf-8 -*-
"""解析器公共工具：编码探测、CSV 表头定位、别名映射、金额/时间清洗。"""
import csv
import io
import re
from datetime import datetime

ENCODINGS = ["utf-8-sig", "utf-8", "gbk", "gb18030", "big5"]


def read_text(data: bytes) -> str:
    for enc in ENCODINGS:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def parse_csv(data: bytes) -> list[list[str]]:
    text = read_text(data)
    # 微信/支付宝常见逗号或制表符分隔
    for dialect_delim in [",", "\t"]:
        try:
            rows = list(csv.reader(io.StringIO(text), delimiter=dialect_delim))
            if rows and max(len(r) for r in rows) >= 4:
                return rows
        except Exception:
            continue
    return list(csv.reader(io.StringIO(text)))


def find_header(rows: list[list[str]], aliases: dict[str, list[str]]) -> tuple[int, dict[str, int]]:
    """定位表头行，返回 (行号, {标准字段名: 列索引})。"""
    for i, row in enumerate(rows[:60]):
        cells = [c.strip().replace(" ", "") for c in row]
        mapping = {}
        for canon, names in aliases.items():
            for name in names:
                for j, cell in enumerate(cells):
                    if cell and (cell == name or name in cell):
                        mapping[canon] = j
                        break
                if canon in mapping:
                    break
        # 至少命中 时间+金额 两个关键列才算表头
        if "time" in mapping and ("amount" in mapping or "income" in mapping or "expense" in mapping):
            return i, mapping
    raise ValueError("未能识别表头：请确认文件为微信/支付宝/云闪付等官方导出格式")


_AMOUNT_RE = re.compile(r"[¥￥$,\s]")


def clean_amount(s) -> float | None:
    if s is None:
        return None
    s = _AMOUNT_RE.sub("", str(s)).replace("（", "").replace("）", "")
    m = re.search(r"-?\d+(\.\d+)?", s)
    return float(m.group()) if m else None


_TIME_FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S",
                 "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y年%m月%d日 %H:%M:%S", "%Y年%m月%d日"]


def clean_time(s) -> str | None:
    if not s:
        return None
    s = str(s).strip().replace("\\", "")
    m = re.match(r"^(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?\s*(\d{1,2})?:?(\d{2})?:?(\d{2})?", s)
    if m:
        y, mo, d, h, mi, se = m.groups()
        try:
            return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(se or 0)) \
                .strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def norm_direction(raw: str, income_hint: str = "收", expense_hint: str = "支") -> str | None:
    if not raw:
        return None
    raw = str(raw).strip()
    if expense_hint in raw or raw in ("支出", "支出（金额）", "不计收支") and "支" == expense_hint:
        if "收入" not in raw:
            return "expense"
    if income_hint in raw or "收入" in raw:
        return "income"
    if "/" in raw:
        # 收/支 形式的独立列，由调用方另行判断
        return None
    return None


def row_dict(row: list[str], mapping: dict[str, int], n: int) -> dict:
    return {k: (row[idx] if idx < n else "") for k, idx in mapping.items()}


def read_xlsx(data: bytes) -> list[list[str]]:
    """读取 xlsx 第一个工作表，全部单元格转字符串。"""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows = []
    for row in ws.iter_rows(values_only=True):
        rows.append(["" if v is None else str(v) for v in row])
    wb.close()
    return rows


def parse_table(data: bytes, filename: str = "") -> list[list[str]]:
    """按扩展名/内容自动选择 CSV 或 XLSX 解析。"""
    name = filename.lower()
    if name.endswith((".xlsx", ".xls")) or data[:2] == b"PK":
        return read_xlsx(data)
    return parse_csv(data)
