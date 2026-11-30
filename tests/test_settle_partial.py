"""跟合伙人结账：这次只结一部分（2026-12-01 Bowen：结账时钱可能给少了，还剩一部分没结，要能记这次结了多少）
- 「实际付款」跟应结的不一样时，问剩下的「下次再结」还是「不要了，算两清」（必须选一个）
- 下次再结 → 结账单记 left；对账单 / 合伙人余额 / 复制给合伙人的文字多一行「上次结账还差」；下次结账自动勾上，结了记 carry_in
- 撤销：后面那次已经带上了这次的还差 → 要先撤销后面那次
- 以前的结账单（实际金额不一样 = 抹零）不受影响
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_settle_partial.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
D = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date() - datetime.timedelta(days=3)).isoformat()
W, W2 = "合伙人甲", "合伙人乙"
mv = lambda **k: dict({"date": D, "at": D + "T01:00:00Z"}, **k)
V1 = {
    "items": {s: {"sku": s, "series": "Bar Pro", "variant": v, "name": v, "price_aud": 70, "cost_aud": 30, "status": "在售"} for s, v in (("XF-01", "Banana Buzz"), ("XF-03", "Cool Mint"))},
    "movements": {"in-1": mv(type="in", sku="XF-01", name="Banana Buzz", qty=10, cost=300, note="进货"),
                  "t-b-in-XF-03": mv(type="in", sku="XF-03", name="Cool Mint", qty=2, cost=100, transfer_id="t-b", note="合伙人往来：" + W + " 给的"),
                  "t-y-in-XF-03": mv(type="in", sku="XF-03", name="Cool Mint", qty=1, cost=40, transfer_id="t-y", note="合伙人往来：" + W2 + " 给的")},
    # 甲给了我 2 根 Cool Mint 每根 50 → 我欠甲 100；乙以前结过一次 $364 给了 $360（抹零，没有 left）
    "transfers": {"t-b": {"date": D, "at": D + "T03:00:00Z", "partner": W, "out": [], "in": [{"sku": "XF-03", "name": "Cool Mint", "qty": 2, "unit": 50}], "note": ""},
                  "t-y": {"date": D, "at": D + "T02:00:00Z", "partner": W2, "out": [], "in": [{"sku": "XF-03", "name": "Cool Mint", "qty": 1, "unit": 40}], "note": "", "partner_settlement_id": "s-old"}},
    "settlements": {"s-old": {"date": D, "at": D + "T04:00:00Z", "order_ids": [], "transfer_ids": ["t-y"], "qty": {}, "amount": 364, "paid": 360, "partner": W2, "note": ""}},
    "orders": {}, "expenses": {}, "purchases": {}, "customers": {}, "followups": {},
}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
V1["meta"] = {"backfill": {"done": True}}; V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, ledgerNet, carryOf, statementText, partnerItems, openXfers, openPOs };\n})();"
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
    for mode, seed in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED=" + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.goto(URL + "#partner"); pg.wait_for_function("window.__GM && window.__GM.S.transfers.length === 2", timeout=15000); pg.wait_for_timeout(700)
        net = lambda w=W: pg.evaluate(f"window.__GM.ledgerNet('{w}')")
        settles = lambda: sorted(pg.evaluate("window.__GM.S.settles"), key=lambda s: s.get("at", ""))
        def open_settle(w=W):
            pg.evaluate(f"""document.querySelector('[data-lg-open="{w}"]').click()"""); pg.wait_for_selector("#sheet .lg-sum", timeout=4000); pg.wait_for_timeout(200)
            pg.click("#sheet-save"); pg.wait_for_selector("#sheet #f-paid", timeout=4000); pg.wait_for_timeout(300)
        def save():
            pg.click("#sheet-save"); pg.wait_for_timeout(700)
        check("开始：欠甲 100；乙以前抹零那次不算还差", net() == 100 and net(W2) == 0 and pg.evaluate(f"window.__GM.carryOf('{W2}')") == 0, (net(), net(W2)))

        # 1. 这次只给 70
        open_settle()
        check("结账单上没有「上次还差」（还没有）", pg.locator("#sheet [id^=f-c-]").count() == 0)
        pg.click("#f-paid"); pg.fill("#f-paid", "70"); pg.wait_for_timeout(200)
        check("填 70：出来「少给了 $30」 下次再结 / 不要了", pg.is_visible("#f-leftw") and pg.inner_text("#f-left-l") == "少给了 $30" and pg.inner_text("#f-left-k") == "下次再结", pg.inner_text("#f-left-l"))
        if os.environ.get("SHOT"): pg.evaluate("document.getElementById('f-leftw').scrollIntoView({ block: 'center' })"); pg.screenshot(path=os.environ["SHOT"] + "-" + ("v1" if mode == "旧结构" else "v2") + ".png")
        save()
        check("没选就保存：不让存，提示要选", pg.is_visible("#sheet") and "下次再结" in pg.inner_text("#sheet") and len(settles()) == 1, pg.inner_text("#sheet .err") if pg.locator("#sheet .err").count() else "")
        pg.click('#f-leftw label:has(input[value="keep"])'); save()
        ss = settles(); s1 = ss[-1]
        check("记下来：应结 100、付了 70、还差 30", len(ss) == 2 and s1["amount"] == 100 and s1["paid"] == 70 and s1.get("left") == 30 and s1.get("partner") == W, s1)
        check("这笔往来算结过了", pg.evaluate("window.__GM.S.transfers.find((t) => t.id === 't-b').partner_settlement_id") == s1["id"])
        check("余额：还欠甲 30", net() == 30, net())
        pg.evaluate(f"""document.querySelector('[data-lg-open="{W}"]').click()"""); pg.wait_for_selector("#sheet .lg-sum", timeout=4000); pg.wait_for_timeout(200)
        lg = pg.inner_text("#sheet")
        check("对账单：你欠 合伙人甲 $30，多一行「上次结账还差」", "你欠 合伙人甲 $30" in lg and "上次结账还差" in lg, lg[:300])
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        st = pg.evaluate(f"window.__GM.statementText(window.__GM.partnerItems('{W}'), 'x', null, window.__GM.openXfers('{W}'), window.__GM.openPOs('{W}'), [], '{W}')")
        check("复制给合伙人的文字：我欠你 $30（上次结账还差）、两边一抵我给你 $30", "我欠你 $30（上次结账还差）" in st and "我给你 $30" in st, st)
        pg.evaluate("location.hash = '#finance'"); pg.wait_for_timeout(300); pg.evaluate("location.hash = '#partner'"); pg.wait_for_timeout(400)
        check("结账记录里写「还欠 合伙人甲 $30，下次结」", "还欠 合伙人甲 $30，下次结" in pg.inner_text("#pt-settles"), pg.inner_text("#pt-settles")[:200])

        # 2. 下次把剩下的 30 给了
        open_settle()
        check("下次结账：自动勾上「你还欠 合伙人甲 $30」，合计给 30", pg.is_checked("#f-c-0") and "你还欠 合伙人甲 $30" in pg.inner_text("#sheet") and "= 你给 合伙人甲 $30" in pg.inner_text("#f-net"), pg.inner_text("#f-net"))
        save()
        s2 = settles()[-1]
        check("记下来：应结 30、带上了上次的 30、没有新的还差", s2["amount"] == 30 and s2.get("carry_in") == {W: 30} and not s2.get("left") and s2["id"] != s1["id"], s2)
        check("两清", net() == 0 and pg.evaluate(f"window.__GM.carryOf('{W}')") == 0, net())

        # 3. 撤销顺序
        pg.evaluate(f"""(() => {{ const b = document.querySelector('[data-unsettle="{s1["id"]}"]'); b.click(); b.click(); }})()"""); pg.wait_for_timeout(600)
        check("先撤销前面那次：不让（后面那次已经带上了）", any(s["id"] == s1["id"] for s in settles()) and "先撤销那一次" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        pg.evaluate(f"""(() => {{ const b = document.querySelector('[data-unsettle="{s2["id"]}"]'); b.click(); b.click(); }})()"""); pg.wait_for_timeout(600)
        check("撤销后面那次 → 又还欠 30", net() == 30, net())
        pg.evaluate(f"""(() => {{ const b = document.querySelector('[data-unsettle="{s1["id"]}"]'); b.click(); b.click(); }})()"""); pg.wait_for_timeout(600)
        check("再撤销前面那次 → 回到欠 100、往来没结", net() == 100 and not pg.evaluate("window.__GM.S.transfers.find((t) => t.id === 't-b').partner_settlement_id"), net())

        # 4. 抹零：给 99，选不要了
        open_settle(); pg.click("#f-paid"); pg.fill("#f-paid", "99"); pg.wait_for_timeout(150); pg.click('#f-leftw label:has(input[value="drop"])'); save()
        s3 = settles()[-1]
        check("给 99 选「不要了」：没有还差，两清", s3["paid"] == 99 and not s3.get("left") and net() == 0, (s3, net()))
        check("没有报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
