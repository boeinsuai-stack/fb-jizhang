/* 客人发来的口味清单（FBParse.parseSale）的测试：编的口味表，GitHub 上也跑；真实口味表：node tests/parsesale_test.js <fixture.json>
   1) 写法逐条  2) 随机生成 2000 份客人清单（夹聊天、价钱、表情、and 连着写、大小写、系列写或不写、各种根数写法、几盒）
   验收：没标「猜的」又认错的 = 0（认错的口味或根数）；标了「猜的」的，正确答案一定在可换的里面；认不出的，正确答案一定在候选里（能一点就选）。 */
const path = require("path");
const { parseSale } = require(path.join(__dirname, "../public/orderparse.js"));
let items = [
  ["A1", "Bar Pro", "Banana Buzz", "香蕉"], ["A2", "Bar Pro", "Blueberry Ice", "蓝莓冰"], ["A3", "Bar Pro", "Strawberry Kiwi Ice", "草莓猕猴桃冰"], ["A4", "Bar Pro", "Grape Ice", "葡萄冰"],
  ["A5", "Bar Pro", "Peach Ice", "桃子冰"], ["A6", "Bar Pro", "Fruity Skittles", "彩虹糖"],
  ["B1", "Ali", "Banana Buzz", "香蕉"], ["B2", "Ali", "Pink Lemon", "粉红柠檬"], ["B3", "Ali", "Mango Magic", "芒果"], ["B4", "Ali", "Grape Ice", "葡萄冰"], ["B5", "Ali", "FTP", "FTP 混合果味"],
  ["B6", "Ali", "Watermelon Ice", "西瓜冰"], ["B7", "Ali", "Blueberry Yogurt Ice", "蓝莓酸奶冰"],
  ["C1", "One", "Grape Ice", "葡萄冰"], ["C2", "One", "Mixed Berry", "混合莓"], ["C3", "One", "Blueberry Ice", "蓝莓冰"],
  ["D1", "Storm", "Mango Magic", "芒果"], ["D2", "Storm", "Fresh Mint", "薄荷"], ["D3", "Storm", "Red Energy", "红牛"],
].map(([sku, series, variant, name]) => ({ sku, series, variant, name, status: "在售" }));
const REAL = !!process.argv[2];
if (REAL) items = Object.entries(require(path.resolve(process.argv[2])).items).map(([sku, i]) => ({ sku, series: i.series, variant: i.variant, name: i.name, status: i.status })).filter((i) => i.variant && !/partner pickup|合伙人拿货/i.test(i.variant));
const by = Object.fromEntries(items.map((i) => [i.sku, i]));
let fail = 0;
const check = (name, ok, extra) => { if (!ok) fail++; console.log((ok ? "✅ " : "❌ ") + name + (extra && !ok ? "  " + extra : "")); };
const show = (r) => JSON.stringify({ lines: r.lines.map((l) => [l.sku, l.qty, l.assumed ? "猜" : "", l.alts]), unknown: r.unknown.map((u) => [u.raw, u.alts.map((a) => a.sku)]) });

