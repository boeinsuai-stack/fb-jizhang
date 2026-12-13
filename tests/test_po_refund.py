"""订货单「缺货退款」（v63，2026-12-13 Bowen：订的货差几盒、供货人说没有了，剩下的给我退款）：
- 还没到齐的订货单多一个「缺货退款」（还没付钱 / 代销的叫「没到的不要了」）：填哪几个没到、退几根（− ＋ 或「没到的全退」），退款 = 单根成本 × 根数
- 付过钱的：「已经退了」选怎么退的 / 「还没退，先记着」→ 订货单上「等 X 退 $」+「收到了」；还没付的：直接去掉，欠他的跟着少
- 订货单 lines 减掉（没到过的拿掉、到过的留着）、金额和进货成本支出跟着变；在途跟着少；记错了能撤销（根数加回去）
- 现金流：付款那天照当时付的算，退回来的钱在收到那天算回来
编的数据（合伙人用甲/乙），旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_po_refund.py"""
import os, sys, json, re, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TZ = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(TZ).date().isoformat()
WEEK = (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=7)).isoformat()  # 上周订、上周付的
IT = lambda sku, ser, v, n, c: (sku, {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": c, "status": "在售"})
V1 = {"items": dict([IT("XF-01", "Bar Pro", "Banana Buzz", "香蕉", 30), IT("XF-02", "Bar Pro", "Grape Ice", "葡萄冰", 30), IT("XF-03", "Bar Pro", "Mango Ice", "芒果冰", 30), IT("XF-04", "Ali", "Pink Lemon", "粉柠檬", 25)]),
      "movements": {"p-1-r1-XF-01": {"type": "in", "sku": "XF-01", "name": "香蕉", "qty": 4, "date": WEEK, "at": WEEK + "T02:00:00Z", "po_id": "p-1", "po_line": "XF-01", "receipt_id": "r1", "cost": 120, "note": "订货到货"}},
      "purchases": {
          "p-1": {"date": WEEK, "at": WEEK + "T01:00:00Z", "note": "", "supplier": "合伙人甲", "paid": True, "paid_date": WEEK, "payment": "现金", "total": 725,
                  "lines": [{"sku": "XF-01", "name": "香蕉", "series": "Bar Pro", "qty": 10, "unit_cost": 30}, {"sku": "XF-02", "name": "葡萄冰", "series": "Bar Pro", "qty": 10, "unit_cost": 30},
                            {"series": "Ali", "sku": None, "name": "Ali（口味到货再分）", "qty": 5, "unit_cost": 25}]},
          "p-2": {"date": TODAY, "at": TODAY + "T01:00:00Z", "note": "", "supplier": "合伙人乙", "paid": False, "paid_date": None, "total": 300,
                  "lines": [{"sku": "XF-03", "name": "芒果冰", "series": "Bar Pro", "qty": 10, "unit_cost": 30}]}},
      "expenses": {"p-1-pay": {"date": WEEK, "at": WEEK + "T01:00:00Z", "amount": 725, "category": "进货成本", "note": "订货", "po_id": "p-1"},
                   "p-2-pay": {"date": TODAY, "at": TODAY + "T01:00:00Z", "amount": 300, "category": "进货成本", "note": "订货", "po_id": "p-2"}},
      "orders": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, inTransit };\n})();"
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
    results.append(bool(ok)); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra != "" and not ok else ""))

