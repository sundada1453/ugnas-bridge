const KEY_PW = 'pass' + 'word';
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

const NON_WEB_PORTS = new Set([53, 1053, 7890, 7891, 1080, 10808, 10809]);
const PAGE_META = {
  dashboard: ['运行', '仪表盘'],
  apps: ['运行', '应用清单'],
  sync: ['同步', '同步任务'],
  bookmarks: ['扩展', '书签'],
  settings: ['系统', '设置'],
};
const SRC_LABELS = {
  portMapping: '接口发现',
  'container-scan': '自动扫描',
  'host-container': '宿主应用',
  'host-process': '宿主进程',
  manual: '手动绑定',
  unknown: '来源未知',
};
const STLABEL = {
  new: ['新增', 'ok'],
  update: ['更新', 'warn'],
  expired: ['过期', 'err'],
  unknown: ['待确认', 'warn'],
  same: ['无变化', ''],
};
const DISP = { skip: '跳过', trash: '移回收站', delete: '永久删除' };

let STATE = {
  page: '',
  booted: false,
  appsSub: 'discovered',
  appView: 'list',
  syncFilter: '',
  rows: [],
  sel: new Set(),
  dispose: {},
  stale: false,
  source: {},
  lastSnap: '',
  latestRunSnap: '',
  adminUnlocked: false,
  drawerPort: null,
};

let DASH = { health: {}, hd: {}, apps: [], cards: [], runs: [], devName: '绿联 NAS', devBase: '' };
let APPCACHE = [];
let CARDCACHE = [];
let HEALTHROWS = [];
let BMS = [];
let bmEditId = null;

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}
function srcLabel(s) {
  return SRC_LABELS[s] || s || '未知来源';
}
function fmtTime(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function int_(v) {
  return parseInt(v, 10);
}
function abbr(name) {
  const clean = String(name || '?').replace(/[^a-zA-Z0-9\u4e00-\u9fa5]/g, '');
  if (!clean) return '?';
  return clean.slice(0, 2).toUpperCase();
}
function icTone(name) {
  let h = 0;
  for (const ch of String(name || 'app')) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `ic-${h % 6}`;
}
function iconCell(icon, name) {
  const fb = esc(abbr(name));
  if (!icon) return fb;
  return `<img src="${esc(icon)}" data-fb="${fb}" onerror="this.parentElement.classList.remove('has-img');this.parentElement.textContent=this.dataset.fb">`;
}
function copyText(text, label) {
  const done = () => toast(label || '已复制链接');
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
  } else {
    fallbackCopy(text, done);
  }
}
function fallbackCopy(text, cb) {
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;left:-9999px;top:-9999px';
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand('copy'); if (cb) cb(); } catch (e) { toast('复制失败，请手动复制'); }
  ta.remove();
}
let _toastTimer = null;
function toast(m) {
  const t = $('#toast');
  t.textContent = m;
  t.classList.add('show');
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => t.classList.remove('show'), 2500);
}

/* 统一 API 调用 + 401 会话过期处理 */
async function api(url, opt) {
  let r;
  try {
    r = await fetch(url, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opt || {}));
  } catch (e) {
    return { status: 0, body: { ok: false, success: false, error: '网络请求失败，请检查服务是否在线' } };
  }
  let j = {};
  try { j = await r.json(); } catch (e) {}
  if (r.status === 401 && !/^\/api\/(login|setup|session|setup\/status|health)$/.test(url)) {
    STATE.booted = false;
    $('#shell').classList.add('hide');
    $('#gate').classList.remove('hide');
    $('#gateMsg').className = 'msg err';
    $('#gateMsg').textContent = '登录状态已过期，请重新输入管理口令';
  }
  return { status: r.status, body: j };
}

/* ===== 密码显隐绑定 ===== */
(function initPwToggles() {
  $$('.pw-eye').forEach((btn) => {
    const inp = document.getElementById(btn.dataset.pwFor);
    if (!inp) return;
    inp.type = KEY_PW;
    btn.onclick = () => {
      const showPlain = inp.type === KEY_PW;
      inp.type = showPlain ? 'text' : KEY_PW;
      btn.textContent = showPlain ? '隐藏' : '显示';
    };
  });
})();

/* ===== 自定义确认 / 输入弹窗 ===== */
function openDialog(opts) {
  return new Promise((resolve) => {
    $('#dlgTitle').textContent = opts.title || '确认操作';
    $('#dlgBody').textContent = opts.body || '';
    const inp = $('#dlgInput');
    const err = $('#dlgErr');
    err.textContent = '';
    if (opts.prompt) {
      inp.classList.remove('hide');
      inp.value = opts.defaultValue || '';
      inp.placeholder = opts.placeholder || '请输入…';
    } else {
      inp.classList.add('hide');
    }
    const okBtn = $('#dlgOk');
    okBtn.textContent = opts.confirmText || '确认';
    okBtn.className = 'btn ' + (opts.danger ? 'danger' : 'primary');
    $('#dlgModal').classList.remove('hide');
    if (opts.prompt) setTimeout(() => inp.focus(), 30);

    const finish = (val) => {
      $('#dlgModal').classList.add('hide');
      okBtn.onclick = null;
      $('#dlgCancel').onclick = null;
      $('#dlgCloseX').onclick = null;
      inp.onkeydown = null;
      resolve(val);
    };
    okBtn.onclick = () => {
      if (opts.prompt) {
        const v = inp.value.trim();
        if (!v) { err.className = 'msg err'; err.textContent = '名称不能为空'; return; }
        finish(v);
      } else {
        finish(true);
      }
    };
    $('#dlgCancel').onclick = () => finish(opts.prompt ? null : false);
    $('#dlgCloseX').onclick = () => finish(opts.prompt ? null : false);
    inp.onkeydown = (e) => { if (e.key === 'Enter') okBtn.click(); };
  });
}

/* ===== 顶部操作按钮按页面切换 ===== */
function renderTopActions(page) {
  const host = $('#topActions');
  if (page === 'dashboard') {
    host.innerHTML = `<button type="button" class="btn" id="btnHealthRun">立即探测</button>`;
    $('#btnHealthRun').onclick = runHealthProbe;
  } else if (page === 'apps') {
    host.innerHTML = `<button type="button" class="btn" id="btnManual">手动绑定端口</button>
      <button type="button" class="btn primary" id="btnDiscover">一键发现</button>`;
    $('#btnManual').onclick = () => { $('#modal').classList.remove('hide'); renderManualPreview(); };
    $('#btnDiscover').onclick = runDiscover;
  } else if (page === 'sync') {
    host.innerHTML = `<button type="button" class="btn" id="btnPreview">刷新四态预览</button>`;
    $('#btnPreview').onclick = () => loadPreview();
  } else if (page === 'bookmarks') {
    host.innerHTML = `<button type="button" class="btn" id="btnBmFixIcons">补图标</button>
      <button type="button" class="btn" id="btnBmSync">同步到面板</button>
      <button type="button" class="btn primary" id="btnBmAdd">＋ 添加书签</button>`;
    $('#btnBmFixIcons').onclick = runBmFixIcons;
    $('#btnBmSync').onclick = runBmSync;
    $('#btnBmAdd').onclick = () => bmEdit(null);
  } else {
    host.innerHTML = `<button type="button" class="btn" id="btnRefreshCfg">刷新状态</button>`;
    $('#btnRefreshCfg').onclick = async () => { await Promise.all([loadCfgForm(), loadTargetGroup2(), loadSsoForm(), renderDevList()]); toast('设置状态已刷新'); };
  }
}

/* ===== 导航切换（无重复触发） ===== */
function toggleSidebar(open) {
  $('#sidebar').classList.toggle('open', open);
  $('#sbMask').classList.toggle('show', open);
}
$('#sbOpen').onclick = () => toggleSidebar(true);
$('#sbClose').onclick = () => toggleSidebar(false);
$('#sbMask').onclick = () => toggleSidebar(false);

