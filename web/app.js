/* bill-hub · 前端逻辑 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const fmt = (n) => n == null ? "-" : Number(n).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const int = (n) => n == null ? "-" : Number(n).toLocaleString("zh-CN");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const PLATFORMS = ["pdd", "taobao", "tmall", "jd", "meituan", "douyin", "other"];
const SRC = { wechat: "微信", alipay: "支付宝", bank: "银行卡", unionpay: "云闪付", dcep: "数字人民币" };
const CLS = { done: "成交", refunded: "退款", cancelled: "取消", pending: "进行中" };
const CSTAT = { idle: "待启动", launching: "启动中", waiting_login: "等待扫码", collecting: "采集中", done: "完成", error: "出错", stopped: "已停止" };
const charts = {};
let palette = {};

/* ---------- 主题 ---------- */
function applyTheme(t, reload = false) {
  document.documentElement.dataset.theme = t;
  localStorage.setItem("bh-theme", t);
  palette = t === "dark"
    ? { text: "#b6bdcf", muted: "#8b93a7", grid: "#232a38", series: ["#7c83ff", "#34d399", "#fbbf24", "#f87171", "#a78bfa", "#38bdf8", "#fb923c", "#a3e635", "#f472b6", "#94a3b8"] }
    : { text: "#475467", muted: "#667085", grid: "#eef0f4", series: ["#4f46e5", "#059669", "#d97706", "#dc2626", "#7c3aed", "#0284c7", "#ea580c", "#65a30d", "#db2777", "#64748b"] };
  Object.values(charts).forEach(c => c.dispose());
  Object.keys(charts).forEach(k => delete charts[k]);
  if (reload) {
    const active = document.querySelector(".nav.active")?.dataset.page || "overview";
    loaders[active]?.();
  }
}
$("#theme-toggle").onclick = () => {
  document.documentElement.classList.add("theme-anim");
  applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true);
  setTimeout(() => document.documentElement.classList.remove("theme-anim"), 320);
};

/* ---------- 路由 ---------- */
const loaders = { overview: loadOverview, analytics: loadAnalytics, orders: loadOrders,
  bills: loadBills, matches: loadMatches, discrepancies: loadDisc, collect: loadCollect, import: loadImports };
$$(".nav").forEach(el => el.onclick = () => {
  $$(".nav").forEach(e => e.classList.remove("active"));
  $$(".page").forEach(e => e.classList.remove("active"));
  el.classList.add("active");
  $("#page-" + el.dataset.page).classList.add("active");
  loaders[el.dataset.page]?.();
});

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(e.detail || r.statusText);
  }
  return r.json();
}
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(t._tm);
  t._tm = setTimeout(() => t.classList.remove("show"), 2400);
}
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/* 数字滚动 */
function countUp(el, target, prefix = "", digits = 2, suffix = "") {
  const render = (v) => prefix + Number(v).toLocaleString("zh-CN",
    { minimumFractionDigits: digits, maximumFractionDigits: digits }) + suffix;
  if (!el) return;
  if (reduceMotion()) { el.textContent = render(target); return; }
  const dur = 620, t0 = performance.now(), from = 0;
  (function tick(now) {
    const p = Math.min(1, (now - t0) / dur);
    const v = from + (target - from) * (1 - Math.pow(1 - p, 3));
    el.textContent = render(v);
    if (p < 1) requestAnimationFrame(tick);
  })(t0);
}
/* 骨架行 */
function skeleton(cols, rows = 5) {
  return Array.from({ length: rows }, () =>
    `<tr class="skeleton-row">${Array.from({ length: cols }, () => `<td><div class="skeleton"></div></td>`).join("")}</tr>`).join("");
}
function showSkeleton(tableSel, cols) {
  let tb = document.querySelector(tableSel + " tbody");
  if (!tb) tb = document.querySelector(tableSel);
  if (tb && tb.tagName === "TBODY") tb.innerHTML = skeleton(cols);
}
function exportCsv(kind) { window.open(`/api/export/${kind}`, "_blank"); }

/* 分段控件 */
function bindSeg(sel, onChange) {
  $$(sel + " button").forEach(b => b.onclick = () => {
    $$(sel + " button").forEach(x => x.classList.remove("on"));
    b.classList.add("on");
    onChange?.(b.dataset.v);
  });
}
const segVal = (sel) => $(sel + " button.on")?.dataset.v ?? "";

