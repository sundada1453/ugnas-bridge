/* ugnas-bridge PWA service worker（docs/30 D3）
 *
 * 策略：
 * - precache：应用壳（/、manifest、图标）
 * - 前端壳与 /static/*：network-first，保证改完刷新即生效；离线再回缓存
 * - /api/* GET：network-first（成功回写缓存；离线回缓存——离线壳数据源）
 * - /open/*、跨域：不拦截（直达跳转语义不变）
 */
const VERSION = 'v2.1m-1';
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
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith('/open/')) return;
  if (url.pathname.startsWith('/api/')) {
    e.respondWith(apiStrategy(req));
    return;
  }
  e.respondWith(staticStrategy(req));
});

async function staticStrategy(req) {
  const url = new URL(req.url);
  const isShell = req.mode === 'navigate' || url.pathname === '/' || url.pathname === '/manifest.json';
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
  const res = await fetch(req);
  if (res.ok && res.type === 'basic') {
    const c = await caches.open(SHELL_CACHE);
    c.put(req, res.clone());
  }
  return res;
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