function show(id, forceReload) {
  if (!PAGE_META[id]) id = 'dashboard';
  toggleSidebar(false);
  closePopover();
  $$('.page').forEach((p) => p.classList.toggle('hide', p.id !== 'page-' + id));
  $$('.nav-item[data-page]').forEach((b) => b.classList.toggle('on', b.dataset.page === id));
  $$('.mtabs button[data-page]').forEach((b) => b.classList.toggle('on', b.dataset.page === id));
  const [grp, cur] = PAGE_META[id];
  $('#breadcrumb').innerHTML = `<span class="bc-group">${grp}</span><span class="bc-sep">/</span><span class="bc-cur">${cur}</span>`;
  renderTopActions(id);

  const samePage = STATE.page === id;
  STATE.page = id;
  if (location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
  window.scrollTo(0, 0);

  if (!STATE.booted) return;
  if (id === 'dashboard' && (!samePage || forceReload)) loadDashboard();
  if (id === 'apps') renderApps();
  if (id === 'bookmarks' && (!samePage || forceReload || !BMS.length)) loadBookmarks();
}

$$('.nav-item[data-page], .mtabs button[data-page]').forEach((btn) => {
  btn.onclick = () => show(btn.dataset.page);
});
$('#sbCard').onclick = () => show('dashboard');
$('#sbCard').onkeydown = (e) => { if (e.key === 'Enter') show('dashboard'); };
window.addEventListener('hashchange', () => {
  if (!STATE.booted) return;
  const h = location.hash.replace('#', '');
  if (PAGE_META[h] && h !== STATE.page) show(h);
});

/* ===== 登录门 ===== */
(async function bootGate() {
  const r = await api('/api/setup/status');
  window._setup = !!(r.body && r.body.needs_setup);
  $('#gateSub').textContent = window._setup ? '首次部署：设置管理口令' : '登录管理台';
  $('#gateBtn').textContent = window._setup ? '设置并进入' : '登录';
  const s = await api('/api/session');
  if (s.body && s.body.authed) enter();
})();

async function submitGate() {
  const pw = $('#pw').value.trim();
  if (pw.length < 8) {
    $('#gateMsg').className = 'msg err';
    $('#gateMsg').textContent = '口令至少 8 位';
    return;
  }
  const body = {};
  body[KEY_PW] = pw;
  const r = await api(window._setup ? '/api/setup' : '/api/login', { method: 'POST', body: JSON.stringify(body) });
  if (r.body && r.body.ok) {
    $('#gateMsg').textContent = '';
    enter();
  } else {
    $('#gateMsg').className = 'msg err';
    $('#gateMsg').textContent = (r.body && r.body.error) || '口令验证失败';
  }
}
$('#gateBtn').onclick = submitGate;
$('#pw').onkeydown = (e) => { if (e.key === 'Enter') submitGate(); };
$('#logout').onclick = async () => {
  await api('/api/logout', { method: 'POST' });
  location.reload();
};

function enter() {
  $('#gate').classList.add('hide');
  $('#shell').classList.remove('hide');
  if (STATE.booted) return;
  STATE.booted = true;
  const h = (location.hash || '').replace('#', '');
  const target = PAGE_META[h] ? h : 'dashboard';
  show(target, true);
  // 若首屏非仪表盘，仍需加载基础数据支撑左栏概况卡与设置页
  if (target !== 'dashboard') loadDashboard();
  loadCfgForm();
  loadTargetGroups();
  loadSsoForm();
  loadBookmarksCount();
}

async function loadBookmarksCount() {
  const r = await api('/api/bookmarks');
  BMS = (r.body && r.body.bookmarks) || [];
  updateNavCounts();
}

function updateNavCounts() {
  const portCnt = expandApps().length;
  const ab = $('#navAppsCnt');
  ab.textContent = portCnt;
  ab.classList.toggle('hide', !portCnt);
  const bb = $('#navBmCnt');
  bb.textContent = BMS.length;
  bb.classList.toggle('hide', !BMS.length);
  const diffCnt = STATE.rows.filter((r) => r.state !== 'same').length;
  const sb = $('#navSyncCnt');
  sb.textContent = diffCnt;
  sb.classList.toggle('hide', !diffCnt);
}

/* ===== 左下角固定卡片 + Sparkline ===== */
function renderSidebarSummary(apps, cards, hd, healthOk) {
  const portSet = new Set();
  apps.forEach((x) => (x.ports || []).forEach((p) => portSet.add(p)));
  const totalPorts = Math.max(portSet.size, cards.length);
  const upTotal = hd.configured === false ? null : (hd.total || 0);
  const upN = hd.up || 0;
  const downN = hd.configured === false ? 0 : (hd.rows || []).filter((r) => r.up === 0).length;

  $('#sbCardVal').innerHTML = totalPorts ? `${cards.length} <span class="den">/ ${totalPorts}</span>` : '—';
  const rateEl = $('#sbCardRate');
  const noteEl = $('#sbCardNote');

  if (upTotal && upTotal > 0) {
    const pct = Math.round((upN / upTotal) * 100);
    rateEl.textContent = `可达率 ${pct}%`;
    if (downN > 0) {
      noteEl.className = 'sb-card-note warn';
      noteEl.textContent = `可达 ${upN}/${upTotal} · ${downN} 个异常`;
    } else {
      noteEl.className = 'sb-card-note';
      noteEl.textContent = `全部 ${upN}/${upTotal} 端口在线`;
    }
  } else {
    rateEl.textContent = '未探测';
    noteEl.className = 'sb-card-note muted';
    noteEl.textContent = hd.configured === false ? '未配置健康探测地址' : '尚未执行健康探测';
  }

  // 生成基于真实探测行的 Sparkline（无探测数据时仅画中性虚线）
  const rows = (hd.rows || []).slice().sort((a, b) => (a.port || 0) - (b.port || 0));
  const spark = $('#sbSpark');
  if (!rows.length) {
    spark.innerHTML = `<svg viewBox="0 0 180 26" preserveAspectRatio="none"><line x1="0" y1="18" x2="180" y2="18" stroke="#D1D5DB" stroke-width="1.3" stroke-dasharray="3 3"/></svg>`;
  } else {
    const step = Math.max(1, Math.floor(rows.length / 20));
    const pts = [];
    for (let i = 0; i < rows.length; i += step) {
      const r = rows[i];
      const lat = Math.min(40, Math.max(0, r.latency_ms || 0));
      const y = r.up ? (4 + Math.min(10, lat * 0.22)) : 23;
      pts.push(y);
    }
    if (pts.length === 1) pts.push(pts[0]);
    const w = 180;
    const coords = pts.map((y, idx) => [Number(((idx / (pts.length - 1)) * w).toFixed(1)), Number(y.toFixed(1))]);
    const lineD = coords.map((p, i) => `${i === 0 ? 'M' : 'L'}${p[0]},${p[1]}`).join(' ');
    const areaD = `${lineD} L${w},26 L0,26 Z`;
    const stroke = downN > 0 ? '#D97706' : '#16A34A';
    const fill = downN > 0 ? 'rgba(217,119,6,0.12)' : 'rgba(22,163,74,0.12)';
    spark.innerHTML = `<svg viewBox="0 0 ${w} 26" preserveAspectRatio="none">
      <path d="${areaD}" fill="${fill}"/>
      <path d="${lineD}" fill="none" stroke="${stroke}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`;
  }

  // 左下角主状态点与 NAS 地址
  const dot = $('#sbDot');
  dot.className = 'dot ' + (healthOk ? (downN > 0 ? 'a' : 'g') : 'r');
  let hostTxt = '本地桥接';
  if (DASH.devBase) {
    try { hostTxt = new URL(DASH.devBase).hostname; } catch (e) { hostTxt = DASH.devBase; }
  }
  $('#sbHost').textContent = hostTxt;
}

/* ===== 仪表盘 ===== */
let _dashBusy = false;
async function loadDashboard() {
  if (_dashBusy) return;
  _dashBusy = true;
  try { await _loadDashboard(); } finally { _dashBusy = false; }
}

async function _loadDashboard() {
  const [h, d, a, c, rr, dv] = await Promise.all([
    api('/api/health'),
    api('/api/health/detail'),
    api('/api/apps'),
    api('/api/cards'),
    api('/api/sync/runs?limit=5'),
    api('/api/config/ugreen_devices'),
  ]);
  const apps = (a.body && a.body.apps) || [];
  const cards = (c.body && c.body.cards) || [];
  const hd = d.body || {};
  const runs = (rr.body && rr.body.runs) || [];

  APPCACHE = apps;
  CARDCACHE = cards;
  HEALTHROWS = hd.rows || [];

  const devs = (dv.body && dv.body.devices) || [];
  renderDevListFromData(devs);
  const curDev = devs.find((x) => x.current) || devs[0];
  DASH = {
    health: h.body || {},
    hd,
    apps,
    cards,
    runs,
    devName: curDev ? curDev.name : '绿联 NAS',
    devBase: curDev ? curDev.base : '',
  };
  const snapRun = runs.find((r) => r.snapshot_path);
  STATE.latestRunSnap = snapRun ? snapRun.snapshot_path : '';

  const upTotal = hd.configured === false ? null : (hd.total || 0);
  const upN = hd.up || 0;
  const downRows = (hd.configured === false ? [] : (hd.rows || [])).filter((r) => r.up === 0);
  const lastCheck = hd.rows && hd.rows.length ? fmtTime(Math.max(...hd.rows.map((r) => r.checked_at || 0))) : '尚未探测';

  // 1. 动态结论条
  const dashDot = $('#dashDot');
  const dashSub = $('#dashSub');
  const dashMeta = $('#dashMeta');
  const btnJumpDown = $('#btnJumpDown');
  if (!(h.body && h.body.ok)) {
    dashDot.className = 'dot r';
    dashSub.textContent = '桥接服务当前离线';
    dashMeta.textContent = '请检查容器运行状态';
    btnJumpDown.classList.add('hide');
  } else if (upTotal == null) {
    dashDot.className = 'dot off';
    dashSub.textContent = '未配置健康探测地址';
    dashMeta.textContent = '请到「设置 → 同步与健康偏好」填写 NAS 内网或 Tailscale 地址';
    btnJumpDown.classList.add('hide');
  } else if (!(hd.rows && hd.rows.length)) {
    dashDot.className = 'dot a';
    dashSub.textContent = '尚未执行健康探测';
    dashMeta.textContent = '点击右上角「立即探测」核验端口可达性';
    btnJumpDown.classList.add('hide');
  } else if (downRows.length > 0) {
    dashDot.className = 'dot a';
    dashSub.textContent = `需要关注：${downRows.length} 个端口不可达 · ${upN}/${upTotal} 可达`;
    dashMeta.textContent = `上次探测 ${lastCheck} · 其余正常服务可随时免登直达`;
    btnJumpDown.classList.remove('hide');
    btnJumpDown.onclick = jumpToDownApps;
  } else {
    dashDot.className = 'dot g';
    dashSub.textContent = `一切正常：全部 ${upN}/${upTotal} 个端口可达`;
    dashMeta.textContent = `上次探测 ${lastCheck} · Sun-Panel 与免登录通道均就绪`;
    btnJumpDown.classList.add('hide');
  }

  // 2. 3 张运行概况条（合并原三环与设备卡，零重复数字）
  const running = apps.filter((x) => (x.state || '').toLowerCase() === 'running').length;
  const iconN = cards.filter((x) => x.icon).length;
  const interval = (h.body && h.body.health_interval) || 300;
  const nasPct = apps.length ? Math.round((running / apps.length) * 100) : 0;
  const iconPct = cards.length ? Math.round((iconN / cards.length) * 100) : 0;
  const healthPct = upTotal ? Math.round((upN / upTotal) * 100) : 0;

  $('#devGrid').innerHTML = `
    <div class="ov-card">
      <div class="ov-top"><span class="ov-label">${esc(DASH.devName)}</span><span class="ov-sub mono">${esc(DASH.devBase || '未配置')}</span></div>
      <div class="ov-main"><span class="ov-val">${running}<span class="den"> / ${apps.length}</span></span><span class="ov-cap">容器运行 · 已纳管 ${cards.length}</span></div>
      <div class="ov-bar"><i class="g" style="width:${nasPct}%"></i></div>
      <div class="ov-foot"><span><span class="dot ${DASH.devBase ? 'g' : 'off'}"></span> ${DASH.devBase ? '凭据已加密' : '待配置'}</span><button type="button" class="btn-link" id="goDevSet">设置 ›</button></div>
    </div>
    <div class="ov-card">
      <div class="ov-top"><span class="ov-label">Sun-Panel 面板</span><span class="ov-sub">${(h.body && h.body.configured && h.body.configured.sunpanel) ? '已连接' : '未配置'}</span></div>
      <div class="ov-main"><span class="ov-val">${iconN}<span class="den"> / ${cards.length}</span></span><span class="ov-cap">已有图标 · 待补 ${Math.max(0, cards.length - iconN)}</span></div>
      <div class="ov-bar"><i style="width:${iconPct}%"></i></div>
      <div class="ov-foot"><span><span class="dot ${(h.body && h.body.configured && h.body.configured.sunpanel) ? 'g' : 'off'}"></span> 四态同步就绪</span><button type="button" class="btn-link" id="goSync4">同步 ›</button></div>
    </div>
    <div class="ov-card">
      <div class="ov-top"><span class="ov-label">桥接与端口探测</span><span class="ov-sub">v${esc((h.body && h.body.version) || '2.1.1')} · ${interval}s</span></div>
      <div class="ov-main"><span class="ov-val">${upTotal == null ? '—' : upN}<span class="den">${upTotal == null ? '' : ' / ' + upTotal}</span></span><span class="ov-cap">${upTotal == null ? '未探测' : `可达率 ${healthPct}%`}</span></div>
      <div class="ov-bar"><i class="${downRows.length ? 'a' : 'g'}" style="width:${upTotal == null ? 0 : healthPct}%"></i></div>
      <div class="ov-foot"><span><span class="dot ${h.body && h.body.ok ? (downRows.length ? 'a' : 'g') : 'r'}"></span> ${h.body && h.body.ok ? '服务运行中' : '离线'}</span><span class="tnum">${lastCheck}</span></div>
    </div>`;

  // 3. 快速直达（先按应用聚合并优先 Web 端口，再 slice 8 铺满）
  const cardByPort = {};
  cards.forEach((x) => { cardByPort[x.port] = x; });
  const appMetaByPort = {};
  apps.forEach((x) => (x.ports || []).forEach((p) => { appMetaByPort[p] = x; }));

  const upRows = (hd.configured !== false && hd.rows) ? hd.rows.filter((r) => r.up) : [];
  const portScore = (p) => {
    let s = p >= 2000 ? 20 : (p >= 1000 ? 10 : 0);
    if (NON_WEB_PORTS.has(p)) s -= 15;
    if (cardByPort[p]) s += 5;
    return s;
  };
  const byApp = new Map();
  upRows.forEach((r) => {
    const cd = cardByPort[r.port] || {};
    const k = (cd.title || r.app || ('p' + r.port)).toLowerCase();
    const entry = byApp.get(k);
    if (!entry) {
      byApp.set(k, { row: r, count: 1 });
    } else {
      entry.count += 1;
      if (portScore(r.port) > portScore(entry.row.port)) entry.row = r;
    }
  });
  let quick = [...byApp.values()].slice(0, 8);
  if (!quick.length) {
    const seen = new Set();
    cards.forEach((x) => {
      const k = (x.title || x.only_name || '').toLowerCase();
      if (seen.has(k) || quick.length >= 8) return;
      seen.add(k);
      quick.push({ row: { port: x.port, app: x.title || x.only_name, up: null, latency_ms: null }, count: 1 });
    });
  }

  $('#quickGrid').innerHTML = quick.map(({ row: r, count }) => {
    const card = cardByPort[r.port] || {};
    const appMeta = appMetaByPort[r.port] || {};
    const name = card.title || r.app || ('ugnas-' + r.port);
    const st = r.up === 1 ? 'up' : (r.up === 0 ? 'down' : 'off');
    const stTxt = r.up === 1 ? '在线' : (r.up === 0 ? '不可达' : '未探测');
    const lat = r.up === 1 && r.latency_ms != null ? ` · ${r.latency_ms}ms` : '';
    const extraPorts = count > 1 ? ` · 共 ${count} 个端口` : '';
    return `<div class="mrow clickable" data-drawer="${r.port}">
      <div class="app-ic ${card.icon ? 'has-img' : icTone(name)}">${iconCell(card.icon, name)}</div>
      <div class="mrow-main">
        <div class="mrow-title"><span class="mrow-name">${esc(name)}</span><span class="mrow-port">:${r.port}</span></div>
        <div class="mrow-sub">${srcLabel(appMeta.source)} · ${card.only_name ? '已同步面板' : '待同步'}${lat}${extraPorts}</div>
      </div>
      <div class="mrow-right">
        <span class="st-badge ${st}"><span class="dot ${st === 'up' ? 'g' : (st === 'down' ? 'r' : 'off')}"></span>${stTxt}</span>
        <button type="button" class="btn sm" data-open="${r.port}">直达 ↗</button>
        <span class="chev">›</span>
      </div>
    </div>`;
  }).join('') || '<div class="empty-row">暂无可直达应用，请先前往「应用清单」执行一键发现</div>';

  // 4. 需要关注的异常端口（全绿自动隐藏）
  const aCard = $('#anomalyCard');
  if (downRows.length) {
    aCard.classList.remove('hide');
    $('#anomalyCnt').textContent = downRows.length;
    $('#anomalyHint').textContent = `共 ${downRows.length} 个端口异常 · 点击行查看详情`;
    const previewDown = downRows.slice(0, 6);
    $('#anomalyList').innerHTML = previewDown.map((r) => {
      const cd = cardByPort[r.port] || {};
      const appMeta = appMetaByPort[r.port] || {};
      const name = cd.title || r.app || ('端口 ' + r.port);
      return `<div class="mrow clickable" data-drawer="${r.port}">
        <div class="app-ic ${cd.icon ? 'has-img' : icTone(name)}">${iconCell(cd.icon, name)}</div>
        <div class="mrow-main">
          <div class="mrow-title"><span class="mrow-name">${esc(name)}</span><span class="mrow-port">:${r.port}</span></div>
          <div class="mrow-sub">${srcLabel(appMeta.source)} · ${cd.only_name ? '已同步面板' : '待同步'} · 上次探测 ${fmtTime(r.checked_at)}</div>
        </div>
        <div class="mrow-right">
          <span class="st-badge red"><span class="dot r"></span>不可达</span>
          <button type="button" class="btn sm danger-ghost" data-open="${r.port}">仍打开 ↗</button>
          <span class="chev">›</span>
        </div>
      </div>`;
    }).join('') + (downRows.length > 6 ? `<div class="fold" id="foldMoreDown"><span>还有 ${downRows.length - 6} 个不可达端口</span><span>在应用清单中查看全部 ›</span></div>` : '');
    const fmd = $('#foldMoreDown');
    if (fmd) fmd.onclick = jumpToDownApps;
  } else {
    aCard.classList.add('hide');
  }

  // 5. 最近同步记录
  $('#runsList').innerHTML = runs.length ? runs.map((r) => {
    const snapName = r.snapshot_path ? r.snapshot_path.split('/').pop() : '无快照';
    return `<div class="mrow">
      <div class="mrow-main">
        <div class="mrow-title"><span class="mrow-name">${esc(r.mode || '同步执行')}</span><span class="mrow-port">${fmtTime(r.ts)}</span></div>
        <div class="mrow-sub">执行 ${r.total || 0} 项 · 成功 ${r.ok || 0} · 失败 ${r.fail || 0} · ${esc(snapName)}</div>
      </div>
      <div class="mrow-right">
        <span class="pill ${r.fail ? 'err' : 'ok'}">${r.fail ? `${r.fail} 项失败` : '全部成功'}</span>
        ${r.snapshot_path ? `<button type="button" class="btn sm" data-snap-rb="${esc(r.snapshot_path)}">回滚</button>` : ''}
      </div>
    </div>`;
  }).join('') : '<div class="empty-row">暂无同步记录，可前往「同步任务」刷新四态预览</div>';

  $$('#page-dashboard [data-open]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); window.open('/open/' + b.dataset.open, '_blank'); };
  });
  $$('#page-dashboard [data-drawer]').forEach((row) => {
    row.onclick = () => openAppDrawer(int_(row.dataset.drawer));
  });
  $$('#runsList [data-snap-rb]').forEach((b) => {
    b.onclick = () => confirmAndRollback(b.dataset.snapRb);
  });

  if ($('#goDevSet')) $('#goDevSet').onclick = () => show('settings');
  if ($('#goSync4')) $('#goSync4').onclick = () => show('sync');
  if ($('#goSync2')) $('#goSync2').onclick = () => show('sync');
  if ($('#goSyncAnom')) $('#goSyncAnom').onclick = () => show('sync');
  if ($('#goAppsDown')) $('#goAppsDown').onclick = jumpToDownApps;

  renderSidebarSummary(apps, cards, hd, !!(h.body && h.body.ok));
  updateNavCounts();
  if (!document.getElementById('page-apps').classList.contains('hide')) renderApps();
}

