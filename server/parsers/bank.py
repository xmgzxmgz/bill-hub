# -*- coding: utf-8 -*-
"""银行卡流水通用解析：兼容单列收支（收/支标记列）与双列（收入列+支出列）两类格式。"""
from .common import parse_table, find_header, clean_amount, clean_time, row_dict

ALIASES = {
    "time": ["交易时间", "记账时间", "交易日期", "入账时间", "记账日期"],
    "income": ["收入金额", "贷方", "收入"],
    "expense": ["支出金额", "借方", "支出", "付款金额"],
    "direction": ["收支", "收/支", "借贷标志", "交易类型", "方向"],
    "amount": ["交易金额", "金额", "发生额"],
    "counterparty": ["对方户名", "交易对方", "对方账户", "摘要", "交易摘要", "用途", "商户名称", "附言"],
    "balance": ["余额", "账户余额"],
}


def parse(data: bytes, filename: str = "", account: str = "") -> list[dict]:
    rows = parse_table(data, filename)
    header_idx, mapping = find_header(rows, ALIASES)
    out = []
    for row in rows[header_idx + 1:]:
        d = row_dict(row, mapping, len(row))
        t = clean_time(d.get("time"))
        if not t:
            continue
        income = clean_amount(d.get("income")) if "income" in mapping else None
        expense = clean_amount(d.get("expense")) if "expense" in mapping else None
        if income is None and expense is None:
            amt = clean_amount(d.get("amount"))
            direction_raw = (d.get("direction") or "") + (d.get("counterparty") or "")
            if amt is None:
                continue
            if "贷" in direction_raw or "收入" in (d.get("direction") or "") or "收" == (d.get("direction") or "").strip()[:1]:
                direction, amount = "income", amt
            else:
                direction, amount = "expense", amt
        elif income:
            direction, amount = "income", income
        else:
            direction, amount = "expense", expense
        out.append({
            "source": "bank",
            "account": account,
            "tx_time": t,
            "direction": direction,
            "amount": abs(amount),
            "counterparty": (d.get("counterparty") or "").strip(),
            "goods": "",
            "tx_id": "",
            "merchant_id": "",
            "raw": {"余额": d.get("balance")},
        })
    return out
