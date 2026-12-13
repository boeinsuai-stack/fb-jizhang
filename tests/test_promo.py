"""活动（2026-12-02 Bowen：要跟客户推销的话术编好，每次点一下复制；能放图片、一键发到 Facebook）
- 库存页标题右边「活动」→ 好几条，每条：标题、文字（全部自己写）、图片、在用 / 停了；「复制文字」「发图片（N 张）」「编辑」；点一张图 = 复制这张图
- 文字存 meta/promos（两台手机一样）；图片只存在这台手机（IndexedDB fb-promo），另一台手机写「N 张图在另一台手机上」
- 发图片 = 系统分享（iPhone 分享单 → Messenger）；Facebook 不让 App 直接替你发消息
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_promo.py"""
import os, sys, json, zlib, struct, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
IT = lambda sku, ser, v, n: {"sku": sku, "series": ser, "variant": v, "name": n, "price_aud": 90, "cost_aud": 30, "status": "在售"}
V1 = {"items": {"XF-01": IT("XF-01", "Storm", "Berry Bliss", "缤纷莓果")},
      "movements": {"m-in": {"type": "in", "sku": "XF-01", "name": "缤纷莓果", "qty": 10, "date": TODAY, "at": TODAY + "T01:00:00Z", "cost": 300, "note": "进货"}},
      "orders": {}, "expenses": {}, "purchases": {}, "settlements": {}, "transfers": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8")); V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
def png(w, h, rgb):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")
(tmp / "a.png").write_bytes(png(40, 30, (220, 40, 40))); (tmp / "b.png").write_bytes(png(30, 40, (40, 90, 220)))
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
    results.append(bool(ok)); print(("✅ " if ok else "❌ ") + name + (("  " + str(extra)) if extra and not ok else ""))
go = lambda pg, h: (pg.evaluate(f"location.hash = '#{h}'"), pg.wait_for_timeout(300))
def save(pg):
    pg.wait_for_timeout(200); pg.click("#sheet-save")
    pg.wait_for_selector("#sheet-title:text-is('通知')", timeout=4000); pg.wait_for_timeout(400)
promos = lambda pg: pg.evaluate("(window.__GM.S.promos && window.__GM.S.promos.list) || []")
idb_keys = lambda pg: pg.evaluate("""new Promise((res) => { const r = indexedDB.open('fb-promo', 1); r.onupgradeneeded = () => r.result.createObjectStore('img');
  r.onsuccess = () => { const t = r.result.transaction('img', 'readonly').objectStore('img').getAllKeys(); t.onsuccess = () => res(t.result); t.onerror = () => res(null); }; r.onerror = () => res(null); })""")
# 分享：浏览器里没有 iPhone 的分享单，换成记下来交给它的文件
SHARE_STUB = """window.__shared = []; window.__sharedText = []; navigator.canShare = (d) => !!(d && d.files && d.files.length); navigator.share = (d) => { window.__shared.push((d.files || []).map((f) => f.type + ':' + f.name)); window.__sharedText.push(d.text || null); return Promise.resolve(); };
window.__clipImg = []; window.__clipW = []; window.__clipMulti = true;
/* 记下每次写剪贴板：每一样里有哪些类型（文字记内容，图片记大小）。__clipMulti = false 时照电脑 Chrome：一次只认一样 */
navigator.clipboard.write = async (items) => { if (items.length > 1 && !window.__clipMulti) { window.__clipW.push('拒绝多样'); throw new DOMException('Support for multiple ClipboardItems is not implemented.', 'NotAllowedError'); }
  const rec = []; for (const it of items) { const r = []; for (const t of it.types) { const b = await it.getType(t); window.__clipImg.push(t + ':' + b.size); r.push(t === 'text/plain' ? t + ':' + (await b.text()) : t + ':' + b.size); } rec.push(r); } window.__clipW.push(rec); };
navigator.clipboard.read = async () => { const b = await (await fetch('/__nothing__').catch(() => null), Promise.resolve(window.__pasteBlob || null)); return b ? [{ types: [b.type], getType: async () => b }] : []; };"""

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode in ("旧结构", "新结构"):
        seed = V2 if mode == "新结构" else dict(V1, meta={"backfill": {"done": True}})
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script("window.__SEED = " + json.dumps(seed, ensure_ascii=False) + ";")
        ctx.add_init_script(SHARE_STUB)
        pg = ctx.new_page(); pg.set_default_timeout(8000); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        print("== " + mode)
        pg.goto(URL + "#inventory"); pg.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000); pg.wait_for_timeout(300)
        # 2026-12-05：标题右边的「活动」换成「介绍」，活动挪到 设置 →「活动（图片和话术）」#set-promo；v61（12-09）「介绍」也并进「复制口味」（test_guide）
        check("库存页标题右边没有「活动」「介绍」（活动在设置里，介绍并进复制口味）", pg.locator("#hd-guide").count() == 0 and pg.locator("#hd-promo").count() == 0 and pg.is_visible("#inv-copy"))
        hb = pg.evaluate("(() => { const r = document.querySelector('.hd-btns').getBoundingClientRect(); return [r.left, r.right, document.documentElement.scrollWidth]; })()")
        check("390 宽：标题右边几个按钮放得下，没有横向溢出", hb[1] <= 390 and hb[2] <= 390, hb)
        tops = {}
        for W in (375, 390, 393):
            pg.set_viewport_size({"width": W, "height": 844}); pg.wait_for_timeout(150); tops[W] = pg.evaluate("Math.round(document.getElementById('inv-copy').getBoundingClientRect().top)")
        print("   （375 宽：复制口味离顶 " + str(tops[375]) + "，字体不同的机器上可能掉到第二行）")
        check("390 / 393 宽（Bowen 这类 iPhone）按钮还跟标题在一行（页头不多一行）", tops[390] < 120 and tops[393] < 120, tops)
        go(pg, "reserve")
        check("别的页面不显示「复制口味」", pg.is_hidden("#inv-copy"))
        go(pg, "settings")
        pg.click("#set-promo"); pg.wait_for_selector("#pm-new")
        check("还没有通知（v63 活动改叫通知）：一句说明 +「＋ 新通知」", "还没有通知" in pg.inner_text("#sheet-form") and pg.inner_text("#pm-new") == "＋ 新通知")
        pg.click("#sheet-close"); pg.wait_for_timeout(250); go(pg, "customers")
        check("客户页最上面：还没有在用的通知 → 一行「📢 通知：…」，点了打开通知", "📢 通知" in pg.inner_text("#cx-note") and pg.locator("#cx-note [data-ntcopy]").count() == 0)
        pg.click("#cx-note [data-ntopen]"); pg.wait_for_selector("#pm-new")

        # 新活动：标题、文字、两张图
        pg.click("#pm-new"); pg.wait_for_selector("#pm-text")
        check("新活动：标题、文字、图片、在用", pg.is_visible("#pm-title") and pg.is_visible("#pm-text") and pg.is_checked("#pm-on"))
        TXT = "🔥 Storm $90 this week\nHot: Berry Bliss (Mixed Berries)\nBuy 3 get 1 free"
        pg.fill("#pm-title", "Storm 新品"); pg.fill("#pm-text", TXT)
        pg.set_input_files("#pm-file", [str(tmp / "a.png"), str(tmp / "b.png")])
        try: pg.wait_for_function("document.querySelectorAll('#pm-imgs .pm-img').length === 2", timeout=5000)  # 2026-12-08：全套一起跑时机器忙，固定等 600ms 偶尔不够
        except Exception: pass
        check("加了两张图：下面出两个小图", pg.locator("#pm-imgs .pm-img").count() == 2)
        pg.click('#pm-imgs [data-pmrm="1"]'); pg.wait_for_timeout(200)
        check("× 去掉一张：剩一张", pg.locator("#pm-imgs .pm-img").count() == 1)
        pg.evaluate("window.__pasteBlob = null")
        pg.click("#pm-paste"); pg.wait_for_timeout(300)
        check("剪贴板里没有图片：提示，不加", pg.locator("#pm-imgs .pm-img").count() == 1 and "没有图片" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        pg.evaluate("(async () => { const c = document.createElement('canvas'); c.width = 20; c.height = 20; c.getContext('2d').fillRect(0, 0, 20, 20); window.__pasteBlob = await new Promise((r) => c.toBlob(r, 'image/png')); })()"); pg.wait_for_timeout(200)
        pg.click("#pm-paste")
        try: pg.wait_for_function("document.querySelectorAll('#pm-imgs .pm-img').length === 2", timeout=5000)
        except Exception: pass
        check("「粘贴图片」：剪贴板里的图加进来", pg.locator("#pm-imgs .pm-img").count() == 2)
        save(pg)
        L = promos(pg)
        check("存好：一条活动，标题、文字、2 张图、在用", len(L) == 1 and L[0]["title"] == "Storm 新品" and L[0]["text"] == TXT and len(L[0]["imgs"]) == 2 and L[0]["on"] is True, L)
        keys = idb_keys(pg)
        check("图片存在这台手机（IndexedDB），不进云端记录", sorted(keys or []) == sorted(L[0]["imgs"]) and "data:" not in json.dumps(L) and len(json.dumps(L)) < 1000, [keys, len(json.dumps(L))])
        card = pg.inner_text("#sheet-form .pm-c")
        check("活动卡片：标题、整段文字、复制文字、发图片（2 张）、编辑", "Storm 新品" in card and "Buy 3 get 1 free" in card and "复制文字" in card and "发图片（2 张）" in card and "编辑" in card, card)
        pg.wait_for_timeout(300)
        check("小图画出来了（从这台手机读的）", pg.locator("#sheet-form .pm-img i.ok").count() == 2)

        # 客户页最上面：在用的通知一行 + 复制（有字有图 = 一起复制）
        pg.click("#sheet-close"); pg.wait_for_timeout(250); go(pg, "customers"); pg.wait_for_timeout(300)
        nt = pg.inner_text("#cx-note")
        check("客户页最上面：「📢 Storm 新品」+ 第一行字 +「复制」", "📢 Storm 新品" in nt and "Storm $90 this week" in nt and pg.locator("#cx-note [data-ntcopy]").count() == 1, nt)
        check("客户页：通知在「要找 / 等回复」上面", pg.evaluate("(() => { const a = document.getElementById('cx-note'), b = document.getElementById('cx-tabs'); return !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING); })()"))
        pg.evaluate("window.__clipW = []"); pg.click("#cx-note [data-ntcopy]")
        try: pg.wait_for_function("window.__clipW.length > 0", timeout=4000)
        except Exception: pass
        pg.wait_for_timeout(200); cw = pg.evaluate("window.__clipW")
        check("客户页点「复制」：文字 + 2 张图一起放进剪贴板（不用先打开通知）", len(cw) == 1 and len(cw[0]) == 3 and cw[0][0] == ["text/plain:" + TXT], cw)
        pg.click("#cx-note .cx-nt-t"); pg.wait_for_selector("#sheet-form .pm-c"); pg.wait_for_timeout(300)
        # 复制文字
        pg.click("#sheet-form [data-pmtext]"); pg.wait_for_timeout(300)
        check("「复制文字」：剪贴板里就是写的那段", pg.evaluate("navigator.clipboard.readText()") == TXT and "已复制" in pg.inner_text("#toast"))
        # 一起复制（2026-12-03）：文字放第一样，后面每张图一样（PNG）
        check("有字有图：最上面「一起复制（文字 + 2 张图）」", "一起复制（文字 + 2 张图）" in pg.inner_text("#sheet-form .pm-c"))
        pg.evaluate("window.__clipW = []"); pg.click("#sheet-form [data-pmall]")
        try: pg.wait_for_function("window.__clipW.length > 0", timeout=4000)
        except Exception: pass
        pg.wait_for_timeout(200); cw = pg.evaluate("window.__clipW")
        ok = len(cw) == 1 and len(cw[0]) == 3 and cw[0][0] == ["text/plain:" + TXT] and all(len(r) == 1 and r[0].startswith("image/png:") for r in cw[0][1:])
        check("「一起复制」：剪贴板一次放三样——第一样是文字，后面两样是图（PNG）", ok, cw)
        check("一起复制的提示：写明文字 + 2 张图、去聊天输入框粘贴", "文字 + 2 张图" in pg.inner_text("#toast") and "粘贴" in pg.inner_text("#toast"), pg.inner_text("#toast"))
        # 电脑 Chrome 这种一次只认一样的：退成「文字 + 第一张图」放同一样里
        pg.evaluate("window.__clipW = []; window.__clipMulti = false"); pg.click("#sheet-form [data-pmall]")
        try: pg.wait_for_function("window.__clipW.length > 1", timeout=4000)
        except Exception: pass
        pg.wait_for_timeout(300); cw = pg.evaluate("window.__clipW")
        check("一次只能放一样的浏览器：退成一样里放文字 + 第一张图", len(cw) == 2 and cw[0] == "拒绝多样" and len(cw[1]) == 1 and sorted(t.split(":")[0] for t in cw[1][0]) == ["image/png", "text/plain"] and "一次只能放一样" in pg.inner_text("#toast"), [cw, pg.inner_text("#toast")])
        pg.evaluate("window.__clipMulti = true")
        # 发图片（文字也交给分享单）
        pg.click("#sheet-form [data-pmshare]"); pg.wait_for_timeout(400)
        sh = pg.evaluate("window.__shared")
        check("「发图片」：打开系统分享，交出 2 张 jpg", len(sh) == 1 and len(sh[0]) == 2 and all(x.startswith("image/jpeg:Storm") for x in sh[0]), sh)
        check("「发图片」：文字也一起交给分享单（Messenger 收不收看它）", pg.evaluate("window.__sharedText") == [TXT], pg.evaluate("window.__sharedText"))
        # 点一张图 = 复制这张图（PNG）
        pg.evaluate("window.__clipImg = []"); pg.click("#sheet-form .pm-img >> nth=0")
        try: pg.wait_for_function("window.__clipImg.length > 0", timeout=4000)
        except Exception: pass
        pg.wait_for_timeout(200); ci = pg.evaluate("window.__clipImg")
        check("点一张图：复制成 PNG（iPhone 只认 PNG）", len(ci) == 1 and ci[0].startswith("image/png:") and "图片已复制" in pg.inner_text("#toast"), [ci, pg.inner_text("#toast")])

        # 第二条：只有文字；新的在上面
        pg.click("#pm-new"); pg.wait_for_selector("#pm-text"); pg.fill("#pm-title", "买三送一"); pg.fill("#pm-text", "Buy 3 get 1 free"); save(pg)
        titles = pg.evaluate("[...document.querySelectorAll('#sheet-form .pm-c .pm-h b')].map(b => b.textContent)")
        check("第二条：新的在上面；只有文字的不出「发图片」「一起复制」", titles == ["买三送一", "Storm 新品"] and pg.locator("#sheet-form .pm-c").first.locator("[data-pmshare], [data-pmall]").count() == 0, titles)
        # 停用
        pg.click('#sheet-form .pm-c:has(b:text-is("买三送一")) [data-pmedit]'); pg.wait_for_selector("#pm-on"); pg.uncheck("#pm-on"); save(pg)
        check("改成停了：收在「停了的 1 条」里，不删", "停了的 1 条" in pg.inner_text("#sheet-form") and len(promos(pg)) == 2 and [x["on"] for x in promos(pg)] == [False, True])
        pg.click("#sheet-close"); pg.wait_for_timeout(250); go(pg, "customers")
        check("客户页只列在用的：停了的「买三送一」不出现", "买三送一" not in pg.inner_text("#cx-note") and "Storm 新品" in pg.inner_text("#cx-note"), pg.inner_text("#cx-note"))
        pg.click("#cx-note .cx-nt-t"); pg.wait_for_selector("#sheet-form .pm-c"); pg.wait_for_timeout(300)
        # 改 Storm 新品：去掉一张图 → 这台手机上那张也删掉
        pg.click('#sheet-form .pm-c:has(b:text-is("Storm 新品")) [data-pmedit]'); pg.wait_for_selector("#pm-imgs .pm-img")
        gone = promos(pg)[1]["imgs"][0]
        pg.click('#pm-imgs [data-pmrm="0"]'); pg.wait_for_timeout(150); save(pg)
        L = promos(pg)
        check("改：去掉一张图 → 剩 1 张，这台手机上那张也删了", len(L[1]["imgs"]) == 1 and gone not in (idb_keys(pg) or []), [L[1]["imgs"], idb_keys(pg)])

        # 另一台手机：文字同步过去，图片没有 → 写明在另一台手机上
        seed2 = json.loads(json.dumps(seed)); seed2.setdefault("meta", {})["promos"] = {"list": L}
        ctx2 = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth", locale="zh-CN", permissions=["clipboard-read", "clipboard-write"])
        ctx2.add_init_script("window.__SEED = " + json.dumps(seed2, ensure_ascii=False) + ";"); ctx2.add_init_script(SHARE_STUB)
        p2 = ctx2.new_page(); p2.set_default_timeout(8000)
        p2.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): p2.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        p2.goto(URL + "#inventory"); p2.wait_for_function("window.__GM && window.__GM.S.loaded === 15", timeout=15000); p2.wait_for_timeout(300)
        p2.evaluate("location.hash = '#settings'"); p2.wait_for_timeout(300); p2.click("#set-promo"); p2.wait_for_selector(".pm-c"); p2.wait_for_timeout(500)
        t2 = p2.inner_text("#sheet-form")
        check("另一台手机：通知文字一样（存在云端）", "Storm 新品" in t2 and "Buy 3 get 1 free" in t2)
        check("另一台手机：图片看不到，写「1 张图在另一台手机上」", "1 张图在另一台手机上" in t2 and p2.locator("#sheet-form .pm-img:visible").count() == 0, t2[-200:])
        p2.click("#sheet-form [data-pmshare]"); p2.wait_for_timeout(300)
        check("另一台手机点「发图片」：提示发不了，不打开分享", p2.evaluate("window.__shared.length") == 0 and "另一台手机" in p2.inner_text("#toast"))
        p2.click("#sheet-form [data-pmall]"); p2.wait_for_timeout(400)
        check("另一台手机点「一起复制」：图在另一台手机上，只复制文字", p2.evaluate("navigator.clipboard.readText()") == L[1]["text"] and "另一台手机" in p2.inner_text("#toast") and "只复制了文字" in p2.inner_text("#toast"), p2.inner_text("#toast"))
        ctx2.close()

        # 删掉一条（点两下）
        pg.click('#sheet-form .pm-c:has(b:text-is("Storm 新品")) [data-pmedit]'); pg.wait_for_selector("#pm-del")
        left = promos(pg)[1]["imgs"]
        pg.click("#pm-del"); pg.wait_for_timeout(100)
        check("删掉要点两下（第一下变「确定删掉？再点一下」）", "再点一下" in pg.inner_text("#pm-del") and len(promos(pg)) == 2)
        pg.click("#pm-del"); pg.wait_for_timeout(600)
        check("删掉：只剩「买三送一」，它的图也从这台手机删了", [x["title"] for x in promos(pg)] == ["买三送一"] and not set(left) & set(idb_keys(pg) or []), [promos(pg), idb_keys(pg)])
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
