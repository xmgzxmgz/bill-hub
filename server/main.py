# -*- coding: utf-8 -*-
"""bill-hub 本地对账平台服务入口。运行: uvicorn server.main:app --port 8300"""
import json
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .db import init_db, get_conn, insert_rows
from .parsers import parse_bill
from .parsers.orders import import_orders
from .match.engine import run_matching
from .classify import classify_status

app = FastAPI(title="bill-hub 多平台订单账单对账平台")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@app.on_event("startup")
def _startup():
    init_db()


# ---------------- 导入 ----------------

@app.post("/api/import/orders")
async def import_orders_api(files: List[UploadFile] = File(...)):
    results = []
    for f in files:
        data = await f.read()
        try:
            rows = import_orders(f.filename, data)
            inserted, duplicates = insert_rows("orders", rows)
            platform = rows[0]["platform"] if rows else "other"
            _log_import(f.filename, "order", platform, len(rows), inserted, duplicates)
            results.append({"filename": f.filename, "platform": platform,
                            "rows": len(rows), "inserted": inserted, "duplicates": duplicates})
        except Exception as e:
            results.append({"filename": f.filename, "error": str(e)})
    return {"results": results}


@app.post("/api/import/bills")
async def import_bills_api(files: List[UploadFile] = File(...), account: str = Form("")):
    results = []
    for f in files:
        data = await f.read()
        try:
            if f.filename.lower().endswith(".pdf"):
                from .parsers import parse_bank_pdf
                source, rows = "bank", parse_bank_pdf(data)
            else:
                source, rows = parse_bill(f.filename, data, account)
            inserted, duplicates = insert_rows("bills", rows)
            _log_import(f.filename, "bill", source, len(rows), inserted, duplicates)
            results.append({"filename": f.filename, "source": source,
                            "rows": len(rows), "inserted": inserted, "duplicates": duplicates})
        except Exception as e:
            results.append({"filename": f.filename, "error": str(e)})
    return {"results": results}


def _log_import(filename, kind, source, rows, inserted, duplicates):
    get_conn().execute(
        "INSERT INTO imports (filename, kind, source, rows, inserted, duplicates) VALUES (?,?,?,?,?,?)",
        (filename, kind, source, rows, inserted, duplicates))
    get_conn().commit()


# ---------------- 匹配 ----------------

@app.post("/api/match/run")
def run_match_api():
    return run_matching()


@app.get("/api/matches")
def matches_api(level: str = Query("", description="留空=全部；L1/L2/L3/refund")):
    cond = "WHERE m.level = :level" if level else ""
    rows = get_conn().execute(
        f"SELECT m.id AS match_id, m.level, m.score, m.note, m.confirmed, "
        f"o.platform, o.order_id, o.title AS order_title, o.shop, o.amount AS order_amount, "
        f"o.refund_amount, o.status AS order_status, o.pay_time, "
        f"b.source, b.tx_time, b.amount AS bill_amount, b.counterparty, b.goods, b.tx_id "
        f"FROM matches m JOIN orders o ON o.id = m.order_row_id "
        f"JOIN bills b ON b.id = m.bill_row_id {cond} "
        f"ORDER BY m.level, m.score DESC").fetchall()
    return [dict(r) for r in rows]


@app.post("/api/matches/{match_id}/confirm")
def confirm_match(match_id: int):
    get_conn().execute("UPDATE matches SET confirmed=1 WHERE id=?", (match_id,))
    get_conn().commit()
    return {"ok": True}


@app.post("/api/matches/{match_id}/reject")
def reject_match(match_id: int):
    get_conn().execute("DELETE FROM matches WHERE id=?", (match_id,))
    get_conn().commit()
    return {"ok": True}


# ---------------- 内置采集 ----------------

@app.post("/api/collect/{platform}/start")
def collect_start(platform: str):
    if platform not in ("pdd", "taobao", "jd", "meituan", "douyin"):
        return JSONResponse(status_code=400, content={"detail": f"暂不支持平台 {platform}"})
    from .collector import MANAGER
    return MANAGER.start(platform, headless=None)  # None=自动：有登录态全程静默，首次登录二维码内嵌


@app.post("/api/collect/{platform}/stop")
def collect_stop(platform: str):
    from .collector import MANAGER
    return MANAGER.stop(platform)


@app.get("/api/collect/status")
def collect_status_all():
    from .collector import MANAGER
    return MANAGER.status()


@app.get("/api/collect/{platform}/status")
def collect_status(platform: str):
    from .collector import MANAGER
    return MANAGER.status(platform)


# ---------------- 查询 ----------------

@app.get("/api/analytics")
def analytics_api():
    from . import analytics
    return analytics.analyze()


