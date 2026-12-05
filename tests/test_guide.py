"""复制介绍（2026-12-05 Bowen）：发一条口味、一条介绍；介绍点一下就复制，代替标题右边的「活动」（活动挪到设置）。
介绍跟库存联动：某个系列整个没货（扣掉预定也算），复制里就没有它；到货了自动回来。标题跟复制口味一样现算（【叫法】口数 | $价钱，价钱照系统的）。
Bowen 发来的标准答案见 WANT。旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_guide.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
SER = [("Ali", 60, 3), ("Ali Plus", 70, 3), ("Bar Pro", 70, 3), ("One", 90, 0), ("Storm", 90, 3), ("Star", 110, 2), ("Cig", 180, 1)]
items, moves = {}, {}
for k, (sr, pr, q) in enumerate(SER):
    sku = "XF-%02d" % (k + 1)
    items[sku] = {"sku": sku, "series": sr, "variant": "Grape Ice", "name": "葡萄冰", "price_aud": pr, "cost_aud": 30, "status": "在售"}
    if q: moves["m-" + sku] = {"type": "in", "sku": sku, "name": "葡萄冰", "qty": q, "date": TODAY, "at": TODAY + "T01:00:00Z", "cost": 30 * q, "note": "进货"}
V1 = {"items": items, "movements": moves, "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
FMT = {"head": "📦In Stock:", "foot": "", "alias": {"One": "IGET One"}, "order": ["Ali", "Ali Plus", "Bar Pro", "One", "Storm", "Star"], "cn": False, "series": True, "price": True, "fruits": True}
SERIES = {"puffs": {"Ali": "9K", "Ali Plus": "12K", "Bar Pro": "10K", "One": "12K", "Storm": "20K", "Star": "85K"}}
PROMOS = {"list": [{"id": "pm-1", "title": "Storm", "text": "Storm is new", "imgs": [], "on": True, "at": TODAY + "T01:00:00Z"}]}
WANT = """📖 Product Guide

【Ali】9K | $60
A well-known classic with its signature gold design.

【Ali Plus】12K | $70
An upgraded version of Ali with an extra 3K puffs.

【Bar Pro】10K | $70
One of the most popular models from IGET.

【Storm】20K | $90
Rechargeable, with adjustable ice and sweetness (3 levels each).