/* ECharts */
function chart(id, opt) {
  if (!window.echarts) return;
  if (!charts[id]) charts[id] = echarts.init(document.getElementById(id));
  charts[id].setOption({
    textStyle: { fontFamily: "inherit", color: palette.text },
    tooltip: { backgroundColor: "rgba(20,24,34,.94)", borderWidth: 0, textStyle: { color: "#fff", fontSize: 12 } },
    ...opt,
  }, true);
}
const axisCommon = () => ({
  axisLine: { show: false }, axisTick: { show: false },
  axisLabel: { color: palette.muted, fontSize: 11 },
  splitLine: { lineStyle: { color: palette.grid } },
});

/* ---------- 总览 ---------- */
async function loadOverview() {
  const [s, a] = await Promise.all([api("/api/summary"), api("/api/analytics").catch(() => null)]);
  const matched = Object.entries(s.match_stats).filter(([k]) => k !== "refund").reduce((x, [, v]) => x + v, 0);
  const coverage = s.done_count + s.refunded_count > 0
    ? (matched / (s.done_count + s.refunded_count) * 100).toFixed(0) : 0;
  $("#ov-kpis").innerHTML = `
    <div class="kpi ok"><div class="k-label"><span class="dot"></span>有效消费</div>
      <div class="k-value" id="k-consume">¥0.00</div>
      <div class="k-meta">${int(s.done_count)} 笔成交订单</div></div>
    <div class="kpi warn"><div class="k-label"><span class="dot"></span>退款</div>
      <div class="k-value" id="k-refund">¥0.00</div>
      <div class="k-meta">${int(s.refunded_count)} 笔 · 取消 ${int(s.cancelled_count)} 笔</div></div>
    <div class="kpi"><div class="k-label"><span class="dot"></span>账单支出</div>
      <div class="k-value" id="k-bills">¥0.00</div>
      <div class="k-meta">${int(s.bills_total)} 笔流水</div></div>
    <div class="kpi"><div class="k-label"><span class="dot"></span>匹配覆盖</div>
      <div class="k-value" id="k-cover">0%</div>
      <div class="k-meta">已匹配 ${int(matched)} 笔 · 退款匹配 ${int(s.match_stats.refund || 0)}</div></div>`;
  countUp($("#k-consume"), s.order_total_amount, "¥");
  countUp($("#k-refund"), s.refunded_amount, "¥");
  countUp($("#k-bills"), s.bill_expense_total, "¥");
  countUp($("#k-cover"), Number(coverage), "", 0, "%");

  if (a) { renderTrend("ov-trend", a.trend); }
  chart("ov-platform", {
    tooltip: { trigger: "item", formatter: p => `${p.name}<br/>¥${fmt(p.value)} · ${p.percent}%` },
    legend: { bottom: 0, icon: "circle", itemWidth: 7, itemHeight: 7, textStyle: { color: palette.muted, fontSize: 11 } },
    series: [{ type: "pie", radius: ["52%", "74%"], center: ["50%", "44%"],
      itemStyle: { borderColor: "transparent", borderWidth: 2 },
      label: { show: false },
      data: s.by_platform.map(p => ({ name: p.platform, value: p.total })),
      color: palette.series }],
  });
  const ms = s.match_stats;
  const levels = ["L1 精确", "L2 时间窗", "L3 待复核", "退款匹配"];
  const values = [ms.L1 || 0, ms.L2 || 0, ms.L3 || 0, ms.refund || 0];
  const colors = [palette.series[0], palette.series[1], palette.series[2], palette.series[4]];
  chart("ov-match", {
    grid: { left: 90, right: 50, top: 10, bottom: 20 },
    xAxis: { type: "value", ...axisCommon() },
    yAxis: { type: "category", data: [...levels].reverse(),
      ...axisCommon(), splitLine: { show: false } },
    series: [{ type: "bar", barWidth: 14,
      data: values.map((v, i) => ({ value: v, itemStyle: { color: colors[i], borderRadius: [0, 4, 4, 0] } })).reverse(),
      label: { show: true, position: "right", color: palette.text, fontSize: 11 } }],
  });
}

