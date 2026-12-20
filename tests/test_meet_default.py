"""记预定的时间、地点默认值（2026-12-20 Bowen：一写老客人的名字就冒出一个默认时间，不要；老客人的地址可以带上次交易的；时间取现在的整数）
- 写了客人名字：地点自动选他上次交易的那个（他的单里按日期、记单时间最新、写了地点的），没有才用客户资料里的「一般在哪见面」；换成新客人自动选的取消；自己点过地点就不动
- 时间不带：客户资料里的「几点方便联系」不再填进「从几点 / 到几点」；存预定也不再把这单的联系时间记进客户资料；预定卡片这单没写联系时间就不写
- 编辑已有的预定：打开时不动它原来的地点
- 空的时间框手指点开先填下一个整点（14:49 → 15:00）；「到几点」= 从几点 + 1 小时；已经填了的不动；只按下去（滚页面 = pointercancel）、键盘跳进去不填
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_meet_default.py"""
import os, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
PERTH = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(PERTH).date().isoformat()
DD = lambda n: (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=n)).isoformat()
AT = lambda hh, mm: datetime.datetime.fromisoformat(TODAY + "T%02d:%02d:20" % (hh, mm)).replace(tzinfo=PERTH)
IT = lambda sku, ser, v, n, c: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 60, "cost_aud": c, "status": "在售"}
LN = [{"sku": "XF-01", "name": "香蕉", "qty": 1, "unit_price": 30}]
def PAID(who, d, place=None, at="01:00"):
    o = {"status": "paid", "date": DD(d), "at": DD(d) + "T" + at + ":00Z", "customer": who, "payment": "现金", "delivery_fee": 0, "lines": LN}
    if place: o["place"] = place
    return o
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Banana Buzz", "香蕉", 30)},
      "movements": {"in-1": {"type": "in", "sku": "XF-01", "name": "香蕉", "qty": 40, "date": DD(-9), "at": DD(-9) + "T00:30:00Z", "note": "进货", "cost": 1000}},
      "orders": {
          # Amy：资料里地点 Coles、联系时间 13:06 以后（上次预定自动记进去的那种）；上次交易在 IGA
          "o-a1": PAID("Amy", -6, "Coles"), "o-a2": PAID("Amy", -3, "IGA"), "o-a3": PAID("Amy", -1),  # 最近一单没写地点（直接卖的）→ 照样算 IGA
          # Bob：同一天两单，后记的在 Coles
          "o-b1": PAID("Bob", -2, "IGA", "01:00"), "o-b2": PAID("Bob", -2, "Coles", "05:00"),
          # Cat：从没写过地点，资料里有
          "o-c1": PAID("Cat", -4),
          # Dan：一单还没地点的预定（配送），资料里有地点
          "r-dan": {"status": "reserved", "date": DD(-1), "at": DD(-1) + "T02:00:00Z", "customer": "Dan", "payment": None, "delivery_fee": 10, "note": "", "lines": LN},
          "o-d1": PAID("Dan", -5, "IGA"),
      },
      "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "followups": {},
      "customers": {"c_amy": {"name": "Amy", "place": "Coles", "call": "13:06-"}, "c_cat": {"name": "Cat", "place": "Westfield", "call": "16:00-18:00"}, "c_dan": {"name": "Dan", "place": "IGA", "call": "-09:11"}}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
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
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))

go = lambda pg, h: (pg.evaluate(f"location.hash = '#{h}'"), pg.wait_for_timeout(300))
S = lambda pg, col: pg.evaluate(f"window.__GM.S.{col}")
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(450)
def close(pg): pg.click("#sheet-close"); pg.wait_for_timeout(250)
def resv(pg, who=None):
    go(pg, "finance"); pg.click("#fin-sale"); pg.wait_for_selector("#f-skuq-0"); pg.check("#f-resv")
    pg.fill("#f-skuq-0", "香蕉"); pg.press("#f-skuq-0", "Enter"); pg.fill("#f-qty-0", "1")
    if who is not None: typ(pg, who)
def typ(pg, who):
    pg.fill("#f-cust", ""); pg.locator("#f-cust").press_sequentially(who); pg.dispatch_event("#f-cust", "change"); pg.wait_for_timeout(200)
