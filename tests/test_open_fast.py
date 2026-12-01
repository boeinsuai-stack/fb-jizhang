"""打开要快（2026-12-02 Bowen：打开要等两三秒，还不能复制口味；标题下一直写「正在跟云端对」）
真实数据（12-01：333 单 / 1058 条流水）CPU 降速 4 倍量过：一次整页重画 1 秒多，一大半花在眼前看不到的地方；Firebase 读完换数据时又整页重画一遍。
- 先画眼前这一页，别的（导航上的数字、库存页「交货 / 要找」、体检、库存模式那一半）放到后面一件一件做 —— 照样会出来
- 库存页默认「下单」：切到「库存」马上是对的数字
- Firebase 读完跟上次存的一模一样 → 不再整页重画；不一样 → 照样换成新的
- 有网时前 6 秒不显示「正在跟云端对」，6 秒还没对上才显示
用编出来的小数据（新结构），GitHub 上也跑。运行：python3 tests/test_open_fast.py"""
import os, sys, json, time, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
results = []
def check(name, ok, extra=""):
    results.append(bool(ok)); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))
item = lambda sku, en, cn: (sku, {"sku": sku, "series": "One", "variant": en, "name": cn, "price_aud": 30, "cost_aud": 20, "status": "在售"})
def v1(apple_in):
    return {"items": dict([item("XF-01", "Apple", "苹果"), item("XF-02", "Mango", "芒果")]),
            "movements": {"in-1": {"type": "in", "sku": "XF-01", "name": "苹果", "qty": apple_in, "date": TODAY, "at": TODAY + "T01:00:00Z", "note": "进货"},
                          "in-2": {"type": "in", "sku": "XF-02", "name": "芒果", "qty": 2, "date": TODAY, "at": TODAY + "T01:00:00Z", "note": "进货"},
                          "o1-XF-01": {"type": "out", "sku": "XF-01", "name": "苹果", "qty": 1, "date": TODAY, "at": TODAY + "T02:00:00Z", "order_id": "o1", "note": "卖出"}},
            "orders": {"o1": {"status": "paid", "date": TODAY, "at": TODAY + "T02:00:00Z", "customer": "Valentine", "payment": "现金", "lines": [{"sku": "XF-01", "name": "苹果", "qty": 1, "unit_price": 30}], "delivery_fee": 0, "note": ""},
                       # 今天交货的预定：导航「预定」上要有角标 1，库存页上面「交货 1 单」
                       "r1": {"status": "reserved", "date": TODAY, "at": TODAY + "T03:00:00Z", "customer": "Ann", "lines": [{"sku": "XF-02", "name": "芒果", "qty": 1, "unit_price": 30}], "delivery_fee": 0, "note": "", "meet_date": TODAY}},
            "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
def v2(d):
    (tmp / "a.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "a.json"), str(tmp / "b.json")], check=True, capture_output=True)
    x = json.loads((tmp / "b.json").read_text(encoding="utf8")); x["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}; return x
A, B = v2(v1(6)), v2(v1(9))  # A：苹果 6−1=5、芒果 2−1(预定)=1 → 能卖 6；B：另一台手机又进了 3 根苹果 → 能卖 9
cols = ["items", "customers", "followups", "v2_orders", "v2_movements", "v2_purchases", "v2_transfers", "v2_settlements", "v2_expenses", "v2_batches"]
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
TOT = "(document.getElementById('sb-total') || {}).textContent || ''"

def ctx_for(br, second_seed, slow_ms, old_sync=False):
    ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
    ctx.add_init_script("""(() => { const n = +(sessionStorage.getItem('n') || 0) + 1; sessionStorage.setItem('n', n);
      localStorage.setItem('fb-last-user', JSON.stringify({ uid: 'u-test', email: '', displayName: '测试' }));
      localStorage.setItem('fb-schema', JSON.stringify({ version: 2 }));
      if (n > 1 && %s) localStorage.setItem('fb-synced:u-test', String(Date.now() - 3600e3));
      window.__SEED = n === 1 ? %s : %s; window.__MOCK_SLOW = n === 1 ? {} : %s; })();""" % ("true" if old_sync else "false", json.dumps(A, ensure_ascii=False), json.dumps(second_seed, ensure_ascii=False), json.dumps({c: slow_ms for c in cols})))
    pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
    pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
    pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.goto(URL); pg.wait_for_function("window.__fbSnapOn && !window.__fbSnapOn() && Object.keys(localStorage).includes('fb-snap:u-test')", timeout=15000)
    return ctx, pg, errs

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    # ① 数据没变：再打开
    ctx, pg, errs = ctx_for(br, A, 2500)
    pg.reload(); pg.wait_for_function("window.__fbSnapOn && window.__fbSnapOn()", timeout=5000)
    pg.wait_for_timeout(600)
    check("① 再打开（Firebase 还在读）：库存页默认「下单」", pg.evaluate("document.getElementById('inv-view').classList.contains('m-order')"))
    check("① 导航「预定」角标、库存页「交货 1 单」照样出来（放到后面画的）", pg.evaluate("document.getElementById('rv-badge').textContent") == "1" and "交货" in pg.inner_text("#td-strip"),
          (pg.evaluate("document.getElementById('rv-badge').textContent"), pg.inner_text("#td-strip")))
    pg.evaluate("navigator.clipboard.writeText('')"); pg.click("#inv-copy"); pg.wait_for_timeout(300)
    check("① Firebase 还没读完就能复制口味", "Apple" in (pg.evaluate("navigator.clipboard.readText()") or ""), pg.evaluate("navigator.clipboard.readText()"))
    pg.click('#inv-seg [data-im="stock"]'); pg.wait_for_timeout(50)
    check("① 切到「库存」马上是对的数字（能卖 6）", pg.evaluate(TOT) == "6", pg.evaluate(TOT))
    pg.click('#inv-seg [data-im="order"]')
    n0 = pg.evaluate("window.__fbRenderN"); pg.wait_for_function("!window.__fbSnapOn()", timeout=8000); pg.wait_for_timeout(800)
    check("① Firebase 读完、跟上次存的一样：不再整页重画", isinstance(n0, int) and pg.evaluate("window.__fbRenderN") == n0, (n0, pg.evaluate("window.__fbRenderN")))
    check("① 页面没有报错", not errs, errs[:2]); ctx.close()

    # ② 数据变了（另一台手机进了货）
    ctx, pg, errs = ctx_for(br, B, 2500)
    pg.reload(); pg.wait_for_function("window.__fbSnapOn && window.__fbSnapOn()", timeout=5000)
    pg.click('#inv-seg [data-im="stock"]'); pg.wait_for_timeout(100)
    first = pg.evaluate(TOT)
    pg.wait_for_function("!window.__fbSnapOn()", timeout=8000); pg.wait_for_timeout(800)
    check("② 先显示上次的 6，读完换成新的 9", first == "6" and pg.evaluate(TOT) == "9", (first, pg.evaluate(TOT)))
    check("② 页面没有报错", not errs, errs[:2]); ctx.close()

    # ③ 上次跟云端对上是 1 小时前、这次云端 9 秒才回
    ctx, pg, errs = ctx_for(br, A, 9000, old_sync=True)
    pg.reload(); pg.wait_for_function("window.__fbSnapOn && window.__fbSnapOn()", timeout=5000)
    pg.wait_for_timeout(3500)
    check("③ 有网、打开 4 秒内：不显示「正在跟云端对」", not pg.evaluate("!!document.getElementById('stale-bar')"))
    pg.wait_for_timeout(3500)
    bar = pg.evaluate("(document.getElementById('stale-bar') || {}).textContent || ''")
    check("③ 6 秒还没对上：显示「正在跟云端对 · 现在显示的是这台手机 … 存的数据」", "正在跟云端对" in bar, bar)
    check("③ 页面没有报错", not errs, errs[:2]); ctx.close()
    br.close()
print(f"{sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