function renderTrend(id, trend) {
  chart(id, {
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, icon: "roundRect", itemWidth: 10, itemHeight: 4, textStyle: { color: palette.muted, fontSize: 11 } },
    grid: { left: 56, right: 16, top: 34, bottom: 24 },
    xAxis: { type: "category", data: trend.map(t => t.month.slice(2)), ...axisCommon(), splitLine: { show: false } },
    yAxis: { type: "value", ...axisCommon() },
    series: [
      { name: "有效消费", type: "bar", data: trend.map(t => t.spend), barMaxWidth: 22,
        itemStyle: { color: palette.series[0], borderRadius: [3, 3, 0, 0] } },
      { name: "退款", type: "line", data: trend.map(t => t.refund), smooth: true, symbolSize: 4,
        lineStyle: { width: 1.5, color: palette.series[2] }, itemStyle: { color: palette.series[2] } },
    ],
  });
}

/* ---------- 消费分析 ---------- */
async function loadAnalytics() {
  const a = await api("/api/analytics");
  $("#an-summary").textContent = a.summary;
  renderTrend("an-trend", a.trend);
  chart("an-cats", {
    tooltip: { trigger: "item", formatter: p => `${p.name}<br/>¥${fmt(p.value)} · ${p.percent}%` },
    legend: { type: "scroll", bottom: 0, icon: "circle", itemWidth: 7, itemHeight: 7, textStyle: { color: palette.muted, fontSize: 11 } },
    series: [{ type: "pie", radius: ["46%", "68%"], center: ["50%", "44%"],
      itemStyle: { borderColor: "transparent", borderWidth: 2 }, label: { show: false },
      data: a.categories.map(c => ({ name: c.category, value: c.amount })), color: palette.series }],
  });
  const total = a.categories.reduce((x, c) => x + c.amount, 0) || 1;
  $("#an-cat-body").innerHTML = a.categories.map(c => `
    <tr><td>${esc(c.category)}</td><td class="r">${int(c.count)}</td><td class="r">¥${fmt(c.amount)}</td>
    <td class="r">${(c.amount / total * 100).toFixed(1)}%</td></tr>`).join("") ||
    '<tr><td colspan="4" class="empty">暂无数据</td></tr>';
  $("#an-shop-body").innerHTML = a.top_shops.map(s => `
    <tr><td class="wrap">${esc(s.shop)}</td><td class="r">${int(s.count)}</td><td class="r">¥${fmt(s.amount)}</td></tr>`).join("") ||
    '<tr><td colspan="3" class="empty">暂无数据</td></tr>';
}

/* ---------- 订单 ---------- */
bindSeg("#order-status-seg", loadOrders);
async function loadOrders() {
  if (!document.querySelector("#page-orders").classList.contains("active")
      && !document.querySelector("#page-orders").dataset.loaded) return;
  showSkeleton('#orders-table', 8);
  const ps = $("#order-platform");
  if (ps.options.length <= 1) ps.innerHTML = '<option value="">全部平台</option>' +
    PLATFORMS.map(p => `<option value="${p}">${p}</option>`).join("");
  const cs = $("#order-category");
  if (cs.options.length <= 1) {
    const a = await api("/api/analytics").catch(() => null);
    if (a) cs.innerHTML = '<option value="">全部品类</option>' +
      a.categories.map(c => `<option value="${c.category}">${c.category}</option>`).join("");
  }
  const q = new URLSearchParams({
    platform: ps.value, keyword: $("#order-keyword").value, category: cs.value,
    status_class: segVal("#order-status-seg"), date_from: $("#order-from").value, date_to: $("#order-to").value,
  });
  const rows = await api(`/api/orders?${q}`);
  $("#page-orders").dataset.loaded = "1";
  $("#orders-table tbody").innerHTML = rows.length ? rows.map(o => `
    <tr class="row-${o.status_class}">
      <td><span class="tag ${o.platform}">${o.platform}</span></td>
      <td>${esc((o.pay_time || "").slice(0, 16))}</td>
      <td class="wrap" title="${esc(o.title)}">${esc(o.title)}</td>
      <td class="wrap">${esc(o.shop)}</td>
      <td><span class="tag">${esc(o.category || "-")}</span></td>
      <td class="r">¥${fmt(o.amount)}</td>
      <td class="r">${o.refund_amount ? "¥" + fmt(o.refund_amount) : "-"}</td>
      <td><span class="tag ${o.status_class}">${esc(o.status || CLS[o.status_class])}</span></td>
    </tr>`).join("") : '<tr><td colspan="8" class="empty">该条件下没有订单</td></tr>';
  const total = rows.reduce((x, o) => x + (o.status_class === "done" ? (o.amount || 0) : 0), 0);
  $("#orders-stat").textContent = rows.length ? `${int(rows.length)} 单 · 成交合计 ¥${fmt(total)}` : "";
}

