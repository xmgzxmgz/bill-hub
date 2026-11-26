# -*- coding: utf-8 -*-
"""支付宝账单 CSV 解析（兼容新版「交易流水证明」与旧版明细导出）。"""
from .common import parse_csv, find_header, clean_amount, clean_time, row_dict

ALIASES = {
    "time": ["交易时间", "付款时间", "交易创建时间"],
    "tx_id": ["交易号", "交易流水号"],
    "merchant_id": ["商家订单号", "订单号"],
    "counterparty": ["交易对方", "对方账户"],
    "goods": ["商品名称", "商品说明"],
    "amount": ["金额（元）", "金额(元)", "金额"],
    "direction": ["收/支", "资金流向"],
    "status": ["交易状态", "当前状态"],
    "refund": ["成功退款（元）", "成功退款(元)"],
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
        elif "不计收支" in direction_raw:
            direction = "expense"
        else:
            direction = "expense"
        out.append({
            "source": "alipay",
            "tx_time": t,
            "direction": direction,
            "amount": abs(amt),
            "counterparty": (d.get("counterparty") or "").strip(),
            "goods": (d.get("goods") or "").strip(),
            "tx_id": (d.get("tx_id") or "").strip(),
            "merchant_id": (d.get("merchant_id") or "").strip(),
            "raw": {"状态": d.get("status"), "退款": d.get("refund")},
        })
    return out
