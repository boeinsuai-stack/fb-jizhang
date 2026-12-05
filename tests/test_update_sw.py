"""换新版（开着真的 Service Worker）：2026-12-06 v54 发布后 Bowen 的手机一直不更新。
以前 sw.js 装新版时 addAll 走浏览器缓存（GitHub 每个文件给 10 分钟有效期），缓存 / CDN 里还是旧文件时，新版本号的壳里装的是旧代码，
以后一直打开旧版，「有新版」点了也没用。这里模拟：
1) 线上换成新版，但不带参数的地址还在给旧文件（= 浏览器缓存 / GitHub 的 CDN 没过期）→ 重新打开两次以内必须是新版
2) 手机里存的壳已经坏了（新版本号、旧 index.html）→ 显示「有新版」，点一下修好
3) 服务器只换了一半（sw.js 新了、index.html 还是旧的）→ 不装（旧版照常能用），换好以后再打开就是新版
用编的小数据，GitHub 上也跑。运行：python3 tests/test_update_sw.py"""
import os, re, sys, json, shutil, tempfile, functools, http.server, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)[:200]) if extra and not ok else ""))

VER = re.search(r'const CACHE = "([^"]+)"', (PUB / "sw.js").read_text(encoding="utf8")).group(1)
OLD, NEW2 = VER + "-old", VER + "-next"
tmp = pathlib.Path(tempfile.mkdtemp())
def site(name, ver_sw, ver_page):
    d = tmp / name; shutil.copytree(PUB, d)
    fb = d / "vendor/firebasejs/10.12.2"
    (fb / "firebase-app-compat.js").write_text(MOCK, encoding="utf8"); (fb / "firebase-auth-compat.js").write_text(""); (fb / "firebase-firestore-compat.js").write_text("")
    (d / "sw.js").write_text((d / "sw.js").read_text(encoding="utf8").replace(VER, ver_sw), encoding="utf8")
    (d / "index.html").write_text((d / "index.html").read_text(encoding="utf8").replace('content="' + VER + '"', 'content="' + ver_page + '"'), encoding="utf8")
site("old", OLD, OLD); site("new", VER, VER); site("half", NEW2, VER); site("next", NEW2, NEW2)
# 每次发布的文件时间都更新（GitHub 也是）：不然浏览器带着上次的修改时间来问，测试服务器按秒比会回「没变」（304）
import time
for k, name in enumerate(("old", "new", "half", "next")):
    t0 = time.time() - 3600 + k * 600
    for f in (tmp / name).rglob("*"):
        if f.is_file(): os.utime(f, (t0, t0))
st = {"cur": "old", "stale": False}   # stale：不带参数的地址（sw.js 以外）还给旧文件 = 浏览器缓存 / CDN 没过期