function jumpToDownApps() {
  STATE.appsSub = 'discovered';
  $('#fHealth').value = 'down';
  show('apps');
}

async function runHealthProbe() {
  const m = $('#healthMsg');
  m.className = 'msg-inline';
  m.textContent = '探测中…';
  const r = await api('/api/health/run', { method: 'POST' });
  const b = r.body || {};
  if (b.configured === false) {
    m.className = 'msg-inline err';
    m.textContent = b.error || '未配置探测地址';
  } else {
    m.className = 'msg-inline ok';
    m.textContent = `完成：可达 ${b.up || 0} / ${b.total || 0}`;
  }
  await loadDashboard();
  if (STATE.drawerPort != null) openAppDrawer(STATE.drawerPort);
}

/* ===== 应用清单（列表默认 / 卡片 / 表格 + 待纳管候选） ===== */
function healthRowOf(port) {
  return HEALTHROWS.find((x) => x.port === port) || null;
}
function healthOf(port) {
  const r = healthRowOf(port);
  return r ? (r.up ? 'up' : 'down') : 'off';
}
function expandApps() {
  const cardByPort = {};
  CARDCACHE.forEach((x) => { cardByPort[x.port] = x; });
  const out = [];
  APPCACHE.forEach((x) => (x.ports || []).forEach((p) => {
    const card = cardByPort[p] || {};
    const hr = healthRowOf(p);
    out.push({
      name: card.title || x.name,
      rawName: x.name,
      port: p,
      src: x.source,
      state: x.state,
      net: x.net,
      container_id: x.container_id,
      discovered_at: x.discovered_at,
      managed: !!cardByPort[p],
      card,
      icon: card.icon || '',
      health: hr ? (hr.up ? 'up' : 'down') : 'off',
      latency_ms: hr ? hr.latency_ms : null,
      checked_at: hr ? hr.checked_at : null,
    });
  }));
  return out;
}

function setAppsSub(sub) {
  STATE.appsSub = sub;
  $$('#appsSubTabs .seg-tab').forEach((b) => b.classList.toggle('on', b.dataset.sub === sub));
  $('#appsSubDiscovered').classList.toggle('hide', sub !== 'discovered');
  $('#appsSubCandidates').classList.toggle('hide', sub !== 'candidates');
}
$$('#appsSubTabs .seg-tab').forEach((b) => {
  b.onclick = () => setAppsSub(b.dataset.sub);
});