/* ---------- 账单 ---------- */
async function loadBills() {
  showSkeleton('#bills-table', 7);
  const q = new URLSearchParams({ source: $("#bill-source").value, direction: $("#bill-direction").value,
    keyword: $("#bill-keyword").value, date_from: $("#bill-from").value, date_to: $("#bill-to").value });
  const rows = await api(`/api/bills?${q}`);
  $("#bills-table tbody").innerHTML = rows.length ? rows.map(b => `
    <tr><td><span class="tag">${SRC[b.source] || b.source}</span></td>
      <td>${esc(b.tx_time)}</td>
      <td style="color:${b.direction === "income" ? "var(--ok)" : "var(--text-2)"}">${b.direction === "income" ? "收入" : "支出"}</td>
      <td class="r">¥${fmt(b.amount)}</td>
      <td class="wrap">${esc(b.counterparty)}</td>
      <td class="wrap">${esc(b.goods)}</td>
      <td style="color:var(--muted)">${esc(b.tx_id)}</td></tr>`).join("")
    : '<tr><td colspan="7" class="empty">暂无账单</td></tr>';
  const exp = rows.filter(b => b.direction === "expense").reduce((x, b) => x + b.amount, 0);
  $("#bills-stat").textContent = rows.length ? `${int(rows.length)} 笔 · 支出合计 ¥${fmt(exp)}` : "";
}

/* ---------- 匹配 ---------- */
bindSeg("#match-level-seg", () => loadMatches());
async function runMatch() {
  $("#match-run-result").textContent = "匹配中…";
  const r = await api("/api/match/run", { method: "POST" });
  $("#match-run-result").textContent =
    `订单 ${r.orders_total} · 账单 ${r.bills_total} → L1 ${r.l1} / L2 ${r.l2} / 待复核 ${r.l3} / 退款 ${r.refund_matched}，未匹配订单 ${r.unmatched_orders}、账单 ${r.unmatched_bills}`;
  toast("匹配完成");
  loadMatches();
}
async function loadMatches() {
  showSkeleton('#matches-table', 10);
  const level = segVal("#match-level-seg");
  const rows = await api(`/api/matches?level=${level}`);
  $("#matches-table tbody").innerHTML = rows.length ? rows.map(m => `
    <tr>
      <td><span class="tag ${m.level}">${m.level === "refund" ? "退款" : m.level === "manual" ? "人工" : m.level}</span></td>
      <td class="r">${(m.score * 100).toFixed(0)}%</td>
      <td><span class="tag ${m.platform}">${m.platform}</span> <span style="color:var(--muted)">${esc(m.order_id.slice(-8))}</span></td>
      <td class="wrap" title="${esc(m.order_title)}">${esc(m.order_title)}</td>
      <td class="r">¥${fmt(m.order_amount)}</td>
      <td>${SRC[m.source] || m.source}</td>
      <td>${esc((m.tx_time || "").slice(0, 16))}</td>
      <td class="r">¥${fmt(m.bill_amount)}</td>
      <td class="wrap" style="color:var(--muted)">${esc(m.note)}</td>
      <td style="text-align:right"><button class="btn ghost sm" onclick="unmatch(${m.match_id},'${m.level}')">解除</button></td>
    </tr>`).join("") : '<tr><td colspan="10" class="empty">暂无匹配结果，点「重新匹配」</td></tr>';
}
async function unmatch(id, level) {
  await api(level === "manual" ? `/api/matches/manual/${id}` : `/api/matches/${id}/reject`, { method: level === "manual" ? "DELETE" : "POST" });
  toast("已解除");
  loadMatches();
}