class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def translate_path(self, path):
        rel = os.path.relpath(super().translate_path(path), str(tmp))
        plain = "?" not in self.path
        which = "old" if (st["stale"] and plain and not self.path.split("?")[0].endswith("/sw.js")) else st["cur"]
        return str(tmp / which / rel)
    def end_headers(self):
        self.send_header("Cache-Control", "max-age=600"); super().end_headers()   # 跟 GitHub Pages 一样
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(tmp)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
SEED = {"items": {"XF-01": {"sku": "XF-01", "series": "Bar Pro", "variant": "Banana Buzz", "name": "香蕉", "price_aud": 60, "cost_aud": 30, "status": "在售"}}, "meta": {"backfill": {"done": True}}}

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
    ctx.add_init_script("window.__SEED = " + json.dumps(SEED) + ";")
    errs = []
    def launch(wait=2500):  # 重新打开 App = 关掉所有页、新开一页
        for x in ctx.pages: x.close()
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.goto(URL); pg.wait_for_selector("header.top", timeout=15000); pg.wait_for_timeout(wait); return pg
    ver = lambda pg: pg.evaluate("document.querySelector('meta[name=app-version]').content")
    # 浏览器什么时候自己去查 sw.js 不一定（iPhone 也一样）：测试里显式让它查一次（= App 开着的这段时间里浏览器查过了），等装完
    idle = lambda pg: pg.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.update().catch(() => {}).then(() => new Promise((ok) => { const w = r && (r.installing || r.waiting); if (!w) return ok(); w.addEventListener('statechange', () => (w.state === 'activated' || w.state === 'redundant') && ok()); setTimeout(ok, 8000); })))")

    pg = launch(); idle(pg); pg = launch()
    check("装好旧版：Service Worker 管着页面，版本 = 旧版", ver(pg) == OLD and pg.evaluate("!!navigator.serviceWorker.controller"), ver(pg))
    # 1) 线上换新版，但不带参数的地址还给旧文件
    st.update(cur="new", stale=True)
    pg = launch(1000); pg.evaluate("window.__fbCheckUpdate()"); pg.wait_for_timeout(800)
    check("线上换成新版：标题下出现「有新版」", ver(pg) == OLD and pg.locator("#update-bar").count() == 1, ver(pg))
    pg.click("#update-bar"); pg.wait_for_function("document.querySelector('meta[name=app-version]').content === '" + VER + "'", timeout=20000); pg.wait_for_timeout(1500)
    check("缓存 / CDN 还给旧文件时点「有新版」：刷新后就是新版（以前一直是旧版）", ver(pg) == VER, ver(pg))
    pg = launch()
    check("再打开还是新版", ver(pg) == VER, ver(pg))
    keys = pg.evaluate("caches.keys().then((ks) => Promise.all(ks.map((k) => caches.open(k).then((c) => c.keys()).then((rs) => [k, rs.map((r) => r.url)]))))")
    check("手机里只留新版那一份；存的地址都不带 ?v= / ?t=", len(keys) == 1 and keys[0][0] == VER and not any("?" in u for u in keys[0][1] if u.startswith(URL.rsplit("/", 1)[0])), keys)
    check("存的 index.html 是新版", VER in pg.evaluate("caches.match('index.html').then((r) => r.text())"))
    # 2) 壳坏了：新版本号的壳里是旧 index.html（以前的 sw.js 会装成这样）→「有新版」点一下修好
    pg.evaluate("""(o) => caches.open(o.v).then(async (c) => { const t = await (await c.match('index.html')).text(); const bad = t.replace('content="' + o.v + '"', 'content="' + o.old + '"');
      for (const u of ['index.html', './']) await c.put(new URL(u, location.href).href, new Response(bad, { headers: { 'Content-Type': 'text/html' } })); })""", {"v": VER, "old": OLD})
    st["stale"] = False
    pg = launch(1000); pg.evaluate("window.__fbCheckUpdate()"); pg.wait_for_timeout(800)
    check("壳里是旧代码：打开是旧版，标题下出现「有新版」", ver(pg) == OLD and pg.locator("#update-bar").count() == 1, ver(pg))
    pg.click("#update-bar"); pg.wait_for_function("document.querySelector('meta[name=app-version]').content === '" + VER + "'", timeout=20000); pg.wait_for_timeout(1500)
    check("点「有新版」：换好文件、刷新后是新版，不再提示", ver(pg) == VER and pg.locator("#update-bar").count() == 0, ver(pg))
    pg = launch()
    check("再打开还是新版", ver(pg) == VER)
    # 3) 服务器只换了一半：sw.js 新了、index.html（带参数也是）还是旧的 → 这次不装，旧版照常
    st["cur"] = "half"
    pg = launch(); idle(pg); pg = launch()
    check("服务器只换了一半：不装，还是原来的版本，页面正常", ver(pg) == VER and pg.locator("header.top").count() == 1 and pg.evaluate("caches.keys()") == [VER], pg.evaluate("caches.keys()"))
    st["cur"] = "next"
    pg = launch(); idle(pg); pg = launch()
    check("换好以后：再打开就是下一版", ver(pg) == NEW2, ver(pg))
    pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300)
    check("设置里写着这台手机的版本（下一版）", NEW2.replace("fb-app-", "") in pg.inner_text("#ver-sum"), pg.inner_text("#ver-sum"))
    check("没有报错", not errs, errs[:3])
    br.close()
srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
