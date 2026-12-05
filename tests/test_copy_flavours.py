"""库存页「复制口味」：带售价，价钱从低到高（2026-11-15）
- 一个系列都是一个价 → 写在标题右边「【Ali】$60」；同系列有不同价 → 每行后面写价钱
- 系列按最低价排；系列里按价钱、再按名字；没填售价的排最后、不写价
- 只列现在能卖的（库存减预定 > 0）
- 名字看不出是什么水果的：香型里填了 fruits 就写在名字后面的括号里；编辑香型能填、能清空
用编出来的小数据，GitHub 上也跑。运行：python3 tests/test_copy_flavours.py"""
import os, sys, json, datetime, functools, http.server, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
D = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date() - datetime.timedelta(days=2)).isoformat()
ITEMS = [  # sku, 系列, 英文名, 售价, 库存
    ("XF-01", "Bar Pro", "Grape Ice", 70, 3), ("XF-02", "Bar Pro", "Banana Buzz", 70, 1), ("XF-03", "Bar Pro", "Peach Ice", 70, 0),
    ("XF-04", "Ali", "Lemon Tea", 60, 2), ("XF-05", "Ali", "Cool Mint", 60, 5), ("XF-10", "Ali", "FTP", 60, 1),
    ("XF-06", "Star", "Mango", 110, 1), ("XF-07", "Star", "Apple", 95, 2), ("XF-08", "Star", "Kiwi", None, 1),
    ("XF-09", "One", "Cherry", 90, 2), ("XF-11", "One", "Grape Ice", 90, 1),
    ("XF-12", "Ali Plus", "Grape Ice", 70, 2),  # 2026-12-01：阿里浓香版 $70，要紧跟 Ali，排在同价的 Bar Pro 前面
]
SEED = {"items": {}, "movements": {}, "expenses": {}, "orders": {}, "settlements": {}, "transfers": {}, "purchases": {}, "customers": {}, "followups": {}, "meta": {"backfill": {"done": True}}}
for sku, sr, en, price, q in ITEMS:
    SEED["items"][sku] = {"sku": sku, "series": sr, "variant": en, "name": en, "price_aud": price, "cost_aud": 30, "status": "在售"}
    if q: SEED["movements"]["b-0-" + sku] = {"type": "in", "sku": sku, "name": en, "qty": q, "cost": 30 * q, "date": D, "at": D + "T01:00:00Z", "note": "进货"}