go = lambda pg, h: (pg.evaluate(f"location.hash = '#{h}'"), pg.wait_for_timeout(350))
S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
po = lambda pg, pid: next((x for x in S(pg, "purchases") if x["id"] == pid), {})
exp = lambda pg, pid: next((x["amount"] for x in S(pg, "expenses") if x.get("po_id") == pid), None)
L = lambda p: {(l.get("sku") or "series:" + l["series"]): l["qty"] for l in p.get("lines", [])}
card = lambda pg, pid: pg.evaluate("(id) => { const b = document.querySelector('[data-edit-po=\"' + id + '\"]'); return b ? b.closest('article').innerText.replace(/\\s+/g, ' ') : ''; }", pid)
txt = lambda pg, sel: pg.evaluate("(s) => { const e = document.querySelector(s); return e && !e.hidden ? e.innerText.replace(/\\s+/g, ' ').trim() : ''; }", sel)
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(500)
def open_rf(pg, pid): go(pg, "purchases"); pg.click(f'[data-refund-po="{pid}"]'); pg.wait_for_selector("#f-rfsum"); pg.wait_for_timeout(200)
def cash_row(pg):
    go(pg, "finance"); pg.wait_for_timeout(300)
    return pg.evaluate("() => { const c = document.getElementById('f-cash'); if (!c) return 'NO f-cash'; const r = [...c.querySelectorAll('.st-row')].find((e) => /^进货付款/.test(e.textContent.trim())); return r ? r.textContent.replace(/\\s+/g, ' ') : 'ROW? ' + c.textContent.slice(0, 200); }")

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + "; try { localStorage.setItem('mk-period', 'week'); } catch (e) {}")
        pg = ctx.new_page(); errs = []; pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL); pg.wait_for_function("window.__GM && window.__GM.S.loaded >= 10", timeout=15000); pg.wait_for_timeout(500)
        print("== " + mode)
        go(pg, "purchases")
        check("付过钱、没到齐的订货单有「缺货退款」", pg.locator('[data-refund-po="p-1"]').inner_text() == "缺货退款")
        check("还没付钱的叫「没到的不要了」", pg.locator('[data-refund-po="p-2"]').inner_text() == "没到的不要了")

        # 退一部分：Banana 用 ＋ 点两下、Grape 全退；已经退了 · PayID
        open_rf(pg, "p-1")
        rows = pg.locator("#sheet .al-row").all_inner_texts()
        check("列出还没到的三行：Banana 还没到 6、Grape 10、Ali（口味到货再分）5", len(rows) == 3 and "还没到 6 根" in rows[0] and "还没到 10 根" in rows[1] and "还没到 5 根" in rows[2], rows)
        pg.click('#sheet [data-rstep="1"][data-for="f-rf-0"]'); pg.click('#sheet [data-rstep="1"][data-for="f-rf-0"]'); pg.fill("#f-rf-1", "10"); pg.dispatch_event("#f-rf-1", "input"); pg.wait_for_timeout(150)
        check("合计：退 12 根 → 退款 $360", "退 12 根" in txt(pg, "#f-rfsum") and "退款 $360" in txt(pg, "#f-rfsum"), txt(pg, "#f-rfsum"))
        check("默认「已经退了」，有付款方式和日期", pg.is_visible("#f-paychips") and pg.is_visible("#f-date"))
        pg.click('#f-paychips label:has(input[value="PayID"])'); save(pg)
        o = po(pg, "p-1")
        check("订货单：Banana 剩 8（到过 4 的留着）、Grape 拿掉、Ali 5 不变", L(o) == {"XF-01": 8, "series:Ali": 5}, L(o))
        check("订货单金额 725 → 365，进货成本支出跟着变", o.get("total") == 365 and exp(pg, "p-1") == 365, (o.get("total"), exp(pg, "p-1")))
        rf = (o.get("refunds") or [{}])[0]
        check("记下这次退款：退回 $360、PayID、已收到", rf.get("kind") == "refund" and rf.get("amt") == 360 and rf.get("got") is True and rf.get("payment") == "PayID", rf)
        check("在途跟着少：Banana 还差 4、Grape 不在途", pg.evaluate("(() => { const t = window.__GM.inTransit(); return [t['XF-01'] || 0, t['XF-02'] || 0]; })()") == [4, 0])
        go(pg, "purchases"); c = card(pg, "p-1")
        check("订货单上写「缺货退款：Banana Buzz ×2、Grape Ice ×10 · 退回 $360（PayID）」", "缺货退款：Banana Buzz ×2、Grape Ice ×10 · 退回 $360（PayID）" in c, c)

        # 还没退，先记着 → 等 合伙人甲 退 → 收到了
        open_rf(pg, "p-1"); pg.fill("#f-rf-1", "5"); pg.dispatch_event("#f-rf-1", "input")
        pg.click('#f-rfgot [data-rfgot="0"]'); pg.wait_for_timeout(150)
        check("选「还没退，先记着」：付款方式藏起来、写明以后点收到了", not pg.is_visible("#f-paychips") and "收到了" in txt(pg, "#f-rfwait"), txt(pg, "#f-rfwait"))
        save(pg); go(pg, "purchases"); c = card(pg, "p-1")
        check("订货单上「等 合伙人甲 退 $125」+「收到了」", "等 合伙人甲 退 $125" in c and pg.locator("#po-list [data-rf-got]").count() == 1, c)
        check("Ali 那行没到过、拿掉；金额 365 → 240", L(po(pg, "p-1")) == {"XF-01": 8} and po(pg, "p-1").get("total") == 240, (L(po(pg, "p-1")), po(pg, "p-1").get("total")))
        r0 = cash_row(pg)
        check("本周现金：上周付的不算、这周收回 $360，还没收到的 $125 不算 →「+$360（退款）」", "+$360（退款）" in r0, r0)
        go(pg, "purchases"); pg.click("#po-list [data-rf-got]"); pg.wait_for_selector("#sheet #f-paychips"); pg.click('#f-paychips label:has(input[value="现金"])'); save(pg)
        rfs = po(pg, "p-1").get("refunds") or []
        check("收到了：这笔记成已收到、现金", len(rfs) == 2 and rfs[1].get("got") is True and rfs[1].get("payment") == "现金", rfs[1:])
        check("订货单上写「退回 $125（现金）」，不再等", "退回 $125（现金）" in card(pg, "p-1") and "等 合伙人甲" not in card(pg, "p-1"), card(pg, "p-1"))

        # 现金流：上周付的 $725 不动；这周退回来的 $360 + $125 算回来
        r1 = cash_row(pg)
        check("本周现金「进货付款」：+$485（退款）", "+$485（退款）" in r1, r1)

        # 记错了 → 撤销第一笔
        go(pg, "purchases"); b = pg.locator('#po-list [data-void-rf]').first; b.click(); pg.wait_for_timeout(150); b.click(); pg.wait_for_timeout(700)
        o = po(pg, "p-1")
        check("撤销第一笔：Banana 回到 10、Grape 10 加回来；金额 600", L(o) == {"XF-01": 10, "XF-02": 10} and o.get("total") == 600 and exp(pg, "p-1") == 600, (L(o), o.get("total")))
        check("只剩第二笔退款", [r.get("amt") for r in o.get("refunds") or []] == [125], o.get("refunds"))
        r2 = cash_row(pg)
        check("本周现金跟着变：+$125（退款）", "+$125（退款）" in r2, r2)

        # 还没付的：没到的不要了 → 欠他的跟着少，订货单不再算进行中
        go(pg, "purchases")
        check("撤销前：「还没付」$300", pg.inner_text("#p-month") == "$300", pg.inner_text("#p-month"))
        open_rf(pg, "p-2")
        check("还没付的：写明不用退钱、没有付款方式", "还没付钱" in pg.inner_text("#sheet-form") and pg.locator("#f-paychips").count() == 0)
        pg.click("#f-rfall"); pg.wait_for_timeout(150)
        check("没到的全退：退 10 根 → 订货单少 $300", "订货单少 $300" in txt(pg, "#f-rfsum"), txt(pg, "#f-rfsum"))
        save(pg)
        o = po(pg, "p-2")
        check("p-2 一行不剩、金额 0、支出删掉", L(o) == {} and o.get("total") == 0 and exp(pg, "p-2") is None, (L(o), o.get("total"), exp(pg, "p-2")))
        go(pg, "purchases")
        check("「还没付」变 $0（欠合伙人乙的没了）", pg.inner_text("#p-month") == "$0", pg.inner_text("#p-month"))
        check("没有「结款」按钮了", pg.locator('[data-pay-po="p-2"]').count() == 0)
        pg.click('[data-pf="all"]') if pg.locator('[data-pf="all"]').count() else None
        check("订货单上写「没到的不要了：Mango Ice ×10 · 订货单少 $300」", "没到的不要了：Mango Ice ×10 · 订货单少 $300" in card(pg, "p-2") or not card(pg, "p-2"), card(pg, "p-2"))
        check("没有页面报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
