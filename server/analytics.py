# -*- coding: utf-8 -*-
"""数据分析：月度趋势、品类自动分类、店铺 TOP、自动消费总结。"""
import re
from collections import defaultdict
from datetime import datetime

from .classify import classify_status

# 品类关键词规则（按优先级顺序命中即停；避免单字关键词，防止「抽纸24包」误判为鞋包）
CATEGORY_RULES = [
    ("生鲜食品", ["水果", "蔬菜", "生鲜", "牛排", "猪肉", "牛肉", "鸡蛋", "牛奶", "酸奶", "面包", "零食",
                 "坚果", "薯片", "饼干", "糖果", "巧克力", "咖啡", "茶叶", "饮料", "水饺", "汤圆",
                 "大米", "面粉", "食用油", "调味", "外卖", "奶茶", "卤味", "火锅", "坚果"]),
    ("餐饮外卖", ["美团", "饿了么", "外卖", "肯德基", "麦当劳", "披萨", "汉堡", "麻辣烫", "米线", "米饭"]),
    ("数码电子", ["手机", "电脑", "笔记本", "平板", "耳机", "音箱", "充电", "数据线", "键盘", "鼠标",
                 "显示器", "硬盘", "内存", "摄像头", "智能手表", "蓝牙", "路由器", "U盘", "电源",
                 "手机壳", "贴膜", "支架"]),
    ("服饰鞋包", ["男装", "女装", "T恤", "衬衫", "外套", "裤子", "牛仔裤", "连衣裙", "短裙", "内衣",
                 "袜子", "运动鞋", "拖鞋", "凉鞋", "靴子", "帽子", "围巾", "双肩包", "背包",
                 "手提包", "斜挎包", "钱包", "皮带"]),
    ("美妆个护", ["面膜", "口红", "精华", "乳液", "洗发", "沐浴", "牙膏", "牙刷", "香水", "化妆",
                 "护肤", "卫生巾", "洗衣液", "洗衣凝珠"]),
    ("家居日用", ["垃圾袋", "收纳", "挂钩", "毛巾", "床上", "被子", "枕头", "床单", "雨伞",
                 "灯具", "灯泡", "插线", "电池", "清洁", "拖把", "扫把", "香薰", "花瓶", "杯子",
                 "碗", "筷子", "抽纸", "卷纸", "纸巾", "卫生纸"]),
    ("家电", ["冰箱", "洗衣机", "空调", "电视", "电饭煲", "微波炉", "豆浆机", "破壁机", "吸尘器",
              "电风扇", "取暖", "加湿", "净化器", "热水器", "电吹风", "空气炸锅", "电动牙刷"]),
    ("母婴玩具", ["婴儿", "宝宝", "儿童", "奶瓶", "尿布", "纸尿裤", "玩具", "积木", "乐高", "童装"]),
    ("运动户外", ["运动", "健身", "瑜伽", "跑鞋", "篮球", "足球", "羽毛球", "帐篷", "户外", "钓"]),
    ("文娱办公", ["图书", "书籍", "文具", "办公", "打印", "游戏", "会员", "充值", "话费",
                 "流量", "视频会员", "音乐"]),
    ("票务出行", ["火车", "机票", "酒店", "门票", "电影", "打车", "加油", "充电桩", "停车"]),
]


def classify_category(title: str) -> str:
    t = title or ""
    for cat, kws in CATEGORY_RULES:
        for kw in kws:
            if kw in t:
                return cat
    return "其他"


def _month_of(order) -> str:
    t = order.get("pay_time") or order.get("order_time") or ""
    return t[:7] if re.match(r"^\d{4}-\d{2}", t) else ""


