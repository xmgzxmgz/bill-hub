# -*- coding: utf-8 -*-
"""微信支付账单 CSV 解析（兼容新版「用于个人对账」导出）。"""
from .common import parse_csv, find_header, clean_amount, clean_time, row_dict

ALIASES = {
    "time": ["交易时间"],
    "type": ["交易类型"],
    "counterparty": ["交易对方"],
    "goods": ["商品"],
    "direction": ["收/支"],
    "amount": ["金额(元)", "金额(元),含退款", "金额"],
    "pay_method": ["支付方式"],
    "status": ["当前状态", "收/支状态"],
    "tx_id": ["交易单号"],
    "merchant_id": ["商户单号"],
    "remark": ["备注"],
}


def parse(data: bytes) -> list[dict]:
    rows = parse_csv(data)
    header_idx, mapping = find_header(rows, ALIASES)
    out = []
    for row in rows[header_idx + 1:]:
        d = row_dict(row, mapping, len(row))
        t = clean_time(d.get("time"))
        amt = clean_amount(d.get("amount"))
        if not t or amt is None:
            continue
        direction_raw = (d.get("direction") or "").strip()
        if "收入" in direction_raw:
            direction = "income"
        elif "支出" in direction_raw or "/" in direction_raw:
            direction = "expense" if "收入" not in direction_raw else "income"
        else:
            direction = "expense"  # 微信账单默认为支出场景居多；不计收支归 expense
        out.append({
            "source": "wechat",
            "tx_time": t,
            "direction": direction,
            "amount": abs(amt),
            "counterparty": (d.get("counterparty") or "").strip(),
            "goods": (d.get("goods") or "").strip(),
            "tx_id": (d.get("tx_id") or "").strip(),
            "merchant_id": (d.get("merchant_id") or "").strip(),
            "raw": {"支付方式": d.get("pay_method"), "状态": d.get("status"), "备注": d.get("remark"),
                    "类型": d.get("type")},
        })
    return out
