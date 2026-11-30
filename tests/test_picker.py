"""日期 / 时间框只在手指直接点到它时才弹（2026-11-30 Bowen：有的地方一点进去就自己弹出选时间，还填上一个时间，只能再擦掉）
- iPhone 上日期/时间框一聚焦就弹滚轮、空的时间框自动填上现在几点。点「约好了」不再自动跳到「几点见」；
  键盘「下一项」/代码 focus/点到旁边的文字标签 聚焦到日期时间框 → 放掉，空框保持空；直接点框、点「选日期」「改」照旧能选
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_picker.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, ser, v, n, c: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": c, "status": "在售"}
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Banana Buzz", "香蕉", 30)},
      "movements": {"in-1": {"type": "in", "sku": "XF-01", "name": "香蕉", "qty": 40, "date": TODAY, "at": TODAY + "T00:30:00Z", "note": "进货", "cost": 1000}},
      "orders": {}, "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
V1["meta"] = {"backfill": {"done": True}}
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))
act = lambda pg: pg.evaluate("(document.activeElement || {}).id || ''")
val = lambda pg, i: pg.evaluate(f"document.getElementById('{i}').value")
def close(pg): pg.evaluate("document.getElementById('sheet-close').click()"); pg.wait_for_timeout(250)
HOOK = "window.__PK = []; HTMLInputElement.prototype.showPicker = function () { window.__PK.push(this.id); };"

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth")
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";" + HOOK)
        ctx.add_init_script("try { sessionStorage.setItem('fb-inv-mode', 'stock'); } catch (e) {}")  # 2026-12-01：库存页分成下单 / 库存，这里测的是库存那边
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#inventory"); pg.wait_for_timeout(1800)

        # 1. 记一笔预定：交货那块
        pg.evaluate("document.getElementById('cb-resv').click()"); pg.wait_for_selector("#sheet #f-mmode"); pg.wait_for_timeout(300)
        check("打开预定：没有聚焦到任何日期/时间框", pg.evaluate("!/^(date|time)$/.test((document.activeElement || {}).type || '')"), act(pg))
        pg.click("#f-cust"); pg.keyboard.type("Amy")
        pg.evaluate("document.getElementById('f-cfrom').focus()"); pg.wait_for_timeout(100)  # = 键盘上点「下一项」跳进去
        check("写完名字往下跳进「从几点」→ 放掉，不弹", act(pg) != "f-cfrom" and val(pg, "f-cfrom") == "", (act(pg), val(pg, "f-cfrom")))
        pg.click('#f-mmode [data-mm="set"]'); pg.wait_for_timeout(150)
        check("点「约好了」：出来「几点见」，但不自动弹时间", pg.is_visible("#f-mtime") and act(pg) != "f-mtime" and val(pg, "f-mtime") == "", act(pg))
        pg.click("#f-mtime"); pg.wait_for_timeout(100)
        check("自己点「几点见」的框 → 能选", act(pg) == "f-mtime", act(pg))
        pg.fill("#f-mtime", "18:30")
        check("选的时间留着", val(pg, "f-mtime") == "18:30", val(pg, "f-mtime"))
        pg.click('#f-mdays [data-md="pick"]'); pg.wait_for_timeout(150)
        check("点「选日期」→ 照旧弹日历", "f-mdate" in pg.evaluate("window.__PK") and pg.is_visible("#f-mdate"), pg.evaluate("window.__PK"))
        close(pg)

        # 2. 进货：点「进货日期」那几个字（标签）不弹日历；直接点框能选
        pg.click("#inv-in"); pg.wait_for_selector("#sheet #f-date", state="attached"); pg.wait_for_timeout(300)
        pg.click('#sheet label[for="f-date"]'); pg.wait_for_timeout(100)
        check("进货：点「进货日期」文字 → 不弹日历", act(pg) != "f-date" and val(pg, "f-date") == TODAY, act(pg))
        pg.click("#f-date"); pg.wait_for_timeout(100)
        check("进货：直接点日期框 → 能选", act(pg) == "f-date", act(pg))
        close(pg)

        # 3. 订货单：「改」订货日期 → 弹（明说要改）
        pg.goto(URL + "#purchases"); pg.wait_for_timeout(1200)
        pg.click("#po-new"); pg.wait_for_selector("#sheet #f-date-edit"); pg.wait_for_timeout(300)
        check("订货：打开时不弹日期", act(pg) != "f-date", act(pg))
        pg.click("#f-date-edit"); pg.wait_for_timeout(150)
        check("订货：点「改」→ 日期框出来并且能选", act(pg) == "f-date" and pg.is_visible("#f-date"), act(pg))
        close(pg)
        check("没有报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
