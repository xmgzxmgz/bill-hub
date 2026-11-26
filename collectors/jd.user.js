// ==UserScript==
// @name         bill-hub 京东订单采集
// @namespace    billhub
// @version      1.0
// @description  采集京东订单中心全部订单，导出 bill-hub 统一 JSON
// @match        *://order.jd.com/center/list.action*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

// 原理：DOM 解析订单列表页（结构参考 w1zd 京东导出脚本与 Sowevo JDOrderExport），
// 自动遍历时间段+翻页。支付时间用「付款时间」列。
(function () {
  'use strict';
  if (window.__billhub_jd_installed) return;
  window.__billhub_jd_installed = true;

  let orders = [];
  const seen = new Set();

  function text(el) { return el ? el.textContent.trim().replace(/\s+/g, ' ') : ''; }
  const money = (s) => parseFloat(String(s).replace(/[^\d.]/g, '')) || 0;

  function parsePage() {
    document.querySelectorAll('#tpl-20 tbody, .order-tb tbody, tbody[id]').forEach(tb => {
      if (tb.id.includes('parent')) return;
      const orderId = text(tb.querySelector('.number a, .number .txt'));
      if (!orderId || seen.has(orderId)) return;
      seen.add(orderId);
      const time = text(tb.querySelector('.dealtime'));
      const amount = money(text(tb.querySelector('.amount span, .amount')));
      const goods = [...tb.querySelectorAll('.tr-bd:not(.sep-tr-bd)')].map(row =>
        text(row.querySelector('.p-msg a, .p-msg'))).filter(Boolean).join('；');
      orders.push({
        platform: 'jd',
        order_id: orderId,
        shop: text(tb.querySelector('.shop a, .shop-txt')),
        title: goods,
        amount,
        refund_amount: 0,
        status: text(tb.querySelector('.status-text, .trade-status')),
        pay_channel: '',
        pay_time: time,
        order_time: time,
      });
    });
  }

  async function run() {
    // 遍历页面左侧时间段分类（支持多年）
    const periods = document.querySelectorAll('.ordertime-cont .time-list ul li a');
    for (let p = 0; p < periods.length; p++) {
      periods[p].click();
      await new Promise(r => setTimeout(r, 2500));
      let page = 0, lastCount = -1;
      while (page < 100) {
        parsePage();
        if (orders.length === lastCount) {
          const nexts = document.querySelectorAll('.pagin.fr a:not(.current):not(.prev)');
          const next = nexts[nexts.length - 1];
          if (!next || next.classList.contains('next-disabled')) break;
          next.click();
          page++;
          await new Promise(r => setTimeout(r, 2500));
        } else {
          lastCount = orders.length;
          await new Promise(r => setTimeout(r, 1000));
        }
      }
    }
    download();
    alert(`采集完成，共 ${orders.length} 条订单`);
  }

  function download() {
    const blob = new Blob([JSON.stringify(orders, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `orders-jd-${Date.now()}.json`;
    a.click();
  }

  function panel() {
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;right:16px;top:80px;z-index:99999;background:#1e2230;color:#fff;padding:12px;border-radius:10px;font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    div.innerHTML = `
      <div style="margin-bottom:8px"><b>bill-hub 京东采集</b> <span id="bh-jd-count"></span></div>
      <button id="bh-jd-start" style="margin-right:6px">▶ 采集全部订单（各时间段+翻页）</button>
      <button id="bh-jd-dl">⬇ 导出当前页</button>`;
    document.body.appendChild(div);
    div.querySelector('#bh-jd-start').onclick = () => { orders = []; seen.clear(); run(); };
    div.querySelector('#bh-jd-dl').onclick = () => { parsePage(); download(); };
    setInterval(() => {
      const c = document.getElementById('bh-jd-count');
      if (c) c.textContent = `已捕获 ${orders.length} 条`;
    }, 600);
  }

  window.addEventListener('load', panel);
})();
