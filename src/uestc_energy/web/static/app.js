const TOKEN = window.__APP_TOKEN__ || "";
const state = {
  config: null,
  runtimeState: null,
  monitor: { running: false, seconds: 0 },
  scheduler: null,
  update: null,
  history: null,
  selectedUser: "",
  historyRange: "7d",
  chartMode: "balance",
};

let editUserIdx = null;
let editChannelIdx = null;

// ---------- 主题 ----------
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("uestc_theme", theme);
}
const savedTheme =
  localStorage.getItem("uestc_theme") ||
  (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
applyTheme(savedTheme);
document.getElementById("btnTheme").onclick = () => {
  applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
};

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.getElementById("toastWrap").appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: { "X-Session-Token": TOKEN } };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.error || "HTTP " + resp.status);
  return data;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, m => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]
  ));
}

function fmtCountdown(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `下次检查还有 ${m} 分 ${s} 秒`;
}

// ---------- 渲染：监控 / 定时任务 / 设置 ----------
function renderMonitor() {
  const badge = document.getElementById("monitorBadge");
  const text = document.getElementById("countdownText");
  const btn = document.getElementById("btnToggleMonitor");
  if (state.monitor.running) {
    badge.className = "badge badge-ok";
    badge.textContent = "监控中";
    text.textContent = state.monitor.seconds > 0 ? fmtCountdown(state.monitor.seconds) : "正在执行本轮检查…";
    btn.textContent = "停止监控";
    btn.className = "btn-danger";
  } else {
    badge.className = "badge badge-idle";
    badge.textContent = "未运行";
    text.textContent = "未启动后台倒计时（可随时手动检查或启用系统定时任务）";
    btn.textContent = "开始监控";
    btn.className = "btn-primary";
  }
}

function renderScheduler() {
  const s = state.scheduler || {};
  const badge = document.getElementById("schedBadge");
  const detail = document.getElementById("schedDetail");
  const warn = document.getElementById("schedWarn");
  const cmd = document.getElementById("schedCmd");
  const btnOn = document.getElementById("btnSchedEnable");
  const btnOff = document.getElementById("btnSchedDisable");
  if (!s.supported) {
    badge.className = "badge badge-idle";
    badge.textContent = "不可用";
    detail.textContent = s.detail || "当前平台不支持";
    if (warn) {
      warn.style.display = "none";
      warn.textContent = "";
    }
    btnOn.disabled = true;
    btnOff.disabled = true;
    cmd.style.display = "none";
    return;
  }
  const hasWarn = !!(s.enabled && s.warning);
  btnOn.disabled = false;
  btnOn.textContent = hasWarn ? "修复并更新定时任务" : (s.enabled ? "更新定时任务" : "一键注册定时任务");
  btnOff.disabled = !s.enabled;
  if (hasWarn) {
    badge.className = "badge badge-err";
    badge.textContent = s.pathMismatch ? "路径异常" : "运行异常";
  } else {
    badge.className = s.enabled ? "badge badge-ok" : "badge badge-idle";
    badge.textContent = s.enabled ? "已启用" : "未启用";
  }
  detail.textContent = s.detail || "";
  if (warn) {
    if (hasWarn) {
      warn.style.display = "block";
      warn.textContent = s.warning;
    } else {
      warn.style.display = "none";
      warn.textContent = "";
    }
  }
  if (s.command) {
    cmd.style.display = "block";
    cmd.textContent =
      s.pathMismatch && s.expectedCommand
        ? `当前已注册：${s.command}\n当前目录预期：${s.expectedCommand}`
        : s.command;
  } else {
    cmd.style.display = "none";
  }
}

const SCHED_LIMITS = {
  minute: { max: 1439, label: "定时任务检查间隔（分钟，1-1439）" },
  hour: { max: 23, label: "定时任务检查间隔（小时，1-23）" },
  day: { max: 365, label: "定时任务检查间隔（天，1-365）" },
};

function syncScheduleUnitUi(clampValue = false) {
  const unitEl = document.getElementById("setScheduleUnit");
  const valEl = document.getElementById("setScheduleInterval");
  const labelEl = document.getElementById("schedIntervalLabel");
  const unit = SCHED_LIMITS[unitEl.value] ? unitEl.value : "minute";
  const spec = SCHED_LIMITS[unit];
  valEl.max = String(spec.max);
  labelEl.textContent = spec.label;
  if (clampValue && valEl.value !== "") {
    const n = Math.round(Number(valEl.value));
    if (Number.isFinite(n)) {
      valEl.value = String(Math.max(1, Math.min(spec.max, n)));
    }
  }
}