function renderApps() {
  setAppsSub(STATE.appsSub);
  const allExpanded = expandApps();
  $('#cntDiscovered').textContent = allExpanded.length;

  const q = ($('#appFilter').value || '').trim().toLowerCase();
  const fh = $('#fHealth').value;
  const fs = $('#fSrc').value;
  const sortMode = $('#fSort').value || 'down_first';

  const list = allExpanded.filter((x) => {
    if (fh && x.health !== fh) return false;
    if (fs && x.src !== fs) return false;
    if (q && !(x.name.toLowerCase().includes(q) || String(x.port).includes(q))) return false;
    return true;
  });

  const healthWeight = { down: 0, off: 1, up: 2 };
  list.sort((a, b) => {
    if (sortMode === 'down_first') {
      const d = healthWeight[a.health] - healthWeight[b.health];
      if (d !== 0) return d;
      return a.port - b.port;
    }
    if (sortMode === 'name_asc') return a.name.localeCompare(b.name);
    return a.port - b.port;
  });

  $('#appCount').textContent = `显示 ${list.length} / ${allExpanded.length} 个端口 · 点击整行打开详情抽屉 · 点击「直达 ↗」免登录进入`;

  $('#appList').classList.toggle('hide', STATE.appView !== 'list');
  $('#appCards').classList.toggle('hide', STATE.appView !== 'card');
  $('#appTableWrap').classList.toggle('hide', STATE.appView !== 'table');
  $('#vwList').classList.toggle('on', STATE.appView === 'list');
  $('#vwCard').classList.toggle('on', STATE.appView === 'card');
  $('#vwTable').classList.toggle('on', STATE.appView === 'table');

  // 1. Magpie 四段式列表视图（默认）
  $('#appList').innerHTML = list.map((x) => {
    const stTxt = x.health === 'up' ? '可达' : (x.health === 'down' ? '不可达' : '未探测');
    const stCls = x.health === 'up' ? 'up' : (x.health === 'down' ? 'red' : 'off');
    const lat = x.health === 'up' && x.latency_ms != null ? ` · ${x.latency_ms}ms` : '';
    return `<div class="mrow clickable" data-drawer="${x.port}">
      <div class="app-ic ${x.icon ? 'has-img' : icTone(x.name)}">${iconCell(x.icon, x.name)}</div>
      <div class="mrow-main">
        <div class="mrow-title">
          <span class="mrow-name" title="${esc(x.name)}">${esc(x.name)}</span>
          <span class="mrow-port">:${x.port}</span>
        </div>
        <div class="mrow-sub">${srcLabel(x.src)} · ${x.managed ? '已同步面板' : '待同步'}${lat}</div>
      </div>
      <div class="mrow-right">
        <span class="st-badge ${stCls}"><span class="dot ${x.health === 'up' ? 'g' : (x.health === 'down' ? 'r' : 'off')}"></span>${stTxt}</span>
        <button type="button" class="btn sm ${x.health === 'down' ? 'danger-ghost' : ''}" data-open="${x.port}">${x.health === 'down' ? '仍打开 ↗' : '直达 ↗'}</button>
        <button type="button" class="icon-btn" data-menu="${x.port}" aria-label="更多操作">···</button>
        <span class="chev">›</span>
      </div>
    </div>`;
  }).join('') || '<div class="empty-row">当前筛选条件下暂无匹配应用，点击右上「一键发现」或清空筛选</div>';

  // 2. 极简白卡片视图
  $('#appCards').innerHTML = list.map((x) => {
    const stTxt = x.health === 'up' ? '可达' : (x.health === 'down' ? '异常' : '未探测');
    const stCls = x.health === 'up' ? 'ok' : (x.health === 'down' ? 'err' : 'warn');
    return `<div class="acard">
      <div class="acard-head" data-drawer="${x.port}">
        <div class="app-ic lg ${x.icon ? 'has-img' : icTone(x.name)}">${iconCell(x.icon, x.name)}</div>
        <div class="acard-info">
          <div class="acard-nm"><span class="acard-nm-t" title="${esc(x.name)}">${esc(x.name)}</span><span class="acard-nm-p">:${x.port}</span></div>
          <div class="acard-ds">${srcLabel(x.src)} · ${x.managed ? '已同步面板' : '待同步'}</div>
        </div>
      </div>
      <div class="acard-foot">
        <span class="pill ${stCls}"><span class="dot ${x.health === 'up' ? 'g' : (x.health === 'down' ? 'r' : 'off')}"></span>${stTxt}</span>
        <div class="acard-acts">
          <button type="button" class="btn sm ${x.health === 'down' ? 'danger-ghost' : ''}" data-open="${x.port}">${x.health === 'down' ? '仍打开 ↗' : '直达 ↗'}</button>
          <button type="button" class="icon-btn" data-menu="${x.port}" aria-label="更多">···</button>
        </div>
      </div>
    </div>`;
  }).join('') || '<div class="empty-row">暂无应用</div>';

  // 3. 完整 6 列表格视图
  $('#appRows').innerHTML = list.map((x) => {
    const stHtml = x.health === 'up'
      ? '<span class="st-badge up"><span class="dot g"></span>可达</span>'
      : (x.health === 'down' ? '<span class="st-badge red"><span class="dot r"></span>异常</span>' : '<span class="st-badge off"><span class="dot off"></span>未探测</span>');
    return `<tr class="clickable" data-drawer="${x.port}">
      <td><b>${esc(x.name)}</b></td>
      <td class="mono">${x.port}</td>
      <td>${stHtml}</td>
      <td>${x.managed ? '<span class="pill blue">已同步面板</span>' : '<span class="pill">待同步</span>'}</td>
      <td style="color:var(--muted);font-size:.82rem">${srcLabel(x.src)}</td>
      <td>
        <div style="display:flex;gap:6px">
          <button type="button" class="btn sm ${x.health === 'down' ? 'danger-ghost' : ''}" data-open="${x.port}">${x.health === 'down' ? '仍打开' : '直达'}</button>
          <button type="button" class="btn sm" data-copy="${x.port}">复制</button>
        </div>
      </td>
    </tr>`;
  }).join('') || '<tr><td colspan="6" class="empty-row">暂无应用</td></tr>';

  $$('#page-apps [data-open]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); window.open('/open/' + b.dataset.open, '_blank'); };
  });
  $$('#page-apps [data-copy]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); copyAppUrl(int_(b.dataset.copy)); };
  });
  $$('#page-apps [data-menu]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); openRowPopover(b, int_(b.dataset.menu)); };
  });
  $$('#page-apps [data-drawer]').forEach((el) => {
    el.onclick = () => openAppDrawer(int_(el.dataset.drawer));
  });
}

function copyAppUrl(port) {
  const card = CARDCACHE.find((x) => x.port === port);
  const url = (card && card.url) ? card.url : `${location.origin}/open/${port}`;
  copyText(url, `已复制端口 :${port} 直达链接`);
}

$('#appFilter').oninput = renderApps;
$('#fHealth').onchange = renderApps;
$('#fSrc').onchange = renderApps;
$('#fSort').onchange = renderApps;
$('#vwList').onclick = () => { STATE.appView = 'list'; renderApps(); };
$('#vwCard').onclick = () => { STATE.appView = 'card'; renderApps(); };
$('#vwTable').onclick = () => { STATE.appView = 'table'; renderApps(); };

/* 就地 Popover 菜单 */
function closePopover() {
  const pop = $('#rowPopover');
  pop.classList.add('hide');
  pop.innerHTML = '';
}
function openRowPopover(anchor, port) {
  const pop = $('#rowPopover');
  pop.innerHTML = `
    <button type="button" data-act="open">免登录直达 ↗</button>
    <button type="button" data-act="copy">复制直达链接</button>
    <button type="button" data-act="detail">查看应用详情</button>
    <button type="button" data-act="sync">前往同步任务</button>`;
  pop.classList.remove('hide');
  const r = anchor.getBoundingClientRect();
  const pw = pop.offsetWidth || 160;
  const ph = pop.offsetHeight || 140;
  const left = Math.max(8, Math.min(window.innerWidth - pw - 8, r.right - pw));
  const top = (r.bottom + ph + 10 > window.innerHeight) ? Math.max(8, r.top - ph - 6) : (r.bottom + 6);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;

  pop.querySelector('[data-act="open"]').onclick = () => { closePopover(); window.open('/open/' + port, '_blank'); };
  pop.querySelector('[data-act="copy"]').onclick = () => { closePopover(); copyAppUrl(port); };
  pop.querySelector('[data-act="detail"]').onclick = () => { closePopover(); openAppDrawer(port); };
  pop.querySelector('[data-act="sync"]').onclick = () => { closePopover(); show('sync'); };
}
document.addEventListener('click', (e) => {
  const pop = $('#rowPopover');
  if (!pop.classList.contains('hide') && !pop.contains(e.target) && !e.target.closest('[data-menu]')) {
    closePopover();
  }
});

