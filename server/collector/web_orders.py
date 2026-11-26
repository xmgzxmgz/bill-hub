# -*- coding: utf-8 -*-
"""淘宝 / 京东（DOM 解析订单列表）与美团 / 抖音（接口拦截宽松探测）采集器。

淘宝、京东沿用成熟开源脚本的页面结构；美团、抖音为宽松探测首发实现，
如采集为 0 条需要按实际抓包校准字段（日志里会提示）。
"""
import json
import re
import time

from .base import walk_extract_orders, AUTH_DIR
from ..parsers.common import clean_time


def _text(el) -> str:
    if not el:
        return ""
    return re.sub(r"\s+", " ", el.text_content()).strip()


def _num(s) -> float:
    m = re.search(r"\d+(?:\.\d+)?", str(s).replace(",", ""))
    return float(m.group()) if m else 0.0


# ---------------- 淘宝 / 天猫 ----------------

class TaobaoCollector:
    platform = "taobao"

    def urls(self):
        return {
            "home": "https://buyer.taobao.com/home",
            "login": "https://login.taobao.com/member/login.jhtml",
            "orders": "https://buyer.taobao.com/myitem/obuyitem/all.htm",
        }

    LOGIN_DOMAINS = ("login.taobao.com", "login.tmall.com", "passport",
                     "store.taobao.com/shop/noshop")  # 未登录访问订单页会跳这个中转页
    LOGIN_TEXTS = ("亲，请登录", "免费注册", "扫码登录", "二维码登录", "密码登录")

    def is_logged_in(self, page, context) -> bool:
        """淘宝 cookie 对游客也发令牌，cookie 判定不可靠。
        改用实地探测：访问订单页，被踢回登录域或出现登录表单 = 未登录。"""
        try:
            page.goto(self.urls()["orders"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            url = page.url or ""
            if any(d in url for d in self.LOGIN_DOMAINS):
                return False
            content = page.content()[:8000]
            if any(t in content for t in self.LOGIN_TEXTS):
                return False
            return True
        except Exception:
            return False

    def collect(self, page, context) -> list[dict]:
        job = self.job
        out: dict[str, dict] = {}
        page.goto(self.urls()["orders"], wait_until="domcontentloaded", timeout=60000)

        for round_i in range(120):
            if job._stop.is_set():
                break
            before = len(out)
            # 用页面源码正则提取订单号与金额（比依赖 class 更抗改版）
            html = page.content()
            for oid in set(re.findall(r"bizOrderId[=:\"']+(\d{10,})", html)) | \
                       set(re.findall(r"orderId[=:\"']+(\d{10,})", html)):
                if oid in out:
                    continue
                out[oid] = {
                    "platform": "taobao", "order_id": oid, "shop": "", "title": "",
                    "amount": 0.0, "refund_amount": 0, "status": "", "pay_channel": "",
                    "pay_time": "", "order_time": "",
                    "dedup_key": f"taobao:{oid}:", "extra": {},
                }
            if len(out) == before:
                # 翻下一页
                nxt = page.query_selector('.next a, a[title*="下一页"], [class*="next"]:not(.disable)')
                if not nxt:
                    break
                try:
                    nxt.click()
                    page.wait_for_timeout(3000)
                except Exception:
                    break
            else:
                job.log_line(f"已识别 {len(out)} 个订单号…")
                page.wait_for_timeout(1200)

        # 详情补全：从每单卡片取金额/标题（尽力而为）
        for card in page.query_selector_all('[class*="order"]'):
            html = card.inner_html() if card else ""
            for oid, o in out.items():
                if oid in html and not o["amount"]:
                    m = re.search(r"[¥￥]\s*(\d+(?:\.\d+)?)", html)
                    if m:
                        o["amount"] = float(m.group(1))
                    t = card.query_selector('[class*="title"], [class*="item"]')
                    if t:
                        o["title"] = _text(t)[:300]
                    s = card.query_selector('[class*="status"]')
                    if s:
                        o["status"] = _text(s)
                    break
        return [o for o in out.values() if o["amount"] > 0 or o["title"]]


# ---------------- 京东 ----------------

class JdCollector:
    platform = "jd"

    def urls(self):
        return {
            "home": "https://home.jd.com/",
            "login": "https://passport.jd.com/new/login.aspx",
            "orders": "https://order.jd.com/center/list.action",
        }

    def is_logged_in(self, page, context) -> bool:
        """京东：实地访问订单页，被踢回 passport 或出现登录表单 = 未登录。"""
        try:
            page.goto(self.urls()["orders"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            url = page.url or ""
            if "passport" in url or "login" in url:
                return False
            content = page.content()[:8000]
            if any(t in content for t in ("扫码登录", "账号登录", "二维码登录")):
                return False
            return True
        except Exception:
            return False

    def collect(self, page, context) -> list[dict]:
        job = self.job
        out: dict[str, dict] = {}
        page.goto(self.urls()["orders"], wait_until="domcontentloaded", timeout=60000)

        for _ in range(200):
            if job._stop.is_set():
                break
            before = len(out)
            html = page.content()
            # 京东订单表格：tbody 内 .number a 为订单号，.dealtime 时间，.amount 金额
            for tb in page.query_selector_all("tbody"):
                if "parent" in (tb.get_attribute("id") or ""):
                    continue
                oid = _text(tb.query_selector(".number a, .number"))
                m = re.search(r"\d{8,}", oid or "")
                if not m or m.group() in out:
                    continue
                time_txt = _text(tb.query_selector(".dealtime"))
                amount = _num(_text(tb.query_selector(".amount span, .amount")))
                out[m.group()] = {
                    "platform": "jd", "order_id": m.group(),
                    "shop": _text(tb.query_selector(".shop a, .shop-txt")),
                    "title": _text(tb.query_selector(".p-msg a, .p-msg"))[:300],
                    "amount": amount, "refund_amount": 0,
                    "status": _text(tb.query_selector(".status-text, .trade-status")),
                    "pay_channel": "", "pay_time": clean_time(time_txt) or time_txt,
                    "order_time": clean_time(time_txt) or time_txt,
                    "dedup_key": f"jd:{m.group()}:", "extra": {},
                }
            if len(out) == before:
                nxt = page.query_selector(".pagin a.next:not(.next-disabled), a[title*='下一页']")
                if not nxt:
                    break
                try:
                    nxt.click()
                    page.wait_for_timeout(2500)
                except Exception:
                    break
            else:
                job.log_line(f"已捕获 {len(out)} 条…")
                page.wait_for_timeout(1000)
        return list(out.values())


# ---------------- 美团 / 抖音：接口拦截宽松探测 ----------------

def _mk_intercept_collector(platform, url_orders, home, login, mappers,
                            login_domains=(), login_texts=()):
    class _InterceptCollector:
        def urls(self):
            return {"home": home, "login": login, "orders": url_orders}

        def is_logged_in(self, page, context) -> bool:
            """实验平台（美团/抖音）从没成功登录过时必须先走登录流程，
            避免登录墙不明显导致误判、还没扫码就「采集完成」。"""
            if not (AUTH_DIR / f"{platform}.json").exists():
                return False
            try:
                page.goto(url_orders, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                url = page.url or ""
                if any(d in url for d in login_domains):
                    return False
                content = page.content()[:8000]
                if any(t in content for t in login_texts):
                    return False
                return True
            except Exception:
                return False

        def collect(self, page, context) -> list[dict]:
            job = self.job
            found: dict[str, dict] = {}

            def on_response(resp):
                if job._stop.is_set():
                    return
                if not re.search(r"order|list|trade", resp.url, re.I):
                    return
                try:
                    data = resp.json()
                except Exception:
                    return
                for mapper in mappers:
                    for m in walk_extract_orders(data, platform, mapper):
                        found.setdefault(m["order_id"], m)
                job.found = len(found)

            page.on("response", on_response)
            page.evaluate("window.scrollTo(0, 0)")
            idle = 0
            while idle < 8 and not job._stop.is_set():
                before = len(found)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(1.6)
                if len(found) == before:
                    idle += 1
                else:
                    idle = 0
                    job.log_line(f"已捕获 {len(found)} 条…")
            page.remove_listener("response", on_response)
            return list(found.values())

    return _InterceptCollector


def _mt_mapper(raw: dict):
    oid = raw.get("orderNo") or raw.get("orderId") or raw.get("order_id")
    amount_raw = raw.get("payAmount") or raw.get("totalAmount") or raw.get("orderAmount") or raw.get("amount")
    if not oid or not re.fullmatch(r"\d{6,}", str(oid)) or amount_raw in (None, ""):
        return None
    ts = raw.get("payTime") or raw.get("createTime") or raw.get("ctime") or raw.get("orderTime")
    time_s = ""
    if ts:
        if re.fullmatch(r"\d{10,13}", str(ts)):
            n = int(ts)
            time_s = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(n if n < 1e12 else n / 1000))
        else:
            time_s = clean_time(ts) or str(ts)
    return {
        "platform": "meituan", "order_id": str(oid),
        "shop": raw.get("shopName") or raw.get("storeName") or raw.get("brandName") or "",
        "title": (raw.get("orderDetailText") or raw.get("goodsDesc") or raw.get("title") or "美团订单")[:300],
        "amount": float(str(amount_raw).replace(",", "")),
        "refund_amount": raw.get("refundAmount") or 0,
        "status": raw.get("statusDesc") or raw.get("statusText") or "",
        "pay_channel": raw.get("payTypeName") or raw.get("payType") or "",
        "pay_time": time_s, "order_time": time_s,
        "dedup_key": f"meituan:{oid}:", "extra": {},
    }


def _dy_mapper(raw: dict):
    oid = raw.get("order_id") or raw.get("orderId") or raw.get("orderNo") or raw.get("bizOrderId")
    amount_raw = raw.get("pay_amount") or raw.get("payAmount") or raw.get("order_amount") or raw.get("amount")
    if not oid or not re.fullmatch(r"\d{6,}", str(oid)) or amount_raw in (None, ""):
        return None
    amount = float(str(amount_raw).replace(",", ""))
    ts = raw.get("pay_time") or raw.get("payTime") or raw.get("create_time") or raw.get("createTime")
    time_s = ""
    if ts:
        if re.fullmatch(r"\d{10,13}", str(ts)):
            n = int(ts)
            time_s = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(n if n < 1e12 else n / 1000))
        else:
            time_s = clean_time(ts) or str(ts)
    items = raw.get("order_item_list") or raw.get("items") or []
    title = "；".join(str(i.get("title") or i.get("name") or i.get("product_name") or "") for i in items if isinstance(i, dict)).strip("；")
    return {
        "platform": "douyin", "order_id": str(oid),
        "shop": raw.get("shop_name") or raw.get("shopName") or "",
        "title": (title or raw.get("title") or "抖音订单")[:300],
        "amount": amount, "refund_amount": raw.get("refund_amount") or 0,
        "status": raw.get("status_desc") or raw.get("statusDesc") or "",
        "pay_channel": raw.get("pay_type_desc") or raw.get("payChannel") or "",
        "pay_time": time_s, "order_time": time_s,
        "dedup_key": f"douyin:{oid}:", "extra": {},
    }


MeituanCollector = _mk_intercept_collector(
    "meituan",
    "https://www.meituan.com/orders",
    "https://www.meituan.com/", "https://passport.meituan.com/account/unitivelogin",
    [_mt_mapper],
    login_domains=("passport.meituan.com", "account.meituan.com", "passport.meituan.com/account"),
    login_texts=("扫码登录", "账号登录", "短信登录", "验证码登录"),
)

DouyinCollector = _mk_intercept_collector(
    "douyin",
    "https://www.douyin.com/order/list",
    "https://www.douyin.com/", "https://www.douyin.com/login",
    [_dy_mapper],
    login_domains=("/login", "sso.douyin.com"),
    login_texts=("扫码登录", "登录二维码", "获取短信验证码", "手机号登录"),
)