def analyze() -> dict:
    from .db import get_conn
    conn = get_conn()
    orders = [dict(r) for r in conn.execute("SELECT * FROM orders")]
    for o in orders:
        o["status_class"] = classify_status(o["status"])
        o["category"] = classify_category(o["title"])
        o["month"] = _month_of(o)
    done = [o for o in orders if o["status_class"] == "done"]
    refunded = [o for o in orders if o["status_class"] == "refunded"]

    # ---- 月度趋势（近 12 个月）----
    trend = defaultdict(lambda: {"spend": 0.0, "refund": 0.0, "count": 0})
    for o in done:
        if o["month"]:
            trend[o["month"]]["spend"] += o["amount"] or 0
            trend[o["month"]]["count"] += 1
    for o in refunded:
        if o["month"]:
            trend[o["month"]]["refund"] += o["amount"] or o["refund_amount"] or 0
    months = sorted(trend.keys())[-12:]
    trend_list = [{"month": m, "spend": round(trend[m]["spend"], 2),
                   "refund": round(trend[m]["refund"], 2), "count": trend[m]["count"]}
                  for m in months]

    # ---- 品类分布（有效消费口径）----
    by_cat = defaultdict(lambda: {"amount": 0.0, "count": 0})
    for o in done:
        by_cat[o["category"]]["amount"] += o["amount"] or 0
        by_cat[o["category"]]["count"] += 1
    categories = sorted(
        [{"category": k, "amount": round(v["amount"], 2), "count": v["count"]}
         for k, v in by_cat.items()], key=lambda x: -x["amount"])

    # ---- 店铺 TOP10 ----
    by_shop = defaultdict(lambda: {"amount": 0.0, "count": 0})
    for o in done:
        shop = o.get("shop") or "未知店铺"
        by_shop[shop]["amount"] += o["amount"] or 0
        by_shop[shop]["count"] += 1
    top_shops = sorted(
        [{"shop": k, "amount": round(v["amount"], 2), "count": v["count"]}
         for k, v in by_shop.items()], key=lambda x: -x["amount"])[:10]

    # ---- 单笔最大 ----
    biggest = max(done, key=lambda o: o["amount"] or 0, default=None)

    # ---- 自动总结 ----
    total_spend = sum(o["amount"] or 0 for o in done)
    total_refund = sum(o["amount"] or o["refund_amount"] or 0 for o in refunded)
    lines = []
    if done:
        lines.append(f"共 {len(done)} 笔成交订单，有效消费 ¥{total_spend:,.2f}"
                     f"（另有 {len(refunded)} 笔退款 ¥{total_refund:,.2f}）。")
        if categories:
            c0 = categories[0]
            pct = c0["amount"] / total_spend * 100 if total_spend else 0
            lines.append(f"花钱最多的品类是「{c0['category']}」，¥{c0['amount']:,.2f}"
                         f"（占 {pct:.0f}%）。")
        if top_shops:
            s0 = top_shops[0]
            lines.append(f"最常光顾的店铺是「{s0['shop']}」，共 {s0['count']} 单 ¥{s0['amount']:,.2f}。")
        if len(trend_list) >= 2:
            cur, prev = trend_list[-1], trend_list[-2]
            if prev["spend"] > 0:
                diff = (cur["spend"] - prev["spend"]) / prev["spend"] * 100
                direction = "上升" if diff >= 0 else "下降"
                lines.append(f"{cur['month']} 消费 ¥{cur['spend']:,.2f}，较 {prev['month']} {direction} {abs(diff):.0f}%。")
        if biggest:
            lines.append(f"最大单笔：¥{biggest['amount']:,.2f}「{(biggest['title'] or '')[:30]}」。")
    else:
        lines.append("暂无成交订单数据，请先在「采集中心」或「导入数据」页添加订单。")

    return {
        "trend": trend_list,
        "categories": categories,
        "top_shops": top_shops,
        "summary": " ".join(lines),
        "biggest": {"title": biggest["title"], "amount": biggest["amount"],
                    "shop": biggest["shop"], "pay_time": biggest["pay_time"]} if biggest else None,
    }
