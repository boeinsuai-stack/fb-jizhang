"""一单找两个人拿，先跟其中一个结账（2026-12-30 Bowen：跟乙结完账，复制给甲的对账单 Ali 从 46 根变成 44 根）
- 真实情况：一单 Ali 2 根找甲拿、Storm 1 根找乙拿（每根货上记了找谁拿，订单上没有 pick_split）。跟乙结账后：
  新结构把整单算成「结过了」→ 甲那 2 根从甲的对账单消失；乙那根 Storm 反而还挂着（结了还显示欠乙 $30）。旧结构是对的
- 修：新结构按「这单的货是不是只来自订单上写的那个人」决定整单记还是按人记；记过按人的单以后一直按人记（v2.pss）；
  App 写结账记号也一样（只找一个人、但那根货记的是别人 → 按人记，以前结了还显示没结）
- 查：跟乙结 → 甲的 Ali 还在、乙两清；再跟甲结 → 都两清；撤销跟乙的那次 → 乙的又回来、甲的不受影响
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_split_settle.py"""
import os, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
D = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date() - datetime.timedelta(days=1)).isoformat()
A, B = "合伙人甲", "合伙人乙"
IT = lambda s, ser, v: {"sku": s, "series": ser, "variant": v, "name": v, "price_aud": 60, "cost_aud": 29, "status": "在售"}
def order(oid, hh, lines, pick_from, picks):
    """picks: [(sku, name, qty, partner, cost)]；订单上只有 pick_from，没有 pick_split（跟 Bowen 那单一样）"""
    o = {"status": "paid", "date": D, "at": D + "T%02d:00:00Z" % hh, "customer": "客" + oid[-1], "payment": "现金", "delivery_fee": 0, "pick_from": pick_from,
         "lines": [{"sku": s, "name": n, "qty": q, "unit_price": 60} for s, n, q in lines]}
    ms = {}
    for s, n, q in lines: ms[oid + "-" + s] = {"type": "out", "sku": s, "name": n, "qty": q, "date": D, "at": o["at"], "order_id": oid}
    for s, n, q, w, c in picks: ms[oid + "-pick-" + s] = {"type": "in", "sku": s, "name": n, "qty": q, "date": D, "at": o["at"], "order_id": oid, "batch_id": oid + "-pick", "cost": c, "note": "按单向合伙人拿货", "partner": w}
    return o, ms
V1 = {"items": {"XF-38": IT("XF-38", "Ali", "Blackberry Pomegranate Cherry"), "XF-41": IT("XF-41", "Ali", "California Sunset"), "XF-101": IT("XF-101", "Storm", "Cola Ice")},
      "orders": {}, "movements": {}, "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
for oid, hh, lines, pf, picks in (
        # 跟 Bowen 那单一样：订单上写找甲拿；Ali 两根找甲、Storm 一根找乙
        ("o-x1", 2, [("XF-38", "Blackberry Pomegranate Cherry", 1), ("XF-41", "California Sunset", 1), ("XF-101", "Cola Ice", 1)], A,
         [("XF-38", "Blackberry Pomegranate Cherry", 1, A, 29), ("XF-41", "California Sunset", 1, A, 29), ("XF-101", "Cola Ice", 1, B, 30)]),
        # 只找乙拿的一单
        ("o-x2", 3, [("XF-101", "Cola Ice", 1)], B, [("XF-101", "Cola Ice", 1, B, 30)]),
        # 订单上写甲，可那根货记的是乙（拿货时改过人）
        ("o-x3", 4, [("XF-101", "Cola Ice", 1)], A, [("XF-101", "Cola Ice", 1, B, 30)])):
    o, ms = order(oid, hh, lines, pf, picks); V1["orders"][oid] = o; V1["movements"].update(ms)
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
V1["meta"] = {"backfill": {"done": True}}; V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, ledgerOf, ledgerNet, unsettle };\n})();"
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

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, seed in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED=" + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: (print("   页面报错：", e), results.append(False)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.goto(URL + "#partner"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000); pg.wait_for_timeout(600)
        ser = lambda w: pg.evaluate(f"(() => {{ const x = window.__GM.ledgerOf('{w}'); return x ? Object.fromEntries(x.ser.map((r) => [r.sr, r.rq])) : {{}}; }})()")
        net = lambda w: pg.evaluate(f"window.__GM.ledgerNet('{w}')")
        def settle(w):
            pg.evaluate(f"""document.querySelector('[data-lg-open="{w}"]').click()"""); pg.wait_for_selector("#sheet .lg-sum", timeout=4000); pg.wait_for_timeout(200)
            pg.click("#sheet-save"); pg.wait_for_selector("#sheet #f-paid", timeout=4000); pg.wait_for_timeout(300)
            pg.click("#sheet-save"); pg.wait_for_timeout(900)
            return sorted(pg.evaluate("window.__GM.S.settles"), key=lambda s: s.get("at", ""))[-1]
        o = lambda oid: pg.evaluate(f"(() => {{ const o = window.__GM.S.orders.find((x) => x.id === '{oid}'); return {{ psid: o.partner_settlement_id || null, pss: o.partner_settlements || null }}; }})()")

        check("开始：欠甲 Ali 2 根，欠乙 Storm 3 根", ser(A) == {"Ali": 2} and ser(B) == {"Storm": 3}, (ser(A), ser(B)))
        sb = settle(B)
        check("跟乙结账：结了 3 根 Storm、$90", sb.get("amount") == 90 and set(sb.get("order_ids") or []) == {"o-x1", "o-x2", "o-x3"}, sb)
        check("跟乙结完：欠甲的 Ali 2 根还在（以前新结构这里变成 0）", ser(A) == {"Ali": 2} and net(A) == 58, (ser(A), net(A)))
        check("跟乙结完：跟乙两清（以前那单的 Storm 还挂着 $30）", net(B) == 0, (ser(B), net(B)))
        check("一单两个人的那单按人记：只记了乙", o("o-x1") == {"psid": None, "pss": {B: sb["id"]}}, o("o-x1"))
        check("只找乙拿的那单照旧记整单", o("o-x2") == {"psid": sb["id"], "pss": None}, o("o-x2"))
        check("订单上写甲、货记的是乙的那单：按人记乙（以前结了还显示没结）", o("o-x3") == {"psid": None, "pss": {B: sb["id"]}}, o("o-x3"))
        sa = settle(A)
        check("再跟甲结：结了 2 根 Ali、$58；两边都两清", sa.get("amount") == 58 and net(A) == 0 and net(B) == 0, (sa.get("amount"), net(A), net(B)))
        check("那单现在两个人都记上了", o("o-x1") == {"psid": None, "pss": {B: sb["id"], A: sa["id"]}}, o("o-x1"))
        pg.evaluate(f"window.__GM.unsettle('{sb['id']}')"); pg.wait_for_timeout(1200)
        check("撤销跟乙的那次：欠乙的 3 根 Storm 回来，甲照旧两清", ser(B) == {"Storm": 3} and net(A) == 0, (ser(B), net(A)))
        check("撤销后那单只剩甲的记号", o("o-x1")["pss"] == {A: sa["id"]} and not o("o-x1")["psid"], o("o-x1"))
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
raise SystemExit(0 if all(results) else 1)