/* ---------- 差异清单 + 手动关联 ---------- */
let discState = { orders: [], bills: [] };
bindSeg("#disc-seg", (v) => {
  $("#disc-orders-wrap").style.display = v === "orders" ? "" : "none";
  $("#disc-bills-wrap").style.display = v === "bills" ? "" : "none";
});
async function loadDisc() {
  showSkeleton('#disc-orders-table', 6);
  showSkeleton('#disc-bills-table', 6);
  const d = await api("/api/discrepancies");
  discState = d;
  $("#disc-orders-table tbody").innerHTML = d.unmatched_orders.length ? d.unmatched_orders.map(o => `
    <tr><td><span class="tag ${o.platform}">${o.platform}</span></td>
      <td>${esc(o.order_id)}</td><td class="wrap" title="${esc(o.title)}">${esc(o.title)}</td>
      <td class="r">¥${fmt(o.amount)}</td><td>${esc((o.pay_time || "").slice(0, 16))}</td>
      <td style="text-align:right"><button class="btn ghost sm" onclick="openMatch(${o.id},'order')">关联账单</button></td></tr>`).join("")
    : '<tr><td colspan="6" class="empty">所有订单都匹配到了账单</td></tr>';
  $("#disc-bills-table tbody").innerHTML = d.unmatched_bills.length ? d.unmatched_bills.map(b => `
    <tr><td><span class="tag">${SRC[b.source] || b.source}</span></td>
      <td>${esc(b.tx_time)}</td><td class="r">¥${fmt(b.amount)}</td>
      <td class="wrap">${esc(b.counterparty)}</td><td class="wrap">${esc(b.goods)}</td>
      <td style="text-align:right"><button class="btn ghost sm" onclick="openMatch(${b.id},'bill')">关联订单</button></td></tr>`).join("")
    : '<tr><td colspan="6" class="empty">所有支出都匹配到了订单</td></tr>';
}

