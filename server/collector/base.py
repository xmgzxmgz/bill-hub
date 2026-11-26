# -*- coding: utf-8 -*-
"""采集器公共基座：任务管理 + Playwright 浏览器生命周期 + 登录态复用 + 统一入库。

采集方式（与开源 fansiphone/buyer 同思路）：
1. 后端启动 Playwright 可见浏览器（手机 UA 视口），打开平台登录/订单页
2. 用户在弹出的浏览器窗口内扫码或短信验证码登录
3. 平台轮询检测登录态，成功后把会话凭证存本地（data/auth/<platform>.json），下次免登录
4. 拦截订单接口响应 + 自动滚动翻页，提取统一订单模型，实时写入 SQLite
"""
import json
import os
import threading
import time
import traceback
from pathlib import Path

from ..db import insert_rows

WORKSPACE = Path(__file__).resolve().parents[3]        # .../2026-11-25-15-59-04
AUTH_DIR = Path(__file__).resolve().parents[2] / "data" / "auth"
AUTH_DIR.mkdir(parents=True, exist_ok=True)

# 复用 pdd-buyer 项目里已装好的 Chromium，避免再下载
_LOCAL_BROWSERS = Path(__file__).resolve().parents[2] / ".pw-browsers"
_BROWSERS = WORKSPACE / "pdd-buyer" / ".pw-browsers"
if _BROWSERS.exists() and "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_BROWSERS)


