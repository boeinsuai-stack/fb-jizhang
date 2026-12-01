"""预定页「谁记的」小圆点（2026-12-01 Bowen：要分得清哪单是我记的、哪单是老婆记的，小小的、不刺眼；02:48「X记的」太长、位置不好看 → 改成金额左边的小圆；12:16 小圆里只写「老」不好 → 写整个名字「老婆」）
- 只标不是自己记的 / 别人改过的；自己记的没有（自己记的占绝大多数）；圆里是那个人名字的第一个字，实心 = 她记的，虚线 = 她改过
- 名字用 meta/people 里的显示名；财务页每单原来的「X记的 · Y改过」不变
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_by_tag.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, pathlib, threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
ME, WIFE = "u-test", "u-wife"   # mockfb 登录的人是 u-test
IT = lambda sku, v: {"sku": sku, "series": "Bar Pro", "variant": v, "name": v, "price_aud": 70, "cost_aud": 30, "status": "在售"}
def resv(oid, cust, by, ed=None):
    o = {"status": "reserved", "date": TODAY, "at": TODAY + "T02:00:00Z", "customer": cust, "lines": [{"sku": "XF-01", "name": "Grape Ice", "qty": 1, "unit_price": 70}],
         "delivery_fee": 0, "note": "", "payment": "", "created_by": by}
    if ed: o["by"] = ed
    return o
V1 = {"items": {"XF-01": IT("XF-01", "Grape Ice")},
      "movements": {"in-1": {"type": "in", "sku": "XF-01", "name": "Grape Ice", "qty": 20, "date": TODAY, "at": TODAY + "T00:30:00Z", "note": "进货", "cost": 600}},
      "orders": {"o-me": resv("o-me", "Amy", ME, ME), "o-wife": resv("o-wife", "Bea", WIFE, WIFE), "o-mix": resv("o-mix", "Cal", WIFE, ME), "o-ed": resv("o-ed", "Dan", ME, WIFE),
                 "o-old": resv("o-old", "Eve", None)},
      "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
del V1["orders"]["o-old"]["created_by"]
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
PEOPLE = {"people": {ME: "Bowen", WIFE: "老婆"}}
V1["meta"] = dict(PEOPLE, backfill={"done": True}); V2["meta"] = dict(PEOPLE, schema={"version": 2}, backfill={"done": True})
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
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
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#reserve"); pg.wait_for_timeout(2200)
        tag = lambda cust: pg.evaluate(f"""(() => {{ const r = [...document.querySelectorAll('#resv details.rv')].find((d) => d.querySelector('.rv-who b').textContent === {json.dumps(cust)});
            if (!r) return null; const t = r.querySelector('.l-amt .by-dot'); return t ? t.textContent + '|' + t.getAttribute('aria-label') + (t.classList.contains('ed') ? '|虚线' : '') : ''; }})()""")
        check("5 单预定都在", pg.locator("#resv details.rv").count() == 5, pg.locator("#resv details.rv").count())
        check("自己记的：没有标签", tag("Amy") == "", tag("Amy"))
        check("老婆记的：金额左边实心小标签「老婆」", tag("Bea") == "老婆|老婆记的", tag("Bea"))
        check("老婆记的、我改过：还是实心「老婆」", tag("Cal") == "老婆|老婆记的", tag("Cal"))
        check("我记的、老婆改过：虚线框「老婆」", tag("Dan") == "老婆|老婆改过|虚线", tag("Dan"))
        check("很早的记录（没有记谁）：没有标签", tag("Eve") == "", tag("Eve"))
        st = pg.evaluate("(() => { const t = document.querySelector('#resv .by-dot'), r = t.getBoundingClientRect(), a = t.closest('.l-amt').getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), r.right <= a.right, getComputedStyle(t).fontSize]; })()")
        check("小标签高 18、不超过 4.5 个字宽、在金额那一格里、字小", st[1] == 18 and st[0] <= 60 and st[2] and float(st[3][:-2]) <= 11, st)
        check("名字那一行没有多出来的标签", pg.locator("#resv .rv-who .by-dot, #resv .rv-who .tag-by").count() == 0)
        if os.environ.get("SHOT"): pg.screenshot(path=os.environ["SHOT"] + "-" + ("v1" if mode == "旧结构" else "v2") + ".png")
        check("没有报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
