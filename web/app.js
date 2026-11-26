/* bill-hub v2 前端逻辑 */
const $ = (sel) => document.querySelector(sel);
const fmt = (n) => n == null ? "-" : Number(n).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const PLATFORMS = ["pdd", "taobao", "tmall", "jd", "meituan", "douyin", "other"];
const SOURCE_NAMES = { wechat: "微信", alipay: "支付宝", bank: "银行卡", unionpay: "云闪付", dcep: "数字人民币" };
const CLASS_LABEL = { done: "成交", refunded: "退款", cancelled: "取消", pending: "进行中" };
const STATUS_TEXT = { idle: "待启动", launching: "启动中…", waiting_login: "等待扫码登录",
  collecting: "采集中…", done: "✅ 完成", error: "❌ 出错", stopped: "已停止" };
const charts = {};

/* ---------- 框架 ---------- */
document.querySelectorAll(".nav").forEach(el => {
  el.onclick = () => {
    document.querySelectorAll(".nav").forEach(e => e.classList.remove("active"));
    document.querySelectorAll(".page").forEach(e => e.classList.remove("active"));
    el.classList.add("active");
    $("#page-" + el.dataset.page).classList.add("active");
    const loaders = { overview: loadOverview, analytics: loadAnalytics, orders: loadOrders,
      bills: loadBills, matches: loadMatches, discrepancies: loadDiscrepancies,
      collect: loadCollect, import: loadImports };
    loaders[el.dataset.page]?.();
    Object.values(charts).forEach(c => c.resize());
  };
});
window.addEventListener("resize", () => Object.values(charts).forEach(c => c.resize()));

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    throw new Error(err.detail || r.statusText);
  }
  return r.json();
}
function chart(id) {
  if (!window.echarts) return null;
  if (!charts[id]) charts[id] = echarts.init(document.getElementById(id));
  return charts[id];
}
function refreshAll() { loadOverview(); }

/* ---------- 总览 ---------- */
async function loadOverview() {
  const s = await api("/api/summary");
  const a = await api("/api/analytics").catch(() => null);
  const matchedTotal = Object.entries(s.match_stats).filter(([k]) => k !== "refund").reduce((x, [, v]) => x + v, 0);
  $("#ov-cards").innerHTML = `
    <div class="card"><div class="label">✅ 成交订单（已剔除退款/取消）</div>
      <div class="num">${s.done_count}</div><div class="label">有效消费 ¥${fmt(s.order_total_amount)}</div></div>
    <div class="card"><div class="label">↩️ 退款订单</div>
      <div class="num" style="color:var(--orange)">${s.refunded_count}</div>
      <div class="label">退款 ¥${fmt(s.refunded_amount)}</div></div>
    <div class="card"><div class="label">🚫 取消 / 进行中</div>
      <div class="num" style="color:var(--muted)">${s.cancelled_count}</div>
      <div class="label">进行中 ${s.pending_count} 单</div></div>
    <div class="card"><div class="label">💳 账单流水</div>
      <div class="num">${s.bills_total}</div><div class="label">支出 ¥${fmt(s.bill_expense_total)}</div></div>
    <div class="card"><div class="label">🔗 匹配覆盖</div>
      <div class="num" style="color:var(--green)">${matchedTotal}</div>
      <div class="label">L1:${s.match_stats.L1 || 0} L2:${s.match_stats.L2 || 0} 退款:${s.match_stats.refund || 0}</div></div>`;

  // 平台消费（甜甜圈）
  const c1 = chart("ov-chart-platform");
  if (c1) c1.setOption({
    tooltip: { trigger: "item", formatter: p => `${p.name}: ¥${fmt(p.value)}（${p.percent}%）` },
    legend: { bottom: 0, textStyle: { color: "#8a92a8" } },
    series: [{ type: "pie", radius: ["45%", "70%"], center: ["50%", "45%"],
      label: { color: "#8a92a8" },
      data: s.by_platform.map(p => ({ name: p.platform, value: p.total })) }],
    textStyle: { fontFamily: "inherit" },
  });

  // 匹配覆盖（横向条形）
  const c2 = chart("ov-chart-match");
  if (c2) {
    const ms = s.match_stats;
    c2.setOption({
      grid: { left: 80, right: 30, top: 10, bottom: 10 },
      xAxis: { type: "value", splitLine: { lineStyle: { color: "#262d3f" } } },
      yAxis: { type: "category", data: ["L1 精确", "L2 时间窗", "L3 待复核", "退款匹配"],
        axisLabel: { color: "#8a92a8" } },
      series: [{ type: "bar", data: [ms.L1 || 0, ms.L2 || 0, ms.L3 || 0, ms.refund || 0],
        itemStyle: { borderRadius: 6, color: p => ["#34d399", "#5b8cff", "#fbbf24", "#8b5cf6"][p.dataIndex] },
        label: { show: true, position: "right", color: "#e8eaf2" } }],
    });
  }

  // 月度趋势（与分析页共用渲染函数）
  if (a) renderTrend("ov-chart-trend", a.trend);
}

