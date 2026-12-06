"""库存页：下单 / 库存 分开、去掉「常用」、整盒、连点不放大（2026-12-01 Bowen）
- 上面一个开关「下单 / 库存」：默认下单（只有快速下单）；点「库存」→ 能卖多少根、进货、补货、流水，不用往下翻
- 快速下单没有「常用」，直接是系列；记住上次点的系列
- 选了的口味下面 [整盒] … [−]：整盒 = 10 根；已经 10 根以上再点 = 再加一盒
- html touch-action: manipulation（连着点不会双击放大）
- 打开弹出页不自动聚焦（2026-12-01：点「登记到货」一打开就弹数字键盘）
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_inv_mode.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
D = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date() - datetime.timedelta(days=2)).isoformat()
IT = lambda sku, ser, v, p: {"sku": sku, "series": ser, "variant": v, "name": v, "price_aud": p, "cost_aud": 30, "status": "在售"}
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Grape Ice", 70), "XF-02": IT("XF-02", "Bar Pro", "Peach Ice", 70), "XF-03": IT("XF-03", "Ali", "Cool Mint", 60)},
      "movements": {f"in-{k}": {"type": "in", "sku": k, "name": k, "qty": q, "cost": 30 * q, "date": D, "at": D + "T01:00:00Z", "note": "进货"} for k, q in (("XF-01", 25), ("XF-02", 3), ("XF-03", 8))},
      "orders": {}, "expenses": {}, "purchases": {"po-1": {"date": D, "at": D + "T02:00:00Z", "supplier": "合伙人甲", "lines": [{"sku": "XF-01", "name": "Grape Ice", "qty": 10, "unit": 30}], "receipts": [], "note": ""}},
      "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
V1["meta"] = {"backfill": {"done": True}}; V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))
vis = lambda pg, sel: pg.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); return !!e && e.getClientRects().length > 0; }})()")

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth")
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#inventory"); pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(500)
        # 1. 开关
        check("默认「下单」：快速下单看得到，库存一览、进货、流水看不到", vis(pg, "#qo-sec") and not vis(pg, ".stockbox") and not vis(pg, "#inv-in") and not vis(pg, "#inv-log-sec") and pg.get_attribute('#inv-seg [data-im="order"]', "aria-pressed") == "true")
        pg.click('#inv-seg [data-im="stock"]'); pg.wait_for_timeout(200)
        top = pg.evaluate("document.querySelector('.stockbox').getBoundingClientRect().top")
        check("点「库存」：能卖多少根就在上面（不用往下翻）、进货在、快速下单不在", vis(pg, ".stockbox") and top < 500 and vis(pg, "#inv-in") and not vis(pg, "#qo-sec"), top)
        pg.reload(); pg.wait_for_selector("#qo-tiles .tile", state="attached", timeout=15000); pg.wait_for_timeout(400)
        check("这次打开里切过就记住（刷新还是库存）", vis(pg, ".stockbox") and not vis(pg, "#qo-sec"))
        pg.click('#inv-seg [data-im="order"]'); pg.wait_for_timeout(200)
        # 2. 没有「常用」
        tabs = pg.evaluate("[...document.querySelectorAll('#qo-tabs [data-qt]')].map((b) => b.textContent)")
        check("快速下单只有系列，没有「常用」", tabs == ["Bar Pro", "Ali"], tabs)
        check("默认第一个系列（Bar Pro），只列 Bar Pro", pg.get_attribute('#qo-tabs [data-qt="Bar Pro"]', "aria-pressed") == "true" and pg.locator("#qo-tiles [data-add]").count() == 2, pg.locator("#qo-tiles [data-add]").count())
        pg.click('#qo-tabs [data-qt="Ali"]'); pg.wait_for_timeout(200); pg.reload(); pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(400)
        check("记住上次点的系列（Ali）", pg.get_attribute('#qo-tabs [data-qt="Ali"]', "aria-pressed") == "true" and pg.locator('#qo-tiles [data-add="XF-03"]').count() == 1)
        pg.click('#qo-tabs [data-qt="Bar Pro"]'); pg.wait_for_timeout(200)
        # 2b. 系列标签按复制口味的顺序（2026-12-06 Bowen）：设置里把 Ali 排在前面 → 快速下单的标签跟着变；没排进去的系列跟在后面
        qt = lambda: pg.evaluate("[...document.querySelectorAll('#qo-tabs [data-qt]')].map((b) => b.textContent)")
        pg.evaluate("window.__remoteWrite('meta', 'copyfmt', { order: ['Ali'], at: '2026-12-06T00:00:00Z' })"); pg.wait_for_timeout(500)
        check("复制口味的格式里 Ali 排第一：快速下单标签变成 Ali、Bar Pro（没排的 Bar Pro 跟在后面）", qt() == ["Ali", "Bar Pro"], qt())
        check("换了顺序，选着的系列不变（还是 Bar Pro）", pg.get_attribute('#qo-tabs [data-qt="Bar Pro"]', "aria-pressed") == "true")
        pg.evaluate("window.__remoteWrite('meta', 'copyfmt', { order: ['Bar Pro', 'Ali'], at: '2026-12-06T00:01:00Z' })"); pg.wait_for_timeout(500)
        check("再改回 Bar Pro、Ali：标签跟着变", qt() == ["Bar Pro", "Ali"], qt())
        # 3. 整盒
        pg.click('#qo-tiles [data-add="XF-01"]'); pg.wait_for_timeout(150)
        check("选了一根：下面出来「整盒」和「−」", vis(pg, '#qo-tiles [data-box="XF-01"]') and vis(pg, '#qo-tiles [data-sub="XF-01"]') and pg.inner_text('#qo-tiles [data-box="XF-01"]') == "整盒")
        pg.click('#qo-tiles [data-box="XF-01"]'); pg.wait_for_timeout(150)
        check("点「整盒」→ 10 根", "已选 10 根" in pg.inner_text("#cb-text") and pg.inner_text('#qo-tiles [data-box="XF-01"]') == "+1盒", pg.inner_text("#cb-text"))
        pg.click('#qo-tiles [data-box="XF-01"]'); pg.wait_for_timeout(150)
        check("再点「+1盒」→ 20 根", "已选 20 根" in pg.inner_text("#cb-text"), pg.inner_text("#cb-text"))
        pg.click('#qo-tiles [data-sub="XF-01"]'); pg.wait_for_timeout(150)
        check("「−」照旧减一根 → 19", "已选 19 根" in pg.inner_text("#cb-text"), pg.inner_text("#cb-text"))
        lay = pg.evaluate("""(() => { const t = document.querySelector('#qo-tiles [data-add="XF-01"]').closest('.tile'), m = t.querySelector('.t-meta').getBoundingClientRect(), b = t.querySelector('.t-box').getBoundingClientRect(), s = t.querySelector('.t-minus').getBoundingClientRect();
          return [m.bottom <= b.top, b.right < s.left, Math.round(s.height)]; })()""")
        check("整盒、− 在口味下面一排，不挡「剩几根」；− 还是 32px", lay == [True, True, 32], lay)
        pg.click("#cb-clear") if vis(pg, "#cb-clear") else None
        # 4. 不放大
        check("连着点不会双击放大（touch-action: manipulation）", pg.evaluate("getComputedStyle(document.documentElement).touchAction") == "manipulation")
        # 5. 弹出页不自动聚焦
        pg.click('#inv-seg [data-im="stock"]'); pg.wait_for_timeout(200)
        for sel, name in (("#inv-in", "进货"), ("#inv-serprice", "系列价格"), ("#inv-xfer", "合伙人往来")):
            pg.click(sel); pg.wait_for_selector("#sheet:not([hidden])", timeout=4000); pg.wait_for_timeout(250)
            a = pg.evaluate("(() => { const a = document.activeElement; return a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) ? a.tagName + '#' + a.id : ''; })()")
            check("打开「" + name + "」：没有自动聚焦到输入框（不弹键盘）", a == "", a)
            pg.click("#sheet-close"); pg.wait_for_timeout(250)
        pg.goto(URL + "#purchases"); pg.wait_for_timeout(1200)
        pg.evaluate("document.querySelector('[data-rcv]').click()"); pg.wait_for_selector("#sheet:not([hidden])", timeout=4000); pg.wait_for_timeout(250)
        a = pg.evaluate("(() => { const a = document.activeElement; return a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) ? a.tagName + '#' + a.id : ''; })()")
        check("打开「登记到货」：没有自动聚焦（以前一打开就弹数字键盘）", a == "", a)
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        check("没有报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
