# -*- coding: utf-8 -*-
"""拼多多内置采集器（登录检测与订单拦截逻辑移植自开源 fansiphone/buyer）。"""
import time

from .base import walk_extract_orders
from ..parsers.common import clean_time

BASE = "https://mobile.yangkeduo.com"

STATUS_MAP = {1: "待付款", 2: "待发货", 3: "已发货", 4: "已完成", 5: "已取消"}


def _ts(sec) -> str:
    if not sec:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(sec)))
    except (TypeError, ValueError):
        return ""


def _ts_any(v) -> str:
    """兼容秒级/毫秒级时间戳与已格式化字符串。"""
    if not v:
        return ""
    s = str(v)
    if s.isdigit():
        n = int(s)
        if n > 1e12:  # 毫秒
            n //= 1000
        try:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(n))
        except (ValueError, OverflowError):
            return ""
    return clean_time(s) or ""


def map_pdd_order(raw: dict) -> dict | None:
    oid = str(raw.get("order_sn") or "")
    amount = raw.get("order_amount", raw.get("pay_amount"))
    if not oid or amount is None:
        return None
    goods = "；".join(g.get("goods_name", "") for g in (raw.get("order_goods") or []))
    # 支付时间：接口无独立字段，用 order_time/created_at 兜底，再退 sort_id 前 10 位（参考开源实现）
    t = (_ts_any(raw.get("order_time")) or _ts_any(raw.get("created_at"))
         or _ts_any(raw.get("pay_time")) or _ts_any(str(raw.get("sort_id") or "")[:10]))
    return {
        "platform": "pdd",
        "order_id": oid,
        "shop": (raw.get("mall") or {}).get("mall_name", ""),
        "title": goods[:300],
        "amount": (amount or 0) / 100,
        "refund_amount": (raw.get("refund_amount") or 0) / 100,
        "status": raw.get("order_status_prompt") or STATUS_MAP.get(raw.get("order_status"), ""),
        "pay_channel": raw.get("pay_type_str") or "",
        "pay_time": t,
        "order_time": t,
        "extra": {},
        "dedup_key": f"pdd:{oid}:",
    }


class PddCollector:
    platform = "pdd"

    def urls(self):
        return {
            "home": f"{BASE}/personal.html",
            "login": f"{BASE}/login.html",
            "orders": f"{BASE}/orders.html?type=0",
            "ua": ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"),
            "viewport": {"width": 393, "height": 852},
        }

    def is_logged_in(self, page, context) -> bool:
        cookies = context.cookies()
        tokens = [c for c in cookies if c["name"] == "PDDAccessToken" and c["value"]]
        if tokens:
            now = time.time()
            return all(c.get("expires", -1) <= 0 or c["expires"] > now for c in tokens)
        return False

    def collect(self, page, context) -> list[dict]:
        job = self.job
        found: dict[str, dict] = {}

        def on_response(resp):
            if job._stop.is_set():
                return
            url = resp.url.lower()
            # 参考开源实现：订单相关接口不止带 order，还有 aristotle / mall 埋点接口
            if not any(kw in url for kw in ("order", "aristotle", "mall")):
                return
            try:
                data = resp.json()
            except Exception:
                return
            for m in walk_extract_orders(data, "pdd", map_pdd_order):
                found[m["order_id"]] = m
            job.found = len(found)

        page.on("response", on_response)
        page.goto(self.urls()["orders"], wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3000)

        # 1) 首屏数据在 window.rawData.ordersStore 里（拦截不到 XHR 也能拿到）
        try:
            raw = page.evaluate("""() => {
                try {
                    const rd = window.rawData || null;
                    if (!rd) return [];
                    const store = rd.ordersStore || {};
                    const keys = ['orders','itemsStore','cachedOrder','expressOrdersList','initOdersList'];
                    const out = [];
                    for (const k of keys) if (Array.isArray(store[k])) out.push(...store[k]);
                    return out;
                } catch (e) { return []; }
            }""")
            for item in raw or []:
                m = map_pdd_order(item)
                if m:
                    found[m["order_id"]] = m
            if found:
                job.log_line(f"首屏变量提取到 {len(found)} 条订单")
        except Exception:
            pass

        # 2) 自动滚动加载历史：18 轮无新增才停；无新增时按键触发懒加载
        idle = 0
        last = len(found)
        rnd = 0
        while idle < 18 and not job._stop.is_set():
            rnd += 1
            page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
            page.mouse.wheel(0, 1500)
            time.sleep(1.2)
            if len(found) > last:
                last = len(found)
                idle = 0
                job.log_line(f"第 {rnd} 轮滚动，已捕获 {len(found)} 条…")
            else:
                idle += 1
                page.keyboard.press("Space")
                page.keyboard.press("PageDown")
                page.keyboard.press("End")

        # 3) 收尾：再从 window.itemsStore 兜底捞一次
        if not job._stop.is_set():
            try:
                items = page.evaluate("""() => {
                    try { return Array.isArray(window.itemsStore) ? window.itemsStore : []; }
                    catch (e) { return []; }
                }""")
                for item in items or []:
                    m = map_pdd_order(item)
                    if m:
                        found[m["order_id"]] = m
            except Exception:
                pass
            job.log_line(f"滚动结束：页面提示{'已到底' if self._reached_end(page) else '未显示到底提示，按无新增判停'}")
        page.remove_listener("response", on_response)
        job.found = len(found)
        return list(found.values())

    @staticmethod
    def _reached_end(page) -> bool:
        try:
            return bool(page.evaluate("""() => {
                const text = document.body ? document.body.innerText : '';
                return ['没有更多订单','已加载全部','没有更多了','已经到底了'].some(t => text.includes(t));
            }"""))
        except Exception:
            return False
