# bill-hub · 多平台订单 × 账单 本地对账分析平台

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/Storage-SQLite-003B57?logo=sqlite&logoColor=white)
![Local-first](https://img.shields.io/badge/Privacy-local--first-success)

把 **拼多多、淘宝、天猫、京东、美团、抖音** 的订单明细，与 **银行卡、微信、支付宝、
云闪付、数字人民币** 账单合并核对、去重、自动分类，本机运行、数据不出电脑。

> 🔒 纯本地优先：订单与账单全部存本机 SQLite，不注册、不上传、无外部服务依赖。
> 采集采用无头浏览器 + 页面内嵌扫码，登录一次后全程静默。

## 界面预览

| 总览 | 消费分析 |
|---|---|
| ![overview](docs/screenshots/overview.png) | ![analytics](docs/screenshots/analytics.png) |

| 订单库 | 匹配结果 |
|---|---|
| ![orders](docs/screenshots/orders.png) | ![matches](docs/screenshots/matches.png) |

| 差异清单（支持手动关联） | 暗色主题 |
|---|---|
| ![discrepancies](docs/screenshots/discrepancies.png) | ![dark](docs/screenshots/overview-dark.png) |

> 以上截图均来自 `sample_data/` 的合成演示数据，不含任何真实个人信息。

## 功能

| 模块 | 说明 |
|---|---|
| 🛰 采集中心 | 内置五平台采集器（Playwright 无头），登录二维码直接嵌在网页里扫码，无需弹窗 |
| 📥 账单导入 | 微信/支付宝 CSV、银行卡流水、云闪付 Excel、数字人民币 Excel、文本 PDF；支持拖拽上传 |
| 🔗 三级匹配 | L1 流水号精确 → L2 金额+24h 时间窗 → L3 跨日复核；含退款对账、取消单剔除 |
| ✋ 手工匹配 | 差异清单里一键关联任意订单与账单，重跑匹配自动保留人工结果 |
| ⚠️ 差异清单 | 有单无款 / 有款无单分栏，可疑扣款一目了然，支持导出 |
| 📈 消费分析 | 月度趋势、品类自动分类、店铺 TOP10、自动生成消费总结 |
| ✅ 订单分拣 | 成交/退款/取消自动归类，默认只看成交，有效消费口径统计 |
| 🎨 界面 | 明暗双主题 + 响应式，ECharts 可视化，全局筛选与 CSV 导出 |

## 对账流程

```mermaid
flowchart LR
    A[五平台订单采集<br/>Playwright 无头 + 扫码] --> D[(本机 SQLite)]
    B[账单导入<br/>微信/支付宝/银行卡/云闪付/数币] --> D
    D --> M{三级匹配}
    M -->|L1 流水号精确| OK[✅ 已对平]
    M -->|L2 金额+24h 时间窗| OK
    M -->|L3 跨日复核| OK
    M -->|未匹配| X1[⚠ 有单无款]
    M -->|未匹配| X2[⚠ 有款无单]
    OK --> S[📈 消费分析<br/>月度趋势 / 品类 / 店铺 TOP10]
    X1 & X2 --> S
```


## 快速开始

### 方式一：下载即用（推荐）

1. 到 [Releases](https://github.com/xmgzxmgz/bill-hub/releases) 下载 `bill-hub.zip` 并解压
2. 双击启动脚本，浏览器自动打开，无需命令行：
   - macOS / Linux：`start-demo.command`（演示数据，随便点）或 `start.command`（正式使用）
   - Windows：`start-demo.bat` 或 `start.bat`
3. 首次启动会自动创建运行环境并安装依赖（约 1-3 分钟，需要 Python 3.10+）

演示模式使用独立数据库 `data/demo.db` 并自动灌入合成数据，不会影响你的正式账本。

> macOS 若提示「无法打开，因为无法验证开发者」：右键脚本 → 打开；或终端执行
> `chmod +x start*.command` 后重试。

### 方式二：命令行

```bash
git clone https://github.com/xmgzxmgz/bill-hub.git
cd bill-hub
./run.sh              # 首次自动创建虚拟环境并安装依赖
# 打开 http://127.0.0.1:8300
```

依赖：Python 3.10+。首次采集会自动下载 Playwright Chromium 内核。
前端图表库已内置（`web/vendor/echarts.min.js`），**离线可用**，不依赖 CDN。

### 试用演示数据（合成，无个人信息）

```bash
python3 sample_data/gen_demo.py        # 生成 6 个月、6 平台约 275 单演示数据
# 起一个独立演示库（不污染你的正式数据）
BILLHUB_DB=/tmp/demo.db ./run.sh       # 或 uvicorn server.main:app --port 8300
# 打开后在「导入数据」页上传 sample_data/demo_orders.json、demo_wechat.csv、demo_bank.csv
# 再到「匹配结果」页点「重新匹配」
```

也提供了最小示例：`sample_data/*_sample.csv`（订单/微信/银行卡各一份）。

### 数据目录

- 数据库：`data/billhub.db`（可用 `BILLHUB_DB` 环境变量指定其他位置，便于多账本隔离）
- 登录态：`data/auth/<platform>.json`（仅本机，已 gitignore）

## 使用流程

1. **采集订单**：「采集中心」→ 点平台卡片「开始采集」→ 页面内出现二维码 → 手机 App 扫码 →
   自动翻页抓全量历史订单入库。登录态存 `data/auth/`，之后采集全程无感。
2. **导出账单**（官方渠道，无需逆向）：
   - 微信：我 → 服务 → 钱包 → 账单 → 常见问题 → 下载账单（用于个人对账）
   - 支付宝：我的 → 账单 → ··· → 开具交易流水证明（用于个人对账）
   - 云闪付：账单页导出 Excel；数字人民币 App：钱包 → 交易记录 → 流水打印
   - 银行卡：手机银行 App 导出流水（CSV/Excel/文本 PDF）
3. **导入对账**：文件拖进「导入数据」页 →「匹配结果」跑匹配 → 差异清单里手动关联剩余项
4. **消费分析**：「消费分析」页看趋势、品类、店铺排名与自动总结
5. **导出**：订单 / 账单 / 匹配结果 / 差异清单均可导出 CSV（UTF-8 BOM，Excel 直接打开）

## 架构

```
server/
├── main.py           FastAPI 路由（导入/匹配/查询/分析/采集）
├── db.py             SQLite 统一订单表 + 账单表 + 匹配表（dedup_key 幂等导入，upsert 回填）
├── parsers/          账单解析器（微信/支付宝/银行/云闪付/数币/PDF，别名表容错表头）
│                     订单导入适配器（统一 schema + 各平台 CSV 兼容）
├── match/engine.py   三级匹配引擎（一对一贪心 + 退款对账）
├── collector/        Playwright 采集基座（无头 + 二维码内嵌 + 登录态复用 + 反自动化检测）
│                     pdd（接口拦截+首屏变量提取）、taobao/jd（DOM）、meituan/douyin（宽松探测）
├── classify.py       订单状态自动分类（成交/退款/取消/进行中）
└── analytics.py      月度趋势 / 品类规则分类 / 店铺 TOP / 自动总结
web/                  纯 HTML/JS + ECharts(CDN)，无构建步骤
collectors/           独立油猴脚本版采集器（可脱离本平台使用）
sample_data/          合成示例数据
```

## 匹配规则

| 级别 | 逻辑 | 置信度 |
|---|---|---|
| L1 | 账单流水号/商户单号/摘要精确命中订单号 | 100% |
| L2 | 金额一致 + 支付时间差 ≤ 24h | ~90% |
| L3 | 跨日 ≤ 72h 或近似金额 | 50%（人工复核） |
| 退款 | 账单收入 ↔ 订单退款金额（状态推断兜底） | 95% |

## 已知边界

- 电商平台无官方买家导出 API，采集依赖网页版结构，平台改版需更新采集器
- 美团 / 抖音为宽松探测实现，若采集为 0 条请按 `collectors/README.md` 抓包校准字段
- 银行流水里「财付通/支付宝充值」与账单侧的对应关系暂不做自动穿透（二级对账可扩展）

## 安全说明

- `data/` 目录（含数据库与登录凭证）已在 `.gitignore` 中排除，**永远不会进仓库**
- 所有采集仅在本机浏览器内完成，不向任何第三方上传数据
- 请勿将个人账单数据提交或分享给他人

## 路线图

- [ ] 二级对账：银行「财付通/支付宝充值」↔ 零钱消费周期穿透
- [ ] 品类规则可视化编辑（关键词→品类）
- [ ] 采集任务历史与定时自动采集
- [ ] 扫描件 PDF OCR 账单识别
- [ ] Docker 一键部署、pytest + GitHub Actions CI
- [ ] 英文 README / 国际化

## 贡献

欢迎提 Issue 与 PR。新增账单格式解析器请放在 `server/parsers/` 并注册到 `parse_bill`；
新增平台采集器请实现 `server/collector/base.py` 的 `urls / is_logged_in / collect` 三个方法。
提交前请确认 `data/` 未被纳入版本控制。

### 分支约定

| 分支 | 用途 | 规则 |
|---|---|---|
| `main` | 稳定分支，随时可运行 | 受保护：必须通过 CI（`test`），禁止强推与删除 |
| `feat/<主题>` | 新功能 | 从 `main` 切出，PR 合入 |
| `fix/<问题>` | 缺陷修复 | 同上 |
| `docs/<主题>` | 文档与截图 | 同上 |

本地开发：`git switch -c feat/category-editor main` → 提交 → `gh pr create` → CI 通过后合并。

## License

MIT
