"""口味格子按水果分组（2026-12-08 Bowen：快速下单里同一种水果放在一起更好找）
- 快速下单：有货的在前、按水果分组（草莓 → 莓果 → 西瓜 → 葡萄 → 桃 → 苹果 → 热带 → 柑橘 → 薄荷 → 糖果饮料 → 烟草 → 其他）、组内按英文字母；
  没货的在后面同样分组，中间一行「没货 · 点了找合伙人拿」；同组中文名前同色小圆点（fg 类）
- 组按英文名 + 括号说明里第一个出现的水果词定；Grapefruit 算柑橘不算葡萄；没有水果词才看薄荷 / 糖果
- 卖掉几根不换位置（以前有货的按剩几根排，位置老在变）；搜的时候不分组
- 订货单口味格子同样分组（不分有货没货）
用编出来的小数据，旧结构 / 新结构各一遍，GitHub 上也跑。运行：python3 tests/test_fruit_group.py"""
import os, sys, json, datetime, functools, http.server, subprocess, tempfile, threading, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
PUB = (ROOT.parent / "public").resolve()
MOCK = (ROOT / "mockfb.js").read_text(encoding="utf8")
D = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date() - datetime.timedelta(days=2)).isoformat()
IT = lambda sku, v, n, fr="": {"sku": sku, "series": "Bar Pro", "variant": v, "name": n, "fruits": fr, "price_aud": 70, "cost_aud": 33, "status": "在售"}
ITEMS = [("XF-01", "Mango Ice", "芒果冰", "", 30), ("XF-02", "Strawberry Kiwi", "草莓奇异果", "", 2), ("XF-03", "Blueberry Ice", "蓝莓冰", "", 5),
         ("XF-04", "Grape Ice", "葡萄冰", "", 0), ("XF-05", "Strawberry Watermelon", "草莓西瓜", "", 0), ("XF-06", "Dynamic Mint", "薄荷", "", 1),
         ("XF-07", "Fruity Skittles", "彩虹糖", "Mixed Fruit Candy", 3), ("XF-08", "Grapefruit Lemon", "西柚柠檬", "", 4), ("XF-09", "Chupa Chups Strawberry", "草莓棒棒糖", "", 6)]
V1 = {"items": {k: IT(k, v, n, fr) for k, v, n, fr, _ in ITEMS},
      "movements": {f"in-{k}": {"type": "in", "sku": k, "name": k, "qty": q, "cost": 33 * q, "date": D, "at": D + "T01:00:00Z", "note": "进货"} for k, _, _, _, q in ITEMS if q},
      "orders": {}, "expenses": {}, "purchases": {}, "transfers": {}, "settlements": {}, "customers": {}, "followups": {}}
tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "v1.json").write_text(json.dumps(V1, ensure_ascii=False), encoding="utf8")
subprocess.run(["node", str(ROOT / "v2_seed.js"), str(tmp / "v1.json"), str(tmp / "v2.json")], check=True, capture_output=True)
V2 = json.loads((tmp / "v2.json").read_text(encoding="utf8"))
V1["meta"] = {"backfill": {"done": True}}; V2["meta"] = {"schema": {"version": 2}, "backfill": {"done": True}}
EXPOSE = "\nwindow.__GM = { S, poForm };\n})();"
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
GRID = """(sel) => [...document.querySelectorAll(sel + ' > div')].map((d) => d.classList.contains('t-sec') ? '|' + d.textContent : ((d.querySelector('.t-en') || {}).textContent || '') + ':' + ((d.className.match(/fg(\\d+)/) || [])[1] || ''))"""
# v63（2026-12-13 Bowen）：快速下单改成跟复制口味清单一样按售价、字母排（这里都是 $70 = 按字母），水果小圆点（fgN）照旧
IN = ["Blueberry Ice:1", "Chupa Chups Strawberry:0", "Dynamic Mint:8", "Fruity Skittles:9", "Grapefruit Lemon:7", "Mango Ice:6", "Strawberry Kiwi:0"]
OUT = ["Grape Ice:3", "Strawberry Watermelon:0"]

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
    for mode, data in (("旧结构", V1), ("新结构", V2)):
        print("==", mode)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, service_workers="block", timezone_id="Australia/Perth")
        ctx.add_init_script("window.__SEED = " + json.dumps(data, ensure_ascii=False) + ";")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/firebase-app-compat.js", lambda r: r.fulfill(body=MOCK, content_type="text/javascript"))
        for x in ("**/firebase-auth-compat.js", "**/firebase-firestore-compat.js"): pg.route(x, lambda r: r.fulfill(body="", content_type="text/javascript"))
        pg.goto(URL + "#inventory"); pg.wait_for_selector("#qo-tiles .tile", timeout=15000); pg.wait_for_timeout(500)
        g = pg.evaluate(GRID, "#qo-tiles")
        check("快速下单：有货的跟复制口味一样按字母排，再「没货」一行，没货的同样按字母", g == IN + ["|没货 · 点了找合伙人拿"] + OUT, g)
        check("小圆点照旧按水果：Chupa Chups Strawberry 算草莓（牌子词不算）、Grapefruit Lemon 算柑橘（不算葡萄）、Fruity Skittles 算糖果", "Chupa Chups Strawberry:0" in g and "Grapefruit Lemon:7" in g and "Fruity Skittles:9" in g, g)
        # 样子（12-09 Bowen：彩色边条太丑）：没有边条；中文名前一个小圆点；格子里按钮的字是正常文字色（以前 --fg 重名，被染成水果色）
        st = pg.evaluate("""() => { const t = document.querySelector('#qo-tiles .tile.fg0:not(.out)'), m = t.querySelector('.t-main'), b = getComputedStyle(t.querySelector('.t-cn'), '::before');
          return { shadow: getComputedStyle(m).boxShadow, w: b.width, bg: b.backgroundColor }; }""")
        check("水果组：不画彩色边条，中文名前 7px 小圆点", st["shadow"] == "none" and st["w"] == "7px" and st["bg"] not in ("rgba(0, 0, 0, 0)", "transparent"), st)
        pg.click("#qo-tiles .tile.fg0:not(.out) .t-main"); pg.wait_for_selector("#qo-tiles .tile.fg0.on .t-minus", timeout=3000)
        cs = pg.evaluate("""() => { const t = document.querySelector('#qo-tiles .tile.fg0.on'), c = (s) => getComputedStyle(t.querySelector(s)).color;
          return { minus: c('.t-minus'), box: c('[data-qbox], .t-box'), body: getComputedStyle(document.body).color }; }""")
        check("选中的格子里「整盒」「−」是正常文字色，不是水果色", cs["minus"] == cs["body"] == cs["box"], cs)
        pg.click("#qo-tiles .tile.fg0.on .t-minus"); pg.wait_for_timeout(200)
        # 卖掉几根：Mango Ice 剩 30 → 5，位置不变（以前按剩几根排，它会从第一个掉到后面）
        pg.evaluate("window.__remoteWrite('" + ("v2_movements" if mode == "新结构" else "movements") + "', 'adj-1', { type: 'adjust', sku: 'XF-01', name: 'XF-01', qty: -25, date: '" + D + "', at: '" + D + "T05:00:00Z', note: '盘点' })")
        pg.wait_for_function("document.querySelector('#qo-tiles [data-add=\"XF-01\"]').closest('.tile').textContent.includes('剩 5')", timeout=5000)
        check("Mango Ice 从剩 30 卖到剩 5：位置不变", pg.evaluate(GRID, "#qo-tiles") == g, pg.evaluate(GRID, "#qo-tiles"))
        pg.fill("#qo-q", "straw"); pg.wait_for_timeout(300)
        g2 = pg.evaluate(GRID, "#qo-tiles")
        check("搜「straw」：只列匹配的，不画「没货」那一行", "|没货 · 点了找合伙人拿" not in g2 and len(g2) == 3, g2)
        pg.fill("#qo-q", ""); pg.wait_for_timeout(200)
        # 订货单：同样分组，不分有货没货
        pg.evaluate("window.__GM.poForm(null)"); pg.wait_for_selector("#f-ptiles .tile", timeout=5000); pg.wait_for_timeout(200)
        g3 = [x for x in pg.evaluate(GRID, "#f-ptiles")]
        want = ["Chupa Chups Strawberry:0", "Strawberry Kiwi:0", "Strawberry Watermelon:0", "Blueberry Ice:1", "Grape Ice:3", "Mango Ice:6", "Grapefruit Lemon:7", "Dynamic Mint:8", "Fruity Skittles:9"]
        check("订货单口味格子：同样按水果分组、字母（有货没货混在一起，位置固定）", g3 == want, g3)
        pg.click("#sheet-close"); pg.wait_for_timeout(200)
        check("没有报错", not errs, errs)
        ctx.close()
    br.close()
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} 通过")
sys.exit(0 if all(results) else 1)
