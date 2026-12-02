"""客户改名字 + 记单时标重点客户（2026-12-02 Bowen）
1) 早期只记了名字开头（「ben」），重名的很多，要改回全名：客户资料最上面能改名字；列出这个人的每一单，不是同一个人的取消勾选（只改勾上的）；
   名字一样开头的全名一点就填上；新名字已经有这个人 → 合并（资料：那个人的优先，备注两边都留；要找的记录跟着走）。改名前后金额、单数一分不差。
2) 一开始就知道是重点客人：记预定 / 记卖出 / 编辑订单时客户名字下面就能勾「重点客户」，不用再去客户页找。
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_cust_rename.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
DD = lambda n: (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=n)).isoformat()
IT = lambda sku, ser, v, n: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": 30, "status": "在售"}
L = lambda sku, q: [{"sku": sku, "name": "香蕉" if sku == "XF-01" else "葡萄冰", "qty": q, "unit_price": 60}]
O = lambda d, who, sku, q, st="paid", **kw: dict({"status": st, "date": DD(d), "at": DD(d) + "T02:00:00Z", "customer": who, "lines": L(sku, q), "delivery_fee": 0, "payment": "现金", "note": ""}, **kw)
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Banana Buzz", "香蕉"), "XF-02": IT("XF-02", "Bar Pro", "Grape Ice", "葡萄冰")},
      "movements": {"m-in1": {"type": "in", "sku": "XF-01", "name": "香蕉", "qty": 40, "date": DD(-30), "at": DD(-30) + "T01:00:00Z", "cost": 1200, "note": "进货"},
                    "m-in2": {"type": "in", "sku": "XF-02", "name": "葡萄冰", "qty": 40, "date": DD(-30), "at": DD(-30) + "T01:00:00Z", "cost": 1200, "note": "进货"}},
      "orders": {"o-b1": O(-20, "ben", "XF-01", 1, place="Station"), "o-b2": O(-12, "ben", "XF-02", 2), "o-b3": O(-3, "Ben", "XF-01", 3),
                 "o-h1": O(-8, "Ben Carter", "XF-02", 1), "o-z": O(-5, "Zed", "XF-01", 10), "o-r": O(1, "Amy", "XF-01", 1, "reserved")},
      "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {},
      "customers": {"c_ben": {"name": "ben", "key": "ben", "type": "retail", "place": "Station", "note": "只收现金", "created_at": DD(-20) + "T00:00:00Z"},
                    "c_ben-20-carter": {"name": "Ben Carter", "key": "ben carter", "type": "retail", "place": "Library", "note": "很热情", "created_at": DD(-8) + "T00:00:00Z"}},
      "followups": {"f-ben": {"customer": "ben", "wants": [], "note": "要 Grape Ice", "date": DD(2), "done": False, "created_at": DD(-1) + "T00:00:00Z"}}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, customerBook, orderTotal };\n})();"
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
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(500)
def who(pg): return pg.evaluate("Object.fromEntries(window.__GM.S.orders.map(o => [o.id, o.customer || '']))")
def money(pg): return pg.evaluate("[window.__GM.S.orders.length, window.__GM.S.orders.reduce((a, o) => a + (window.__GM.orderTotal(o) || 0), 0), window.__GM.S.moves.length]")
def prof(pg, name): return pg.evaluate("(n) => window.__GM.S.customers.find(c => (c.name || '').toLowerCase() === n.toLowerCase()) || null", name)
def open_cust(pg, name):
    go(pg, "customers"); pg.fill("#cq", name); pg.wait_for_timeout(250)
    pg.click(f'#c-list .cx-c:has(b:text-is("{name}"))'); pg.wait_for_selector("[data-cu-edit]")
    pg.click("[data-cu-edit]"); pg.wait_for_selector("#f-cname")
def rows(pg): return pg.evaluate("[...document.querySelectorAll('#f-cren [data-ren]')].map(x => [x.dataset.ren, x.checked])")

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); pg.set_default_timeout(8000); pg.on("pageerror", lambda e: (print("   页面报错：", e), results.append(False)))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        print("== " + mode)
        pg.goto(URL + "#customers"); pg.wait_for_selector("#c-list .cx-c", timeout=15000); pg.wait_for_timeout(300)
        m0 = money(pg)
        # 0) 客户页「只写了名字的 N 个」：一个个改回全名用
        check("找客人下面：「只写了名字的 3 个 · 改成全名」（ben/Ben 算一个、Zed、Amy）", "只写了名字的 3 个" in pg.inner_text("#cx-short"), pg.inner_text("#cx-short"))
        pg.click("#cx-short"); pg.wait_for_timeout(200)
        lst = pg.evaluate("[...document.querySelectorAll('#c-list .cx-c b')].map(b => b.textContent)")
        check("点了只列只写了名字的（有单的），全名的 Ben Carter 不在里面", sorted(x.lower() for x in lst) == ["amy", "ben", "zed"], lst)

        # 1) ben（3 单，其中 o-b3 记成 Ben，大小写不同也是同一个名字）→ Ben Lowe，只改两单
        open_cust(pg, "ben")
        check("客户资料最上面有「名字」，写着现在的名字", pg.input_value("#f-cname").lower() == "ben")
        chips = pg.evaluate("[...document.querySelectorAll('[data-ren-pick]')].map(b => b.dataset.renPick)")
        check("下面列出名字一样开头的全名（Ben Carter），一点就能填", chips == ["Ben Carter"], chips)
        check("名字没改：不列单子", pg.is_hidden("#f-cren"))
        pg.fill("#f-cname", "Ben Lowe"); pg.wait_for_timeout(150)
        r = rows(pg)
        check("改了名字：列出他的 3 单，默认全勾", sorted(x[0] for x in r) == ["o-b1", "o-b2", "o-b3"] and all(x[1] for x in r), r)
        txt = pg.inner_text("#f-cren")
        check("每单写日期、口味、金额、地点，方便对着聊天记录认人", ("Banana Buzz" in txt or "香蕉" in txt) and "$" in txt and "Station" in txt, txt[:200])
        check("新名字没人用过：不提合并", "合并" not in txt, txt[:120])
        pg.uncheck('#f-cren [data-ren="o-b2"]'); pg.wait_for_timeout(80)
        save(pg)
        w = who(pg)
        check("只改勾上的两单：o-b1、o-b3 → Ben Lowe；o-b2 还是 ben", w["o-b1"] == "Ben Lowe" and w["o-b3"] == "Ben Lowe" and w["o-b2"] == "ben", w)
        check("只改了几单：资料留在 ben（备注、地点还在），没给 Ben Lowe 建资料", (prof(pg, "ben") or {}).get("note") == "只收现金" and prof(pg, "Ben Lowe") is None, [prof(pg, "ben"), prof(pg, "Ben Lowe")])
        check("只改了几单：要找的记录还是 ben", pg.evaluate("window.__GM.S.followups.find(f => f.id === 'f-ben').customer") == "ben")
        bk = pg.evaluate("window.__GM.customerBook().map(c => c.name + ':' + c.orders.length).sort()")
        check("客户页：Ben Lowe 2 单、ben 1 单", "Ben Lowe:2" in bk and "ben:1" in bk, bk)
        go(pg, "customers"); pg.fill("#cq", ""); pg.wait_for_timeout(250)
        check("筛选还开着：「还剩 3 个」（ben 还剩 1 单，所以还在）", "还剩 3 个" in pg.inner_text("#cx-short"), pg.inner_text("#cx-short"))

        # 2) 剩下的 ben（1 单）其实是 Ben Carter：点候选 → 合并
        open_cust(pg, "ben")
        pg.click('[data-ren-pick="Ben Carter"]'); pg.wait_for_timeout(150)
        check("点候选：名字填成 Ben Carter", pg.input_value("#f-cname") == "Ben Carter")
        txt = pg.inner_text("#f-cren")
        check("新名字已经有这个人：写「会合并成一个客户」和他有几单", "合并" in txt and "1 单" in txt, txt[:160])
        save(pg)
        w = who(pg); hp = prof(pg, "Ben Carter") or {}
        check("合并：o-b2 → Ben Carter；Ben Carter 现在 2 单", w["o-b2"] == "Ben Carter" and sum(1 for v in w.values() if v == "Ben Carter") == 2, w)
        check("合并：资料以 Ben Carter 的为准（地点 Library），备注两边都留", hp.get("place") == "Library" and "很热情" in (hp.get("note") or "") and "只收现金" in (hp.get("note") or ""), hp)
        check("合并：ben 的资料删掉了，不留空壳", prof(pg, "ben") is None, prof(pg, "ben"))
        check("全部改了：要找的记录跟着改成 Ben Carter", pg.evaluate("window.__GM.S.followups.find(f => f.id === 'f-ben').customer") == "Ben Carter")
        bk = pg.evaluate("window.__GM.customerBook().map(c => c.name).sort()")
        check("客户页没有 ben 了", not any(n.lower() == "ben" for n in bk), bk)
        go(pg, "customers"); pg.fill("#cq", ""); pg.wait_for_timeout(250)
        check("改成全名的自己从筛选里消失：还剩 2 个", "还剩 2 个" in pg.inner_text("#cx-short") and "ben" not in [x.lower() for x in pg.evaluate("[...document.querySelectorAll('#c-list .cx-c b')].map(b => b.textContent)")], pg.inner_text("#cx-short"))

        # 3) 名字不能空；勾都取消 → 提示
        open_cust(pg, "Zed")
        pg.fill("#f-cname", ""); pg.click("#sheet-save"); pg.wait_for_timeout(250)
        check("名字空着保存：提示，不改", "名字不能空" in pg.inner_text("#sheet-err") and who(pg)["o-z"] == "Zed")
        pg.fill("#f-cname", "Zed Lee"); pg.wait_for_timeout(120); pg.uncheck('#f-cren [data-ren="o-z"]'); pg.click("#sheet-save"); pg.wait_for_timeout(250)
        check("一单都不勾：提示勾一下，不改", "勾一下" in pg.inner_text("#sheet-err") and who(pg)["o-z"] == "Zed")
        pg.check('#f-cren [data-ren="o-z"]'); save(pg)
        check("改名不改钱：订单数、所有订单金额、库存流水数跟改之前一样", money(pg) == m0, [m0, money(pg)])

        # 4) 记预定时直接标重点客户
        go(pg, "finance"); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0"); pg.check("#f-resv"); pg.wait_for_timeout(100)
        pg.fill("#f-skuq-0", "香蕉"); pg.press("#f-skuq-0", "Enter")
        check("没写名字：不显示「重点客户」", pg.is_hidden("#f-ocvip-w"))
        pg.fill("#f-cust", "Kim"); pg.wait_for_timeout(120)
        check("写了名字（新客人）：「重点客户」出现在名字下面，没勾", pg.is_visible("#f-ocvip-w") and not pg.is_checked("#f-ocvip"))
        pg.check("#f-ocvip"); save(pg)
        kp = prof(pg, "Kim") or {}
        check("记预定时勾上：Kim 成了重点客户（客户资料 vip）", kp.get("vip") is True and pg.evaluate("window.__GM.customerBook().find(c => c.name === 'Kim').vip"), kp)
        check("（预定也记上了）", pg.evaluate("window.__GM.S.orders.some(o => o.customer === 'Kim' && o.status === 'reserved')"))
        # Zed Lee 一单 10 根 → 自动算重点：打名字就是勾着的；取消 → 写 vip false
        go(pg, "finance"); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0"); pg.check("#f-resv"); pg.wait_for_timeout(100)
        pg.fill("#f-skuq-0", "香蕉"); pg.press("#f-skuq-0", "Enter"); pg.fill("#f-cust", "Zed Lee"); pg.wait_for_timeout(150)
        check("老客人已经是重点（一次买过 10 根）：打名字就勾着", pg.is_checked("#f-ocvip"))
        pg.uncheck("#f-ocvip"); save(pg)
        check("取消勾：Zed Lee 不再是重点（vip false）", (prof(pg, "Zed Lee") or {}).get("vip") is False and not pg.evaluate("window.__GM.customerBook().find(c => c.name === 'Zed Lee').vip"), prof(pg, "Zed Lee"))
        # 不碰那个勾：不写资料
        n0 = pg.evaluate("window.__GM.S.customers.length")
        go(pg, "finance"); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0"); pg.fill("#f-skuq-0", "香蕉"); pg.press("#f-skuq-0", "Enter"); pg.fill("#f-cust", "Newbie"); pg.wait_for_timeout(100); save(pg)
        check("没点那个勾：不建客户资料（跟以前一样）", pg.evaluate("window.__GM.S.customers.length") == n0 and prof(pg, "Newbie") is None)
        # 结算表单（客人名字空着时才出现名字框）不放这个勾
        src = (PUB / "index.html").read_text(encoding="utf8")
        check("结算表单的名字框不放「重点客户」（那里保存不管客户资料）", src.count('custNameHtml(o, false)') == 2)
        ctx.close()
    br.close()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