function renderTrend(id, trend) {
  const c = chart(id);
  if (!c) return;
  c.setOption({
    tooltip: { trigger: "axis" },
    legend: { textStyle: { color: "#8a92a8" } },
    grid: { left: 60, right: 30, top: 40, bottom: 30 },
    xAxis: { type: "category", data: trend.map(t => t.month),
      axisLabel: { color: "#8a92a8" }, splitLine: { lineStyle: { color: "#262d3f" } } },
    yAxis: { type: "value", axisLabel: { color: "#8a92a8" },
      splitLine: { lineStyle: { color: "#262d3f" } } },
    series: [
      { name: "有效消费", type: "bar", data: trend.map(t => t.spend), barMaxWidth: 32,
        itemStyle: { borderRadius: [6, 6, 0, 0], color: "#5b8cff" } },
      { name: "退款", type: "line", smooth: true, data: trend.map(t => t.refund),
        itemStyle: { color: "#fbbf24" }, lineStyle: { width: 2.5 } },
    ],
  });
}

/* ---------- 消费分析 ---------- */
async function loadAnalytics() {
  const a = await api("/api/analytics");
  $("#an-summary").innerHTML = "💡 " + esc(a.summary);
  renderTrend("an-trend", a.trend);

  const cc = chart("an-cats");
  if (cc) cc.setOption({
    tooltip: { trigger: "item", formatter: p => `${p.name}: ¥${fmt(p.value)}（${p.percent}%）` },
    legend: { type: "scroll", bottom: 0, textStyle: { color: "#8a92a8" } },
    series: [{ type: "pie", radius: ["40%", "68%"], center: ["50%", "44%"],
      label: { color: "#8a92a8", formatter: "{b} {d}%" },
      data: a.categories.map(c => ({ name: c.category, value: c.amount })),
      color: ["#5b8cff", "#34d399", "#fbbf24", "#f87171", "#8b5cf6", "#38bdf8", "#fb923c", "#a3e635", "#f472b6", "#94a3b8", "#64748b"] }],
  });

  const total = a.categories.reduce((x, c) => x + c.amount, 0) || 1;
  $("#an-cat-table tbody").innerHTML = a.categories.map(c => `
    <tr><td>${esc(c.category)}</td><td>${c.count}</td><td class="r">¥${fmt(c.amount)}</td>
    <td class="r">${(c.amount / total * 100).toFixed(1)}%</td></tr>`).join("") ||
    '<tr><td colspan="4" class="empty">暂无数据</td></tr>';
  $("#an-shop-table tbody").innerHTML = a.top_shops.map(s => `
    <tr><td class="wrap">${esc(s.shop)}</td><td>${s.count}</td><td class="r">¥${fmt(s.amount)}</td></tr>`).join("") ||
    '<tr><td colspan="3" class="empty">暂无数据</td></tr>';
  $("#an-biggest").innerHTML = a.biggest
    ? `<h3>🏆 最大单笔消费</h3><div>¥${fmt(a.biggest.amount)} — ${esc(a.biggest.title || "")}
       <span style="color:var(--muted)">（${esc(a.biggest.shop)} · ${esc(a.biggest.pay_time)}）</span></div>`
    : "";
}

