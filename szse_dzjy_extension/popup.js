const btnStart = document.getElementById("btn-start");
const btnStop = document.getElementById("btn-stop");
const statusEl = document.getElementById("status");
const progressBar = document.getElementById("progress-bar");

async function getTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

function send(tab, msg) {
  return new Promise((resolve) => {
    chrome.tabs.sendMessage(tab.id, msg, (resp) => {
      if (chrome.runtime.lastError) resolve(null);
      else resolve(resp);
    });
  });
}

btnStart.addEventListener("click", async () => {
  const tab = await getTab();
  if (!tab?.url?.includes("szse.cn/disclosure/deal/block/equity")) {
    statusEl.textContent = "请先打开深交所权益类证券大宗交易页面！";
    return;
  }

  btnStart.disabled = true;
  btnStop.disabled = false;
  statusEl.textContent = "正在连接页面...";
  progressBar.style.width = "0%";

  const resp = await send(tab, { action: "startScrape" });
  if (!resp?.started) {
    statusEl.textContent = resp?.reason || "无法连接，请刷新页面后重试";
    btnStart.disabled = false;
    btnStop.disabled = true;
  }
});

btnStop.addEventListener("click", async () => {
  const tab = await getTab();
  await send(tab, { action: "stopScrape" });
  statusEl.textContent = "正在停止并保存...";
  btnStop.disabled = true;
});

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === "progress") {
    statusEl.textContent = `第 ${msg.current}/${msg.total} 页，已收集 ${msg.rows} 条`;
    const pct = msg.total > 0 ? (msg.current / msg.total * 100) : 0;
    progressBar.style.width = pct + "%";
  } else if (msg.type === "done") {
    statusEl.textContent = `完成！共 ${msg.rows} 条，CSV 已下载`;
    progressBar.style.width = "100%";
    btnStart.disabled = false;
    btnStop.disabled = true;
  } else if (msg.type === "stopped") {
    statusEl.textContent = `已停止，共保存 ${msg.rows} 条，CSV 已下载`;
    btnStart.disabled = false;
    btnStop.disabled = true;
  } else if (msg.type === "error") {
    statusEl.textContent = `出错: ${msg.message}`;
    btnStart.disabled = false;
    btnStop.disabled = true;
  }
});
