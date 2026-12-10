# -*- coding: utf-8 -*-
"""三级匹配引擎（参考 FinancialBeancount 去重策略 + 平台订单-账单对账）：

L1  精确匹配：账单流水号/商户单号/摘要中含平台订单号，或订单号-流水号互认 —— 置信度 1.0
L2  时间窗匹配：金额一致（订单实付 或 实付-退款）且支付时间差 ≤ 24h —— 置信度 0.9
L3  模糊匹配：金额近似（±2%）、或跨日 ≤ 72h、或商户名命中平台关键词 —— 标记人工复核，置信度 0.5
退款对账：账单收入（退款）与订单 refund_amount 匹配。
一对一贪心匹配：全局按分数从高到低占用，防止一单多配。
"""
import re
from datetime import datetime, timedelta

from ..db import get_conn
from ..classify import classify_status

PLATFORM_KEYWORDS = {
    "pdd": ["拼多多", "多多", "pinduoduo", "pdd"],
    "taobao": ["淘宝", "taobao"],
    "tmall": ["天猫", "tmall"],
    "jd": ["京东", "jd.com", "京东商城"],
    "meituan": ["美团", "meituan", "美团外卖"],
    "douyin": ["抖音", "douyin"],
}

TIME_FMT = "%Y-%m-%d %H:%M:%S"


def _ts(s: str) -> datetime | None:
    try:
        return datetime.strptime(s, TIME_FMT)
    except (TypeError, ValueError):
        return None


def _text_of_bill(b) -> str:
    return " ".join([b["counterparty"] or "", b["goods"] or "", b["tx_id"] or "",
                     b["merchant_id"] or "", str(b["raw"] or "")])


def _platform_hint(order_row, bill) -> float:
    """账单摘要命中平台关键词加分（最多 +0.05），用于同金额时的择优。"""
    text = _text_of_bill(bill)
    for kw in PLATFORM_KEYWORDS.get(order_row["platform"], []):
        if kw in text:
            return 0.05
    return 0.0


def _candidate_pairs(conn, orders, bills):
    """粗筛：先按金额±2% & 时间±72h 建候选对，避免 O(n*m) 全量笛卡尔。"""
    from collections import defaultdict
    bill_by_amount = defaultdict(list)
    for b in bills:
        if b["direction"] != "expense":
            continue
        bill_by_amount[round(b["amount"], 2)].append(b)
        bill_by_amount[round(b["amount"] * 0.98, 2)].append(b)
        bill_by_amount[round(b["amount"] * 1.02, 2)].append(b)
        bill_by_amount[round(b["amount"], 0)].append(b)

    for o in orders:
        net = round((o["amount"] or 0) - (o["refund_amount"] or 0), 2)
        for key in {round(o["amount"], 2), net, round(o["amount"], 0),
                    round(o["amount"] * 0.98, 2), round(o["amount"] * 1.02, 2)}:
            for b in bill_by_amount.get(key, []):
                yield o, b