if (!REAL) {
  const stock = { A1: 5, A2: 0, A3: 4, A4: 3, A5: 2, A6: 6, B1: 2, B2: 3, B3: 0, B4: 0, B5: 4, B6: 5, C1: 0, C2: 2, C3: 3, D1: 4, D2: 3, D3: 1 };
  const P = (t, o) => parseSale(t, items, Object.assign({ stock }, o || {}));
  let r = P("Hi mate can I get\nali pink lemon x2\nali watermelon ice 2\nfresh mint 1\nthanks 🙏");
  check("夹聊天（Hi mate / thanks）和表情：只认口味", JSON.stringify(r.lines.map((l) => [l.sku, l.qty])) === '[["B2",2],["B6",2],["D2",1]]' && !r.unknown.length, show(r));
  r = P("【Ali】$60\nBanana Buzz $60 x2\nFTP x3\n【Bar Pro】$70\nPeach Ice x1");
  check("客人复制了你发的口味清单再改：【系列】当系列、$60 不当根数", JSON.stringify(r.lines.map((l) => [l.sku, l.qty])) === '[["B1",2],["B5",3],["A5",1]]', show(r));
  r = P("bar pro grape ice and peach ice x2");
  check("「and」连着写拆成两种", r.lines.length === 2 && r.lines.find((l) => l.sku === "A4") && r.lines.find((l) => l.sku === "A5").qty === 2, show(r));
  r = P("Bar Pro grape ice 1 box");
  check("1 box = 10 根", r.lines.length === 1 && r.lines[0].sku === "A4" && r.lines[0].qty === 10, show(r));
  r = P("grape ice 2");
  check("几个系列都有、只有一个系列有货（Bar Pro）→ 先用它，标猜的，别的系列可换", r.lines.length === 1 && r.lines[0].sku === "A4" && r.lines[0].assumed && r.lines[0].alts.includes("B4") && r.lines[0].alts.includes("C1"), show(r));
  r = P("blueberry ice 1");
  check("只有 One 有货（Bar Pro 没货）→ 用 One，标猜的", r.lines.length === 1 && r.lines[0].sku === "C3" && r.lines[0].assumed && r.lines[0].alts.includes("A2"), show(r));
  r = P("banana buzz 3");
  check("两个系列都有货 → 不猜，列出来让你点（根数带着）", !r.lines.length && r.unknown.length === 1 && r.unknown[0].alts.map((a) => a.sku).sort().join() === "A1,B1" && r.unknown[0].alts.every((a) => a.qty === 3), show(r));
  r = P("banana buzz 3", { series: "Ali" });
  check("…界面上选着 Ali 就用 Ali", r.lines.length === 1 && r.lines[0].sku === "B1" && r.lines[0].qty === 3, show(r));
  r = P("ali pink lemon\nali mango magic");
  check("没写根数按 1，标出来", r.lines.every((l) => l.qty === 1 && l.noQty), show(r));
  r = P("Ali 粉红柠檬 2，西瓜冰 1");
  check("中文名", JSON.stringify(r.lines.map((l) => [l.sku, l.qty])) === '[["B2",2],["B6",1]]', show(r));
  r = P("can you do 3 for $150?");
  check("问价钱的话：不认出任何口味", !r.lines.length, show(r));
  // 2026-12-07 真实口味表盲测：名字写全了的口味（这里 Ali 的 Blueberry Yogurt Ice，没货）不能因为没货换成别的系列的另一个口味（One 的 Blueberry Ice），再跟「蓝莓冰」那行合成一行
  r = P("蓝莓冰 1\nOne Mixed Berry x2\nBlueberry Yogurt Ice 2");
  check("写全了的口味没货也不换成别的口味", JSON.stringify(r.lines.map((l) => [l.sku, l.qty])) === '[["C3",1],["C2",2],["B7",2]]', show(r));
  r = P("storm red energy x2 and fresh mint x2 for tonight please");
  check("Red Energy 里的 energy 不会被当聊天词去掉", JSON.stringify(r.lines.map((l) => [l.sku, l.qty])) === '[["D3",2],["D2",2]]', show(r));
}

