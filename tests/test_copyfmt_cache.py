"""复制口味的格式、活动 存在这台手机（2026-12-04 Bowen：粘贴一点都不稳定——写了系列标题、开头一行、最后一行，切换 App 回来点复制，有时候没有这些）
原因：v49 起打开先用快照（fb-snap）马上能复制，可快照里没有「复制口味的格式」（meta/copyfmt），要等 Firebase 读完才到；这几秒里点复制 = 默认格式。活动（meta/promos）一样，刚打开显示「还没有活动」。
现在：两个都存一份在 localStorage（fb-meta:<uid>），打开马上有；这台手机从没读到过格式时，点复制先交出剪贴板，等格式到了再填内容。
旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_copyfmt_cache.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, ser, v, n, fr="": {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 90, "cost_aud": 30, "status": "在售", "fruits": fr}
FMT = {"head": "Hi mate 👋 here's what I've got:", "foot": "Pickup in Station St or delivery", "series": True, "price": True, "fruits": True, "cn": False, "alias": {"One": "IGET ONE"}}
PROMO = {"list": [{"id": "pm-1", "title": "买三送一", "text": "Buy 3 get 1 free", "imgs": [], "on": True, "at": TODAY + "T01:00:00Z"}]}
V1 = {"items": {"XF-01": IT("XF-01", "Storm", "Berry Bliss", "缤纷莓果", "Mixed Berries"), "XF-02": IT("XF-02", "Storm", "Cola Ice", "可乐冰")},
      "movements": {"m-1": {"type": "in", "sku": "XF-01", "name": "缤纷莓果", "qty": 10, "date": TODAY, "at": TODAY + "T01:00:00Z", "cost": 300, "note": "进货"},
                    "m-2": {"type": "in", "sku": "XF-02", "name": "可乐冰", "qty": 10, "date": TODAY, "at": TODAY + "T01:00:00Z", "cost": 300, "note": "进货"}},
      "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}, "copyfmt": FMT, "promos": PROMO}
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
    results.append(bool(ok)); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))
def page(ctx, slow=None):
    pg = ctx.new_page(); pg.set_default_timeout(8000)
    if slow: pg.add_init_script("window.__MOCK_SLOW = " + json.dumps(slow) + ";")
    pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
    for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000)
    return pg
clip = lambda pg: pg.evaluate("navigator.clipboard.readText()")
def copy(pg, wait=400):
    pg.evaluate("navigator.clipboard.writeText('(空)')"); pg.click("#inv-copy"); pg.wait_for_timeout(wait); return clip(pg)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}, "copyfmt": FMT, "promos": PROMO})
        mk = lambda: br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        print("== " + mode)
        ctx = mk(); ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        # 第一次打开：格式读到了，复制有开头、结尾
        pg = page(ctx); pg.wait_for_timeout(2800)
        t = copy(pg)
        check("第一次打开（Firebase 读完）：复制有开头、结尾、括号说明", t.startswith(FMT["head"]) and t.endswith(FMT["foot"]) and "Berry Bliss (Mixed Berries)" in t, t)
        if os.environ.get("DBG"): print("   ", pg.evaluate("Object.keys(localStorage).filter(k => /fb-(meta|snap|last-user)/.test(k)).map(k => k + '=' + localStorage.getItem(k).slice(0, 60))"))
        pg.close()
        # 第二次打开（像切回 App 时 iPhone 已经把它关了）：Firebase 读格式、活动要 4 秒
        pg = page(ctx, {"meta/copyfmt": 4000, "meta/promos": 4000})
        snap = pg.evaluate("window.__fbSnapOn && window.__fbSnapOn()")
        t = copy(pg)
        check("再打开、格式还没从 Firebase 读到时马上点复制：照样有开头、结尾（用这台手机存的格式）", t.startswith(FMT["head"]) and t.endswith(FMT["foot"]), [snap, t])
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(200); pg.click("#set-promo"); pg.wait_for_timeout(150)  # 2026-12-05 活动挪到设置
        check("再打开马上点「活动」：活动马上就在（不是「还没有活动」）", "Buy 3 get 1 free" in pg.inner_text("#sheet-form") and "还没有活动" not in pg.inner_text("#sheet-form"), pg.inner_text("#sheet-form")[:80])
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200); pg.evaluate("location.hash = '#inventory'"); pg.wait_for_timeout(300)
        # 在别的手机改了格式 → 这台手机读到后照新的，也存下来
        pg.wait_for_timeout(4200)
        pg.evaluate("(f) => window.__remoteWrite && window.__remoteWrite('meta', 'copyfmt', f)", dict(FMT, head="NEW HEAD"))
        pg.wait_for_timeout(600)
        t = copy(pg)
        check("别的手机改了开头：读到后照新的复制", t.startswith("NEW HEAD"), t[:40])
        pg.close()
        pg = page(ctx, {"meta/copyfmt": 4000})
        t = copy(pg)
        check("改过以后再打开、格式还在路上：用的是存下的新开头", t.startswith("NEW HEAD"), t[:40])
        pg.close(); ctx.close()
        # 新手机 / 清过数据：这台手机从没读到过格式，Firebase 读格式要 1.5 秒 → 点复制先等格式到了再复制
        ctx = mk(); ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = page(ctx, {"meta/copyfmt": 1500})
        had = pg.evaluate("!!window.__GM.S.copyfmt")
        t = copy(pg, 2200)
        check("这台手机从没读到过格式：点复制会等格式到了再填（不是默认格式）", t.startswith(FMT["head"]) and t.endswith(FMT["foot"]), [had, t[:60]])
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
