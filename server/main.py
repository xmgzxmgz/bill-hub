# -*- coding: utf-8 -*-
"""bill-hub 本地对账平台服务入口。运行: uvicorn server.main:app --port 8300"""
import json
import os
from contextlib import asynccontextmanager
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

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@asynccontextmanager
async def lifespan(_app):
    init_db()
    if os.environ.get("BILLHUB_DEMO") == "1":
        _seed_demo()
    yield


app = FastAPI(title="bill-hub 多平台订单账单对账平台", lifespan=lifespan)


def _seed_demo():
    """演示模式：空库时自动导入合成演示数据并跑一次匹配。"""
    conn = get_conn()
    if conn.execute("SELECT COUNT(*) c FROM orders").fetchone()["c"]:
        return
    data_dir = Path(__file__).resolve().parent.parent / "sample_data"
    try:
        orders = import_orders("demo_orders.json", (data_dir / "demo_orders.json").read_bytes())
        insert_rows("orders", orders)
        for name in ("demo_wechat.csv", "demo_bank.csv"):
            source, rows = parse_bill(name, (data_dir / name).read_bytes())
            insert_rows("bills", rows)
        run_matching()
        print(f"[demo] 已导入 {len(orders)} 条演示订单并完成匹配")
    except Exception as e:
        print(f"[demo] 演示数据导入失败: {e}")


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
def matches_api(level: str = Query("", description="留空=全部；L1/L2/L3/refund/manual")):
    cond = "WHERE m.level = :level" if level else ""
    rows = get_conn().execute(
        f"SELECT m.id AS match_id, m.level, m.score, m.note, m.confirmed, "
        f"o.platform, o.order_id, o.title AS order_title, o.shop, o.amount AS order_amount, "
        f"o.refund_amount, o.status AS order_status, o.pay_time, "
        f"b.source, b.tx_time, b.amount AS bill_amount, b.counterparty, b.goods, b.tx_id "
        f"FROM matches m JOIN orders o ON o.id = m.order_row_id "
        f"JOIN bills b ON b.id = m.bill_row_id {cond} "
        f"ORDER BY m.level, m.score DESC",
        {"level": level}).fetchall()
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


@app.post("/api/matches/manual")
def manual_match(order_row_id: int, bill_row_id: int, note: str = "人工关联"):
    """手工把一笔账单关联到一笔订单（自动匹配失败时兜底）。"""
    conn = get_conn()
    o = conn.execute("SELECT * FROM orders WHERE id=?", (order_row_id,)).fetchone()
    b = conn.execute("SELECT * FROM bills WHERE id=?", (bill_row_id,)).fetchone()
    if not o or not b:
        return JSONResponse(status_code=404, content={"detail": "订单或账单不存在"})
    try:
        conn.execute(
            "INSERT INTO matches (order_row_id, bill_row_id, level, score, note, confirmed) "
            "VALUES (?,?,?,?,?,1)", (order_row_id, bill_row_id, "manual", 1.0, note))
        conn.commit()
    except Exception:
        return JSONResponse(status_code=409, content={"detail": "该组合已存在匹配"})
    return {"ok": True}


@app.delete("/api/matches/manual/{match_id}")
def delete_manual_match(match_id: int):
    conn = get_conn()
    conn.execute("DELETE FROM matches WHERE id=? AND level='manual'", (match_id,))
    conn.commit()
    return {"ok": True}


# ---------------- 导出 ----------------

