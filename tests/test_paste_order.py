"""粘贴客人的清单一次下单（2026-12-02 Bowen：客人要很多口味、把清单发过来，要一键粘贴批量下单）
库存页「下单」搜索框旁边「粘贴清单」→ 粘贴（夹聊天、价钱、and、没写系列都行）→ 认出的按系列列出来：剩几根 / 差几根找合伙人拿、
没写根数、猜的系列（一点换成别的系列）、没认出的（一点选是哪个）、每行 − / ＋ → 「记预定」/「直接下单」= 换掉购物车、打开平常的记单表。
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_paste_order.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, ser, v, n, p: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": p, "cost_aud": 30, "status": "在售"}
ITEMS = {"A1": IT("A1", "Bar Pro", "Grape Ice", "葡萄冰", 70), "A2": IT("A2", "Bar Pro", "Peach Ice", "蜜桃冰", 70), "A3": IT("A3", "Bar Pro", "Blueberry Ice", "蓝莓冰", 70),
         "B1": IT("B1", "Ali", "Grape Ice", "葡萄冰", 60), "B2": IT("B2", "Ali", "Banana Buzz", "香蕉", 60), "B3": IT("B3", "Ali", "Mango Magic", "芒果", 60),
         "C1": IT("C1", "Storm", "Mango Magic", "芒果", 90), "C2": IT("C2", "Storm", "Fresh Mint", "薄荷", 90)}
STOCK = {"A1": 3, "A2": 5, "A3": 0, "B1": 0, "B2": 4, "B3": 2, "C1": 3, "C2": 6}
V1 = {"items": ITEMS, "movements": {"in-" + k: {"type": "in", "sku": k, "name": ITEMS[k]["name"], "qty": q, "date": TODAY, "at": TODAY + "T01:00:00Z", "note": "进货", "cost": 30 * q} for k, q in STOCK.items() if q},
      "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, cart: () => cart };\n})();"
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
TEXT = "Hi mate can I get\nbar pro grape ice x2\npeach ice and fresh mint x1\nali banana buzz x3 $60\nmango magic 2\nblueberry ice\nthanks 🙏"
ROWS = """[...document.querySelectorAll('#f-psres .ps-r')].map(r => ({ k: +r.dataset.psk, name: r.querySelector('.ps-n b').textContent, ser: r.closest('.ps-g').querySelector('.ps-gh span').textContent,
  q: +r.querySelector('input').value, tags: r.querySelector('.ps-tags').textContent }))"""
def paste(pg, text):
    pg.click("#qo-paste"); pg.wait_for_selector("#f-ps", timeout=3000)
    pg.fill("#f-ps", text); pg.wait_for_timeout(450)
def row(rows, ser, name): return next((r for r in rows if r["ser"] == ser and r["name"] == name), None)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + "; try { localStorage.setItem('mk-qo-tab', 'Bar Pro'); if (!sessionStorage.getItem('mk-cart-v1')) sessionStorage.setItem('mk-cart-v1', JSON.stringify({ C2: 1 })); } catch (e) {}")
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url else r.fallback())
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
        print("== " + mode)
        pg.goto(URL + "#inventory"); pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(400)
        check("库存页「下单」搜索框旁边有「粘贴清单」", pg.is_visible("#qo-paste"))
        check("（购物车里先有 1 根 Fresh Mint）", pg.evaluate("window.__GM.cart()") == {"C2": 1})
        paste(pg, TEXT)
        rows = pg.evaluate(ROWS)
        g = row(rows, "Bar Pro", "Grape Ice"); pe = row(rows, "Bar Pro", "Peach Ice"); fm = row(rows, "Storm", "Fresh Mint"); bb = row(rows, "Ali", "Banana Buzz")
        check("写了系列的认对：Bar Pro Grape Ice ×2、Ali Banana Buzz ×3（$60 不当根数）", g and g["q"] == 2 and bb and bb["q"] == 3, rows)
        check("聊天的话（Hi mate / thanks）、表情不当口味", not any("mate" in r["tags"].lower() and r["name"] == "" for r in rows) and len(rows) == 5, [r["name"] for r in rows])
        check("「and」连着的两种分开：Peach Ice ×1（没写根数按 1，标出来）、Fresh Mint ×1", pe and pe["q"] == 1 and "没写根数" in pe["tags"] and fm and fm["q"] == 1, rows)
        bl = row(rows, "Bar Pro", "Blueberry Ice")
        check("只有一个系列有这款（Bar Pro 蓝莓冰）、没货：写「没货 · 差 1 根找合伙人拿」", bl and "差 1 根找合伙人拿" in bl["tags"], bl)
        unk = pg.evaluate("[...document.querySelectorAll('#f-psres .ps-u')].map(u => ({ raw: u.querySelector('.ps-raw').textContent, alts: [...u.querySelectorAll('[data-psu]')].map(b => b.textContent) }))")
        check("Mango Magic 两个系列都有货（Ali 2、Storm 3）→ 不猜，列出来让你点，根数带着", len(unk) == 1 and "mango magic" in unk[0]["raw"].lower() and len(unk[0]["alts"]) == 2 and all("×2" in a for a in unk[0]["alts"]), unk)
        summ = pg.inner_text("#f-psres .ps-sum")
        check("上面一行：认出几种 · 几根 · 多少钱 · 几根找合伙人拿 · 几段没认出", "5 种" in summ and "8 根" in summ and "1 根找合伙人拿" in summ and "1 段没认出" in summ, summ)
        # 点候选：Storm Mango Magic ×2
        pg.click('#f-psres [data-psu="0"]:has-text("Storm")'); pg.wait_for_timeout(150)
        rows = pg.evaluate(ROWS)
        check("点一下候选：Storm Mango Magic ×2 加进来，「没认出」没了", row(rows, "Storm", "Mango Magic") and row(rows, "Storm", "Mango Magic")["q"] == 2 and not pg.query_selector("#f-psres .ps-u"), rows)
        # 加减
        k = row(rows, "Bar Pro", "Grape Ice")["k"]
        pg.click(f'#f-psres [data-for="f-psq-{k}"][data-rstep="1"]'); pg.wait_for_timeout(120)
        g = row(pg.evaluate(ROWS), "Bar Pro", "Grape Ice")
        check("＋ 一下：Grape Ice 2 → 3（剩 3，还够）", g and g["q"] == 3 and "剩 3" in g["tags"], g)
        k = row(pg.evaluate(ROWS), "Bar Pro", "Blueberry Ice")["k"]
        pg.click(f'#f-psres [data-for="f-psq-{k}"][data-rstep="-1"]'); pg.wait_for_timeout(120)
        check("− 到 0：这一行拿掉", not row(pg.evaluate(ROWS), "Bar Pro", "Blueberry Ice"))
        # 记预定 → 平常的记单表
        pg.click("#sheet-save"); pg.wait_for_timeout(500)
        title = pg.inner_text("#sheet-title")
        cart = pg.evaluate("window.__GM.cart()")
        check("「记预定」：购物车换成这份清单（原来的 1 根 Fresh Mint 换掉）", cart == {"A1": 3, "A2": 1, "C2": 1, "B2": 3, "C1": 2}, cart)
        check("…打开平常的记单表、勾着「只是预定」", pg.is_visible("#f-resv") and pg.is_checked("#f-resv"), title)
        pg.fill("#f-cust", "Tom"); pg.wait_for_timeout(150); pg.click("#sheet-save")
        try: pg.wait_for_selector("#sheet", state="hidden", timeout=3000)
        except Exception: pass
        pg.wait_for_timeout(500)
        o = next((o for o in pg.evaluate("window.__GM.S.orders") if o.get("customer") == "Tom"), None)
        got = sorted((l["sku"], l["qty"]) for l in (o or {}).get("lines", []))
        check("存好的预定：5 种口味、根数一样", o and o.get("status") == "reserved" and got == sorted([("A1", 3), ("A2", 1), ("C2", 1), ("B2", 3), ("C1", 2)]), (o and o.get("status"), got))
        check("存完购物车清空", pg.evaluate("Object.keys(window.__GM.cart()).length") == 0)
        # 直接下单
        paste(pg, "ali banana buzz x1\nstorm fresh mint 2")
        pg.click("#ps-sale"); pg.wait_for_timeout(500)
        check("「直接下单」：打开记单表、没勾预定", pg.is_visible("#f-resv") and not pg.is_checked("#f-resv") and pg.evaluate("window.__GM.cart()") == {"B2": 1, "C2": 2}, pg.evaluate("window.__GM.cart()"))
        pg.click("#sheet-close"); pg.wait_for_timeout(200)
        check("取消记单表：购物车留着（还能接着用格子改）", pg.evaluate("window.__GM.cart()") == {"B2": 1, "C2": 2} and pg.is_visible("#cartbar"))
        # 没认出任何东西
        paste(pg, "can you do 3 for $150?")
        pg.click("#sheet-save"); pg.wait_for_timeout(300)
        check("什么都没认出时点「记预定」：提示，不关", pg.is_visible("#sheet-err") and "还没有认出" in pg.inner_text("#sheet-err"), pg.inner_text("#sheet-err") if pg.is_visible("#sheet-err") else "")
        check("页面没有报错", not errs, errs[:2])
        ctx.close()
    br.close()
print(f"{sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
