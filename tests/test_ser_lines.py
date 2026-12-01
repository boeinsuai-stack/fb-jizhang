"""合伙人往来按系列分开写（2026-12-02 Bowen：往来记录里一笔的口味连成一串「Bar Pro A ×6、Bar Pro B ×9、…」看不清）
- 往来记录每一笔：先一行系列 + 这个系列一共几根，下面每个口味单独一行（口味名不再带系列前缀），根数靠右对齐、占满整行
- 一笔里有两个系列：两组，按系列顺序；换货：「我给」「他给」各一组
- 对账单「明细 · 按日期」同样按系列分组（同一种写法）
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_ser_lines.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
D = lambda n: (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=n)).isoformat()
IT = lambda sku, ser, v, n: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": 33, "status": "在售"}
nmz = {"XF-01": "草莓西瓜冰", "XF-02": "草莓猕猴桃冰", "XF-03": "桃子冰", "XF-04": "芒果"}
IN = lambda k, q: {"type": "in", "sku": k, "name": nmz[k], "qty": q, "date": D(20), "at": D(20) + "T01:00:00Z", "note": "进货", "cost": q * 30}
OUT = lambda t, k, q, n: {"type": "adjust", "sku": k, "name": nmz[k], "qty": -q, "date": D(n), "at": D(n) + "T02:00:00Z", "transfer_id": t, "note": "合伙人往来：给 合伙人甲"}
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Strawberry Watermelon Ice", "草莓西瓜冰"), "XF-02": IT("XF-02", "Bar Pro", "Strawberry Kiwi Ice", "草莓猕猴桃冰"),
                "XF-03": IT("XF-03", "Bar Pro", "Peach Ice", "桃子冰"), "XF-04": IT("XF-04", "Ali", "Mango Magic", "芒果")},
      "movements": {"in-01": IN("XF-01", 20), "in-02": IN("XF-02", 20), "in-03": IN("XF-03", 20), "in-04": IN("XF-04", 20),
                    "t1-out-XF-01": OUT("t1", "XF-01", 6, 1), "t1-out-XF-02": OUT("t1", "XF-02", 9, 1), "t1-out-XF-04": OUT("t1", "XF-04", 2, 1),
                    "t2-out-XF-03": OUT("t2", "XF-03", 1, 0)},
      "transfers": {"t1": {"date": D(1), "at": D(1) + "T02:00:00Z", "partner": "合伙人甲", "out": [{"sku": "XF-01", "name": nmz["XF-01"], "qty": 6, "unit": 33}, {"sku": "XF-02", "name": nmz["XF-02"], "qty": 9, "unit": 33}, {"sku": "XF-04", "name": nmz["XF-04"], "qty": 2, "unit": 33}], "in": []},
                    "t2": {"date": D(0), "at": D(0) + "T02:00:00Z", "partner": "合伙人甲", "out": [{"sku": "XF-03", "name": nmz["XF-03"], "qty": 1, "unit": 33}], "in": []}},
      "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
results = []
def check(name, ok, extra=""):
    results.append(bool(ok)); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))

# 往来记录里每一笔的结构：[(系列, 根数, [(口味, 根数)…])…]
ROWS_JS = """[...document.querySelectorAll('#ptx-log .lrow')].filter(r => r.querySelector('.lg-in')).map(r => {
  const out = []; for (const li of r.querySelectorAll('.lg-in > li')) {
    if (li.classList.contains('lg-sg')) out.push([li.children[0].textContent, li.children[1].textContent, []]);
    else if (out.length) out[out.length - 1][2].push([li.children[0].textContent, li.children[1].textContent]); }
  return { amt: r.querySelector('.l-amt').textContent, groups: out, wide: getComputedStyle(r.querySelector('.lg-wide')).gridColumnStart, text: r.querySelector('.lg-wide').textContent }; })"""

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        print("== " + mode)
        pg.goto(URL + "#partner"); pg.wait_for_function("document.querySelectorAll('#ptx-log .lrow').length >= 2", timeout=15000); pg.wait_for_timeout(300)
        rows = pg.evaluate(ROWS_JS)
        big = next((r for r in rows if r["amt"] == "$561"), None)
        check("一笔两个系列：先 Bar Pro 一组、再 Ali 一组，每组写一共几根", big and [(g[0], g[1]) for g in big["groups"]] == [("Bar Pro", "15 根"), ("Ali", "2 根")], big and big["groups"])
        check("每个口味单独一行、不再带系列前缀、根数单独一栏", big and big["groups"][0][2] == [["Strawberry Watermelon Ice", "×6"], ["Strawberry Kiwi Ice", "×9"]] and big["groups"][1][2] == [["Mango Magic", "×2"]], big and big["groups"])
        check("不再是一串用「、」连起来的", big and "、" not in big["text"], big and big["text"])
        one = next((r for r in rows if r["amt"] == "$33"), None)
        check("只有一个口味的一笔：照样写系列 + 1 根 + 口味一行", one and one["groups"] == [["Bar Pro", "1 根", [["Peach Ice", "×1"]]]], one)
        check("口味清单占满整行（金额那一栏不再把它挤窄）", big and big["wide"] == "1", big and big["wide"])
        # 对账单
        pg.click("[data-lg-open]"); pg.wait_for_selector("#sheet:not([hidden])", timeout=3000); pg.wait_for_timeout(200)
        st = pg.evaluate("""(() => { const sec = [...document.querySelectorAll('#sheet .lg-sec')].find(s => s.textContent.includes('拿走的货')); if (!sec) return null;
          return [...sec.querySelectorAll('li')].map(li => li.classList.contains('lg-d') ? 'D' : li.classList.contains('lg-sg') ? 'G:' + li.textContent : 'L:' + li.textContent); })()""")
        check("对账单明细：日期下面按系列分组，口味一行一个", st and "G:Bar Pro15 根" in st and "L:Strawberry Kiwi Ice×9" in st and "G:Ali2 根" in st and not any(x.startswith("L:Bar Pro") for x in st), st)
        check("页面没有报错", not errs, errs[:2])
        ctx.close()
    br.close()
print(f"{sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