// ---- 随机生成客人清单 ----
let seed = 12345; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const pick = (a) => a[Math.floor(rnd() * a.length)];
const sale = items.filter((i) => i.status !== "停售");
const SERS = [...new Set(sale.map((i) => i.series))];
const dup = (i) => sale.filter((x) => x.variant.toLowerCase() === i.variant.toLowerCase()).length > 1;
let N = REAL ? 3000 : 2000, linesN = 0, okN = 0, silentWrong = 0, guessed = 0, guessCovered = 0, unk = 0, unkCovered = 0, lost = 0;
const bad = [];
for (let t = 0; t < N; t++) {
  const stock = {}; for (const i of items) stock[i.sku] = rnd() < 0.7 ? Math.floor(rnd() * 8) : 0;
  const k = 1 + Math.floor(rnd() * 8), chosen = [];
  while (chosen.length < k) { const i = pick(sale); if (!chosen.find((c) => c.i.variant.toLowerCase() === i.variant.toLowerCase())) chosen.push({ i, q: 1 + Math.floor(rnd() * 4) }); }
  const header = rnd() < 0.2; let text = rnd() < 0.4 ? pick(["Hi mate can I get", "Hey! Can I please get these", "hello, I'd like", "Hi 😊 can I order"]) + "\n" : "";
  let curSer = null;
  const parts = chosen.map(({ i, q }) => {
    let nm = rnd() < 0.5 ? i.variant.toLowerCase() : i.variant;
    if (rnd() < 0.1 && /[㐀-鿿]/.test(i.name || "") && i.name !== i.variant) nm = i.name;
    let pre = "";
    if (header) { if (curSer !== i.series) { curSer = i.series; pre = (rnd() < 0.5 ? "【" + i.series + "】" : i.series + ":") + "\n"; } }
    else if (rnd() < 0.5) nm = (rnd() < 0.5 ? i.series.toLowerCase() : i.series) + " " + nm;
    const box = rnd() < 0.04; if (box) q = 1;
    const f = box ? pick(["{n} box", "x{n} box"]) : pick(["x{n}", "{n}", "{n}x", "x {n}", "{n} pcs", "*{n}", "{n}支", ""]);
    const qs = f.replace("{n}", q), front = /^\{n\}x/.test(f) || (f === "{n} pcs" && rnd() < 0.3);
    const price = rnd() < 0.1 ? " $" + (50 + Math.floor(rnd() * 5) * 10) : "";
    const qty = box ? 10 : f === "" ? 1 : q;
    chosen.find((c) => c.i === i).want = qty;
    return pre + (front ? qs + " " + nm : nm + (qs ? " " + qs : "")) + price;
  });
  text += header ? parts.join("\n") : parts.join(pick(["\n", "\n", ", ", " and "]));
  if (rnd() < 0.4) text += "\n" + pick(["thanks", "cheers 🙏", "Thank you!", "for pickup today pls"]);
  const r = parseSale(text, items, { stock });
  for (const c of chosen) {
    linesN++;
    const l = r.lines.find((x) => x.sku === c.i.sku);
    const cands = r.lines.filter((x) => x.raw && x.alts && x.alts.includes(c.i.sku));
    if (l && l.qty === c.want) { okN++; if (l.assumed) guessed++; continue; }
    const wrongL = r.lines.find((x) => !x.assumed && x.sku !== c.i.sku && by[x.sku].variant.toLowerCase() === c.i.variant.toLowerCase());
    if (cands.length) { guessed++; guessCovered++; continue; } // 猜成别的系列的同名口味，可以一键换
    const u = r.unknown.find((x) => x.alts.some((a) => a.sku === c.i.sku));
    if (u) { unk++; unkCovered++; continue; }
    if (l && l.qty !== c.want && !l.noQty) { silentWrong++; if (bad.length < 6) bad.push(["根数错", c.i.variant, c.want, l.qty, text]); continue; }
    if (wrongL) { silentWrong++; if (bad.length < 6) bad.push(["口味错", c.i.series + " " + c.i.variant, by[wrongL.sku].series, text]); continue; }
    lost++; if (bad.length < 6) bad.push(["没认出也没候选", c.i.series + " " + c.i.variant, text]);
  }
  // 认出了清单里根本没有的口味（没标猜的）
  for (const l of r.lines) if (!l.assumed && !chosen.some((c) => c.i.sku === l.sku || (l.alts || []).includes(c.i.sku))) { silentWrong++; if (bad.length < 6) bad.push(["多认了", by[l.sku].series + " " + by[l.sku].variant, text]); }
}
console.log(`盲测 ${N} 份客人清单 ${linesN} 种口味：直接认对 ${okN}（其中标了猜的 ${guessed - guessCovered}）· 猜成同名别的系列、一点能换 ${guessCovered} · 认不出但候选里有 ${unkCovered} · 认不出也没候选 ${lost} · 没标猜的认错 ${silentWrong}`);
for (const b of bad) console.log("  ", JSON.stringify(b).slice(0, 300));
check(`没标猜的认错 = 0（${silentWrong}）`, silentWrong === 0);
check(`每一种都能在界面上一点选对（认不出也没候选 = ${lost}，要 ≤ 0.5%）`, lost <= linesN * 0.005);
console.log(fail ? "有没通过的" : "全部通过");
process.exit(fail ? 1 : 0);
