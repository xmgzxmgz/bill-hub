# -*- coding: utf-8 -*-
"""账单解析统一入口：按文件名/来源自动路由到对应解析器。"""
import re
from . import wechat, alipay, bank, unionpay, dcep

SOURCE_KEYWORDS = [
    ("wechat", ["微信支付账单", "微信支付交易明细", "wechat", "微信支付"]),
    ("alipay", ["支付宝交易", "支付宝流水", "alipay", "支付宝账单", "交易流水证明"]),
    ("unionpay", ["云闪付", "unionpay", "银联"]),
    ("dcep", ["数字人民币", "dcep", "数币"]),
]


def detect_source(filename: str, head_text: str = "") -> str:
    text = (filename + " " + head_text[:2000]).lower()
    for source, kws in SOURCE_KEYWORDS:
        for kw in kws:
            if kw.lower() in text:
                return source
    return "bank"  # 默认按银行卡流水处理


def parse_bill(filename: str, data: bytes, account: str = "") -> tuple[str, list[dict]]:
    """返回 (识别的来源, 统一交易记录列表)。"""
    from .common import read_text
    head = ""
    if not data[:2] == b"PK" and not filename.lower().endswith(".pdf"):
        head = read_text(data[:4096])
    source = detect_source(filename, head)
    if source == "wechat":
        rows = wechat.parse(data)
    elif source == "alipay":
        rows = alipay.parse(data)
    elif source == "unionpay":
        rows = unionpay.parse(data, filename)
    elif source == "dcep":
        rows = dcep.parse(data, filename)
    else:
        rows = bank.parse(data, filename, account)
    for r in rows:
        r.setdefault("account", account)
    return source, rows


def parse_bank_pdf(data: bytes) -> list[dict]:
    """文本型 PDF 流水兜底解析（pdfplumber），按「日期 金额」行正则抽取。"""
    import io
    import pdfplumber
    out = []
    line_re = re.compile(
        r"(?P<date>\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)\s*"
        r"(?P<time>\d{1,2}:\d{2}(:\d{2})?)?\s+"
        r"(?P<desc>.*?)\s+"
        r"(?P<amount>-?\d[\d,]*\.\d{2})"
    )
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            for line in text.splitlines():
                m = line_re.search(line.replace(" ", " "))
                if not m:
                    continue
                t = clean_time_local(m.group("date"), m.group("time"))
                amt = clean_amount_local(m.group("amount"))
                if t and amt:
                    out.append({
                        "source": "bank", "tx_time": t, "direction": "expense" if amt > 0 else "income",
                        "amount": abs(amt), "counterparty": m.group("desc").strip()[:120],
                        "goods": "", "tx_id": "", "merchant_id": "", "raw": {},
                    })
    return out


def clean_time_local(date_s, time_s):
    from .common import clean_time
    return clean_time(f"{date_s} {time_s}" if time_s else date_s)


def clean_amount_local(s):
    from .common import clean_amount
    return clean_amount(s)


import re  # noqa: E402  (used by parse_bank_pdf)