let selectedGlobalTags = [];

function renderGlobalTagPicker() {
  const wrap = document.getElementById("setTagsPicker");
  if (!wrap) return;
  const channels = (state.config && state.config.channels) || [];
  const seen = new Set();
  const options = [];
  for (const ch of channels) {
    const tag = String(ch.tag || "").trim();
    if (!tag || seen.has(tag)) continue;
    seen.add(tag);
    options.push({ tag, enabled: !!ch.enabled, missing: false });
  }
  for (const tag of selectedGlobalTags) {
    if (tag && !seen.has(tag)) {
      seen.add(tag);
      options.push({ tag, enabled: false, missing: true });
    }
  }

  const allActive = selectedGlobalTags.length === 0;
  const parts = [
    `<button type="button" class="tag-chip ${allActive ? "active" : ""}" data-all="1">全部启用渠道</button>`,
  ];
  for (const opt of options) {
    const isActive = selectedGlobalTags.includes(opt.tag);
    const hint = opt.missing ? "（已删除）" : (!opt.enabled ? "（未启用）" : "");
    parts.push(
      `<button type="button" class="tag-chip ${isActive ? "active" : ""} ${!opt.enabled ? "disabled-ch" : ""}" data-tag="${escapeHtml(opt.tag)}">${escapeHtml(opt.tag)}${hint ? `<span class="tag-chip-hint">${hint}</span>` : ""}</button>`
    );
  }
  wrap.innerHTML = parts.join("");
  wrap.querySelectorAll(".tag-chip").forEach(btn => {
    btn.onclick = () => {
      if (btn.dataset.all === "1") {
        selectedGlobalTags = [];
      } else {
        const tag = btn.dataset.tag;
        if (selectedGlobalTags.includes(tag)) {
          selectedGlobalTags = selectedGlobalTags.filter(t => t !== tag);
        } else {
          selectedGlobalTags = [...selectedGlobalTags, tag];
        }
      }
      renderGlobalTagPicker();
    };
  });
}

function renderSettings() {
  const c = state.config;
  if (!c) return;
  document.getElementById("setInterval").value = c.intervalMinutes;
  const unit = SCHED_LIMITS[c.scheduleUnit] ? c.scheduleUnit : "minute";
  document.getElementById("setScheduleUnit").value = unit;
  document.getElementById("setScheduleInterval").value =
    c.scheduleInterval != null ? c.scheduleInterval : c.intervalMinutes;
  syncScheduleUnitUi(false);
  document.getElementById("setThreshold").value = c.thresholdYuan;
  document.getElementById("setRepeat").value = c.repeatNotifyHours;
  selectedGlobalTags = Array.isArray(c.channelTags) ? [...c.channelTags] : [];
  renderGlobalTagPicker();
}

function isAutoUserKey(val) {
  return /^u_[0-9a-f]{8,}$/.test(String(val || ""));
}

// ---------- 渲染：历史趋势与 KPI ----------
function syncHistoryUserSelect() {
  const select = document.getElementById("historyUserSelect");
  const users = (state.config && state.config.users) || [];
  if (!users.length) {
    state.selectedUser = "";
    select.innerHTML = '<option value="">无用户</option>';
    return;
  }
  if (!users.some(u => u.username === state.selectedUser)) {
    state.selectedUser = users[0].username;
  }
  select.innerHTML = users
    .map(u => {
      const label = isAutoUserKey(u.username) || u.name === u.username
        ? u.name
        : `${u.name} (${u.username})`;
      return `<option value="${escapeHtml(u.username)}">${escapeHtml(label)}</option>`;
    })
    .join("");
  select.value = state.selectedUser;
}

