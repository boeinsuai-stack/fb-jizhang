"""系列介绍并进「复制口味」（v61，2026-12-09 Bowen：介绍和口味整合成一个按钮；每个系列下面给一行让我编辑、介绍那个系列；「介绍」按钮去掉）。
v53（2026-12-05）起介绍是单独一个按钮、单独一条（📖 Product Guide + 每个系列一段）；现在复制口味时每个【系列】标题下面一行介绍，然后是口味。
介绍还是存在系列资料 meta/series.desc（Bowen 12-05 写的那几句原样留着），在「复制口味的格式」里每个系列下面那一格改。
跟库存联动照旧：整个系列没货（扣掉预定也算）整段不写，介绍跟着不写。旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_guide.py"""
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
FMT = {"head": "📦In Stock:", "foot": "🚗Delivery starts at 3 sticks with extra fee", "alias": {"One": "IGET One"}, "order": ["Ali", "Ali Plus", "Bar Pro", "One", "Storm", "Star", "Cig"], "cn": False, "series": True, "price": True, "fruits": True, "ghead": "📖 Product Guide"}
# 真实数据（12-09 中转站）里 Bowen 写的介绍：One、Cig 没写
DESC = {"Star": "Our highest puff count model, also rechargeable.", "Ali Plus": "An upgraded version of Ali with an extra 3K puffs.", "Bar Pro": "One of the most popular models from IGET.",
        "Storm": "Rechargeable, with adjustable ice and sweetness (3 levels each).", "Ali": "A well-known classic with its signature gold design."}
SERIES = {"puffs": {"Ali": "9K", "Ali Plus": "12K", "Bar Pro": "10K", "One": "12K", "Storm": "20K", "Star": "85K"}, "desc": DESC}
PROMOS = {"list": [{"id": "pm-1", "title": "Storm", "text": "Storm is new", "imgs": [], "on": True, "at": TODAY + "T01:00:00Z"}]}
WANT = """📦In Stock:

【Ali】9K | $60
A well-known classic with its signature gold design.
Grape Ice

【Ali Plus】12K | $70
An upgraded version of Ali with an extra 3K puffs.
Grape Ice

【Bar Pro】10K | $70
One of the most popular models from IGET.
Grape Ice

【Storm】20K | $90
Rechargeable, with adjustable ice and sweetness (3 levels each).
Grape Ice

【Star】85K | $110
Our highest puff count model, also rechargeable.
Grape Ice

【Cig】$180
Grape Ice

🚗Delivery starts at 3 sticks with extra fee"""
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
def copy(pg, wait=400):
    go(pg, "inventory"); pg.evaluate("navigator.clipboard.writeText('(空)')"); pg.click("#inv-copy"); pg.wait_for_timeout(wait); return pg.evaluate("navigator.clipboard.readText()")