/* ===== 440px 单应用详情抽屉 ===== */
function openAppDrawer(port) {
  const item = expandApps().find((x) => x.port === port);
  const card = CARDCACHE.find((x) => x.port === port) || {};
  const hr = healthRowOf(port);
  const name = (item && item.name) || card.title || ('端口 ' + port);
  const st = hr ? (hr.up ? 'up' : 'down') : 'off';
  const stTxt = st === 'up' ? '可达（探测正常）' : (st === 'down' ? '不可达（异常）' : '未探测');

  STATE.drawerPort = port;
  $('#drIcon').className = `app-ic lg ${card.icon ? 'has-img' : icTone(name)}`;
  $('#drIcon').innerHTML = iconCell(card.icon || '', name);
  $('#drName').textContent = name;
  $('#drSub').textContent = `端口 :${port} · 来源：${item ? srcLabel(item.src) : '面板快照'}`;

  $('#drBody').innerHTML = `
    <div class="dr-sec">
      <h4>实时连通性与直达入口</h4>
      <div class="dr-kv"><span class="k">健康状态</span><span class="v"><span class="st-badge ${st === 'down' ? 'red' : st}"><span class="dot ${st === 'up' ? 'g' : (st === 'down' ? 'r' : 'off')}"></span>${stTxt}</span></span></div>
      <div class="dr-kv"><span class="k">探测延迟</span><span class="v tnum">${st === 'up' && hr.latency_ms != null ? `${hr.latency_ms} ms` : '—'}</span></div>
      <div class="dr-kv"><span class="k">上次探测</span><span class="v tnum">${hr && hr.checked_at ? fmtTime(hr.checked_at) : '—'}</span></div>
      <div class="dr-kv"><span class="k">桥接路径</span><span class="v mono">/open/${port}</span></div>
      <div class="dr-acts">
        <button type="button" class="btn primary sm" id="drOpen">免登录直达 ↗</button>
        <button type="button" class="btn sm" id="drCopy">复制直达链接</button>
        <button type="button" class="btn sm" id="drProbe">立即探测</button>
      </div>
    </div>

    <div class="dr-sec">
      <h4>Sun-Panel 面板卡片状态</h4>
      <div class="dr-kv"><span class="k">托管状态</span><span class="v">${card.only_name ? '<span class="pill blue">已同步面板</span>' : '<span class="pill">待同步</span>'}</span></div>
      <div class="dr-kv"><span class="k">面板标题</span><span class="v">${esc(card.title || '—')}</span></div>
      <div class="dr-kv"><span class="k">唯一标识</span><span class="v mono">${esc(card.only_name || '—')}</span></div>
      <div class="dr-kv"><span class="k">图标状态</span><span class="v">${card.icon ? '已配置图标' : '未命中（使用字母徽章）'}</span></div>
      <div class="dr-acts">
        <button type="button" class="btn sm" id="drSync">前往同步任务 ›</button>
      </div>
    </div>

    <details class="dr-sec dr-tech">
      <summary>容器与底层技术信息 ▾</summary>
      <div class="dr-kv"><span class="k">容器名称</span><span class="v">${esc((item && item.rawName) || '—')}</span></div>
      <div class="dr-kv"><span class="k">运行状态</span><span class="v">${esc((item && item.state) || '—')}</span></div>
      <div class="dr-kv"><span class="k">网络模式</span><span class="v mono">${esc((item && item.net) || '—')}</span></div>
      <div class="dr-kv"><span class="k">发现时间</span><span class="v tnum">${item && item.discovered_at ? fmtTime(item.discovered_at) : '—'}</span></div>
      <div class="dr-kv"><span class="k">容器 ID</span><span class="v mono">${esc((item && item.container_id) || '—')}</span></div>
    </details>`;

  $('#drOpen').onclick = () => window.open('/open/' + port, '_blank');
  $('#drCopy').onclick = () => copyAppUrl(port);
  $('#drProbe').onclick = async () => {
    $('#drProbe').disabled = true;
    $('#drProbe').textContent = '探测中…';
    await runHealthProbe();
  };
  $('#drSync').onclick = () => { closeAppDrawer(); show('sync'); };

  $('#drawerBackdrop').classList.remove('hide');
  $('#appDrawer').classList.remove('hide');
}
function closeAppDrawer() {
  STATE.drawerPort = null;
  $('#drawerBackdrop').classList.add('hide');
  $('#appDrawer').classList.add('hide');
}
$('#drClose').onclick = closeAppDrawer;
$('#drawerBackdrop').onclick = closeAppDrawer;

/* ===== 一键发现与手动绑定 ===== */
async function runDiscover() {
  const box = $('#scanBox');
  const bar = $('#scanBar');
  const txt = $('#scanText');
  const pct = $('#scanPct');
  const btn = $('#btnDiscover');
  box.classList.remove('hide');
  if (btn) btn.disabled = true;

  const steps = [
    [15, '正在连接绿联（RSA 登录）…'],
    [40, '获取容器清单与运行状态…'],
    [70, '解析端口映射关系…'],
    [90, '环境变量与监听端口补充归属…'],
  ];
  let sec = 0;
  bar.style.width = '15%';
  pct.textContent = '15%';
  txt.textContent = `${steps[0][1]}（通常 1–3 分钟）`;

  const timer = setInterval(() => {
    sec += 3;
    const idx = Math.min(steps.length - 1, Math.floor(sec / 20));
    const st = steps[idx];
    bar.style.width = st[0] + '%';
    pct.textContent = st[0] + '%';
    txt.textContent = `${st[1]}（已耗时 ${sec}s）`;
  }, 3000);

  try {
    const r = await api('/api/discover/run', { method: 'POST' });
    const b = r.body || {};
    bar.style.width = '100%';
    pct.textContent = '100%';
    if (b.success) {
      const srcSummary = Object.entries(b.sources || {}).map(([k, v]) => `${srcLabel(k)} ${v}`).join(' · ');
      $('#appsMsg').className = 'inline-feedback ok';
      $('#appsMsg').textContent = `发现完成：共 ${b.count || 0} 个应用${srcSummary ? `（${srcSummary}）` : ''}`;
      toast(`发现完成：${b.count || 0} 个应用已入库`);
      await loadDashboard();
    } else {
      $('#appsMsg').className = 'inline-feedback err';
      $('#appsMsg').textContent = b.error || '发现失败';
    }
  } finally {
    clearInterval(timer);
    setTimeout(() => box.classList.add('hide'), 900);
    if (btn) btn.disabled = false;
  }
}

function parseManualLines() {
  const lines = $('#manualText').value.split(/\n|,/).map((s) => s.trim()).filter(Boolean);
  const ports = [];
  const names = {};
  const invalid = [];
  lines.forEach((l) => {
    const m = l.split(/\s+/);
    const p = parseInt(m[0], 10);
    if (!p || p < 1 || p > 65535) { invalid.push(m[0]); return; }
    if (!ports.includes(p)) ports.push(p);
    if (m[1]) names[p] = m[1];
  });
  return { ports, names, invalid };
}
function renderManualPreview() {
  const { ports, names, invalid } = parseManualLines();
  const chips = ports.map((p) => `<span class="pill ok">:${p}${names[p] ? ' · ' + esc(names[p]) : ''}</span>`);
  if (invalid.length) chips.push(`<span class="pill err">无效：${esc(invalid.join(','))}</span>`);
  $('#manualPreview').innerHTML = chips.join('');
}
$('#manualText').oninput = renderManualPreview;
$('#mCancel').onclick = () => $('#modal').classList.add('hide');
$('#mCloseX').onclick = () => $('#modal').classList.add('hide');
$('#mOk').onclick = async () => {
  const { ports, names, invalid } = parseManualLines();
  if (!ports.length) {
    $('#manualMsg').className = 'msg err';
    $('#manualMsg').textContent = invalid.length ? `端口不合法：${invalid.join(',')}` : '请先输入至少一个端口号';
    return;
  }
  const r = await api('/api/apps/manual', { method: 'POST', body: JSON.stringify({ ports, names }) });
  const b = r.body || {};
  if (b.success) {
    $('#manualMsg').className = 'msg ' + (b.added ? 'ok' : 'err');
    $('#manualMsg').textContent = `已添加 ${b.added} 个${b.skipped ? `，跳过重复 ${b.skipped} 个` : ''}${b.invalid && b.invalid.length ? `，非法端口 ${b.invalid.join(',')}` : ''}`;
    if (b.added) {
      setTimeout(() => { $('#modal').classList.add('hide'); $('#manualMsg').textContent = ''; }, 700);
    }
    loadDashboard();
  } else {
    $('#manualMsg').className = 'msg err';
    $('#manualMsg').textContent = b.error || '绑定失败';
  }
};

/* ===== 未纳管应用候选 ===== */
$('#btnScanCand').onclick = async () => {
  const box = $('#candBox');
  const m = $('#candMsg');
  m.className = 'inline-feedback';
  m.textContent = '扫描中…（正在对非托管 LISTEN 端口做 HTTP 标题探测）';
  box.innerHTML = '<div class="empty-row">探测中，请稍候…</div>';

  const r = await api('/api/discover/candidates');
  const b = r.body || {};
  if (!b.success) {
    m.className = 'inline-feedback err';
    m.textContent = b.error || '扫描失败';
    box.innerHTML = '<div class="empty-row">扫描失败，请确认探测地址与环境后重试</div>';
    return;
  }
  const cs = b.candidates || [];
  $('#cntCand').textContent = cs.length;
  m.className = 'inline-feedback ok';
  m.textContent = `已扫描 ${b.scanned || 0} 个端口，发现 ${cs.length} 个未纳管候选`;

  box.innerHTML = cs.length ? cs.map((x) => {
    const title = x.title || ('端口 ' + x.port);
    return `<div class="mrow">
      <div class="app-ic ${icTone(title)}">${esc(abbr(title))}</div>
      <div class="mrow-main">
        <div class="mrow-title">
          <span class="mrow-name">${esc(title)}</span>
          <span class="mrow-port">:${x.port}</span>
          ${x.infra ? '<span class="pill">基础设施</span>' : ''}
          ${x.known_container ? '<span class="pill warn">容器已知未建卡</span>' : ''}
        </div>
        <div class="mrow-sub">${esc((x.scheme || 'http').toUpperCase())} ${esc(x.status || '')}</div>
      </div>
      <div class="mrow-right">
        <button type="button" class="btn sm primary" data-adopt="${x.port}" data-title="${esc(title)}">一键纳管</button>
        <button type="button" class="btn sm" data-ign="${x.port}">忽略</button>
      </div>
    </div>`;
  }).join('') : '<div class="empty-row">所有探测到的 HTTP 应用均已纳管 ✔</div>';

  $$('#candBox [data-adopt]').forEach((el) => {
    el.onclick = async () => {
      el.disabled = true;
      el.textContent = '纳管中…';
      const rr = await api('/api/sync/adopt', { method: 'POST', body: JSON.stringify({ port: int_(el.dataset.adopt), title: el.dataset.title }) });
      const bb = rr.body || {};
      if (bb.success) {
        toast(`已纳管端口 :${el.dataset.adopt}`);
        el.closest('.mrow').remove();
        loadDashboard();
      } else {
        el.disabled = false;
        el.textContent = '一键纳管';
        toast(bb.error || `纳管失败（HTTP ${rr.status}）`);
      }
    };
  });
  $$('#candBox [data-ign]').forEach((el) => {
    el.onclick = async () => {
      await api('/api/discover/candidates/ignore', { method: 'POST', body: JSON.stringify({ port: int_(el.dataset.ign) }) });
      el.closest('.mrow').remove();
      toast('已忽略，后续扫描不再显示');
    };
  });
};

/* ===== 同步任务（五态 + 筛选 + 自定义二次确认 + 跨刷新回滚） ===== */
$('#btnEmptyPreview').onclick = () => loadPreview();