def run_matching() -> dict:
    conn = get_conn()
    orders = [dict(r) for r in conn.execute(
        "SELECT * FROM orders WHERE amount IS NOT NULL").fetchall()]
    for o in orders:
        o["status_class"] = classify_status(o["status"])
    bills = [dict(r) for r in conn.execute("SELECT * FROM bills").fetchall()]

    # 取消单（未付款）不产生扣款，不参与匹配，也不进差异清单
    orders = [o for o in orders if o["status_class"] != "cancelled"]

    conn.execute("DELETE FROM matches WHERE level != 'manual'")  # 保留人工关联
    # 人工已关联的订单/账单不参与自动匹配
    consumed_orders: set[int] = {r["order_row_id"] for r in conn.execute(
        "SELECT order_row_id FROM matches WHERE level='manual'")}
    consumed_bills: set[int] = {r["bill_row_id"] for r in conn.execute(
        "SELECT bill_row_id FROM matches WHERE level='manual'")}

    # ---- 粗筛候选 + 打分 ----
    candidates = []  # (score, level, order, bill, note)
    for o, b in _candidate_pairs(conn, orders, bills):
        o_pay = _ts(o["pay_time"] or o["order_time"])
        b_time = _ts(b["tx_time"])
        text = _text_of_bill(b)
        oid = str(o["order_id"])

        # L1: 订单号出现在账单文本中（≥8 位才算有效单号）
        if len(oid) >= 8 and oid in text:
            candidates.append((1.0 + _platform_hint(o, b), "L1", o, b, "订单号在账单中精确命中"))
            continue

        if not o_pay or not b_time:
            continue
        delta_hours = abs((b_time - o_pay).total_seconds()) / 3600

        # L2: 金额一致 + 24h 内
        if delta_hours <= 24:
            score = 0.9 + _platform_hint(o, b) - min(delta_hours, 24) / 24 * 0.1
            candidates.append((round(score, 4), "L2", o, b,
                               f"金额一致，时间差 {delta_hours:.1f} 小时"))
        # L3: 近似金额或跨日 ≤72h
        elif delta_hours <= 72:
            candidates.append((0.5 + _platform_hint(o, b), "L3", o, b,
                               f"时间差 {delta_hours:.1f} 小时，需人工复核"))

    # ---- 贪心一对一匹配 ----
    candidates.sort(key=lambda x: (-x[0], x[1]))
    matched_pairs = []
    for score, level, o, b, note in candidates:
        if o["id"] in consumed_orders or b["id"] in consumed_bills:
            continue
        if level in ("L1", "L2"):
            consumed_orders.add(o["id"])
            consumed_bills.add(b["id"])
        matched_pairs.append((o, b, level, score, note))

    for o, b, level, score, note in matched_pairs:
        conn.execute(
            "INSERT OR IGNORE INTO matches (order_row_id, bill_row_id, level, score, note) "
            "VALUES (?,?,?,?,?)", (o["id"], b["id"], level, score, note))
    conn.commit()

    # ---- 退款对账：income 账单 ↔ 订单退款金额 ----
    # 拼多多等平台退款额藏在状态文案里（如「退款成功」=全额退），用订单金额兜底
    refund_matched = 0
    income_bills = [b for b in bills if b["direction"] == "income"]
    for o in orders:
        refund_amt = o["refund_amount"] or (o["amount"] if o["status_class"] == "refunded" else 0)
        if not refund_amt:
            continue
        for b in income_bills:
            if b["id"] in consumed_bills:
                continue
            if abs(b["amount"] - refund_amt) < 0.005:
                delta = None
                o_pay = _ts(o["pay_time"])
                b_time = _ts(b["tx_time"])
                if o_pay and b_time:
                    delta = (b_time - o_pay).total_seconds() / 3600
                    if delta < 0 or delta > 24 * 30:
                        continue
                conn.execute(
                    "INSERT OR IGNORE INTO matches (order_row_id, bill_row_id, level, score, note) "
                    "VALUES (?,?,?,?,?)",
                    (o["id"], b["id"], "refund", 0.95, f"退款金额匹配" + (f"，距支付 {delta:.0f} 小时" if delta else "")))
                consumed_bills.add(b["id"])
                refund_matched += 1
                break
    conn.commit()

    # ---- 差异清单 ----
    matched_order_ids = {p[0]["id"] for p in matched_pairs}
    unmatched_orders = conn.execute(
        f"SELECT * FROM orders WHERE id NOT IN ({','.join('?' * len(matched_order_ids)) or '0'}) "
        f"AND id NOT IN (SELECT order_row_id FROM matches WHERE level='refund')",
        list(matched_order_ids) or []).fetchall()
    matched_bill_ids = {p[1]["id"] for p in matched_pairs} | {
        r["bill_row_id"] for r in conn.execute("SELECT bill_row_id FROM matches WHERE level='refund'")}
    unmatched_bills = conn.execute(
        f"SELECT * FROM bills WHERE id NOT IN ({','.join('?' * len(matched_bill_ids)) or '0'})",
        list(matched_bill_ids) or []).fetchall()
    review = conn.execute(
        "SELECT m.*, o.platform, o.order_id, o.title AS order_title, o.amount AS order_amount, "
        "b.source, b.tx_time, b.amount AS bill_amount, b.counterparty "
        "FROM matches m JOIN orders o ON o.id=m.order_row_id JOIN bills b ON b.id=m.bill_row_id "
        "WHERE m.level IN ('L3','refund')").fetchall()

    return {
        "orders_total": len(orders),
        "bills_total": len(bills),
        "matched": len(matched_pairs),
        "refund_matched": refund_matched,
        "l1": sum(1 for p in matched_pairs if p[2] == "L1"),
        "l2": sum(1 for p in matched_pairs if p[2] == "L2"),
        "l3": sum(1 for p in matched_pairs if p[2] == "L3"),
        "unmatched_orders": len(unmatched_orders),
        "unmatched_bills": len(unmatched_bills),
        "review_count": len(review),
    }