function renderAnalytics() {
  const data = state.history;
  const s = (data && data.summary) || {};
  document.getElementById("kpiBalance").textContent =
    s.currentBalance != null ? `${Number(s.currentBalance).toFixed(2)} 元` : "-";
  document.getElementById("kpiBalanceSub").textContent =
    s.currentKwh != null ? `剩余电量 ${Number(s.currentKwh).toFixed(2)} 度` : "暂无电量读数";

  document.getElementById("kpiDaily").textContent =
    s.avgDailyYuan != null ? `${Number(s.avgDailyYuan).toFixed(2)} 元/天` : "-";
  document.getElementById("kpiDailySub").textContent =
    s.avgDailyKwh != null ? `约 ${Number(s.avgDailyKwh).toFixed(2)} 度/天（近 7 日）` : "需更多跨度数据估算";

  document.getElementById("kpiDaysLeft").textContent =
    s.estimatedDaysLeft != null ? `约 ${s.estimatedDaysLeft} 天` : "-";
  document.getElementById("kpiDaysLeftSub").textContent =
    s.rechargeCount ? `所选时段含 ${s.rechargeCount} 次充值（已自动剔除）` : "按近 7 日日均消耗估算";

  document.getElementById("kpiDaysThreshold").textContent =
    s.daysToThreshold != null ? (s.daysToThreshold <= 0 ? "已低于阈值" : `约 ${s.daysToThreshold} 天`) : "-";
  document.getElementById("kpiDaysThresholdSub").textContent =
    data ? `当前告警阈值 ${Number(data.thresholdYuan).toFixed(1)} 元` : "";

  document.getElementById("trendTitle").textContent =
    state.chartMode === "kwh" ? "剩余电量趋势（度）" : "剩余金额趋势（元）";
  document.getElementById("dailyTitle").textContent =
    state.chartMode === "kwh" ? "每日耗电量（度）" : "每日消费金额（元）";

  window.UestcCharts.renderTrendChart(document.getElementById("trendChart"), data, state.chartMode);
  window.UestcCharts.renderDailyChart(document.getElementById("dailyChart"), data && data.daily, state.chartMode);
}

async function refreshHistory() {
  syncHistoryUserSelect();
  if (!state.selectedUser) {
    state.history = null;
    renderAnalytics();
    return;
  }
  try {
    state.history = await api(
      `/api/history?username=${encodeURIComponent(state.selectedUser)}&range=${encodeURIComponent(state.historyRange)}`
    );
    renderAnalytics();
  } catch (err) {
    toast("加载历史趋势失败：" + err.message);
  }
}

// ---------- 渲染：用户与渠道表格 ----------
function renderUsers() {
  const tbody = document.getElementById("userBody");
  const users = (state.config && state.config.users) || [];
  const records = (state.runtimeState && state.runtimeState.users) || {};
  if (!users.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="empty">还没有配置用户，点击右上角「+ 添加用户」开始</td></tr>';
    return;
  }
  tbody.innerHTML = users
    .map((u, idx) => {
      const r = records[u.username] || {};
      const threshold = u.thresholdYuan != null ? u.thresholdYuan : state.config.thresholdYuan;
      let statusHtml = r.hasSession
        ? '<span class="badge badge-idle">未检查</span>'
        : '<span class="badge badge-idle">未登录</span>';
      if (r.sessionExpired) {
        statusHtml = `<span class="badge badge-warn" title="${escapeHtml(r.error || "请点击浏览器登录")}">登录已过期</span>`;
      } else if (r.error) {
        statusHtml = `<span class="badge badge-err" title="${escapeHtml(r.error)}">错误：${escapeHtml(r.error.slice(0, 32))}</span>`;
      } else if (r.balance != null) {
        const low = Number(r.balance) < Number(threshold);
        const kwh = r.kwh != null ? ` · ${Number(r.kwh).toFixed(2)} 度` : "";
        statusHtml = `<span class="badge ${low ? "badge-warn" : "badge-ok"}">${Number(r.balance).toFixed(2)} 元${kwh}</span>`;
      }
      const room = r.room ? `${escapeHtml(r.room)}${r.meter ? " / " + escapeHtml(r.meter) : ""}` : "-";
      return `<tr>
        <td>${escapeHtml(u.name)}${u.enabled === false ? ' <span class="muted">(停用)</span>' : ""}</td>
        <td>${isAutoUserKey(u.username) ? '<span class="muted">-</span>' : escapeHtml(u.username)}</td>
        <td class="muted">${room}</td>
        <td>${escapeHtml(threshold)} 元</td>
        <td>${statusHtml}</td>
        <td><div class="actions-cell">
          <button class="btn-sm btn-primary" onclick="startBrowserLogin(${idx})" title="弹出浏览器手动登录并过验证码，自动捕获会话凭证">浏览器登录</button>
          <button class="btn-sm" onclick="openUserModal(${idx})">编辑</button>
          <button class="btn-sm btn-danger" onclick="deleteUser(${idx})">删除</button>
        </div></td>
      </tr>`;
    })
    .join("");
}

const CHANNEL_TYPE_LABELS = {
  serverchan: "Server酱",
  pushplus: "PushPlus",
  wecom: "企业微信机器人",
  webhook: "通用 Webhook",
  email: "SMTP 邮件",
};

