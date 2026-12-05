"""复制口味的系列标题：【系列】口数 | $价钱，按 Bowen 定的顺序（2026-12-05）
Bowen 发来的标准答案：
  【Ali】9K | $60 / 【Ali Plus】12K | $70 / 【Bar Pro】10K | $70 / 【IGET One】12K | $90 / 【Storm】20K | $90 / 【Star】85K | $110
- 几 K（口数）是系列的特征：存系列资料 meta/series {puffs}，在库存页「系列价格」改；价钱不写死，照口味的售价现算
- 顺序、叫法存复制格式 meta/copyfmt（order、alias）；设置「复制口味的格式」每个系列一行 ↑↓ / 叫法 / 口数，上面「粘贴标题」一次设好
旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_series_puffs.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
SER = [("Ali", 60), ("Ali Plus", 70), ("Bar Pro", 70), ("One", 90), ("Storm", 90), ("Star", 110), ("Cig", 180)]
items, moves = {}, {}
for k, (sr, pr) in enumerate(SER):
    for j, v in enumerate(("Grape Ice", "Mango Ice")):
        sku = "XF-%02d" % (k * 2 + j + 1)
        items[sku] = {"sku": sku, "series": sr, "variant": v, "name": v, "price_aud": pr, "cost_aud": 30, "status": "在售"}
        moves["m-" + sku] = {"type": "in", "sku": sku, "name": v, "qty": 5, "date": TODAY, "at": TODAY + "T01:00:00Z", "cost": 150, "note": "进货"}
V1 = {"items": items, "movements": moves, "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
FMT = {"head": "📦In Stock:", "foot": "", "alias": {"One": "IGET ONE"}, "cn": False, "series": True, "price": True, "fruits": True}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}, "copyfmt": FMT}
WANT = ["【Ali】9K | $60", "【Ali Plus】12K | $70", "【Bar Pro】10K | $70", "【IGET One】12K | $90", "【Storm】20K | $90", "【Star】85K | $110"]
PASTE = "\n\n".join(WANT)  # Bowen 发来时中间隔着空行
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
def copy(pg):
    go(pg, "inventory"); pg.evaluate("navigator.clipboard.writeText('(空)')"); pg.click("#inv-copy"); pg.wait_for_timeout(400); return pg.evaluate("navigator.clipboard.readText()")
heads = lambda t: [l for l in t.split("\n") if l.startswith("【")]
def save(pg):
    pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=4000)
    except Exception: pass
    pg.wait_for_timeout(400)
def fmt_form(pg):
    go(pg, "settings"); pg.evaluate("document.getElementById('cf-edit').click()"); pg.wait_for_selector("#cf-hp")
def ser_form(pg):
    go(pg, "inventory"); pg.evaluate("sessionStorage.setItem('fb-inv-mode','stock')"); pg.evaluate("document.getElementById('inv-serprice').click()"); pg.wait_for_selector("#f-spk-0")
def spk(pg, sr): return pg.evaluate("(sr) => { const r = [...document.querySelectorAll('.sprow:not(.head)')].find(x => x.querySelector('b').firstChild.textContent === sr); return r ? r.querySelector('.sp-puffs').id : null; }", sr)
def ser_price_id(pg, sr): return pg.evaluate("(sr) => { const r = [...document.querySelectorAll('.sprow:not(.head)')].find(x => x.querySelector('b').firstChild.textContent === sr); return r ? r.querySelector('input[type=number]').id : null; }", sr)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}, "copyfmt": FMT})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); pg.set_default_timeout(8000); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        print("== " + mode)
        pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15 && window.__GM.S.copyfmt", timeout=15000); pg.wait_for_timeout(300)
        h0 = heads(copy(pg))
        check("没设口数：标题跟以前一样「【Ali】$60」", "【Ali】$60" in h0 and "【IGET ONE】$90" in h0, h0)
        # 设置 → 复制口味的格式 → 粘贴 Bowen 那 6 行
        fmt_form(pg)
        pg.fill("#cf-hp", PASTE); pg.click("#cf-hpgo"); pg.wait_for_timeout(250)
        rows = pg.evaluate("[...document.querySelectorAll('#cf-rows [data-cfr]')].map(r => [r.dataset.cfr, r.querySelector('[data-cfa]').value, r.querySelector('[data-cfs]').value])")
        check("粘贴标题：认出 6 个系列，排成粘贴的顺序，Cig 在最后", [r[0] for r in rows] == ["Ali", "Ali Plus", "Bar Pro", "One", "Storm", "Star", "Cig"], rows)
        check("粘贴标题：One 叫「IGET One」、口数 12K；Ali 叫法空着（就叫 Ali）、口数 9K", rows[3][1:] == ["IGET One", "12K"] and rows[0][1:] == ["", "9K"] and rows[5][2] == "85K", rows)
        msg = pg.inner_text("#cf-hpmsg")
        check("提示「设好了 6 个系列」，价钱都跟账上一样不提", "设好了 6 个系列" in msg and "账上是" not in msg, msg)
        prev = pg.inner_text("#cf-prev")
        check("下面的样子马上照新的", heads(prev)[:6] == WANT, heads(prev))
        save(pg)
        h1 = heads(copy(pg))
        check("复制口味：6 个系列标题跟 Bowen 发来的一字不差、顺序一样", h1[:6] == WANT, h1)
        check("没在清单里的 Cig 排在最后，没口数就照旧「【Cig】$180」", h1[6:] == ["【Cig】$180"], h1[6:])
        sv = pg.evaluate("window.__GM.S.series"); cf = pg.evaluate("window.__GM.S.copyfmt")
        check("口数存在系列资料 meta/series（不在复制格式里）", (sv or {}).get("puffs") == {"Ali": "9K", "Ali Plus": "12K", "Bar Pro": "10K", "One": "12K", "Storm": "20K", "Star": "85K"} and "spec" not in (cf or {}) and "puffs" not in (cf or {}), [sv, cf])
        check("顺序、叫法存在复制格式（order、alias）", (cf or {}).get("order", [])[:6] == ["Ali", "Ali Plus", "Bar Pro", "One", "Storm", "Star"] and cf["alias"].get("One") == "IGET One", cf)
        # 系列价格：有口数一栏、带出 9K；改 Ali 售价 → 复制跟着变（价钱不写死）
        ser_form(pg)
        check("库存页「系列价格」多一栏口数，带出 9K", pg.input_value("#" + spk(pg, "Ali")) == "9K" and "口数" in pg.inner_text(".sprow.head"))
        pg.fill("#" + ser_price_id(pg, "Ali"), "65"); pg.fill("#" + spk(pg, "Star"), ""); save(pg)
        h2 = heads(copy(pg))
        check("系列价格里把 Ali 改成 $65：复制出来「【Ali】9K | $65」（价钱照系统的）", h2[0] == "【Ali】9K | $65", h2[:1])
        check("系列价格里清掉 Star 的口数：「【Star】$110」", "【Star】$110" in h2 and (pg.evaluate("window.__GM.S.series.puffs") or {}).get("Star") is None, h2)
        # 再粘贴一次（Ali 写的还是 $60）：提示账上是 $65，复制按账上的
        fmt_form(pg); pg.fill("#cf-hp", "【Ali】9K | $60\n【乱写的】1K\nhello"); pg.click("#cf-hpgo"); pg.wait_for_timeout(200)
        msg = pg.inner_text("#cf-hpmsg")
        check("粘贴里写的价钱跟账上不一样：写明账上是 $65、复制按账上的", "Ali 账上是 $65" in msg and "你写的 $60" in msg, msg)
        check("认不出的行列出来，不乱设", "认不出" in msg and "乱写的" in msg and "hello" in msg, msg)
        # ↑↓：Storm 挪到 One 上面
        pg.evaluate("(() => { const r = document.querySelector('#cf-rows [data-cfr=\"Storm\"]'); r.querySelector('[data-cfup]').click(); })()"); pg.wait_for_timeout(150)
        save(pg)
        h3 = heads(copy(pg))
        check("↑ 把 Storm 挪到 One 上面：复制顺序跟着变", h3.index("【Storm】20K | $90") < h3.index("【IGET One】12K | $90"), h3)
        # 一个系列里价钱不一样：标题只写口数，价钱写在每行后面
        pg.evaluate("() => window.__remoteWrite('items', 'XF-05', Object.assign({}, window.__GM.S.items.find(i => i.sku === 'XF-05'), { price_aud: 75 }))"); pg.wait_for_timeout(600)
        t4 = copy(pg)
        check("同系列价钱不一样：「【Bar Pro】10K」，价钱写在每个口味后面", "【Bar Pro】10K" in heads(t4) and "Grape Ice $75" in t4, heads(t4))
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
