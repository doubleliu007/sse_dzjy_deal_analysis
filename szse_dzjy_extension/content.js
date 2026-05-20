/**
 * 深交所权益类证券大宗交易 — 表格抓取 Content Script
 *
 * 流程:
 * 1. 点击 "权益类证券大宗交易(协议交易)" 标签页
 * 2. 滚动到表格区域确保加载完全
 * 3. 读取表格数据
 * 4. 点击 "下一页>" 翻页
 * 5. 滚动、读取、翻页 ... 直到最后一页
 * 6. 生成 CSV 并下载
 */

(() => {
  let scraping = false;
  let stopRequested = false;

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.action === "startScrape") {
      if (scraping) {
        sendResponse({ started: false, reason: "已有抓取任务在运行" });
        return;
      }
      scraping = true;
      stopRequested = false;
      sendResponse({ started: true });
      runScrape().finally(() => { scraping = false; });
    } else if (msg.action === "stopScrape") {
      stopRequested = true;
      sendResponse({ ok: true });
    }
  });

  /* ── 主流程 ──────────────────────────────────────────────── */

  async function runScrape() {
    try {
      // 1. 点击"权益类证券大宗交易(协议交易)"标签
      const tabLink = document.querySelector('a[href="#1932_dzjyzqjy_after_nav2"]');
      if (tabLink) {
        tabLink.click();
        await sleep(1500);
      }

      // 2. 滚动到底部确保完全加载
      await scrollToBottom();
      await sleep(500);

      // 3. 读取表头
      const headers = getHeaders();
      if (!headers.length) throw new Error("无法读取表头，请先查询数据");

      // 4. 读取总页数
      const totalPages = getTotalPages();
      if (totalPages === 0) throw new Error("没有数据，请先设置日期并查询");

      // 5. 逐页抓取
      const allRows = [];

      for (let page = 1; page <= totalPages; page++) {
        if (stopRequested) {
          downloadAndNotify(headers, allRows, "stopped");
          return;
        }

        notify("progress", { current: page, total: totalPages, rows: allRows.length });

        // 滚动到底确保加载
        await scrollToBottom();

        // 读取当前页数据
        const rows = getTableRows();
        allRows.push(...rows);

        if (page < totalPages) {
          // 点击"下一页>"
          const nextBtn = findNextPageButton();
          if (!nextBtn) {
            // 已到最后一页
            break;
          }
          nextBtn.click();

          // 等待页面切换完成
          await waitForPageChange(page + 1);

          // 翻页后滚动到底
          await scrollToBottom();
        }
      }

      downloadAndNotify(headers, allRows, "done");

    } catch (err) {
      console.error("[SZSE抓取]", err);
      notify("error", { message: err.message });
    }
  }

  /* ── 滚动到表格区域 ─────────────────────────────────────── */

  async function scrollToBottom() {
    for (let i = 0; i < 10; i++) {
      window.scrollBy({ top: 500, behavior: "smooth" });
      await sleep(200);
    }
    await sleep(500);
  }

  /* ── 表头读取 ─────────────────────────────────────────────── */

  function getHeaders() {
    const container = document.querySelector('.table_content_tab2');
    if (!container) return [];

    const ths = container.querySelectorAll("thead th, .table-head th");
    return Array.from(ths)
      .map(th => th.textContent.replace(/\s+/g, "").trim())
      .filter(h => h.length > 0);
  }

  /* ── 数据行读取 ──────────────────────────────────────────── */

  function getTableRows() {
    const container = document.querySelector('.table_content_tab2');
    if (!container) return [];

    const trs = container.querySelectorAll("tbody tr, .table-body tr");
    const rows = [];
    for (const tr of trs) {
      if (tr.querySelector("th")) continue;
      const cells = Array.from(tr.querySelectorAll("td"))
        .map(td => td.textContent.replace(/\s+/g, " ").trim());
      if (cells.length > 0 && cells.some(c => c !== "")) {
        rows.push(cells);
      }
    }
    return rows;
  }

  /* ── 总页数 ───────────────────────────────────────────────── */

  function getTotalPages() {
    const container = document.querySelector('.table_content_tab2');
    if (!container) return 0;
    const parent = container.closest('.report-table') || container.parentElement || document;
    const text = parent.textContent;
    const m = text.match(/共\s*(\d+)\s*页/);
    return m ? parseInt(m[1], 10) : 0;
  }

  /* ── 下一页按钮 ──────────────────────────────────────────── */

  function findNextPageButton() {
    // 使用精确的 CSS selector: #1932_dzjyzqjy_after_paginator_tab2 > li.next > a
    const btn = document.querySelector(
      "#\\31 932_dzjyzqjy_after_paginator_tab2 > li.next > a"
    );
    return btn;
  }

  /* ── 等待翻页完成 ────────────────────────────────────────── */

  async function waitForPageChange(expectedPage, timeoutMs = 10000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      await sleep(500);
      const container = document.querySelector('.table_content_tab2');
      if (!container) continue;
      const parent = container.closest('.report-table') || container.parentElement || document;
      const text = parent.textContent;
      const m = text.match(/当前第\s*(\d+)\s*页/);
      if (m && parseInt(m[1], 10) === expectedPage) return;
    }
    // 超时兜底，再等一下
    await sleep(1000);
  }

  /* ── CSV 生成、下载、通知 ─────────────────────────────────── */

  function downloadAndNotify(headers, rows, type) {
    if (rows.length > 0) {
      const csv = buildCSV(headers, rows);
      const dateStr = new Date().toISOString().slice(0, 10);
      downloadCSV(csv, `szse_dzjy_协议交易_${dateStr}.csv`);
    }
    notify(type, { rows: rows.length });
  }

  function buildCSV(headers, rows) {
    const esc = (s) => {
      if (s == null) return "";
      s = String(s);
      if (s.includes(",") || s.includes('"') || s.includes("\n")) {
        return '"' + s.replace(/"/g, '""') + '"';
      }
      return s;
    };
    const lines = [headers.map(esc).join(",")];
    for (const row of rows) {
      lines.push(row.map(esc).join(","));
    }
    return "\ufeff" + lines.join("\n");
  }

  function downloadCSV(csv, filename) {
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1000);
  }

  /* ── 工具 ─────────────────────────────────────────────────── */

  function sleep(ms) {
    return new Promise(r => setTimeout(r, ms));
  }

  function notify(type, data) {
    try { chrome.runtime.sendMessage({ type, ...data }); } catch (_) {}
  }

})();
