# -*- coding: utf-8 -*-
"""订单导入适配器：统一 schema + 各平台导出格式的容错列名映射。

统一订单字段（JSON/CSV 通用 schema，采集脚本按此输出）：
  platform, order_id, sub_order_id, shop, title, amount, refund_amount,
  status, pay_channel, pay_time, order_time
"""
import json
from .common import parse_table, clean_amount, clean_time

PLATFORM_KEYWORDS = [
    ("pdd", ["拼多多", "pdd", "pinduoduo", "多多买菜"]),
    ("taobao", ["淘宝", "taobao"]),
    ("tmall", ["天猫", "tmall"]),
    ("jd", ["京东", "jd", "jingdong"]),
    ("meituan", ["美团", "meituan"]),
    ("douyin", ["抖音", "douyin", "dou"]),
]

ALIASES = {
    "order_id": ["订单号", "订单编号", "订单id", "order_id", "orderid", "父订单号", "订单单号"],
    "sub_order_id": ["子订单号", "子订单编号", "sku_id"],
    "shop": ["店铺名称", "店铺", "商家", "卖家", "mall_name", "shop"],
    "title": ["商品名称", "商品", "宝贝", "标题", "商品信息", "goods", "title"],
    "amount": ["实付金额", "实付款", "实付", "支付金额", "付款金额", "订单金额", "amount", "实际支付"],
    "refund_amount": ["退款金额", "退款", "refund"],
    "status": ["订单状态", "状态", "status"],
    "pay_channel": ["支付方式", "付款方式", "pay_channel", "支付渠道"],
    "pay_time": ["支付时间", "付款时间", "付款日期", "pay_time"],
    "order_time": ["下单时间", "订单时间", "创建时间", "成交时间", "下单日期", "order_time"],
}


def detect_platform(filename: str, sample: dict) -> str:
    text = filename.lower()
    for p, kws in PLATFORM_KEYWORDS:
        if any(kw in text for kw in kws):
            return p
    # 依据内容线索（如订单号格式）兜底
    oid = str(sample.get("order_id") or "")
    if oid.isdigit() and len(oid) >= 18:
        return "pdd"  # 拼多多订单号为长纯数字
    return "other"


def _row_to_order(platform, d) -> dict | None:
    oid = str(d.get("order_id") or "").strip()
    amount = clean_amount(d.get("amount"))
    if not oid or amount is None:
        return None
    pay_time = clean_time(d.get("pay_time"))
    order_time = clean_time(d.get("order_time"))
    title = str(d.get("title") or "").strip()
    return {
        "platform": platform,
        "order_id": oid,
        "sub_order_id": str(d.get("sub_order_id") or "").strip() or None,
        "shop": str(d.get("shop") or "").strip(),
        "title": title[:300],
        "amount": abs(amount),
        "refund_amount": clean_amount(d.get("refund_amount")) or 0,
        "status": str(d.get("status") or "").strip(),
        "pay_channel": str(d.get("pay_channel") or "").strip(),
        "pay_time": pay_time or order_time,
        "order_time": order_time or pay_time,
        "extra": {k: v for k, v in d.items() if k not in ALIASES and v},
        "dedup_key": f"{platform}:{oid}:{d.get('sub_order_id') or ''}",
    }


def import_from_json(data: bytes, filename: str) -> list[dict]:
    """采集脚本输出的统一 JSON（列表或 {"orders": [...]}）。"""
    payload = json.loads(data.decode("utf-8-sig"))
    items = payload.get("orders", payload) if isinstance(payload, dict) else payload
    out = []
    for it in items:
        platform = it.get("platform") or detect_platform(filename, it)
        o = _row_to_order(platform, it)
        if o:
            out.append(o)
    return out


def import_from_table(data: bytes, filename: str) -> list[dict]:
    """CSV/XLSX 导出表格：容错表头 + 平台自动识别。"""
    rows = parse_table(data, filename)
    header_idx = 0
    mapping = {}
    for i, row in enumerate(rows[:30]):
        cells = [c.strip().lower().replace(" ", "") for c in row]
        for canon, names in ALIASES.items():
            for name in names:
                nl = name.lower().replace(" ", "")
                for j, cell in enumerate(cells):
                    if cell and (cell == nl or nl in cell):
                        mapping[canon] = j
                        break
                if canon in mapping:
                    break
        if "order_id" in mapping and "amount" in mapping:
            header_idx = i
            break
    if "order_id" not in mapping or "amount" not in mapping:
        raise ValueError(f"文件 {filename} 无法识别订单表头（至少需要 订单号+金额 列）")
    out = []
    platform = None
    for row in rows[header_idx + 1:]:
        d = {k: (row[idx] if idx < len(row) else "") for k, idx in mapping.items()}
        if platform is None:
            platform = detect_platform(filename, d)
        o = _row_to_order(platform, d)
        if o:
            out.append(o)
    return out


def import_orders(filename: str, data: bytes) -> list[dict]:
    if filename.lower().endswith(".json") or data[:1] in (b"{", b"["):
        return import_from_json(data, filename)
    return import_from_table(data, filename)