class CollectJob:
    """单个平台的采集任务（一个平台同时只能有一个任务）。

    具体平台逻辑由 strategy 对象提供（urls / is_logged_in / collect），
    CollectJob 负责浏览器生命周期、登录等待、入库与状态上报。
    headless 策略：已有登录凭证 → 全程无头静默；首次登录 → 无头运行并把
    登录页二维码截图嵌到 Web 界面里（扫码登录），纯验证码平台（如拼多多
    手机网页版）回退为弹出可见窗口。
    """

    def __init__(self, platform: str, strategy=None, qr_login: bool = True):
        self.platform = platform
        self.strategy = strategy
        if strategy is not None:
            strategy.job = self
        self.qr_login = qr_login      # 登录页是否有二维码可截图
        self.status = "idle"
        self.log: list[str] = []
        self.found = 0
        self.inserted = 0
        self.duplicates = 0
        self.qr: str | None = None    # 登录二维码 base64 dataURL
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def log_line(self, msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        self.log.append(line)
        print(f"[collector:{self.platform}] {line}", flush=True)

    def stop(self):
        self._stop.set()
        if self.status in ("waiting_login", "launching", "collecting"):
            self.status = "stopped"
            self.log_line("已手动停止")

    # ---- 策略代理 ----
    def urls(self) -> dict:
        return self.strategy.urls()

    def is_logged_in(self, page, context) -> bool:
        return self.strategy.is_logged_in(page, context)

    def collect(self, page, context) -> list[dict]:
        return self.strategy.collect(page, context)

    # ---- 通用流程 ----
    def _capture_qr(self, page):
        """截图登录页上的二维码（img/canvas 正方形 100-500px），嵌入网页。"""
        try:
            box = page.evaluate("""() => {
                const els = [...document.querySelectorAll('img, canvas')];
                for (const el of els) {
                    const r = el.getBoundingClientRect();
                    const src = (el.src || el.getAttribute('src') || '');
                    const isQR = (r.width >= 90 && r.height >= 90 &&
                                  Math.abs(r.width - r.height) < 30 &&
                                  (src.startsWith('data:image') || /qr|qrcode|code/i.test(src) ||
                                   el.tagName === 'CANVAS'));
                    if (isQR) return {x: r.x, y: r.y, width: r.width, height: r.height};
                }
                return null;
            }""")
            if not box:
                return
            shot = page.screenshot(clip=box)
            import base64
            self.qr = "data:image/png;base64," + base64.b64encode(shot).decode()
        except Exception:
            pass

    def run(self, headless: bool | None = None, login_timeout: int = 300):
        from playwright.sync_api import sync_playwright
        auth_file = AUTH_DIR / f"{self.platform}.json"
        has_auth = auth_file.exists()
        if headless is None:
            # 已有登录态 → 全程无头；首次登录 → 有二维码就无头+截图，否则弹窗
            headless = True if (has_auth or self.qr_login) else False
        if has_auth:
            self.log_line("已保存登录态，尝试静默采集（无需弹窗）…")
        urls = self.urls()
        try:
            with sync_playwright() as pw:
                self.log_line("正在启动浏览器（后台静默）…")
                self.status = "launching"
                browser = pw.chromium.launch(
                    headless=headless,
                    args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                )
                ua = urls.get("ua")
                ctx_kw = {"viewport": urls.get("viewport") or {"width": 1280, "height": 800}}
                if ua:
                    ctx_kw["user_agent"] = ua
                if has_auth:
                    ctx_kw["storage_state"] = str(auth_file)
                context = browser.new_context(**ctx_kw)
                # 反自动化检测：抹掉 webdriver / chrome 特征，降低风控拦截
                context.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                    window.chrome = window.chrome || { runtime: {} };
                    Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN','zh','en']});
                    Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
                """)
                page = context.pages[0] if context.pages else context.new_page()
                page.on("dialog", lambda d: d.accept())

                self.log_line(f"打开 {urls['home']}")
                try:
                    page.goto(urls["home"], wait_until="domcontentloaded", timeout=45000)
                except Exception as e:
                    self.log_line(f"页面加载提示: {e}")

                if self.is_logged_in(page, context):
                    self.log_line("✓ 登录态有效，无需重新登录")
                else:
                    self.status = "waiting_login"
                    if headless and self.qr_login:
                        self.log_line("请在下方二维码上用 App 扫码登录（最长等待 5 分钟）…")
                    else:
                        self.log_line(f"已弹出浏览器窗口，请登录（扫码或验证码，最长等待 {login_timeout}s）…")
                    try:
                        page.goto(urls["login"], wait_until="domcontentloaded", timeout=45000)
                    except Exception:
                        pass
                    start = time.time()
                    while not self._stop.is_set() and time.time() - start < login_timeout:
                        time.sleep(2)
                        if headless and self.qr_login:
                            self._capture_qr(page)
                        try:
                            if self.is_logged_in(page, context):
                                break
                        except Exception:
                            pass
                    self.qr = None
                    if self._stop.is_set():
                        browser.close()
                        return
                    if not self.is_logged_in(page, context):
                        self.status = "error"
                        self.log_line("登录超时，任务结束")
                        browser.close()
                        return

                context.storage_state(path=str(auth_file))
                self.log_line("登录成功，凭证已保存（下次自动复用）")
                self.status = "collecting"
                self.log_line("开始采集订单…")

                rows = self.collect(page, context)
                if self._stop.is_set():
                    browser.close()
                    return
                if rows:
                    self.inserted, self.duplicates = insert_rows(
                        "orders", rows,
                        upsert_update=["pay_time", "order_time", "amount", "status",
                                       "shop", "title", "refund_amount", "pay_channel"])
                    self.log_line(f"解析 {len(rows)} 条订单：新增 {self.inserted}，"
                                  f"回填/更新 {self.duplicates if self.duplicates else 0} 条中的空缺字段"
                                  if self.duplicates else
                                  f"解析 {len(rows)} 条订单：新增 {self.inserted}")
                else:
                    self.log_line("未采集到订单（可能接口字段需校准，或该平台无历史订单）")
                self.status = "done"
                self.log_line("✅ 采集完成，数据已入库，可在「订单库」查看")
                browser.close()
        except Exception as e:
            self.status = "error"
            self.log_line(f"出错: {e}")
            traceback.print_exc()

    def start(self, headless: bool = False):
        if self._thread and self._thread.is_alive():
            return False
        self._stop.clear()
        self.log = []
        self.found = self.inserted = self.duplicates = 0
        self._thread = threading.Thread(target=self.run, kwargs={"headless": headless}, daemon=True)
        self._thread.start()
        return True


class JobManager:
    def __init__(self, build=None):
        self._build = build or (lambda p: CollectJob(p))
        self._jobs: dict[str, CollectJob] = {}
        self._lock = threading.Lock()

    def get(self, platform: str) -> CollectJob:
        with self._lock:
            if platform not in self._jobs:
                self._jobs[platform] = self._build(platform)
            return self._jobs[platform]

    def start(self, platform: str, headless: bool | None = None):
        job = self.get(platform)
        return {"ok": job.start(headless=headless), "status": job.status}

    def stop(self, platform: str):
        self.get(platform).stop()
        return {"ok": True}

    def status(self, platform: str | None = None):
        if platform:
            job = self.get(platform)
            return self._snap(job)
        return {p: self._snap(j) for p, j in self._jobs.items()}

    @staticmethod
    def _snap(job: CollectJob):
        return {"status": job.status, "log": job.log[-12:], "found": job.found,
                "inserted": job.inserted, "duplicates": job.duplicates,
                "qr": job.qr}


def walk_extract_orders(obj, platform: str, mapper, depth=0, bucket=None):
    """在任意嵌套 JSON 里找订单对象并用 mapper 转统一模型。"""
    if bucket is None:
        bucket = []
    if obj is None or depth > 10:
        return bucket
    if isinstance(obj, list):
        for x in obj:
            walk_extract_orders(x, platform, mapper, depth + 1, bucket)
        return bucket
    if isinstance(obj, dict):
        m = mapper(obj)
        if m:
            bucket.append(m)
        for v in obj.values():
            walk_extract_orders(v, platform, mapper, depth + 1, bucket)
    return bucket
