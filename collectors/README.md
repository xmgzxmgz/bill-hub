# 统一采集格式

所有平台脚本导出**同一份 JSON**（直接拖进「导入数据」页即可自动入库）：

```json
[
  {
    "platform": "pdd",              // pdd / taobao / tmall / jd / meituan / douyin
    "order_id": "200712…",          // 平台订单号（必填）
    "shop": "店铺名",
    "title": "商品标题",
    "amount": 39.9,                 // 实付金额（必填，元）
    "refund_amount": 0,             // 退款金额
    "status": "已完成",
    "pay_channel": "微信支付",
    "pay_time": "2026-01-01 10:00:00",   // 支付时间（匹配的关键字段，尽量给全）
    "order_time": "2026-01-01 09:58:00"
  }
]
```

## 使用方法

1. 浏览器安装 [Tampermonkey](https://www.tampermonkey.net/)
2. Tampermonkey 管理面板 → 实用工具 → 导入对应 `*.user.js`
3. 登录该平台**网页版**，打开「我的订单 / 全部订单」页
4. 点浮动面板「采集全部订单」→ 自动翻页抓取 → 下载 `orders-xxx.json`
5. 回 bill-hub「导入数据」页上传该 JSON

## 稳定性说明

- PDD / 淘宝 / 京东脚本参考了成熟开源实现，通用性好
- 美团 / 抖音为首发脚本，接口字段以实际抓包为准，如导出为空请把浏览器
  DevTools 里订单接口的响应样例发给我校准字段映射
- 所有脚本只在本机浏览器内运行，不向任何第三方上传数据
