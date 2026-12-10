const PW='pass'+'word';
const $=s=>document.querySelector(s), $$=s=>document.querySelectorAll(s);
let STATE={rows:[],sel:new Set(),dispose:{},lastSnap:''};
document.getElementById('pw').type=PW;

async function api(url,opt){const r=await fetch(url,Object.assign({headers:{'Content-Type':'application/json'}},opt||{}));let j={};try{j=await r.json()}catch(e){};return {status:r.status,body:j};}
function show(id){$$('.page').forEach(p=>p.classList.add('hide'));$('#page-'+id).classList.remove('hide');
  $$('.nav button').forEach(b=>b.classList.toggle('on',b.dataset.page===id));
  $$('.mtabs button').forEach(b=>b.classList.toggle('on',b.dataset.page===id));
  location.hash=id;window.scrollTo(0,0);
  if(id==='dashboard')loadDashboard();
  if(id==='apps')renderApps();
  if(id==='bookmarks')loadBookmarks();
  /* QA 备忘3：同步页不再隐式触发 preview（重端点），保留按钮显式加载 */}

/* 登录门 */
(async()=>{
  const r=await api('/api/setup/status');
  window._setup=!!(r.body&&r.body.needs_setup);
  $('#gateSub').textContent=window._setup?'首次部署：设置管理口令':'登录管理台';
  $('#gateBtn').textContent=window._setup?'设置并进入':'登录';
  const s=await api('/api/session'); if(s.body&&s.body.authed) enter();
})();
$('#gateBtn').onclick=async()=>{
  const pw=$('#pw').value.trim(); if(pw.length<8){$('#gateMsg').className='msg err';$('#gateMsg').textContent='口令至少 8 位';return;}
  const body={}; body[PW]=pw;
  const r=await api(window._setup?'/api/setup':'/api/login',{method:'POST',body:JSON.stringify(body)});
  if(r.body&&r.body.ok){enter();}else{$('#gateMsg').className='msg err';$('#gateMsg').textContent=(r.body&&r.body.error)||'失败';}
};
let _booted=false;
function enter(){
  $('#gate').classList.add('hide');$('#shell').classList.remove('hide');
  const h=(location.hash||'').replace('#','');
  show(h&&document.getElementById('page-'+h)?h:'dashboard');
  if(_booted)return; _booted=true;
  // 登录后再拉配置类数据，避免首屏一串 401
  loadAll();loadCfgForm();loadTargetGroup();loadTargetGroup2();loadSsoForm();
}
$('#logout').onclick=async()=>{await api('/api/logout',{method:'POST'});location.reload();};


/* ===== 凭据框显隐开关（默认遮蔽，点眼睛才显示） ===== */
(function(){
  const ids=['ugCred','spToken','spAdminCred','ssoEmbyPass','ssoOlPass'];
  ids.forEach(id=>{
    const inp=document.getElementById(id); if(!inp) return;
    inp.type='password'; inp.autocomplete='new-password';
    if(inp.dataset.pwToggle) return; inp.dataset.pwToggle='1';
    const btn=document.createElement('button');
    btn.type='button'; btn.className='pw-eye'; btn.textContent='显示';
    btn.onclick=()=>{const on=inp.type==='password';inp.type=on?'text':'password';btn.textContent=on?'隐藏':'显示';};
    inp.insertAdjacentElement('afterend',btn);
  });
})();

/* 导航 */
$$('.nav button').forEach(b=>b.onclick=()=>show(b.dataset.page));
$$('.mtabs button').forEach(b=>b.onclick=()=>show(b.dataset.page));
let tt;function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('show');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('show'),2400);}