async function loadPreview(keepMsg) {
  if (!keepMsg) {
    $('#syncMsg').className = 'inline-feedback';
    $('#syncMsg').textContent = '正在读取面板卡片与 NAS 现状…';
  }
  const r = await api('/api/sync/preview', { method: 'POST' });
  const b = r.body || {};
  if (!b.success) {
    $('#syncMsg').className = 'inline-feedback err';
    $('#syncMsg').textContent = b.error || '预览失败';
    return;
  }
  STATE.rows = b.rows || [];
  STATE.sel = new Set();
  STATE.dispose = {};
  STATE.syncFilter = '';
  STATE.stale = !!(b.data_source && b.data_source.stale);
  STATE.source = b.data_source || {};

  if (STATE.stale) {
    $('#syncSrc').className = 'inline-feedback err';
    $('#syncSrc').textContent = '⚠ 数据源：本地快照（可能过期）' + ((b.data_source.errors && b.data_source.errors.length) ? ('：' + b.data_source.errors.join('；')) : '') + ' —— 面板枚举恢复前禁止执行';
  } else {
    $('#syncSrc').className = 'inline-feedback ok';
    const cnt = (b.data_source && b.data_source.count) || 0;
    const un = (b.data_source && b.data_source.skipped_unmanaged) || 0;
    $('#syncSrc').textContent = `数据源：面板实时枚举（${cnt} 张托管卡）` + (un ? `；另有 ${un} 张面板个人卡不参与同步` : '');
  }
  renderSync(b.summary || countSummary());
  updateNavCounts();
  if (!keepMsg) $('#syncMsg').textContent = '';
}

function countSummary() {
  const s = { new: 0, update: 0, expired: 0, unknown: 0, same: 0 };
  STATE.rows.forEach((r) => { s[r.state] = (s[r.state] || 0) + 1; });
  return s;
}

function renderSync(sum) {
  const total = STATE.rows.length;
  const f = STATE.syncFilter;
  $('#chips').innerHTML = [
    ['', '全部', total],
    ['new', '新增', sum.new || 0],
    ['update', '更新', sum.update || 0],
    ['expired', '过期', sum.expired || 0],
    ['unknown', '待确认', sum.unknown || 0],
    ['same', '无变化', sum.same || 0],
  ].map(([k, lab, n]) => `<button type="button" class="chip ${f === k ? 'on' : ''}" data-sf="${k}">${lab} <b>${n}</b></button>`).join('');

  $$('#chips [data-sf]').forEach((c) => {
    c.onclick = () => { STATE.syncFilter = c.dataset.sf; renderSync(countSummary()); };
  });

  const order = f ? [f] : ['new', 'update', 'expired', 'unknown', 'same'];
  let html = '';
  order.forEach((st) => {
    const rows = STATE.rows.filter((r) => r.state === st);
    if (!rows.length) return;
    if (!f && st === 'same') {
      html += `<div class="fold" id="foldSame"><span>无变化 ${rows.length} 项（两边一致）</span><span>展开查看 ▾</span></div><div id="sameBox" class="hide">${rows.map(rowHtml).join('')}</div>`;
      return;
    }
    if (!f && st === 'unknown') {
      html += `<div class="fold" id="foldUnk"><span>待确认 ${rows.length} 项（证据不足，不会自动判死）</span><span>展开查看 ▾</span></div><div id="unkBox" class="hide">${rows.map(rowHtml).join('')}</div>`;
      return;
    }
    html += rows.map(rowHtml).join('');
  });

  const un = (STATE.source && STATE.source.unmanaged) || [];
  if (!f && un.length) {
    html += `<div class="fold" id="foldUnm"><span>非本桥托管 ${un.length} 张（非 /open/ 入口，只读不改不删）</span><span>展开查看 ▾</span></div><div id="unmBox" class="hide">` +
      un.slice(0, 50).map((u) => `<div class="syncrow same"><span style="width:16px;flex:none"></span><span class="nm">${esc(u.title || u.only_name || '(无名称)')}</span><span class="pt">${esc(u.port || '-')}</span><span class="pill">非托管</span><span class="spacer"></span><span class="rsn">${esc(u.reason || '')}</span></div>`).join('') +
      (un.length > 50 ? `<div class="fold">… 其余 ${un.length - 50} 张略</div>` : '') + `</div>`;
  }

  $('#syncPanel').innerHTML = html || '<div class="empty-row">当前筛选项无差异记录</div>';
  bindRows();
  updateFooter();
}

function rowHtml(r) {
  const [lab, cls] = STLABEL[r.state] || ['未知', ''];
  const checked = STATE.sel.has(r.only_name) ? 'checked' : '';
  const canCheck = r.state === 'new' || r.state === 'update' || r.state === 'expired';
  let extra = '';
  if (r.state === 'expired') {
    const cur = STATE.dispose[r.only_name] || 'skip';
    extra = `<select data-disp="${esc(r.only_name)}">` +
      ['skip', 'trash', 'delete'].map((v) => {
        const disabled = v === 'delete' && !STATE.adminUnlocked;
        const txt = disabled ? `${DISP[v]}（需解锁管理员）` : DISP[v];
        return `<option value="${v}" ${cur === v ? 'selected' : ''} ${disabled ? 'disabled' : ''}>${txt}</option>`;
      }).join('') + `</select>`;
  }
  const reason = (r.state === 'unknown' || r.state === 'expired') && r.reason
    ? `<span class="rsn" title="${esc(r.reason)}">${esc(r.reason)}</span>` : '';

  return `<div class="syncrow ${r.state}">
    ${canCheck ? `<input type="checkbox" data-sel="${esc(r.only_name)}" ${checked}>` : '<span style="width:16px;flex:none"></span>'}
    <span class="nm">${esc(r.title || r.only_name)}</span>
    <span class="pt">:${esc(r.port)}</span>
    <span class="pill ${cls}">${lab}</span>
    <span class="spacer"></span>
    ${reason}${extra}
  </div>`;
}

function bindRows() {
  $$('[data-sel]').forEach((cb) => {
    cb.onchange = () => {
      const k = cb.dataset.sel;
      cb.checked ? STATE.sel.add(k) : STATE.sel.delete(k);
      updateFooter();
    };
  });
  $$('[data-disp]').forEach((s) => {
    s.onchange = () => { STATE.dispose[s.dataset.disp] = s.value; };
  });
  const fs = $('#foldSame'); if (fs) fs.onclick = () => $('#sameBox').classList.toggle('hide');
  const fu = $('#foldUnk'); if (fu) fu.onclick = () => $('#unkBox').classList.toggle('hide');
  const fm = $('#foldUnm'); if (fm) fm.onclick = () => $('#unmBox').classList.toggle('hide');
}

function updateFooter() {
  const n = STATE.sel.size;
  const stale = !!STATE.stale;
  $('#btnApply').textContent = stale ? '执行同步（已阻止：数据源过期）' : `执行同步（${n} 项）`;
  $('#btnApply').disabled = !n || stale;
  $('#selInfo').textContent = n ? `已选 ${n} 项` : '未选择变更项';
}

$('#btnOnlyExp').onclick = () => {
  STATE.rows.filter((r) => r.state === 'expired').forEach((r) => STATE.sel.add(r.only_name));
  renderSync(countSummary());
};
$('#btnSelectAll').onclick = () => {
  const all = STATE.rows.filter((r) => r.state !== 'same' && r.state !== 'unknown');
  const isAll = all.length && all.every((r) => STATE.sel.has(r.only_name));
  all.forEach((r) => (isAll ? STATE.sel.delete(r.only_name) : STATE.sel.add(r.only_name)));
  renderSync(countSummary());
};

function friendlyRowLabel(onlyName) {
  const row = STATE.rows.find((r) => r.only_name === onlyName);
  if (!row) return onlyName;
  return `${row.title || row.only_name} (:${row.port})`;
}

$('#btnApply').onclick = async () => {
  const risky = [...STATE.sel]
    .map((on) => ({ on, disp: STATE.dispose[on] || 'skip' }))
    .filter((x) => x.disp === 'delete' || x.disp === 'trash');

  if (risky.length) {
    const del = risky.filter((x) => x.disp === 'delete').map((x) => friendlyRowLabel(x.on));
    const trash = risky.filter((x) => x.disp === 'trash').map((x) => friendlyRowLabel(x.on));
    let body = '本次同步包含不可逆或清理类的面板卡片变更：\n';
    if (del.length) body += `\n· 永久删除 ${del.length} 张卡：${del.slice(0, 5).join('、')}${del.length > 5 ? ' 等' : ''}\n  （面板中彻底移除，无法通过回滚恢复卡片本身）`;
    if (trash.length) body += `\n· 移入回收站 ${trash.length} 张卡：${trash.slice(0, 5).join('、')}${trash.length > 5 ? ' 等' : ''}`;
    const ok = await openDialog({
      title: '确认执行含清理操作的同步',
      body,
      confirmText: '确认执行',
      danger: del.length > 0,
    });
    if (!ok) return;
  }

  $('#syncMsg').className = 'inline-feedback';
  $('#syncMsg').textContent = '执行同步中…';
  const r = await api('/api/sync/apply', {
    method: 'POST',
    body: JSON.stringify({ selected: [...STATE.sel], dispose: STATE.dispose }),
  });
  const b = r.body || {};
  if (r.status === 200 && b.success) {
    STATE.lastSnap = b.snapshot || '';
    if (STATE.lastSnap) STATE.latestRunSnap = STATE.lastSnap;
    let txt = `同步完成：成功 ${b.ok}，失败 ${b.fail}，已生成快照`;
    let cls = 'ok';
    if (b.fail) {
      const errs = (b.results || []).filter((x) => !x.ok).slice(0, 3).map((x) => `${friendlyRowLabel(x.only_name)}: ${x.error || ''}`);
      txt += '；失败明细：' + errs.join(' | ');
      cls = 'err';
    }
    if (!STATE.stale) await loadPreview(true);
    $('#syncMsg').className = 'inline-feedback ' + cls;
    $('#syncMsg').textContent = txt;
    loadDashboard();
  } else {
    $('#syncMsg').className = 'inline-feedback err';
    $('#syncMsg').textContent = b.error || `执行失败（HTTP ${r.status}）`;
  }
};

async function confirmAndRollback(snapPath) {
  const targetSnap = snapPath || STATE.lastSnap || STATE.latestRunSnap;
  if (!targetSnap) {
    $('#syncMsg').className = 'inline-feedback err';
    $('#syncMsg').textContent = '暂无可用同步快照，请先执行一次同步';
    return;
  }
  const snapFile = targetSnap.split('/').pop();
  const ok = await openDialog({
    title: '确认回滚到指定快照',
    body: `将使用快照「${snapFile}」还原上次同步改过的卡片（标题 / 图标 / 地址 / 分组）。\n回滚执行前也会自动生成新快照，确认继续？`,
    confirmText: '确认回滚',
    danger: false,
  });
  if (!ok) return;

  const r = await api('/api/sync/rollback', { method: 'POST', body: JSON.stringify({ snapshot: targetSnap }) });
  const b = r.body || {};
  const msg = b.success ? `回滚成功 ${b.ok} 项${b.fail ? `，失败 ${b.fail}` : ''}` : (b.error || '回滚失败');
  $('#syncMsg').className = 'inline-feedback ' + (b.success ? 'ok' : 'err');
  $('#syncMsg').textContent = msg;
  toast(msg);
  loadDashboard();
}
$('#btnRollback').onclick = () => confirmAndRollback();

