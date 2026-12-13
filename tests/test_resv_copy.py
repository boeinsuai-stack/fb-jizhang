"""预定「复制给客人」：这一单会拿到什么（2026-12-07 Bowen：已经记好的预定里一键复制给客人会拿到什么东西的清单）
- 英文；口味按系列分组，系列叫法 / 括号说明 / 系列先后照「复制口味的格式」；总价（配送写含多少配送费）、付过写 Paid、交货日期时间、
  地点（地点库里那段话；配送写 Delivery to 区）。不写成本、合伙人、备注、谁记的
- 点一下就复制（不弹出东西）
- 格式能改（2026-12-08）：设置 →「复制给客人的格式」，模板里 {名字}{口味}{总价}{已付}{时间}{配送}{地点}，这一单没有的那一行整行不要，没写名字时称呼去掉
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_resv_copy.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TD = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()
D, MEET = (TD - datetime.timedelta(days=1)).isoformat(), (TD + datetime.timedelta(days=2))
EN = MEET.strftime("%a ") + str(MEET.day) + MEET.strftime(" %b")
IT = lambda sku, ser, v, n, p, fr="": {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": p, "cost_aud": 30, "status": "在售", "fruits": fr}
def resv(cust, lines, **k):
    return dict({"status": "reserved", "date": D, "at": D + "T02:00:00Z", "customer": cust, "lines": lines, "delivery_fee": 0, "note": "合伙人甲那里拿，成本 30", "payment": None, "created_by": "u-test", "meet_date": MEET.isoformat()}, **k)
L = lambda sku, n, q, p: {"sku": sku, "name": n, "qty": q, "unit_price": p}
V1 = {"items": {"XF-01": IT("XF-01", "Bar Pro", "Grape Ice", "葡萄冰", 70), "XF-02": IT("XF-02", "Ali", "Cool Mint", "薄荷", 60), "XF-03": IT("XF-03", "One", "Cherry", "樱桃", 90, "Cherry, Cola"),
                "XF-04": IT("XF-04", "Bar Pro", "Peach Ice", "蜜桃冰", 70)},
      "movements": {f"in-{k}": {"type": "in", "sku": k, "name": k, "qty": 20, "cost": 600, "date": D, "at": D + "T01:00:00Z", "note": "进货"} for k in ("XF-01", "XF-02", "XF-03", "XF-04")},
      "orders": {"o-1": resv("Sam Lee", [L("XF-03", "樱桃", 1, 90), L("XF-01", "葡萄冰", 2, 70), L("XF-02", "薄荷", 1, 60), L("XF-01", "葡萄冰", 1, 70)], meet_time="16:45", place="IGA"),
                 "o-2": resv("", [L("XF-04", "蜜桃冰", 3, 70)], delivery_fee=10, suburb="Como", payment="PayID", meet_date=None),
                 # 口味行最多、但没选地点 / 没付 / 不是配送的一单（v63：以前预览挑它，最后一行「📍 {地点}…」整行不出来，模板里多出来的东西看不到）
                 "o-4": resv("Ann Wu", [L("XF-04", "蜜桃冰", 1, 70)] * 5, at=D + "T03:00:00Z"),
                 # 没约好几点、写了他说的时间段（预定表「还没定」那栏，call_win）：v63 复制给客人也写出来
                 "o-5": resv("Bea", [L("XF-02", "薄荷", 1, 60)], call_win="-18:00"), "o-6": resv("Cal", [L("XF-02", "薄荷", 1, 60)], call_win="15:00-16:30"),
                 "o-7": resv("Dot", [L("XF-02", "薄荷", 1, 60)], call_win="10:30-"), "o-8": resv("Eli", [L("XF-02", "薄荷", 1, 60)], call_win="11:00-13:00")},
      "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
META = {"places": {"list": [{"name": "IGA", "text": "45 George Street, Kensington WA\n\nJust park in the IGA Express car park."}], "at": D + "T00:00:00Z"},
        "copyfmt": {"head": "📦In Stock:", "foot": "📍Pickup in Kensington", "series": True, "price": True, "fruits": True, "cn": False, "alias": {"One": "IGET One"}, "order": ["Ali", "Bar Pro", "One"], "at": D + "T00:00:00Z"}}
WANT1 = "Hi Sam! Here's your order:\n\n【Ali】\nCool Mint ×1\n【Bar Pro】\nGrape Ice ×3\n【IGET One】\nCherry (Cherry, Cola) ×1\n\n💰 Total: $360\n📅 " + EN + ", 4:45pm\n📍 45 George Street, Kensington WA\n\nJust park in the IGA Express car park."
WANT2 = "Here's your order:\n\n【Bar Pro】\nPeach Ice ×3\n\n💰 Total: $220 (incl. $10 delivery)\n✅ Paid\n🚗 Delivery to Como"
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
V1["meta"] = dict(META, backfill={"done": True}); V2["meta"] = dict(META, schema={"version": 2}, backfill={"done": True})
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(PUB)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
results = []
def check(name, ok, extra=""):
    results.append(ok); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#reserve"); pg.wait_for_selector("#resv details.rv", timeout=15000); pg.wait_for_timeout(800)
        def copy(oid):
            pg.evaluate("navigator.clipboard.writeText('')")
            card = pg.locator("#resv details.rv", has=pg.locator(f'[data-copy-cust="{oid}"]'))
            card.locator("summary").click(); pg.wait_for_timeout(150)
            card.locator("[data-copy-cust]").click(); pg.wait_for_timeout(400)
            return pg.evaluate("navigator.clipboard.readText()")
        t1 = copy("o-1")
        check("点「复制给客人」一下就复制，不弹出东西", pg.locator("#sheet:not([hidden])").count() == 0 and "Sam Lee" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        check("Sam：按复制口味的系列顺序分组、One 叫 IGET One、括号说明、同口味两行合成 ×3、总价、4:45pm、地点那段话", t1 == WANT1, "\n" + t1 + "\n--- 应该 ---\n" + WANT1)
        check("不写成本、合伙人、备注、中文名", "30" not in t1.replace("$360", "") and "合伙人" not in t1 and "葡萄" not in t1, t1)
        tw = {k: next((x for x in copy(k).splitlines() if x.startswith("📅")), "") for k in ("o-5", "o-6", "o-7", "o-8")}
        check("只写了几点之前：「📅 日子, before 6pm」", tw["o-5"] == "📅 " + EN + ", before 6pm", tw)
        check("几点到几点：「📅 日子, 3–4:30pm」", tw["o-6"] == "📅 " + EN + ", 3–4:30pm", tw)
        check("几点以后：「📅 日子, after 10:30am」", tw["o-7"] == "📅 " + EN + ", after 10:30am", tw)
        check("跨中午：「📅 日子, 11am–1pm」", tw["o-8"] == "📅 " + EN + ", 11am–1pm", tw)
        t2 = copy("o-2")
        check("没写名字、配送、付过、没定日子：没有 Hi、含配送费、Paid、Delivery to Como", t2 == WANT2, "\n" + t2 + "\n--- 应该 ---\n" + WANT2)
        # 2026-12-08：格式能改（设置 →「复制给客人的格式」）：模板里 {名字}{口味}{总价}{已付}{时间}{配送}{地点}；这一单没有的那一行整行不要
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(400)
        check("设置页有「复制给客人的格式」，现在是默认", "默认格式" in pg.inner_text("#ct-sum"), pg.inner_text("#ct-sum"))
        pg.click("#ct-edit"); pg.wait_for_selector("#sheet #ct-tpl", timeout=4000); pg.wait_for_timeout(200)
        prev0 = pg.inner_text("#ct-prev")
        check("打开：模板是默认的，下面拿一单真的预定预览", "{口味}" in pg.input_value("#ct-tpl") and prev0.startswith("Hi Sam! Here's your order:"), prev0[:80])
        pg.fill("#ct-tpl", "Hey {名字} 👋 order confirmed:\n{口味}\nTotal {总价} {已付}\nSee you ")
        pg.evaluate("(() => { const t = document.getElementById('ct-tpl'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
        pg.click('#sheet [data-ins="{时间}"]'); pg.wait_for_timeout(150)
        check("点 {时间} 插在光标那里", pg.input_value("#ct-tpl").endswith("See you {时间}"), pg.input_value("#ct-tpl")[-30:])
        check("预览跟着变", pg.inner_text("#ct-prev").startswith("Hey Sam 👋 order confirmed:\n【Ali】"), pg.inner_text("#ct-prev")[:60])
        pg.click("#sheet-save"); pg.wait_for_timeout(600)
        check("保存：设置页写「自己改过的格式」", "自己改过" in pg.inner_text("#ct-sum"), pg.inner_text("#ct-sum"))
        pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(500)
        t3 = copy("o-1")
        W3 = "Hey Sam 👋 order confirmed:\n【Ali】\nCool Mint ×1\n【Bar Pro】\nGrape Ice ×3\n【IGET One】\nCherry (Cherry, Col) ×1\nTotal $360 \nSee you " + EN + ", 4:45pm"
        check("以后复制照新格式（没付钱：{已付} 空着，那一行还有总价所以留着）", t3 == W3.replace("Col)", "Cola)"), "\n" + t3)
        t4 = copy("o-2")
        W4 = "order confirmed:\n【Bar Pro】\nPeach Ice ×3\nTotal $220 (incl. $10 delivery) Paid"
        check("没写名字：「Hey {名字} 👋」称呼去掉；没定日子：「See you {时间}」整行不要", t4 == W4, "\n" + t4)
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300); pg.click("#ct-edit"); pg.wait_for_selector("#sheet #ct-tpl", timeout=4000)
        pg.click("#ct-reset"); pg.wait_for_timeout(100); pg.click("#sheet-save"); pg.wait_for_timeout(600)
        pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(500)
        check("恢复默认 → 跟原来一样", copy("o-1") == WANT1 and "默认格式" in pg.evaluate("document.getElementById('ct-sum').textContent"))
        # 2026-12-09 Bowen：「地址不填就有 bug」——他 09:24 存的模板最后一行成了「📍 {地点}{名字}{名字}」（点 {名字} 插到了最后），
        # 以前一行里只要 {名字} 有值整行就留着 → 配送、没选地点的单复制出来「📍 SamSam」。现在 {名字} 不算数
        BOWEN = " Here's your order:\n\n{口味}\n\n💰 Total: {总价}\n✅ {已付}\n📅 {时间}\n🚗 {配送}\n📍 {地点}{名字}{名字}"
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300); pg.click("#ct-edit"); pg.wait_for_selector("#sheet #ct-tpl", timeout=4000)
        pg.fill("#ct-tpl", BOWEN); pg.click("#sheet-save"); pg.wait_for_timeout(600)
        pg.evaluate("location.hash = '#reserve'"); pg.wait_for_timeout(500)
        pg.evaluate("(o) => window.__remoteWrite(o[0], 'o-3', o[1])", ["v2_orders" if mode == "新结构" else "orders", resv("Tom Ng", [L("XF-02", "薄荷", 1, 60)], delivery_fee=10) | ({"picks": []} if mode == "新结构" else {})]); pg.wait_for_timeout(700)
        t5 = copy("o-3")
        check("Bowen 的模板、配送没填地址：没有「📍 名字名字」那行", "📍" not in t5 and "Tom" not in t5 and t5.rstrip().endswith("🚗 Delivery"), "\n" + t5)
        # 插入按钮：一次都没点过模板框 → 不乱插（以前插到最后），提示先点位置；点到开头再插 → 插在开头
        pg.evaluate("location.hash = '#settings'"); pg.wait_for_timeout(300); pg.click("#ct-edit"); pg.wait_for_selector("#sheet #ct-tpl", timeout=4000)
        pv = pg.inner_text("#ct-prev")
        # 12-13 Bowen：「最底下莫名其妙出现客人名字」= 选了地点的单复制出来最后是「…car park.SamSam」；预览以前挑口味最多的 Ann（没选地点），这行不出来、看不到
        check("预览挑填得最全的一单（选了地点的 Sam）：Bowen 模板最后多出来的「SamSam」在预览里看得到", pv.rstrip().endswith("car park.SamSam"), "\n" + pv[-80:])
        pg.click("#ct-reset"); pg.wait_for_timeout(100); before = pg.input_value("#ct-tpl")
        pg.click('#sheet [data-ins="{名字}"]'); pg.wait_for_timeout(150)
        check("没点过模板框就点 {名字}：不插，提示先点位置", pg.input_value("#ct-tpl") == before and "先在模板里点一下" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        pg.click("#ct-tpl"); pg.keyboard.press("Control+Home"); pg.click('#sheet [data-ins="{时间}"]'); pg.wait_for_timeout(150)
        check("点到开头再点 {时间}：插在开头，模板框还在编辑", pg.input_value("#ct-tpl").startswith("{时间}Hi {名字}!") and pg.evaluate("document.activeElement.id") == "ct-tpl", pg.input_value("#ct-tpl")[:30])
        pg.click('#sheet [data-ins="{地点}"]'); pg.wait_for_timeout(150)
        check("接着再点 {地点}：接在刚才插的后面（不跑到最后）", pg.input_value("#ct-tpl").startswith("{时间}{地点}Hi"), pg.input_value("#ct-tpl")[:30])
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
        check("没有报错", not errs, errs[:3])
        ctx.close()
    br.close()
srv.shutdown()
print(f"{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
