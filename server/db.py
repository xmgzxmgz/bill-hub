# -*- coding: utf-8 -*-
"""bill-hub 数据库层：统一订单、账单流水、匹配结果三张主表。"""
import sqlite3
import json
import os
import threading
from pathlib import Path

DB_PATH = Path(os.environ.get(
    "BILLHUB_DB",
    str(Path(__file__).resolve().parent.parent / "data" / "billhub.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_local = threading.local()


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        _local.conn = conn
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,              -- pdd / taobao / tmall / jd / meituan / douyin / other
    order_id TEXT NOT NULL,              -- 平台订单号
    sub_order_id TEXT,                   -- 子订单号（可空）
    shop TEXT,                           -- 店铺名称
    title TEXT,                          -- 商品标题（多商品用分号拼接或 JSON）
    amount REAL NOT NULL,                -- 实付金额（正数，元）
    refund_amount REAL DEFAULT 0,        -- 退款金额
    status TEXT,                         -- 订单状态原文
    pay_channel TEXT,                    -- 支付方式原文（微信支付/支付宝/多多支付…）
    pay_time TEXT,                       -- 支付时间 YYYY-MM-DD HH:MM:SS（可空）
    order_time TEXT,                     -- 下单时间
    extra TEXT,                          -- 其余原始字段 JSON
    dedup_key TEXT UNIQUE                -- 平台+订单号(+子订单号) 去重键
);

CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,                -- wechat / alipay / bank / unionpay / dcep
    account TEXT,                        -- 账户尾号或钱包名
    tx_time TEXT NOT NULL,               -- 交易时间 YYYY-MM-DD HH:MM:SS
    direction TEXT NOT NULL,             -- income / expense
    amount REAL NOT NULL,                -- 金额（正数，元）
    counterparty TEXT,                   -- 对方/商户
    goods TEXT,                          -- 商品/备注说明
    tx_id TEXT,                          -- 交易单号
    merchant_id TEXT,                    -- 商户单号
    raw TEXT,                            -- 原始行 JSON
    dedup_key TEXT UNIQUE                -- source+时间+金额+单号 去重键
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_row_id INTEGER NOT NULL,
    bill_row_id INTEGER NOT NULL,
    level TEXT NOT NULL,                 -- L1 / L2 / L3
    score REAL,                          -- 置信度 0-1
    note TEXT,
    confirmed INTEGER DEFAULT 0,         -- 人工确认
    UNIQUE(order_row_id, bill_row_id)
);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    kind TEXT NOT NULL,                  -- order / bill
    source TEXT,                         -- 平台或账单来源
    rows INTEGER,
    inserted INTEGER,
    duplicates INTEGER,
    imported_at TEXT DEFAULT (datetime('now', 'localtime'))
);
"""


def init_db():
    conn = get_conn()
    conn.executescript(SCHEMA)
    conn.commit()


def insert_rows(table: str, rows: list[dict], upsert_update: list[str] | None = None) -> tuple[int, int]:
    """按 dedup_key 去重插入；upsert_update 指定冲突时用新值回填的列（新值为空则保留旧值）。
    返回 (插入数, 重复数)。"""
    if not rows:
        return 0, 0
    conn = get_conn()
    inserted = duplicates = 0
    for r in rows:
        r = dict(r)
        if "extra" in r and not isinstance(r["extra"], str):
            r["extra"] = json.dumps(r["extra"], ensure_ascii=False)
        if "raw" in r and not isinstance(r["raw"], str):
            r["raw"] = json.dumps(r["raw"], ensure_ascii=False)
        cols = ", ".join(r.keys())
        ph = ", ".join(["?"] * len(r))
        try:
            conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({ph})", list(r.values()))
            inserted += 1
        except sqlite3.IntegrityError:
            if upsert_update:
                # 冲突时回填指定列：新值为 NULL/空串则保留旧值
                sets = ", ".join(
                    f"{c}=CASE WHEN excluded.{c} IS NULL OR excluded.{c}='' THEN {table}.{c} ELSE excluded.{c} END"
                    for c in upsert_update)
                conn.execute(
                    f"INSERT INTO {table} ({cols}) VALUES ({ph}) ON CONFLICT(dedup_key) DO UPDATE SET {sets}",
                    list(r.values()))
            duplicates += 1
    conn.commit()
    return inserted, duplicates
