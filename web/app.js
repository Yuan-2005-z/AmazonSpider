import './app.css'

/* ============ AmazonSpider Web 前端 ============ */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const state = {
    platform: "amazon",
    meta: null,
    taskId: null,
    status: null,
    items: [],
    columns: [],
    offsets: { items: 0, logs: 0 },
    logs: 0,
    timer: null,
    cookie: "",
    cookieInfo: null,
    rendered: 0,
    MAX_ROWS: 500,
    stopped: false,
  };

  const STATUS_TEXT = {
    queued: "排队中",
    running: "运行中",
    done: "已完成",
    stopped: "已停止",
    error: "失败",
    idle: "空闲",
  };

  /* ---------------- 工具 ---------------- */
  function toast(msg, type) {
    const wrap = $("#toastWrap");
    const el = document.createElement("div");
    el.className = "toast " + (type || "");
    el.innerHTML = `<span class="ti">${type === "error" ? "⚠" : type === "ok" ? "✓" : "•"}</span><span></span>`;
    el.lastElementChild.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => {
      el.classList.add("out");
      setTimeout(() => el.remove(), 260);
    }, 3200);
  }

  function fmtSize(bytes) {
    if (!bytes) return "0 B";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1024 / 1024).toFixed(1) + " MB";
  }

  function fmtElapsed(sec) {
    sec = Math.max(0, Math.round(sec || 0));
    if (sec < 60) return sec + "s";
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    if (m < 60) return `${m}m ${s}s`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  }

  function debounce(fn, wait) {
    let t;
    return function (...args) {
      clearTimeout(t);
      t = setTimeout(() => fn.apply(this, args), wait);
    };
  }

  function pathForTask(suffix) {
    return `/api/tasks/${encodeURIComponent(state.taskId)}${suffix}`;
  }

  async function api(url, options) {
    const res = await fetch(url, options);
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      data = null;
    }
    if (!res.ok) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    return data;
  }

  /* ---------------- 初始化 ---------------- */
  async function init() {
    bindUI();
    await loadMeta();
    restoreSettings();
    checkHealth();
    refreshPlatformUI();
    autoDetectProxies(true);

    // 支持 /?task=<id> 重新打开一个任务的结果
    const tid = new URLSearchParams(location.search).get("task");
    if (tid) attachTask(tid);
  }

  function attachTask(taskId) {
    resetRunUI();
    state.taskId = taskId;
    state.failures = 0;
    $("#footerTask").textContent = "任务 " + taskId;
    $("#startBtn").disabled = true;
    $("#startSpinner").classList.remove("hidden");
    $("#startText").textContent = "读取任务…";
    $("#stopBtn").classList.remove("hidden");
    startPolling();
  }

  async function loadMeta() {
    try {
      const meta = await api("/api/meta");
      state.meta = meta;

      fillSelect($("#taskType"), meta.tasks);
      fillSelect($("#site"), meta.sites, meta.defaults.site);
      fillSelect($("#engine"), meta.engines, meta.defaults.engine);
      fillSelect($("#currency"), meta.currencies, meta.defaults.currency);
    } catch (err) {
      toast("读取后端配置失败：" + err.message, "error");
    }
  }

  function fillSelect(el, values, selected) {
    el.innerHTML = "";
    (values || []).forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      if (selected && v === selected) opt.selected = true;
      el.appendChild(opt);
    });
  }

  async function checkHealth() {
    const pill = $("#serverPill");
    try {
      await api("/api/health");
      pill.classList.remove("off");
      pill.innerHTML = '<i class="dot"></i>本地服务已连接';
    } catch (e) {
      pill.classList.add("off");
      pill.innerHTML = '<i class="dot"></i>服务未连接';
    }
  }

  async function autoDetectProxies(fillOnlyIfEmpty) {
    const el = $("#proxies");
    if (fillOnlyIfEmpty && el.value.trim()) return;
    try {
      const res = await api("/api/proxy/detect");
      const list = res.proxies || [];
      if (list.length) {
        el.value = list.join("\n");
        saveSettings();
        toast(`已自动识别 ${list.length} 个本机代理`, "ok");
      } else if (!fillOnlyIfEmpty) {
        toast("未检测到本机代理，请手动填写", "error");
      }
    } catch (err) {
      if (!fillOnlyIfEmpty) toast("识别代理失败：" + err.message, "error");
    }
  }

  /* ---------------- ASIN 输入自动规范化 ---------------- */
  const ASIN_PATH_RE = /\/(?:dp|gp\/product|gp\/aw\/d|product-reviews|exec\/obidos\/ASIN)\/([A-Za-z0-9]{10})/i;
  const ASIN_QUERY_RE = /[?&](?:s|asin|dp|product|item|pid|th)=([A-Za-z0-9]{10})(?:[&#]|$)/i;
  const B0_QUERY_RE = /[?&][^=&#]+=(B0[A-Za-z0-9]{8})(?:[&#]|$)/i;

  function normalizeAsinLines(silent) {
    if (state.platform !== "amazon" || $("#taskType").value === "商品搜索") return;
    const dom = currentDomain();
    const lines = $("#lines").value.split("\n").map((s) => s.trim()).filter(Boolean);
    let changed = false;
    const out = lines.map((line) => {
      const m = line.match(ASIN_PATH_RE) || line.match(ASIN_QUERY_RE) || line.match(B0_QUERY_RE);
      const asin = m ? m[1].toUpperCase() : (/^[A-Za-z0-9]{10}$/.test(line) ? line.toUpperCase() : "");
      if (!asin) return line;
      const url = `https://${dom}/dp/${asin}`;
      if (line !== url) changed = true;
      return url;
    });
    if (!changed) return;
    $("#lines").value = out.join("\n");
    saveSettings();
    if (!silent) toast("已自动转换为标准商品链接", "ok");
  }

  /* ---------------- 交互绑定 ---------------- */
  function bindUI() {
    $$("#platformSwitch .platform").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (state.taskId && (state.status === "running" || state.status === "queued")) {
          toast("当前任务运行中，完成或停止后再切换平台", "error");
          return;
        }
        state.platform = btn.dataset.platform;
        $$("#platformSwitch .platform").forEach((b) => b.classList.toggle("active", b === btn));
        refreshPlatformUI();
        saveSettings();
      });
    });

    $("#taskType").addEventListener("change", refreshTaskTypeUI);
    $("#site").addEventListener("change", () => {
      updateCookieDomain();
      saveSettings();
    });

    ["#taskType", "#engine", "#currency", "#pages", "#workers", "#timeout", "#retries",
      "#delayMin", "#delayMax", "#qps", "#filename"].forEach((sel) => {
      const el = $(sel);
      if (el) el.addEventListener("change", saveSettings);
    });

    $("#taskForm").addEventListener("submit", (e) => {
      e.preventDefault();
      startTask();
    });
    $("#stopBtn").addEventListener("click", stopTask);
    $("#proxyDetectBtn").addEventListener("click", () => autoDetectProxies(false));
    $("#lines").addEventListener("change", () => normalizeAsinLines(false));

    $$(".tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        $$(".tab").forEach((t) => t.classList.toggle("active", t === tab));
        $$(".pane").forEach((p) => p.classList.remove("active"));
        $("#pane" + tab.dataset.tab.charAt(0).toUpperCase() + tab.dataset.tab.slice(1)).classList.add("active");
      });
    });

    // Cookie 弹窗
    $("#cookieImportBtn").addEventListener("click", openCookieModal);
    $("#cookieClose").addEventListener("click", closeCookieModal);
    $("#cookieModal").addEventListener("click", (e) => {
      if (e.target === $("#cookieModal")) closeCookieModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeCookieModal();
    });

    $("#cookieClearBtn").addEventListener("click", () => {
      setCookie("", null, true);
    });

    $$(".mtab").forEach((tab) => {
      tab.addEventListener("click", () => {
        $$(".mtab").forEach((t) => t.classList.toggle("active", t === tab));
        $$(".ctab-pane").forEach((p) => p.classList.remove("active"));
        $("#ctab" + tab.dataset.ctab.charAt(0).toUpperCase() + tab.dataset.ctab.slice(1)).classList.add("active");
      });
    });

    $("#browserImportBtn").addEventListener("click", importFromBrowser);
    $("#fileImportBtn").addEventListener("click", importFromFile);
    $("#pasteImportBtn").addEventListener("click", importFromPaste);

    const fileInput = $("#cookieFile");
    fileInput.addEventListener("change", () => {
      const f = fileInput.files && fileInput.files[0];
      const label = $("#cookieFileName");
      if (f) {
        label.textContent = f.name;
        label.classList.remove("hidden");
      } else {
        label.classList.add("hidden");
      }
    });

    const dz = $("#dropzone");
    ["dragenter", "dragover"].forEach((ev) =>
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.add("drag");
      })
    );
    ["dragleave", "drop"].forEach((ev) =>
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.remove("drag");
      })
    );
    dz.addEventListener("drop", (e) => {
      const files = e.dataTransfer.files;
      if (files && files[0]) {
        fileInput.files = files;
        $("#cookieFileName").textContent = files[0].name;
        $("#cookieFileName").classList.remove("hidden");
      }
    });

    // 输入框内容也持久化
    $("#lines").addEventListener("input", debounce(saveSettings, 400));
    $("#proxies").addEventListener("input", debounce(saveSettings, 400));

    window.addEventListener("beforeunload", () => {
      if (state.timer) clearInterval(state.timer);
    });
  }

  function refreshPlatformUI() {
    const isTikTok = state.platform === "tiktok";
    $("#amazonFields").classList.toggle("hidden", isTikTok);
    $("#tiktokFields").classList.toggle("hidden", !isTikTok);
    $("#site").closest(".field").classList.toggle("hidden", isTikTok);

    const filename = $("#filename");
    if (!filename.value || filename.value === "amazon_data" || filename.value === "tiktok_shop") {
      filename.value = isTikTok ? "tiktok_shop" : "amazon_data";
    }
    if (isTikTok) {
      $("#linesLabel").childNodes[0].nodeValue = "搜索关键词 ";
      $("#linesHint").textContent = "每行一个 · 美区商品";
      $("#lines").placeholder = "e.g. wireless earbuds\nphone case\nled strip";
    } else {
      refreshTaskTypeUI();
    }
    if (!state.cookie) {
      $("#cookieStatus").textContent = isTikTok
        ? "未导入 · 可选，登录后数据更全"
        : "未导入 · 评论任务建议导入";
    }
    updateCookieDomain();
  }

  function refreshTaskTypeUI() {
    if (state.platform === "tiktok") return;
    const type = $("#taskType").value;
    const label = $("#linesLabel");
    const hint = $("#linesHint");
    const lines = $("#lines");
    if (label.childNodes[0]) label.childNodes[0].nodeValue = "";
    if (type === "商品搜索") {
      label.childNodes[0].nodeValue = "搜索关键词 ";
      hint.textContent = "每行一个";
      lines.placeholder = "e.g. wireless earbuds\nphone case\nled strip";
    } else if (type === "商品详情") {
      label.childNodes[0].nodeValue = "商品 ASIN ";
      hint.textContent = "每行一个，或粘贴链接自动提取";
      lines.placeholder = "B0XXXXXXXX\nhttps://www.amazon.com/dp/B0XXXXXXXX";
    } else {
      label.childNodes[0].nodeValue = "商品 ASIN ";
      hint.textContent = "每行一个，评论需要 Cookie";
      lines.placeholder = "B0XXXXXXXX";
    }
    updateCookieDomain();
    normalizeAsinLines(true);
  }

  /* ---------------- Cookie ---------------- */
  function currentDomain() {
    if (state.platform === "tiktok") return "tiktok.com";
    const text = $("#site").value || "";
    const m = text.match(/\(([^)]+)\)/);
    return m ? m[1] : "amazon.com";
  }

  function updateCookieDomain() {
    const input = $("#cookieDomain");
    if (!input) return;
    const dom = currentDomain();
    input.value = dom;
    input.placeholder = dom;
  }

  function openCookieModal() {
    updateCookieDomain();
    $("#cookieResult").classList.add("hidden");
    $("#cookieModal").classList.remove("hidden");
    $("#cookieDomain").focus();
  }

  function closeCookieModal() {
    $("#cookieModal").classList.add("hidden");
    $("#cookieResult").classList.add("hidden");
  }

  function showCookieResult(res) {
    const box = $("#cookieResult");
    box.classList.remove("hidden", "error");
    box.textContent = `导入成功：${res.count} 项 Cookie（来源 ${res.source}）· ${res.preview || ""}`;
  }

  function showCookieError(msg) {
    const box = $("#cookieResult");
    box.classList.remove("hidden");
    box.classList.add("error");
    box.textContent = msg;
  }

  function setCookie(cookie, info, silent) {
    state.cookie = cookie || "";
    state.cookieInfo = info || null;
    const card = $(".cookie-card");
    const status = $("#cookieStatus");
    if (state.cookie) {
      card.classList.add("ok");
      status.textContent = `已导入 ${info ? info.count : "?"} 项 · ${info ? info.source : ""}`;
      $("#cookieClearBtn").classList.remove("hidden");
    } else {
      card.classList.remove("ok");
      status.textContent = "未导入 · 评论任务建议导入";
      $("#cookieClearBtn").classList.add("hidden");
    }
    if (!silent) toast("Cookie 已导入", "ok");
  }

  async function importFromBrowser() {
    const btn = $("#browserImportBtn");
    const browser = (document.querySelector('input[name="browser"]:checked') || {}).value || "chrome";
    const domain = $("#cookieDomain").value.trim();
    btn.disabled = true;
    btn.textContent = "正在读取浏览器 Cookie…";
    try {
      const res = await api("/api/cookie/browser", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ browser, domain }),
      });
      setCookie(res.cookie, { count: res.count, source: res.source });
      showCookieResult(res);
      setTimeout(closeCookieModal, 700);
    } catch (err) {
      showCookieError(err.message);
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "从浏览器读取 Cookie";
    }
  }

  async function importFromFile() {
    const input = $("#cookieFile");
    const file = input.files && input.files[0];
    if (!file) {
      toast("请先选择 cookies.txt 或 JSON 文件", "error");
      return;
    }
    const btn = $("#fileImportBtn");
    const domain = $("#cookieDomain").value.trim();
    const form = new FormData();
    form.append("file", file);
    form.append("domain", domain);
    btn.disabled = true;
    btn.textContent = "正在解析…";
    try {
      const res = await api("/api/cookie/file", { method: "POST", body: form });
      setCookie(res.cookie, { count: res.count, source: res.source });
      showCookieResult(res);
      setTimeout(closeCookieModal, 700);
    } catch (err) {
      showCookieError(err.message);
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "解析并导入";
    }
  }

  async function importFromPaste() {
    const text = $("#cookiePaste").value.trim();
    if (!text) {
      toast("请粘贴 Cookie 内容", "error");
      return;
    }
    const btn = $("#pasteImportBtn");
    const domain = $("#cookieDomain").value.trim();
    btn.disabled = true;
    btn.textContent = "正在解析…";
    try {
      const res = await api("/api/cookie/raw", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: text, domain }),
      });
      setCookie(res.cookie, { count: res.count, source: res.source });
      showCookieResult(res);
      setTimeout(closeCookieModal, 700);
    } catch (err) {
      showCookieError(err.message);
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "解析并导入";
    }
  }

  /* ---------------- 设置持久化 ---------------- */
  function saveSettings() {
    const data = {
      platform: state.platform,
      taskType: $("#taskType").value,
      site: $("#site").value,
      engine: $("#engine").value,
      currency: $("#currency").value,
      pages: $("#pages").value,
      workers: $("#workers").value,
      timeout: $("#timeout").value,
      retries: $("#retries").value,
      delayMin: $("#delayMin").value,
      delayMax: $("#delayMax").value,
      qps: $("#qps").value,
      filename: $("#filename").value,
      lines: $("#lines").value,
      proxies: $("#proxies").value,
      formats: $$("#formats input:checked").map((i) => i.value),
    };
    try {
      localStorage.setItem("amazon-spider-web", JSON.stringify(data));
    } catch (e) {
      /* ignore */
    }
  }

  function restoreSettings() {
    let data = null;
    try {
      data = JSON.parse(localStorage.getItem("amazon-spider-web") || "null");
    } catch (e) {
      data = null;
    }
    if (!data) return;
    if (data.platform === "tiktok") {
      state.platform = "tiktok";
      $$("#platformSwitch .platform").forEach((b) =>
        b.classList.toggle("active", b.dataset.platform === "tiktok")
      );
    }
    const scalar = ["taskType", "site", "engine", "currency", "pages", "workers",
      "timeout", "retries", "delayMin", "delayMax", "qps", "filename", "lines", "proxies"];
    scalar.forEach((key) => {
      const el = $("#" + key);
      if (el && data[key] != null && data[key] !== "") {
        el.value = data[key];
      }
    });
    if (Array.isArray(data.formats)) {
      $$("#formats input").forEach((i) => {
        i.checked = data.formats.includes(i.value);
      });
    }
    refreshPlatformUI();
  }

  /* ---------------- 任务 ---------------- */
  function collectPayload() {
    const formats = $$("#formats input:checked").map((i) => i.value);
    const lines = $("#lines").value.split("\n").map((s) => s.trim()).filter(Boolean);
    if (!lines.length) {
      throw new Error(state.platform === "tiktok" ? "请填写搜索关键词" : "请填写关键词或 ASIN");
    }
    if (!formats.length) formats.push("CSV");

    const payload = {
      platform: state.platform,
      lines,
      pages: parseInt($("#pages").value, 10) || 1,
      formats,
      cookie: state.cookie,
      proxies: $("#proxies").value.split("\n").map((s) => s.trim()).filter(Boolean),
      timeout: parseInt($("#timeout").value, 10) || 25,
      retries: parseInt($("#retries").value, 10) || 3,
      filename: $("#filename").value.trim(),
    };
    if (state.platform === "amazon") {
      payload.task_type = $("#taskType").value;
      payload.site = $("#site").value;
      payload.engine = $("#engine").value;
      payload.currency = $("#currency").value;
      payload.workers = parseInt($("#workers").value, 10) || 4;
      payload.delay_min = parseFloat($("#delayMin").value) || 0;
      payload.delay_max = parseFloat($("#delayMax").value) || 0;
      payload.qps = parseFloat($("#qps").value) || 0;
    }
    return payload;
  }

  async function startTask() {
    let payload;
    try {
      payload = collectPayload();
    } catch (err) {
      toast(err.message, "error");
      $("#lines").focus();
      return;
    }

    saveSettings();
    resetRunUI();
    const btn = $("#startBtn");
    btn.disabled = true;
    $("#startSpinner").classList.remove("hidden");
    $("#startText").textContent = "正在创建任务…";

    try {
      const res = await api("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.taskId = res.id;
      state.status = "queued";
      $("#footerTask").textContent = "任务 " + res.id;
      setStatus("queued");
      $("#stopBtn").classList.remove("hidden");
      $("#stopBtn").disabled = false;
      startPolling();
      toast("任务已启动", "ok");
    } catch (err) {
      toast("创建任务失败：" + err.message, "error");
      setStatus("error");
      btn.disabled = false;
      $("#startSpinner").classList.add("hidden");
      $("#startText").textContent = "开始采集";
    }
  }

  async function stopTask() {
    if (!state.taskId) return;
    $("#stopBtn").disabled = true;
    try {
      await api(pathForTask("/stop"), { method: "POST" });
      toast("已发送停止请求", "ok");
    } catch (err) {
      toast("停止失败：" + err.message, "error");
      $("#stopBtn").disabled = false;
    }
  }

  function resetRunUI() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
    state.taskId = null;
    state.status = "queued";
    state.items = [];
    state.columns = [];
    state.offsets = { items: 0, logs: 0 };
    state.logs = 0;
    state.rendered = 0;
    state.stopped = false;
    $("#resultHead").innerHTML = "";
    $("#resultBody").innerHTML = "";
    $("#logList").innerHTML = '<div class="log-empty">等待日志…</div>';
    $("#resultCount").textContent = "0";
    $("#logCount").textContent = "0";
    $("#resultsEmpty").classList.remove("hidden");
    $("#tableNote").classList.add("hidden");
    $("#downloads").classList.add("hidden");
    $("#downloadList").innerHTML = "";
    $("#statItems").textContent = "0";
    $("#statProgress").textContent = "0/0";
    $("#statElapsed").textContent = "0s";
    $("#statStatus").textContent = "—";
    $("#statStatusNote").textContent = "任务启动中";
    $("#progressFill").style.width = "0%";
    $("#progressText").textContent = "0%";
    $("#runTitle").textContent = state.platform === "tiktok" ? "TikTok Shop 商品搜索" : "Amazon 数据采集";
    $("#runSub").textContent = "任务运行中，数据会实时回传";
    $("#startBtn").disabled = true;
    $("#startSpinner").classList.remove("hidden");
    $("#startText").textContent = "采集中…";
  }

  function startPolling() {
    if (state.timer) clearInterval(state.timer);
    state.timer = setInterval(pollTask, 900);
    pollTask();
  }

  async function pollTask() {
    if (!state.taskId) return;
    try {
      const data = await api(pathForTask(`?items=${state.offsets.items}&logs=${state.offsets.logs}`));
      applySnapshot(data);
    } catch (err) {
      // 网络抖动时继续轮询，连续失败才提示
      state.failures = (state.failures || 0) + 1;
      if (state.failures === 4) toast("轮询任务状态失败：" + err.message, "error");
      if (state.failures > 10) {
        clearInterval(state.timer);
        state.timer = null;
      }
    }
  }

  function applySnapshot(data) {
    state.failures = 0;
    state.status = data.status;

    if (data.platform && data.platform !== state.platform) {
      state.platform = data.platform;
      $$("#platformSwitch .platform").forEach((b) =>
        b.classList.toggle("active", b.dataset.platform === data.platform)
      );
      refreshPlatformUI();
    }
    $("#runTitle").textContent = data.platform === "tiktok"
      ? "TikTok Shop 商品搜索"
      : "Amazon 数据采集";

    if (data.columns && data.columns.length && !state.columns.length) {
      state.columns = data.columns;
      buildTableHead(data.columns);
    }

    if (data.items && data.items.length) {
      state.offsets.items += data.items.length;
      state.items = state.items.concat(data.items);
      appendRows(data.items);
    }
    if (data.items && data.logs) {
      // 正常路径：日志单独处理
    }
    if (data.logs && data.logs.length) {
      state.offsets.logs += data.logs.length;
      appendLogs(data.logs);
    }

    $("#resultCount").textContent = String(data.item_total);
    $("#logCount").textContent = String(data.log_total);
    $("#statItems").textContent = String(data.item_total);
    $("#statProgress").textContent = `${data.progress.done || 0}/${data.progress.total || 0}`;
    $("#statElapsed").textContent = fmtElapsed(data.elapsed);
    $("#statStatus").textContent = STATUS_TEXT[data.status] || data.status;

    const total = data.progress.total || 0;
    const done = data.progress.done || 0;
    const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : (data.status === "done" ? 100 : 0);
    $("#progressFill").style.width = pct + "%";
    $("#progressText").textContent = pct + "%";

    setStatus(data.status);

    if (data.status === "running" || data.status === "queued") {
      $("#statStatusNote").textContent = "正在采集";
    } else if (data.status === "done") {
      $("#statStatusNote").textContent = data.summary && data.summary.items != null ? `共 ${data.summary.items} 条` : "采集完成";
    } else if (data.status === "stopped") {
      $("#statStatusNote").textContent = "已手动停止";
    } else if (data.status === "error") {
      $("#statStatusNote").textContent = data.error ? "出现错误" : "任务失败";
    }

    if (data.files && data.files.length) {
      renderDownloads(data.files);
    }

    if (["done", "stopped", "error"].includes(data.status)) {
      finishTask(data);
    }
  }

  function setStatus(status) {
    const badge = $("#statusBadge");
    badge.className = "status-badge " + status;
    badge.textContent = STATUS_TEXT[status] || status;
  }

  function finishTask(data) {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
    $("#startBtn").disabled = false;
    $("#startSpinner").classList.add("hidden");
    $("#startText").textContent = "开始采集";
    $("#stopBtn").classList.add("hidden");
    $("#startBtn").disabled = false;

    if (data.status === "done") {
      $("#runSub").textContent = `任务完成 · 共 ${data.item_total} 条数据`;
      if (!state.stopped) toast(`采集完成，共 ${data.item_total} 条数据`, "ok");
      state.stopped = true;
    } else if (data.status === "stopped") {
      $("#runSub").textContent = "任务已停止，已采集的数据仍可下载";
      toast("任务已停止", "ok");
      state.stopped = true;
    } else {
      $("#runSub").textContent = data.error || "任务失败";
      toast("任务失败：" + (data.error || "未知错误"), "error");
      state.stopped = true;
    }
  }

  /* ---------------- 结果表格 ---------------- */
  function buildTableHead(columns) {
    const tr = $("#resultHead");
    tr.innerHTML = "";
    const idx = document.createElement("th");
    idx.textContent = "#";
    tr.appendChild(idx);
    columns.forEach((col) => {
      const th = document.createElement("th");
      th.textContent = col;
      tr.appendChild(th);
    });
  }

  function cellValue(col, value) {
    const v = value == null ? "" : String(value);
    if (col === "图片" || col === "主图") {
      if (/^https?:\/\//.test(v)) {
        const img = document.createElement("img");
        img.loading = "lazy";
        img.referrerPolicy = "no-referrer";
        img.src = v;
        img.alt = "";
        img.onerror = () => {
          const ph = document.createElement("span");
          ph.className = "thumb-empty";
          img.replaceWith(ph);
        };
        return img;
      }
      return document.createElement("span");
    }
    if (col === "链接" && /^https?:\/\//.test(v)) {
      const a = document.createElement("a");
      a.href = v;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      const isPdp = /\/dp\/|\/pdp\//.test(v);
      a.textContent = isPdp ? "打开商品页 ↗" : v.replace(/^https?:\/\/(www\.)?/, "").slice(0, 34) + " ↗";
      a.title = v;
      return a;
    }
    const span = document.createElement("span");
    span.textContent = v;
    span.title = v.length > 80 ? v : "";
    return span;
  }

  function appendRows(items) {
    if (state.rendered >= state.MAX_ROWS) {
      $("#tableNote").classList.remove("hidden");
      // 只更新计数，不再渲染
      state.rendered += items.length;
      return;
    }
    const body = $("#resultBody");
    const frag = document.createDocumentFragment();
    const limit = Math.min(items.length, state.MAX_ROWS - state.rendered);
    for (let i = 0; i < limit; i++) {
      const item = items[i];
      const tr = document.createElement("tr");
      const idxTd = document.createElement("td");
      idxTd.className = "row-idx";
      idxTd.textContent = String(state.rendered + 1);
      tr.appendChild(idxTd);
      state.columns.forEach((col) => {
        const td = document.createElement("td");
        td.appendChild(cellValue(col, item[col]));
        tr.appendChild(td);
      });
      frag.appendChild(tr);
      state.rendered++;
    }
    body.appendChild(frag);
    $("#resultsEmpty").classList.add("hidden");
    if (state.rendered >= state.MAX_ROWS) $("#tableNote").classList.remove("hidden");
  }

  /* ---------------- 日志 ---------------- */
  function appendLogs(logs) {
    const list = $("#logList");
    const empty = list.querySelector(".log-empty");
    if (empty) empty.remove();

    const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
    const frag = document.createDocumentFragment();
    logs.forEach((log) => {
      const row = document.createElement("div");
      row.className = "log-item " + (log.level || "info");
      const t = document.createElement("span");
      t.className = "lt";
      t.textContent = log.t;
      const m = document.createElement("span");
      m.className = "lm";
      m.textContent = log.msg;
      row.appendChild(t);
      row.appendChild(m);
      frag.appendChild(row);
    });
    list.appendChild(frag);
    if (nearBottom) list.scrollTop = list.scrollHeight;
  }

  /* ---------------- 下载 ---------------- */
  function renderDownloads(files) {
    const box = $("#downloads");
    const list = $("#downloadList");
    box.classList.remove("hidden");
    list.innerHTML = "";
    files.forEach((file) => {
      const a = document.createElement("a");
      a.className = "download-item";
      a.href = pathForTask(`/download/${encodeURIComponent(file.name)}`);
      a.setAttribute("download", file.name);
      const ext = (file.name.split(".").pop() || "").toUpperCase();
      const icon = { CSV: "📄", XLSX: "📊", JSON: "🧾", DB: "🗃" }[ext] || "📁";
      a.innerHTML = `<span class="di">${icon}</span><span><b></b><em>${ext} · ${fmtSize(file.size)}</em></span>`;
      a.querySelector("b").textContent = file.name;
      list.appendChild(a);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