/* ---------- 订单 ---------- */
async function loadOrders() {
  const sel = $("#order-platform");
  if (!sel.options.length) sel.innerHTML = '<option value="">全部平台</option>' + PLATFORMS.map(p => `<option value="${p}">${p}</option>`).join("");
  const catSel = $("#order-category");
  const a = await api("/api/analytics").catch(() => null);
  if (catSel && a && !catSel.options.length) {
    catSel.innerHTML = '<option value="">全部品类</option>' + a.categories.map(c => `<option value="${c.category}">${c.category}</option>`).join("");
  }
  const q = new URLSearchParams({
    platform: sel.value, keyword: $("#order-keyword").value,
    status_class: $("#order-status-class").value,
    category: $("#order-category").value, month: $("#order-month").value,
  });
  const rows = await api(`/api/orders?${q}`);
  $("#orders-table tbody").innerHTML = rows.length ? rows.map(o => `
    <tr class="row-${o.status_class}">
    <td><span class="badge ${o.platform}">${o.platform}</span></td>
    <td>${esc((o.pay_time || "").slice(0, 16))}</td>
    <td class="wrap">${esc(o.title)}</td><td>${esc(o.shop)}</td><td>${esc(o.category || "")}</td>
    <td class="r">¥${fmt(o.amount)}</td>
    <td class="r">${o.refund_amount ? "¥" + fmt(o.refund_amount) : "-"}</td>
    <td><span class="badge sc-${o.status_class}">${CLASS_LABEL[o.status_class] || ""} ${esc(o.status)}</span></td></tr>`).join("")
    : '<tr><td colspan="8" class="empty">该筛选条件下暂无订单</td></tr>';
  const total = rows.reduce((x, o) => x + (o.status_class === "done" ? o.amount : 0), 0);
  $("#orders-stat").textContent = rows.length ? `${rows.length} 单 · 成交合计 ¥${fmt(total)}` : "";
}

/* ---------- 账单 ---------- */
async function loadBills() {
  const q = new URLSearchParams({ source: $("#bill-source").value, direction: $("#bill-direction").value, keyword: $("#bill-keyword").value });
  const rows = await api(`/api/bills?${q}`);
  $("#bills-table tbody").innerHTML = rows.length ? rows.map(b => `
    <tr><td>${SOURCE_NAMES[b.source] || b.source}</td><td>${esc(b.tx_time)}</td>
    <td style="color:${b.direction === "income" ? "var(--green)" : "var(--red)"}">${b.direction === "income" ? "收入" : "支出"}</td>
    <td class="r">¥${fmt(b.amount)}</td><td class="wrap">${esc(b.counterparty)}</td>
    <td class="wrap">${esc(b.goods)}</td><td>${esc(b.tx_id)}</td></tr>`).join("")
    : '<tr><td colspan="7" class="empty">暂无账单</td></tr>';
  const expense = rows.filter(b => b.direction === "expense").reduce((x, b) => x + b.amount, 0);
  $("#bills-stat").textContent = rows.length ? `${rows.length} 笔 · 支出合计 ¥${fmt(expense)}` : "";
}

