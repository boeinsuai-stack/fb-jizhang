"""直接卖掉手上被预定的货（v63，2026-12-12 Bowen）：预定在几天之后，现在来了客人就先拿手上的卖，到时候肯定有货给预定的客人。
以前：直接卖出时手上的货一律先留给预定 → 手上明明有，也自动记成找合伙人拿（多一笔拿货流水、一笔支出、他名下多一笔欠款）。
现在：只有手上真的不够才找合伙人拿；动了预定的货，记单表上写明是谁的预定、那单会差几根（预定页照样提醒，到货自动补上，结算时还差才找人拿）；
真的是找合伙人拿的（手上的留给预定）勾一下就照旧记。快速下单上被预定占满的口味显示「手上 N · 订 N」，不再归到「没货 · 找合伙人拿」。
编的数据（客人名字都是编的），旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_resv_steal.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TZ = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(TZ).date().isoformat()
D = lambda n: (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=n)).isoformat()
IT = lambda sku, v, n: {"sku": sku, "series": "Bar Pro", "variant": v, "name": n, "price_aud": 60, "cost_aud": 29, "status": "在售"}
L = lambda sku, n, q: {"sku": sku, "name": n, "qty": q, "unit_price": 60}
RES = lambda d, at, who, lines, meet=None: dict({"status": "reserved", "date": d, "at": d + "T0%d:00:00Z" % at, "customer": who, "payment": None, "delivery_fee": 0, "note": "", "lines": lines}, **({"meet_date": meet} if meet else {}))
IN = lambda sku, q, d: {"type": "in", "sku": sku, "name": sku, "qty": q, "date": d, "at": d + "T00:10:00Z", "note": "进货", "cost": 29 * q}
A = "合伙人甲"
V1 = {"items": {"XF-01": IT("XF-01", "Fruity Skittles", "彩虹糖"), "XF-02": IT("XF-02", "Grape Ice", "葡萄冰"), "XF-03": IT("XF-03", "Peach Ice", "蜜桃冰"),
                "XF-04": IT("XF-04", "Mango Ice", "芒果冰"), "XF-09": IT("XF-09", "Lemon Ice", "柠檬冰")},
      "movements": {"in-1": IN("XF-01", 2, D(9)), "in-2": IN("XF-02", 1, D(9)), "in-4": IN("XF-04", 3, D(9)), "in-9": IN("XF-09", 1, D(9)),
                    # 以前找合伙人甲拿过一次货（已结账），「找谁拿」有名字可以自动带上
                    "o-old-XF-03": {"type": "out", "sku": "XF-03", "name": "蜜桃冰", "qty": 1, "date": D(8), "at": D(8) + "T01:00:00Z", "order_id": "o-old"},
                    "o-old-pick-XF-03": {"type": "in", "sku": "XF-03", "name": "蜜桃冰", "qty": 1, "date": D(8), "at": D(8) + "T01:00:00Z", "order_id": "o-old", "batch_id": "o-old-pick", "cost": 29, "partner": A}},
      "orders": {
          "o-r1": RES(D(1), 1, "Amy", [L("XF-01", "彩虹糖", 2)], (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=4)).isoformat()),  # 4 天后交货，占满手上 2 根
          "o-r2": RES(D(2), 2, "Ben", [L("XF-02", "葡萄冰", 1)]),     # 没定时间，占满手上 1 根
          "o-r4": RES(D(3), 3, "Cat", [L("XF-04", "芒果冰", 1)]),     # 手上 3 根，占 1 根
          "o-r9": RES(D(4), 4, "Dan", [L("XF-09", "柠檬冰", 1)]),     # 手上 1 根，占 1 根（结算那单用）
          "o-old": {"status": "paid", "date": D(8), "at": D(8) + "T01:00:00Z", "customer": "Eve", "payment": "现金", "delivery_fee": 0, "note": "", "pick_from": A,
                    "partner_settlement_id": "s-old", "lines": [L("XF-03", "蜜桃冰", 1)]}},
      "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, derive, resvAlloc };\n})();"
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

S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
def picks(pg, oid): return sorted((m["sku"], m["qty"]) for m in S(pg, "moves") if m.get("order_id") == oid and m.get("type") == "in")
def pick_exp(pg, oid): return [x for x in S(pg, "expenses") if (x.get("batch_id") or "") == oid + "-pick"]
def stock(pg, sku): return pg.evaluate(f"window.__GM.derive().st['{sku}'] || 0")
def short(pg, oid): return pg.evaluate(f"window.__GM.resvAlloc().RS['{oid}'] || {{}}")
def new_ids(pg, before): return sorted(set(x["id"] for x in S(pg, "orders")) - before)
def save(pg):
    pg.check('#sheet [name="f-payr"][value="现金"]', force=True); pg.wait_for_timeout(150)
    pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=2000)
    except Exception:
        if pg.is_visible("#sheet-save") and not pg.is_visible("#sheet-err"): pg.click("#sheet-save")
        pg.wait_for_selector("#sheet", state="hidden", timeout=4000)
    pg.wait_for_timeout(600)
def sale_form(pg, name, qty):
    pg.evaluate("location.hash = '#finance'"); pg.wait_for_timeout(300); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0")
    pg.fill("#f-skuq-0", name); pg.press("#f-skuq-0", "Enter"); pg.fill("#f-qty-0", str(qty)); pg.dispatch_event("#f-qty-0", "input"); pg.wait_for_timeout(250)
def vis(pg, sel): return pg.is_visible(sel)
def txt(pg, sel): return pg.inner_text(sel) if pg.query_selector(sel) else ""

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
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded >= 10 && window.__GM.S.orders.length >= 5", timeout=15000)
        pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(600)

        # 1. 快速下单：彩虹糖手上 2 根、都被预定 → 照样排在有货里，显示「手上 2 · 订 2」
        t = pg.evaluate("""() => { const b = document.querySelector('#qo-tiles [data-add="XF-01"]'), t = b.closest('.tile'), g = t.closest('.qo-g, .fgrp, section, div');
            let h = t.previousElementSibling; while (h && !h.matches('.qo-gh, .grp-h, h3, .tiles-h')) h = h.previousElementSibling;
            const all = [...document.querySelectorAll('#qo-tiles .tile')].map((x) => x.querySelector('[data-add]').dataset.add);
            const outHead = [...document.querySelectorAll('#qo-tiles *')].find((x) => x.children.length === 0 && /没货 · 点了找合伙人拿/.test(x.textContent));
            const beforeOut = !outHead || (b.compareDocumentPosition(outHead) & Node.DOCUMENT_POSITION_FOLLOWING) > 0;
            return { out: t.classList.contains('out'), text: b.innerText.replace(/\\s+/g, ' '), beforeOut }; }""")
        check("快速下单：被预定占满的彩虹糖不再标成没货（tile 不是 .out）", not t["out"], t)
        check("快速下单：显示「手上 2」和「订 2」", "手上 2" in t["text"] and "订 2" in t["text"], t["text"])
        check("快速下单：排在「没货 · 点了找合伙人拿」前面", t["beforeOut"], t)

        # 2. 购物车：加 1 根彩虹糖 → 「1 根是预定的」，不是「找合伙人拿」
        pg.click('#qo-tiles [data-add="XF-01"]'); pg.wait_for_timeout(250)
        cb = txt(pg, "#cb-text")
        check("购物车：写「1 根是预定的」", "1 根是预定的" in cb, cb)
        check("购物车：不写「找合伙人拿」", "找合伙人拿" not in cb, cb)

        # 3. 下单 → 记单表：说明是谁的预定、哪天交货，不显示找谁拿
        before = set(x["id"] for x in S(pg, "orders"))
        pg.click("#cb-go"); pg.wait_for_selector("#sheet #f-skuq-0"); pg.wait_for_timeout(300)
        h = txt(pg, "#f-rvhit-t") if vis(pg, "#f-rvhit") else ""
        check("记单表：提示这根是客人预定的（口味 × 根数 · 客人）", "Fruity Skittles ×1" in h and "Amy" in h, h)
        check("记单表：写明哪天交货", "周" in h, h)
        check("记单表：说明照常从手上扣、预定先差着", "照常从手上扣" in h, h)
        check("记单表：「手上不够，要找合伙人拿」不出来", not vis(pg, "#f-pickhint"), txt(pg, "#f-pickhint"))
        check("记单表：「找谁拿（合伙人）」不出来", not vis(pg, "#f-pfrom-wrap"))
        save(pg)
        o1 = (new_ids(pg, before) or [""])[0]
        check("保存后：这单没有拿货流水（以前自动记成找合伙人拿）", o1 and picks(pg, o1) == [], picks(pg, o1) if o1 else "没找到新订单")
        check("保存后：没有拿货支出", o1 and pick_exp(pg, o1) == [], pick_exp(pg, o1) if o1 else "")
        check("保存后：彩虹糖库存 2 → 1（跟手上一样）", stock(pg, "XF-01") == 1, stock(pg, "XF-01"))
        check("预定页：Amy 那单差 1 根（预定页会提醒）", short(pg, "o-r1") == {"XF-01": 1}, short(pg, "o-r1"))
        pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(500)
        rv = pg.evaluate("""() => { const b = document.querySelector('[data-settle="o-r1"]'); const d = b && b.closest('details'); return d ? d.querySelector('summary').innerText : ''; }""")
        check("预定页：Amy 那张卡上写「要找…拿 1 根」", "拿 1 根" in rv, rv)

        # 4. 真的是找合伙人拿的（手上的留给预定）：勾一下 → 照旧记拿货，预定的货不动
        before = set(x["id"] for x in S(pg, "orders"))
        sale_form(pg, "Grape Ice", 1)
        check("葡萄冰（被 Ben 占满）：记单表提示是预定的", vis(pg, "#f-rvhit") and "Ben" in txt(pg, "#f-rvhit-t") and "还没定时间" in txt(pg, "#f-rvhit-t"), txt(pg, "#f-rvhit-t"))
        pg.check("#f-steal"); pg.wait_for_timeout(250)
        check("勾了「其实是找合伙人拿的」：出现找谁拿", vis(pg, "#f-pfrom-wrap"))
        ph = txt(pg, "#f-pickhint")
        check("勾了：提示「要找合伙人拿：Grape Ice ×1」（不说手上不够）", "要找合伙人拿" in ph and "Grape Ice" in ph and "手上不够" not in ph, ph)
        check("勾了：上面的说明改成「手上的留给预定」", "留给预定" in txt(pg, "#f-rvhit-t"), txt(pg, "#f-rvhit-t"))
        pg.fill("#f-pfrom", A); pg.dispatch_event("#f-pfrom", "input")
        save(pg)
        o2 = (new_ids(pg, before) or [""])[0]
        check("勾了保存：记一根找合伙人拿的货", o2 and picks(pg, o2) == [("XF-02", 1)], picks(pg, o2) if o2 else "")
        check("勾了保存：葡萄冰库存不变（1）", stock(pg, "XF-02") == 1, stock(pg, "XF-02"))
        check("勾了保存：Ben 那单照样有货", short(pg, "o-r2") == {}, short(pg, "o-r2"))

        # 5. 手上真的没有：照旧找合伙人拿
        before = set(x["id"] for x in S(pg, "orders"))
        sale_form(pg, "Peach Ice", 1)
        check("蜜桃冰（手上 0）：「手上不够，要找合伙人拿」照旧出来", vis(pg, "#f-pickhint") and "手上不够" in txt(pg, "#f-pickhint"), txt(pg, "#f-pickhint"))
        check("蜜桃冰：没有「是预定的」说明", not vis(pg, "#f-rvhit"))
        save(pg)
        o3 = (new_ids(pg, before) or [""])[0]
        check("蜜桃冰保存：记一根找合伙人拿", o3 and picks(pg, o3) == [("XF-03", 1)], picks(pg, o3) if o3 else "")

        # 6. 一部分是空余的、一部分是预定的：芒果冰手上 3、Cat 订 1，卖 3 根
        before = set(x["id"] for x in S(pg, "orders"))
        sale_form(pg, "Mango Ice", 3)
        h = txt(pg, "#f-rvhit-t") if vis(pg, "#f-rvhit") else ""
        check("芒果冰卖 3（空余 2）：只说动了 1 根预定的（Cat）", "Mango Ice ×1" in h and "Cat" in h, h)
        check("芒果冰：没有找谁拿", not vis(pg, "#f-pfrom-wrap"))
        pg.fill("#f-qty-0", "2"); pg.dispatch_event("#f-qty-0", "input"); pg.wait_for_timeout(250)
        check("芒果冰卖 2（空余够）：没有任何提示", not vis(pg, "#f-rvhit") and not vis(pg, "#f-pickhint"))
        pg.fill("#f-qty-0", "3"); pg.dispatch_event("#f-qty-0", "input"); pg.wait_for_timeout(250)
        save(pg)
        o4 = (new_ids(pg, before) or [""])[0]
        check("芒果冰保存：没有拿货，库存 3 → 0", o4 and picks(pg, o4) == [] and stock(pg, "XF-04") == 0, (picks(pg, o4) if o4 else "", stock(pg, "XF-04")))
        check("芒果冰保存：Cat 那单差 1 根", short(pg, "o-r4") == {"XF-04": 1}, short(pg, "o-r4"))

        # 7. 柠檬冰手上 1、Dan 订 1：直接卖掉 → Dan 结算时还没补货 → 结算时才记找合伙人拿（v62 的规矩）
        before = set(x["id"] for x in S(pg, "orders"))
        sale_form(pg, "Lemon Ice", 1); save(pg)
        o5 = (new_ids(pg, before) or [""])[0]
        check("柠檬冰直接卖：不记拿货", o5 and picks(pg, o5) == [], picks(pg, o5) if o5 else "")
        pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(400)
        for _ in range(2): pg.evaluate("""document.querySelector('[data-settle="o-r9"]').click()"""); pg.wait_for_timeout(300)
        if pg.is_visible("#sheet"):
            if pg.query_selector('#sheet [name="f-payr"][value="现金"]'): pg.check('#sheet [name="f-payr"][value="现金"]', force=True)
            if pg.query_selector("#sheet #f-pfrom") and pg.is_visible("#sheet #f-pfrom"): pg.fill("#f-pfrom", A); pg.dispatch_event("#f-pfrom", "input")
            pg.click("#sheet-save")
        pg.wait_for_timeout(900)
        check("Dan 结算（手上已经没有）：这时才记一根找合伙人拿", picks(pg, "o-r9") == [("XF-09", 1)], picks(pg, "o-r9"))
        check("柠檬冰库存 0（不变负数）", stock(pg, "XF-09") == 0, stock(pg, "XF-09"))

        # 8. 记预定照旧：手上被别的预定占着 → 「预定先记着，结算时会记成合伙人拿货」
        sale_form(pg, "Fruity Skittles", 1); pg.check("#f-resv"); pg.wait_for_timeout(250)
        check("记预定：照旧提示结算时会记成合伙人拿货", vis(pg, "#f-pickhint") and "结算时" in txt(pg, "#f-pickhint"), txt(pg, "#f-pickhint"))
        check("记预定：没有「是预定的」说明", not vis(pg, "#f-rvhit"))
        pg.click("#sheet-close"); pg.wait_for_timeout(300)

        check("没有页面报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