placed = lambda pg: pg.evaluate("(document.querySelector('input[name=f-plr]:checked') || {}).value || ''")
val = lambda pg, i: pg.input_value(i)
cust = lambda pg, n: next((c for c in S(pg, "customers") if c.get("name") == n), {})
def tap(pg, sel): pg.click(sel); pg.wait_for_timeout(80)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", has_touch=True)
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        pg = ctx.new_page(); pg.set_default_timeout(8000); pg.on("pageerror", lambda e: (print("   页面报错：", e), results.append(False)))
        pg.clock.set_fixed_time(AT(14, 49))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL); pg.wait_for_function("window.__GM && window.__GM.S.loaded", timeout=15000); pg.wait_for_timeout(500)
        print("== " + mode)

        # 打开就空着
        resv(pg)
        check("一打开：没写名字，几点 / 从几点 / 到几点 都空着、没选地点", (val(pg, "#f-mtime"), val(pg, "#f-cfrom"), val(pg, "#f-cto"), placed(pg)) == ("", "", "", ""))
        typ(pg, "Amy")
        check("写老客人 Amy：时间还是空的（以前填资料里的 13:06）", (val(pg, "#f-mtime"), val(pg, "#f-cfrom"), val(pg, "#f-cto")) == ("", "", ""), (val(pg, "#f-cfrom"), val(pg, "#f-cto")))
        check("Amy 地点 = 上次交易的 IGA（资料里写的是 Coles；最近一单没写地点不算）", placed(pg) == "IGA", placed(pg))
        typ(pg, "Zoe")
        check("改成新客人 Zoe：自动选的地点取消", placed(pg) == "", placed(pg))
        typ(pg, "Bob")
        check("Bob 同一天两单：选后记的那单的 Coles", placed(pg) == "Coles", placed(pg))
        typ(pg, "Cat")
        check("Cat 从没在单上写过地点：用资料里的 Westfield；时间空着（资料里 16:00-18:00 不带）", placed(pg) == "Westfield" and val(pg, "#f-cfrom") == "" and val(pg, "#f-cto") == "", (placed(pg), val(pg, "#f-cfrom")))
        pg.click('#f-pl label:has(input[value="IGA"])'); typ(pg, "Amy"); typ(pg, "Zoe")
        check("自己点过地点：改名字也不动", placed(pg) == "IGA", placed(pg))

        # 空时间框：手指点开先填整点
        pg.evaluate("document.getElementById('f-cfrom').focus()"); pg.wait_for_timeout(120)
        check("键盘「下一项」跳进「从几点」：照旧空着", val(pg, "#f-cfrom") == "", val(pg, "#f-cfrom"))
        pg.evaluate("""(() => { const t = document.getElementById('f-cto'), o = { bubbles: true, pointerType: 'touch' };
          t.dispatchEvent(new PointerEvent('pointerdown', o)); t.dispatchEvent(new PointerEvent('pointercancel', o)); })()""")
        check("手指按在「到几点」上滑页面（pointercancel）：不填", val(pg, "#f-cto") == "", val(pg, "#f-cto"))
        tap(pg, "#f-cfrom")
        check("14:49 点「从几点」→ 15:00", val(pg, "#f-cfrom") == "15:00", val(pg, "#f-cfrom"))
        tap(pg, "#f-cto")
        check("再点「到几点」→ 从几点 + 1 小时 = 16:00", val(pg, "#f-cto") == "16:00", val(pg, "#f-cto"))
        pg.fill("#f-cto", "18:30"); tap(pg, "#f-cto")
        check("已经填了的再点不动", val(pg, "#f-cto") == "18:30", val(pg, "#f-cto"))
        pg.fill("#f-cfrom", ""); pg.fill("#f-cto", "12:00"); tap(pg, "#f-cfrom")
        check("只写了「到几点」12:00，点「从几点」→ 11:00", val(pg, "#f-cfrom") == "11:00", val(pg, "#f-cfrom"))
        pg.click('#f-mmode [data-mm="set"]'); pg.wait_for_timeout(100)
        check("点「约好了」：几点见空着、不自己弹", val(pg, "#f-mtime") == "")
        tap(pg, "#f-mtime")
        check("点「几点见」→ 15:00", val(pg, "#f-mtime") == "15:00", val(pg, "#f-mtime"))
        pg.clock.set_fixed_time(AT(16, 0)); pg.fill("#f-mtime", ""); tap(pg, "#f-mtime")
        check("正好 16:00 点 → 16:00", val(pg, "#f-mtime") == "16:00", val(pg, "#f-mtime"))
        pg.clock.set_fixed_time(AT(23, 40)); pg.fill("#f-mtime", ""); tap(pg, "#f-mtime")
        check("23:40 点 → 23:00（不会变成 24:00）", val(pg, "#f-mtime") == "23:00", val(pg, "#f-mtime"))
        pg.clock.set_fixed_time(AT(14, 49))
        close(pg)

        # 存预定：什么时间都没碰 → 不存时间；客户资料的联系时间不动
        resv(pg, "Amy"); save(pg)
        oa = next((o for o in S(pg, "orders") if o.get("customer") == "Amy" and o.get("status") == "reserved"), {})
        check("Amy 的预定：地点 IGA，没有几点、没有联系时间", oa.get("place") == "IGA" and not oa.get("meet_time") and not oa.get("call_win"), oa)
        check("Amy 的资料：联系时间还是原来的，地点还是 Coles", cust(pg, "Amy").get("call") == "13:06-" and cust(pg, "Amy").get("place") == "Coles", cust(pg, "Amy"))
        # 新客人写了联系时间：存在预定上，不记进客户资料
        resv(pg, "Ivy"); tap(pg, "#f-cfrom"); tap(pg, "#f-cto"); pg.click("#f-pladd"); pg.fill("#f-plnew", "Murdoch 站"); save(pg)
        oi = next((o for o in S(pg, "orders") if o.get("customer") == "Ivy"), {})
        check("Ivy 的预定存了 15:00-16:00", oi.get("call_win") == "15:00-16:00", oi)
        check("Ivy 打上了地点，但资料里没有联系时间", cust(pg, "Ivy").get("place") == "Murdoch 站" and not cust(pg, "Ivy").get("call"), cust(pg, "Ivy"))
        resv(pg, "Ivy")
        check("下次写 Ivy：地点带上 Murdoch 站，时间空着", placed(pg) == "Murdoch 站" and val(pg, "#f-cfrom") == "" and val(pg, "#f-cto") == "", (placed(pg), val(pg, "#f-cfrom")))
        close(pg)

        # 预定卡片
        go(pg, "reserve")
        card = lambda n: pg.locator("#resv details.rv").filter(has=pg.locator(f'b:text-is("{n}")')).first.inner_text()
        ca = card("Amy")
        check("Amy 的卡片：不写资料里的「下午 1:06 点以后」", "点以后" not in ca and "联系" not in ca, ca)
        check("Ivy 的卡片：写这单自己的「下午 3–4 点联系」", "下午 3–4 点联系" in card("Ivy"), card("Ivy"))
        cd = card("Dan")
        check("Dan 的卡片：没有资料里的「上午 9:11 点以前」", "点以前" not in cd, cd)

        # 编辑已有的预定：打开时不动原来的地点
        dn = pg.locator("#resv details.rv").filter(has=pg.locator('b:text-is("Dan")')).first
        dn.locator("summary").click(); pg.wait_for_timeout(150); dn.locator('[data-edit-order="r-dan"]').click(); pg.wait_for_selector("#f-meet")
        check("编辑 Dan 的预定（配送，没写地点）：打开时地点还是空的、时间空着", placed(pg) == "" and val(pg, "#f-cfrom") == "" and val(pg, "#f-cto") == "", (placed(pg), val(pg, "#f-cfrom"), val(pg, "#f-cto")))
        save(pg)
        od = next((o for o in S(pg, "orders") if o.get("id") == "r-dan"), {})
        check("存完 Dan 的预定：还是没有地点、没有联系时间", not od.get("place") and not od.get("call_win"), od)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
raise SystemExit(0 if all(results) else 1)
