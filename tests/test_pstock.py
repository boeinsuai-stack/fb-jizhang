"""合伙人手上的货（v65，2026-12-22 Bowen：我手上卖完了、合伙人手上有的口味，复制口味照样列出来，客人下单就当场找他拿）
- 合伙人页「合伙人手上的货」：记 / 改（点口味 = 他有，知道几根就填；也能粘贴他发来的清单，写了几根 / 几盒的记上根数）；存 meta/pstock
- 复制口味：手上没货、他有的口味照样列（整个系列只有他有也列出这个系列）；停售的他有也列（v66：有货比停售优先）；提示写「其中 N 个是合伙人手上的」
- 库存一览每个系列的「复制」：他有的也列，知道几根写 ×N
- 快速下单：他有的跟有货的排在一起，格子写「X有 3」；下单缺货时默认找有这个口味的合伙人（不是最近一次找的那个）
- 他还有几根 = 记的 − 之后从他那拿的（随单拿、往来我拿他的）− 预定里要找他拿还没拿的
- 再打开时 Firebase 还没读到，复制口味照样带上（存在这台手机）；3 天以上没更新的标出来
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_pstock.py"""
import os, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
PERTH = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(PERTH).date().isoformat()
DD = lambda n: (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=n)).isoformat()
def IT(sku, ser, v, n, price=60, st="在售"): return {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": price, "cost_aud": 30, "status": st}
ITEMS = {"XF-01": IT("XF-01", "Bar Pro", "Banana Ice", "香蕉冰", 70), "XF-02": IT("XF-02", "Bar Pro", "Grape Ice", "葡萄冰", 70), "XF-03": IT("XF-03", "Bar Pro", "Mango Ice", "芒果冰", 70),
         "XF-04": IT("XF-04", "Bar Pro", "Kiwi Ice", "猕猴桃冰", 70, "停售"), "XF-11": IT("XF-11", "Ali", "Peach Ice", "桃子冰"), "XF-12": IT("XF-12", "Ali", "Lime Ice", "青柠冰")}
OLD_AT = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=4)).isoformat().replace("+00:00", "Z")
V1 = {"items": ITEMS,
      "movements": {"in-1": {"type": "in", "sku": "XF-01", "name": "香蕉冰", "qty": 5, "date": DD(-9), "at": DD(-9) + "T00:30:00Z", "note": "进货", "cost": 150}},
      # 最近一次找的是合伙人乙（defaultPartner 会带乙），合伙人甲在往来里出现过
      "orders": {"o-old": {"status": "paid", "date": DD(-2), "at": DD(-2) + "T03:00:00Z", "customer": "Zed", "payment": "现金", "delivery_fee": 0, "pick_from": "合伙人乙", "partner_settlement_id": "s-old",
                           "lines": [{"sku": "XF-12", "name": "青柠冰", "qty": 1, "unit_price": 60}]}},
      "transfers": {"t-old": {"partner": "合伙人甲", "date": DD(-5), "at": DD(-5) + "T01:00:00Z", "in": [], "out": [{"sku": "XF-01", "name": "香蕉冰", "qty": 1, "unit": 30}], "closed": True, "partner_settlement_id": "s-old"}},
      "movements_extra": None,
      "expenses": {}, "purchases": {}, "settlements": {"s-old": {"partner": "合伙人乙", "date": DD(-2), "at": DD(-2) + "T04:00:00Z", "amount": 0, "order_ids": ["o-old"], "transfer_ids": ["t-old"]}},
      "customers": {}, "followups": {}}
del V1["movements_extra"]
V1["movements"].update({"o-old-pick": {"type": "in", "sku": "XF-12", "name": "青柠冰", "qty": 1, "date": DD(-2), "at": DD(-2) + "T03:00:00Z", "order_id": "o-old", "batch_id": "o-old-pick", "cost": 30, "note": "合伙人拿货"},
                        "o-old-out": {"type": "out", "sku": "XF-12", "name": "青柠冰", "qty": 1, "date": DD(-2), "at": DD(-2) + "T03:00:00Z", "order_id": "o-old", "note": "卖出"},
                        "t-old-out-XF-01": {"type": "adjust", "sku": "XF-01", "name": "香蕉冰", "qty": -1, "date": DD(-5), "at": DD(-5) + "T01:00:00Z", "transfer_id": "t-old", "note": "合伙人拿走"}})