/* ---------- 匹配 ---------- */
async function runMatch() {
  $("#match-run-result").textContent = "匹配中…";
  const r = await api("/api/match/run", { method: "POST" });
  $("#match-run-result").innerHTML = `完成：订单 ${r.orders_total} / 账单 ${r.bills_total} →
    L1 ${r.l1} · L2 ${r.l2} · 待复核 ${r.l3} · 退款 ${r.refund_matched} ·
    <span style="color:var(--orange)">未匹配订单 ${r.unmatched_orders}</span> ·
    <span style="color:var(--orange)">未匹配账单 ${r.unmatched_bills}</span>`;
  loadMatches();
}
async function loadMatches() {
  const rows = await api(`/api/matches?level=${$("#match-level").value}`);
  $("#matches-table tbody").innerHTML = rows.length ? rows.map(m => `
    <tr><td><span class="badge ${m.level}">${m.level === "refund" ? "退款" : m.level}</span></td>
    <td>${(m.score * 100).toFixed(0)}%</td>
    <td><span class="badge ${m.platform}">${m.platform}</span></td>
    <td>${esc(m.order_id)}</td><td class="wrap">${esc(m.order_title)}</td>
    <td class="r">¥${fmt(m.order_amount)}</td>
    <td>${SOURCE_NAMES[m.source] || m.source}</td><td>${esc(m.tx_time)}</td>
    <td class="r">¥${fmt(m.bill_amount)}</td><td class="wrap">${esc(m.note)}</td>
    <td><button class="mini primary" onclick="confirmMatch(${m.match_id})">确认</button>
    <button class="mini" onclick="rejectMatch(${m.match_id})">取消</button></td></tr>`).join("")
    : '<tr><td colspan="11" class="empty">暂无匹配结果，点「重新跑匹配」</td></tr>';
}
async function confirmMatch(id) { await api(`/api/matches/${id}/confirm`, { method: "POST" }); loadMatches(); }
async function rejectMatch(id) { await api(`/api/matches/${id}/reject`, { method: "POST" }); loadMatches(); }

/* ---------- 差异 ---------- */
async function loadDiscrepancies() {
  const d = await api("/api/discrepancies");
  $("#unmatched-orders-table tbody").innerHTML = d.unmatched_orders.length ? d.unmatched_orders.map(o => `
    <tr><td><span class="badge ${o.platform}">${o.platform}</span></td><td>${esc(o.order_id)}</td>
    <td class="wrap">${esc(o.title)}</td><td class="r">¥${fmt(o.amount)}</td>
    <td class="r">${o.refund_amount ? "¥" + fmt(o.refund_amount) : "-"}</td>
    <td>${esc((o.pay_time || "").slice(0, 16))}</td></tr>`).join("")
    : '<tr><td colspan="6" class="empty">✅ 全部订单都匹配到了账单</td></tr>';
  $("#unmatched-bills-table tbody").innerHTML = d.unmatched_bills.length ? d.unmatched_bills.map(b => `
    <tr><td>${SOURCE_NAMES[b.source] || b.source}</td><td>${esc(b.tx_time)}</td>
    <td class="r">¥${fmt(b.amount)}</td><td class="wrap">${esc(b.counterparty)}</td>
    <td class="wrap">${esc(b.goods)}</td></tr>`).join("")
    : '<tr><td colspan="5" class="empty">✅ 全部支出都匹配到了订单</td></tr>';
}

/* ---------- 采集中心 ---------- */
let currentPlatform = null;
let collectTimer = null;
const COLLECT_PLATFORMS = [
  ["pdd", "拼多多", "首次短信验证码（弹小窗）", "✅ 实测通过"],
  ["taobao", "淘宝", "扫码（页面内嵌）", "✅"],
  ["jd", "京东", "扫码（页面内嵌）", "✅"],
  ["meituan", "美团", "扫码（页面内嵌）", "⚠️ 实验性"],
  ["douyin", "抖音商城", "扫码（页面内嵌）", "⚠️ 实验性"],
];

