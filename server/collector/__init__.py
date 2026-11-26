# -*- coding: utf-8 -*-
"""采集器注册表：平台 → 策略类。"""
from .base import CollectJob, JobManager
from .pdd import PddCollector
from .web_orders import TaobaoCollector, JdCollector, MeituanCollector, DouyinCollector

STRATEGIES = {
    "pdd": PddCollector,
    "taobao": TaobaoCollector,
    "jd": JdCollector,
    "meituan": MeituanCollector,
    "douyin": DouyinCollector,
}


def build_job(platform: str) -> CollectJob:
    # 拼多多手机网页版是短信验证码登录（无二维码），需要弹出可见窗口；其余平台无头+二维码内嵌
    qr_login = platform != "pdd"
    return CollectJob(platform, STRATEGIES[platform](), qr_login=qr_login)


MANAGER = JobManager(build=build_job)