function renderChannels() {
  const tbody = document.getElementById("channelBody");
  const channels = (state.config && state.config.channels) || [];
  if (!channels.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty">还没有通知渠道</td></tr>';
    return;
  }
  tbody.innerHTML = channels
    .map(
      (ch, idx) => `<tr>
        <td>${escapeHtml(ch.tag)}</td>
        <td>${escapeHtml(CHANNEL_TYPE_LABELS[ch.type] || ch.type)}</td>
        <td>
          <label class="switch-wrap" title="切换启用状态">
            <span class="switch">
              <input type="checkbox" ${ch.enabled ? "checked" : ""} onchange="toggleChannelEnabled(${idx}, this.checked)">
              <span class="switch-slider"></span>
            </span>
            <span class="${ch.enabled ? "" : "muted"}">${ch.enabled ? "已启用" : "已停用"}</span>
          </label>
        </td>
        <td class="muted">${escapeHtml(ch.targetPreview || "未填写")}</td>
        <td><div class="actions-cell">
          <button class="btn-sm" onclick="openChannelModal(${idx})">编辑</button>
          <button class="btn-sm btn-danger" onclick="deleteChannel(${idx})">删除</button>
        </div></td>
      </tr>`
    )
    .join("");
}

function appendLog(line) {
  const box = document.getElementById("logBox");
  box.textContent += (box.textContent ? "\n" : "") + line;
  box.scrollTop = box.scrollHeight;
}

// ---------- 交互：用户 CRUD ----------
window.openUserModal = function (idx = null) {
  editUserIdx = idx;
  const modal = document.getElementById("userModal");
  document.getElementById("userModalTitle").textContent = idx === null ? "添加用户" : "编辑用户";
  const u = idx !== null ? state.config.users[idx] : {};
  document.getElementById("uName").value = u.name || "";
  document.getElementById("uUsername").value = isAutoUserKey(u.username) ? "" : (u.username || "");
  document.getElementById("uThreshold").value = u.thresholdYuan != null ? u.thresholdYuan : "";
  document.getElementById("uTags").value = (u.channelTags || []).join(", ");
  document.getElementById("uEnabled").checked = u.enabled !== false;
  modal.showModal();
};

document.getElementById("btnAddUser").onclick = () => openUserModal(null);
document.getElementById("btnSaveUser").onclick = async () => {
  const payload = {
    name: document.getElementById("uName").value.trim(),
    username: document.getElementById("uUsername").value.trim(),
    thresholdYuan: document.getElementById("uThreshold").value.trim(),
    channelTags: document.getElementById("uTags").value.trim(),
    enabled: document.getElementById("uEnabled").checked,
  };
  try {
    const res =
      editUserIdx === null
        ? await api("/api/users", "POST", payload)
        : await api(`/api/users/${editUserIdx}`, "PUT", payload);
    state.config = res.config;
    renderUsers();
    refreshHistory();
    document.getElementById("userModal").close();
    toast("用户已保存");
  } catch (err) {
    toast(err.message);
  }
};

window.deleteUser = async function (idx) {
  if (!confirm("确定删除该用户？")) return;
  try {
    const res = await api(`/api/users/${idx}`, "DELETE");
    state.config = res.config;
    renderUsers();
    refreshHistory();
    toast("已删除用户");
  } catch (err) {
    toast(err.message);
  }
};

// ---------- 交互：渠道 CRUD ----------
function toggleChannelTypeFields() {
  const type = document.getElementById("cType").value;
  document.getElementById("cServerChanFields").style.display = type === "serverchan" ? "flex" : "none";
  document.getElementById("cPushPlusFields").style.display = type === "pushplus" ? "flex" : "none";
  document.getElementById("cWeComFields").style.display = type === "wecom" ? "flex" : "none";
  document.getElementById("cWebhookFields").style.display = type === "webhook" ? "flex" : "none";
  document.getElementById("cEmailFields").style.display = type === "email" ? "flex" : "none";
}
document.getElementById("cType").onchange = toggleChannelTypeFields;