function openMatch(id, side) {
  const modal = $("#modal");
  modal.style.display = "grid";
  const src = side === "order" ? discState.unmatched_orders.find(o => o.id === id)
    : discState.unmatched_bills.find(b => b.id === id);
  const cands = (side === "order" ? discState.unmatched_bills : discState.unmatched_orders)
    .map(c => ({ ...c, amt: c.amount, t: c.pay_time || c.tx_time || "" }))
    .sort((a, b) => Math.abs(a.amt - src.amount) - Math.abs(b.amt - src.amount))
    .slice(0, 30);
  $("#modal-title").textContent = side === "order" ? "为订单选择对应账单" : "为账单选择对应订单";
  $("#modal-sub").textContent = side === "order"
    ? `订单 ${src.order_id} · ¥${fmt(src.amount)} · ${src.title || ""}`
    : `账单 ¥${fmt(src.amount)} · ${src.counterparty || ""} · ${src.tx_time}`;
  $("#modal-list").innerHTML = cands.length ? cands.map(c => `
    <div class="mrow" onclick="doManual(${side === "order" ? src.id : c.id},${side === "order" ? c.id : src.id})">
      <div class="m-main">
        <span class="m-title">${esc(side === "order" ? `${SRC[c.source] || c.source} · ${c.counterparty || ""} ${c.goods || ""}` : `${c.order_id} · ${c.title || ""}`)}</span>
        <span class="m-meta">${esc((side === "order" ? c.tx_time : c.pay_time) || "")}</span>
      </div>
      <div style="text-align:right">
        <div style="font-variant-numeric:tabular-nums">¥${fmt(c.amt)}</div>
        <div class="m-meta">差 ¥${fmt(Math.abs(c.amt - src.amount))}</div>
      </div>
    </div>`).join("") : '<div class="empty">对方列表为空</div>';
}
function closeModal() { $("#modal").style.display = "none"; }
async function doManual(orderId, billId) {
  try {
    await api(`/api/matches/manual?order_row_id=${orderId}&bill_row_id=${billId}`, { method: "POST" });
    closeModal(); toast("已关联"); loadDisc();
  } catch (e) { toast(e.message); }
}
$("#modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };

/* ---------- 采集中心 ---------- */
let currentPlatform = null, collectTimer = null;
const CP = [
  ["pdd", "拼多多", "短信验证码登录（首次弹窗）", "已实测"],
  ["taobao", "淘宝", "扫码登录", "—"],
  ["jd", "京东", "扫码登录", "—"],
  ["meituan", "美团", "扫码登录", "实验性"],
  ["douyin", "抖音商城", "扫码登录", "实验性"],
];
async function loadCollect() {
  const st = await api("/api/collect/status").catch(() => ({}));
  $("#collect-cards").innerHTML = CP.map(([p, name, login, note]) => {
    const s = st[p] || { status: "idle", found: 0 };
    const running = ["launching", "waiting_login", "collecting"].includes(s.status);
    return `<div class="kpi collect-card">
      <div class="k-label"><span class="tag ${p}">${name}</span><span style="margin-left:auto;color:${running ? "var(--accent)" : "var(--muted)"}">${CSTAT[s.status] || s.status}</span></div>
      <div class="k-value" style="font-size:14px">${s.found ? `已捕获 ${int(s.found)} 条` : login}</div>
      <div class="k-meta">${note}</div>
      <div class="acts">
        <button class="btn primary sm" onclick="collectStart('${p}')">开始采集</button>
        <button class="btn ghost sm" onclick="showLog('${p}')">日志</button>
      </div></div>`;
  }).join("");
  if (currentPlatform) refreshLog();
}
async function collectStart(p) {
  try {
    await api(`/api/collect/${p}/start`, { method: "POST" });
    showLog(p); toast("任务已启动");
  } catch (e) { toast("启动失败：" + e.message); }
}
async function collectStop(p) { await api(`/api/collect/${p}/stop`, { method: "POST" }); refreshLog(); }
function showLog(p) {
  currentPlatform = p;
  $("#collect-detail").style.display = "";
  clearInterval(collectTimer);
  collectTimer = setInterval(refreshLog, 2000);
  refreshLog();
}
async function refreshLog() {
  if (!currentPlatform) return;
  try {
    const s = await api(`/api/collect/${currentPlatform}/status`);
    $("#collect-log").textContent = (s.log || []).join("\n") || "（暂无日志）";
    $("#collect-log-title").textContent = `${currentPlatform} · ${CSTAT[s.status] || s.status}${s.found ? ` · ${s.found} 条` : ""}`;
    const wrap = $("#qr-img-wrap");
    if (s.qr && s.status === "waiting_login") {
      wrap.innerHTML = `<img src="${s.qr}" alt="登录二维码"><p class="hint" style="margin-top:8px">用手机 App 扫码</p>`;
      $("#qr-title").textContent = "扫码登录中";
    } else if (["done", "error", "stopped", "collecting"].includes(s.status)) {
      wrap.innerHTML = `<div class="qr-placeholder">${s.status === "collecting" ? "已登录，采集中" : "任务已结束"}</div>`;
      $("#qr-title").textContent = "扫码登录";
    }
    if (["done", "error", "stopped"].includes(s.status)) {
      clearInterval(collectTimer); collectTimer = null; loadCollect();
    }
  } catch { }
}

/* ---------- 导入 ---------- */
["orders", "bills"].forEach(kind => {
  const drop = $(`#drop-${kind}`);
  const input = $(`#${kind}-files`);
  drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", e => {
    e.preventDefault(); drop.classList.remove("over");
    input.files = e.dataTransfer.files;
    drop.querySelector(".drop-txt").textContent = [...e.dataTransfer.files].map(f => f.name).join("、").slice(0, 60);
  });
  input.addEventListener("change", () => {
    if (input.files.length) drop.querySelector(".drop-txt").textContent = [...input.files].map(f => f.name).join("、").slice(0, 60);
  });
});
async function uploadFiles(kind) {
  const input = $(`#${kind}-files`);
  if (!input.files.length) return toast("请先选择文件");
  const fd = new FormData();
  for (const f of input.files) fd.append("files", f);
  if (kind === "bills") fd.append("account", $("#bank-account").value);
  const r = await api(`/api/import/${kind}`, { method: "POST", body: fd });
  toast(r.results.map(x => x.error ? `${x.filename}: ${x.error}`
    : `${x.filename} → 解析 ${x.rows} 行 / 新增 ${x.inserted} / 重复 ${x.duplicates}`).join("；"));
  input.value = "";
  loadImports();
}
async function loadImports() {
  showSkeleton('#imports-body', 7);
  const rows = await api("/api/imports");
  $("#imports-body").innerHTML = rows.length ? rows.map(i => `
    <tr><td>${esc(i.imported_at)}</td><td>${esc(i.filename)}</td>
    <td><span class="tag">${i.kind === "order" ? "订单" : "账单"}</span></td>
    <td>${SRC[i.source] || esc(i.source)}</td>
    <td class="r">${i.rows}</td><td class="r" style="color:var(--ok)">${i.inserted}</td>
    <td class="r">${i.duplicates}</td></tr>`).join("")
    : '<tr><td colspan="7" class="empty">暂无导入记录</td></tr>';
}

applyTheme(localStorage.getItem("bh-theme") || "light");
loadOverview();