# One 系列的 Cherry 2 根都被预定了 → 不能卖，不列
SEED["items"]["XF-10"]["fruits"] = "Blackberry Dragon Fruit"
SEED["orders"]["o-r"] = {"status": "reserved", "date": D, "at": D + "T02:00:00Z", "lines": [{"sku": "XF-09", "name": "Cherry", "qty": 2, "unit_price": 90}], "delivery_fee": 0, "note": "", "payment": ""}
# 2026-11-30：One 系列在复制的文字里叫【IGET ONE】
WANT = "【Ali】$60\nCool Mint\nFTP (Blackberry Dragon Fruit)\nLemon Tea\n\n【Ali Plus】$70\nGrape Ice\n\n【Bar Pro】$70\nBanana Buzz\nGrape Ice\n\n【IGET ONE】$90\nGrape Ice\n\n【Star】\nApple $95\nMango $110\nKiwi"

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("\n" + str(extra)) if extra and not ok else ""))

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN")
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
    ctx.add_init_script("window.__SEED = " + json.dumps(SEED, ensure_ascii=False) + ";")
    pg = ctx.new_page(); pg.on("pageerror", lambda e: (print("   页面报错：", e), results.append(False)))
    pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
    pg.route("**/firebase-auth-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.route("**/firebase-firestore-compat.js", lambda r: r.fulfill(body="", content_type="text/javascript"))
    pg.goto(origin + "/index.html"); pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(600)
    # 2026-12-01 13:27：点一下「复制口味」就复制（v47 要点两下）；格式在 设置 →「复制口味的格式」设一次
    pg.click("#inv-copy"); pg.wait_for_timeout(500)
    check("点一下就复制，不弹出东西", pg.locator("#sheet:not([hidden])").count() == 0)
    txt = pg.evaluate("navigator.clipboard.readText()")
    check("复制出来的文字：带售价、价钱从低到高、只列能卖的", txt == WANT, "实际：\n" + txt + "\n应该：\n" + WANT)
    check("提示复制了几个口味（10 个）", "10 个" in pg.inner_text("#toast"), pg.inner_text("#toast"))
    def edit(sku, val):
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(200); pg.evaluate("location.hash = '#inventory'"); pg.wait_for_timeout(300)
        pg.evaluate(f"""() => document.querySelector('#items [data-act="edit"][data-sku="{sku}"]').click()"""); pg.wait_for_selector("#f-fruits", timeout=4000)
        pg.fill("#f-fruits", val); pg.click("#sheet-save"); pg.wait_for_selector("#sheet", state="hidden", timeout=4000); pg.wait_for_timeout(400)
    def copied():
        pg.evaluate("document.querySelectorAll('.toast').forEach((t) => t.hidden = true)"); pg.click("#inv-copy"); pg.wait_for_timeout(400); return pg.evaluate("navigator.clipboard.readText()")
    edit("XF-06", "（Mango Lime）")
    check("编辑香型填「里面是什么水果」（带括号也行）→ 复制出来写在括号里", "Mango (Mango Lime) $110" in copied(), copied())
    edit("XF-10", "")
    t2 = copied()
    check("清空 → 只写名字", "\nFTP\n" in t2 and "Dragon" not in t2, t2)
    # 格式：设置页「复制口味的格式」→ 改了下面马上看到复制出来的样子 → 保存（存 meta/copyfmt）→ 以后点一下「复制口味」就照这个
    pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(400)
    check("设置页有「复制口味的格式」，写着现在的格式", "One 叫 IGET ONE" in pg.inner_text("#cf-sum") and "价钱" in pg.inner_text("#cf-sum"), pg.inner_text("#cf-sum"))
    pg.click("#cf-edit"); pg.wait_for_selector("#sheet #cf-prev", timeout=4000); pg.wait_for_timeout(200)
    check("打开格式：下面是现在复制出来的样子", pg.inner_text("#cf-prev") == t2, pg.inner_text("#cf-prev"))
    pg.uncheck("#cf-price"); pg.fill("#cf-head", "Hi! Flavours today:"); pg.fill("#cf-foot", "DM me"); pg.fill('[data-cfa="Ali"]', "ALI"); pg.wait_for_timeout(200)
    t3 = pg.inner_text("#cf-prev")
    check("改格式：不写价钱、开头结尾、Ali 叫 ALI → 样子马上变", t3.startswith("Hi! Flavours today:\n\n【ALI】\nCool Mint") and t3.endswith("\n\nDM me") and "$" not in t3 and "【IGET ONE】" in t3, t3)
    pg.click("#sheet-save"); pg.wait_for_timeout(600)
    fm = pg.evaluate("window.__dump ? window.__dump('meta').copyfmt : null")
    check("保存：格式记下来（meta/copyfmt）", bool(fm) and fm.get("price") is False and fm.get("head") == "Hi! Flavours today:" and fm.get("alias", {}).get("Ali") == "ALI" and fm.get("alias", {}).get("One") == "IGET ONE", fm)
    check("设置页那一行跟着变", "开头「Hi! Flavours today:」" in pg.inner_text("#cf-sum") and "Ali 叫 ALI" in pg.inner_text("#cf-sum"), pg.inner_text("#cf-sum"))
    pg.evaluate("location.hash = '#inventory'"); pg.wait_for_timeout(300)
    check("以后点一下「复制口味」就照这个格式", copied() == t3)
    pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300); pg.click("#cf-edit"); pg.wait_for_selector("#sheet #cf-prev", timeout=4000)
    pg.uncheck("#cf-series"); pg.wait_for_timeout(150)
    check("不要【系列】标题：只列口味", "【" not in pg.inner_text("#cf-prev") and "Cool Mint" in pg.inner_text("#cf-prev"), pg.inner_text("#cf-prev"))
    pg.check("#cf-series"); pg.wait_for_timeout(150)
    # 结尾写两行（12-06 Bowen：最后放自取地点 + 配送说明，以前结尾是单行框，回车按不出来）：照真人那样在框里打字、按回车
    pg.click("#cf-foot"); pg.keyboard.press("ControlOrMeta+a"); pg.keyboard.press("Delete")
    pg.keyboard.type("📍Pickup in Suburb"); pg.keyboard.press("Enter"); pg.keyboard.type("🚗Delivery starts at 3 sticks with extra fee"); pg.wait_for_timeout(200)
    FOOT = "📍Pickup in Suburb\n🚗Delivery starts at 3 sticks with extra fee"
    check("结尾按回车能换行，弹出页没被回车提交", pg.is_visible("#sheet") and pg.input_value("#cf-foot") == FOOT, pg.input_value("#cf-foot"))
    t4 = pg.inner_text("#cf-prev")
    check("下面的样子：最后两行，各占一行", t4.endswith("\n\n" + FOOT), t4[-120:])
    pg.click("#sheet-save"); pg.wait_for_timeout(600)
    fm = pg.evaluate("window.__dump ? window.__dump('meta').copyfmt : null")
    check("保存：两行原样存下（meta/copyfmt.foot 带换行）", bool(fm) and fm.get("foot") == FOOT, fm and fm.get("foot"))
    check("设置页那一行把两行写成一行", "结尾「📍Pickup in Suburb / 🚗Delivery starts at 3 sticks with extra fee」" in pg.inner_text("#cf-sum"), pg.inner_text("#cf-sum"))
    pg.evaluate("location.hash = '#inventory'"); pg.wait_for_timeout(300)
    t5 = copied()
    check("点「复制口味」：最后是这两行", t5.endswith("\n\n" + FOOT) and t5 == t4, t5[-120:])
    pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300); pg.click("#cf-edit"); pg.wait_for_selector("#sheet #cf-prev", timeout=4000)
    check("再打开格式：两行还在（不会被并成一行）", pg.input_value("#cf-foot") == FOOT, pg.input_value("#cf-foot"))
    pg.fill("#cf-head", "Hi!\nFlavours today:"); pg.wait_for_timeout(150)
    check("开头也能写两行", pg.inner_text("#cf-prev").startswith("Hi!\nFlavours today:\n\n【ALI】"), pg.inner_text("#cf-prev")[:80])
    pg.click("#sheet-close")
    br.close()

print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
