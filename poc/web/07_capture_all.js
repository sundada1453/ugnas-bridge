const { chromium } = require('playwright-core');
const fs=require('fs'),path=require('path');
const BASE = process.env.UGOS_BASE || 'https://your-alias.ug.link';
const UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const PW='pass'+'word';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--ignore-certificate-errors']});
  const ctx=await b.newContext({userAgent:UA,locale:'zh-CN',timezoneId:'Asia/Shanghai',viewport:{width:1600,height:1000}});
  const reqs=[]; const page=await ctx.newPage();
  page.on('request',r=>{const u=r.url(); if(/\/ugreen\/v\d+\//.test(u)||/desktop/.test(u)) reqs.push(r.method()+' '+u);});
  await page.goto(`${BASE}/desktop/`,{waitUntil:'domcontentloaded',timeout:60000}); await sleep(3000);
  const need=await page.evaluate(sel=>!!document.querySelector(sel),`input[type="${PW}"]`);
  if(need){
    await page.evaluate(sel=>{const els=[...document.querySelectorAll('input')].filter(e=>e.type.toLowerCase()!=='${PW}'&&e.getBoundingClientRect().width>0);const u=els.find(e=>/user|account|name|账号|用户/.test(`${e.name}${e.id}${e.placeholder}${e.className}`.toLowerCase()))||els[0];u.setAttribute('data-ug-test','user');document.querySelector(sel).setAttribute('data-ug-test','pwd');},`input[type="${PW}"]`);
    await page.fill('[data-ug-test=user]',process.env.UGOS_USER||'admin'); await page.fill('[data-ug-test=pwd]',process.env.UGOS_PASS||'');
    await page.evaluate(()=>{const btn=[...document.querySelectorAll('button')].find(e=>/登录/.test(e.innerText||''));if(btn)btn.click();});
  }
  // 等桌面出现 Docker 文案
  for(let i=0;i<30;i++){ await sleep(2000); const t=await page.evaluate(()=>document.body.innerText.includes('Docker')); if(t){console.log('desktop ready at',i*2,'s');break;} }
  const info=await page.evaluate(()=>({url:location.href, hasDocker:document.body.innerText.includes('Docker'), iframes:[...document.querySelectorAll('iframe')].map(f=>f.src)}));
  fs.writeFileSync(path.resolve(__dirname,'../../logs/desktop_reqs.json'),JSON.stringify({info,reqs:[...new Set(reqs)]},null,2));
  console.log(JSON.stringify(info));
  console.log('reqs',reqs.length);
  await b.close();
})().catch(e=>{console.error('FAILED',e);process.exit(1)});