【Star】85K | $110
Our highest puff count model, also rechargeable."""
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}, "copyfmt": FMT, "series": SERIES, "promos": PROMOS}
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
go = lambda pg, h: (pg.evaluate(f"location.hash = '#{h}'"), pg.wait_for_timeout(300))
def guide(pg, wait=400):
    go(pg, "inventory"); pg.evaluate("navigator.clipboard.writeText('(空)')"); pg.click("#hd-guide"); pg.wait_for_timeout(wait); return pg.evaluate("navigator.clipboard.readText()")
def save(pg):
    pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=4000)
    except Exception: pass
    pg.wait_for_timeout(400)
def mv(pg, col, mid, sku, typ, q):
    pg.evaluate("(a) => window.__remoteWrite(a[0], a[1], a[2])", [col, mid, {"type": typ, "sku": sku, "name": "葡萄冰", "qty": q, "date": TODAY, "at": TODAY + "T05:00:00Z", "note": "测试"} | ({"cost": 30 * q} if typ == "in" else {})]); pg.wait_for_timeout(700)
def newpage(ctx, slow=None):
    pg = ctx.new_page(); pg.set_default_timeout(8000)
    if slow: pg.add_init_script("window.__MOCK_SLOW = " + json.dumps(slow) + ";")
    pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
    for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000); pg.wait_for_timeout(300)
    return pg

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}, "copyfmt": FMT, "series": SERIES, "promos": PROMOS})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        print("== " + mode)
        pg = newpage(ctx); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.wait_for_function("window.__GM.S.series && window.__GM.S.copyfmt")
        check("库存页标题右边：「活动」换成了「介绍」，在「复制口味」旁边", pg.is_visible("#hd-guide") and pg.inner_text("#hd-guide") == "介绍" and pg.locator("#hd-promo").count() == 0 and pg.evaluate("document.getElementById('hd-guide').nextElementSibling.id") == "inv-copy")
        tops = []
        for W in (390, 393):
            pg.set_viewport_size({"width": W, "height": 844}); pg.wait_for_timeout(120); tops.append(pg.evaluate("Math.round(document.getElementById('inv-copy').getBoundingClientRect().top)"))
        check("390 / 393 宽：按钮还跟标题一行", all(t < 120 for t in tops), tops)
        # 还没写介绍：点了提示，并打开写介绍的地方
        t = guide(pg)
        check("还没写介绍：点「介绍」不复制，打开写介绍的地方", t == "(空)" and pg.is_visible("#gd-paste"), t)
        # 粘贴 Bowen 那一整段
        pg.fill("#gd-paste", WANT); pg.click("#gd-go"); pg.wait_for_timeout(250)
        msg = pg.inner_text("#gd-msg")
        check("粘贴整段：设好了 5 个系列，标题一行「📖 Product Guide」", "设好了 5 个系列" in msg and pg.input_value("#gd-head") == "📖 Product Guide", msg)
        check("每个系列的介绍填进对应的框（Storm 那句、One 空着）", pg.input_value('[data-gdd="Storm"]') == "Rechargeable, with adjustable ice and sweetness (3 levels each)." and pg.input_value('[data-gdd="One"]') == "")
        check("下面的样子 = Bowen 发来的那段，一字不差", pg.inner_text("#gd-prev") == WANT, pg.inner_text("#gd-prev"))
        save(pg)
        sv = pg.evaluate("window.__GM.S.series")
        check("介绍存在系列资料（meta/series desc），口数没被冲掉", set((sv.get("desc") or {}).keys()) == {"Ali", "Ali Plus", "Bar Pro", "Storm", "Star"} and sv.get("puffs") == SERIES["puffs"], sv)
        t = guide(pg)
        check("点「介绍」：复制出来跟 Bowen 发来的一字不差", t == WANT, t)
        # 联动 1：Star 卖光（2 根出库）→ 介绍里没有 Star
        col = "v2_movements" if mode == "新结构" else "movements"  # 新结构：单独的流水在 v2_movements
        mv(pg, col, "m-out-star", "XF-06", "out", 2)
        t = guide(pg)
        check("联动：Star 整个卖光 → 介绍里没有 Star，别的照旧", "Star" not in t and t == WANT.rsplit("\n\n【Star】", 1)[0], t[-120:])
        check("提示里写 Star 没货、没写", "Star" in pg.inner_text("#toast") and "没货" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        # 联动 2：Star 到货 1 根 → 回来；被预定占满 → 又没有（跟复制口味一样按扣掉预定后能卖的）
        mv(pg, col, "m-in-star", "XF-06", "in", 1)
        t = guide(pg)
        check("Star 到货了：自动回到介绍里（最后一段）", t.endswith("【Star】85K | $110\nOur highest puff count model, also rechargeable."), t[-80:])
        rord = {"status": "reserved", "date": TODAY, "at": TODAY + "T06:00:00Z", "customer": "Kim", "lines": [{"sku": "XF-06", "name": "葡萄冰", "qty": 1, "unit_price": 110}], "delivery_fee": 0, "payment": "", "note": ""}
        if mode == "新结构": rord["picks"] = []
        pg.evaluate("(a) => window.__remoteWrite(a[0], 'o-r1', a[1])", ["v2_orders" if mode == "新结构" else "orders", rord]); pg.wait_for_timeout(700)
        t = guide(pg)
        check("Star 唯一 1 根被预定占了：介绍里又没有 Star（跟复制口味一样）", "Star" not in t, t[-80:])
        # 联动 3：价钱照系统的
        pg.evaluate("() => window.__remoteWrite('items', 'XF-01', Object.assign({}, window.__GM.S.items.find(i => i.sku === 'XF-01'), { price_aud: 65 }))"); pg.wait_for_timeout(600)
        t = guide(pg)
        check("Ali 改成 $65：介绍里「【Ali】9K | $65」（价钱不写死）", t.split("\n")[2] == "【Ali】9K | $65", t.split("\n")[:3])
        # One 写了介绍、也到货了 → 照顺序出现在 Bar Pro 和 Storm 之间，叫 IGET One
        go(pg, "settings"); pg.click("#gd-edit"); pg.wait_for_selector('[data-gdd="One"]')
        pg.fill('[data-gdd="One"]', "Classic IGET quality."); save(pg)
        t = guide(pg)
        check("One 写了介绍但现在没货：不写", "IGET One" not in t)
        mv(pg, col, "m-in-one", "XF-04", "in", 2)
        t = guide(pg)
        i1, i2, i3 = t.find("【Bar Pro】"), t.find("【IGET One】12K | $90\nClassic IGET quality."), t.find("【Storm】")
        check("One 到货：出现在 Bar Pro 和 Storm 之间（按复制口味的顺序），标题叫 IGET One", 0 < i1 < i2 < i3, t)
        # 设置：介绍那行写几个系列；活动挪到设置里还能打开
        go(pg, "settings"); pg.wait_for_timeout(400)
        check("设置「复制介绍」写：写了 6 个系列的介绍；现在复制会写 5 个（Star 没货）", "写了 6 个系列的介绍" in pg.inner_text("#gd-sum") and "现在复制会写 5 个" in pg.inner_text("#gd-sum") and "Star" in pg.inner_text("#gd-sum"), pg.inner_text("#gd-sum"))
        pg.click("#set-promo"); pg.wait_for_timeout(300)
        check("活动挪到设置里：「活动（图片和话术）」打开以前的活动", pg.inner_text("#sheet-title") == "活动" and "Storm is new" in pg.inner_text("#sheet-form"))
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
        # 复制口味不受影响
        go(pg, "inventory"); pg.click("#inv-copy"); pg.wait_for_timeout(400)
        check("复制口味照旧（开头 📦In Stock:，不带介绍）", pg.evaluate("navigator.clipboard.readText()").startswith("📦In Stock:") and "Rechargeable" not in pg.evaluate("navigator.clipboard.readText()"))
        # 改「复制口味的格式」再保存：介绍的标题（同一份 meta/copyfmt 里的 ghead）不能被冲掉（12-05 22:31 真实数据里就是这样丢的）
        go(pg, "settings"); pg.click("#cf-edit"); pg.wait_for_selector("#sheet #cf-foot")
        pg.fill("#cf-foot", "📍Pickup in Suburb\n🚗Delivery starts at 3 sticks with extra fee"); pg.click("#sheet-save"); pg.wait_for_selector("#sheet", state="hidden"); pg.wait_for_timeout(400)
        fm = pg.evaluate("window.__dump('meta').copyfmt")
        check("改复制口味的格式、保存：介绍标题还在（ghead 没被冲掉），结尾两行存上", fm.get("ghead") == "📖 Product Guide" and fm.get("foot", "").count("\n") == 1, fm)
        t = guide(pg)
        check("改完格式再点「介绍」：第一行还是 📖 Product Guide，介绍不带复制口味的结尾", t.startswith("📖 Product Guide\n\n【Ali】") and "Pickup" not in t, t[:40])
        check("没有报错", not errs, errs)
        pg.close()
        # 再打开、系列资料还在路上（Firebase 慢 4 秒）：点「介绍」照样马上有（存在这台手机）
        pg = newpage(ctx, {"meta/series": 4000, "meta/copyfmt": 4000})
        t = guide(pg)
        # （假 Firebase 每次打开都从 __SEED 重来，Ali 回到 $60；要看的是介绍、标题、口数在格式还没到时就有）
        check("再打开、系列资料还没从 Firebase 读到：点「介绍」照样有（这台手机存的）", t.startswith("📖 Product Guide\n\n【Ali】9K | $60\nA well-known classic") and "Rechargeable" in t, t[:60])
        pg.close(); ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
