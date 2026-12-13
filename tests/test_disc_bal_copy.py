"""v63（2026-12-13 Bowen 三件事）：
① 库存一览每个系列右边一个小「复制」：像 list 一样列出来，不要中文——系列名 + 口数，下面每个口味几根（扣掉预定还能卖的，0 根不列）
② 客人上次少给 / 多给（下次核对）：记预定、编辑预定时，写了名字马上在名字下面提醒，而且这单就能说好收回 / 抵掉（以前预定只写「结算的时候会再提醒你」）；
   结算时按那时候的数重算一次（别的单已经抵掉了就不再抵）；复制给客人的总价写到时候收的数
③ 「整单总价」旁边并排一个「优惠」：照单价算，减掉优惠，配送费照收。存法跟整单总价一样（lump_total + 摊开的单价），另外记 disc / disc_list 好再编辑
编的数据（客人名字都是编的），旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_disc_bal_copy.py"""
import os, sys, json, re, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TZ = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(TZ).date().isoformat()
D = lambda n: (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=n)).isoformat()
IT = lambda sku, ser, v, n, pr: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": pr, "cost_aud": 30, "status": "在售"}
L = lambda sku, n, q, p=60: {"sku": sku, "name": n, "qty": q, "unit_price": p}
IN = lambda sku, q: {"type": "in", "sku": sku, "name": sku, "qty": q, "date": D(9), "at": D(9) + "T00:10:00Z", "note": "进货", "cost": 30 * q}
PAID = lambda d, who, lines, bal=None: dict({"status": "paid", "date": d, "at": d + "T03:00:00Z", "customer": who, "payment": "现金", "delivery_fee": 0, "note": "", "lines": lines}, **({"bal": bal} if bal else {}))
V1 = {"items": {"XF-01": IT("XF-01", "Ali", "Grape Ice", "葡萄冰", 60), "XF-02": IT("XF-02", "Ali", "Mango Ice", "芒果冰", 60), "XF-03": IT("XF-03", "Ali", "Peach Ice", "蜜桃冰", 60),
                "XF-11": IT("XF-11", "Bar Pro", "Kiwi Pineapple", "猕猴桃菠萝", 70), "XF-12": IT("XF-12", "Bar Pro", "Fruity Skittles", "彩虹糖", 70)},
      "movements": {"in-1": IN("XF-01", 9), "in-2": IN("XF-02", 9), "in-11": IN("XF-11", 2), "in-12": IN("XF-12", 3),
                    "o-a-XF-01": {"type": "out", "sku": "XF-01", "name": "葡萄冰", "qty": 1, "date": D(5), "at": D(5) + "T03:00:00Z", "order_id": "o-a"},
                    "o-b-XF-01": {"type": "out", "sku": "XF-01", "name": "葡萄冰", "qty": 1, "date": D(4), "at": D(4) + "T03:00:00Z", "order_id": "o-b"},
                    "o-e-XF-01": {"type": "out", "sku": "XF-01", "name": "葡萄冰", "qty": 1, "date": D(3), "at": D(3) + "T03:00:00Z", "order_id": "o-e"}},
      "orders": {
          # Amy 上次多给了 $10、Ben 上次少给了 $5，都点了「下次核对」
          "o-a": PAID(D(5), "Amy", [L("XF-01", "葡萄冰", 1)], [{"amt": -10, "why": "没零钱找", "kind": "diff", "date": D(5)}]),
          "o-b": PAID(D(4), "Ben", [L("XF-01", "葡萄冰", 1)], [{"amt": 5, "why": "没有零钱", "kind": "diff", "date": D(4)}]),
          "o-e": PAID(D(3), "Eve", [L("XF-01", "葡萄冰", 1)], [{"amt": -20, "why": "没零钱找", "kind": "diff", "date": D(3)}]),
          "o-z": {"status": "reserved", "date": D(1), "at": D(1) + "T03:00:00Z", "customer": "Zed", "payment": None, "delivery_fee": 0, "note": "", "lines": [L("XF-11", "猕猴桃菠萝", 2, 70)]}},
      "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {},
      "meta": {"series": {"puffs": {"Ali": "9K", "Bar Pro": "10K"}}, "backfill": {"done": True}}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = dict(V1["meta"], schema={"version": 2})
EXPOSE = "\nwindow.__GM = { S, orderTotal, custBal };\n})();"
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
ids = lambda pg: set(pg.evaluate("window.__GM.S.orders.map((x) => x.id)"))
order = lambda pg, oid: pg.evaluate("(id) => window.__GM.S.orders.find((o) => o.id === id)", oid)
cbal = lambda pg, name: pg.evaluate("(n) => window.__GM.custBal(n).amt", name)
otot = lambda pg, oid: pg.evaluate("(id) => window.__GM.orderTotal(window.__GM.S.orders.find((o) => o.id === id))", oid)
txt = lambda pg, sel: pg.evaluate("(s) => { const e = document.querySelector(s); return e && !e.hidden ? e.innerText.replace(/\\s+/g, ' ').trim() : ''; }", sel)
clip = lambda pg: pg.evaluate("navigator.clipboard.readText()")
def save(pg):
    pg.wait_for_timeout(250); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(500)
def new_form(pg, resv):
    go(pg, "finance"); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0")
    if resv: pg.check("#f-resv")
def add(pg, k, name, qty):
    if k: pg.click("#f-addline"); pg.wait_for_selector(f"#f-skuq-{k}")
    pg.fill(f"#f-skuq-{k}", name); pg.press(f"#f-skuq-{k}", "Enter"); pg.fill(f"#f-qty-{k}", str(qty)); pg.dispatch_event(f"#f-qty-{k}", "input"); pg.wait_for_timeout(120)
def cust(pg, name): pg.click("#f-cust"); pg.locator("#f-cust").press_sequentially(name); pg.wait_for_timeout(250)
def card(pg, oid): return pg.evaluate("(id) => { const b = document.querySelector('[data-settle=\"' + id + '\"]'); return b ? b.closest('details').querySelector('summary').innerText.replace(/\\s+/g, ' ') : ''; }", oid)
def copy_cust(pg, oid):
    go(pg, "reserve"); pg.evaluate("navigator.clipboard.writeText('')")
    c = pg.locator("#resv details.rv", has=pg.locator(f'[data-copy-cust="{oid}"]'))
    c.locator("summary").click(); pg.wait_for_timeout(150); c.locator("[data-copy-cust]").click(); pg.wait_for_timeout(400)
    t = clip(pg); c.locator("summary").click(); return t
def edit_resv(pg, oid):
    go(pg, "reserve"); pg.evaluate("(id) => document.querySelector('[data-settle=\"' + id + '\"]').closest('details').querySelector('[data-edit-order]').click()", oid)
    pg.wait_for_selector("#sheet #f-skuq-0"); pg.wait_for_timeout(300)
CJK = re.compile(r"[　-〿㐀-鿿＀-￯]")

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + "; try { sessionStorage.setItem('fb-inv-mode', 'stock'); } catch (e) {}")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded >= 10 && window.__GM.S.orders.length >= 3", timeout=15000)
        pg.wait_for_selector("#sb-cols .sb-col", timeout=15000); pg.wait_for_timeout(500)

        # ① 库存一览的复制
        check("库存一览：Ali、Bar Pro 标题右边各有一个「复制」", pg.locator('#sb-cols [data-sbcp="Ali"]').count() == 1 and pg.locator('#sb-cols [data-sbcp="Bar Pro"]').count() == 1)
        pg.evaluate("navigator.clipboard.writeText('')"); pg.click('#sb-cols [data-sbcp="Ali"]'); pg.wait_for_timeout(300)
        t = clip(pg)
        check("复制 Ali：「Ali 9K」+ 每个口味几根 + 合计，没货的（Peach Ice）不列", t == "Ali 9K\nGrape Ice ×6\nMango Ice ×9\nTotal: 15", "\n" + t)
        check("复制出来没有中文", not CJK.search(t), t)
        check("提示复制了几个口味几根", "2 个口味、15 根" in txt(pg, "#toast"), txt(pg, "#toast"))
        check("点「复制」不会打开编辑口味", not pg.is_visible("#sheet"))
        pg.evaluate("navigator.clipboard.writeText('')"); pg.click('#sb-cols [data-sbcp="Bar Pro"]'); pg.wait_for_timeout(300)
        t = clip(pg)
        check("复制 Bar Pro：被预定占满的 Kiwi Pineapple 不列（数字跟库存一览一样，是能卖的）", t == "Bar Pro 10K\nFruity Skittles ×3\nTotal: 3", "\n" + t)

        # ③ 优惠：整单总价旁边并排；照单价算减掉优惠，配送费照收
        before = ids(pg)
        new_form(pg, True); add(pg, 0, "Grape Ice", 2); add(pg, 1, "Mango Ice", 1)
        row = pg.evaluate("() => { const a = document.getElementById('f-lumpon').closest('.addrow'); return a ? a.innerText.replace(/\\s+/g, ' ') : ''; }")
        check("加一行那排：「按整单总价」「优惠」并排", "按整单总价" in row and "优惠" in row, row)
        pg.fill("#f-fee", "20"); pg.dispatch_event("#f-fee", "input")
        pg.check("#f-discon"); pg.wait_for_timeout(150)
        check("点「优惠」：出现优惠 $ 框，单价照样能填", pg.is_visible("#f-disc") and not pg.is_disabled("#f-price-0"))
        pg.fill("#f-disc", "15"); pg.dispatch_event("#f-disc", "input"); pg.wait_for_timeout(150)
        check("合计 = $180 − 15 + 配送费 20 = $185，写明怎么算的", txt(pg, "#f-total") == "$185 货 $180 − 优惠 $15 + 配送费 $20", txt(pg, "#f-total"))
        pg.check("#f-lumpon"); pg.wait_for_timeout(150)
        check("再点「按整单总价」：优惠自动取消，单价不用填", not pg.is_checked("#f-discon") and not pg.is_visible("#f-disc") and pg.is_disabled("#f-price-0"))
        pg.check("#f-discon"); pg.wait_for_timeout(150)
        check("点回「优惠」：整单总价取消，刚才的优惠还在", not pg.is_checked("#f-lumpon") and pg.input_value("#f-disc") == "15" and txt(pg, "#f-total").startswith("$185"), txt(pg, "#f-total"))
        pos = pg.evaluate("() => { const all = [...document.querySelectorAll('#sheet-form *')]; const i = (id) => all.indexOf(document.getElementById(id)); return [i('f-lumpon'), i('f-disc'), i('f-cust')]; }")
        check("优惠的框紧跟在「优惠」下面（客户名字上面）", pos[0] < pos[1] < pos[2], pos)
        cust(pg, "Cara"); save(pg)
        r1 = (sorted(ids(pg) - before) or [""])[0]; o = order(pg, r1) or {}
        check("存了：lump_total $165（货款 − 优惠）、disc 15、记下填的单价", o.get("lump_total") == 165 and o.get("disc") == 15 and o.get("disc_list") == [60, 60], {k: o.get(k) for k in ("lump_total", "disc", "disc_list")})
        check("这单合计 $185（跟整单总价一样算）", otot(pg, r1) == 185, otot(pg, r1))
        check("每行单价摊开后加起来 = $165", round(sum(l["qty"] * l["unit_price"] for l in o.get("lines", [])), 2) == 165, o.get("lines"))
        go(pg, "reserve")
        check("预定卡片：写「优惠 $15」、金额 $185", "优惠 $15" in card(pg, r1) and "$185" in card(pg, r1), card(pg, r1))
        t = copy_cust(pg, r1)
        check("复制给客人：「Total: $185 (incl. $20 delivery, $15 off)」", "Total: $185 (incl. $20 delivery, $15 off)" in t, t)
        edit_resv(pg, r1)
        check("编辑：「优惠」亮着、$15，单价还原成填的 $60", pg.is_checked("#f-discon") and pg.input_value("#f-disc") == "15" and pg.input_value("#f-price-0") == "60" and pg.input_value("#f-price-1") == "60", (pg.input_value("#f-disc"), pg.input_value("#f-price-0")))
        check("编辑：合计照旧 $185", txt(pg, "#f-total").startswith("$185"), txt(pg, "#f-total"))
        pg.fill("#f-disc", "20"); pg.dispatch_event("#f-disc", "input"); save(pg)
        o = order(pg, r1)
        check("改成优惠 $20：lump_total 160、disc 20、合计 $180", o.get("lump_total") == 160 and o.get("disc") == 20 and otot(pg, r1) == 180, (o.get("lump_total"), o.get("disc")))
        edit_resv(pg, r1); pg.check("#f-lumpon"); pg.fill("#f-lump", "150"); pg.dispatch_event("#f-lump", "input"); save(pg)
        o = order(pg, r1)
        check("改用整单总价 $150：优惠的记录去掉", o.get("lump_total") == 150 and o.get("disc") is None and o.get("disc_list") is None, {k: o.get(k) for k in ("lump_total", "disc", "disc_list")})
        check("卡片不再写优惠", "优惠" not in card(pg, r1), card(pg, r1))
        new_form(pg, False); add(pg, 0, "Mango Ice", 2); pg.check("#f-discon"); pg.fill("#f-disc", "10"); pg.dispatch_event("#f-disc", "input")
        pg.click('#f-paychips label:has(input[value="现金"])'); before = ids(pg); save(pg)
        s1 = (sorted(ids(pg) - before) or [""])[0]
        check("记一笔卖出也能用优惠：合计 $110、已卖出", otot(pg, s1) == 110 and (order(pg, s1) or {}).get("status") == "paid", otot(pg, s1))
        new_form(pg, True); add(pg, 0, "Mango Ice", 1); pg.check("#f-discon"); pg.fill("#f-disc", "70"); pg.dispatch_event("#f-disc", "input"); pg.click("#sheet-save"); pg.wait_for_timeout(300)
        check("优惠比货款还多：不让存", pg.is_visible("#sheet") and "还多" in txt(pg, "#sheet-err"), txt(pg, "#sheet-err"))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)

        # ② 少给 / 多给：记预定时就提醒，这单就能处理
        before = ids(pg)
        new_form(pg, True); add(pg, 0, "Grape Ice", 1); cust(pg, "Amy")
        b = txt(pg, "#f-balold")
        check("记预定写了 Amy：马上提醒「上次多给了你 $10」", "Amy 上次多给了你 $10" in b, b)
        pos = pg.evaluate("() => { const all = [...document.querySelectorAll('#sheet-form *')]; const i = (el) => all.indexOf(el); return { cust: i(document.getElementById('f-cust')), bal: i(document.getElementById('f-balold')), meet: i(document.getElementById('f-meet')), tot: i(document.getElementById('f-total')) }; }")
        check("提醒就在名字下面（交货那块上面）", pos["cust"] < pos["bal"] < pos["meet"], pos)
        check("预定上也能勾「这单少收 $10 抵掉」（不再只写结算时再提醒）", pg.locator("#f-baltake").count() == 1 and "这单少收 $10 抵掉" in b and "结算的时候" not in b, b)
        pg.check("#f-baltake"); pg.wait_for_timeout(150)
        check("勾了：合计下面写「到时候收 $50（合计 $60 − 上次多给的 $10）」", txt(pg, "#f-baltot") == "到时候收 $50（合计 $60 − 上次多给的 $10）", txt(pg, "#f-baltot"))
        save(pg)
        ra = (sorted(ids(pg) - before) or [""])[0]; o = order(pg, ra) or {}
        check("存在预定上：这单抵掉 $10（back +10）", [(e["kind"], e["amt"]) for e in o.get("bal") or []] == [("back", 10)], o.get("bal"))
        check("预定还没结算：Amy 还是多给了 $10（结算了才两清）", cbal(pg, "Amy") == -10, cbal(pg, "Amy"))
        go(pg, "reserve")
        check("预定卡片：「上次多给 $10 · 这单抵掉，收 $50」", "上次多给 $10 · 这单抵掉，收 $50" in card(pg, ra), card(pg, ra))
        t = copy_cust(pg, ra)
        check("复制给客人：「Total: $50 ($10 credit from last time)」", "Total: $50 ($10 credit from last time)" in t, t)
        new_form(pg, True); add(pg, 0, "Mango Ice", 1); cust(pg, "Amy")
        b = txt(pg, "#f-balold")
        check("Amy 再记一单预定：写明已经说好在上一单抵掉，不能再勾一次", "已经说好在" in b and "抵掉" in b and pg.locator("#f-baltake").count() == 0, b)
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        edit_resv(pg, ra)
        check("编辑这单预定：「这单少收 $10 抵掉」照样勾着", pg.is_checked("#f-baltake") and txt(pg, "#f-baltot").startswith("到时候收 $50"), txt(pg, "#f-baltot"))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        go(pg, "reserve"); pg.evaluate("(id) => document.querySelector('[data-settle=\"' + id + '\"]').click()", ra); pg.wait_for_timeout(600)
        check("结算：先弹出选付款那页，抵掉照样勾着、实际收 $50", pg.is_visible("#f-baltake") and pg.is_checked("#f-baltake") and txt(pg, "#f-baltot").startswith("这次实际收 $50"), txt(pg, "#f-baltot"))
        pg.click('#sheet label.chip:has(input[value="现金"])'); save(pg)
        check("结算后：Amy 两清", (order(pg, ra) or {}).get("status") == "paid" and cbal(pg, "Amy") == 0, (order(pg, ra) or {}).get("bal"))

        # 少给的：这单一起收回来；别的单先收了 → 结算时不再收
        before = ids(pg)
        new_form(pg, True); add(pg, 0, "Grape Ice", 1); cust(pg, "Ben")
        check("Ben：「上次少给你 $5」+「这单一起收回来（多收 $5）」", "Ben 上次少给你 $5" in txt(pg, "#f-balold") and "这单一起收回来（多收 $5）" in txt(pg, "#f-balold"), txt(pg, "#f-balold"))
        pg.check("#f-baltake"); save(pg)
        rb = (sorted(ids(pg) - before) or [""])[0]
        t = copy_cust(pg, rb)
        check("复制给客人：「Total: $65 (incl. $5 owed from last time)」", "Total: $65 (incl. $5 owed from last time)" in t, t)
        new_form(pg, False); add(pg, 0, "Mango Ice", 1); pg.click('#f-paychips label:has(input[value="现金"])'); cust(pg, "Ben")
        check("Ben 先来买了一单（记卖出）：写明已经说好在预定里收回，不重复收", "已经说好在" in txt(pg, "#f-balold") and pg.locator("#f-baltake").count() == 0, txt(pg, "#f-balold"))
        pg.click("#sheet-close"); pg.wait_for_timeout(250)
        go(pg, "reserve"); pg.evaluate("(id) => document.querySelector('[data-settle=\"' + id + '\"]').click()", rb); pg.wait_for_timeout(600)
        check("Ben 的预定结算：先弹出来、收回 $5 勾着、实际收 $65", pg.is_checked("#f-baltake") and txt(pg, "#f-baltot").startswith("这次实际收 $65"), txt(pg, "#f-baltot"))
        pg.click('#sheet label.chip:has(input[value="现金"])'); save(pg)
        check("结算后：Ben 两清、这单记收回 $5", cbal(pg, "Ben") == 0 and [(e["kind"], e["amt"]) for e in (order(pg, rb) or {}).get("bal") or []] == [("back", -5)], (cbal(pg, "Ben"), (order(pg, rb) or {}).get("bal")))

        # 预定上说好抵掉，结算前在客户页点了「不追了」→ 结算时不再抵（不会凭空多出一笔欠款）
        before = ids(pg)
        new_form(pg, True); add(pg, 0, "Grape Ice", 1); cust(pg, "Eve"); pg.check("#f-baltake"); save(pg)
        re_ = (sorted(ids(pg) - before) or [""])[0]
        go(pg, "customers"); pg.fill("#cq", "eve"); pg.wait_for_timeout(300); pg.click("#c-list [data-cu]"); pg.wait_for_timeout(300)
        pg.click("[data-cu-waive]"); pg.wait_for_timeout(200); pg.click("[data-cu-waive]"); pg.wait_for_timeout(500)
        check("客户页「不追了」：Eve 清掉", cbal(pg, "Eve") == 0, cbal(pg, "Eve"))
        if pg.is_visible("#sheet"): pg.click("#sheet-close"); pg.wait_for_timeout(250)
        go(pg, "reserve")
        check("Eve 的预定卡片不再写抵掉", "抵掉" not in card(pg, re_), card(pg, re_))
        pg.evaluate("(id) => document.querySelector('[data-settle=\"' + id + '\"]').click()", re_); pg.wait_for_timeout(600)
        check("Eve 结算：还是先弹出来（预定上记过抵掉），这时不用抵了、收 $60", pg.is_visible("#sheet") and pg.locator("#f-baltake").count() == 0, txt(pg, "#f-balold"))
        pg.click('#sheet label.chip:has(input[value="现金"])'); save(pg)
        check("结算后：这单没有抵掉的记录、Eve 照样两清（没有凭空欠 $20）", not [e for e in (order(pg, re_) or {}).get("bal") or [] if e["kind"] == "back"] and cbal(pg, "Eve") == 0, ((order(pg, re_) or {}).get("bal"), cbal(pg, "Eve")))

        check("没有页面报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