@app.get("/api/export/{kind}")
def export_csv(kind: str):
    """导出 CSV：orders / bills / matches / unmatched_orders / unmatched_bills"""
    import csv
    import io
    from fastapi.responses import Response
    from .classify import classify_status
    from .analytics import classify_category

    conn = get_conn()
    buf = io.StringIO()
    buf.write("\ufeff")  # Excel 中文兼容
    w = csv.writer(buf)

    if kind == "orders":
        w.writerow(["平台", "订单号", "支付时间", "商品", "店铺", "品类", "实付", "退款", "状态", "状态分类"])
        for r in conn.execute("SELECT * FROM orders ORDER BY COALESCE(pay_time, order_time) DESC"):
            w.writerow([r["platform"], r["order_id"], r["pay_time"], r["title"], r["shop"],
                        classify_category(r["title"]), r["amount"], r["refund_amount"],
                        r["status"], classify_status(r["status"])])
    elif kind == "bills":
        w.writerow(["来源", "交易时间", "方向", "金额", "对方", "摘要", "交易单号"])
        for r in conn.execute("SELECT * FROM bills ORDER BY tx_time DESC"):
            w.writerow([r["source"], r["tx_time"], r["direction"], r["amount"],
                        r["counterparty"], r["goods"], r["tx_id"]])
    elif kind in ("matches", "unmatched_orders", "unmatched_bills"):
        if kind == "matches":
            w.writerow(["级别", "置信度", "平台", "订单号", "商品", "订单金额", "账单来源",
                        "账单时间", "账单金额", "商户", "说明"])
            for r in conn.execute(
                    "SELECT m.level, m.score, o.platform, o.order_id, o.title, o.amount AS oamt, "
                    "b.source, b.tx_time, b.amount AS bamt, b.counterparty, m.note "
                    "FROM matches m JOIN orders o ON o.id=m.order_row_id "
                    "JOIN bills b ON b.id=m.bill_row_id ORDER BY m.level"):
                w.writerow(list(r))
        else:
            matched = [x["id"] for x in conn.execute(
                f"SELECT DISTINCT {'order_row_id' if kind == 'unmatched_orders' else 'bill_row_id'} id FROM matches")]
            ph = ",".join("?" * len(matched)) or "0"
            if kind == "unmatched_orders":
                w.writerow(["平台", "订单号", "商品", "店铺", "实付", "退款", "时间", "状态"])
                for r in conn.execute(
                        f"SELECT * FROM orders WHERE id NOT IN ({ph}) "
                        f"ORDER BY amount DESC", matched):
                    w.writerow([r["platform"], r["order_id"], r["title"], r["shop"],
                                r["amount"], r["refund_amount"], r["pay_time"], r["status"]])
            else:
                w.writerow(["来源", "时间", "金额", "商户", "摘要", "交易单号"])
                for r in conn.execute(
                        f"SELECT * FROM bills WHERE id NOT IN ({ph}) AND direction='expense' "
                        f"ORDER BY amount DESC", matched):
                    w.writerow([r["source"], r["tx_time"], r["amount"],
                                r["counterparty"], r["goods"], r["tx_id"]])
    else:
        return JSONResponse(status_code=400, content={"detail": f"不支持的导出类型 {kind}"})

    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="billhub-{kind}.csv"'})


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
               category: str = "", month: str = "", date_from: str = "", date_to: str = "",
               limit: int = 5000):
    """status_class: done/refunded/cancelled/pending；category: 品类；month: YYYY-MM；date_from/to: YYYY-MM-DD"""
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
    if date_from:
        rows = [o for o in rows if (o.get("pay_time") or o.get("order_time") or "")[:10] >= date_from]
    if date_to:
        rows = [o for o in rows if (o.get("pay_time") or o.get("order_time") or "")[:10] <= date_to]
    if keyword:
        k = keyword.lower()
        rows = [o for o in rows if k in (o["title"] or "").lower()
                or k in (o["shop"] or "").lower() or k in (o["order_id"] or "")]
    return rows[:limit]


@app.get("/api/bills")
def bills_api(source: str = "", keyword: str = "", direction: str = "",
              date_from: str = "", date_to: str = "", limit: int = 2000):
    sql = "SELECT * FROM bills WHERE 1=1"
    args: list = []
    if source:
        sql += " AND source=?"
        args.append(source)
    if direction:
        sql += " AND direction=?"
        args.append(direction)
    if date_from:
        sql += " AND tx_time >= ?"
        args.append(date_from)
    if date_to:
        sql += " AND tx_time <= ?"
        args.append(date_to + " 23:59:59")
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
