# -*- coding: utf-8 -*-
"""订单状态自动分类：把各平台杂乱的状态文案归一为 done(成交) / refunded(退款) /
cancelled(取消) / pending(进行中)。"""

REFUND_KEYWORDS = ["退款", "售后", "退货", "拼单未成功", "退款成功", "已退款"]
CANCEL_KEYWORDS = ["已取消", "交易关闭", "已关闭"]
DONE_KEYWORDS = ["交易成功", "已完成", "已评价", "待评价", "已签收", "确认收货", "换货",
                 "补寄", "电子券码已使用", "充值到账", "交易完成", "已完成发货", "已发货"]
PENDING_KEYWORDS = ["待付款", "待发货", "待分享", "待收货", "待确认"]


def classify_status(status: str) -> str:
    s = status or ""
    if any(k in s for k in REFUND_KEYWORDS):
        return "refunded"
    if any(k in s for k in CANCEL_KEYWORDS):
        return "cancelled"
    if any(k in s for k in DONE_KEYWORDS):
        return "done"
    if any(k in s for k in PENDING_KEYWORDS):
        return "pending"
    return "done"  # 未知状态默认按成交处理，避免漏算
