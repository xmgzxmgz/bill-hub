// ==UserScript==
// @name         bill-hub 拼多多订单采集
// @namespace    billhub
// @version      1.0
// @description  采集拼多多网页版全部买家订单，导出 bill-hub 统一 JSON
// @match        *://mobile.yangkeduo.com/*
// @match        *://mobile.pinduoduo.com/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

// 原理：拦截订单列表接口（list.php / orders 接口）的 XHR 响应，
// 自动翻页抓全量，金额单位「分」自动换算「元」。
(function () {
  'use strict';
  if (window.__billhub_pdd_installed) return;
  window.__billhub_pdd_installed = true;

  let orders = new Map();     // order_sn -> 统一订单
  let capturing = false;

  const STATUS_MAP = { 1: '待付款', 2: '待发货', 3: '已发货', 4: '已完成', 5: '已取消', 0: '未知' };

  function mapOrder(raw) {
    try {
      const goods = (raw.order_goods || []).map(g => g.goods_name).join('；');
      return {
        platform: 'pdd',
        order_id: String(raw.order_sn),
        shop: (raw.mall && raw.mall.mall_name) || '',
        title: goods,
        amount: (raw.order_amount || raw.pay_amount || 0) / 100,
        refund_amount: (raw.refund_amount || 0) / 100,
        status: raw.order_status_prompt || STATUS_MAP[raw.order_status] || String(raw.order_status || ''),
        pay_channel: raw.pay_type_str || (raw.pay_type != null ? String(raw.pay_type) : ''),
        pay_time: raw.pay_time ? new Date(raw.pay_time * 1000).toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-') : '',
        order_time: raw.created_at ? new Date(raw.created_at * 1000).toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-') : '',
      };
    } catch (e) { return null; }
  }

  // 拦截 XHR / fetch
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.addEventListener('load', function () {
      if (!capturing || !/order|list/.test(String(url))) return;
      try {
        const data = JSON.parse(this.responseText);
        const lists = [];
        const walk = (obj) => {
          if (!obj) return;
          if (Array.isArray(obj)) { obj.forEach(walk); return; }
          if (typeof obj === 'object') {
            if (obj.order_sn && (obj.order_amount != null || obj.pay_amount != null)) lists.push(obj);
            Object.values(obj).forEach(walk);
          }
        };
        walk(data.data || data);
        lists.forEach(raw => {
          const o = mapOrder(raw);
          if (o && o.order_id) orders.set(o.order_id + ':' + (o.title || ''), o);
        });
      } catch (e) { /* 非 JSON 响应忽略 */ }
    });
    return origOpen.call(this, method, url, ...rest);
  };

  // 自动滚动加载全部
  async function autoScroll() {
    let lastCount = -1, idle = 0;
    while (idle < 6) {
      window.scrollTo(0, document.body.scrollHeight);
      await new Promise(r => setTimeout(r, 1500));
      if (orders.size === lastCount) idle++; else { idle = 0; lastCount = orders.size; }
    }
  }

  function download() {
    const blob = new Blob([JSON.stringify([...orders.values()], null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `orders-pdd-${Date.now()}.json`;
    a.click();
  }

  function panel() {
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;right:16px;top:80px;z-index:99999;background:#1e2230;color:#fff;padding:12px;border-radius:10px;font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    div.innerHTML = `
      <div style="margin-bottom:8px"><b>bill-hub 采集</b> <span id="bh-pdd-count"></span></div>
      <button id="bh-pdd-start" style="margin-right:6px">▶ 采集全部订单</button>
      <button id="bh-pdd-dl">⬇ 导出 JSON</button>`;
    document.body.appendChild(div);
    div.querySelector('#bh-pdd-start').onclick = async () => {
      capturing = true; orders.clear();
      div.querySelector('#bh-pdd-start').textContent = '⏹ 采集中…（自动滚动）';
      await autoScroll();
      capturing = false;
      div.querySelector('#bh-pdd-start').textContent = '▶ 重新采集';
      alert(`采集完成，共 ${orders.size} 条订单，点「导出 JSON」下载`);
    };
    div.querySelector('#bh-pdd-dl').onclick = download;
    setInterval(() => {
      const c = div.querySelector('#bh-pdd-count');
      if (c) c.textContent = capturing ? `已捕获 ${orders.size} 条` : '';
    }, 500);
  }

  if (document.readyState === 'complete') panel();
  else window.addEventListener('load', panel);
})();