window.openChannelModal = function (idx = null) {
  editChannelIdx = idx;
  const modal = document.getElementById("channelModal");
  document.getElementById("channelModalTitle").textContent = idx === null ? "添加通知渠道" : "编辑通知渠道";
  const ch = idx !== null ? state.config.channels[idx] : { type: "serverchan", enabled: true };
  document.getElementById("cTag").value = ch.tag || "";
  document.getElementById("cType").value = ch.type || "serverchan";
  document.getElementById("cSendKey").value = "";
  document.getElementById("cPushPlusToken").value = "";
  document.getElementById("cPushPlusTopic").value = ch.topic || "";
  document.getElementById("cWeComUrl").value = "";
  document.getElementById("cWebhookUrl").value = "";
  document.getElementById("cWebhookMethod").value = ch.method || "POST";
  document.getElementById("cWebhookHeaders").value = "";
  document.getElementById("cWebhookBodyTemplate").value = ch.bodyTemplate || "";
  document.getElementById("cUsername").value = ch.username || "";
  document.getElementById("cAuthCode").value = "";
  document.getElementById("cTo").value = ch.to || "";
  document.getElementById("cHost").value = ch.smtpHost || "smtp.qq.com";
  document.getElementById("cPort").value = ch.smtpPort || 465;
  document.getElementById("cEnabled").checked = ch.enabled !== false;
  toggleChannelTypeFields();
  modal.showModal();
};

document.getElementById("btnAddChannel").onclick = () => openChannelModal(null);
document.getElementById("btnSaveChannel").onclick = async () => {
  const chType = document.getElementById("cType").value;
  const payload = {
    tag: document.getElementById("cTag").value.trim(),
    type: chType,
    enabled: document.getElementById("cEnabled").checked,
  };
  if (chType === "serverchan") {
    payload.sendKey = document.getElementById("cSendKey").value.trim();
  } else if (chType === "pushplus") {
    payload.token = document.getElementById("cPushPlusToken").value.trim();
    payload.topic = document.getElementById("cPushPlusTopic").value.trim();
  } else if (chType === "wecom") {
    payload.webhookUrl = document.getElementById("cWeComUrl").value.trim();
  } else if (chType === "webhook") {
    payload.webhookUrl = document.getElementById("cWebhookUrl").value.trim();
    payload.method = document.getElementById("cWebhookMethod").value;
    payload.headers = document.getElementById("cWebhookHeaders").value.trim();
    payload.bodyTemplate = document.getElementById("cWebhookBodyTemplate").value.trim();
  } else {
    payload.username = document.getElementById("cUsername").value.trim();
    payload.authCode = document.getElementById("cAuthCode").value.trim();
    payload.to = document.getElementById("cTo").value.trim();
    payload.smtpHost = document.getElementById("cHost").value.trim();
    payload.smtpPort = document.getElementById("cPort").value.trim();
  }
  try {
    const res =
      editChannelIdx === null
        ? await api("/api/channels", "POST", payload)
        : await api(`/api/channels/${editChannelIdx}`, "PUT", payload);
    state.config = res.config;
    renderChannels();
    renderGlobalTagPicker();
    document.getElementById("channelModal").close();
    toast("渠道已保存");
  } catch (err) {
    toast(err.message);
  }
};

window.toggleChannelEnabled = async function (idx, enabled) {
  const ch = (state.config && state.config.channels && state.config.channels[idx]) || null;
  if (!ch) return;
  try {
    const res = await api(`/api/channels/${idx}`, "PUT", {
      tag: ch.tag,
      type: ch.type,
      enabled: !!enabled,
      topic: ch.topic,
      method: ch.method,
      bodyTemplate: ch.bodyTemplate,
      smtpHost: ch.smtpHost,
      smtpPort: ch.smtpPort,
      username: ch.username,
      to: ch.to,
    });
    state.config = res.config;
    renderChannels();
    renderGlobalTagPicker();
    toast(`${ch.tag} 已${enabled ? "启用" : "停用"}`);
  } catch (err) {
    renderChannels();
    toast(err.message);
  }
};

window.deleteChannel = async function (idx) {
  if (!confirm("确定删除该通知渠道？")) return;
  try {
    const res = await api(`/api/channels/${idx}`, "DELETE");
    state.config = res.config;
    renderChannels();
    renderGlobalTagPicker();
    toast("已删除渠道");
  } catch (err) {
    toast(err.message);
  }
};

// ---------- 浏览器手动登录 ----------
window.startBrowserLogin = async function (idx) {
  try {
    const res = await api(`/api/users/${idx}/browser-login`, "POST");
    toast(res.message || "已打开浏览器，请手动完成登录与验证码");
  } catch (err) {
    toast(err.message);
  }
};

// ---------- 分析区控件 ----------
document.getElementById("historyUserSelect").onchange = e => {
  state.selectedUser = e.target.value;
  refreshHistory();
};

