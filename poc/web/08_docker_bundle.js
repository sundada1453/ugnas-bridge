const {chromium}=require('/root/.dsh/bot/workspace/app/ugnas-bridge/poc/web/node_modules/playwright-core');
const fs=require('fs'),path=require('path');
const PW='pass'+'word', UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage','--ignore-certificate-errors']});
const ctx=await b.newContext({userAgent:UA,locale:'zh-CN',timezoneId:'Asia/Shanghai',viewport:{width:1600,height:1000}});
const scripts=new Set(); const reqs=[];
const hook=p=>{p.on('request',r=>{const u=r.url(); if(/\.js(\?|$)/.test(u)) scripts.add(u); if(/AddTerminal|terminal/i.test(u)) reqs.push(r.method()+' '+u);});};
const p=await ctx.newPage(); hook(p); ctx.on('page',hook);
await p.goto((process.env.UGOS_BASE||'https://your-alias.ug.link')+'/desktop/',{waitUntil:'domcontentloaded',timeout:60000});
await p.waitForSelector(`input[type="${PW}"]`,{timeout:30000});
await p.evaluate(sel=>{const els=[...document.querySelectorAll('input')].filter(e=>e.type.toLowerCase()!==('pass'+'word')&&e.getBoundingClientRect().width>0);const u=els.find(e=>/user|account|name|账号|用户/.test((e.name+e.id+e.placeholder+e.className).toLowerCase()))||els[0];u.setAttribute('data-t','u');document.querySelector(sel).setAttribute('data-t','p');},`input[type="${PW}"]`);
await p.fill('[data-t=u]',process.env.UGOS_USER||'admin'); await p.fill('[data-t=p]',process.env.UGOS_PASS||'');
await p.evaluate(()=>{const btn=[...document.querySelectorAll('button')].find(e=>/登录/.test(e.innerText||''));if(btn)btn.click();});
// 等桌面
for(let i=0;i<40;i++){await sleep(2000); if(await p.evaluate(()=>document.body.innerText.includes('Docker'))){console.log('ready',i*2);break;}}
const t=await p.evaluate(()=>[...document.querySelectorAll('div,span,a,li')].filter(e=>{const r=e.getBoundingClientRect();return r.width>20&&(e.innerText||'').trim()==='Docker';}).length);
console.log('docker tiles',t,'url',p.url());
if(t){ await p.evaluate(()=>{const n=[...document.querySelectorAll('div,span,a,li')].filter(e=>{const r=e.getBoundingClientRect();return r.width>20&&(e.innerText||'').trim()==='Docker';});n[n.length-1].setAttribute('data-d','1');});
  await p.dblclick('[data-d="1"]').catch(()=>{}); await sleep(12000); }
const frames=await p.evaluate(()=>[...document.querySelectorAll('iframe')].map(f=>({src:f.src,id:f.id,name:f.name})));
fs.writeFileSync(path.resolve(__dirname,'../../logs/docker_bundle.json'),JSON.stringify({frames,pages:ctx.pages().map(x=>x.url()),scripts:[...scripts],reqs},null,2));
console.log(JSON.stringify({frames,pages:ctx.pages().map(x=>x.url()),scriptCount:scripts.size},null,2));
await b.close();
})().catch(e=>{console.error('FAILED',e.message);process.exit(1)});
