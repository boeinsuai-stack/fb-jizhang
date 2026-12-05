/* 离线也能打开 App：
   - 安装时把 App 本身和 Firebase、Excel 组件（都放在本站 vendor/ 里）全部存进手机
   - App 本身（SHELL 里的文件）：直接用手机里存的，马上打开（2026-11-16：以前先走网络、3 秒没回应才用存的，信号差时白屏 3 秒 × 2）。
     新版靠 sw.js 本身：CACHE 版本号一变，浏览器装上新的 Service Worker、把新文件整套存好，下次打开就是新版；
     开着的时候 shim.js 会提示「有新版 · 点一下更新」。页面带 cache:"reload" / "no-store" 来要的照旧走网络
   - 其他本站文件（恢复页 import.html 等）：先走网络，3 秒没回应或没网就用手机里存的
   - vendor/ 里的文件带版本号、不会变：直接用手机里存的
   - 字体：有就存，没网时用存过的（拿不到就用系统字体，不影响使用）
   数据由 Firestore 离线缓存负责：没网时照常记账，联网后自动上传 */
const CACHE = "fb-app-v56";
const SHELL = ["./", "index.html", "v2.js", "orderparse.js", "shim.js", "firebase-config.js", "manifest.webmanifest", "icons/icon-192.png", "icons/apple-touch-icon.png",
  "vendor/firebasejs/10.12.2/firebase-app-compat.js", "vendor/firebasejs/10.12.2/firebase-auth-compat.js", "vendor/firebasejs/10.12.2/firebase-firestore-compat.js",
  "vendor/xlsx/0.18.5/xlsx.full.min.js"];
/* 装新版（2026-12-06 Bowen：v54 发布后手机一直不更新）：以前 addAll(SHELL) 走浏览器缓存——GitHub 给每个文件 10 分钟有效期，
   缓存里还是旧文件时，新版本号的壳里装的是旧代码，以后一直从这里打开旧版，「有新版」点了也没用（真 Service Worker 模拟复现）。
   现在 App 本身的文件都带 ?v=版本号 直接找服务器要（浏览器缓存、GitHub 的 CDN 里都没有这个地址），存的时候去掉 ?v=；
   index.html 里的版本号跟 CACHE 对不上（服务器还没换好）就这次不装，留着旧版，下次打开再试——绝不把旧文件装进新壳 */
self.addEventListener("install", (e) => { e.waitUntil((async () => {
  const c = await caches.open(CACHE);
  try {
    await Promise.all(SHELL.map(async (p) => {
      const key = new URL(p, self.registration.scope), vendor = p.startsWith("vendor/"), u = new URL(key);
      if (!vendor) u.searchParams.set("v", CACHE); // vendor/ 带版本号、不会变，照常拿
      const res = await fetch(u.href, { cache: vendor ? "default" : "reload" });
      if (!res.ok) throw new Error(p + " " + res.status);
      if (p === "index.html" || p === "./") { const t = await res.clone().text(); if (!t.includes('name="app-version" content="' + CACHE + '"')) throw new Error(p + " 还不是 " + CACHE); }
      await c.put(key.href, res);
    }));
  } catch (err) { await caches.delete(CACHE); throw err; }
  await self.skipWaiting();
})()); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });

const SHELL_PATHS = new Set(SHELL.map((p) => new URL(p, self.registration.scope).pathname));
const put = (req, res) => { if (res && (res.ok || res.type === "opaque")) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); } return res; };
const fromCache = (req) => caches.match(req, { ignoreSearch: true }).then((r) => r || (req.mode === "navigate" ? caches.match("index.html") : undefined));

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  const same = url.origin === location.origin, font = /fonts\.(googleapis|gstatic)\.com/.test(url.hostname);
  if (!same && !font) return; // Firebase 数据、Google 登录等不经过这里
  if (same && url.pathname.endsWith("/sw.js")) return; // 查新版（shim 带 ?t= 要的）：直接找服务器，不存

  if (same && url.pathname.includes("/vendor/")) { // 带版本号，不会变
    e.respondWith(caches.match(req).then((r) => r || fetch(req).then((res) => put(req, res))));
    return;
  }
  if (font) { // 先用存的，后台顺便更新
    e.respondWith(caches.match(req).then((r) => { const net = fetch(req).then((res) => put(req, res)).catch(() => r); return r || net; }));
    return;
  }
  if (same && SHELL_PATHS.has(url.pathname) && req.cache !== "reload" && req.cache !== "no-store") { // App 本身：先用存的
    e.respondWith(caches.match(req, { ignoreSearch: true }).then((r) => r || fetch(req).then((res) => put(req, res))));
    return;
  }
  // 其他本站文件：网络优先，3 秒超时就用手机里存的
  e.respondWith(new Promise((resolve) => {
    let done = false;
    const fallback = () => fromCache(req).then((r) => { if (r && !done) { done = true; resolve(r); } return r; });
    const timer = setTimeout(fallback, 3000);
    // App 本身的文件（页面带 cache:"reload" 来要的，或带 ?v=）存回不带 ?v= 的地址，免得一个文件存好几份
    const key = same && SHELL_PATHS.has(url.pathname) ? url.origin + url.pathname : req;
    fetch(req).then((res) => { clearTimeout(timer); put(key, res); if (!done) { done = true; resolve(res); } })
      .catch(() => { clearTimeout(timer); fallback().then((r) => { if (!done) { done = true; resolve(r || Response.error()); } }); });
  }));
});