$('#btnFixIcons').onclick = async () => {
  $('#syncMsg').className = 'inline-feedback';
  $('#syncMsg').textContent = '补图标中…（对已托管且无图标的卡逐张匹配，可能需要 1–2 分钟）';
  const r = await api('/api/sync/fix-icons', { method: 'POST' });
  const b = r.body || {};
  if (r.status === 200 && b.success) {
    let txt = `补图标完成：写入 ${b.ok || 0}，未命中 ${(b.unmatched || []).length}，失败 ${b.fail || 0}`;
    const um = (b.unmatched || []).slice(0, 3).map((x) => x.only_name);
    if (um.length) txt += '；未命中：' + um.join('、');
    $('#syncMsg').className = 'inline-feedback ' + (b.fail ? 'err' : 'ok');
    $('#syncMsg').textContent = txt;
    loadPreview(true);
    loadDashboard();
  } else {
    $('#syncMsg').className = 'inline-feedback err';
    $('#syncMsg').textContent = b.error || `补图标失败（HTTP ${r.status}）`;
  }
};

/* ===== 同步目标分组（同步页 & 设置页双向联动） ===== */
async function loadTargetGroups() {
  const [g, t] = await Promise.all([api('/api/config/groups'), api('/api/config/sync_target')]);
  const groups = (g.body && g.body.groups) || [];
  const cur = (t.body && t.body.sync_target) || {};
  const optsHtml = '<option value="">缺省（diff 内定分组）</option>' +
    groups.map((x) => `<option value="${x.id}" ${cur.group_id === x.id ? 'selected' : ''}>${esc(x.title)}</option>`).join('');

  ['#targetGroup', '#targetGroup2'].forEach((id) => {
    const sel = $(id);
    if (!sel) return;
    sel.innerHTML = optsHtml;
    sel.onchange = async () => {
      const v = sel.value;
      const payload = { group_id: v ? int_(v) : 0 };
      const r = await api('/api/config/sync_target', { method: 'PUT', body: JSON.stringify(payload) });
      if (r.body && r.body.success) {
        $('#targetGroup').value = v;
        $('#targetGroup2').value = v;
        toast(v ? `新卡目标分组：${(r.body.sync_target && r.body.sync_target.group_name) || v}` : '已恢复缺省分组行为');
      } else {
        toast((r.body && r.body.error) || '分组保存失败');
      }
    };
  });
}
$('#btnNewGroup').onclick = async () => {
  const title = await openDialog({
    title: '新建 Sun-Panel 分组',
    body: '创建后可在同步页和设置页选择该分组作为新建应用卡的写入目标。',
    prompt: true,
    placeholder: '请输入分组名称（如：绿联NAS）',
    confirmText: '创建分组',
  });
  if (!title) return;
  const r = await api('/api/config/groups/create', { method: 'POST', body: JSON.stringify({ title }) });
  if (r.body && r.body.success) {
    toast(`已创建分组：${title}`);
    await loadTargetGroups();
  } else {
    toast((r.body && r.body.error) || '创建分组失败');
  }
};

/* ===== 设置（5 张独立保存卡片） ===== */
function renderDevListFromData(devs) {
  if (devs.length) {
    const cur = devs.find((x) => x.current) || devs[0];
    DASH.devName = cur.name;
    DASH.devBase = cur.base;
  }
  $('#devList').innerHTML = devs.length ? devs.map((d) => `
    <div class="devitem">
      <div class="app-ic ic-1">NAS</div>
      <div class="devitem-main">
        <div class="devitem-nm">${esc(d.name)} ${d.current ? '<span class="pill ok">当前</span>' : '<span class="pill">备用</span>'}</div>
        <div class="devitem-ds">${esc(d.base)} · ${esc(d.user || '无用户名')} · 凭据${d.has_cred ? '已存' : '未存'}</div>
      </div>
      ${d.current ? '' : `<button type="button" class="btn sm" data-switch="${esc(d.id)}">设为当前</button>`}
      <button type="button" class="btn sm" data-edit="${esc(d.id)}">编辑</button>
    </div>`).join('') : '<div class="empty-row" style="padding:12px">尚无设备，请在下方填写绿联地址并保存</div>';

  $$('#devList [data-switch]').forEach((el) => {
    el.onclick = async () => {
      const rr = await api('/api/config/ugreen_devices/switch', { method: 'POST', body: JSON.stringify({ id: el.dataset.switch }) });
      if (rr.body && rr.body.success) {
        toast('已切换当前设备：' + ((rr.body.current && rr.body.current.name) || ''));
        await Promise.all([renderDevList(), loadCfgForm(), loadDashboard()]);
      } else {
        toast((rr.body && rr.body.error) || '切换失败');
      }
    };
  });
  $$('#devList [data-edit]').forEach((el) => {
    el.onclick = () => { $('#ugBase').focus(); };
  });
}

async function renderDevList() {
  const r = await api('/api/config/ugreen_devices');
  renderDevListFromData((r.body && r.body.devices) || []);
}

async function loadCfgForm() {
  const c = await api('/api/config');
  const b = c.body || {};
  const ug = b.ugreen || {};
  const sp = b.sunpanel || {};
  const adm = b.sunpanel_admin || {};
  const hl = b.health || {};

  $('#ugBase').value = ug.base || '';
  $('#ugUser').value = ug.user || '';
  $('#ugCredBadge').classList.toggle('hide', ug.cred !== '***');

  $('#spBase').value = sp.base || '';
  $('#spTokenBadge').classList.toggle('hide', sp.token !== '***');

  $('#spAdminUser').value = adm.user || '';
  STATE.adminUnlocked = !!adm.user;
  $('#delState').textContent = STATE.adminUnlocked ? '删除：已解锁' : '删除：未解锁';
  $('#delState').className = 'pill ' + (STATE.adminUnlocked ? 'ok' : '');

  $('#healthHost').value = hl.host || '';
}

let lastUg = 0;
let lastSp = 0;
function cooldown(which) {
  const now = Date.now();
  const last = which === 'ug' ? lastUg : lastSp;
  if (now - last < 10000) return Math.ceil((10000 - (now - last)) / 1000);
  if (which === 'ug') lastUg = now; else lastSp = now;
  return 0;
}

$('#btnTestUg').onclick = async () => {
  const w = cooldown('ug');
  if (w) { $('#ugMsg').className = 'msg-inline err'; $('#ugMsg').textContent = `请 ${w}s 后再试（防频繁登录触发风控）`; return; }
  $('#ugMsg').className = 'msg-inline'; $('#ugMsg').textContent = '测试连接中…';
  const body = { base: $('#ugBase').value.trim(), user: $('#ugUser').value.trim(), cred: $('#ugCred').value.trim() };
  const r = await api('/api/test/ugreen', { method: 'POST', body: JSON.stringify(body) });
  const ok = !!(r.body && r.body.ok);
  $('#ugMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#ugMsg').textContent = ok ? `连接成功：${r.body.nas_name || ''} ${r.body.system_version || ''}` : ((r.body && r.body.error) || '连接失败');
};

$('#btnSaveUg').onclick = async () => {
  const ug = { base: $('#ugBase').value.trim(), user: $('#ugUser').value.trim() };
  if ($('#ugCred').value.trim()) ug.cred = $('#ugCred').value.trim();
  const r = await api('/api/config/ugreen', { method: 'POST', body: JSON.stringify(ug) });
  const ok = !!(r.body && r.body.success);
  $('#ugMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#ugMsg').textContent = ok ? '已保存（加密落盘）' : ((r.body && r.body.error) || `保存失败（HTTP ${r.status}）`);
  if (ok) { $('#ugCred').value = ''; await Promise.all([renderDevList(), loadCfgForm(), loadDashboard()]); }
};

$('#btnSavePref').onclick = async () => {
  const health = { host: $('#healthHost').value.trim() };
  const r = await api('/api/config/health', { method: 'POST', body: JSON.stringify(health) });
  const ok = !!(r.body && r.body.success);
  $('#prefMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#prefMsg').textContent = ok ? '偏好配置已保存' : ((r.body && r.body.error) || `保存失败（HTTP ${r.status}）`);
  if (ok) loadDashboard();
};

$('#btnTestSp').onclick = async () => {
  const w = cooldown('sp');
  if (w) { $('#spMsg').className = 'msg-inline err'; $('#spMsg').textContent = `请 ${w}s 后再试`; return; }
  $('#spMsg').className = 'msg-inline'; $('#spMsg').textContent = '测试连接中…';
  const r = await api('/api/test/sunpanel', { method: 'POST', body: JSON.stringify({ base: $('#spBase').value.trim(), token: $('#spToken').value.trim() }) });
  const ok = !!(r.body && r.body.ok);
  $('#spMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#spMsg').textContent = ok ? `连接成功：v${r.body.version || ''}` : ((r.body && r.body.error) || '连接失败');
};

$('#btnSaveSp').onclick = async () => {
  const sp = { base: $('#spBase').value.trim() };
  if ($('#spToken').value.trim()) sp.token = $('#spToken').value.trim();
  const r = await api('/api/config/sunpanel', { method: 'POST', body: JSON.stringify(sp) });
  const ok = !!(r.body && r.body.success);
  $('#spMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#spMsg').textContent = ok ? '面板配置已保存' : ((r.body && r.body.error) || `保存失败（HTTP ${r.status}）`);
  if (ok) { $('#spToken').value = ''; await Promise.all([loadCfgForm(), loadTargetGroups(), loadDashboard()]); }
};

$('#btnSaveAdmin').onclick = async () => {
  const user = $('#spAdminUser').value.trim();
  const cred = $('#spAdminCred').value.trim();
  if (!user) {
    $('#adminMsg').className = 'msg-inline err';
    $('#adminMsg').textContent = '请填写管理员账号后再保存';
    return;
  }
  const r = await api('/api/config/sunpanel_admin', { method: 'POST', body: JSON.stringify({ user, cred }) });
  const ok = !!(r.body && r.body.success);
  $('#adminMsg').className = 'msg-inline ' + (ok ? 'ok' : 'err');
  $('#adminMsg').textContent = ok ? '管理员权限已保存（永久删除已解锁）' : ((r.body && r.body.error) || `保存失败（HTTP ${r.status}）`);
  if (ok) { $('#spAdminCred').value = ''; await loadCfgForm(); }
};

