# -*- coding: utf-8 -*-
"""生成多平台演示数据（合成，无真实个人信息），用于文档截图与功能演示。"""
import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent
random.seed(7)

PLATFORMS = ["pdd", "taobao", "tmall", "jd", "meituan", "douyin"]
GOODS = {
    "pdd": [("抽纸24包", "洁云旗舰店", 39.9), ("洗衣液3kg", "好物优选", 49.9), ("蓝牙耳机", "声谷数码", 89.0),
            ("袜子10双", "棉织坊", 19.9), ("数据线", "极客配件", 15.9)],
    "taobao": [("纯棉T恤", "简衣舍", 79.0), ("收纳箱", "整理家", 45.0), ("咖啡豆500g", "豆匠", 68.0),
               ("面膜10片", "素颜研究所", 59.9)],
    "tmall": [("电动牙刷", "皓齿电器", 199.0), ("空气炸锅", "食光家电", 329.0)],
    "jd": [("机械键盘", "京造数码", 349.0), ("书籍《对账实务》", "博文图书", 58.0),
           ("牛奶整箱", "蒙牛自营", 69.9)],
    "meituan": [("牛肉面套餐", "老张面馆", 32.0), ("电影票", "万达影城", 45.0), ("水果拼盘", "鲜果时光", 28.8)],
    "douyin": [("国货面霜", "本草实验室", 128.0), ("跳绳", "运动装备店", 39.0)],
}
STATUS = ["交易成功", "已完成", "已评价", "退款成功", "交易已取消"]

orders = []
base = datetime(2026, 6, 1)
for m in range(6):
    month_start = base + timedelta(days=30 * m)
    for _ in range(random.randint(35, 60)):
        plat = random.choice(PLATFORMS)
        title, shop, price = random.choice(GOODS[plat])
        t = month_start + timedelta(days=random.randint(0, 28), hours=random.randint(8, 22))
        status = random.choices(STATUS, weights=[55, 25, 10, 6, 4])[0]
        orders.append({
            "platform": plat, "order_id": f"{random.randint(10**15, 10**16-1)}",
            "shop": shop, "title": title, "amount": round(price * random.uniform(.85, 1.1), 2),
            "refund_amount": 0, "status": status,
            "pay_channel": random.choice(["微信支付", "支付宝", "银行卡"]),
            "pay_time": t.strftime("%Y-%m-%d %H:%M:%S"),
            "order_time": t.strftime("%Y-%m-%d %H:%M:%S"),
        })

(OUT / "demo_orders.json").write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")

# 微信账单：把成交订单映射成微信扣款（部分走支付宝）
wx = []
for o in orders:
    if o["status"] in ("交易已取消",):
        continue
    amt = o["amount"] if o["status"] != "退款成功" else o["amount"]
    wx.append([o["pay_time"], "商户消费", f"{o['shop']}（{o['platform']}）", o["title"],
               "支出", f"¥{amt:.2f}", "零钱", "支付成功",
               f"4200{random.randint(10**14, 10**15-1)}", o["order_id"], "/"])
    if o["status"] == "退款成功":
        rt = datetime.strptime(o["pay_time"], "%Y-%m-%d %H:%M:%S") + timedelta(days=2)
        wx.append([rt.strftime("%Y-%m-%d %H:%M:%S"), "退款", f"{o['shop']}（{o['platform']}）",
                   f"退款-{o['title']}", "收入", f"¥{amt:.2f}", "零钱", "退款到账",
                   f"4200{random.randint(10**14, 10**15-1)}", "/", "/"])

with open(OUT / "demo_wechat.csv", "w", newline="", encoding="utf-8-sig") as f:
    f.write("\n".join(["微信支付账单明细", "", "", "",
                       "----------------------微信支付账单明细列表--------------------",
                       "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注"]) + "\n")
    w = csv.writer(f)
    w.writerows(wx)

# 银行卡流水
bank = [["交易时间", "摘要", "支出金额", "收入金额", "余额"]]
bal = 50000.0
for i in range(8):
    t = base + timedelta(days=i * 20)
    amt = round(random.uniform(500, 3000), 2)
    bal -= amt
    bank.append([t.strftime("%Y-%m-%d %H:%M:%S"), "财付通-零钱充值", f"{amt:.2f}", "", f"{bal:.2f}"])
with open(OUT / "demo_bank.csv", "w", newline="", encoding="utf-8-sig") as f:
    csv.writer(f).writerows(bank)

print(f"orders={len(orders)} wechat={len(wx)} bank={len(bank)-1}")
