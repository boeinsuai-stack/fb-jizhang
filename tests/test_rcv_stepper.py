"""订货到货 · 分配口味（2026-11-29 Bowen：输入数字太麻烦，边上要加减号；口味按字母顺序排好）
- 只知道系列的那一行：口味按英文字母排（停售的最后），每个口味 − 数字 ＋；指定的口味「这次到货」也有 − / ＋
- 点 ＋ / − 跟打字一样：分配数、合计、变色、筛选、保存都照旧
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_rcv_stepper.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, ser, v, n, c: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": c, "status": "在售"}
IT2 = lambda sku, ser, v, n, st="在售": {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": 34, "status": st}
V1 = {"items": {"A-1": IT2("A-1", "Ali", "Watermelon Ice", "西瓜冰"), "A-2": IT2("A-2", "Ali", "banana buzz", "香蕉"), "A-3": IT2("A-3", "Ali", "Cool Mint", "清凉薄荷"),
                "A-4": IT2("A-4", "Ali", "Apple Ice", "苹果冰", "停售"), "A-5": IT2("A-5", "Ali", "Mango Magic", "芒果"), "B-1": IT2("B-1", "Bar Pro", "Grape Ice", "葡萄冰")},
      "movements": {}, "orders": {}, "expenses": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {},
      "purchases": {"po-1": {"date": TODAY, "at": TODAY + "T01:00:00Z", "supplier": "", "note": "", "paid": False, "total": 1700,
                             "lines": [{"series": "Ali", "sku": None, "name": "Ali（口味到货再分）", "qty": 40, "unit_cost": 34}, {"series": "Bar Pro", "sku": "B-1", "name": "Grape Ice", "qty": 10, "unit_cost": 36}]}}}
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

go = lambda pg, h: (pg.evaluate(f"location.hash = '#{h}'"), pg.wait_for_timeout(300))
S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(450)
def close(pg): pg.click("#sheet-close"); pg.wait_for_timeout(250)
def chips_ok(pg):  # 付款方式是一排小标签、有现金+转账、没有下拉框
    return pg.locator("#sheet #f-paychips input[name=f-payr]").count() == 5 and pg.locator('#sheet #f-paychips input[value="现金+转账"]').count() == 1 and pg.locator("#sheet select#f-pay").count() == 0
def mix(pg, cash, other=None):
    pg.click('#f-paychips label:has(input[value="现金+转账"])'); pg.wait_for_timeout(120)
    pg.fill("#f-paycash", str(cash))
    if other: pg.select_option("#f-payother", other)
    pg.wait_for_timeout(150)

def q(pg, sku): return pg.input_value(f"#f-alq-0-{sku}")
def plus(pg, id_, n=1):
    for _ in range(n): pg.click(f'[data-rstep="1"][data-for="{id_}"]')
def minus(pg, id_, n=1):
    for _ in range(n): pg.click(f'[data-rstep="-1"][data-for="{id_}"]')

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
        pg.goto(URL + "#purchases"); pg.wait_for_timeout(1800)
        pg.evaluate("document.querySelector('[data-rcv=\"po-1\"]').click()"); pg.wait_for_selector("#f-al-0")

        names = pg.evaluate("[...document.querySelectorAll('#f-al-0 .al-name')].map((x) => x.firstChild.textContent)")
        check("口味按英文字母排（不分大小写），停售的排最后", names == ["banana buzz", "Cool Mint", "Mango Magic", "Watermelon Ice", "Apple Ice"], names)
        check("每个口味边上都有 − / ＋", pg.locator("#f-al-0 .rcv-step").count() == 5 and pg.locator('#f-al-0 [data-rstep="1"]').count() == 5)
        check("指定的口味也有 − / ＋，默认填没到的根数", pg.locator('[data-for="f-rq-0"]').count() == 2 and pg.input_value("#f-rq-0") == "10")

        plus(pg, "f-alq-0-A-2", 3); plus(pg, "f-alq-0-A-5", 2); minus(pg, "f-alq-0-A-5")
        check("点 ＋ 三下 = 3，＋ 两下 − 一下 = 1", q(pg, "A-2") == "3" and q(pg, "A-5") == "1", (q(pg, "A-2"), q(pg, "A-5")))
        minus(pg, "f-alq-0-A-3", 2)
        check("没填的点 − 不会变成负数（还是空着 = 0）", q(pg, "A-3") == "", q(pg, "A-3"))
        check("这次分配跟着变：4 根；这次到货合计 14 根（定口味 10 + 4）", pg.inner_text("#f-sa-0") == "4" and pg.inner_text("#f-units") == "14", (pg.inner_text("#f-sa-0"), pg.inner_text("#f-units")))
        check("点过的那行变色", pg.evaluate("document.getElementById('f-alq-0-A-2').closest('.al-row').classList.contains('has')"))
        minus(pg, "f-rq-0", 4)
        check("指定的口味 − 四下：10 → 6，合计 10", pg.input_value("#f-rq-0") == "6" and pg.inner_text("#f-units") == "10")
        pg.fill(".al-filter", "mango"); pg.wait_for_timeout(150)
        vis = pg.evaluate("[...document.querySelectorAll('#f-al-0 .al-row')].filter((r) => !r.hidden).map((r) => r.querySelector('.al-name').firstChild.textContent)")
        check("筛选照旧能用；已经填了数的留着（banana buzz）", vis == ["banana buzz", "Mango Magic"], vis)
        pg.fill(".al-filter", ""); plus(pg, "f-alq-0-A-4", 2)
        check("打字照样能改", (pg.fill("#f-alq-0-A-1", "5") or True) and pg.wait_for_timeout(100) is None and pg.inner_text("#f-sa-0") == "11", pg.inner_text("#f-sa-0"))
        save(pg)
        mv = sorted((m["sku"], m["qty"], m.get("po_line")) for m in S(pg, "moves") if m.get("po_id") == "po-1")
        check("保存：到货流水 banana 3、Watermelon 5、Mango 1、停售的 Apple 2、Grape Ice 6", mv == [("A-1", 5, "series:Ali"), ("A-2", 3, "series:Ali"), ("A-4", 2, "series:Ali"), ("A-5", 1, "series:Ali"), ("B-1", 6, "B-1")], mv)
        check("停售的到货后改回在售", next(i for i in S(pg, "items") if i["sku"] == "A-4")["status"] == "在售")
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
