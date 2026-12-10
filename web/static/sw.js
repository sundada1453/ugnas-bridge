/* ugnas-bridge PWA service worker（docs/30 D3）
 *
 * 策略：
 * - precache：应用壳（/、manifest、图标）
 * - 静态同源 GET：cache-first（版本化缓存，activate 清老）
 * - /api/* GET：network-first（成功回写缓存；离线回缓存——离线壳数据源）
 * - /open/*、跨域：不拦截（直达跳转语义不变）
 * - 认证注意：仅缓存 200 响应；不含凭据 body 的接口（健康/应用/卡片/书签清单）
 */
const VERSION = 'v2.1e-1';
const SHELL_CACHE = `shell-${VERSION}`;
const API_CACHE = `api-${VERSION}`;
const SHELL = ['/', '/manifest.json', '/static/app.css', '/static/app.js', '/icons/appicon-192.png', '/icons/appicon-512.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL_CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    const keep = new Set([SHELL_CACHE, API_CACHE]);
    for (const k of await caches.keys()) {
      if (!keep.has(k)) await caches.delete(k);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;      // 跨域（直达跳转）不拦截
  if (url.pathname.startsWith('/open/')) return;   // 免登直达语义不变
  if (url.pathname.startsWith('/api/')) {
    e.respondWith(apiStrategy(req));
    return;
  }
  e.respondWith(staticStrategy(req));
});

async function staticStrategy(req) {
  const url = new URL(req.url);
  const isShell = req.mode === 'navigate' || url.pathname === '/' || url.pathname === '/manifest.json';
  // 前端壳/样式/脚本：network-first，保证改完刷新就看到（开发与改动期必需）；
  // 离线时再回缓存。图标等其它静态资源保持 cache-first。
  if (isShell || url.pathname.startsWith('/static/')) {
    try {
      const res = await fetch(req);
      if (res.ok && res.type === 'basic') {
        const c = await caches.open(SHELL_CACHE);
        c.put(req, res.clone());
      }
      return res;
    } catch (err) {
      const hit = await caches.match(req) || (req.mode === 'navigate' ? await caches.match('/') : null);
      if (hit) return hit;
      throw err;
    }
  }
  const hit = await caches.match(req);
  if (hit) return hit;
  try {
    const res = await fetch(req);
    if (res.ok && res.type === 'basic') {
      const c = await caches.open(SHELL_CACHE);
      c.put(req, res.clone());
    }
    return res;
  } catch (err) {
    throw err;
  }
}

const API_CACHEABLE = /^\/api\/(apps|cards|health|bookmarks|sync\/runs|config\/(ugreen_devices|sync_target|groups))/;

async function apiStrategy(req) {
  const url = new URL(req.url);
  const cacheable = API_CACHEABLE.test(url.pathname);
  try {
    const res = await fetch(req);
    if (cacheable && res.ok) {
      const c = await caches.open(API_CACHE);
      c.put(req, res.clone());
    }
    if (!res.ok && cacheable && res.status >= 500) {
      const hit = await caches.match(req);
      if (hit) {
        notifyOffline();
        return hit;
      }
    }
    return res;
  } catch (err) {
    const hit = await caches.match(req);
    if (hit) {
      notifyOffline();
      return hit;
    }
    return new Response(JSON.stringify({ ok: false, error: 'offline' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } });
  }
}

function notifyOffline() {
  self.clients.matchAll({ includeUncontrolled: true }).then((cs) => {
    cs.forEach((c) => c.postMessage({ type: 'offline-served-from-cache' }));
  });
}