@app.get("/api/summary")
def summary_api():
    conn = get_conn()
    orders = [dict(r) for r in conn.execute("SELECT * FROM orders")]
    for o in orders:
        o["status_class"] = classify_status(o["status"])
    done = [o for o in orders if o["status_class"] == "done"]
    refunded = [o for o in orders if o["status_class"] == "refunded"]
    cancelled = [o for o in orders if o["status_class"] == "cancelled"]
    pending = [o for o in orders if o["status_class"] == "pending"]
    bills_total = conn.execute("SELECT COUNT(*) c FROM bills").fetchone()["c"]
    by_platform = []
    for p in {o["platform"] for o in orders}:
        p_done = [o for o in done if o["platform"] == p]
        p_ref = [o for o in refunded if o["platform"] == p]
        by_platform.append({
            "platform": p,
            "cnt": len(p_done),
            "total": round(sum(o["amount"] or 0 for o in p_done), 2),          # 有效消费
            "gross": round(sum(o["amount"] or 0 for o in orders
                               if o["platform"] == p), 2),                      # 名义总金额
            "refund": round(sum(o["amount"] or o["refund_amount"] or 0 for o in p_ref), 2),
        })
    by_platform.sort(key=lambda x: -x["total"])
    by_source = [dict(r) for r in conn.execute(
        "SELECT source, COUNT(*) cnt, "
        "ROUND(SUM(CASE WHEN direction='expense' THEN amount ELSE 0 END),2) expense, "
        "ROUND(SUM(CASE WHEN direction='income' THEN amount ELSE 0 END),2) income "
        "FROM bills GROUP BY source")]
    match_stats = conn.execute(
        "SELECT level, COUNT(*) cnt FROM matches GROUP BY level").fetchall()
    expense_total = conn.execute(
        "SELECT ROUND(SUM(amount),2) v FROM bills WHERE direction='expense'").fetchone()["v"]
    return {
        "orders_total": len(orders), "bills_total": bills_total,
        "done_count": len(done),
        "order_total_amount": round(sum(o["amount"] or 0 for o in done), 2),   # 有效消费
        "gross_amount": round(sum(o["amount"] or 0 for o in orders), 2),
        "refunded_count": len(refunded),
        "refunded_amount": round(sum(o["amount"] or o["refund_amount"] or 0 for o in refunded), 2),
        "cancelled_count": len(cancelled),
        "pending_count": len(pending),
        "bill_expense_total": expense_total,
        "by_platform": by_platform, "by_source": by_source,
        "match_stats": {r["level"]: r["cnt"] for r in match_stats},
    }


@app.get("/api/orders")
def orders_api(platform: str = "", keyword: str = "", status_class: str = "",
               category: str = "", month: str = "", limit: int = 5000):
    """status_class: done/refunded/cancelled/pending；category: 品类；month: YYYY-MM"""
    from .analytics import classify_category
    rows = [dict(r) for r in get_conn().execute(
        "SELECT * FROM orders ORDER BY COALESCE(pay_time, order_time) DESC LIMIT 50000")]
    for o in rows:
        o["status_class"] = classify_status(o["status"])
        o["category"] = classify_category(o["title"])
        o["net_amount"] = round((o["amount"] or 0) - (o["refund_amount"] or 0), 2)
    if platform:
        rows = [o for o in rows if o["platform"] == platform]
    if status_class:
        rows = [o for o in rows if o["status_class"] == status_class]
    if category:
        rows = [o for o in rows if o["category"] == category]
    if month:
        rows = [o for o in rows if (o.get("pay_time") or o.get("order_time") or "").startswith(month)]
    if keyword:
        k = keyword.lower()
        rows = [o for o in rows if k in (o["title"] or "").lower()
                or k in (o["shop"] or "").lower() or k in (o["order_id"] or "")]
    return rows[:limit]


@app.get("/api/bills")
def bills_api(source: str = "", keyword: str = "", direction: str = "", limit: int = 500):
    sql = "SELECT * FROM bills WHERE 1=1"
    args: list = []
    if source:
        sql += " AND source=?"
        args.append(source)
    if direction:
        sql += " AND direction=?"
        args.append(direction)
    if keyword:
        sql += " AND (counterparty LIKE ? OR goods LIKE ? OR tx_id LIKE ?)"
        args += [f"%{keyword}%"] * 3
    sql += " ORDER BY tx_time DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in get_conn().execute(sql, args).fetchall()]


@app.get("/api/imports")
def imports_api():
    return [dict(r) for r in get_conn().execute(
        "SELECT * FROM imports ORDER BY id DESC LIMIT 100").fetchall()]


@app.get("/api/discrepancies")
def discrepancies_api():
    """差异清单：未匹配订单 / 未匹配账单（支出侧）"""
    conn = get_conn()
    matched_order_ids = [r["id"] for r in conn.execute(
        "SELECT DISTINCT order_row_id id FROM matches")]
    ph_o = ",".join("?" * len(matched_order_ids)) or "0"
    unmatched_orders = [dict(r) for r in conn.execute(
        f"SELECT * FROM orders WHERE id NOT IN ({ph_o}) ORDER BY amount DESC", matched_order_ids)]
    matched_bill_ids = [r["id"] for r in conn.execute(
        "SELECT DISTINCT bill_row_id id FROM matches")]
    ph_b = ",".join("?" * len(matched_bill_ids)) or "0"
    unmatched_bills = [dict(r) for r in conn.execute(
        f"SELECT * FROM bills WHERE id NOT IN ({ph_b}) AND direction='expense' ORDER BY amount DESC",
        matched_bill_ids)]
    return {"unmatched_orders": unmatched_orders, "unmatched_bills": unmatched_bills}


@app.exception_handler(ValueError)
async def value_error_handler(request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# 静态页面兜底路由放最后
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