document.querySelectorAll("[data-range]").forEach(btn => {
  btn.onclick = () => {
    state.historyRange = btn.getAttribute("data-range");
    document.querySelectorAll("[data-range]").forEach(b => b.classList.toggle("active", b === btn));
    refreshHistory();
  };
});

document.querySelectorAll("[data-mode]").forEach(btn => {
  btn.onclick = () => {
    state.chartMode = btn.getAttribute("data-mode");
    document.querySelectorAll("[data-mode]").forEach(b => b.classList.toggle("active", b === btn));
    renderAnalytics();
  };
});

document.getElementById("btnExportCsv").onclick = () => {
  if (!state.selectedUser) {
    toast("请先添加用户");
    return;
  }
  const url = `/api/history/export?username=${encodeURIComponent(state.selectedUser)}&range=${encodeURIComponent(state.historyRange)}&token=${encodeURIComponent(TOKEN)}`;
  window.open(url, "_blank");
};

// ---------- 顶部与卡片操作 ----------
document.getElementById("setScheduleUnit").onchange = () => syncScheduleUnitUi(true);

document.getElementById("btnSaveSettings").onclick = async () => {
  try {
    const res = await api("/api/settings", "PUT", {
      intervalMinutes: document.getElementById("setInterval").value,
      scheduleUnit: document.getElementById("setScheduleUnit").value,
      scheduleInterval: document.getElementById("setScheduleInterval").value,
      thresholdYuan: document.getElementById("setThreshold").value,
      repeatNotifyHours: document.getElementById("setRepeat").value,
      channelTags: selectedGlobalTags,
    });
    state.config = res.config;
    renderSettings();
    if (res.scheduler) {
      state.scheduler = res.scheduler;
      renderScheduler();
    }
    renderUsers();
    refreshHistory();
    toast(res.scheduler ? "运行设置已保存，已自动同步定时任务" : "运行设置已保存");
  } catch (err) {
    toast(err.message);
  }
};

document.getElementById("btnCheckNow").onclick = () =>
  api("/api/monitor/check-now", "POST").then(() => toast("已触发立即检查")).catch(e => toast(e.message));
document.getElementById("btnToggleMonitor").onclick = () => {
  const endpoint = state.monitor.running ? "/api/monitor/stop" : "/api/monitor/start";
  api(endpoint, "POST").then(m => { state.monitor = m; renderMonitor(); }).catch(e => toast(e.message));
};
document.getElementById("btnTestNotify").onclick = () =>
  api("/api/channels/test", "POST").then(() => toast("已发送测试推送，请查看日志")).catch(e => toast(e.message));
const RECHARGE_URL = "https://wx.weiweixiao.net/index.php/Wap/ModZhjf/itemList/token/usgMkdVR6BGAAAAWPwAVGQ/id/skIWNmy96BGAAAAWPwAVGQ.html";

document.getElementById("btnRecharge").onclick = () =>
  window.open(RECHARGE_URL, "_blank", "noopener,noreferrer");
document.getElementById("btnMigration").onclick = () => {
  document.getElementById("importFile").value = "";
  document.getElementById("migrationModal").showModal();
};

function fmtBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return "";
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function renderUpdate() {
  const u = state.update || {};
  const latest = u.latest || null;
  const status = u.status || "idle";
  const busy = status === "checking" || status === "downloading" || status === "extracting" || status === "applying";

  const topBtn = document.getElementById("btnUpdate");
  const badge = document.getElementById("updateBadge");
  const curEl = document.getElementById("updateCurrentVer");
  const latEl = document.getElementById("updateLatestVer");
  const assetEl = document.getElementById("updateAssetInfo");
  const progWrap = document.getElementById("updateProgressWrap");
  const progFill = document.getElementById("updateProgressFill");
  const statusEl = document.getElementById("updateStatusText");
  const notesEl = document.getElementById("updateNotes");
  const btnCheck = document.getElementById("btnCheckUpdate");
  const btnApply = document.getElementById("btnApplyUpdate");

  if (curEl) curEl.textContent = u.currentVersion ? `v${u.currentVersion}` : "-";
  if (latEl) latEl.textContent = latest ? (latest.latestTag || `v${latest.latestVersion}`) : "未检查";

  if (topBtn) {
    const hasNew = !!(latest && latest.hasUpdate);
    topBtn.classList.toggle("btn-has-update", hasNew);
    topBtn.textContent = hasNew ? `有新版本 ${latest.latestTag || ""}`.trim() : "检查更新";
  }

  if (badge) {
    if (status === "checking") {
      badge.className = "badge badge-warn";
      badge.textContent = "检查中";
    } else if (status === "downloading" || status === "extracting" || status === "applying") {
      badge.className = "badge badge-warn";
      badge.textContent = status === "applying" ? "正在重启" : "更新中";
    } else if (status === "error") {
      badge.className = "badge badge-err";
      badge.textContent = "失败";
    } else if (latest && latest.hasUpdate) {
      badge.className = "badge badge-ok";
      badge.textContent = "发现新版本";
    } else if (latest) {
      badge.className = "badge badge-idle";
      badge.textContent = "已是最新";
    } else {
      badge.className = "badge badge-idle";
      badge.textContent = "未检查";
    }
  }

  if (assetEl) {
    if (latest && latest.assetName) {
      const sizeStr = fmtBytes(latest.assetSize);
      const pubDate = latest.publishedAt ? String(latest.publishedAt).slice(0, 10) : "";
      const parts = [latest.assetName, sizeStr, pubDate ? `发布于 ${pubDate}` : ""].filter(Boolean);
      assetEl.textContent = parts.join(" · ");
      assetEl.style.display = "block";
    } else {
      assetEl.style.display = "none";
    }
  }

  if (progWrap && progFill) {
    if (status === "downloading" || status === "extracting" || status === "applying") {
      progWrap.style.display = "block";
      const pct = Math.max(0, Math.min(100, Number(u.progress || 0)));
      progFill.style.width = `${pct}%`;
    } else {
      progWrap.style.display = "none";
      progFill.style.width = "0%";
    }
  }

  if (statusEl) {
    if (u.error) {
      statusEl.textContent = `错误：${u.error}`;
      statusEl.style.color = "var(--danger)";
    } else {
      statusEl.style.color = "";
      let msg = u.message || "点击下方「检查更新」从 GitHub Releases 获取最新版本信息。";
      if (latest && latest.hasUpdate && !u.canSelfUpdate && u.selfUpdateReason) {
        msg += `（${u.selfUpdateReason}）`;
      }
      statusEl.textContent = msg;
    }
  }

  if (notesEl) {
    if (latest && latest.releaseNotes) {
      notesEl.textContent = latest.releaseNotes;
      notesEl.style.display = "block";
    } else {
      notesEl.style.display = "none";
    }
  }

  if (btnCheck) btnCheck.disabled = busy;
  if (btnApply) {
    const canApply = !busy && !!(latest && latest.hasUpdate && latest.downloadUrl && u.canSelfUpdate);
    btnApply.disabled = !canApply;
    btnApply.title = !u.canSelfUpdate && u.selfUpdateReason ? u.selfUpdateReason : "";
  }
}

async function triggerUpdateCheck() {
  try {
    const res = await api("/api/update/check", "POST");
    state.update = res;
    renderUpdate();
    if (res.latest && res.latest.hasUpdate) {
      toast(`发现新版本 ${res.latest.latestTag}`);
    } else {
      toast("当前已是最新版本");
    }
  } catch (err) {
    toast(err.message);
    api("/api/update/status").then(s => { state.update = s; renderUpdate(); }).catch(() => {});
  }
}

