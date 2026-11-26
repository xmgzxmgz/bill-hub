// ==UserScript==
// @name         bill-hub 美团订单采集
// @namespace    billhub
// @version      1.0
// @description  采集美团网页版订单列表，导出 bill-hub 统一 JSON（首发脚本，接口字段如为空请抓包校准）
// @match        *://www.meituan.com/*
// @match        *://orders.meituan.com/*
// @match        *://h5.waimai.meituan.com/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

// 原理：拦截订单接口 XHR/fetch 响应 + 自动滚动。
// 美团网页版接口字段随端（外卖/到店/闪购）不同，脚本会做宽松探测：
// 凡响应里带 orderNo/id + 金额字段的记录都尝试映射，缺失字段留空。
(function () {
  'use strict';
  if (window.__billhub_mt_installed) return;
  window.__billhub_mt_installed = true;

  let orders = new Map();
  let capturing = false;

  const pick = (obj, keys) => { for (const k of keys) if (obj[k] != null && obj[k] !== '') return obj[k]; return ''; };

  function tryMap(obj) {
    const oid = pick(obj, ['orderNo', 'orderId', 'order_id', 'orderIdView', 'orderNoView']);
    const amountRaw = pick(obj, ['payAmount', 'totalAmount', 'orderAmount', 'amount', 'actualAmount']);
    if (!/^\d{6,}$/.test(String(oid)) || amountRaw === '') return null;
    const amount = Number(String(amountRaw).replace(/[^\d.]/g, ''));
    if (!amount || amount <= 0) return null;
    const ts = pick(obj, ['payTime', 'payTimestamp', 'ctime', 'createTime', 'orderTime']);
    let time = '';
    if (/^\d{10,13}$/.test(String(ts))) {
      const n = Number(ts) > 1e12 ? Number(ts) : Number(ts) * 1000;
      time = new Date(n).toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-');
    } else if (ts) {
      time = String(ts);
    }
    return {
      platform: 'meituan',
      order_id: String(oid),
      shop: pick(obj, ['shopName', 'storeName', 'merchantName', 'brandName']),
      title: pick(obj, ['orderDetailText', 'goodsDesc', 'title', 'desc']) || '美团订单',
      amount,
      refund_amount: Number(pick(obj, ['refundAmount', 'refund'])) || 0,
      status: pick(obj, ['statusDesc', 'statusText', 'orderStatusText', 'status']),
      pay_channel: pick(obj, ['payTypeName', 'payType', 'payChannel']),
      pay_time: time,
      order_time: time,
    };
  }

  function onResponse(text) {
    let data;
    try { data = JSON.parse(text); } catch { return; }
    const found = [];
    const walk = (o, depth) => {
      if (!o || depth > 8) return;
      if (Array.isArray(o)) { o.forEach(x => walk(x, depth + 1)); return; }
      if (typeof o === 'object') {
        const m = tryMap(o);
        if (m) found.push(m);
        Object.values(o).forEach(x => walk(x, depth + 1));
      }
    };
    walk(data, 0);
    found.forEach(o => orders.set(o.order_id, o));
  }

  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.addEventListener('load', function () {
      if (capturing && /order|list/i.test(String(url))) onResponse(this.responseText);
    });
    return origOpen.call(this, method, url, ...rest);
  };
  const origFetch = window.fetch;
  window.fetch = async (...args) => {
    const res = await origFetch(...args);
    if (capturing && /order|list/i.test(String(args[0]))) {
      try { onResponse(await res.clone().text()); } catch { }
    }
    return res;
  };

  async function autoScroll() {
    let lastCount = -1, idle = 0;
    while (idle < 8) {
      window.scrollTo(0, document.body.scrollHeight);
      await new Promise(r => setTimeout(r, 1500));
      if (orders.size === lastCount) idle++; else { idle = 0; lastCount = orders.size; }
    }
  }

  function download() {
    const blob = new Blob([JSON.stringify([...orders.values()], null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `orders-meituan-${Date.now()}.json`;
    a.click();
  }

  function panel() {
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;right:16px;top:80px;z-index:99999;background:#1e2230;color:#fff;padding:12px;border-radius:10px;font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    div.innerHTML = `
      <div style="margin-bottom:8px"><b>bill-hub 美团采集</b> <span id="bh-mt-count"></span></div>
      <button id="bh-mt-start" style="margin-right:6px">▶ 打开捕获后滚动页面</button>
      <button id="bh-mt-dl">⬇ 导出 JSON</button>
      <div style="color:#ffd66b;font-size:11px;margin-top:6px">提示：先点捕获，再手动翻订单页/滚动加载</div>`;
    document.body.appendChild(div);
    div.querySelector('#bh-mt-start').onclick = async () => {
      capturing = true; orders.clear();
      div.querySelector('#bh-mt-start').textContent = '⏹ 捕获中…滚动加载订单';
      await autoScroll();
      alert(`捕获 ${orders.size} 条，点「导出 JSON」下载；若为 0 条说明接口字段需校准，请把 DevTools 订单接口响应发我`);
    };
    div.querySelector('#bh-mt-dl').onclick = download;
    setInterval(() => {
      const c = document.getElementById('bh-mt-count');
      if (c) c.textContent = `已捕获 ${orders.size} 条`;
    }, 500);
  }

  window.addEventListener('load', panel);
})();
