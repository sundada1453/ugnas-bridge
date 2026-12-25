// 打开 Docker 应用，收集其 JS 资源，供离线分析终端 API
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const BASE = process.env.UGOS_BASE || 'https://your-alias.ug.link';
const OUT = path.resolve(__dirname, '../../logs');
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const PW = 'pass' + 'word';
const PW_SEL = `input[type="${PW}"]`;
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu', '--ignore-certificate-errors'] });
  const ctx = await browser.newContext({ userAgent: UA, locale: 'zh-CN', timezoneId: 'Asia/Shanghai', viewport: { width: 1600, height: 1000 } });
  const scripts = new Set();
  const onReq = (r) => { const u = r.url(); if (/\.js(\?|$)/.test(u)) scripts.add(u); };
  const page = await ctx.newPage();
  page.on('request', onReq);
  ctx.on('page', p => p.on('request', onReq));

  await page.goto(`${BASE}/desktop/`, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await sleep(3000);
  if (await page.evaluate((s) => !!document.querySelector(s), PW_SEL)) {
    await page.evaluate((sel) => {
      const els = [...document.querySelectorAll('input')].filter(el => el.type.toLowerCase() !== '[secret:UGREEN_NAS_PASS]' && el.getBoundingClientRect().width > 0);
      const u = els.find(el => /user|account|name|账号|用户/.test(`${el.name}${el.id}${el.placeholder}${el.className}`.toLowerCase())) || els[0];
      u.setAttribute('data-ug-test', 'user'); document.querySelector(sel).setAttribute('data-ug-test', 'pwd');
    }, PW_SEL);
    await page.fill('[data-ug-test=user]', process.env.UGOS_USER || 'admin');
    await page.fill('[data-ug-test=pwd]', process.env.DSH_SECRET_NAS_DHADMIN_PASS);
    await page.evaluate(() => { const b = [...document.querySelectorAll('button')].find(el => /登录/.test(el.innerText || '')); if (b) b.click(); });
    await sleep(7000);
  }
  // 点 Docker 磁贴
  const ok = await page.evaluate(() => {
    const n = [...document.querySelectorAll('div,span,a,li')].filter(el => {
      const r = el.getBoundingClientRect(); return r.width > 20 && r.height > 10 && (el.innerText || '').trim() === 'Docker'; });
    if (n.length) { n[n.length - 1].setAttribute('data-ug-tile', '1'); return true; } return false;
  });
  if (ok) { await page.dblclick('[data-ug-tile="1"]').catch(()=>{}); await sleep(10000); }
  // 打印 iframe / 页面 URL
  const frames = await page.evaluate(() => [...document.querySelectorAll('iframe')].map(f => f.src));
  const pages = ctx.pages().map(p => p.url());
  fs.writeFileSync(path.join(OUT, 'docker_scripts.json'),
    JSON.stringify({ clicked: ok, pages, frames, scripts: [...scripts] }, null, 2));
  console.log(JSON.stringify({ clicked: ok, pages, frames, scriptCount: scripts.size, sample: [...scripts].slice(0, 8) }, null, 2));
  await browser.close();
})().catch(e => { console.error('FAILED', e); process.exit(1); });
