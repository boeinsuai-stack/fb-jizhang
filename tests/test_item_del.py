"""删掉口味（2026-12-06 Bowen：拼错的重复口味会同时存在，想删也没有删除按钮）
- 编辑香型最下面「删掉这个口味」：只有一条记录都没有的（没进过货、没卖过、没订过、没往来、没人问过）才有，点两下删；购物车里有它就拿掉
- 有记录的：不给删，写出有哪些记录，提示改成停售
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_item_del.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, v, n: {"sku": sku, "series": "Ali Plus", "variant": v, "name": n, "price_aud": 70, "cost_aud": 33, "status": "在售", "created_at": "2026-11-30T00:00:00Z"}
V1 = {"items": {"XF-01": IT("XF-01", "Chupa Chupa Strawberry", "草莓棒棒糖"), "XF-02": IT("XF-02", "Chuppa Chupps Strawberry", "Chuppa Chupps Strawberry"),
                "XF-03": IT("XF-03", "Grape Ice", "葡萄冰"), "XF-04": IT("XF-04", "Skittles", "彩虹糖"), "XF-05": IT("XF-05", "Kiwi Pineapple", "猕猴桃菠萝")},
      "movements": {"m-1": {"type": "in", "sku": "XF-01", "name": "XF-01", "qty": 10, "date": TODAY, "at": TODAY + "T01:00:00Z", "note": "进货", "cost": 330}},
      "orders": {"o-1": {"status": "已付款", "date": TODAY, "at": TODAY + "T02:00:00Z", "customer": "Amy", "payment": "现金", "lines": [{"sku": "XF-01", "name": "Chupa", "qty": 1, "unit_price": 70}]}},
      "expenses": {}, "purchases": {"p-1": {"date": TODAY, "at": TODAY + "T03:00:00Z", "supplier": "合伙人甲", "lines": [{"sku": "XF-04", "qty": 10, "unit_cost": 33}], "total": 330, "paid": False}},
      "transfers": {}, "settlements": {}, "customers": {},
      "followups": {"f-1": {"customer": "Ben", "date": None, "note": "等葡萄冰", "wants": [{"sku": "XF-03", "qty": 2}], "created_at": TODAY + "T04:00:00Z", "done": False}}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S };\n})();"
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            src = (PUB / "index.html").read_text(encoding="utf8"); i = src.rindex("})();")
            b = (src[:i] + EXPOSE + src[i + 5:]).encode("utf8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        return super().do_GET()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth")
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";")
        ctx.add_init_script("try { sessionStorage.setItem('fb-inv-mode', 'stock'); if (!sessionStorage.getItem('mk-cart-v1')) sessionStorage.setItem('mk-cart-v1', JSON.stringify({'XF-02': 2, 'XF-05': 1})); } catch (e) {}")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.items.length === 5 && window.__GM.S.orders.length === 1", timeout=15000); pg.wait_for_timeout(800)
        skus = lambda: sorted(i["sku"] for i in pg.evaluate("window.__GM.S.items"))
        def edit(sku):
            pg.click(f'#sb-cols [data-sbe="{sku}"]'); pg.wait_for_selector("#sheet #f-variant", timeout=4000); pg.wait_for_timeout(150)
        # 有记录的：不给删，写出有哪些记录
        for sku, want in (("XF-01", "流水 1、订单 1"), ("XF-03", "客人问过 1"), ("XF-04", "订货 1")):
            edit(sku); t = pg.inner_text("#sheet .it-del")
            check(f"{sku} 有记录：没有删除按钮，写「{want}」、改成停售", pg.locator("#f-idel").count() == 0 and want in t and "停售" in t, t)
            pg.click("#sheet-close"); pg.wait_for_timeout(200)
        # 没记录的（拼错重复加的 Chuppa Chupps Strawberry）：点两下删
        edit("XF-02")
        check("XF-02 没有记录：最下面有「删掉这个口味」", pg.is_visible("#f-idel") and "删掉这个口味" in pg.inner_text("#f-idel"))
        pg.click("#f-idel"); pg.wait_for_timeout(150)
        check("点一下先问「确定删掉 Chuppa Chupps Strawberry？再点一下」，还没删", "确定删掉 Chuppa Chupps Strawberry" in pg.inner_text("#f-idel") and "XF-02" in skus())
        pg.click("#f-idel"); pg.wait_for_selector("#sheet", state="hidden", timeout=4000); pg.wait_for_timeout(500)
        check("再点一下：删掉了，别的口味都在", skus() == ["XF-01", "XF-03", "XF-04", "XF-05"], skus())
        check("提示「已删掉 Ali Plus Chuppa Chupps Strawberry」", "已删掉 Ali Plus Chuppa Chupps Strawberry" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        cart = pg.evaluate("JSON.parse(sessionStorage.getItem('mk-cart-v1') || '{}')")
        check("购物车里的它也拿掉了，别的留着", cart == {"XF-05": 1}, cart)
        check("库存一览里没有它了", pg.locator('#sb-cols [data-sbe="XF-02"]').count() == 0)
        n = len(pg.evaluate("window.__GM.S.moves")), len(pg.evaluate("window.__GM.S.orders")), len(pg.evaluate("window.__GM.S.purchases"))
        check("账一条没动（流水 / 订单 / 订货）", n == (1, 1, 1), n)
        # 另一台手机刚在它上面记了东西：打开时还没有，点删时再查一次
        edit("XF-05")
        pg.evaluate("window.__remoteWrite('" + ("v2_movements" if mode == "新结构" else "movements") + "', 'm-x', { type: 'in', sku: 'XF-05', name: 'XF-05', qty: 2, date: '" + TODAY + "', at: '" + TODAY + "T05:00:00Z', note: '进货', cost: 66 })")
        pg.wait_for_function("window.__GM.S.moves.some((m) => m.sku === 'XF-05')", timeout=5000)
        pg.click("#f-idel"); pg.click("#f-idel"); pg.wait_for_timeout(500)
        check("打开以后另一台手机给它记了进货：再点删就不让删、写出来", "XF-05" in skus() and "刚有了记录" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        pg.click("#sheet-close"); pg.wait_for_timeout(200)
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