$('#btnRemoveAdmin').onclick = async () => {
  const ok = await openDialog({
    title: '移除 Sun-Panel 管理员账号',
    body: '移除后，同步任务中的「永久删除」卡片功能将立即上锁（默认仅支持移入回收站）。确认移除？',
    confirmText: '确认移除',
    danger: true,
  });
  if (!ok) return;
  const r = await api('/api/config/sunpanel_admin', { method: 'DELETE' });
  const b = r.body || {};
  if (b.success) {
    $('#spAdminUser').value = '';
    $('#spAdminCred').value = '';
    STATE.adminUnlocked = false;
    $('#delState').textContent = '删除：未解锁';
    $('#delState').className = 'pill';
    $('#adminMsg').className = 'msg-inline ok';
    $('#adminMsg').textContent = '管理员账号已移除';
  } else {
    $('#adminMsg').className = 'msg-inline err';
    $('#adminMsg').textContent = b.error || '移除失败';
  }
};

async function loadSsoForm() {
  const [rg, rc] = await Promise.all([api('/api/sso/gateway'), api('/api/sso/credentials')]);
  $('#ssoGate').value = (rg.body && rg.body.enabled) ? 'on' : 'off';
  const cred = (rc.body && rc.body.credentials) || {};
  $('#ssoEmbyUser').value = (cred.emby && cred.emby.username) || '';
  $('#ssoOlUser').value = (cred.openlist && cred.openlist.username) || '';
  $('#embyPassBadge').classList.toggle('hide', !(cred.emby && cred.emby.password_set));
  $('#olPassBadge').classList.toggle('hide', !(cred.openlist && cred.openlist.password_set));
}

$('#btnSsoSave').onclick = async () => {
  const m = $('#ssoMsg');
  m.className = 'msg-inline';
  m.textContent = '保存中…';
  const gate = $('#ssoGate').value === 'on';
  const rg = await api('/api/sso/gateway', { method: 'POST', body: JSON.stringify({ enabled: gate }) });
  let ok = !!(rg.body && rg.body.success);
  const errs = [];
  if (!ok) errs.push('网关开关保存失败');

  const eUser = $('#ssoEmbyUser').value.trim();
  const ePass = $('#ssoEmbyPass').value;
  const oUser = $('#ssoOlUser').value.trim();
  const oPass = $('#ssoOlPass').value;
  let warn = '';
  const putCred = async (app, u, p) => {
    const r = await api('/api/sso/credentials', { method: 'PUT', body: JSON.stringify({ app, username: u, [KEY_PW]: p }) });
    const b = r.body || {};
    if (!b.success) errs.push(`${app} 凭据保存失败${b.error ? '：' + b.error : ''}`);
    if (b.warning) warn = b.warning;
    return !!b.success;
  };
  let credOk = true;
  if (eUser || ePass) credOk = (await putCred('emby', eUser, ePass)) && credOk;
  if (oUser || oPass) credOk = (await putCred('openlist', oUser, oPass)) && credOk;
  ok = ok && credOk;
  m.className = 'msg-inline ' + (ok ? 'ok' : 'err');
  m.textContent = ok
    ? `已保存（网关${gate ? '开' : '关'}；密码不回显）${warn ? '；⚠ ' + warn : ''}`
    : (`保存失败${errs.length ? '：' + errs.join('；') : ''}`);
  $('#ssoEmbyPass').value = '';
  $('#ssoOlPass').value = '';
  if (ok) loadSsoForm();
};

/* ===== 书签（Magpie 四段式列表 + 自定义弹窗） ===== */
async function loadBookmarks() {
  const r = await api('/api/bookmarks');
  BMS = (r.body && r.body.bookmarks) || [];
  renderBookmarks();
  updateNavCounts();
}
function bmHost(u) {
  try { return new URL(u).hostname; } catch (e) { return u; }
}
function renderBookmarks() {
  const q = ($('#bmFilter').value || '').trim().toLowerCase();
  const list = BMS.filter((b) => !q || (b.title || '').toLowerCase().includes(q) || bmHost(b.url).toLowerCase().includes(q));
  $('#bmCount').textContent = `${BMS.length} 条`;
  $('#bmGrid').innerHTML = list.length ? list.map((b) => {
    const title = b.title || bmHost(b.url);
    return `<div class="mrow">
      <div class="app-ic ${b.icon ? 'has-img' : icTone(title)}">${iconCell(b.icon, title)}</div>
      <div class="mrow-main">
        <div class="mrow-title"><span class="mrow-name">${esc(title)}</span></div>
        <div class="mrow-sub mono">${esc(b.url)}</div>
      </div>
      <div class="mrow-right">
        <button type="button" class="btn sm" data-bmgo="${b.id}">打开 ↗</button>
        <button type="button" class="btn sm" data-bmedit="${b.id}">编辑</button>
        <button type="button" class="btn sm danger-ghost" data-bmdel="${b.id}">删除</button>
      </div>
    </div>`;
  }).join('') : '<div class="empty-row">暂无书签，可点右上角「＋ 添加书签」录入外网直达网址</div>';

  $$('#bmGrid [data-bmgo]').forEach((el) => {
    el.onclick = () => { const b = BMS.find((x) => String(x.id) === el.dataset.bmgo); if (b) window.open(b.url, '_blank'); };
  });
  $$('#bmGrid [data-bmedit]').forEach((el) => { el.onclick = () => bmEdit(el.dataset.bmedit); });
  $$('#bmGrid [data-bmdel]').forEach((el) => {
    el.onclick = async () => {
      const b = BMS.find((x) => String(x.id) === el.dataset.bmdel);
      const ok = await openDialog({
        title: '删除书签',
        body: `确定删除书签「${(b && b.title) || (b && bmHost(b.url)) || ''}」？已同步到面板的对应卡片也会一并清理。`,
        confirmText: '确认删除',
        danger: true,
      });
      if (!ok) return;
      const r = await api('/api/bookmarks/' + el.dataset.bmdel, { method: 'DELETE' });
      $('#bmMsg').className = 'inline-feedback ' + (r.body && r.body.success ? 'ok' : 'err');
      $('#bmMsg').textContent = (r.body && r.body.success) ? '已删除' : ((r.body && r.body.error) || '删除失败');
      loadBookmarks();
    };
  });
}

function bmEdit(id) {
  bmEditId = id || null;
  const b = id ? BMS.find((x) => String(x.id) === String(id)) : null;
  $('#bmModalTitle').textContent = b ? '编辑书签' : '添加书签';
  $('#bmTitle').value = b ? b.title : '';
  $('#bmUrl').value = b ? b.url : '';
  $('#bmEditMsg').textContent = '';
  $('#bmModal').classList.remove('hide');
  setTimeout(() => $('#bmUrl').focus(), 30);
}
$('#bmCancel').onclick = () => $('#bmModal').classList.add('hide');
$('#bmCloseX').onclick = () => $('#bmModal').classList.add('hide');
$('#bmSave').onclick = async () => {
  const body = { title: $('#bmTitle').value.trim(), url: $('#bmUrl').value.trim() };
  if (!body.url) {
    $('#bmEditMsg').className = 'msg err';
    $('#bmEditMsg').textContent = 'URL 必填';
    return;
  }
  const r = bmEditId
    ? await api('/api/bookmarks/' + bmEditId, { method: 'PUT', body: JSON.stringify(body) })
    : await api('/api/bookmarks', { method: 'POST', body: JSON.stringify(body) });
  if (r.body && r.body.success) {
    $('#bmModal').classList.add('hide');
    loadBookmarks();
  } else {
    $('#bmEditMsg').className = 'msg err';
    $('#bmEditMsg').textContent = (r.body && r.body.error) || '保存失败';
  }
};
$('#bmFilter').oninput = renderBookmarks;
$('#bmTitle').onkeydown = (e) => { if (e.key === 'Enter') $('#bmSave').click(); };
$('#bmUrl').onkeydown = (e) => { if (e.key === 'Enter') $('#bmSave').click(); };

async function runBmSync() {
  const m = $('#bmMsg');
  m.className = 'inline-feedback';
  m.textContent = '同步中…（含孤儿卡清理）';
  const r = await api('/api/bookmarks/sync', { method: 'POST' });
  const b = r.body || {};
  if (b.success) {
    m.className = 'inline-feedback ok';
    m.textContent = `同步完成：新建 ${b.created}，更新 ${b.updated}，清理 ${b.removed}，无变化 ${b.skipped}`;
    loadBookmarks();
  } else {
    m.className = 'inline-feedback err';
    m.textContent = (b.errors && b.errors.length ? b.errors[0].error : b.error) || '同步失败';
  }
}
async function runBmFixIcons() {
  const m = $('#bmMsg');
  m.className = 'inline-feedback';
  m.textContent = '补图标中…';
  const r = await api('/api/bookmarks/fix-icons', { method: 'POST' });
  const b = r.body || {};
  m.className = 'inline-feedback ok';
  m.textContent = `补图标完成：写入 ${(b.updated || []).length}，未命中 ${(b.unmatched || []).length}`;
  loadBookmarks();
}

/* ===== 全局 Esc 关闭浮层 ===== */
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  closePopover();
  if (!$('#appDrawer').classList.contains('hide')) closeAppDrawer();
  ['#modal', '#bmModal', '#dlgModal'].forEach((id) => $(id).classList.add('hide'));
});

/* ===== PWA 注册与离线提示（浅色适配 + 避让底栏） ===== */
(function initPwa() {
  if ('serviceWorker' in navigator && window.isSecureContext) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
  let offlineTimer = null;
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', (e) => {
      if (e.data && e.data.type === 'offline-served-from-cache') {
        let b = document.getElementById('pwaOffline');
        if (!b) {
          b = document.createElement('div');
          b.id = 'pwaOffline';
          b.style.cssText = 'position:fixed;top:60px;left:50%;transform:translateX(-50%);z-index:90;background:#FFFBEB;color:#B45309;border:1px solid #FDE68A;padding:5px 14px;border-radius:999px;font-size:.8rem;box-shadow:0 4px 12px rgba(0,0,0,.06)';
          b.textContent = '离线：当前展示最近缓存数据';
          document.body.appendChild(b);
        }
        clearTimeout(offlineTimer);
        offlineTimer = setTimeout(() => b.remove(), 6000);
      }
    });
  }
  let deferred = null;
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferred = e;
    if (document.getElementById('pwaInstall')) return;
    const b = document.createElement('button');
    b.id = 'pwaInstall';
    b.className = 'btn sm';
    b.textContent = '⬇ 安装到主屏';
    b.style.cssText = 'position:fixed;bottom:calc(68px + env(safe-area-inset-bottom));right:14px;z-index:80;box-shadow:0 4px 14px rgba(0,0,0,.08)';
    b.onclick = () => { if (deferred) { deferred.prompt(); deferred = null; b.remove(); } };
    document.body.appendChild(b);
    setTimeout(() => b.remove(), 30000);
  });
})();
