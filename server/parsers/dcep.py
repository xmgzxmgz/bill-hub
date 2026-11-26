# -*- coding: utf-8 -*-
"""数字人民币 App 流水（Excel 交易明细）解析。"""
from .common import parse_table, find_header, clean_amount, clean_time, row_dict

ALIASES = {
    "time": ["交易时间", "日期"],
    "amount": ["交易金额", "金额", "金额（元）"],
    "direction": ["收支", "收/支", "交易方向", "方向"],
    "counterparty": ["交易对手", "对方", "交易对方", "钱包名称", "商户"],
    "type": ["交易类型", "业务类型", "类型"],
    "status": ["交易状态", "状态"],
    "tx_id": ["交易单号", "流水号", "交易编号"],
}


def parse(data: bytes, filename: str = "") -> list[dict]:
    rows = parse_table(data, filename)
    header_idx, mapping = find_header(rows, ALIASES)
    out = []
    for row in rows[header_idx + 1:]:
        d = row_dict(row, mapping, len(row))
        t = clean_time(d.get("time"))
        amt = clean_amount(d.get("amount"))
        if not t or amt is None:
            continue
        direction_raw = (d.get("direction") or "") + (d.get("type") or "")
        direction = "income" if "收" in (d.get("direction") or "") or "转入" in direction_raw else "expense"
        out.append({
            "source": "dcep",
            "tx_time": t,
            "direction": direction,
            "amount": abs(amt),
            "counterparty": (d.get("counterparty") or "").strip(),
            "goods": (d.get("type") or "").strip(),
            "tx_id": (d.get("tx_id") or "").strip(),
            "merchant_id": "",
            "raw": {"状态": d.get("status")},
        })
    return out
