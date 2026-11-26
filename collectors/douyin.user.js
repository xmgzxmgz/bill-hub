// ==UserScript==
// @name         bill-hub 抖音商城订单采集
// @namespace    billhub
// @version      1.0
// @description  采集抖音商城网页版订单列表，导出 bill-hub 统一 JSON（首发脚本，接口字段如为空请抓包校准）
// @match        *://buyin.jinritemai.com/*
// @match        *://www.douyin.com/order/*
// @match        *://mall.douyin.com/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

// 原理：拦截订单接口 XHR/fetch 响应 + 自动滚动。
// 抖音商城接口字段宽泛，脚本做宽松探测：order_id + 金额字段即可映射。
(function () {
  'use strict';
  if (window.__billhub_dy_installed) return;
  window.__billhub_dy_installed = true;

  let orders = new Map();
  let capturing = false;

  const pick = (obj, keys) => { for (const k of keys) if (obj[k] != null && obj[k] !== '') return obj[k]; return ''; };

  function tryMap(obj) {
    const oid = pick(obj, ['order_id', 'orderId', 'orderNo', 'bizOrderId']);
    const amountRaw = pick(obj, ['pay_amount', 'payAmount', 'order_amount', 'amount', 'payMoney']);
    if (!/^\d{6,}$/.test(String(oid)) || amountRaw === '') return null;
    const amount = Number(String(amountRaw).replace(/[^\d.]/g, ''));
    // 抖音接口金额常为「分」，>5000 视为分并换算
    let yuan = amount;
    if (amount > 5000 && amount % 100 === 0) yuan = amount / 100;
    const ts = pick(obj, ['pay_time', 'payTime', 'create_time', 'createTime', 'paid_at']);
    let time = '';
    if (/^\d{10,13}$/.test(String(ts))) {
      const n = Number(ts) > 1e12 ? Number(ts) : Number(ts) * 1000;
      time = new Date(n).toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-');
    } else if (ts) {
      time = String(ts);
    }
    const items = Array.isArray(obj.order_item_list || obj.items)
      ? (obj.order_item_list || obj.items).map(i => pick(i, ['title', 'name', 'product_name'])).filter(Boolean).join('；') : '';
    return {
      platform: 'douyin',
      order_id: String(oid),
      shop: pick(obj, ['shop_name', 'shopName', 'merchant_name']),
      title: items || pick(obj, ['title', 'product_title']) || '抖音订单',
      amount: yuan,
      refund_amount: Number(pick(obj, ['refund_amount', 'refundAmount'])) || 0,
      status: pick(obj, ['status_desc', 'statusDesc', 'order_status_text', 'status']),
      pay_channel: pick(obj, ['pay_type_desc', 'payChannel', 'pay_type']),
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
    a.download = `orders-douyin-${Date.now()}.json`;
    a.click();
  }

  function panel() {
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;right:16px;top:80px;z-index:99999;background:#1e2230;color:#fff;padding:12px;border-radius:10px;font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    div.innerHTML = `
      <div style="margin-bottom:8px"><b>bill-hub 抖音采集</b> <span id="bh-dy-count"></span></div>
      <button id="bh-dy-start" style="margin-right:6px">▶ 打开捕获后滚动页面</button>
      <button id="bh-dy-dl">⬇ 导出 JSON</button>
      <div style="color:#9aa0ff;font-size:11px;margin-top:6px">提示：先点捕获，再手动翻订单页/滚动加载</div>`;
    document.body.appendChild(div);
    div.querySelector('#bh-dy-start').onclick = async () => {
      capturing = true; orders.clear();
      div.querySelector('#bh-dy-start').textContent = '⏹ 捕获中…滚动加载订单';
      await autoScroll();
      alert(`捕获 ${orders.size} 条，点「导出 JSON」下载；若为 0 条说明接口字段需校准，请把 DevTools 订单接口响应发我`);
    };
    div.querySelector('#bh-dy-dl').onclick = download;
    setInterval(() => {
      const c = document.getElementById('bh-dy-count');
      if (c) c.textContent = `已捕获 ${orders.size} 条`;
    }, 500);
  }

  window.addEventListener('load', panel);
})();