# 合伙人乙：4 天前记的，有青柠（不知道几根）、停售的猕猴桃
PSTOCK = {"list": [{"who": "合伙人乙", "at": OLD_AT, "have": {"XF-12": None, "XF-04": 5}}], "at": OLD_AT}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}, "pstock": PSTOCK}
EXPOSE = "\nwindow.__GM = { S, pStock, stockListText };\n})();"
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
S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=4000)
    except Exception: pass
    pg.wait_for_timeout(450)
def copy(pg, wait=400):
    go(pg, "inventory"); pg.evaluate("navigator.clipboard.writeText('(空)'); document.getElementById('toast').hidden = true"); pg.click("#inv-copy"); pg.wait_for_timeout(wait)
    return pg.evaluate("navigator.clipboard.readText()")
ps = lambda pg: pg.evaluate("(() => { const v = window.__GM.pStock(), o = {}; for (const [k, a] of Object.entries(v)) o[k] = a.map((x) => [x.who, x.n === Infinity ? 'inf' : x.n]); return o; })()")
tile = lambda pg, sku: pg.locator(f'#qo-tiles .tile:has([data-add="{sku}"])').first
def qo_tab(pg, sr): go(pg, "inventory"); pg.click(f'#qo-tabs [data-qt="{sr}"]'); pg.wait_for_timeout(150)
def newpage(ctx, slow=None):
    pg = ctx.new_page(); pg.set_default_timeout(8000); pg.on("pageerror", lambda e: (print("   页面报错：", e), results.append(False)))
    if slow: pg.add_init_script("window.__MOCK_SLOW = " + json.dumps(slow) + ";")
    pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
    pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
    for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000); pg.wait_for_timeout(400)
    return pg

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}, "pstock": PSTOCK})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        print("== " + mode)
        pg = newpage(ctx)

        # 只记了合伙人乙（青柠不知道几根、停售的猕猴桃）
        t = copy(pg)
        check("复制口味：手上的香蕉 + 合伙人乙有的青柠（Ali 整个系列只有他有，也列出来）", "Banana Ice" in t and "Lime Ice" in t and "【Ali】" in t, t)
        check("停售的猕猴桃他有也列（v66：停售只是因为自己没货）；他没有、我也没货的葡萄不列", "Kiwi Ice" in t and "Grape" not in t, t)
        check("提示写其中几个是合伙人手上的", "其中 2 个是合伙人手上的" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        go(pg, "partner")
        row = pg.inner_text("#ps-list")
        check("合伙人页：合伙人乙 手上有 2 种 · 你没货的 2 种会一起复制 · 4 天前（标出来）", "合伙人乙 手上有 2 种" in row and "你没货的 2 种会一起复制" in row and "4 天前" in row and pg.locator("#ps-list .ps-d.old").count() == 1 and "记得更新" in row, row)

        # 记合伙人甲：粘贴他发来的清单
        pg.click('#ps-list [data-ps-edit=""]'); pg.wait_for_selector("#f-pst")
        pg.click('#sheet [data-pname="合伙人甲"]'); pg.wait_for_timeout(100)
        pg.evaluate("document.querySelector('.ps-paste').open = true")
        pg.fill("#f-psp", "Grape Ice 3\nMango Ice\n桃子冰 2盒"); pg.wait_for_timeout(700)
        check("粘贴：认出 3 种，2 种写了根数", "认出 3 种" in pg.inner_text("#f-psr") and "2 种写了根数" in pg.inner_text("#f-psr"), pg.inner_text("#f-psr"))
        vals = pg.evaluate("Object.fromEntries([...document.querySelectorAll('#f-psl [data-psn]')].map((i) => [i.dataset.psn, i.value]))")
        check("下面列出来：葡萄冰 3、芒果冰（空着 = 不知道几根）、桃子冰 2 盒 = 20", vals == {"XF-02": "3", "XF-03": "", "XF-11": "20"}, vals)
        pg.click('#sheet [data-pss="Bar Pro"]'); pg.wait_for_timeout(100)
        check("口味格子：选了的写「他有 3」，没选的写你剩几根；停售的也列（能点）", "他有 3" in pg.locator('#f-pst .tile:has([data-pst="XF-02"])').inner_text() and "你剩 4" in pg.locator('#f-pst .tile:has([data-pst="XF-01"])').inner_text() and pg.locator('#f-pst [data-pst="XF-04"]').count() == 1)
        pg.click('#f-pst [data-pst="XF-01"]'); pg.wait_for_timeout(100); pg.click('#f-pst [data-pst="XF-01"]'); pg.wait_for_timeout(100)
        check("点一下记成他有，再点取消", pg.locator('#f-psl [data-psn="XF-01"]').count() == 0)
        save(pg)
        st = next((e for e in S(pg, "pstock") if e["who"] == "合伙人甲"), {})
        check("存进 meta/pstock：合伙人甲 葡萄 3、芒果 不知道几根、桃子 20；合伙人乙的还在", st.get("have") == {"XF-02": 3, "XF-03": None, "XF-11": 20} and any(e["who"] == "合伙人乙" for e in S(pg, "pstock")), S(pg, "pstock"))

        t = copy(pg)
        check("复制口味多了葡萄、芒果、桃子", all(x in t for x in ("Grape Ice", "Mango Ice", "Peach Ice", "Lime Ice", "Banana Ice", "Kiwi Ice")), t)
        check("提示：其中 5 个是合伙人手上的", "其中 5 个是合伙人手上的" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        sl = pg.evaluate("window.__GM.stockListText('Bar Pro').text")
        check("库存一览 Bar Pro 的复制：Banana ×4、Grape ×3、Kiwi ×5（停售、乙有 5）、Mango（不知道几根不写数）、Total 12", sl.split("\n") == ["Bar Pro", "Banana Ice ×4", "Grape Ice ×3", "Kiwi Ice ×5", "Mango Ice", "Total: 12"], sl)
        go(pg, "inventory"); pg.evaluate("document.querySelector('[data-im=\"stock\"]') && document.querySelector('[data-im=\"stock\"]').click()"); pg.wait_for_timeout(300)
        kw = pg.locator('#sb-cols li[data-sbe="XF-04"]')
        check("库存一览：停售的猕猴桃也列在零库存那几行，写「合伙人乙有 5」", kw.count() == 1 and "合伙人乙有 5" in kw.inner_text(), kw.count() and kw.inner_text())
        pg.click('#inv-seg [data-im="order"]'); pg.wait_for_timeout(200)

        # 快速下单
        qo_tab(pg, "Bar Pro")
        order = pg.evaluate("[...document.querySelectorAll('#qo-tiles > *')].map((x) => x.classList.contains('t-sec') ? '|' + x.innerText : x.querySelector('[data-add]').dataset.add)")
        check("快速下单：他有的（停售的也算）跟有货的排在一起（按复制口味的顺序），后面没有「停售」一段", order == ["XF-01", "XF-02", "XF-04", "XF-03"], order)
        check("停售的猕猴桃格子不是灰的，写「合伙人乙有 5」", "off" not in (tile(pg, "XF-04").get_attribute("class") or "") and "合伙人乙有 5" in tile(pg, "XF-04").inner_text(), (tile(pg, "XF-04").get_attribute("class"), tile(pg, "XF-04").inner_text()))
        check("葡萄冰格子写「合伙人甲有 3」，芒果写「合伙人甲有」", "合伙人甲有 3" in tile(pg, "XF-02").inner_text() and "合伙人甲有" in tile(pg, "XF-03").inner_text(), (tile(pg, "XF-02").inner_text(), tile(pg, "XF-03").inner_text()))

        # 卖 2 根葡萄冰：默认找合伙人甲（最近一次找的是合伙人乙）
        pg.click('#qo-tiles [data-add="XF-02"]'); pg.click('#qo-tiles [data-add="XF-02"]'); pg.wait_for_timeout(150)
        pg.click("#cb-go"); pg.wait_for_selector("#f-pfrom"); pg.wait_for_timeout(300)
        check("下单缺货：找谁拿默认合伙人甲（他有这个口味）", pg.input_value("#f-pfrom") == "合伙人甲", pg.input_value("#f-pfrom"))
        check("提示写「葡萄冰 ×2（合伙人甲有 3）」", "（合伙人甲有 3）" in pg.inner_text("#f-pickhint"), pg.inner_text("#f-pickhint"))
        pg.click('#f-paychips label:has(input[value="现金"])'); save(pg)
        pk = [m for m in S(pg, "moves") if m.get("sku") == "XF-02" and m.get("type") == "in" and m.get("order_id")]
        check("记成找合伙人甲拿了 2 根", len(pk) == 1 and pk[0].get("qty") == 2 and next(o for o in S(pg, "orders") if o["id"] == pk[0]["order_id"]).get("pick_from") == "合伙人甲", pk)
        check("合伙人甲的葡萄冰剩 1 根（3 − 拿了 2）", ps(pg).get("XF-02") == [["合伙人甲", 1]], ps(pg).get("XF-02"))
        qo_tab(pg, "Bar Pro")
        check("格子跟着变「合伙人甲有 1」", "合伙人甲有 1" in tile(pg, "XF-02").inner_text(), tile(pg, "XF-02").inner_text())

        # 预定 5 根桃子：还没拿，先从他那扣（20 → 15）
        qo_tab(pg, "Ali")
        for _ in range(5): pg.click('#qo-tiles [data-add="XF-11"]'); pg.wait_for_timeout(60)
        pg.click("#cb-resv"); pg.wait_for_selector("#f-pfrom"); pg.wait_for_timeout(300)
        check("预定桃子：找谁拿默认合伙人甲", pg.input_value("#f-pfrom") == "合伙人甲", pg.input_value("#f-pfrom"))
        save(pg)
        check("预定还没拿：合伙人甲的桃子 20 → 15", ps(pg).get("XF-11") == [["合伙人甲", 15]], ps(pg).get("XF-11"))

        # 我跟合伙人甲拿了 4 根桃子（往来）：他那边扣 4；预定现在手上有 4 根，只差 1 根找他拿 → 20 − 4 − 1 = 15
        go(pg, "partner"); pg.evaluate("document.getElementById('ptx-rec').open = true"); pg.click('#ptx-dir [data-pd="give"]'); pg.wait_for_timeout(200)
        pg.click('#ptx-tabs [data-pt-tab="Ali"]'); pg.wait_for_timeout(150)
        for _ in range(4): pg.click('#ptx-tiles [data-padd="XF-11"]'); pg.wait_for_timeout(60)
        pg.click("#cb-go"); pg.wait_for_selector("#f-xwho"); pg.fill("#f-xwho", "合伙人甲"); pg.dispatch_event("#f-xwho", "input"); save(pg)
        check("往来里拿了 4 根 + 预定还差 1 根：合伙人甲的桃子 = 20 − 4 − 1 = 15", ps(pg).get("XF-11") == [["合伙人甲", 15]], ps(pg).get("XF-11"))

        # 改合伙人甲：打开时是现在还剩的数；全部清掉 = 去掉他
        go(pg, "partner"); pg.click('#ps-list [data-ps-edit="合伙人甲"]'); pg.wait_for_selector("#f-psl")
        vals = pg.evaluate("Object.fromEntries([...document.querySelectorAll('#f-psl [data-psn]')].map((i) => [i.dataset.psn, i.value]))")
        check("改的时候是现在还剩的：葡萄 1、芒果 空着、桃子 15", vals == {"XF-02": "1", "XF-03": "", "XF-11": "15"}, vals)
        pg.fill('#f-psl [data-psn="XF-02"]', "0"); save(pg)
        check("填 0 = 他没了：葡萄冰不再记着", "XF-02" not in next(e for e in S(pg, "pstock") if e["who"] == "合伙人甲")["have"], S(pg, "pstock"))
        go(pg, "partner"); pg.click('#ps-list [data-ps-edit="合伙人甲"]'); pg.wait_for_selector("#f-psclr"); pg.click("#f-psclr"); pg.wait_for_timeout(100); save(pg)
        check("全部清掉：合伙人甲去掉，合伙人乙还在", [e["who"] for e in S(pg, "pstock")] == ["合伙人乙"], S(pg, "pstock"))
        t = copy(pg)
        check("清掉以后复制口味没有芒果了", "Mango" not in t and "Lime Ice" in t, t)
        pg.close()

        # 再打开，Firebase 读 meta/pstock 慢 4 秒：马上复制照样带上合伙人乙的青柠（这台手机存的）
        pg = newpage(ctx, {"meta/pstock": 4000})
        t = copy(pg)
        check("再打开、合伙人的货还没从 Firebase 读到：复制口味照样带青柠", "Lime Ice" in t, t)
        pg.close(); ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
raise SystemExit(0 if all(results) else 1)
