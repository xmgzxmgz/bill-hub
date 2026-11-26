// ==UserScript==
// @name         bill-hub 淘宝/天猫订单采集
// @namespace    billhub
// @version      1.0
// @description  采集淘宝「已买到的宝贝」全部订单，导出 bill-hub 统一 JSON
// @match        *://buyer.taobao.com/*
// @match        *://buyer.tmall.com/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

// 原理：DOM 解析订单列表页（结构参考 HKmario852/Taobao-Order-Export 开源扩展），
// 自动点「下一页」直到末尾。若遇滑块验证，手动完成后点继续。
(function () {
  'use strict';
  if (window.__billhub_tb_installed) return;
  window.__billhub_tb_installed = true;

  let orders = [];
  const seen = new Set();

  function text(el) { return el ? el.textContent.trim().replace(/\s+/g, ' ') : ''; }

  function parsePage() {
    // 淘宝订单列表：每个订单一个 container（PC 版 class 可能随改版变化）
    document.querySelectorAll('[class*="order"]').forEach(node => {
      const idEl = node.querySelector('[class*="orderId"], [data-id], a[href*="order_detail"]');
      let orderId = idEl ? (idEl.getAttribute('data-id') || idEl.textContent.match(/\d{10,}/)?.[0] || '') : '';
      const linkMatch = (node.innerHTML.match(/orderId=(\d{10,})/) || node.innerHTML.match(/bizOrderId=(\d{10,})/) || []);
      orderId = orderId.match(/\d{10,}/)?.[0] || linkMatch[1] || '';
      if (!orderId || seen.has(orderId)) return;
      const amountText = text(node.querySelector('[class*="amount"], [class*="price"]'));
      const amount = parseFloat(amountText.replace(/[^\d.]/g, '')) || null;
      const timeText = text(node.querySelector('[class*="time"], [class*="date"]'));
      seen.add(orderId);
      orders.push({
        platform: location.host.includes('tmall') ? 'tmall' : 'taobao',
        order_id: orderId,
        shop: text(node.querySelector('[class*="shop"], [class*="seller"]')),
        title: text(node.querySelector('[class*="title"], [class*="item-name"]')),
        amount: amount || 0,
        refund_amount: 0,
        status: text(node.querySelector('[class*="status"]')),
        pay_channel: '',
        pay_time: /\d{4}-\d{2}-\d{2}/.test(timeText) ? timeText.match(/\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]?\d{0,2}:?\d{0,2}:?\d{0,2}/)?.[0] : '',
        order_time: '',
      });
    });
  }

  async function run() {
    let lastCount = -1, pages = 0;
    while (pages < 200) {
      parsePage();
      if (orders.size === lastCount) {
        const next = document.querySelector('.next a, [class*="next"], a[title="下一页"]');
        if (!next || next.disabled || next.classList.contains('disable')) break;
        next.click();
        pages++;
        await new Promise(r => setTimeout(r, 3000));
      } else {
        lastCount = orders.size;
        await new Promise(r => setTimeout(r, 1200));
      }
    }
    download();
  }

  function download() {
    const blob = new Blob([JSON.stringify(orders, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `orders-taobao-${Date.now()}.json`;
    a.click();
  }

  function panel() {
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;right:16px;top:80px;z-index:99999;background:#1e2230;color:#fff;padding:12px;border-radius:10px;font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    div.innerHTML = `
      <div style="margin-bottom:8px"><b>bill-hub 淘宝采集</b> <span id="bh-tb-count"></span></div>
      <button id="bh-tb-start" style="margin-right:6px">▶ 采集全部订单</button>
      <button id="bh-tb-dl">⬇ 导出当前页</button>`;
    document.body.appendChild(div);
    div.querySelector('#bh-tb-start').onclick = () => { orders = []; seen.clear(); run(); };
    div.querySelector('#bh-tb-dl').onclick = () => { parsePage(); download(); };
    setInterval(() => {
      const c = document.getElementById('bh-tb-count');
      if (c) c.textContent = `已捕获 ${orders.length} 条`;
    }, 600);
  }

  window.addEventListener('load', panel);
})();
