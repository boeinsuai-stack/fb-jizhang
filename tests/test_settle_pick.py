"""结算预定时找合伙人拿几根：跟预定页一个规矩——按记单先后，早记的预定先用手上的货（v62，2026-12-11 Bowen）。
真实情况（12-11）：手上 5 根 A；12-07 记的预定（A ×1 + 没货的 B ×1，找合伙人乙拿）、12-10 又记了一单 A ×5。
预定页上 12-07 那单的 A 一直算有货；可结算时以前的代码把所有别的预定都排在它前面（5 根全给 12-10 那单）→ 这根 A 也记成找合伙人乙拿。
还有：已卖出的单上记错的「找合伙人拿」以前没有地方改 → 编辑订单里「没找他拿，用自己的货」。
编的数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_settle_pick.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
D = lambda n: (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=n)).isoformat()
IT = lambda sku, v, n: {"sku": sku, "series": "Ali", "variant": v, "name": n, "price_aud": 60, "cost_aud": 29, "status": "在售"}
L = lambda sku, n, q: {"sku": sku, "name": n, "qty": q, "unit_price": 60}
RES = lambda d, at, who, lines, pf=None, pay="现金": {"status": "reserved", "date": d, "at": d + "T0%d:00:00Z" % at, "customer": who, "payment": pay, "delivery_fee": 0, "note": "", "lines": lines, "pick_from": pf}
IN = lambda sku, q, d: {"type": "in", "sku": sku, "name": sku, "qty": q, "date": d, "at": d + "T00:10:00Z", "note": "进货", "cost": 29 * q}
V1 = {"items": {"XF-01": IT("XF-01", "Grape Ice", "葡萄冰"), "XF-02": IT("XF-02", "Skittles", "彩虹糖"), "XF-03": IT("XF-03", "Peach Ice", "蜜桃冰"),
                "XF-04": IT("XF-04", "Mango Ice", "芒果冰"), "XF-05": IT("XF-05", "Lemon Ice", "柠檬冰")},
      "movements": {"in-1": IN("XF-01", 5, D(9)), "in-3": IN("XF-03", 3, D(9)), "in-4": IN("XF-04", 10, D(9)),
                    # 已卖出的单 o-p（今天）：芒果冰 2 根，账上记成找合伙人乙拿的（手上其实有 10 根）
                    "o-p-XF-04": {"type": "out", "sku": "XF-04", "name": "芒果冰", "qty": 2, "date": TODAY, "at": TODAY + "T01:00:00Z", "order_id": "o-p"},
                    "o-p-pick-XF-04": {"type": "in", "sku": "XF-04", "name": "芒果冰", "qty": 2, "date": TODAY, "at": TODAY + "T01:00:00Z", "order_id": "o-p", "batch_id": "o-p-pick", "cost": 58, "expense_id": "o-p-pick-cost", "note": "按单向合伙人拿货", "partner": "合伙人乙"},
                    # o-q：柠檬冰 2 根是真的找合伙人乙拿的（手上一根没有）
                    "o-q-XF-05": {"type": "out", "sku": "XF-05", "name": "柠檬冰", "qty": 2, "date": TODAY, "at": TODAY + "T02:00:00Z", "order_id": "o-q"},
                    "o-q-pick-XF-05": {"type": "in", "sku": "XF-05", "name": "柠檬冰", "qty": 2, "date": TODAY, "at": TODAY + "T02:00:00Z", "order_id": "o-q", "batch_id": "o-q-pick", "cost": 58, "expense_id": "o-q-pick-cost", "note": "按单向合伙人拿货", "partner": "合伙人乙"}},
      "orders": {
          "o-early": RES(D(4), 1, "Amy", [L("XF-01", "葡萄冰", 1), L("XF-02", "彩虹糖", 1)], "合伙人乙"),   # 早记的：A 有货、B 没货
          "o-late": RES(D(1), 2, "Ben", [L("XF-01", "葡萄冰", 5)], "合伙人甲"),                            # 晚记的：A ×5
          "o-first": RES(D(6), 3, "Cat", [L("XF-03", "蜜桃冰", 3)]),                                        # 更早的一单占满蜜桃冰
          "o-second": RES(D(2), 4, "Dan", [L("XF-03", "蜜桃冰", 1)], "合伙人甲"),                          # 晚的这单结算要找人拿
          "o-p": {"status": "paid", "date": TODAY, "at": TODAY + "T01:00:00Z", "customer": "Eve", "payment": "现金", "delivery_fee": 0, "note": "", "pick_from": "合伙人乙", "lines": [L("XF-04", "芒果冰", 2)]},
          "o-q": {"status": "paid", "date": TODAY, "at": TODAY + "T02:00:00Z", "customer": "Fay", "payment": "现金", "delivery_fee": 0, "note": "", "pick_from": "合伙人乙", "lines": [L("XF-05", "柠檬冰", 2)]}},
      "expenses": {"o-p-pick-cost": {"date": TODAY, "at": TODAY + "T01:00:00Z", "amount": 58, "category": "进货成本", "note": "按单拿货 芒果冰 ×2", "batch_id": "o-p-pick"},
                   "o-q-pick-cost": {"date": TODAY, "at": TODAY + "T02:00:00Z", "amount": 58, "category": "进货成本", "note": "按单拿货 柠檬冰 ×2", "batch_id": "o-q-pick"}},
      "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, derive };\n})();"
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

S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
def order(pg, oid): return next((x for x in S(pg, "orders") if x["id"] == oid), {})
def picks(pg, oid): return sorted((m["sku"], m["qty"], m.get("partner")) for m in S(pg, "moves") if m.get("order_id") == oid and m.get("type") == "in")
def stock(pg, sku): return pg.evaluate(f"window.__GM.derive().st['{sku}'] || 0")
def settle(pg, oid):
    pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(300)
    for _ in range(2): pg.evaluate(f"""document.querySelector('[data-settle="{oid}"]').click()"""); pg.wait_for_timeout(300)
    if pg.is_visible("#sheet"): pg.click("#sheet-save")
    pg.wait_for_timeout(800)
def edit(pg, oid):
    pg.evaluate("location.hash = '#finance'"); pg.wait_for_timeout(400)
    pg.evaluate(f"""document.querySelector('[data-edit-order="{oid}"]').click()"""); pg.wait_for_selector("#sheet #f-date", timeout=4000)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#reserve"); pg.wait_for_function("window.__GM && window.__GM.S.loaded >= 15 && window.__GM.S.orders.length >= 6", timeout=15000); pg.wait_for_timeout(600)

        # 1. 早记的单结算：A 用自己的 5 根里的 1 根，只有没货的 B 找合伙人乙拿（以前 A 也记成找合伙人乙拿）
        settle(pg, "o-early")
        check("早记的预定结算：只有没货的彩虹糖找合伙人乙拿，葡萄冰用自己的", order(pg, "o-early").get("status") == "paid" and picks(pg, "o-early") == [("XF-02", 1, "合伙人乙")], picks(pg, "o-early"))
        check("葡萄冰手上还剩 4 根", stock(pg, "XF-01") == 4, stock(pg, "XF-01"))
        # 2. 晚记的单结算：手上 4 根、要 5 根 → 差 1 根找合伙人甲拿
        settle(pg, "o-late")
        check("晚记的预定结算：差的 1 根找合伙人甲拿", picks(pg, "o-late") == [("XF-01", 1, "合伙人甲")], picks(pg, "o-late"))
        check("葡萄冰卖完、账上 0 根", stock(pg, "XF-01") == 0, stock(pg, "XF-01"))
        # 3. 反过来：更早的一单占满了蜜桃冰，晚的这单结算 → 找合伙人甲拿（早的单留着货）
        settle(pg, "o-second")
        check("更早的预定占着货：晚的这单结算照样找合伙人拿，早的那单的货不动", picks(pg, "o-second") == [("XF-03", 1, "合伙人甲")] and stock(pg, "XF-03") == 3, (picks(pg, "o-second"), stock(pg, "XF-03")))

        # 4. 已卖出的单：记错的「找合伙人拿」能改成用自己的货
        edit(pg, "o-p")
        sec = pg.inner_text("#sheet #f-opk")
        check("编辑订单：列出这单找合伙人拿的（Mango Ice ×2 · 找合伙人乙拿 · $58）", "Mango Ice ×2 · 找合伙人乙拿 · $58" in sec and pg.locator('#sheet [data-unpick="o-p-pick-XF-04"]').count() == 1, sec)
        b = pg.locator('#sheet [data-unpick="o-p-pick-XF-04"]'); b.click(); pg.wait_for_timeout(200)
        check("点一下先问一次（还没改）", "再点一下" in b.inner_text() and picks(pg, "o-p") == [("XF-04", 2, "合伙人乙")])
        b.click(); pg.wait_for_timeout(800)
        exs = [e for e in S(pg, "expenses") if e.get("batch_id") == "o-p-pick"]
        check("再点一下：拿货记录、拿货支出都没了，订单不再写找合伙人乙", picks(pg, "o-p") == [] and not exs and not order(pg, "o-p").get("pick_from"), (picks(pg, "o-p"), exs, order(pg, "o-p").get("pick_from")))
        check("芒果冰改成从自己库存出：10 → 8", stock(pg, "XF-04") == 8, stock(pg, "XF-04"))
        check("提示写明不再欠合伙人乙、手上还剩 8 根", "不再欠合伙人乙" in pg.inner_text("#toast") and "8 根" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        check("那一块收起来了（这单没有找合伙人拿的了）", pg.inner_text("#sheet #f-opk").strip() == "")
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        # 5. 手上顶不上的不给改
        edit(pg, "o-q")
        b = pg.locator('#sheet [data-unpick="o-q-pick-XF-05"]'); b.click(); pg.wait_for_timeout(150); b.click(); pg.wait_for_timeout(600)
        check("手上没有柠檬冰：不给改，写明顶不上", picks(pg, "o-q") == [("XF-05", 2, "合伙人乙")] and "顶不上" in pg.inner_text("#toast"), (picks(pg, "o-q"), pg.inner_text("#toast")))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        # 合伙人页的往来记录：随单拿的、没结的有「看这单 · 没找他拿？」→ 打开那一单的编辑订单（以前这几行点不了）
        pg.evaluate("location.hash = '#partner'"); pg.wait_for_timeout(500)
        bt = pg.locator('#ptx-log [data-pk-order="o-q"]')
        check("合伙人页：随单拿的那一行有「看这单 · 没找他拿？」；已经改掉的 o-p 不再列", bt.count() == 1 and pg.locator('#ptx-log [data-pk-order="o-p"]').count() == 0, pg.inner_text("#ptx-log")[:300])
        bt.click(); pg.wait_for_selector("#sheet #f-opk", timeout=3000); pg.wait_for_timeout(200)
        check("点了打开那一单的编辑订单，看得到「这单找合伙人拿的」", "Lemon Ice ×2 · 找合伙人乙拿" in pg.inner_text("#sheet #f-opk"), pg.inner_text("#sheet #f-opk"))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        # 6. 跟合伙人结过账的不给改（只写「已跟…结过账」，没有按钮）
        col = "v2_orders" if mode == "新结构" else "orders"
        pg.evaluate("(c) => { const o = window.__GM.S.orders.find(x => x.id === 'o-q'); return window.__remoteWrite(c, 'o-q', Object.assign({}, " + ("window.__dump('v2_orders')['o-q']" if mode == "新结构" else "{}") + ", " + ("{}" if mode == "新结构" else "o, { id: undefined }") + ", { partner_settlement_id: 's-1' })); }", col)
        pg.wait_for_timeout(700)
        edit(pg, "o-q")
        check("跟合伙人乙结过账的：写「已跟合伙人乙结过账」，没有改的按钮", "已跟合伙人乙结过账" in pg.inner_text("#sheet #f-opk") and pg.locator("#sheet [data-unpick]").count() == 0, pg.inner_text("#sheet #f-opk"))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
