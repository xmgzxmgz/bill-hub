# -*- coding: utf-8 -*-
"""生成示例数据：模拟各平台订单导出 + 各账单渠道导出，用于端到端验证。"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent
random.seed(42)

BASE = datetime(2026, 9, 1, 10, 0, 0)

# ---------- 拼多多订单（模拟 fansiphone/buyer 导出 CSV 列名） ----------
pdd_titles = ["抽纸24包", "洗衣液3kg", "数据线", "蓝牙耳机", "袜子10双", "垃圾袋"]
pdd = []
for i in range(12):
    t = BASE + timedelta(days=i * 2, hours=random.randint(0, 20))
    amount = round(random.uniform(9.9, 88), 2)
    refund = round(amount, 2) if i == 3 else 0  # 第4单全额退款
    pdd.append({
        "订单编号": f"2026{random.randint(10**14, 10**15-1)}",
        "商品名称": pdd_titles[i % len(pdd_titles)],
        "店铺名称": f"好物优选{i % 4}",
        "实付金额": amount if i != 3 else 0,
        "退款金额": refund,
        "订单状态": "已全额退款" if i == 3 else "已完成",
        "支付方式": random.choice(["微信支付", "多多支付", "支付宝"]),
        "支付时间": (t + timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S"),
        "下单时间": t.strftime("%Y-%m-%d %H:%M:%S"),
    })
with open(OUT / "pdd_orders_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=pdd[0].keys())
    w.writeheader()
    w.writerows(pdd)

# ---------- 京东订单（模拟 JDOrderExport CSV） ----------
jd = []
for i in range(6):
    t = BASE + timedelta(days=i * 5, hours=random.randint(0, 20))
    jd.append({
        "订单编号": f"3{random.randint(10**9, 10**10-1)}",
        "商品名称": ["抽纸巾", "洗手液", "小零食", "洗衣凝珠"][i % 4],
        "店铺": "京东自营",
        "实付金额": round(random.uniform(19, 199), 2),
        "订单状态": "已完成",
        "付款时间": (t + timedelta(minutes=3)).strftime("%Y-%m-%d %H:%M:%S"),
    })
with open(OUT / "jd_orders_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=jd[0].keys())
    w.writeheader()
    w.writerows(jd)

# ---------- 微信账单（模拟官方「用于个人对账」CSV：前 16 行说明头） ----------
wx_header = [
    "微信支付账单明细", "", "", "", "", "", "", "", "", "",
    "账单周期:2026-09-01 00:00:00 ~ 2026-11-25 23:59:59", "", "", "", "", "",
    "----------------------微信支付账单明细列表--------------------",
    "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注",
]
wx_rows = []
# 订单对应的微信扣款（拼多多×8、京东×6、美团×5、普通消费×4）
for i in range(8):
    t = BASE + timedelta(days=i * 2, hours=random.randint(0, 20), minutes=3)
    amt = pdd[i]["实付金额"] if pdd[i]["实付金额"] > 0 else None
    if amt:
        wx_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "商户消费", f"拼多多平台商户{i}",
                        pdd[i]["商品名称"], "支出", f"¥{amt:.2f}", "零钱", "支付成功",
                        f"4200{random.randint(10**14, 10**15-1)}", pdd[i]["订单编号"], "/"])
for i in range(6):
    t = BASE + timedelta(days=i * 5, hours=random.randint(0, 20), minutes=4)
    wx_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "商户消费", "京东平台商户",
                    jd[i]["商品名称"], "支出", f"¥{jd[i]['实付金额']:.2f}", "零钱", "支付成功",
                    f"4200{random.randint(10**14, 10**15-1)}", jd[i]["订单编号"], "/"])
# 一笔退款（对应 pdd 第4单的退款） + 两笔收入 + 三笔与订单无关的支出
t_refund = BASE + timedelta(days=8, hours=5)
wx_rows.append([t_refund.strftime("%Y-%m-%d %H:%M:%S"), "退款", "拼多多平台商户3", "退款-数据线", "收入",
                f"¥{pdd[3]['退款金额']:.2f}", "零钱", "退款到账", f"4200{random.randint(10**14, 10**15-1)}", "/", "/"])
for i in range(2):
    t = BASE + timedelta(days=i * 9)
    wx_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "微信红包", "张三", "/", "收入",
                    f"¥{random.uniform(20, 200):.2f}", "零钱", "已存入零钱", f"4200{random.randint(10**14, 10**15-1)}", "/", "/"])
for i in range(3):
    t = BASE + timedelta(days=i * 11, hours=18)
    wx_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "商户消费-餐饮", f"茶饮店{i}", "奶茶", "支出",
                    f"¥{random.uniform(12, 35):.2f}", "零钱", "支付成功",
                    f"4200{random.randint(10**14, 10**15-1)}", "/", "/"])
with open(OUT / "wechat_bill_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
    f.write("\n".join(wx_header) + "\n")
    for row in wx_rows:
        f.write(",".join(row) + "\n")

# ---------- 银行卡流水（通用 CSV） ----------
bank_rows = [["交易时间", "摘要", "支出金额", "收入金额", "余额"]]
balance = 50000.0
# 微信零钱充值走银行卡 ×5 + 一笔支付宝大额 + 一笔不明扣款
for i in range(5):
    t = BASE + timedelta(days=i * 3, hours=8)
    amt = round(random.uniform(500, 2000), 2)
    balance -= amt
    bank_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "财付通-零钱充值", f"{amt:.2f}", "", f"{balance:.2f}"])
t = BASE + timedelta(days=15, hours=10)
amt = 1299.00
balance -= amt
bank_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "支付宝-淘宝购物", f"{amt:.2f}", "", f"{balance:.2f}"])
t = BASE + timedelta(days=20, hours=3)
amt = 66.66
balance -= amt
bank_rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), "快捷支付-某商户", f"{amt:.2f}", "", f"{balance:.2f}"])
with open(OUT / "bank_bill_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerows(bank_rows)

print("示例数据已生成：")
for p in sorted(OUT.glob("*_sample.*")):
    print(" -", p.name)
