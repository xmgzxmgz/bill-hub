# -*- coding: utf-8 -*-
"""冒烟测试：解析器 + 订单导入 + 匹配引擎（使用 sample_data 合成数据，临时 DB）。"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["BILLHUB_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")

from server.db import init_db, insert_rows, get_conn  # noqa: E402
from server.parsers import parse_bill  # noqa: E402
from server.parsers.orders import import_orders  # noqa: E402
from server.match.engine import run_matching  # noqa: E402
from server.classify import classify_status  # noqa: E402
from server.analytics import classify_category  # noqa: E402

SAMPLE = ROOT / "sample_data"


def test_wechat_bill_parse():
    source, rows = parse_bill("wechat_bill_sample.csv", (SAMPLE / "wechat_bill_sample.csv").read_bytes())
    assert source == "wechat"
    assert len(rows) > 0
    r = rows[0]
    assert r["amount"] > 0 and r["tx_time"] and r["direction"] in ("expense", "income")


def test_bank_bill_parse():
    source, rows = parse_bill("bank_bill_sample.csv", (SAMPLE / "bank_bill_sample.csv").read_bytes())
    assert source == "bank"
    assert len(rows) > 0
    assert all(r["direction"] in ("expense", "income") for r in rows)


def test_orders_import_and_match():
    init_db()
    orders = import_orders("pdd_orders_sample.csv", (SAMPLE / "pdd_orders_sample.csv").read_bytes())
    assert len(orders) == 12
    assert orders[0]["platform"] == "pdd"
    insert_rows("orders", orders)

    _, bills = parse_bill("wechat_bill_sample.csv", (SAMPLE / "wechat_bill_sample.csv").read_bytes())
    insert_rows("bills", bills)

    r = run_matching()
    assert r["orders_total"] > 0
    assert r["matched"] > 0          # 商户单号=订单号，应命中 L1
    assert r["l1"] >= 5


def test_dedup_upsert():
    init_db()
    row = {"platform": "pdd", "order_id": "TEST-DEDUP-1", "shop": "s", "title": "t",
           "amount": 10.0, "refund_amount": 0, "status": "已完成", "pay_channel": "",
           "pay_time": "", "order_time": "", "extra": {}, "dedup_key": "pdd:TEST-DEDUP-1:"}
    ins, _ = insert_rows("orders", [row])
    assert ins == 1
    ins2, dup2 = insert_rows("orders", [{**row, "pay_time": "2026-01-01 10:00:00"}],
                             upsert_update=["pay_time"])
    assert ins2 == 0 and dup2 == 1
    got = get_conn().execute("SELECT pay_time FROM orders WHERE order_id='TEST-DEDUP-1'").fetchone()
    assert got["pay_time"] == "2026-01-01 10:00:00"   # 空字段被回填


def test_classify():
    assert classify_status("交易成功") == "done"
    assert classify_status("退款成功") == "refunded"
    assert classify_status("交易已取消") == "cancelled"
    assert classify_status("待发货") == "pending"
    # 单字关键词误伤回归：「抽纸24包」不能被判成鞋包；「面膜」不能判成生鲜
    assert classify_category("抽纸24包") == "家居日用"
    assert classify_category("面膜10片") == "美妆个护"
    assert classify_category("蓝牙耳机") == "数码电子"
    assert classify_category("纯棉T恤") == "服饰鞋包"