def fmt_form(pg):
    go(pg, "settings"); pg.click("#cf-edit"); pg.wait_for_selector('#sheet [data-cfd="Ali"]')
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
        check("标题右边只有「复制口味」，没有单独的「介绍」按钮", pg.locator("#hd-guide").count() == 0 and pg.is_visible("#inv-copy") and pg.locator("#hd-promo").count() == 0)
        t = copy(pg)
        check("点「复制口味」：每个系列标题下面一行介绍，然后是口味（One 没货不写；Cig 没写介绍就没有那行）", t == WANT, t)
        # 联动：Star 卖光 → 整段（含介绍）不写；到货回来；被预定占满又没有
        col = "v2_movements" if mode == "新结构" else "movements"  # 新结构：单独的流水在 v2_movements
        mv(pg, col, "m-out-star", "XF-06", "out", 2)
        t = copy(pg)
        check("Star 整个卖光：Star 的标题和介绍都不写，别的照旧", "Star" not in t and "Our highest puff" not in t and t == WANT.replace("\n\n【Star】85K | $110\nOur highest puff count model, also rechargeable.\nGrape Ice", ""), t[-200:])
        mv(pg, col, "m-in-star", "XF-06", "in", 1)
        t = copy(pg)
        check("Star 到货：标题 + 介绍回来", "【Star】85K | $110\nOur highest puff count model, also rechargeable.\nGrape Ice" in t, t[-200:])
        rord = {"status": "reserved", "date": TODAY, "at": TODAY + "T06:00:00Z", "customer": "Kim", "lines": [{"sku": "XF-06", "name": "葡萄冰", "qty": 1, "unit_price": 110}], "delivery_fee": 0, "payment": "", "note": ""}
        if mode == "新结构": rord["picks"] = []
        pg.evaluate("(a) => window.__remoteWrite(a[0], 'o-r1', a[1])", ["v2_orders" if mode == "新结构" else "orders", rord]); pg.wait_for_timeout(700)
        t = copy(pg)
        check("Star 唯一 1 根被预定占了：又没有 Star 那段", "Star" not in t, t[-120:])
        pg.evaluate("() => window.__remoteWrite('items', 'XF-01', Object.assign({}, window.__GM.S.items.find(i => i.sku === 'XF-01'), { price_aud: 65 }))"); pg.wait_for_timeout(600)
        t = copy(pg)
        check("Ali 改成 $65：标题「【Ali】9K | $65」，下面照旧是介绍", t.split("\n")[2:4] == ["【Ali】9K | $65", DESC["Ali"]], t.split("\n")[:4])
        # 复制格式里：每个系列下面一格介绍（Bowen 写的那几句已经在里面）
        fmt_form(pg)
        check("「复制口味的格式」每个系列下面一格介绍，Bowen 写的已经填好（One 空着）", pg.input_value('#sheet [data-cfd="Storm"]') == DESC["Storm"] and pg.input_value('#sheet [data-cfd="One"]') == "")
        pg.fill('#sheet [data-cfd="One"]', "Classic IGET quality."); pg.wait_for_timeout(150)
        check("边写边看：下面的样子里没有 One（现在没货）", "IGET One" not in pg.inner_text("#cf-prev"))
        pg.fill('#sheet [data-cfd="Bar Pro"]', ""); pg.wait_for_timeout(150)
        check("Bar Pro 的介绍清空：样子里 Bar Pro 标题下面直接是口味", "【Bar Pro】10K | $70\nGrape Ice" in pg.inner_text("#cf-prev"), pg.inner_text("#cf-prev")[:300])
        for _ in range(2): pg.click('#sheet [data-cfr="Storm"] [data-cfup]'); pg.wait_for_timeout(120)
        prev = pg.inner_text("#cf-prev")
        check("↑↑ 挪 Storm 到 Bar Pro 前面：介绍跟着系列一起挪", prev.find("【Storm】20K | $90\nRechargeable") < prev.find("【Bar Pro】") and pg.input_value('#sheet [data-cfr="Storm"] [data-cfd]') == DESC["Storm"], prev[:300])
        for _ in range(2): pg.click('#sheet [data-cfr="Storm"] [data-cfdn]'); pg.wait_for_timeout(100)
        save(pg)
        sv = pg.evaluate("window.__dump('meta').series"); fm = pg.evaluate("window.__dump('meta').copyfmt")
        check("存在系列资料：One 加上、Bar Pro 去掉，其余介绍和口数原样", sv.get("desc", {}).get("One") == "Classic IGET quality." and "Bar Pro" not in sv.get("desc", {}) and sv.get("desc", {}).get("Star") == DESC["Star"] and sv.get("puffs") == SERIES["puffs"], sv)
        check("复制格式：顺序没变，ghead 等别的字段没被冲掉", fm.get("order", [])[:7] == FMT["order"] and fm.get("ghead") == "📖 Product Guide" and fm.get("desc") is True, fm)
        mv(pg, col, "m-in-one", "XF-04", "in", 2)
        t = copy(pg)
        i1, i2, i3 = t.find("【Bar Pro】10K | $70\nGrape Ice"), t.find("【IGET One】12K | $90\nClassic IGET quality.\nGrape Ice"), t.find("【Storm】")
        check("One 到货：在 Bar Pro 和 Storm 之间，标题 IGET One、下面是新写的介绍", 0 < i1 < i2 < i3, t)
        # 选项「系列介绍」关掉 → 不写介绍；关掉「【系列】标题」→ 介绍也不写（介绍跟着标题）
        fmt_form(pg); pg.uncheck("#cf-desc"); save(pg)
        t = copy(pg)
        check("关掉「系列介绍」：只有标题和口味", "Rechargeable" not in t and "A well-known" not in t and "【Ali】9K | $65\nGrape Ice" in t, t[:200])
        fmt_form(pg); pg.check("#cf-desc"); pg.uncheck("#cf-series"); save(pg)
        t = copy(pg)
        check("关掉「【系列】标题」：介绍也不写", "【" not in t and "Rechargeable" not in t, t[:200])
        fmt_form(pg); pg.check("#cf-series"); save(pg)
        go(pg, "settings"); pg.wait_for_timeout(300)
        check("设置那一行写「系列介绍（5 个系列写了）」，没有「复制介绍」那块了", "系列介绍（5 个系列写了）" in pg.inner_text("#cf-sum") and pg.locator("#gd-sum").count() == 0 and pg.locator("#gd-edit").count() == 0, pg.inner_text("#cf-sum"))
        pg.click("#set-promo"); pg.wait_for_timeout(300)
        check("通知（以前叫活动，v63 改名）照旧在设置里打得开", pg.inner_text("#sheet-title") == "通知" and "Storm is new" in pg.inner_text("#sheet-form"))
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
        check("没有报错", not errs, errs)
        pg.close()
        # 再打开、系列资料和格式还在路上（Firebase 慢 4 秒）：点「复制口味」马上就带介绍（这台手机存的）
        pg = newpage(ctx, {"meta/series": 4000, "meta/copyfmt": 4000})
        t = copy(pg)
        check("再打开、系列资料还没从 Firebase 读到：复制口味照样带介绍", t.startswith("📦In Stock:\n\n【Ali】9K | $60\nA well-known classic") and "Rechargeable" in t, t[:80])
        pg.close(); ctx.close()
        # 新手机（这台从没读到过系列资料）：点的那一下先交剪贴板，读到了再填，介绍也在
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = newpage(ctx, {"meta/series": 1500})
        t = copy(pg, 2500)
        check("新手机、系列资料晚 1.5 秒到：复制出来也带口数和介绍", t.startswith("📦In Stock:\n\n【Ali】9K | $60\nA well-known classic"), t[:80])
        pg.close(); ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