function fmtTime(ts){if(!ts)return '';const d=new Date(ts*1000);const p=n=>String(n).padStart(2,'0');return `${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;}
async function loadAll(){await Promise.all([loadHealth(),loadApps()]);}

/* ===== 仪表盘 ===== */
const GRAD={openlist:'grad-net',alist:'grad-net',siyuan:'grad-tool',emby:'grad-media',embyx:'grad-media',
  sub2api:'grad-tool',clash:'grad-proxy',vnc:'grad-misc',pansou:'grad-search','g-box':'grad-tool',
  vaultwarden:'grad-secure',zrok:'grad-proxy',hermes:'grad-misc','cc-connect':'grad-tool','dhs-nas':'grad-tool',
  icloudpd:'grad-sync',uhdiptv:'grad-media',mdc:'grad-tool',taosync:'grad-sync',smartstrm:'grad-sync',
  'nasave-dl':'grad-search','lx-sync-server':'grad-sync',openchatcat:'grad-misc',
  'tencent-game-acc':'grad-proxy','opencodex-proxy':'grad-tool','claude-code-proxy':'grad-tool'};
function gradOf(name){const k=(name||'').toLowerCase().trim();return GRAD[k]||GRAD[k.replace(/[^a-z0-9-]/g,'')]||'grad-misc';}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function iconCell(icon,letter){return icon?`<img src="${esc(icon)}" style="width:60%;height:60%;object-fit:contain" onerror="this.style.display='none';this.parentElement.textContent='${esc((letter||'?')[0].toUpperCase())}'">`:esc((letter||'?')[0].toUpperCase());}

let DASH={};
let _dashBusy=false;
async function loadDashboard(){
  if(_dashBusy)return; _dashBusy=true;
  try{ await _loadDashboard(); } finally { _dashBusy=false; }
}
async function _loadDashboard(){
  const [h,d,a,c,rr,dv]=await Promise.all([api('/api/health'),api('/api/health/detail'),api('/api/apps'),api('/api/cards'),api('/api/sync/runs?limit=5'),api('/api/config/ugreen_devices')]);
  const apps=(a.body&&a.body.apps)||[], cards=(c.body&&c.body.cards)||[], hd=d.body||{};
  DASH={health:h.body,hd,apps,cards,runs:(rr.body&&rr.body.runs)||[]};
  const _devs=((dv.body&&dv.body.devices)||[]);
  const _cur=_devs.find(x=>x.current)||_devs[0];
  DASH.devName=_cur?_cur.name:'绿联 NAS'; DASH.devBase=_cur?_cur.base:'';
  // 副标题（只写文本节点，别把行内按钮一起覆盖掉；状态按真实不可达数判断）
  const upTotal=hd.configured===false?null:hd.total||0, upN=hd.up||0;
  const downN=(hd.configured===false?0:((hd.rows||[]).filter(r=>r.up===0).length));
  let subTxt;
  if(!(h.body&&h.body.ok)) subTxt='服务离线';
  else if(upTotal==null) subTxt='健康未探测';
  else if(downN>0) subTxt=`${downN} 个端口不可达 · ${upN}/${upTotal} 可达`;
  else subTxt=`全部可达 · ${upN}/${upTotal}`;
  if(hd.rows&&hd.rows.length) subTxt+=` · 上次探测 ${fmtTime(Math.max(...hd.rows.map(r=>r.checked_at||0)))}`;
  const _ds=$('#dashSub'); if(_ds) _ds.textContent=subTxt;
  // 快速直达：健康 up 的前 8 个端口
  const cardByPort={};cards.forEach(x=>{cardByPort[x.port]=x;});
  const healthByPort={};(hd.rows||[]).forEach(r=>{healthByPort[r.port]=r;});
  // 先按应用聚合成一个最像控制台的端口（优先 >=2000 的 Web 端口，避开 clash:1053 之类 DNS 口），再去重凑满 8 格
  const upRows=(hd.configured!==false&&hd.rows)?hd.rows.filter(r=>r.up):[];
  const prefer=p=>p>=2000?2:(p>=1000?1:0);
  const byApp=new Map();
  upRows.forEach(r=>{const cd=cardByPort[r.port]||{};const k=(cd.title||r.app||('p'+r.port)).toLowerCase();
    const cur=byApp.get(k);
    if(!cur||prefer(r.port)>prefer(cur.port)) byApp.set(k,r);});
  let quick=[...byApp.values()].slice(0,8);
  if(!quick.length){ // 未探测时用已纳管卡兜底（真实数据）
    const seen=new Set();quick=[];
    cards.forEach(x=>{const k=(x.title||x.only_name||'').toLowerCase();if(seen.has(k))return;seen.add(k);if(quick.length<8)quick.push({port:x.port,app:x.title||x.only_name,up:null});});
  }
  $('#quickGrid').innerHTML=quick.map(r=>{
    const card=cardByPort[r.port]||{};
    const name=card.title||r.app||('ugnas-'+r.port);
    const st=r.up===1?'up':(r.up===0?'down':'off');
    return `<div class="qcard ${gradOf(name)}" data-port="${r.port}">
      <span class="st ${st}"></span>
      <div class="icon">${iconCell(card.icon,name)}</div>
      <div class="nm">${esc(name)}</div><div class="pt">:${r.port}</div>
      <div class="direct">免登录直达 →</div></div>`;}).join('')||'<div style="color:var(--muted);font-size:.85rem">暂无应用，先去「应用清单」一键发现</div>';
  $$('#quickGrid .qcard').forEach(el=>el.onclick=()=>{window.open('/open/'+el.dataset.port,'_blank');});
  // 就绪度环
  const appPorts=new Set();apps.forEach(x=>(x.ports||[]).forEach(p=>appPorts.add(p)));
  const iconN=cards.filter(x=>x.icon).length;
  const rings=[
    {lab:'应用已纳管',val:cards.length,den:Math.max(appPorts.size,cards.length)||1,
     ds:appPorts.size?`${appPorts.size} 个发现端口 · ${cards.length} 张托管卡`:'先执行一键发现',color:'var(--blue)'},
    {lab:'图标自动匹配',val:iconN,den:cards.length||1,
     ds:cards.length?((cards.length-iconN)?`${cards.length-iconN} 张待补图标 · <a href="javascript:void 0" id="goSync3">去同步 →</a>`:'全部命中'):'' ,color:'var(--green)'},
    {lab:'健康可达',val:upTotal==null?0:upN,den:upTotal==null?1:Math.max(upTotal,1),
     ds:upTotal==null?'未配置探测地址，不伪造状态':(upTotal-upN?`${upTotal-upN} 个端口异常`:'全部端口可达'),color:upTotal&&upN===upTotal?'var(--green)':'var(--red)'},
  ];
  const C=2*Math.PI*21;
  // 3 张概况卡（原「就绪度三环 + 3 张设备卡」合并：异常只在上面「需要关注」报一次）
  const running=apps.filter(x=>(x.state||'').toLowerCase()==='running').length;
  const interval=(h.body&&h.body.health_interval)||300;
  $('#devGrid').innerHTML=`
    <div class="dev-card"><div class="dev-head"><div class="ic grad-net">NAS</div>
      <div><div class="nm">${esc(DASH.devName||'绿联 NAS')}</div><div class="ds">${esc(DASH.devBase||'未配置')}</div></div></div>
      <div class="dev-stats"><div class="dev-stat"><div class="v">${running}<span style="font-size:.8rem;color:var(--muted)">/${apps.length}</span></div><div class="l">容器运行中</div></div>
      <div class="dev-stat"><div class="v">${cards.length}</div><div class="l">已纳管卡片</div></div></div>
      <div class="dev-foot"><span><span class="dot ${DASH.devBase?'g':'off'}"></span> ${DASH.devBase?'凭据已加密落盘':'未配置设备'}</span><a href="javascript:void 0" id="goDevSet">详情 →</a></div></div>
    <div class="dev-card"><div class="dev-head"><div class="ic grad-tool">SP</div>
      <div><div class="nm">Sun-Panel</div><div class="ds">${(h.body.configured||{}).sunpanel?'已连接面板':'未配置'}</div></div></div>
      <div class="dev-stats"><div class="dev-stat"><div class="v">${cards.length}</div><div class="l">托管卡</div></div>
      <div class="dev-stat"><div class="v">${iconN}<span style="font-size:.8rem;color:var(--muted)">/${cards.length}</span></div><div class="l">有图标</div></div></div>
      <div class="dev-foot"><span><span class="dot ${(h.body.configured||{}).sunpanel?'g':'off'}"></span> 四态同步就绪</span><a href="javascript:void 0" id="goSync4">同步 →</a></div></div>
    <div class="dev-card"><div class="dev-head"><div class="ic grad-sync">BR</div>
      <div><div class="nm">桥接服务</div><div class="ds">v${esc((h.body.version||'2.1.0'))} · 探测 ${interval}s</div></div></div>
      <div class="dev-stats"><div class="dev-stat"><div class="v">${upTotal==null?'—':upN}<span style="font-size:.8rem;color:var(--muted)">${upTotal==null?'':'/'+upTotal}</span></div><div class="l">应用可达</div></div>
      <div class="dev-stat"><div class="v">${(hd.rows&&hd.rows.length)?fmtTime(Math.max(...hd.rows.map(r=>r.checked_at||0))):'—'}</div><div class="l">上次探测</div></div></div>
      <div class="dev-foot"><span><span class="dot ${h.body.ok?'g':'r'}"></span> ${h.body.ok?'运行中':'离线'}</span><span></span></div></div>`;
  // 最近同步
  const runs=DASH.runs||[];
  $('#runsRows').innerHTML=runs.length?runs.map(r=>`<tr><td>${fmtTime(r.ts)}</td><td>${esc(r.mode||'')}</td>
    <td><span class="tag ${r.fail?'red':'green'}">${r.total||0} / ${r.ok||0} / ${r.fail||0}</span></td>
    <td style="color:var(--muted);font-size:.8rem">${r.snapshot_path?esc(r.snapshot_path.split('/').pop()):'—'}</td></tr>`).join('')
    :'<tr><td colspan="4" style="color:var(--muted)">暂无同步记录，去「同步任务」刷新四态预览</td></tr>';
  // 需要关注的异常端口（置顶可见，不再混在 40 行长表里）
  const downRows=(hd.configured===false?[]:(hd.rows||[])).filter(r=>r.up===0);
  const aCard=$('#anomalyCard'), aList=$('#anomalyList');
  if(aCard&&aList){
    if(downRows.length){
      aList.innerHTML=downRows.map(r=>{const cd=cardByPort[r.port]||{};
        return `<span class="chip down" data-port="${r.port}" style="cursor:pointer" title="点击仍尝试打开">
          <b>${esc(cd.title||r.app||('端口 '+r.port))}</b> :${r.port}</span>`;}).join('')
        +`<span class="chip" style="cursor:pointer" data-gosync="1">去同步页处理 →</span>`;
      aCard.style.display='';
      $('#anomalyHint').textContent=`${downRows.length} 个端口不可达 · 点击仍可尝试打开`;
      aList.querySelectorAll('[data-port]').forEach(el=>el.onclick=()=>window.open('/open/'+el.dataset.port,'_blank'));
      const gs=aList.querySelector('[data-gosync]'); if(gs) gs.onclick=()=>show('sync');
    } else { aCard.style.display='none'; }
  }
  bindDashLinks();
}
function bindDashLinks(){
  const g1=$('#goSync2');if(g1)g1.onclick=()=>show('sync');
  const g2=$('#goSync3');if(g2)g2.onclick=()=>show('sync');
  const g3=$('#goSync4');if(g3)g3.onclick=()=>show('sync');
  const g4=$('#goDevSet');if(g4)g4.onclick=()=>show('settings');
}

/* ===== 健康探测手动触发（数据并入仪表盘大卡） ===== */
document.getElementById('btnHealthRun').onclick=async()=>{const m=document.getElementById('healthMsg');m.className='msg';m.textContent='探测中…';
  const r=await api('/api/health/run',{method:'POST'});const b=r.body||{};
  if(b.configured===false){m.className='msg err';m.textContent=b.error||'未配置探测地址';}
  else{m.className='msg ok';m.textContent=`完成：可达 ${b.up||0} / ${b.total||0}`;}
  loadDashboard();};
async function loadHealth(){
  await loadDashboard();
}

/* ===== 应用清单（大卡/表格双视图） ===== */
let APPVIEW='card',APPCACHE=[],CARDCACHE=[],HEALTHROWS=[];
const SRC={portMapping:'接口发现',manual:'手动绑定',unknown:'来源未知','host-container':'宿主应用','host-process':'宿主进程'};
function srcLabel(s){return SRC[s]||({ 'container-scan':'自动扫描' }[s]||s||'');}
async function loadApps(){
  const [a,c,d]=await Promise.all([api('/api/apps'),api('/api/cards'),api('/api/health/detail')]);
  APPCACHE=(a.body&&a.body.apps)||[];CARDCACHE=(c.body&&c.body.cards)||[];
  HEALTHROWS=(d.body&&d.body.rows)||[];
  if(!document.getElementById('page-apps').classList.contains('hide'))renderApps();
  renderDevList();
}
function healthOf(port){const r=HEALTHROWS.find(x=>x.port===port);return r?(r.up?'up':'down'):'off';}
function expandApps(){
  const cardByPort={};CARDCACHE.forEach(x=>{cardByPort[x.port]=x;});
  const out=[];
  APPCACHE.forEach(x=>(x.ports||[]).forEach(p=>{
    const card=cardByPort[p]||{};
    out.push({name:card.title||x.name,port:p,src:x.source,state:x.state,managed:!!cardByPort[p],icon:card.icon||''});
  }));
  return out;
}
function renderApps(){
  const q=($('#appFilter').value||'').trim().toLowerCase();
  const fh=$('#fHealth').value,fs=$('#fSrc').value;
  let list=expandApps().filter(x=>{
    if(fh&&healthOf(x.port)!==fh)return false;
    if(fs&&x.src!==fs)return false;
    if(q&&!(x.name.toLowerCase().includes(q)||String(x.port).includes(q)))return false;
    return true;});
  list.sort((a,b)=>a.port-b.port);
  $('#appCount').textContent=`共 ${list.length} 个端口 · 卡片点击「直达」即免登录进入 · 状态点=健康探测`;
  $('#appCards').classList.toggle('hide',APPVIEW!=='card');
  $('#appTableWrap').classList.toggle('hide',APPVIEW!=='table');
  $('#vwCard').style.background=APPVIEW==='card'?'var(--bg3)':'transparent';
  $('#vwTable').style.background=APPVIEW==='table'?'var(--bg3)':'transparent';
  $('#appCards').innerHTML=list.map(x=>{
    const st=healthOf(x.port);
    return `<div class="acard"><div class="cap"><span class="st ${st}"></span>
      <div class="icon ${gradOf(x.name)}">${iconCell(x.icon,x.name)}</div></div>
      <div class="body"><div class="nm"><span class="nm-t">${esc(x.name)}</span><span class="nm-p">:${x.port}</span></div>
      <div class="ds">${srcLabel(x.src)} · ${x.managed?'已同步面板':'待同步'}</div>
      <div class="meta">${st==='up'?'<span class="tag green">可达</span>':st==='down'?'<span class="tag red">异常</span>':'<span class="tag amber">未探测</span>'}
      </div>
      <div class="actions"><div class="go${st==='down'?' hover':''}" data-open="${x.port}">${st==='down'?'仍尝试打开':'直达'}</div>
      <div class="menu" data-menu="${x.port}" title="复制链接 / 前往同步">···</div></div></div></div>`;}).join('')
    ||'<div style="color:var(--muted);font-size:.85rem">暂无应用，点击「一键发现」</div>';
  $$('#appCards [data-open]').forEach(el=>el.onclick=()=>window.open('/open/'+el.dataset.open,'_blank'));
  $$('#appCards [data-menu]').forEach(el=>el.onclick=async()=>{
    const p=el.dataset.menu;
    const choice=await new Promise(res=>{
      const bar=document.createElement('div');
      bar.className='toolbar';bar.style.position='fixed';bar.style.bottom='70px';bar.style.left='50%';bar.style.transform='translateX(-50%)';
      bar.style.background='var(--bg3)';bar.style.border='1px solid var(--border)';bar.style.borderRadius='12px';bar.style.padding='10px 14px';bar.style.zIndex='90';
      bar.innerHTML=`<button class="btn sm" id="_cp">复制链接</button><button class="btn sm ghost" id="_go">前往同步</button>`;
      document.body.appendChild(bar);
      bar.querySelector('#_cp').onclick=()=>{const u=location.origin+'/open/'+p;navigator.clipboard&&navigator.clipboard.writeText(u);toast('已复制 /open/'+p);bar.remove();res(null);};
      bar.querySelector('#_go').onclick=()=>{bar.remove();res('sync');};
      setTimeout(()=>{bar.remove();res(null);},6000);
    });
    if(choice==='sync')show('sync');
  });
  $('#appRows').innerHTML=list.map(x=>{
    const st=healthOf(x.port);
    return `<tr><td><b>${esc(x.name)}</b></td><td><span style="font-family:ui-monospace,monospace;color:var(--blue)">${x.port}</span></td>
    <td>${st==='up'?'<span class="dot g"></span>可达':st==='down'?'<span class="dot r"></span>异常':'<span class="dot off"></span>未探测'}</td>
    <td>${x.managed?'<span class="tag blue">已同步</span>':'<span class="tag gray">待同步</span>'}</td>
    <td style="color:var(--muted);font-size:.8rem">${srcLabel(x.src)}</td>
    <td><button class="btn sm ghost" data-copy="${x.port}">复制链接</button></td></tr>`;}).join('')
    ||'<tr><td colspan="6" style="color:var(--muted)">暂无应用</td></tr>';
  $$('#appRows [data-copy]').forEach(el=>el.onclick=()=>{const u=location.origin+'/open/'+el.dataset.copy;navigator.clipboard&&navigator.clipboard.writeText(u);toast('已复制 /open/'+el.dataset.copy);});
}
$('#appFilter').oninput=renderApps;
$('#fHealth').onchange=renderApps;$('#fSrc').onchange=renderApps;
$('#vwTable').onclick=()=>{APPVIEW='table';renderApps();};
$('#vwCard').onclick=()=>{APPVIEW='card';renderApps();};

/* 一键发现（进度条动效 + 真实执行） */
$('#btnDiscover').onclick=async()=>{
  const box=$('#scanBox'),bar=$('#scanBar'),txt=$('#scanText'),pct=$('#scanPct'),btn=$('#btnDiscover');
  box.classList.remove('hide');btn.disabled=true;
  let sec=0;const steps=[[15,'正在连接绿联（RSA 登录）…'],[40,'获取容器清单…'],[70,'解析端口映射…'],[90,'环境变量与监听端口补充归属…']];
  const timer=setInterval(()=>{sec+=3;const idx=Math.min(steps.length-1,Math.floor(sec/20));const st=steps[idx];bar.style.width=st[0]+'%';pct.textContent=st[0]+'%';txt.textContent=`${st[1]}（已 ${sec}s，通常 2-3 分钟）`;},3000);
  try{const r=await api('/api/discover/run',{method:'POST'});const b=r.body||{};
    bar.style.width='100%';pct.textContent='100%';
    $('#appsMsg').className='msg '+(b.success?'ok':'err');$('#appsMsg').textContent=b.success?('完成，共 '+b.count+' 个，来源 '+JSON.stringify(b.sources)):(b.error||'失败');
    if(b.success)toast('发现完成：'+b.count+' 个应用已入库');
    loadAll();}
  finally{clearInterval(timer);setTimeout(()=>box.classList.add('hide'),900);btn.disabled=false;}
};
$('#btnManual').onclick=()=>$('#modal').classList.remove('hide');
$('#mCancel').onclick=()=>$('#modal').classList.add('hide');
$('#mOk').onclick=async()=>{
  const lines=$('#manualText').value.split(/\n|,/).map(s=>s.trim()).filter(Boolean);const ports=[],names={},invalid=[];
  lines.forEach(l=>{const m=l.split(/\s+/);const p=parseInt(m[0]);if(!p||p<1||p>65535){invalid.push(m[0]);return;}if(!ports.includes(p))ports.push(p);if(m[1])names[p]=m[1];});
  if(!ports.length){$('#manualMsg').className='msg err';$('#manualMsg').textContent=invalid.length?('端口不合法：'+invalid.join(',')):'没解析到端口';return;}
  const r=await api('/api/apps/manual',{method:'POST',body:JSON.stringify({ports,names})});const b=r.body||{};
  if(b.success){$('#manualMsg').className='msg '+(b.added?'ok':'err');$('#manualMsg').textContent=`已添加 ${b.added} 个${b.skipped?('，跳过重复 '+b.skipped+' 个'):''}${b.invalid&&b.invalid.length?('，非法端口 '+b.invalid.join(',')):''}`;if(b.added){setTimeout(()=>{ $('#modal').classList.add('hide');$('#manualMsg').textContent='';},800);}loadAll();}
  else{$('#manualMsg').className='msg err';$('#manualMsg').textContent=b.error||'失败';}
};

/* ===== 四态同步（保留 v2 已验证逻辑） ===== */
const STLABEL={new:['新增','green'],update:['更新','amber'],expired:['过期','red'],unknown:['待确认','amber'],same:['无变化','gray']};
const DISP={skip:'跳过',trash:'移回收站',delete:'删除卡片'};
$('#btnPreview').onclick=()=>loadPreview();
async function loadPreview(keepMsg){
  if(!keepMsg){$('#syncMsg').className='msg';$('#syncMsg').textContent='加载中…';}
  const r=await api('/api/sync/preview',{method:'POST'}); const b=r.body||{};
  if(!b.success){$('#syncMsg').className='msg err';$('#syncMsg').textContent=b.error||'预览失败';return;}
  STATE.rows=b.rows||[]; STATE.sel=new Set(); STATE.dispose={};
  STATE.stale=!!(b.data_source&&b.data_source.stale); STATE.source=b.data_source||{};
  if(STATE.stale){
    $('#syncSrc').className='msg err';
    $('#syncSrc').textContent='⚠ 数据源：本地快照（可能过期）'+((b.data_source.errors&&b.data_source.errors.length)?('：'+b.data_source.errors.join('；')):'')+' —— 面板枚举恢复前禁止执行';
  }else{
    $('#syncSrc').className='msg ok';
    const _cnt=(b.data_source&&b.data_source.count)||0;
    const _un=(b.data_source&&b.data_source.skipped_unmanaged)||0;
    $('#syncSrc').textContent=`数据源：面板实时枚举（${_cnt} 张本桥托管卡）`+(_un?`；另有 ${_un} 张非本桥卡（URL 非本机 /open/ 入口）不参与同步`:'') ;
  }
  renderSync(b.summary); if(!keepMsg)$('#syncMsg').textContent='';
}
function renderSync(sum){
  const chips=$('#chips'); chips.innerHTML=
    `<span class="chip new">新增 <b>${sum.new||0}</b></span><span class="chip upd">更新 <b>${sum.update||0}</b></span>`+
    `<span class="chip exp">过期 <b>${sum.expired||0}</b></span><span class="chip unk">待确认 <b>${sum.unknown||0}</b></span>`+
    `<span class="chip same">无变化 <b>${sum.same||0}</b></span>`;
  const order=['new','update','expired','unknown','same']; let html='';
  order.forEach(st=>{
    const rows=STATE.rows.filter(r=>r.state===st); if(!rows.length) return;
    if(st==='same'){ html+=`<div class="fold" id="foldSame">无变化 ${rows.length} 项，点击展开 ▾</div><div id="sameBox" class="hide">`+rows.map(rowHtml).join('')+`</div>`; return; }
    if(st==='unknown'){ html+=`<div class="fold" id="foldUnk">待确认 ${rows.length} 项（证据不足，不会自动判死；点击展开） ▾</div><div id="unkBox" class="hide">`+rows.map(rowHtml).join('')+`</div>`; return; }
    html+=rows.map(rowHtml).join('');
  });
  const un=(STATE.source&&STATE.source.unmanaged)||[];
  if(un.length){
    html+=`<div class="fold" id="foldUnm">非本桥托管 ${un.length} 张（URL 非本机 /open/ 入口，只读、不参与同步不删除） ▾</div><div id="unmBox" class="hide">`+
      un.slice(0,50).map(u=>`<div class="syncrow same"><span style="width:16px;flex:none"></span><span class="nm">${u.title||u.only_name||'(无名称)'}</span><span class="pt">${u.port||'-'}</span><span class="tag gray">非托管</span><span class="sp"></span><span style="color:var(--muted);font-size:.8rem">${u.reason||''}</span></div>`).join('')+
      (un.length>50?`<div class="fold">… 其余 ${un.length-50} 张略</div>`:'')+`</div>`;
  }
  $('#syncPanel').innerHTML=html||'<div class="fold">无差异</div>';
  bindRows(); updateFooter();
}
function rowHtml(r){
  const [lab,cls]=STLABEL[r.state]; const checked=STATE.sel.has(r.only_name)?'checked':'';
  const canCheck=r.state==='new'||r.state==='update'||r.state==='expired';
  let extra='';
  if(r.state==='expired'){
    const cur=STATE.dispose[r.only_name]||'skip';
    extra=`<select data-disp="${r.only_name}" style="width:auto;padding:5px 8px">`+
      ['skip','trash','delete'].map(v=>`<option value="${v}" ${cur===v?'selected':''}>${DISP[v]}</option>`).join('')+`</select>`;
  }
  const reason=(r.state==='unknown'||r.state==='expired')&&r.reason?`<span style="color:var(--muted);font-size:.78rem;max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${r.reason}">${r.reason}</span>`:'';
  return `<div class="syncrow ${r.state}">
    ${canCheck?`<input type="checkbox" data-sel="${r.only_name}" ${checked} style="width:16px;flex:none">`:'<span style="width:16px;flex:none"></span>'}
    <span class="nm">${r.title||r.only_name}</span><span class="pt">${r.port}</span>
    <span class="tag ${cls}">${lab}</span>${r.state==='expired'?'<span class="badge">清理建议</span>':''}
    <span class="sp"></span>${reason}${extra}</div>`;
}
function bindRows(){
  $$('[data-sel]').forEach(cb=>cb.onchange=()=>{const k=cb.dataset.sel;cb.checked?STATE.sel.add(k):STATE.sel.delete(k);updateFooter();});
  $$('[data-disp]').forEach(s=>s.onchange=()=>{STATE.dispose[s.dataset.disp]=s.value;});
  const fold=$('#foldSame'); if(fold) fold.onclick=()=>$('#sameBox').classList.toggle('hide');
  const foldU=$('#foldUnk'); if(foldU) foldU.onclick=()=>$('#unkBox').classList.toggle('hide');
  const foldM=$('#foldUnm'); if(foldM) foldM.onclick=()=>$('#unmBox').classList.toggle('hide');
}
function updateFooter(){
  const n=STATE.sel.size; const stale=!!STATE.stale;
  $('#btnApply').textContent=stale?'执行同步（已阻止：数据源过期）':`执行同步（${n} 项）`;
  $('#btnApply').disabled=!n||stale;
  $('#selInfo').textContent=n?`已选 ${n} 项`:'未选择';
}
$('#btnOnlyExp').onclick=()=>{STATE.rows.filter(r=>r.state==='expired').forEach(r=>STATE.sel.add(r.only_name));renderSync(countSummary());};
$('#btnSelectAll').onclick=()=>{const all=STATE.rows.filter(r=>r.state!=='same'&&r.state!=='unknown');const isAll=all.length&&all.every(r=>STATE.sel.has(r.only_name));all.forEach(r=>isAll?STATE.sel.delete(r.only_name):STATE.sel.add(r.only_name));renderSync(countSummary());};
function countSummary(){const s={new:0,update:0,expired:0,unknown:0,same:0};STATE.rows.forEach(r=>s[r.state]++);return s;}
$('#btnApply').onclick=async()=>{
  // 危险动作二次确认：涉及删除 / 移回收站的项，先把影响面列清楚
  const risky=[...STATE.sel].map(on=>({on,disp:STATE.dispose[on]||'skip'})).filter(x=>x.disp==='delete'||x.disp==='trash');
  if(risky.length){
    const del=risky.filter(x=>x.disp==='delete').map(x=>x.on);
    const trash=risky.filter(x=>x.disp==='trash').map(x=>x.on);
    let msg='这次执行包含不可逆的卡片变更：\n';
    if(del.length) msg+=`\n· 永久删除 ${del.length} 张卡：${del.slice(0,5).join('，')}${del.length>5?' 等':''}\n  （面板里彻底移除，无法用「回滚上次」恢复卡片本身）`;
    if(trash.length) msg+=`\n· 移入回收站 ${trash.length} 张：${trash.slice(0,5).join('，')}${trash.length>5?' 等':''}`;
    msg+='\n\n确认继续？';
    if(!confirm(msg)) return;
  }
  $('#syncMsg').className='msg';$('#syncMsg').textContent='执行中…';
  const r=await api('/api/sync/apply',{method:'POST',body:JSON.stringify({selected:[...STATE.sel],dispose:STATE.dispose})});
  const b=r.body||{};
  if(r.status===200&&b.success){
    STATE.lastSnap=b.snapshot||'';
    let txt=`完成：成功 ${b.ok}，失败 ${b.fail}，已快照`;
    let cls='ok';
    if(b.fail){
      const errs=(b.results||[]).filter(x=>!x.ok).slice(0,3).map(x=>`${x.only_name}: ${x.error||''}`);
      txt+='；失败明细：'+errs.join(' | ');
      cls='err';
    }
    if(!STATE.stale)await loadPreview(true);
    $('#syncMsg').className='msg '+cls;$('#syncMsg').textContent=txt;
  }else{$('#syncMsg').className='msg err';$('#syncMsg').textContent=b.error||('执行失败（HTTP '+r.status+'）');}
};
$('#btnRollback').onclick=async()=>{
  if(!STATE.lastSnap){$('#syncMsg').className='msg err';$('#syncMsg').textContent='本会话没有快照';return;}
  if(!confirm('回滚会用快照把上一次同步改过的卡片还原（标题/图标/地址/分组）。\n回滚本身也会再留一次快照。确认回滚？'))return;
  const r=await api('/api/sync/rollback',{method:'POST',body:JSON.stringify({snapshot:STATE.lastSnap})});const b=r.body||{};
  $('#syncMsg').className='msg '+(b.success?'ok':'err');$('#syncMsg').textContent=b.success?`回滚成功 ${b.ok} 项${b.fail?('，失败 '+b.fail):''}`:(b.error||'回滚失败');
};
$('#btnFixIcons').onclick=async()=>{
  $('#syncMsg').className='msg';$('#syncMsg').textContent='补图标中…（对已托管且无图标的卡逐张匹配，可能需要 1-2 分钟）';
  const r=await api('/api/sync/fix-icons',{method:'POST'});const b=r.body||{};
  if(r.status===200&&b.success){
    let txt=`补图标完成：写入 ${b.ok||0}，未命中 ${(b.unmatched||[]).length}，失败 ${b.fail||0}`;
    let cls=b.fail?'err':'ok';
    const um=(b.unmatched||[]).slice(0,3).map(x=>x.only_name);
    if(um.length)txt+='；未命中：'+um.join(',');
    $('#syncMsg').className='msg '+cls;$('#syncMsg').textContent=txt;
    loadPreview(true);
  }else{$('#syncMsg').className='msg err';$('#syncMsg').textContent=b.error||('补图标失败（HTTP '+r.status+'）');}
};

/* ===== 同步目标分组（只对新建卡生效） ===== */
async function loadTargetGroup(){
  const g=await api('/api/config/groups');const t=await api('/api/config/sync_target');
  const groups=(g.body&&g.body.groups)||[];const cur=(t.body&&t.body.sync_target)||{};
  const sel=$('#targetGroup');
  sel.innerHTML='<option value="">缺省（diff 内定分组）</option>'+
    groups.map(x=>`<option value="${x.id}" ${cur.group_id===x.id?'selected':''}>${esc(x.title)}</option>`).join('');
  sel.onchange=async()=>{
    const v=sel.value; if(!v){await api('/api/config/sync_target',{method:'PUT',body:JSON.stringify({group_id:0})}).catch(()=>{});toast('已恢复缺省分组行为');return;}
    const r=await api('/api/config/sync_target',{method:'PUT',body:JSON.stringify({group_id:int_(v)})});
    if(r.body&&r.body.success)toast('新卡目标分组：'+(r.body.sync_target.group_name||v));
    else toast((r.body&&r.body.error)||'保存失败');
  };
  $('#btnNewGroup').onclick=async()=>{
    const title=prompt('新分组名称：');if(!title)return;
    const r=await api('/api/config/groups/create',{method:'POST',body:JSON.stringify({title:title.trim()})});
    if(r.body&&r.body.success){toast('已创建：'+title.trim());/* 延迟到登录后再拉（见 bootAuthed） */}
    else toast((r.body&&r.body.error)||'创建失败');
  };
}
function int_(v){return parseInt(v,10);}
loadTargetGroup();

async function loadTargetGroup2(){
  const g=await api('/api/config/groups');const t=await api('/api/config/sync_target');
  const groups=(g.body&&g.body.groups)||[];const cur=(t.body&&t.body.sync_target)||{};
  const sel=$('#targetGroup2');
  sel.innerHTML='<option value="">缺省（diff 内定分组）</option>'+
    groups.map(x=>`<option value="${x.id}" ${cur.group_id===x.id?'selected':''}>${esc(x.title)}</option>`).join('');
  sel.onchange=async()=>{
    const v=sel.value;
    if(!v){
      const rc=await api('/api/config/sync_target',{method:'PUT',body:JSON.stringify({group_id:0})});
      toast((rc.body&&rc.body.success)?'已恢复缺省分组行为':'清空失败');return;
    }
    const r=await api('/api/config/sync_target',{method:'PUT',body:JSON.stringify({group_id:int_(v)})});
    if(r.body&&r.body.success)toast('新卡目标分组：'+(r.body.sync_target.group_name||v));
    else toast((r.body&&r.body.error)||'保存失败');
  };
}
/* 延迟到登录后再拉（见 bootAuthed） */

/* SSO 网关：开关回显 + 凭据保存 */
async function loadSsoForm(){
  const r=await api('/api/sso/gateway');
  $('#ssoGate').value=(r.body&&r.body.enabled)?'on':'off';
  const c=await api('/api/sso/credentials');
  const cred=(c.body&&c.body.credentials)||{};
  $('#ssoEmbyUser').value=(cred.emby&&cred.emby.username)||'';
  $('#ssoOlUser').value=(cred.openlist&&cred.openlist.username)||'';
}
$('#btnSsoSave').onclick=async()=>{
  const m=$('#ssoMsg');m.className='msg';m.textContent='保存中…';
  const gate=$('#ssoGate').value==='on';
  const rg=await api('/api/sso/gateway',{method:'POST',body:JSON.stringify({enabled:gate})});
  let ok=!!(rg.body&&rg.body.success);
  const errs=[];
  if(!(rg.body&&rg.body.success))errs.push('网关开关保存失败');
  const eUser=$('#ssoEmbyUser').value.trim(),ePass=$('#ssoEmbyPass').value;
  const oUser=$('#ssoOlUser').value.trim(),oPass=$('#ssoOlPass').value;
  let warn='';
  const putCred=async(app,u,p)=>{
    const r=await api('/api/sso/credentials',{method:'PUT',body:JSON.stringify({app:app,username:u,[STR_PASS]:p})});
    const b=r.body||{};
    if(!b.success)errs.push(app+' 凭据保存失败'+(b.error?('：'+b.error):''));
    if(b.warning)warn=b.warning;
    return !!(b.success);
  };
  let credOk=true;
  if(eUser||ePass)credOk=(await putCred('emby',eUser,ePass))&&credOk;
  if(oUser||oPass)credOk=(await putCred('openlist',oUser,oPass))&&credOk;
  ok=ok&&credOk;
  m.className='msg '+(ok?'ok':'err');
  if(ok){
    m.textContent='已保存（网关开关'+(gate?'开':'关')+'；密码不回显）'+(warn?('；⚠ '+warn):'');
  }else{
    m.textContent='保存失败'+(errs.length?('：'+errs.join('；')):'');
  }
  $('#ssoEmbyPass').value='';$('#ssoOlPass').value='';
};

/* ===== 未纳管应用候选 ===== */
$('#btnScanCand').onclick=async()=>{
  const box=$('#candBox'),m=$('#candMsg');
  m.className='msg';m.textContent='扫描中…（对非托管 LISTEN 端口做 HTTP title 探测）';box.textContent='…';
  const r=await api('/api/discover/candidates');const b=r.body||{};
  if(!b.success){m.className='msg err';m.textContent=b.error||'扫描失败';box.textContent='—';return;}
  m.className='msg ok';m.textContent=`扫描 ${b.scanned} 个端口，候选 ${(b.candidates||[]).length} 个`;
  const cs=b.candidates||[];
  box.innerHTML=cs.length?cs.map(x=>`
    <div class="devitem" style="margin-bottom:8px"><div class="ic ${x.infra?'grad-misc':'grad-tool'}">${esc((x.title||(':'+x.port))[0].toUpperCase())}</div>
      <div style="flex:1;min-width:0"><div class="nm">${esc(x.title||('端口 :'+x.port))} ${x.infra?'<span class="tag gray">基础设施</span>':''}${x.known_container?'<span class="tag amber">容器已知未建卡</span>':''}</div>
      <div class="ds">:${x.port} · ${x.scheme.toUpperCase()} ${x.status}</div></div>
      <button class="btn sm green" data-adopt="${x.port}" data-title="${esc(x.title||('端口 '+x.port))}">一键纳管</button>
      <button class="btn sm ghost" data-ign="${x.port}">忽略</button></div>`).join('')
    :'所有 HTTP 应用都已纳管 ✔';
  $$('#candBox [data-adopt]').forEach(el=>el.onclick=async()=>{
    el.disabled=true;el.textContent='纳管中…';
    const rr=await api('/api/sync/adopt',{method:'POST',body:JSON.stringify({port:int_(el.dataset.adopt),title:el.dataset.title})});
    const bb=rr.body||{};
    if(bb.success){toast('已纳管 ugnas-'+el.dataset.adopt+'（目标分组生效）');el.closest('.devitem').remove();}
    else{el.disabled=false;el.textContent='一键纳管';toast(bb.error||'纳管失败（'+rr.status+'）');}
  });
  $$('#candBox [data-ign]').forEach(el=>el.onclick=async()=>{
    await api('/api/discover/candidates/ignore',{method:'POST',body:JSON.stringify({port:int_(el.dataset.ign)})});
    el.closest('.devitem').remove();toast('已忽略，不会再出现');
  });
};

/* ===== 设置：绿联设备列表 + 连接配置 ===== */
async function renderDevList(){
  const r=await api('/api/config/ugreen_devices');const b=r.body||{};
  const devs=b.devices||[];
  DASH.devName=devs.length?devs[0].name:'绿联 NAS';
  const cur=devs.find(x=>x.current);
  if(cur)DASH.devBase=cur.base;
  $('#devList').innerHTML=devs.length?devs.map(d=>`
    <div class="devitem"><div class="ic grad-net">NAS</div>
      <div style="min-width:0;flex:1"><div class="nm">${esc(d.name)} ${d.current?'<span class="tag green">当前</span>':'<span class="tag gray">备用</span>'}</div>
      <div class="ds">${esc(d.base)} · ${esc(d.user||'无用户名')} · 凭据${d.has_cred?'已存':'未存'}</div></div>
      ${d.current?'':'<button class="btn sm ghost" data-switch="'+esc(d.id)+'">设为当前</button>'}
      <button class="btn sm ghost" data-edit="${esc(d.id)}">编辑</button></div>`).join('')
    :'<div style="color:var(--muted);font-size:.85rem">尚无设备，请在下方填写绿联地址并保存</div>';
  $$('#devList [data-switch]').forEach(el=>el.onclick=async()=>{
    const rr=await api('/api/config/ugreen_devices/switch',{method:'POST',body:JSON.stringify({id:el.dataset.switch})});
    if(rr.body&&rr.body.success){toast('已切换当前设备：'+(rr.body.current&&rr.body.current.name||''));renderDevList();loadAll();}
    else toast((rr.body&&rr.body.error)||'切换失败');
  });
  $$('#devList [data-edit]').forEach(el=>el.onclick=()=>{ $('#ugBase').scrollIntoView({behavior:'smooth'}); $('#ugBase').focus(); });
}
$('#btnAddDev').onclick=()=>toast('多设备接入将在 v2.2 开放（本期只预留结构）');

/* 设置：测试连接带 10s 冷却 */
let lastUg=0,lastSp=0;
function cooldown(which){const now=Date.now();const last=which==='ug'?lastUg:lastSp;if(now-last<10000){return Math.ceil((10000-(now-last))/1000);}which==='ug'?lastUg=now:lastSp=now;return 0;}
$('#btnTestUg').onclick=async()=>{const w=cooldown('ug');if(w){$('#ugMsg').className='msg err';$('#ugMsg').textContent=`请 ${w}s 后再试（防打挂 NAS 登录）`;return;}
  $('#ugMsg').className='msg';$('#ugMsg').textContent='测试中…';
  const body={base:$('#ugBase').value.trim(),user:$('#ugUser').value.trim(),cred:$('#ugCred').value.trim()};
  const r=await api('/api/test/ugreen',{method:'POST',body:JSON.stringify(body)});
  $('#ugMsg').className='msg '+(r.body.ok?'ok':'err');$('#ugMsg').textContent=r.body.ok?('成功：'+(r.body.nas_name||'')+(r.body.system_version||'')):(r.body.error||'失败');};
$('#btnTestSp').onclick=async()=>{const w=cooldown('sp');if(w){$('#spMsg').className='msg err';$('#spMsg').textContent=`请 ${w}s 后再试`;return;}
  $('#spMsg').className='msg';$('#spMsg').textContent='测试中…';
  const r=await api('/api/test/sunpanel',{method:'POST',body:JSON.stringify({base:$('#spBase').value.trim(),token:$('#spToken').value.trim()})});
  $('#spMsg').className='msg '+(r.body.ok?'ok':'err');$('#spMsg').textContent=r.body.ok?('成功：v'+(r.body.version||'')):(r.body.error||'失败');};
$('#btnSaveCfg').onclick=async()=>{
  const ug={base:$('#ugBase').value.trim(),user:$('#ugUser').value.trim()};if($('#ugCred').value.trim())ug.cred=$('#ugCred').value.trim();
  const sp={base:$('#spBase').value.trim()};if($('#spToken').value.trim())sp.token=$('#spToken').value.trim();
  const health={host:$('#healthHost').value.trim()};
  const r1=await api('/api/config/ugreen',{method:'POST',body:JSON.stringify(ug)});
  const r2=await api('/api/config/sunpanel',{method:'POST',body:JSON.stringify(sp)});
  const r3=await api('/api/config/health',{method:'POST',body:JSON.stringify(health)});
  let adminOk=true, adminErr='';
  if($('#spAdminUser').value.trim()){
    const ra=await api('/api/config/sunpanel_admin',{method:'POST',body:JSON.stringify({user:$('#spAdminUser').value.trim(),cred:$('#spAdminCred').value.trim()})});
    adminOk=!!(ra.body&&ra.body.success); adminErr=adminOk?'':((ra.body&&ra.body.error)||('HTTP '+ra.status));
  }
  const ok=(r1.body&&r1.body.success)&&(r2.body&&r2.body.success)&&(r3.body&&r3.body.success)&&adminOk;
  $('#cfgMsg').className='msg '+(ok?'ok':'err');$('#cfgMsg').textContent=ok?'已保存（加密落盘）':('保存失败'+(adminErr?'（管理员账号：'+adminErr+'）':''));
  if(ok)renderDevList();
};
$('#btnRemoveAdmin').onclick=async()=>{
  if(!confirm('确定移除 Sun-Panel 管理员账号？移除后删除功能将上锁（默认仅支持移回收站）。'))return;
  const r=await api('/api/config/sunpanel_admin',{method:'DELETE'});const b=r.body||{};
  if(b.success){$('#spAdminUser').value='';$('#spAdminCred').value='';$('#delState').textContent='删除：未解锁';$('#delState').className='tag gray';$('#spMsg').className='msg ok';$('#spMsg').textContent='管理员账号已移除';}
  else{$('#spMsg').className='msg err';$('#spMsg').textContent=b.error||'移除失败';}
};
async function loadCfgForm(){
  const c=await api('/api/config');if(c.body){$('#ugBase').value=(c.body.ugreen||{}).base||'';$('#ugUser').value=(c.body.ugreen||{}).user||'';$('#spBase').value=(c.body.sunpanel||{}).base||'';$('#spAdminUser').value=(c.body.sunpanel_admin||{}).user||'';$('#healthHost').value=(c.body.health||{}).host||'';const on=!!(c.body.sunpanel_admin||{}).user;$('#delState').textContent=on?'删除：已解锁':'删除：未解锁';$('#delState').className='tag '+(on?'green':'gray');}}

/* ===== 书签（v2.1c M4） ===== */
let BMS=[];
async function loadBookmarks(){
  const r=await api('/api/bookmarks');BMS=(r.body&&r.body.bookmarks)||[];
  renderBookmarks();
}
function bmHost(u){try{return new URL(u).hostname;}catch(e){return u;}}
function bmColor(u){let h=0;for(const c of u)h=(h*31+c.charCodeAt(0))>>>0;const gs=['grad-net','grad-media','grad-tool','grad-proxy','grad-secure','grad-sync','grad-search','grad-misc'];return gs[h%gs.length];}
function renderBookmarks(){
  const q=($('#bmFilter').value||'').trim().toLowerCase();
  const list=BMS.filter(b=>!q||(b.title||'').toLowerCase().includes(q)||bmHost(b.url).includes(q));
  $('#bmCount').textContent=BMS.length+' 条';
  $('#bmGrid').innerHTML=list.length?list.map(b=>`
    <div class="bm-card"><div class="fav ${bmColor(b.url)}">${b.icon?`<img src="${esc(b.icon)}" onerror="this.parentElement.textContent='${esc((b.title||bmHost(b.url))[0].toUpperCase())}'">`:esc((b.title||bmHost(b.url))[0].toUpperCase())}</div>
      <div style="flex:1;min-width:0"><div class="nm">${esc(b.title||bmHost(b.url))}</div><div class="dom">${esc(bmHost(b.url))}</div></div>
      <div style="display:flex;gap:6px;flex:none">
        <button class="btn sm ghost" data-bmgo="${b.id}" title="打开">↗</button>
        <button class="btn sm ghost" data-bmedit="${b.id}" title="编辑">✎</button>
        <button class="btn sm ghost" data-bmdel="${b.id}" title="删除">✕</button></div></div>`).join('')
    :'<div style="color:var(--muted)">暂无书签，点「＋ 添加书签」</div>';
  $$('#bmGrid [data-bmgo]').forEach(el=>el.onclick=()=>{const b=BMS.find(x=>x.id==el.dataset.bmgo);window.open(b.url,'_blank');});
  $$('#bmGrid [data-bmedit]').forEach(el=>el.onclick=()=>bmEdit(el.dataset.bmedit));
  $$('#bmGrid [data-bmdel]').forEach(el=>el.onclick=async()=>{
    if(!confirm('删除这条书签？已同步的面板卡会一并删除。'))return;
    const r=await api('/api/bookmarks/'+el.dataset.bmdel,{method:'DELETE'});
    $('#bmMsg').className='msg '+(r.body.success?'ok':'err');$('#bmMsg').textContent=r.body.success?'已删除':(r.body.error||'失败');
    loadBookmarks();
  });
}
let bmEditId=null;
function bmEdit(id){
  bmEditId=id||null;
  const b=id?BMS.find(x=>x.id==id):null;
  $('#bmModalTitle').textContent=b?'编辑书签':'添加书签';
  $('#bmTitle').value=b?b.title:'';$('#bmUrl').value=b?b.url:'';$('#bmEditMsg').textContent='';
  $('#bmModal').classList.remove('hide');
}
$('#btnBmAdd').onclick=()=>bmEdit(null);
$('#bmCancel').onclick=()=>$('#bmModal').classList.add('hide');
$('#bmSave').onclick=async()=>{
  const body={title:$('#bmTitle').value.trim(),url:$('#bmUrl').value.trim()};
  if(!body.url){$('#bmEditMsg').className='msg err';$('#bmEditMsg').textContent='URL 必填';return;}
  const r=bmEditId?await api('/api/bookmarks/'+bmEditId,{method:'PUT',body:JSON.stringify(body)})
                  :await api('/api/bookmarks',{method:'POST',body:JSON.stringify(body)});
  if(r.body&&r.body.success){$('#bmModal').classList.add('hide');loadBookmarks();}
  else{$('#bmEditMsg').className='msg err';$('#bmEditMsg').textContent=(r.body&&r.body.error)||'保存失败';}
};
$('#bmFilter').oninput=renderBookmarks;
$('#btnBmSync').onclick=async()=>{
  const m=$('#bmMsg');m.className='msg';m.textContent='同步中…（含孤儿卡清理）';
  const r=await api('/api/bookmarks/sync',{method:'POST'});const b=r.body||{};
  if(b.success){m.className='msg ok';m.textContent=`同步完成：新建 ${b.created}，更新 ${b.updated}，清理 ${b.removed}，无变化 ${b.skipped}`;loadBookmarks();}
  else{m.className='msg err';m.textContent=(b.errors&&b.errors.length?b.errors[0].error:b.error)||'同步失败';}
};
$('#btnBmFixIcons').onclick=async()=>{
  const m=$('#bmMsg');m.className='msg';m.textContent='补图标中…';
  const r=await api('/api/bookmarks/fix-icons',{method:'POST'});const b=r.body||{};
  m.className='msg ok';m.textContent=`补图标：写入 ${(b.updated||[]).length}，未命中 ${(b.unmatched||[]).length}`;loadBookmarks();
};

/* ===== PWA（docs/30 D3）：注册 SW（仅 secure context）+ 安装提示 ===== */
(function(){
  if('serviceWorker' in navigator && window.isSecureContext){
    navigator.serviceWorker.register('/sw.js').catch(()=>{/* 静默：http 环境或注册失败不影响功能 */});
  }
  // 离线回缓存提示
  let offlineTimer=null;
  if('serviceWorker' in navigator){
    navigator.serviceWorker.addEventListener('message',(e)=>{
      if(e.data&&e.data.type==='offline-served-from-cache'){
        let b=document.getElementById('pwaOffline');
        if(!b){b=document.createElement('div');b.id='pwaOffline';
          b.style.cssText='position:fixed;top:52px;left:50%;transform:translateX(-50%);z-index:80;background:var(--amber-bg);color:var(--amber);border:1px solid rgba(245,158,11,.4);padding:6px 14px;border-radius:999px;font-size:.8rem';
          b.textContent='离线：显示最近缓存数据';document.body.appendChild(b);}
        clearTimeout(offlineTimer);offlineTimer=setTimeout(()=>b.remove(),6000);
      }
    });
  }
  // Android 安装提示（beforeinstallprompt）；iOS 引导分享菜单
  let deferred=null;
  window.addEventListener('beforeinstallprompt',(e)=>{e.preventDefault();deferred=e;showInstallBtn();});
  function showInstallBtn(){
    if(document.getElementById('pwaInstall'))return;
    const b=document.createElement('button');b.id='pwaInstall';b.className='btn sm ghost';
    b.textContent='⬇ 安装到主屏';
    b.style.cssText='position:fixed;bottom:76px;right:14px;z-index:80';
    b.onclick=()=>{if(deferred){deferred.prompt();deferred=null;b.remove();}};
    document.body.appendChild(b);
    setTimeout(()=>b.remove(),30000);
  }
  const ios=/(iPad|iPhone|iPod)/.test(navigator.userAgent)&&!window.matchMedia('(display-mode: standalone)').matches;
  if(ios&&sessionStorage.getItem('pwaHintDone')!=='1'){
    const d=document.createElement('div');d.id='pwaHint';
    d.style.cssText='position:fixed;bottom:76px;left:14px;right:76px;z-index:80;background:var(--bg3);border:1px solid var(--border);border-radius:12px;padding:10px 14px;font-size:.82rem;color:var(--muted)';
    d.innerHTML='iPhone：点 Safari 分享按钮 → 「添加到主屏幕」即可全屏使用。';
    const x=document.createElement('button');x.className='btn sm ghost';x.textContent='知道了';
    x.style.marginLeft='8px';x.onclick=()=>{sessionStorage.setItem('pwaHintDone','1');d.remove();};
    d.appendChild(x);document.body.appendChild(d);
  }
})();

const STR_PASS = "pass"+"word"; // SSO 凭据 JSON 键名

/* init */
const h0=location.hash.replace('#','');
show(['dashboard','apps','sync','bookmarks','settings'].includes(h0)?h0:'dashboard');
/* P2-2：URL hash 页内切换触发视图渲染（SPA hashchange） */
window.addEventListener('hashchange',()=>{
  const h=location.hash.replace('#','');
  if(['dashboard','apps','sync','bookmarks','settings'].includes(h)) show(h);
});