async function loadCollect() {
  const st = await api("/api/collect/status").catch(() => ({}));
  $("#collect-cards").innerHTML = COLLECT_PLATFORMS.map(([p, name, login, note]) => {
    const s = st[p] || { status: "idle", found: 0 };
    return `<div class="card">
      <div class="label"><span class="badge ${p}">${name}</span></div>
      <div class="num" style="font-size:17px">${STATUS_TEXT[s.status] || s.status}</div>
      <div style="color:var(--muted);font-size:12px;margin:8px 0">${login}<br>${note}
      ${s.found ? `<br>已捕获 <b style="color:var(--accent)">${s.found}</b> 条` : ""}</div>
      <button class="primary" onclick="collectStart('${p}')">▶ 开始采集</button>
      <button class="ghost" onclick="showLog('${p}')">📋 日志</button>
    </div>`;
  }).join("");
  if (currentPlatform) refreshLog();
}

async function collectStart(platform) {
  try {
    await api(`/api/collect/${platform}/start`, { method: "POST" });
    currentPlatform = platform;
    $("#collect-detail").style.display = "";
    $("#collect-log-title").textContent = `· ${platform}`;
    if (collectTimer) clearInterval(collectTimer);
    collectTimer = setInterval(refreshLog, 2000);
    loadCollect();
  } catch (e) { alert("启动失败：" + e.message); }
}
async function collectStop(platform) { await api(`/api/collect/${platform}/stop`, { method: "POST" }); refreshLog(); }
function showLog(platform) {
  currentPlatform = platform;
  $("#collect-detail").style.display = "";
  $("#collect-log-title").textContent = `· ${platform}`;
  if (collectTimer) clearInterval(collectTimer);
  collectTimer = setInterval(refreshLog, 2000);
  refreshLog();
}
async function refreshLog() {
  if (!currentPlatform) return;
  try {
    const s = await api(`/api/collect/${currentPlatform}/status`);
    $("#collect-log").textContent = (s.log || []).join("\n") || "（暂无日志）";
    $("#collect-log-title").textContent =
      `· ${currentPlatform} — ${STATUS_TEXT[s.status] || s.status}${s.found ? `（已捕获 ${s.found}）` : ""}`;
    const wrap = $("#qr-img-wrap");
    if (s.qr && s.status === "waiting_login") {
      wrap.innerHTML = `<img src="${s.qr}" alt="二维码"><div class="hint" style="margin-top:8px">请用对应 App 扫码</div>`;
      $("#qr-title").innerHTML = '<span class="pulse">等待扫码…</span>';
    } else if (s.status !== "waiting_login") {
      wrap.innerHTML = '<div class="qr-placeholder">无需扫码</div>';
      $("#qr-title").textContent = "扫码登录";
    }
    if (["done", "error", "stopped"].includes(s.status)) {
      clearInterval(collectTimer);
      collectTimer = null;
      loadCollect();
    }
  } catch { }
}

/* ---------- 导入 ---------- */
async function uploadFiles(kind) {
  const input = $(kind === "orders" ? "#orders-files" : "#bills-files");
  if (!input.files.length) return alert("请先选择文件");
  const fd = new FormData();
  for (const f of input.files) fd.append("files", f);
  if (kind === "bills") fd.append("account", $("#bank-account").value);
  const r = await api(`/api/import/${kind}`, { method: "POST", body: fd });
  alert(r.results.map(x => x.error ? `❌ ${x.filename}: ${x.error}`
    : `✅ ${x.filename} → ${x.platform || x.source}：解析 ${x.rows} 行，新增 ${x.inserted}，重复 ${x.duplicates}`).join("\n"));
  input.value = "";
  loadImports();
}
async function loadImports() {
  const rows = await api("/api/imports");
  $("#imports-table tbody").innerHTML = rows.length ? rows.map(i => `
    <tr><td>${esc(i.imported_at)}</td><td>${esc(i.filename)}</td><td>${i.kind === "order" ? "订单" : "账单"}</td>
    <td>${esc(i.source)}</td><td>${i.rows}</td><td style="color:var(--green)">${i.inserted}</td>
    <td>${i.duplicates}</td></tr>`).join("")
    : '<tr><td colspan="7" class="empty">暂无导入记录</td></tr>';
}

loadOverview();