document.getElementById("btnUpdate").onclick = () => {
  renderUpdate();
  document.getElementById("updateModal").showModal();
  const u = state.update || {};
  if (!u.latest && (!u.status || u.status === "idle" || u.status === "error")) {
    triggerUpdateCheck();
  }
};
document.getElementById("btnCheckUpdate").onclick = () => triggerUpdateCheck();
document.getElementById("btnOpenRelease").onclick = () => {
  const u = state.update || {};
  const url = (u.latest && u.latest.releaseUrl) || u.releasesUrl || "https://github.com/LGD0221/uestc-energy-monitor/releases";
  window.open(url, "_blank", "noopener,noreferrer");
};
document.getElementById("btnApplyUpdate").onclick = async () => {
  const latest = (state.update && state.update.latest) || {};
  const target = latest.latestTag || "最新版本";
  if (!confirm(`确定从 GitHub 下载并更新到 ${target}？更新完成后程序将自动重启（配置与历史数据会完整保留）。`)) return;
  try {
    const res = await api("/api/update/apply", "POST");
    state.update = res;
    renderUpdate();
    toast(`开始下载 ${target}，请稍候…`);
  } catch (err) {
    toast(err.message);
  }
};
document.getElementById("btnExportData").onclick = () => {
  const redacted = document.getElementById("exportRedacted").checked;
  const mode = redacted ? "redacted" : "dpapi";
  const url = `/api/data/export?mode=${encodeURIComponent(mode)}&token=${encodeURIComponent(TOKEN)}`;
  window.open(url, "_blank");
  toast(redacted ? "已开始下载脱敏迁移包" : "已开始下载数据迁移包");
};
document.getElementById("btnImportData").onclick = async () => {
  const input = document.getElementById("importFile");
  const file = input.files && input.files[0];
  if (!file) {
    toast("请先选择 .zip 迁移包文件");
    return;
  }
  if (!confirm("导入将覆盖当前设置并合入历史记录，确定继续？")) return;
  const btn = document.getElementById("btnImportData");
  btn.disabled = true;
  try {
    const res = await fetch("/api/data/import", {
      method: "POST",
      headers: {
        "X-Session-Token": TOKEN,
        "Content-Type": "application/zip",
      },
      body: file,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    if (data.config) state.config = data.config;
    if (data.state) state.runtimeState = data.state;
    renderSettings();
    renderUsers();
    renderChannels();
    refreshHistory();
    document.getElementById("migrationModal").close();
    const extra = data.reenterSecretsHint ? "（跨机迁移请补填渠道密钥并重新登录）" : "";
    toast(`导入成功：合入 ${data.historyImported || 0} 条历史记录${extra}`);
  } catch (err) {
    toast(err.message);
  } finally {
    btn.disabled = false;
  }
};
document.getElementById("btnOpenDir").onclick = () =>
  api("/api/app/open-dir", "POST").catch(e => toast(e.message));
document.getElementById("btnClearLogs").onclick = () =>
  api("/api/logs/clear", "POST").then(() => { document.getElementById("logBox").textContent = ""; });
document.getElementById("btnSchedEnable").onclick = () =>
  api("/api/scheduler/enable", "POST", {
    scheduleUnit: document.getElementById("setScheduleUnit").value,
    scheduleInterval: document.getElementById("setScheduleInterval").value,
  })
    .then(s => { state.scheduler = s; renderScheduler(); toast("已注册/更新系统定时任务"); })
    .catch(e => toast(e.message));
document.getElementById("btnSchedDisable").onclick = () =>
  api("/api/scheduler/disable", "POST").then(s => { state.scheduler = s; renderScheduler(); toast("已取消系统定时任务"); }).catch(e => toast(e.message));

// ---------- 初始化与 SSE ----------
async function init() {
  const data = await api("/api/bootstrap");
  document.getElementById("version").textContent = "v" + data.version;
  state.config = data.config;
  state.runtimeState = data.state;
  state.monitor = data.monitor;
  state.scheduler = data.scheduler;
  state.update = data.update || null;
  renderSettings();
  renderUsers();
  renderChannels();
  renderMonitor();
  renderScheduler();
  renderUpdate();
  await refreshHistory();

  const box = document.getElementById("logBox");
  box.textContent = (data.logs || []).map(x => x.line).join("\n");
  box.scrollTop = box.scrollHeight;

  const es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
  let initialBootId = null;
  es.addEventListener("hello", ev => {
    const info = JSON.parse(ev.data);
    if (initialBootId === null) {
      initialBootId = info.bootId;
    } else if (info.dev && info.bootId !== initialBootId) {
      location.reload();
    }
  });
  es.addEventListener("reload", () => location.reload());
  es.addEventListener("log", ev => appendLog(JSON.parse(ev.data).line));
  es.addEventListener("tick", ev => {
    state.monitor.running = true;
    state.monitor.seconds = JSON.parse(ev.data).seconds;
    renderMonitor();
  });
  es.addEventListener("monitor", ev => {
    state.monitor = JSON.parse(ev.data);
    renderMonitor();
  });
  es.addEventListener("state", ev => {
    state.runtimeState = JSON.parse(ev.data);
    renderUsers();
    refreshHistory();
  });
  es.addEventListener("config", ev => {
    state.config = JSON.parse(ev.data);
    renderSettings();
    renderUsers();
    renderChannels();
    refreshHistory();
  });
  es.addEventListener("scheduler", ev => {
    state.scheduler = JSON.parse(ev.data);
    renderScheduler();
  });
  es.addEventListener("browser_login", ev => {
    const info = JSON.parse(ev.data);
    toast(info.message || (info.ok ? "浏览器登录成功" : "浏览器登录未完成"));
  });
  es.addEventListener("update", ev => {
    state.update = JSON.parse(ev.data);
    renderUpdate();
  });
}

init().catch(err => toast("初始化失败：" + err.message));
