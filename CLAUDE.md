# CLAUDE.md — FB 记账

给以后在这个仓库里工作的 Claude 看。用户说中文，回复用中文。

## 结构
- `public/index.html`：业务代码（原 Claude artifact「Marketplace 库存与财务」），尽量不改
- `public/shim.js`：转接层，实现原 artifact 用到的 `window.claude.use("db"|"user"|"downloads"|"mcp")`
  - db → Firebase Firestore（compat SDK 10.12.2），开启离线缓存、ignoreUndefinedProperties
  - user → Firebase Auth（邮箱/密码）；用户按邮箱 SHA-256 指纹映射显示名和旧 ID
  - mcp → 只实现 `Google Drive / create_file`，用 Google Identity Services token（drive.file）
  - 同步状态小圆点：包住 DocumentReference.set/update/delete 和 WriteBatch.commit，用 waitForPendingWrites 判断已保存
  - **没网也能记账（2026-11-08）**：Firestore 写入的 promise 要等云端确认，没网时永远不完成 → 包装后改成「写进本地缓存就完成」
    （读一次 cache 排在写入后面当标记 + 等一拍让 onSnapshot 跑完）。云端拒收另外计数，右上角红字显示。不要去掉这层
  - 登录：0.3 秒内（2026-11-16 以前 1.5 秒）Firebase 还没确认登录，就用 localStorage `fb-last-user`（上次登录的人）先打开；确认后换人则刷新；确认是退出状态则取消
  - **增量同步（feat12，2026-11-09，替代 limit(1000)）**：业务代码拿到的 db 是 shim 的 `dbApi`，不是原始 Firestore
    - 账本集合 SYNCED（items movements orders expenses purchases settlements transfers customers followups log）：
      页面用 `onSnapshot({source:"cache"})` 读手机本地数据库的**全部**记录（不计费）；业务代码写的 `limit(1000)` 被忽略，`orderBy().limit(n)`（操作记录 200 条）照旧
    - 另开云端监听 `where("_u", ">", 上次看到的最大 _u − 10 分钟)` 把别的手机的改动拉进本地；进度存 localStorage `fb-sync:<uid>:<集合>`
    - 每台手机每 24 小时（或本地是空的时候）整份读一次云端 = 对账
    - 写入：DocumentReference / WriteBatch 的 set/update 自动加 `_u: serverTimestamp()`；**delete 改成写 `{_deleted:true,_u}` 标记**（软删除），页面过滤掉
    - 中转站上传、核对 Claude 版改动、撤销都用 `live()`：已删除 = 不存在，去掉 `_u`。Claude 版看到的数据格式不变
    - 本地数据库不可用（隐私模式）时退回直接订阅云端（不限条数）
    - settings 里 `cacheSizeBytes: CACHE_SIZE_UNLIMITED`，不让 SDK 清掉本地旧记录
- `public/firebase-config.js`：Firebase 配置 + APP_CONFIG（只放指纹，不放邮箱）
- `public/vendor/`：Firebase compat SDK 10.12.2（app/auth/firestore）和 xlsx 0.18.5，从 npm 包复制（去掉 sourceMappingURL）。
  **不要改回 CDN**：<script> 跨域加载是不透明响应，Service Worker 存不住，没网时 App 会空白
- `public/sw.js`：安装时预存 App + vendor；**SHELL 里的文件（App 本身）先用存的**（2026-11-16，以前网络优先 3 秒超时，信号差白屏 3 秒 × 2）；带 `cache:"reload"/"no-store"` 的照旧走网络；其他本站文件网络优先 3 秒；vendor 缓存优先；字体先用缓存。
  新版只靠 CACHE 版本号：不加一，手机就一直用存的旧版。**装新版时 App 本身的文件带 `?v=版本号` 找服务器要、核对 index.html 的版本号（v55 起，见下面「换新版」）**
- 推送到 main 自动发布到 GitHub Pages；改动后把 `public/sw.js` 的 CACHE 版本号加一，**`public/index.html` 开头的 `<meta name="app-version">` 改成一样的**（test_update 会查；2026-12-30 线上 fb-app-v67）

## v2 数据结构：每件事只记一次（分支 v2，2026-11-10；上线 = 店主在设置页迁移后 meta/schema.version = 2）
- `public/v2.js`：`migrate(旧各集合)` → v2；`project(v2)` → App 原来的样子（流水、支出、结账反向指针），**内存里现算，不存**；`createStore(db, getItems, onChange)` = 读写翻译层
- 源头：`v2_orders`（lines + picks[{sku,qty,cost,who?,key?,note?,date?,meta}]）、`v2_purchases`（lines + receipts[{id,date,lines{sku:qty},meta}]）、`v2_transfers`（in/out）、
  `v2_batches`（早期整批进货的支出）、`v2_settlements`（只存正向列表）、`v2_movements` / `v2_expenses`（只剩独立的事：盘点、早期整批进货流水、手动支出、从订单上拿下来的货……）。items/customers/followups/log/meta 不变
- 源头上的 `v2:{}` = 对齐老记录的补丁（备注原文、out/pick/pay 元数据、skip、no_out…），`"\u2205无"` 表示「旧记录没有这个字段」
- 翻译层写入：业务代码照旧写旧样子 → 找源头（`_v` 或编号/字段规则）→ 在源头那一组上应用 → `migrate()` 重新生成源头 → 只写源头。本机刚写的先挂着（pend），写完再收到一次通知才放下
- index.html：启动读 `meta/schema`，=2 才走 v2；版本变了自动刷新；`wrapDb` 把 orders/movements/expenses/purchases/transfers/settlements 交给 `v2ref`；`window.__fbV2store` 给 shim 中转站用
- 设置页「数据结构升级」（店主）：检查迁移 → 确认迁移（写 v2_* + meta/schema=2，旧集合不动）→ 迁移后旧结构又有改动会提示「补进新结构」→ 退回旧结构（现算的旧样子写回旧集合 + 版本改回 1）
- 测试（真实数据放仓库外，fixture 用 ArtifactData 或备份 json 生成）：`node tests/v2_roundtrip.js <fixture>`（往返逐字段）、`tests/golden.py` + `tests/golden_diff.py`（旧版计算结果当标准答案）、
  `tests/test_v2_diff.py <fixture> <v2种子>`（界面上旧版/新版各做一遍逐条比）、`node tests/v2_fuzz.js <fixture> 2000 <种子>`（随机写入压力测试）、`tests/test_v2_migrate.py <fixture>`（迁移/补进/退回端到端）。种子：`node tests/v2_seed.js`
- **读不到 ≠ 没有**（2026-11-10）：数据结构版本**启动时先用 localStorage `fb-schema`**（2026-11-16 起，见「打开要快」），这台手机没记过才 `readSchema()`：先问云端（没网时 SDK 用缓存），读不到用 localStorage `fb-schema`（这台手机上次看到的），都没有才当旧结构；
  meta/schema 的监听收到「本地没有」（`!exists && fromCache`）不当真（不然没网时一直刷新）。确认迁移、迁移后查旧结构改动都用 `get({source:"server"})`，读不到就停/写明「还没能检查」，联网后自动再查。
  测试 `tests/test_v2_failsafe.py`（编的小数据，GitHub 上也跑）；真 SDK 的对应行为在 test_realsdk.py 里实测过
- 中转站 v2：`tests/test_v2_relay.py <fixture> <v2种子>`（Drive 用 page.route 内存模拟；预放没过期的 token）旧版/新版各走一遍 上传 → 写入 Claude 改动 → 撤销，8/8。注意 page.route 后注册的先生效；种子要有 meta/backfill.done

## 中转站（App ↔ Claude 版 的同步，2026-11 起）
- Claude 版不能直连 Firebase（artifact 网络被拦，已实测），所以用 Google Drive 当中转站
- **2026-11-25（v38）起省流量：传压缩的 `最新数据.json.gz`（里面格式不变，fb-jizhang-relay/1）；两次上传至少隔 10 分钟（`window.__relayGap` 测试可改）；跟上次一样（sha256，localStorage `fb-relay-hash`）不传；切出 App 有排着的马上传；手动点「中转站」照传；手机没有 CompressionStream 才传 `最新数据.json`。旧的 `最新数据.json` 停在 v38 上线那一刻。测试 tests/test_relay_lite.py**
- App → 中转站：只有 owner 的手机上传；（以下是 v38 以前的写法）每次云端确认保存后 4 秒，把所有集合（读手机缓存，不耗额度）打包成
  `FB 记账中转站/最新数据.json`（格式 fb-jizhang-relay/1，整份覆盖，不是增量）；授权过期则标记「中转站待更新 ↻」，点一下补传
- Google token 存在 localStorage 到过期为止（约 1 小时）
- 中转站 → Claude 版（已完成，代码在 Claude artifact 里，不在本仓库）：Claude 版每次打开用 Google Drive 连接器读 `最新数据.json`，
  三方对照合并（基准 = Claude 版数据库 `meta/relay_import.seen` 里的记录指纹）。所以**不要改中转站文件格式**（fb-jizhang-relay/1）而不同步改 Claude 版
- Claude 版 → 中转站（已完成）：Claude 版「同步到 App」在中转站文件夹新建 `Claude改动-YYYYMMDD-HHMM.json`，格式 fb-jizhang-changes/1：
  `{id, created_at, based_on, supersedes, count, summary[], changes[{col,id,op:"set"|"delete",data,base}], log[]}`；base = 当时 App 的版本（新增为 null）；只认最新一份
- 中转站 → App（已完成，shim.js「中转站 → App」一节）：Google 授权范围加了 drive.readonly（drive.file 看不到 Claude 建的文件）；
  打开 App 0.8 秒后 / 从后台切回时（10 秒节流）/ 开着时每 45 秒 / 每次拿到授权时，列出中转站里最新的 `Claude改动-*.json`；和 Firestore `meta/relay_applied.last_file_id` 不同就在标题下显示「Claude 版发来 N 条改动 · 查看并确认」
  - 核对：Firebase 现在的记录 == base → 可写；== 目标 → 跳过；都不是 → 冲突（默认保留 App 的，可勾选覆盖）
  - 写入：一个 batch 里先写 `relay_undo/<清单id>`（before/after），再写数据、log（`l-c-…`，「（Claude 版同步）」）、`meta/relay_applied`
  - 撤销：标题下「已写入 N 条 · 撤销」，24 小时内可点；把 before 写回
  - 授权过期或旧授权没有读取权限时，右上角显示「中转站待更新 ↻」，点一下 = 重新授权 + 上传 + 检查改动

## 一单分开找不同合伙人拿（2026-11-05）
- 拿货流水 movements 可带 `partner`；订单可带 `pick_split {sku:{人:根数}}`（还没拿的部分怎么分）
- 分开拿的单结账记在订单 `partner_settlements {人: 结账id}`；只找一个人的单照旧 `partner_settlement_id`
- 没有这些字段的旧数据按订单 `pick_from` 算。代码：gWho、oSidFor、oSids、splitPick、pickSplitter；pickups()/resvAlloc() 按「单+人」分组

## 规则
- **怎么上线（2026-12-14 Bowen 定的）：改完直接推到 main 上线，不用先问他、不用先发镜像预览**；他在手机上看到「有新版」自己点。
  - 我这边只跑这次改动自己的测试 + 直接相关的几套（几分钟），不跑全套再上线
  - pages.yml 发布前只等几套快测试（换新版、App 打得开、读不到数据不当成没有，2–4 分钟）；全套 test.yml 跟发布同时跑，不挡发布
  - 全套红了 / 他说有问题 → 马上修，修不了就 `git revert` + 版本号再加一当新版发（撤回也是一次新版）；**已经写进账里的数据撤回代码也回不去**，所以动到写账（v2 翻译层、中转站、结账、迁移）的改动，上线前把相关几套都跑了
  - 注意：sw.js 有 skipWaiting，新版装好就生效——他不点「有新版」，下一两次打开也会自动换上
  - 镜像上线后再发正式版（不带 --preview）
- 公开仓库：不要提交邮箱、人名（客人名字、合伙人真名都不行）、金额、客户数据、备份文件；推送前 grep 一遍 diff
- 记账流程要快：快速下单在最上面（上面只有「今天」那一行），记一笔不能强制填客户信息
- 定价策略不进 App
- 改完先跑测试再推送：`tests/run_all.sh [真实 fixture] [v2 种子]`（Playwright + /usr/bin/google-chrome，别的路径用环境变量 CHROME）；新功能把测试加进 tests/
  - GitHub Actions `.github/workflows/test.yml`：推送到任何分支（含 main）自动跑不需要真实数据的全套（约 25 分钟），**不挡发布**；pages.yml 只等几套快测试（见上面「怎么上线」）
  - mockfb.js 没网时读本地没有的记录会报 unavailable、`source:"server"` 没网报错（照真 SDK，test_realsdk 实测）
  - tests/mockfb.js 分「云端 + 手机本地数据库」两层，按条计费（`__reads`），`__remoteWrite` 模拟另一台手机。照真 Firestore：本地马上更新，`__MOCK_OFFLINE` 时 set/update 的 promise 永远不完成。**不要改成立刻返回成功**，那样测不出离线问题
  - test_realsdk.py 用 public/vendor 里真的 Firestore SDK + Chrome 真 IndexedDB、断网跑（只把登录换成假的）
  - 测试数据里合伙人用「合伙人甲/乙」，不要用真名

## 编辑预定（feat11，2026-11-09）
- 预定的「编辑」= saleForm(null, true, null, null, 订单)：口味/数量/行都能改。已从合伙人拿到、但口味换掉或数量减少的货留作库存：都改记成往来调入（见下面「预定的货拿到以后再改 / 取消」）
- 已卖出的单仍走 orderEditForm（数量锁住）

## 备份和恢复（fix-backup-restore，2026-11-15）
- 设置页「备份到 Google Drive」现在存两份：Excel（给人看的报表，**导不回去**）+ `FB记账 整份数据 <时间>.json`（格式 fb-jizhang-backup/1，`{format, saved_at, counts, data}`，data = 旧样子的全部集合，跟中转站 `最新数据.json` 的 data 一样）
  - 数据来自 shim 的 `snapshotAll()`（中转站上传也用它），页面用 `window.__fbSnapshot()`；`mcp.callTool` 的 create_file 多了 `ext`（默认 .xlsx）
  - JSON 没存上不影响 Excel，设置页会写明；`meta/sync.files.data` 记最近一份
- `public/import.html` = 恢复页（以前自 feat12 起一按就报错：shim 给页面的 db 只能订阅、没有 get）：
  - 认上面那份 JSON 和中转站的 `最新数据.json`；直接用 `firebase.firestore()` 读写（批量写会自动带 `_u`、删除留标记，另一台手机能同步到）
  - 「只核对」：云端现在的账（新结构下用 `FBV2.project` 现算）跟备份逐字段比
  - 「恢复」：9 类账本记录整份换成备份的样子（备份里没有的删掉），`meta/schema.version` 改回 1 → App 回到旧结构 → 设置页「数据结构升级」再迁移一次（`migGo` 会把 v2_* 整份换掉）
  - 空的或不认识的文件不让恢复；写完要 `waitForPendingWrites()` 再核对（shim 的写入是「写进手机就算完成」）
- 测试 `tests/test_restore.py [真实 fixture]` 31/31：备份 → 把云端弄坏 → 恢复 → 数字一样 → 升级回新结构还一样（旧结构/新结构各开始一遍；GitHub 上跑编的数据）
## 预定的货拿到以后再改 / 取消（fix-resv-picks，2026-11-15）
- `releasePicks(o, ms, why)`：预定上已经从合伙人拿到的货不再属于这单时（编辑预定换口味/减数量、取消预定）：
  改记成一笔「他给我货」的往来（`transfers` + `t-…-in-SKU` 流水，删掉原来的拿货流水，拿货支出减掉这部分）；已经结过账的 → 这笔往来带 `partner_settlement_id`、加进那次结账的 `transfer_ids`（撤销那次结账时欠款会回来）；取消预定时把订单从结账的 `order_ids` 里拿掉
  - 以前只清 `order_id`（取消预定时直接删流水）→ `pickups()` 找不到 → 应付从对账单里消失。**不要再把拿货流水的 order_id 清空**
- `pickSplitLeft(o)`：分开拿的预定已经拿到一部分时，剩下的只按 `pick_split` 里还没拿够的人分（`resvAlloc`、`commitSale` 结算预定时都用它）
- 测试 `tests/test_resv_release.py` 53/53（编的数据，GitHub 上也跑）

## 体检第二批（fix-batch2-20261115）
- **弹出页聚焦**：记一笔 / 预定 / 编辑预定、跟合伙人结账 `openSheet(..., { focus: false })`；`openSheet` 自动聚焦跳过口味搜索框 `.pick-q`
  （feat15 跳过勾选框以后光标落到口味框 → 一打开就弹口味下拉）。test_sheet
- **下单表付款方式**：一排小标签（radio `name="f-payr"`，`curPay()` 本来就两种都认），再点一下已选的 = 取消；（2026-11-17 起别的弹窗也都是小标签，见「付款方式统一」）
- **结账少勾**：`#f-part` 写明「没勾的里有同系列的货……分开结合计会多付/少付 $X」（= 勾的 + 没勾的各自互抵 − 全部一起互抵）。test_offset
- **合伙人页**：余额 0 但 `pendingPicks(w)` 不空的人也列出来
- **有新版提示**（shim.js 最后）：打开 8 秒后 / 切回前台（5 分钟节流）/ 每半小时 fetch `sw.js`（no-store）取 CACHE，跟 `<meta name="app-version">` 不一样 → 标题下 `#update-bar`「有新版 · 点一下更新」→ 先 `cache:"reload"` 拿新文件再刷新。test_update
- **成本账不漂**：`fifoBook` 出库时账上不够的先欠着（DEF），下一批到货先补它、按那批的价；一直没补上的最后才按口味默认成本。真实数据 golden 不变（现在没有这种情况）。test_fifo_gap

## 复制口味带售价（fix-copy-price2，2026-11-15）
- 库存页「复制口味」= `plainFlavours()`：只列能卖的（库存减预定 > 0）；一个系列都是一个价 → 写在标题右边「【Ali】$60」，同系列有不同价 → 每行后面写价钱；
  系列按最低价从低到高（同价按 SERIES 顺序），系列里按价钱、再按名字；没填售价（price_aud 空或 0）的排最后、不写价。
  名字看不出是什么水果的：香型字段 `fruits`（编辑香型「里面是什么水果」）有值就写在名字后面括号里「FTP (Blackberry Dragon Fruit)」，不改英文名（订货识别、搜索照旧用英文名）。测试 `tests/test_copy_flavours.py`

## 对账单改往来单价（feat13，2026-11-14）
- 对账单（ledgerSheet）有没结账的往来时多一个「改单价」→ `xferPriceForm(w)`：列出没结账的往来每一行（调出、调入分开），每个系列一个「整系列每根」框，边改边显示改完后的应付/应收
- 保存：`transfers/<id>.update({out, in})`；调入那几根同时改流水 `cost`（= 进价，库存成本/利润跟着变）。已结账的往来不出现。随客户订单拿的货不在这里改（库存页「系列价格」）
- 旧结构、新结构都走同样的写法（新结构由翻译层收进 v2_transfers，不存流水）。测试 `tests/test_xfer_price.py` 22/22（编的数据，GitHub 上也跑）

## 合伙人对账「互抵」（feat14，2026-11-14，Bowen 定的规则）
- 同一个合伙人、同一个系列：调入（随单拿的 + 往来他给我的）和调出（他拿走的）**一根抵一根，不管单价**。抵掉根数 = 两边小的那个；抵掉的钱按那一边的平均单价从两边各减掉，剩下的照原价。订货不参加
- 一个函数 `xOffset(gs, ts)`，所有算余额的地方都用它：`ledgerFrom`（对账单、财务页应付行 ledgerNet、复制给合伙人的文字）、合伙人页 `ptBal = -ledgerNet`、记往来的「之前/之后」、结账弹窗（只在勾选的里面抵）、改单价的预览
- 对账单（Bowen 说「互抵」一栏看不清抵完还剩什么 → 改版）：钱都在「按系列算」：每个系列一行「调入 3 · 调出 2 · 抵 2」+「调入/调出 还要结 N 根 ±$」（xOffset 的 rows，serIO/serRest）→ 订货 → 合计 → 「明细 · 按日期（只记货）」不写钱 → 预定。复制给合伙人的文字同样结构；结账弹窗逐行写「抵完还要结」。结账记的 amount 是互抵后的
- 当场换货：`xferEff(t)`（一笔往来自己算互抵）= 0 就自动关单（以前要两边钱一样）；往来列表/记录里一笔的金额也用 xferEff
- 纯计算，不改数据，新旧结构一样。测试 `tests/test_offset.py` 33/33（编的数据，GitHub 上也跑）

## 对账单写「谁欠谁」+ 结账付款方式（fix-ledger-words，2026-11-16）
- Bowen：「还要结 N 根」「+/−」看不出是他欠我还是我欠他 → 钱一律写「你欠 X」「X 欠你」，不写正负号
  - `owedTxt` = 「你欠 X」/「X 欠你」/「跟 X 两清」（财务页、合伙人页、对账单、改单价都用它；以前是 应付/应收）
  - 对账单**排法不变**（Bowen 试过两组大色框，嫌杂，要回以前的小标签 + 带颜色的数字）：按系列算每行小字「你拿他 3 根 · 他拿你 2 根 · 抵掉 2 根」，
    下面［你欠他］橙 /［他欠你］绿 小标签 +「N 根」+ 带颜色的钱；合计框「你欠他 · 拿的货 / 你欠他 · 订货 / 他欠你 · 拿的货 → 你欠 X」。明细的「调入/调出」标签照旧（只记货）
  - `debtSplit(xOffset rows)`、`serIO(r, me)`、`serLeft(r)`；结账弹窗分「你欠 X」「X 欠你」两行 +「= 你给 X $」/「= X 给你 $」
  - 复制给合伙人的文字是 Bowen 的口吻：「我欠你 / 你欠我 / 两边一抵：你给我 $」；一次复制几个人时写名字
- 结账付款方式：以前是最下面的下拉框、不能分开付 → 一排小标签（跟下单一样，`name="f-payr"`，再点取消）+「现金+转账」（`mixRowHtml`/`readPay`，存 `payment/pay_cash/pay_other`，
  pay_cash 是实付里的现金）；记录上用 `settlePay(s)` 写「现金 $10 + PayID $20」（合伙人页、导出）。不强制选
- 钱怎么算没动。测试 test_offset（53）、test_xfer_price
## 订货单「点口味 + 粘贴清单」（feat15，2026-11-15）
- 新建/编辑订货（2026-11-15 去掉了「供货人 / 备注」框和底部长说明，以前的 note 保存时照旧保留）：先「指定口味」：按系列的口味格子（跟快速下单一样，点一下 +1、「−」减一、格子上显示已选根数和现在库存，可搜中英文）→ 下面每行「根数 / 单根成本 $」→「选中的每种都订 N 根」→「整系列每根」成本。「只知道系列，口味到货再分」收进折叠（有系列行时展开）
- 「粘贴清单」：`public/orderparse.js`（`FBParse.parseOrder(text, items, {series})`，浏览器 + node 都能用，sw.js SHELL 里有）。认出来的按清单根数加进来（已选的改成清单的数），系列是猜的、没写根数、没认出的分别列出来
  - 规则：一行只写系列 = 下面几行的系列，只在这个系列里找（对不上宁可认不出）；英文逐词比（拼错一处/两个字母打反算对）、中文名包含或差一个字；长名字优先；有词对不上又有更长的名字包含其余词 → 不猜；同名口味跨系列 → 上文系列 > 这段文字多数口味的系列 > 界面当前系列，标「猜的」
  - 测试 `node tests/orderparse_test.js [真实 fixture]`（写法逐条 + 300 份随机订单盲测，认错必须 0）；`tests/test_po_quick.py` 26/26（旧/新结构）。真实口味表盲测 5×500 份 100%；加重噪声（错两处、漏一个词、夹废话）认对 93%、认错 0.3–0.4%（都是漏词后正好变成另一个真口味）

## 弹出页（2026-11-15）
- `openSheet` 打开时 `lockPage()`（body position:fixed + top=-scrollY），`closeSheet` 时 `unlockPage()` 回到原位；`.sheet-card`/`.sheet` 加 `overscroll-behavior: contain`。以前弹出页滑到底会带着一级页面一起滑
- 自动聚焦跳过日期框/下拉框/勾选框（iPhone 上一聚焦就弹滚轮）；`openSheet(..., { focus: false })` 整页不聚焦（订货单用）
- 订货单日期默认今天，不显示框：底下「订货日期：今天 · 改」。测试 `tests/test_sheet.py` 10/10（旧代码 5 项不过：后面页面 600 → 3025）
- Bowen 说弹出页「质感」以后再优化，先落实功能

## 镜像（Claude 里看 App 界面，2026-11-15，替代 Claude 版）
- artifact「FB 记账镜像」https://claude.ai/artifact/5adhRecZNQHzxdv8zs8gP3（slug 2516b6e0-e04e-4ea9-afc7-e4415ffde092；能力 db + user + mcp Google Drive search_files/download_file_content）
- **自动生成，不是第二份代码**：`python3 tools/build_mirror.py <out.html> [--preview "说明"]` = public/index.html 原样 + v2.js + `tools/mirror_shell.js`；
  只做机械替换（window.claude.use → __M.use；#settings → #shezhi，claude.ai 保留了 settings）。用 claude-artifacts 的 publish_files 发布到上面的 slug
- 外壳：店主打开就从中转站 `最新数据.json` 同步（开着时每 30 秒、切回页面时再查，文件没变不下载），只写变了的记录（指纹 meta/fp_<集合>，含 log）；
  **不抄 meta**（文件里 meta/schema=2，抄了会去读 v2_*），镜像里 App 走旧样子；写 meta/backfill done 免得补操作记录
- 业务代码拿到的 db 只读：写入一律 reject（code read_only），顶上提示「镜像只读」；备份、数据结构升级隐藏
- **每次「同步到 App」后重新生成并发布镜像**（不带 --preview）。**预览新功能**：在功能分支上 `--preview "这次改了什么"` 生成、发布到镜像，
  顶上黄条写明「还没同步到 App」；Bowen 看完说「同步到 App」→ 上线 main → 再发布一次不带预览的
- 测试 `tests/test_mirror.py [fixture]`：同一份数据，镜像里 App 代码算出的所有数字 == 手机 App（golden.py）算的；只读；增量同步只写变了的；GitHub 上用编的数据跑

## 打开要快、读到一半不显示（fix-fast-start，2026-11-16）
- Bowen：打开先白屏、等很久（数据明明在手机里）；没读完就去库存「复制口味」，复制出来的数字不对；客户里找不到老客人 Valentine（数据里在：11-02 有他一单）
- 实测（真 SDK + 真本地数据库 + 真 Service Worker，信号很差）以前 5 秒以上才出数字：sw.js 页面网络优先 3 秒超时 + 登录等 1.5 秒 + 启动先问云端数据结构版本（Firebase 等云端最长 10 秒）。现在 0.5–0.8 秒
- 读到一半：以前口味一到 `S.loaded` 就是真，v2 的 onChange 没 ready 也把一半的结果交给页面 → 库存显示 0 / 少算、客户缺人、复制口味复制错。
  现在 `mark()` 记 9 类（口味、流水、订单、支出、订货、结账、往来、客户、跟进）都到了 `S.loaded` 才 = 15；v2 没 ready 不换 S；「复制口味」没读完就拦住
- shim `listen()`：本地应该有、却是空的（新手机 / iPhone 清过存储：本地 0 条但上次整份对账有 n>0 条，或从没对过账）→ 先不交「空」，等云端整份读完一起给（最多 20 秒，没网不等）
- **跟云端对上没有**：这次打开后每类记录都收到过云端回应 = 对上了，记 localStorage `fb-synced:<uid>`。还没对上且上次对上在 10 分钟前 → 标题下 `#stale-bar`「正在跟云端对 / 没网 · 现在显示的是这台手机 HH:MM 存的数据」；本地数据库用不了时写明「每次都要从云端整份下载（所以慢）」。`window.__fbSyncInfo()` 排查用
- 「有新版 · 点一下更新」：App 本身从存的打开，所以点了以后等新的 Service Worker 生效（最多 8 秒）再刷新
- 测试 `tests/test_fast_start.py` 12/12（编的数据，GitHub 上也跑；旧代码 5/12）：假 Firebase 让订单/流水晚 1.5 秒到；真 SDK 用 `--host-resolver-rules` 把 Google 指到「连得上不回应」的端口（**不要用 Playwright 拦请求**：一拦就带 cache:no-store，Service Worker 的「先用存的」测不出来）
  `tests/mockfb.js` 加了 `__MOCK_SLOW = {集合: 毫秒}`

## 口味排行 + 客户名字候选（feat-rank，2026-11-16）
- **口味排行**（库存页「补货建议」下面的折叠块 `#rk-sec`）：`flavourRank(days, ser, by)` 只看 `S.orders`：已卖出的单（预定不算）、日期在最近 N 天；每个口味「被几单买过」（一单里同口味只算一单）和「一共几根」。
  默认按单数排（Bowen：不能只看根数；真实数据里一个批发客人两单 110 根，按根数排前几名全是他），可改按根数；7/14/30 天、按系列；一单 ≥5 根且占这个口味一半以上 → 写「其中一单 N 根（客人）」；右边写现在能卖的根数 / 没货。
  选的天数、系列、排序记在 localStorage `mk-rank`。纯计算，不改数据
- **客户名字候选**：`wireCustSug`/`custSuggest`：下单表、记跟进的客户框打字时，输入框**上面**列出以前的客人（`customerBook()`，名字包含就算、不分大小写，最多 4 个，写买过几次），点一下填上并触发「回头客」。
  以前是 datalist：iPhone 上常常不显示（合伙人框早就因为这个改成按钮了）。放上面是因为 iPhone 键盘弹出时输入框贴着键盘，放下面会被挡；候选冒出来时用 visualViewport 把输入框留在键盘上面
- 顺手：预定后的提示、「只是预定」那行字缩短；shim 没有本地数据库又没网时 20 秒后把空结果交出去（以前会一直「正在读取」）
- 查过没问题、所以没动的：①「常用」格子按库存多少排：用 11-03 以来 150 次点选回放，改成按卖得多少排并不更好（平均第 9.7 格 vs 10.4 格）②点口味、切页面的反应时间（电脑慢 4 倍模拟：点口味 52 ms、切页 ~110 ms）③320/375/390 宽度没有横向溢出 ④真实数据独立重算 1720 项一致、守恒成立 ⑤两个人改同一条记录：266 条里只有 1 条
- 测试 `tests/test_rank.py` 38/38（编的数据，旧/新结构，GitHub 上也跑）

## 财务「每周」（feat-weeks，2026-11-17）
- Bowen：财务要能看每一周，不只是本周。period 多了 `"w:<周一日期>"`（以前的某一周），`"week"` 仍是本周；`inPeriod`、`plabel()`（标题文字，以前是 PERIOD_LABEL[period]）都认它
- 试过两版 Bowen 都不要：竖着的一周一行列表、左右滑的柱子条——都在净赚和「每天」之间多出一大块。他要的是：一点开就是本周总数，往下一划就是每天每一单
- 现在**不加新的一行**：选「本周」时，净赚那一块（`#f-hero`）右上角 ‹ ›（`#f-wkarr`，本周时 › 灰着）；在这一块上左右滑也能换（往左滑 = 下一周，跟翻页一样；横向 >50px 且比竖向大 1.5 倍才算）
  - `stepWeek(dir)`：换 period、重算、`haptic()`、这一块轻轻滑进来（prefers-reduced-motion 时不动）
  - `haptic()`：安卓 `navigator.vibrate(8)`；iPhone 没有 vibrate，点一个隐藏的 `<input type=checkbox switch>`（iOS 18 Safari 会轻震；没在真机上验过）
  - 欠合伙人的那一块（`#f-owe`）试过挤成一行，Bowen 说不好点 → 一个人一行（跟以前一样）
  - 数字就是 `finBook(inPeriod)`，跟别的时间范围一个算法
- localStorage `mk-period` 只记 week/month/…，选了以前某一周下次打开回到本周
- 测试 `tests/test_weeks.py` 26/26（编的数据，旧/新结构，GitHub 上也跑；has_touch + 合成 TouchEvent 模拟滑动，stub navigator.vibrate 数震了几下——stub 的 evaluate 字符串末尾要加 `; 0`，不然 Playwright 会把那个函数执行一次）
- 同时给 Bowen 看过三个苹果风格预览（iOS 原生 / 玻璃 / Bento），他说都不如现在清楚，不用。他要「清晰且好看」：在现在这版上改，保留框线、粗数字和对比度

## 客人少给 / 多给（feat-cust-bal，2026-11-17）
- Bowen：客人结账时少给了（比如忘了配送费）或多给了，要记下来；下次跟这个客人有单时提醒收回来 / 少收
- 订单字段 `bal = [{ amt, why, kind, date }]`：amt > 0 = 这单之后客人还欠你，< 0 = 你欠客人；kind：`diff` 这单少给/多给、`back` 这单收回/抵掉上次的、`waive` 不追了。
  一个客人欠多少 = `custBal(name)` = 他所有单（名字不分大小写）的 amt 加起来。**收入、净赚照订单合计算，不受影响**（应收/应付的思路：少给的那 $30 算在那单收入里，下次收回来不算新收入）
- 界面（`balHtml` + `wireBal(o, getName, canTake)`，放在客户名字下面）：
  - 「客人少给 / 多给了钱？」展开：少给/多给 + 差多少 + 为什么（配送费没给 / 没有零钱 / 抹零）；没写客户名字不让存
  - 这个客人有没两清的：提醒框「X 上次少给你 $30 / 上次多给了你 $20」+ 日期和原因 +「这单一起收回来 / 这单少收抵掉」，勾上后合计下面写「这次实际收 $90（合计 $60 + 上次少给的 $30）」
  - 记一笔卖出、编辑已卖出的单（事后补记）、结算预定（选付款那页 `payPickSettle` 和要填价的 `settleForm`）都有；预定还没付钱：上次的只提醒，不能当场抵
  - **预定上也能记**（feat-bal-resv，11-17 Bowen：「在预定那里点编辑看不到」）：编辑预定有「客人少给 / 多给了钱？」，存在预定的 bal 上；卡片标「这单少给 $10：…」；
    合计下面写「这次实际收 $50（合计 $60 − 这单少给的 $10）」（`wireBal` 的 tot 现在 = 合计 − 这单的 diff + 收回上次的）；`custBal` 不算预定上的（结算了才算这个客人欠的）；这单记了 diff 时点「结算」也先弹出选付款那页
  - 预定已经选好付款方式时点「结算」本来是直接结；这个客人有没两清的 → 改成先弹出选付款那页（不然提醒看不到）
  - 客户页：那一行标「少给你 $X / 多给了 $X」；点开有原因 +「不追了」（点两下，不用浏览器确认框）= 在他最后一单上记 waive；历史里每单写「少给 $30：配送费没给 / 收回 $30」；预定卡片标「上次少给 $30」
- 新结构：订单上的额外字段原样存进 v2_orders，测试里迁移再算回来一字不差
- **多给的原因 + 送我的**（feat-gift，11-18 Bowen：选了多给，下面那些还是少给的；有的客人多给就是送我的）：原因小标签分两组 `data-for="1"`（配送费没给 / 没有零钱 / 抹零）和 `data-for="-1"`（转多了 / 没零钱找，`BAL_WHY_OVER`），跟着少给/多给换，提示、占位字也换（`syncK`）。
  选多给多一行「这钱要还他吗：下次还他（默认）/ 送我的，不用还」→ diff 条目加 `gift: true`：`custBal` 跳过（不算你欠他、不提醒、客户页不标），卡片写「这单多给 $10 · 送你的」，买过什么写「多给 $10（送你的）」。收入、净赚照旧不受影响。测试 `tests/test_gift.py` 30/30
- 测试 `tests/test_cust_bal.py` 65/65（编的数据，旧/新结构，GitHub 上也跑）

## 付款方式统一 + 订货单「一起改」放下面（feat-pay-po，2026-11-17）
- Bowen：「结款的时候为什么没有一部分现金、一部分转账」——订货结款还是下拉框、只有 4 种。查下来还有 6 处同样（代送费、改已卖出的单、结算要填价的预定、合伙人拿货·卖出、记往来当场付、合伙人拿货/我拿货当场付）
- 现在**所有**收钱/付钱的弹窗用同一个：`payPick(o)`（一排小标签 + 现金+转账 + `mixRowHtml`，`id="f-paychips"`）+ `wirePay(getTotal)`（再点取消、现金框跟着显示「现金 $X + PayID $Y」）；存的时候一律 `readPay(required, total)` → `payment / pay_cash / pay_other`。
  不再有 `<select id="f-pay">`、`needPay`、`payOptions`（test_pay_mix 会查）。下单、选付款结算预定、跟合伙人结账那三处是早先自己写的小标签，行为一样，没动
- 订货单存 `payment/pay_cash/pay_other`，列表写「已付 11月17日 · 现金 $100 + PayID $200」（`payWords(x, total)`）；新结构订货单的额外字段原样存得住（测试迁移再算回来一样）
- 订货单：以前「整系列每根 $」在每个系列框头上、「选中的每种都订 N 根」在最下面，Bowen 说应该放一起 → 系列框头只剩系列名 + 根数；所有口味下面一块「选中的一起改」（`#f-bulk`）：
  每种都订 N 根（选了 2 种以上）+ 每个有 2 种以上口味的系列一个「Bar Pro 每根 $」（`#f-serp`，系列没变不重画，免得打字时丢焦点）
- 测试 `tests/test_pay_mix.py` 49/49（编的数据，旧/新结构，GitHub 上也跑）；test_po_quick 改用 `#f-bulk input[data-sr]`

## 预定备注写在概览上、客户资料不填区（feat-resv-note，2026-11-17）
- Bowen：预定里写了备注（什么时间、什么地方见面），回到预定概览看不到 → 以前备注只在点开卡片后才显示。现在没点开的卡片上就有一行 `.rv-note`（整段、能换行）；点开后不再重复。
  没写客人名字、备注被拿来当名字的，不再多写一行。编辑有备注 / 跟进的预定时「更多」直接展开
- 「客人信息里各种区、各种地方没必要」：记单 / 编辑 / 结算的折叠只剩「下次跟进」（以前「客户资料：区、来源、跟进」），记跟进、客户资料也拿掉「区」。
  查真实数据：154 单里只有 2 单填过区；「从哪来的」33 单全是自动填的「回头客」。以前填过的区 / 来源**照旧留在记录上**（`readCust(o)` 从原记录带过去，客户资料、跟进同样），只是不再显示；来源照旧自动：这个名字以前有单 → 「回头客」
- 测试 `tests/test_resv_note.py` 40/40（编的数据，旧/新结构，GitHub 上也跑）

## 打开先用上次存的、复制口味放标题右边（feat-fast-open，2026-11-18）
- Bowen：打开最常做的就是复制口味，可每次白屏 3–4 秒，按钮还要往下找。
- 实测（`/home/claude/audit/bench/startup.py`：真 SDK + 真本地数据库 + 真 Service Worker + 真实数据量 900 多条，CPU 降速）：以前降速 4 倍出数字 2.0–2.2 秒、8 倍 4.2 秒（信号差时偶尔 9 秒）——
  时间主要花在 Firebase 启动本地数据库、读出全部记录；页面本身算一遍只要 0.3 秒（8 倍降速）
- **快照**：数据读完、之后每次变了（2 秒防抖，切到后台时马上）把页面用的 9 类（S.items/orders/moves/expenses/purchases/settles/transfers/customers/followups，旧样子，新结构下是现算好的）存进 localStorage `fb-snap:<uid>`（uid 取 `fb-last-user`；真实数据约 330 KB）。
  下次打开在 data 那段之前同步读出来，`S.loaded = 15`、`snapOn = true`，马上 render → 能看、能复制口味。Firebase 读到的先放 `R`，9 类都到了 `Object.assign(S, R)` 一次换掉（`mark()`），不会一半新一半旧。
  `snapOn` 时 `needDb()` 拦住保存（「正在读手机里的数据，一两秒后再点保存」）、`migCheck`、补操作记录也等。快照的数据结构版本跟 `fb-schema` 对不上就不用。存不下就删掉，照旧等 Firebase
  - 结果（同一台电脑）：降速 4 倍 1.0–1.1 秒、8 倍 1.7–2.0 秒出数字；不降速 0.3 秒。新手机 / 清过数据第一次打开照旧
- xlsx（近 1 MB）不再每次打开都加载：`needXLSX()` 点备份 / 导出时才加；sw.js 照旧预存。Firebase、shim 等脚本从 `<head>` 挪到 `<body>` 最后（build_mirror.py 跟着改成页头页尾都找）
- 「复制口味」：从库存一览那一栏（快速下单格子下面）挪到标题右边 `header.top #inv-copy`，只在库存页显示
- 测试 `tests/test_snapshot.py` 22/22（编的数据，旧/新结构，GitHub 上也跑：第二次打开时假 Firebase 每类慢 2.5 秒，先显示上次的 7，读完一次换成 10）

## 跟进重做、按节奏自动提醒、客户买过什么竖着排（feat-followup，2026-11-18）
- Bowen：①跟进只能「已发信息 / 不用跟了」一次，客人说下次再说就没法往后排 ②有的客人不知道几号跟进 ③「这个客人很热情、每几天来一次」——时间到了 App 要自己提醒 ④客户点开买过什么格式很乱，要跟合伙人对账单一样按系列竖着排 ⑤客户页除了预定，别的都没用
- **往后排** `laterForm(kind, id)`（kind：o 订单上的跟进 / f 单独的跟进 / a 自动提醒）：「这次怎么说的」+ 下次哪天（`whenHtml/readWhen`：不定 / 明天 / 3 天后 / 一周后 / 两周后 / 选日期；自动提醒的多一个「按他的节奏」、没有「不定」）。
  联系记录 `touches: [{date, what}]`（最多 20 笔，在跟进 / follow_up / 客户资料上），列表写「上次联系 11月16日：他说下周」；往后排会清掉 contacted_at（「已发信息」也记一笔）。记跟进的日期默认「不定」，记了 7 天还没定会写出来
- **按节奏自动提醒**（`rhythmOf / autoFUs / autoRow`，跟进列表 `#fu-list` 下面，标题改「要联系的客户」）：节奏 = 客户资料 `every`（天；0 = 不用提醒）；没设就按他的记录：买过 3 天以上，相邻间隔中位数（最少 3 天）。
  只买过 2 次不算（真实数据里两天连着买的人会被算成「3 天一次」）。上次 + 节奏 − 1 天起出现；有预定 / 有跟进的不出现；按记录算的、超过 30 天也超过 3 个周期没来的不出现（你设的照样提醒）。
  往后排存在客户资料 `next`；他之后又买了（上次买 ≥ 最后一次联系）就不管 next。行上写：该来了 · 比平时晚了 N 天 / 节奏和上次哪天 / 常买前 3 种 + 现在有几根 / 你在资料里写的「关于这个人」。按钮：他要了·记预定 / 联系过了·往后排 / 不用提醒他 / 改节奏
  - 拿真实记录回测（11-18）：照每个人自己的中位数猜下一次，10 次里 6 次差 2 天以内，照所有人的平均（8 天）4 次
- 客户资料加「大概多久买一次」：按他的记录（大概 N 天）/ 每 3 天 / 每周 / 每两周 / 每月 / 不用提醒 / 自己填；保存时带上 next、touches（节奏改了清掉 next）
- **custPatch(c, patch)**：改客户资料几个字段要整份写回——`wrapRef` 的 set 不认 `{merge:true}`（只给几个字段会把备注、类型冲掉，测试抓到的）
- 客户点开：买过什么 = `.cu-hist2`：日期 + 金额一行，下面每个系列「Bar Pro 3 根」，再下面每个口味「Grape Ice ×2」（缩进）；顶上「一共 Bar Pro 6 根 · Ali 3 根」+ 节奏、下次大概哪天。不再显示来源
- 客户页：4 个统计框缩成一行「N 个客户 · 回头客 N（%）· 平均每人 $」，放在「全部客户」标题下
- 测试 `tests/test_followup.py` 44/44（编的数据，旧/新结构，GitHub 上也跑）

## 预定卡片上「配送 / 自取」（feat-handoff，2026-11-18）
- Bowen：预定板块每个客人边上要有配送或自取的小标签。订单字段 `handoff`（"配送" / "自取"）；`handoffOf(o)`：有记就用；没记的有配送费 = 配送、备注里「自取 / 自提 / 来拿 / 来取 / pick up」= 自取、「送到 / 送货 / 配送 / deliver」= 配送；都没有 = 不知道
- 卡片：客人名字右边一个小按钮（配送 = 绿底白字，自取 = 白底黑框，不知道 = 虚线「配送/自取？」），点一下就换（没写 → 配送 → 自取 → 配送），`preventDefault` 不展开卡片
- 记单 / 编辑预定：配送费上面「配送还是自取」两个小标签（`hoChips/readHo/wireHo`，再点取消）；填了配送费、还没选的自动选「配送」。不强制选
- 测试 `tests/test_handoff.py` 24/24（编的数据，旧/新结构，GitHub 上也跑）

## 预定交货时间 + 按时间排（feat-meet，2026-11-18）
- Bowen：时间别写在备注里，单独一栏放在客户下面；预定页按时间排好
- 记预定 / 编辑预定：客户那一栏下面「什么时候交货（见面）」（`meetHtml/readMeet/wireMeet`）：今天 / 明天 / 后天 / 选日期（再点取消）+ `<input type=time>` 几点；都可以不填，只填几点 = 今天。没勾「只是预定」时藏起来、不存
- 订单字段 `meet_date`（YYYY-MM-DD）/ `meet_time`（HH:MM）；卡片 `.l-date` 写 `meetTxt(o)`：「今天 18:00」「明天 15:00」「11月20日 周四」「已过 · 11月17日 10:00」（今天绿、过了橙），没定的写「11月17日 记 · 没定时间」
- 预定列表排序：定了时间的按 `meetKey`（日期 + 时间，没写几点排当天最后）从早到晚，没定的在后（新记的在前）。`resvAlloc`（库存先给哪单）没改，还是按记单日期
- 以前写在备注里的时间没自动搬过来（备注里只写了「下午四点」没写哪天），要 Bowen 点编辑选一下
- 测试 `tests/test_meet.py` 22/22（编的数据，旧/新结构，GitHub 上也跑）

## 记单表单精简（feat-simple-form，2026-11-18）
- Bowen：少给 / 多给是交货时临时发生的，记单时不可能知道 → 新记的单（记一笔 / 记预定）不放「客人少给 / 多给了钱？」（`balHtml(o, noDiff)`），只在编辑预定、结算、改已卖出的单里有；「上次少给 / 多给」的提醒照旧
- 「更多」里东西太多：备注直接放在合计下面（两行框，占位「在哪见面、其他说明」）；「更多：日期、下次跟进」只在记卖出时有，记预定 / 编辑预定藏起来（日期照旧存，编辑时原来的下次跟进照旧保留）
- 测试：test_cust_bal 67、test_resv_note 42、test_meet 24

## 少给的「不用收了」+ 收款按实际收到的（feat-bal-cash，2026-11-19）
- Bowen：①预定里只看到少给，看不到「送我的」（之前只有选了多给才出现）②有时客人少给 $20 是因为上次我多收了他 $20，下次不用再收 ③少给 $20，财务「收款」里现金还写 $60，应该写 $40；利润不用砍（下次会还）
- 少给 / 多给选了任一边就出现一行（`#f-giftrow`，问题 `#f-giftq`、两个选项文字跟着换）：少给「下次要收回来吗：下次收回来 / 不用收了（比如抵上次多收的）」，多给「这钱要还他吗：下次还他 / 送我的，不用还」。选第二个都存 `gift: true`（不算谁欠谁、不提醒），卡片写「· 不用收了 / · 送你的」
- `balCash(o)` = 这单实际收到的钱跟合计差多少 = −Σ(diff + back 的 amt)（waive 不动钱）。`payParts(o, amt)` 用它：财务「收款」、每天的收款、单子上的付款标签（`payBadgeO` 有差额时写「现金 $40」）都按实际收到的；现金+转账的差额先从转账那部分扣。**收入、净赚照旧按合计**
- 测试 test_gift 48/48

## 预定表单再整理（feat-form-tidy，2026-11-20）
- Bowen：按钮重复、太土；页面要整洁。改成：
  - **配送 / 自取不用选**：`handoffOf(o)` = 有配送费 → 配送，没有 → 自取（以前的 handoff 字段、按备注猜都不要了）；卡片上的标签只显示、不能点；表单里没有这两个按钮
  - **交货**：去掉今天 / 明天 / 后天那一排，日期框默认今天 + 几点（并排）；下面**见面地点**小标签（`placeList()` = 以前订单上用过的 `place`，用得多的在前，最多 10 个；再点取消；「＋ 地点」打新的，存在这单上以后就有了，两台手机都看得到，不用另外设置）。卡片名字旁边写地点（`.rv-place`）
  - **少给 / 多给**：去掉「下次要收回来吗 / 这钱要还他吗」两选一，只剩一个「下次核对」小按钮（`#f-track` 勾选框，点亮变绿），**默认不亮** = `gift: true`（只记在这一单上，不算谁欠谁、不提醒）；点亮才找回。卡片：点亮的写「· 下次核对」。以前存的没有 gift 的照旧算要找回
  - 新记单（记一笔 / 记预定 / 库存页购物车预定）都不放少给多给，只在编辑预定、结算、改已卖出的单里有（v29 就是这样，Bowen 11-20 又强调了一遍）
- 测试：test_handoff 10、test_meet 32、test_gift 46、test_cust_bal 67（diff 助手点亮下次核对）

## 合伙人名字按钮重复（fix-pname-dup，2026-11-20）
- Bowen：合伙人拿货那边选名字的按钮出现两次。原因：`enhancePartnerInputs()` 已经给每个 `input[list="f-pnames"]` 下面加一排名字按钮（`data-pname`），我拿货 / 他拿货（`partnerTakeForm/partnerGiveForm`）又自己加了一排 `#f-pchips` → 拿掉自己那排，高亮改用 `inp.__syncChips()`。**以后新弹窗的合伙人框只要 `list="f-pnames"`，别再自己加按钮**
- 测试 `tests/test_pnames.py` 16/16（订货、记往来、合伙人拿货·卖出、我拿货、他拿货每个名字只出现一次；旧代码 12/16）

## 订货换货（feat-po-swap，2026-11-20）
- Bowen：订的货有些没到，供货人会换成别的口味或别的系列。还没到齐的订货单上多一个「换货」→ `swapForm(pid)`：
  上面列还没到的每一行（只能换没到的部分，「没到的全换掉」一键填满）；下面搜口味 / 选系列（「只知道系列，口味到货再分」）填换成几根；每根成本默认 = 换掉那几根的平均，可改；底下写「换掉 N 根 → 换成 M 根」和订货单金额多/少多少
- 保存：lines 换掉的减掉（没到过的减到 0 就拿掉，到过的留着）；换成的已有同一口味/系列就合并（单价按根数加权）；total 重算；`swaps:[{date,at,out:[{k,t,qty}],in:[{k,t,qty}],unit_cost}]`；旧结构 po_id 那笔支出跟着改；已到货的成本不动
- 订货单上一行「11月20日 换货：A ×10 → B ×4、C ×6」；在途、登记到货跟着变。新结构 swaps 跟着订货单源头存
- 测试 `tests/test_po_swap.py` 24/24（编的数据，旧/新结构，GitHub 上也跑）

## 要联系的客户重排、重点客户、见面地点（feat-place-fu，2026-11-21）
- Bowen：跟进的顺序要按日期从近到远；跟进板块很难用；要见面地点（标签打在客人身上、写好地址和停哪一点就复制）；客人说「下午几点到几点联系」也要体现在预定上；一次买过一盒（8 根以上）的零售客要重点跟
- **要联系的客户**（renderFuResv / fuRow）：手动跟进（openFUs）+ 自动提醒（autoFUs）合成一个列表，**离今天近的在上面**：今天 → 明天 → 后天 → 过了的（刚过的在前，「已过 N 天」橙）→ 没定日子的；三天以后的收进「以后要找的 · N 个」，到了前两天自己出来。
  （第一版按日子从早到晚，过期几周的重点客户把上面占满了，Bowen 看不到今天明天要找的 → 改成 near()）
  每条是收起来的 details：哪天 · 名字 · 重点 · 地点 + 一行为什么找他（+ 几点方便联系）；点开才有四个按钮：记预定 / 联系过了 / 不用跟了 / 改（data-fu-* / data-au-* 跟以前一样）。「已发信息」并进「联系过了」（laterForm：常用说法 发了信息没回 / 他说过几天 / 他说下周 / 现在不要）
  - 不列：这个客人现在有预定，或记跟进以后他又买过（按订单 at 比 created_at / 订单上的跟进比那一单的 at）。只是不显示，数据不改
  - 自动提醒约好了哪天再问（customers.next）还没到的也列（在「以后」里），以前是不显示
- **重点客户**：customerBook 的 box = 一单最多几根（已付款），vip = 资料 vip true，或（vip 不是 false 且不是批发且 box ≥ 8）。客户资料「重点客户」勾选跟自动算的一样就不存（vip 只存跟自动不一样的）。
  没有自己的节奏（没设、买过不到 3 天）的重点客户按 14 天提醒（rhythmOf.boxDef，BOX_EVERY；真实记录：用得最快一天 0.5–0.67 根，一盒约 3 周）。客户页「重点客户」最久没买的在上面
- **见面地点**：`meta/places = {list:[{name,text}]}`（中转站、备份都带着；镜像 mirror_shell 单独抄 meta/places；import.html 恢复时一起恢复；快照 SNAPF 有 places）。
  标题右边「地点」（库存、客户页）→ 每个地点「复制」= 复制 text（发给客人的地址、停哪），点名字改 / 删；改名字时客户资料 place、还没结算的预定 place 跟着改
  - 客户资料：place（一般在哪见面）、call = "16:00-18:00"（一般几点方便联系，哪头都可以空，callTxt →「下午 4–6 点」，18 点还叫下午）
  - 记预定 / 编辑预定：写了客人名字自动带上他的地点、联系时间（自己点过地点就不动）；存预定后新地点进地点库、客人没有地点标签就打上、联系时间记到客户资料（afterMeet）。预定字段 call_win
  - 预定卡片：没写几点 =「今天 · 暂未确定时间」，下面一行绿字「下午 4–6 点联系」；地点 = 预定的，没有就用客人的；点开有「复制地点」
- 测试 `tests/test_place_fu.py` 72/72（编的数据，旧/新结构）；test_followup / test_meet / test_mirror 跟着改

## 其他成本账本（feat-cost-book，2026-11-21）
- Bowen：配送的邮费、Facebook 广告费这些要算进去，作为一个账本。真实数据里 68 笔支出全是进货成本，以前的「记一笔支出」（下拉框选类别）从来没用过
- 财务净赚那块：「货的成本」只算货（以前「成本」= 货 + 费用）；下面一行按钮 `#f-oc`「其他成本 $X · 广告费 $a · 邮费 $b　账本 ›」
- `costForm(id, back)`：「记成本」（原「记一笔支出」）/ 改一笔。类别 COST_CATS 邮费 / 广告费 / 油费 / 包装 / 其他 一排标签（必须选；旧类别如「推广」编辑时多出一个标签）；「上次 $X」一点就填金额；说明框按类别提示；改的时候「删掉这笔」点两下。
  每天明细里点非进货成本的「编辑」（expenseForm）也走这里；进货成本照旧走 expenseForm
- `costBook()`：跟着财务选的时间段（本周 / 本月 / 上月 / 今年 / 全部），一共多少、按类别标签（点了只看那一类）、一笔一行点开改；今年 / 全部按月分。存完 / 删完回到账本
- 存的还是 expenses（category 不是「进货成本」），净赚照旧扣（finBook 的 opex），新旧结构一样
- 标题右边按钮 `.hd-btns` margin-top 34px：右上角同步状态里的「中转站待更新 ↻」能点，以前「地点」离它只有 10 像素
- 测试 `tests/test_cost_book.py` 46/46（编的数据，旧/新结构）；test_v2_diff 第 8 步要先点类别

## 补货单（feat-restock2，2026-11-22，替代「补货建议」）
- Bowen：一次补一个系列 20 盒（一盒 10 根、一盒一个口味），200 根一般一到两周卖完；口味看供货商当时有什么；没进过的口味他自己拿一盒试，算法不管
- **回测结论（11-18 真实数据，脚本当时在仓库外）**：一款一周只卖 0–5 根。用过去给同系列口味排名 vs 之后两周实际，排名相关 ≈ 0（旧算法 7 天、新算法 14/21/28 天都一样）；
  5 周数据前后两半排名相关是负的（Ali −0.22、Bar Pro −0.49）→「这周卖得好」大多是噪音，重压热门不可靠；所以往系列平均拉得狠（RS_PRIOR 14 天）、看 8 周
  - 11-14 Ali 200 根那次：算法分法跟 Bowen 实际的很接近；彩虹糖他给 3 盒、到货 4 天卖 9 根，算法只给 1 盒（它一半销量是一单 8 根被压成 3）→ 补货单是起点，他 + / − 改
  - 之前 8 周 Ali 大部分口味只有十几天有货 = 断货是常态
- `rsModel()`：最近 RS_WIN 56 天、只算有货的日子（那天开始有货 / 到货 / 有卖出）、合伙人拿走的不算；
  **热不热按「被买了几次」（几单，一单买 10 根也只算 1 次；feat-ask-form 起，以前按根数封顶 3）**：orate =（几单 + 14 × 系列平均）÷（有货天数 + 14）；
  换成根数 rate = orate × 系列平均一次买几根（一单最多算 3）；一盒几周 = 10 ÷ (rate × 7)：≤1.5 卖得好 · ≤3 一般 · ≤6 偏冷 · 更久且有货满 21 天 很冷；有货不满 14 天 =「数据少」且最冷只算一般；从没进过 = 没卖过
- `rsAlloc()`：这批大概卖几天 = (N 盒 + 系列手上的) ÷ 系列每天卖多少，夹在 7–21（rsDays）；每款 λ = rate × 天数（跟供货商有几款无关）；
  一盒一盒给「多这一盒在这些天里多卖出最多」的（泊松期望 poisMin）；偏冷最多 1 盒；很冷、没卖过不分；多一盒多卖不到 2 根 = 这批要卖更久 → 天数 ×1.15 再分（不堆在一款上）；盒子一定分满
- 库存页「补货」：系列标签、按档列出（一盒约几周卖完 · 8 周有货几天卖几根 · 数据少 · 剩几根）、「做补货单」→ `restockSheet(ser)`：补几盒（默认 20）、勾掉供货商没有的、
  粘贴供货商清单（FBParse.parseOrder，只留认出的，没认出的列出来）、每行 − / ＋（fixed，改过的不再动）、重新分、复制清单、「做成订货单」→ `poForm(null, {series, lines:[[sku, 根]]})`
- **有人问（没货）**（feat-ask-form）：存在 followups，`{kind:"ask", sku, name, date, at, done:true}`（done 所以不进跟进列表；导出、客户名单、客户的跟进历史都跳过 kind ask）。
  `asksOf()` 最近 28 天；补货里没货的口味（不算没卖过的）、「管理香型」里没货的那一行有「有人问 N」按钮，点一下记一次；展开那一行「撤销上一次」。
  补货：最近 4 周有 2 次以上有人问的最冷只算一般；分盒子时 λ 加上 问的次数 ×（天数 ÷ 28）× 一次几根
- 测试 `tests/test_restock.py` 64/64（编的数据，旧/新结构）；JS 跟 Python 原型在真实数据上 52 款逐款对过（有货天数、卖出根数一致，按根数那一版）

## 预定表单整理（feat-ask-form，2026-11-22）
- Bowen：预定页交货那块的时间、联系很乱（两个时间框没标签、又冒出「几点方便联系」），整个表单太长
- 交货 `meetHtml`：一个小框，左边固定「哪天 / 几点 / 在哪」。哪天 = 日期框 + 旁边「今天 / 明天 / 后天 / X月Y日 周Z」（meetDayTxt）；
  几点 = 二选一 `#f-mmode`：约好了（`#f-mset` 几点见）/ 还没定（`#f-mnone` 他说几点到几点方便联系，f-cfrom/f-cto），同时只出现一个；readMeet 按选的那个存（另一个存 null）
- saleForm 预定时（layout()）：客户 + 提示 + 交货挪到口味下面（DOM 挪动，记卖出时放回配送费下面）；付款方式 `#f-payf` 收起来，`#f-payshow`「付款方式（结算时再选；已经付了点这里）」；已经选了付款方式的照样显示
- 「按整单总价」= 加一行旁边的小开关 `.addrow .lumpchip`（lumpWrapHtml；别的表还用 lumpHtml 整行）；配送费 `.fee-row` 一行（placeholder「0（自取）」）
- 测试 `tests/test_resv_form.py` 36/36；test_meet / test_place_fu / test_cust_bal 填时间前先点「约好了」、预定选付款前先点 #f-payshow

## 订货整理（feat-po-tidy，2026-11-23）
- Bowen：粘贴清单能不能认「几盒」；按系列填几根更方便；订完货的卡片是一个很乱的大方框，要按系列从上往下排、× 几盒、最后每个系列合计几盒
- **orderparse.js 认盒**：2盒 / x2盒 / 2 box(es) / 2bx / 盒 x2 / 中文数字（一盒、两盒、十盒、十二支）→ × opts.box（默认 10）；写根 / 支的照旧；
  没写单位的数字：opts.unit（"box" / "pc"），没给就看这段文字——有写盒、没写根 / 支的按盒，不然按根。返回 { unit, bare }，每行 boxes
  - 以前「2盒」被当成 2 根（错的）。测试：orderparse_test 逐条 + 盲测 2（300 份按盒写的，认错 0；真实口味表也 0）
- 订货单表单：识别结果 `#f-parsed` 挪到口味格子下面、口味行上面（识别完滚到这里）；有没写单位的数字时出「没写单位的数字按 盒 / 根 算」可切（先减掉上次加的再重加）；
  系列框头写几盒（boxTxt：正好整盒写盒，不然写根）；「按系列一起改」每个系列一行 `.po-sr`：每种几根（data-srq）+ 每根 $（data-sr），去掉了全部一起的「每种都订」（#f-allq）
- 订货单卡片（renderPurchases）：标题 = 每个系列几盒；`details.po-items`（没完成的默认展开）里按系列 `.po-sg` 往下排，每种 `× N 盒`（成本一样的写在系列头上）、右边「已到 x · 差 y / 到齐」；最后 `.po-tot` 合计；
  到货记录一笔一行「X月X日 到货 N 盒（M 根）」点开看口味；修了「现金 · 现金」重复；只知道系列的写「口味到货再分」
- 测试 `tests/test_po_tidy.py` 28/28；test_pay_mix 改成按系列的框

## 代销（feat-consign，2026-11-23）
- Bowen：合伙人 / 供货商把货放这里代卖，不用先付钱，卖出一根付一根的钱，一部分一部分结。名字用生意上的叫法「代销（卖了再付）」
- Bowen 定的：同一个口味自己的货和代销的货都有时，**按到货先后**算卖掉的是哪一批（FIFO）；欠的钱**并进对账单**跟合伙人结账一起结
- 存法：还是 purchases，`consign: true`、`paid: false`、供货人必填；**不记进货支出**（卖出的成本照样从到货流水的 cost 算，profit 不变）；
  结账时记 `consign_settles: [{sid, date, amt, qty:{sku:根}}]`（结了卖出的那几根，单子留着），settlements 文档里代销单放 `consign_ids`（不放 po_ids：新结构会把 po_ids 当成付清）；撤销结账去掉那一笔
- 卖了几根：`fifoBook` 的批次带 cs（代销单 id），卖出 / DEF 补上时记 CS[单][口味]；退回 = adjust（负）+ `ret_po` + `ret_id`，只从那一批扣（RT），**不算损耗**。
  `consignAll()` 一次渲染算一次（render() 开头清 CONS）：到货 / 卖出 / 退回 / 在你这、还没结的根数 unset、owed = Σ unset × 那批的单价、已结 paid
- poUnpaid / poOweAmt 对代销 = 还没结的钱；ledgerFrom 的订货项换成「代销卖出 系列 口味 ×n」；对账单 / 复制文字 / 结账框的标题按有没有代销写「代销卖出 · 还没付」
- 订货表单「付款」第三个「代销（卖了再付）」+ 说明；卡片：代销 · 卖了再付给 X：到货 / 卖出 / 退回 / 在你这，还欠多少（几根）· 已结；每种「卖了 x · 退 y · 剩 z」；
  「去对账单结」（ledgerSheet）、「退回给他」（consignReturnForm，只能退在你这的）、退回记录一行一笔能撤销；没卖完 / 没结清的一直展开
- 没填单价的代销单：卖出的那几根算不出钱 → 不进对账单、结账不结它们（`unit(k)` = null），卡片红字「N 根卖出了但没填单价」，「编辑」填上就进来
- 对账单里代销那一项没有「结款」（poPayForm 对代销直接打开对账单）；合伙人页往来记录标「代销」+ 货值 / 卖出 / 在你这；财务「现有库存」下多一行「其中代销（他的货，卖了才付）」
- 现金：代销单不算进货付款，结账时才算「和合伙人结账」流出
- 测试 `tests/test_consign.py` 60/60（编的数据，旧/新结构）

## 「今天」页、记卖出拿掉「更多」、不追的钱算收入（feat-today，2026-11-23）
- Bowen 11-23 21:00：①不追的钱（多给「送我的」、少给「不用收了」）要算进收入 ②「今天」首页做出来 ③记卖出的「更多：日期、下次跟进」拿掉（不太跟进）
- **不追的钱**：`balKeep(o)` = −Σ(diff 且 gift 的 amt) + Σ(waive 的 amt)：送我的 = 多收入，少给没开下次核对 / 后来点「不追了」= 少收入；下次核对的照旧不算。
  orderBook 多 `keep`，gross = rev + keep − cost；finBook 的 day.rev / T.rev 含 keep（`b.rev` 不含，payParts 收款照旧按实收 balCash，不会重复）。利润表多「客人多给（送我的）」「少给不追了」两行（keepParts），收入下面写「含客人多给 $X / 少给不追 −$X」。
  golden（11-23 真实数据）main → 这版只有 rev/gross/net 变，正好是三单「送我的」的钱
- **记卖出**：saleForm 没有 `#f-more`（日期 / 下次跟进）：日期 = 编辑的原日期或今天；`readCust` 没有 #f-fu 时 follow_up 照旧留着。查过真实数据：222 单里 2 单补记前一天，记完「编辑」（orderEditForm 有卖出日期）能改
- **今天找谁**（`todayPicks / tdRow / tdMsg / tdSent / tdCopy / tdStat / renderToday`，替代 fuRow 和「要联系的客户」按日子排）：
  - 回测脚本在仓库外（/home/claude/today/：hazard.py 按买过几次 × 过了几天的 7 天再买率、sim.py 每天候选、backtest.py 新旧规则比）。11-23 数据：只买过一次 1–4 根第 7–13 天 21%、5–7 根 9%、8 根以上 0/33；买过 2 天 24%；3 天以上到节奏 50%；每天够条件的人中位 31 个 → 最多列 5 个
  - 分数 = 可能性 × 平时一单（他已付款订单金额中位数，没有就用默认值）；可能性：一次 1–4 根 7–13 天 0.21 / 5–7 根 10–20 天 0.09 / 8 根以上 14–28 天 0.04；2 天：到上次间隔（−1）、30 天内 0.24；3 天以上：到节奏 −1、max(30, 3 节奏) 内 0.5；资料设了 every 0.4；约好的 next 到了 0.4；
    手动跟进：想要的到货了 0.6、到日子 0.5、没定日子 0.3。发了一次 3 天没下单 → 再列一次减半；发了两次 → 这一轮不列（等他再买）。有预定、every = 0 的不列；有手动跟进的人不再按记录算
  - 回测（同期数据，参数也是这段数据估的，偏乐观）：新规则前 5 个 7 天内下单 31%；同一批候选随便挑 5 个 20%；旧「要联系的客户」前 5 个 16%（带来的钱：新规则约是随便挑的 2 倍、旧规则的 4 倍）
  - 页面：`#fu-list` 前 5 个（`.fu2.td-pick`，summary 里直接有「复制消息」`data-td-copy`、「发了」`data-td-sent`，preventDefault 不展开）→ 折叠「还可以找」`.fu-more` / 「等回复」`.fu-wait`（发了 3 天内，「没发，撤销」`data-td-unsent`）/「以后要找的」`.fu-later`（手动跟进日子没到、约好的 next 没到）；点开照旧 记预定 / 联系过了 / 不用跟了 / 改。不再贴「重点」（预定卡片也不贴）
  - 发了：自动的记客户资料 touches `{date, what:"发了信息"}` 并清 next；手动的记 contacted_at + touches（跟以前「已发信息」一样）。`#td-stat`：发了信息以后 7 天内下单 M / N 次（满 7 天的才算）
  - 复制消息 tdMsg：英文（名字里有中文就中文）；记了想要的口味：有货的写「back in stock」/ 不够数写现在有几根；不然写他常买、现在有货的（favsOf 前 3）；客户资料有地点就「Happy to meet at X again」
- 导航「客户」改叫「今天」（图标日历），页面标题「今天」：预定（交货）→ 今天找谁 →「＋ 记一个要找的人」→ 全部客户。角标 = 今天 / 已过交货的预定 + 今天找谁人数
- 库存页快速下单上面一行 `#td-strip`「今天 交货 N 单 · 找 N 个人 ›」，点了到「今天」；没事就不显示（**快速下单上面只多这一行，别再往上加东西**）
- 测试 `tests/test_today.py` 54/54（编的数据，旧/新结构）；test_followup、test_place_fu、test_meet、test_resv_note、test_gift、test_cust_bal 跟着改成新规则

## 合伙人换货（feat-xswap，2026-11-24）
- Bowen：合伙人往来要有直接换货，不能每次都拆成「我找合伙人拿」+「合伙人找我拿」。以前只有「记往来 → 其他往来 → 当场换货」能记，口味要一个个下拉选、每行填价；
  真实数据（11-23）38 笔往来只有 2 笔这样记，另有 3 天同一个人又给又拿、拆成 2–4 笔单向记
- 合伙人页「记往来 · 点口味」第三个方向 `data-pd="swap"`「换货」（ptDir 存 localStorage mk-pt-dir）：下面 `#ptx-side`「我给他的 · N / 他给我的 · N」（ptSide o / i，`ptMine()` = 点的是我手上的货 → 只列有库存的），
  两个购物车 cartXo / cartXi（sessionStorage mk-cartxo-v1 / mk-cartxi-v1），跟「他拿 / 我拿」的购物车分开。底下一条「换货 · 我给 N 根 ↔ 他给 M 根」+「记换货」
- `partnerSwapForm(lo, li, onDone)`：跟谁换（list="f-pnames"，名字按钮由 enhancePartnerInputs 加）、两边口味 ×根数 + 每根 $（我给的默认 ptUnit 进价，他给的 giveUnit）、「按系列一起改单价」收着（data-srx o/i + data-sr）、
  `#f-xsum`：同系列一根抵一根（xOffset，不算钱）→ 抵平写「两清」；不平写谁欠谁 + 算上之前没结的；`#f-xpaidbox`「差价当场付了」（只在有差价时出现）→ 记一笔 settlements（amount = −eff）挂上 partner_settlement_id；更多：日期、备注
- 存法跟 xferForm 当场换货完全一样：transfers {out, in, closed: eff == 0} + 流水 t-…-out-SKU（adjust 负）/ t-…-in-SKU（in，cost = 根数 × 单价）；新结构由翻译层收进 v2_transfers。往来记录里标「换货」，没结的能「撤销这笔」
- 原来的「换货 / 其他往来」按钮改叫「其他往来（一个个选口味）」（xferForm 照旧有当场换货）
- **跟合伙人之间的默认单价**（同日 Bowen：谁拿谁的都按我的进货价，两边同一个价）：`tradeUnit(sku)` = 这个系列我自己最近一次进货的每根价（`lastBuy()`：type in、有 cost、不是往来 transfer_id / 随单拿 order_id·partner / 代销单；按日期 + at 取最新；render() 开头清 LASTBUY），
  没进过 → 系列价格 cost_aud → 手上货的成本。他拿我的（ptUnit）、我拿他的（giveUnit）、换货两边、其他往来（xferForm defUnit）都用它；表单一行 `#f-trhint`「单价默认按你的进货价（两边一样）：Bar Pro $34（11月22日 进货）」。
  以前：他拿我的按手上货的成本、我拿他的按系列价格的拿货价（真实数据 Bar Pro 36 vs 进货 34）。**随单找合伙人拿的货（commitSale）还是按系列价格的拿货价**，系列价格每行多写「最近进货 $X」
- 测试 `tests/test_xswap.py` 56/56（编的数据，旧/新结构）
- 顺手查清 test_v2_relay 偶尔超时：撤销是点一下就做，测试却在 0.3 秒后「按钮还在就再点一下」，撤销慢一点时第二下点到正在收起的提示条、等 30 秒。改成点一下等提示条收起（main / 这版各跑 5 遍对照；修后 5/5）。
  同时量过重画速度（降速 4 倍）：main 89–96 ms、这版 94–97 ms，todayPicks 8–10 ms

## 对账单「价格」、发了信息没回写日期、预定哪天改标签（feat-xswap 上，2026-11-24 01:49–01:55）
- **对账单「价格」**（Bowen：在核对那边加一栏，每个系列「他给我 / 我给他」统一按什么价，自己改，最简单；进货价 = 自己进货时标的价）：
  `meta/pprice = {list:[{who, in:{系列:每根$}, out:{系列:每根$}}]}`（in = 他给我，out = 我给他），S.pprice（快照 SNAPF、镜像 mirror_shell、恢复页 import.html 都带着，照 meta/places）
  - `ppOf(w) / pPrice(w, sku, dir)`；`tradeUnit(sku, w, dir)` 先用这个人的价，没填 → 进货价（lastBuy）→ 系列价格 → 手上货成本；`pickUnit(sku, w)`（随单拿 commitSale、预定还没拿 resvAlloc）先用他给我价，没填照旧系列价格 cost_aud
  - 他拿我的 / 我拿他的 / 换货 / 其他往来的单价框带 `data-auto`；换了合伙人 `tradeRefill(w, rows)`：没手动改过的（值 == data-auto，或从没自动填过且空着）换成新的人的价，`#f-trhint` 跟着换「按对账单里跟 X 的价格：Bar Pro 他给我 $33 / 单价默认按你的进货价…」
  - `partnerPriceForm(w)`（对账单按钮 `data-lg="pprice"`「价格」，一直有；原「改单价」改叫「一笔一笔改单价」= xferPriceForm，价格表单里也有链接）：每个系列一行 他给我 / 我给他（`.pp-r`，空着 placeholder = 进货价）；
    `#f-pp-re`「没结账的也按新价重算（N 笔往来、M 笔随单拿的）」默认勾：没结的往来 out/in 单价 + 调入流水 cost、没结的随单拿流水 cost + 那单拿货支出（按整单所有拿货流水重算，一单分几个人拿也对）；
    预览 `#f-xsum`「现在 X 欠你 $30 → 改完 X 欠你 $35」（ledgerFrom，含互抵）；不勾 =「只管以后记的」；全空 = 去掉这个人的价格
  - 测试 `tests/test_pprice.py` 42/42（编的数据，旧/新结构）
- **发了信息没回写日期**（Bowen：要记几号发的，好追踪）：今天找谁里不再写「N 天前发过」，一律「11月21日 发了信息没回」；约好再问的写「约好 X 再问 · 11月21日 发了信息没回」（touchTxt），以后要找的、手动跟进也写上次联系的日子；**日期放在理由最前面**，理由最多两行（`.fu-why` line-clamp 2；以前一行，日期被截掉）。test_today 56
- **预定「哪天」**（Bowen：日期框旁边绿字「今天」挤在一起不好看；一般今天、明天，后天不用）：`#f-mdays` 一排标签 今天（默认）/ 明天 / 选日期，选日期才出 `#f-mdate`（照旧是存的值）；编辑已有预定按日子选中（不是今天明天 = 选日期）。test_resv_form 38、test_meet 32

## 客户页重做 + 预定单独一页（feat-cust，2026-11-24）
- Bowen：「今天」只是把客户板块改了名字没意义；客户板块混乱几乎没帮助（分组折叠太多、按钮要点开才有）。要的跟进只有三种：到货了通知他、老客隔段时间问补货、客人说过几天再说（不要新客回访）。预定单独一页
- **导航**：库存 · 预定 · 订货 · 财务 · 客户 · 合伙人。设置挪到标题右上角 `a.hd-set#nav-set`（红点 set-dot 跟着）。预定页 `#rv-view`（VIEWS.reserve，`#reserve`）= 原来的 `#resv-sec`（没有预定时 `#rv-empty`）；角标 rv-badge = 今天 / 已过交货的预定，cu-badge = 要找人数
- 库存页 `#td-strip` 两个链接「交货 N 单 ›」→ #reserve、「要找 N 个人 ›」→ #customers（没事不显示；快速下单上面只有这一行）
- **客户页**：`#cx-tabs` 要找 / 等回复 / 约好以后（sessionStorage mk-cx），`#fu-list` 一次一个标签，每人一条 `.cx-row`，按钮直接摆出来；下面「找客人」`#cq` + `#c-list`（没打字列最近 8 个，打字搜，最多 40）；点名字（`.cx-who` / `.cx-c`）弹出 `custSheet(id)`：资料、跟进、记一单 / 记预定 / 记要找 / 编辑资料、买过什么（只有「关闭」）。
  去掉了客户统计、5 个筛选标签（重点客户只在资料里勾）、列表里展开。右上角「＋ 记要找的人」`#hd-fu`（只在客户页）= followUpForm
- `todayPicks()` → `{find, wait, later}`，`x.kind` arr 到货了 / due 约好今天（过了写「约好 11月22日」）/ mine 你记的（手动、没日子、没想要的口味）/ buy 该补货：
  - 手动跟进（openFUs）：发了 3 天内 → 等回复；日子没到 → 约好以后；没日子、想要的口味还没齐货 → 约好以后标「等到货」（到货那天自己回到要找）
  - 老客（买过 2 天以上；或资料设了 every）到节奏 → 该补货，最多 5 个（TD_BUY），按平时一单多少钱排。**只买过一次的不再列**；有预定 / every 0 / 问过两次没买 / 这一轮点了「不跟了」的不列
  - 要找按 到货了 → 约好 → 你记的 → 该补货 排；「上次联系」一行：发了 3 天没回写「11月21日 发了信息没回」
- 按钮：要找 = 复制消息 `data-td-copy` · 发了 `data-td-sent` · 过几天 `data-td-later`（laterForm：他怎么说的 他说过几天 / 他说下周 / 现在不要 / 没回 + 明天 / 3 天后 / 一周后 / 选日期，WHEN_SHORT）· 不跟了 `data-td-off`（arm 点两下）；
  等回复 = 他要了 · 记预定（data-au-resv / data-fu-resv）· 过几天 · 没发；约好以后 = 改日子 `tdDate`（只改日子，不记联系）· 不跟了
- 不跟了：手动跟进 = done；老客 = 资料 touches 记 `{what:"不跟了"}`（TD_OFF），他下次买了重新算（以前「不用跟了」= every 0 永远不提醒）
- tdStat（发了以后 7 天内下单几次）去掉了
- 测试 `tests/test_today.py` 88/88 重写；test_followup 42、test_place_fu 64、test_cust_bal、test_gift、test_resv_note、test_offline_resv、test_restock、test_v2_diff 跟着改（预定在 #reserve，客户资料在弹出页）

## 结算那天 = 卖出那天（fix-settle-date，2026-11-25）
- `settleNow`（一点结算、「客人怎么付的？」）以前用 `o.date`（记预定那天）当卖出日期 → 昨天记的预定今天结算，算成昨天卖的（11-24 真实数据 214 单里 11 单早了一天）。改成 `today()`；「结算」表单本来就默认今天。订单 date、扣库存流水、按单拿货流水和支出跟着
- 测试 `tests/test_settle_date.py` 12/12（旧代码 2/12）

## 互抵按日期先后、抵掉的不再出现（fix-offset-fifo，2026-11-25）
- Bowen：同系列抵掉以后，下次对账单不用再出现；底下留一条抵掉了哪几个口味的记录；以后再加东西，抵过的不要再出现
- `xOffset(gs, ts)` 改成按日期（date、at）先后一根一根抵：每笔先自己里面抵（换货），再跟以前还没抵掉的抵（先到先抵），剩下的排队。新加的货只跟还没抵掉的抵 → 以前抵掉的不会变。**不存任何新字段**，纯计算，新旧结构一样
  - 剩下的照各自原价算（以前按整个系列平均价；单价都一样时结果一样）
  - 返回多了 `rem`（Map：每一行 → 还没抵掉几根）、`offs`（抵掉的记录：date、sr、q、ins、outs；同一天同系列合一条）
- `ledgerFrom`：明细（调入 / 调出）只列 `lnRem` 剩下的根数；`x.offs`。对账单「按系列算」只列抵完还剩的（去掉「调入 3 · 调出 2 · 抵 2」那行小字，serIO 删了）；最下面「抵掉的」（.lg-off、.k-off）
- 复制给合伙人的文字：最后加「【已经抵掉的 · 同系列一根抵一根，不算钱】」；去掉「抵平了」「（同一个系列一根抵一根…）」两行
- 结账单：全部抵掉的随单拿 / 往来标「（已抵掉）」，照样勾上一起结
- 测试 `tests/test_offset_fifo.py` 30/30（旧代码 8/30）；test_offset 改成新写法 57/57

## 粘贴新口味（feat-paste-flavors，2026-11-28）
- Bowen：新增口味那里要一键粘贴新口味然后增加。新增香型（itemForm 新建）最上面「粘贴新口味 · 一次加好几个」`#f-tonf` → `pasteFlavors(系列)`：点开就 `navigator.clipboard.readText()`（iPhone 弹「粘贴」），读不到自己粘贴；边打边认
- `FBParse.parseNew(text, items, {series})`（orderparse.js）→ `{list:[{series, variant, name, raw, have, like}], skipped}`：一行一个（逗号 / 顿号也分）；只写系列名的一行、开头是系列名、末尾带冒号的一行（新系列）= 系列；没写系列用界面上选的；
  根数 / 盒 / 价钱 / 编号 / 表情 / 新品 去掉；中文进 name、英文 Title Case 进 variant；have = 这个系列里已有（逐词比、允许拼错，多一个词 / 少一个词都不算）；like = 只差一个词（照样勾上，提醒）；重复的只留一个
- 「没写系列的算哪个系列」下拉最后是「＋ 新系列…」（#f-nfnew 填名字，Title Case）；没填名字提示「先填上新系列的名字」
- 界面：按系列一块，售价 / 拿货价按这个系列最常用的（modeOf）先填；每个口味勾选 + 中文名框；已经有的列最后，停售的「改回在售」默认勾上。保存：编号接着往下排，没写中文名的 name = 英文名，库存从 0 开始。pickLabel 在 name == variant 时只写一次
- 测试 `tests/parsenew_test.js`（写法逐条 + 500 份随机盲测：已有的 3000 个全认成已有、新的没有被当成已有；真实口味表 `node tests/parsenew_test.js <fixture>` 也全过）、`tests/test_paste_flavors.py` 48/48

## 库存页「能卖」也列零库存（fix-stock-zero，2026-11-29）
- Bowen：就算是零个库存的东西，也应该能在库存页面看到（Storm 新加的 10 个 0 库存在「能卖」那块看不到）。`renderStockBox`：每个系列有货的在上面（按名字），没货的（不含停售）灰着排在下面写 0（li.zero），有预定的写「0 订2」；「能卖 N 根」和系列合计照旧只算有货的
- 测试 `tests/test_stock_zero.py` 10/10（旧代码 8/10：零库存那两项不过）

## 到货分配口味：加减号 + 字母顺序（feat-rcv-stepper，2026-11-29）
- Bowen：到货口味分配那里输入数字太麻烦，边上设加减号；口味按字母顺序排好。`receiveForm`：只知道系列那一行的口味按 `enOf` 字母排（不分大小写，停售的照旧最后），每行 `rcvStep()` = − 数字 ＋（`data-rstep`，id `f-alq-<j>-<sku>`，点到 0 变回空）；指定的口味「这次到货」也有 − / ＋。`.al-row` 从 label 改成 div（label 里放按钮，点名字会点到「−」）
- 测试 `tests/test_rcv_stepper.py` 26/26（旧代码过不了）

## 底部导航贴底（fix-nav-gap，2026-11-29）
- Bowen：预定页底部导航栏不贴底（截图：导航下面空了约 44pt）。iOS 26 主屏幕 App 的已知 WebKit 问题（键盘收起后 / 页面短不能滚时 fixed 底栏下面留一条空；Safari 26.1 修了一部分，26.2 beta 有人说好了），不是我们的 meta / 布局写错
- 做法：`.switch::after` 导航底色往下多铺 160px（pointer-events: none）：正常时在屏幕外，有空隙时空隙是导航的颜色。test_today 里查这条（90/90）

## 底部安全区封顶（v45，2026-11-30）
- iOS 26 的 PWA 把 `env(safe-area-inset-bottom)` 报成约 81pt（正常 34pt）→ 预定页底部导航 143pt 高、下面空一大截（量截图得出，旧代码模拟正好 143）。v44 在导航下面垫底色是错的方向
- 现在全用 `--sab: min(env(safe-area-inset-bottom), 34px)`（:root 定义，shim 收件弹窗同样封顶）。**不要再直接写 env(safe-area-inset-bottom)**。测试 test_today.py（81/34/0 三种）

## 复制口味里系列改叫法（v45，2026-11-30）
- `COPY_SER = { One: "IGET ONE" }`：只在复制给客人的文字（plainFlavours、flavourText）里换系列标题；App 里系列名还是 One（价格、合伙人、订货都按系列名记）。测试 test_copy_flavours.py

## 日期 / 时间框不自己弹（v45，2026-11-30）
- Bowen：有的地方一点进去就弹出选时间、还填上一个时间，只能再擦掉。iPhone 上日期/时间框一聚焦就弹滚轮、空时间框会自动填现在几点
- `isPick / allowPick`（openSheet 上面）：只有手指直接点到框（pointerdown 在框上）或代码 `allowPick(el)`（「选日期」「改」订货日期）才让它聚焦；
  别的聚焦（点「约好了」以前会自动跳「几点见」——已去掉；键盘「下一项」；点旁边文字标签；代码 focus）→ 马上 blur，空框保持空。
  在 focusin 里同步 blur 不生效（Chrome 实测），所以是 queueMicrotask + 下一拍再查一次
- 测试里给空时间框填值要先 `pg.click` 再 `pg.fill`（跟真人一样），不然会被当成自己弹出来的清空。测试 tests/test_picker.py

## 客户页「要找」（v45，2026-11-30）
- 去掉「复制消息」（Bowen：那些话不是我写的，不会复制去发）；tdMsg / tdCopy 留着没用
- 每行名字下面第一行 `lastSeen(x)`：「上次联系 X月X日（N 天前）· 发了信息没回 / 他说… / 买了 / 记了预定 / 来问的」，取联系记录、来问那天、买/预定那天里最近的 → 好在 Facebook 聊天列表里按时间找到他

## 预定页「谁记的」小圆点（v46，v47 改样子，2026-12-01）
- `byTag(o)`：预定卡片金额左边一个 18px 小圆，写那个人名字的第一个字；实心 = 别人记的，虚线圈 = 我记的、别人改过；自己记的没有。名字来自 meta/people（whoName）。v46 是名字后面「X记的」小框，Bowen 嫌长、位置不好看
- 数据里本来就有 created_by / by（wrapDb 写入时加，新结构翻译层保留）；以前只有财务页每单写「X记的 · Y改过」（whoLine）、操作记录写谁。测试 tests/test_by_tag.py

## 复制口味：同一家的系列排在一起（v46，2026-12-01）
- 系列名以另一个系列名 + 空格开头（如「Ali Plus」）= 同一家。plainFlavours：先按每家最便宜的价钱排家，家里面再按价钱；flavourText 用 famSort
- Bowen 的场景：Ali $60、阿里浓香版 $70、Bar Pro $70 → Ali → 浓香 Ali → Bar Pro。建议浓香版单开系列（价钱、合伙人互抵一根抵一根、订货都按系列），名字用 Ali 开头

## v47（2026-12-01）
- **弹出页一律不自动聚焦**（openSheet；opts.focus === true 才聚焦，目前没有页面用）。Bowen：点「登记到货」一打开就弹数字键盘。点遍所有弹出页：到货、进货、系列价格、记代送费、合伙人往来、记要找的人 以前都会。往来表单里单独的 f-xwho.focus() 也去掉了
- **底部空白（第三次）**：143pt = 导航 62 + 我们垫的安全区 34 + 屏幕最底 47。iOS 26 主屏幕 App 的网页窗口不到屏幕底（innerHeight 比屏幕矮），下面那截系统涂成最底下元素的颜色，安全区却还报 34 → 垫了两遍。
  <head> 里小脚本：主屏幕 App（navigator.standalone / display-mode standalone）竖屏、innerHeight < 屏幕高 − 8 → html.vp-short → --sab: 0。v44 的 ::after、v45 的 34 封顶都没用但留着无害。**没在真 iPhone 上验证**，test_today 用改 screen.height 模拟
- **合伙人结账只结一部分**：结账「实际付款」跟应结不一样 → 必须选「下次再结」（记 `left` = amount − paid，正 = 我还欠他）或「不要了，算两清」。`carryOf(w)` = 他的结账单 left 之和 − 所有结账单 carry_in[w] 之和；
  ledgerFrom 第 5 个参数 cw（算谁的还差）→ x.carry 算进 x.net（对账单、合伙人余额、财务应付、复制给合伙人都带上「上次结账还差」）；下次结账单自动勾上，结了记 `carry_in {名字: 金额}`。几个合伙人一起结不能记还差。
  撤销：这次的还差已经被后面哪次带上 → 先撤销后面那次。旧结账单（实际金额不一样都是抹零，真实数据 3 张）没有 left，不受影响。测试 test_settle_partial 36 项
- **复制口味先弹出来能改**：点「复制口味」→ 文字框（能直接改）+「格式」（【系列】标题 / 价钱 / 水果 / 中文名、开头一行、结尾一行、每个系列在复制里叫什么），点「复制」才复制。格式存 meta/copyfmt（两台手机一样），COPY_SER 改成 FMT0.alias（One → IGET ONE 是默认）
- **库存页分「下单 / 库存」**：#inv-view 加 m-order / m-stock，库存那边的东西都有 class inv-stock；打开 App 默认下单，这次打开里切过记在 sessionStorage fb-inv-mode。测库存那边的测试 init script 里先设 stock
- **快速下单去掉「常用」**：直接是系列（记住上次的，localStorage mk-qo-tab）；「在全部系列里找」时 qoTab = live，搜的字清空回到原来那个系列
- **整盒**：选了的口味下面一排 [整盒] … [−]，整盒 = BOX = 10 根（订货单一行基本 10 根），10 根以上显示「+1盒」再加 10。html `touch-action: manipulation` 连着点不双击放大。测试 test_inv_mode 34 项

## v48（2026-12-01 12:16 Bowen：底下还空；老婆的标签写「老婆」）
- **底部空白真正原因 = WebKit bug 301108**：iOS 26 主屏幕 App 用 black-translucent + viewport-fit=cover 时，**页面比屏幕矮**（预定页单子少）→ 网页窗口少一个状态栏高（这台 47pt），下面那截系统不画、fixed 也画不过去（所以 v44 垫底色、v45 封顶、v47 不垫都没用）。
  做法照 frappe-ui #1289（iOS 26.2 模拟器 innerHeight 812 → 874）：`@media (display-mode: standalone)` 和 `html.ios-app`（navigator.standalone）里 `html { box-sizing: border-box; min-height: min(100lvh, calc(100% + env(safe-area-inset-top))) }`，页面至少一屏高 → iOS 把窗口给全。
  v47 的 vp-short 留着当后备（窗口给全了就自动取消）。Chrome 复现不了，test_today 只查规则生效；**还是没在真 iPhone 上验证**。另一条路（别人也用）：状态栏改成不透明（black / default），页面从状态栏下面开始
- 谁记的小标签：v47 小圆里只写名字第一个字（「老」）→ 改成整个名字的小胶囊（「老婆」，最多 4.5 个字宽）
- **复制口味又改回点一下就复制**（13:27 Bowen：v47 要点两下才复制出去；格式在别处设一次就行）：copyPlain 直接按 copyFmt() 复制；格式在 设置 →「复制口味的格式」（copyFmtForm：选项 + 开头结尾 + 系列叫法，下面实时显示复制出来的样子，保存写 meta/copyfmt；cfSum 那一行写现在的格式）

## v49（2026-12-02 12:28 Bowen：全部同步到 App）
### 合伙人往来按系列分开写（12-02 00:32 截图：一笔的口味连成一串看不清）
- `lnArr` 每行多 `s`（系列）`f`（口味名）；订货行 `poLn`；`byDay` 合并时保留 s/f
- `serLis(lines)`：系列一行 `.lg-sg`（这一组几根）+ 每个口味一行 `.lg-l.lg-f`（不带系列名）；没有 s 的照旧 `l.k`
- 往来记录（renderPartnerPage）清单 `.lg-in` 放在 `.lg-wide`（grid-column 1/-1）占满整行；换货「我给 / 他给」各一组；对账单「明细 · 按日期」、预定、订货同样分组
- **类名不能用 `lg-g`**（test_offset 用 lg-g 查「没有大色框」）。复制给合伙人的文字（statementText）没改。测试 tests/test_ser_lines.py
### 打开更快（打开要等两三秒、不能马上复制口味、上面写「正在跟云端对」）
- 12-01 真实数据（333 单 / 1058 流水）旧代码 CPU 4× 降速：一次 render 1 秒多（renderInventory 504 ms、renderFuResv 407、renderHealth 104、itemBy 线性查找 105、口味行每行 filter 全部流水）
- render 只画眼前这一页；导航角标 / 库存页「交货 · 要找」/ 体检 / 名字 / 备份 / 库存模式那一半 → `later()` 小任务一件一件做（gen 计数，新 render 取消旧的）。
  库存页拆 `renderInventory`（快速下单）+ `renderInvStock`（库存模式；下单模式时 invStockStale，切过去马上画）；预定页、设置页照旧顺带画库存页（test_v2_failsafe 用 sb-total 判断读完）
- itemBy / avgCost 按数组建索引（S.items / S.moves 换了数组才重建）、custId 缓存、口味行流水只在点开时算
- Firebase 读完跟快照一样（SNAPF 逐个 JSON 比）→ `skipRender` 不整页重画；`rr()` 合成一拍一次
- shim「正在跟云端对」有网时前 6 秒不显示（`window.__staleGrace` 测试可改）；`window.__fbRenderN` 测试用
- 结果：4× 主线程卡住合计 1220 → 403 ms、最长一次 699 → 87 ms；8× 3083 → 1543 ms。**真 iPhone 上 Firebase 本地数据库启动那段没法在这里量**。测试 test_open_fast、test_fast_start（6 秒后才查提示）
### 粘贴客人的清单一次下单（12-02 12:12：客人把口味清单发过来，要一键粘贴批量下单）
- 库存页「下单」搜索框右边「粘贴清单」`#qo-paste` → `pasteOrderSheet()`：点开读剪贴板（iPhone 弹「粘贴」），读不到自己粘贴；边打边认
- 识别 `FBParse.parseSale(text, items, {series, stock})`（orderparse.js）：去掉不在口味名里的聊天词（hi / mate / can / get / thanks…）、价钱（$60、60刀）、表情；`and` / `&` / `+` 当分隔；【系列】当系列行。
  调 parseOrder 用 `inlineCtx: false`（一行里顺手写的系列只管这一行）、`unit: "pc"`（数字都是根数，写 box 才 ×10）、`keepSegs`（每段单独一行，猜的跟写明的同一款不合并、列出来让人点）
- 没写系列、几个系列都有：别的系列名字一模一样（Chupa Strawberry = Storm）就用它；只有一个系列有货就先用它（标「猜的」，`alts` 一点换）；都有货 / 都没货 → unknown「点一下选是哪个」（根数带着）
- 弹出页按系列分组，每行 − / ＋、剩几根 / 没货·差几根找合伙人拿 / 停售 / 没写根数按 1 / 猜的系列 + 换成别的系列 / 原文。「记预定」/「直接下单」= 换掉购物车、打开平常的记单表 saleForm
- **订货清单的规矩不能直接套到客人消息上**：第一版直接用 parseOrder，真实口味表盲测 1537 处没标猜的认错（上面写过的系列管下面几行、有一处写「盒」就全按盒）
- 盲测 `node tests/parsesale_test.js [fixture]`（真实口味表 3000 份 13905 种：直接对 87%、猜的一点能换 10%、要点一下 3%、没标猜的认错 0）；界面 tests/test_paste_order.py。**还没用真实客人清单验过**

## v50：客户改名字、记单标重点客户、口味括号说明、活动（feat-1202，2026-12-02 晚；12-03 00:37 Bowen「同步到app」）
### 客户改名字（Bowen：早期只记了名字开头，重名的很多，要改回全名；编辑客户资料没有改名字）
- 客户是按订单上的名字认的（customerBook 按 custId(名字小写) 分组，customers 文档 id 也是 custId），没有单独的客户编号 → 改名 = 改订单的 customer
- 客户资料（customerForm）最上面「名字」`#f-cname`；下面「名字一样开头的」`[data-ren-pick]`（同一个首词的别的客户，点了填进去 = 合并到他）
- 名字改了 → `#f-cren`（renPaint）列这个人的每一单（日期 · 口味 · 金额 · 地点，方便对着 Messenger 认人），默认全勾；**一个名字底下可能是几个人**，不是的取消勾选
- `renameCust(c, nn, sel, prof)`：勾上的单 update customer；全部勾上 → 要找的记录（followups，kind 不是 ask）跟着改、资料搬到新 id（新名字已经有人 = 合并：那个人的字段优先、备注两边都留、created_at 取早的），删掉旧资料；只勾几单 → 资料留在旧名字，新名字不建资料
- 真实数据（12-02）：231 个名字里 138 个只有一个词；19 个首名既有光名字又有全名（ben / Ben X / Ben Y …）
- 客户页「找客人」下面 `#cx-short`「只写了名字的 N 个 · 改成全名 ›」：只列名字里没空格、有单的，最多 40 个，改好的自己消失（sessionStorage mk-cx-short）
### 记单时标重点客户（Bowen：一开始就知道是重点客人，记预定那里没有按钮，要专门去客户页找）
- `custNameHtml(o, vip)`：名字框下面 `#f-ocvip-w`「重点客户（以后要定期联系）」，写了名字才出现，带出他现在是不是（custByName().vip）；自己点过就不跟着名字变（data-touched）
- 保存订单后 `vipCommit()`：点过、而且跟他现在的不一样才写资料（custPatch；跟自动算的一样就不存 vip，跟客户资料一个规矩）。记卖出 / 记预定 / 编辑预定 / 编辑订单都有；结算表单 `custNameHtml(o, false)` 不放
### 口味括号说明（Bowen：不知道在哪编辑括号里的说明）
- 字段还是 items.fruits（复制口味时写在名字后面括号里）；编辑香型那一格改叫「括号说明」，设置「复制口味的格式」选项叫「括号说明」并有「粘贴带括号的口味清单」`#cf-fr`
- 以前要 库存 → 切到库存 → 管理香型 → 点开 → 编辑 才改得到；现在库存一览（`#sb-cols li[data-sbe]`）点口味 = itemForm，下面写「点口味可以改它」
- **parseNew 认括号**（以前括号里的字并进名字：「Berry Bliss (Mixed Berries)」→ 新口味「Berry Bliss Mixed Berries」，Bowen 的 Storm 清单粘进去会多出 5 个重复口味）：括号里有英文、没中文 = fruits（括号里的逗号不拆）；只有中文的括号照旧当中文名。
  返回多 `fruits`、`part`（名字的词全在某个已有口味里、差两个词以上、只有一个这样的口味 → 多半是写短了，界面默认不勾）。粘贴新口味：已有的括号不一样 → `[data-nffr]`「括号说明 → (…)」默认勾，保存 update fruits；新口味带 fruits
- parsenew_test 盲测出题改成词顺序不同也算同一个（12-01 口味表 One 的 Blackberry Pomegranate Cherry vs Ali 的 Blackberry Cherry Pomegranate 以前被出成「新的」）
### 活动（Bowen：推销的话术编好，每次点一下复制；能放图片、一键发到 Facebook）
- 库存页标题右边「活动」`#hd-promo` → `promoBoard()`：好几条，每条 标题 / 文字（全部自己写，Bowen 选的，不自动算热卖）/ 图片 / 在用·停了（停了的收在「停了的 N 条」）；「复制文字」「发图片（N 张）」「编辑」；点一张图 = 复制这张图
- 文字存 `meta/promos = {list:[{id, title, text, imgs:[图片编号], on, at}], at}`（两台手机一样；中转站跟着 meta 带上，镜像 mirror_shell 也抄）
- **图片只存在加图的那台手机**（IndexedDB `fb-promo` / store `img`，Bowen 选的）：shrink 成 1600px JPEG；另一台手机写「N 张图在另一台手机上」、发不了；去掉 / 删掉活动时本机的图跟着删
- 发图片 = `navigator.share({files})`（iPhone 分享单 → Messenger 选聊天）：要在点的那一下调用，所以打开活动页时先把图片读好（PFILES）；复制一张图 = `ClipboardItem({"image/png": Promise})`（iPhone 只认 PNG）；「粘贴图片」= clipboard.read()。**Facebook 不让 App 替你发消息**，所以没有自动发
- **一起复制**（v51，feat-promo-both，2026-12-03 Bowen：图片和文字能不能一起粘到聊天框）：有字有图的活动最上面「一起复制（文字 + N 张图）」`data-pmall` → `promoCopyAll`：
  一次 `clipboard.write([文字一样, 图1 PNG, 图2 PNG…])`（WebKit 支持一次写好几样，像照片里拷贝几张图）。**文字放第一样**：iOS App 读剪贴板的字（UIPasteboard.string）只看第一样。
  不在这台手机的图跳过（PKNOWN 查过的 / PLOCAL 本机有的）；电脑 Chrome 一次只认一样 → 退成一样里放文字 + 第一张图；都不行只复制文字。
  「发图片」的 navigator.share 也带上 text（Facebook 开发者政策 2.3 不许预填文字，Messenger 多半扔掉）。**Messenger 粘贴时收不收两样查不到，要 Bowen 在手机上试**；不行的退路：把文字印在图上（一张图）
- 测试 `tests/test_cust_rename.py`（改名 / 合并 / 只改几单 / 筛选 / 重点客户，旧/新结构）、`tests/test_promo.py`（分享、剪贴板用 stub；另一台手机看不到图）、test_paste_flavors（括号）、parsenew_test（括号、part）

## v52：复制口味的格式、活动存在这台手机（fix-copyfmt-cache，2026-12-04）
- Bowen：粘贴一点都不稳定——写了系列标题、开头一行、最后一行，切换 App 回来点复制，有时候没有这些。
- 原因：v49 起打开先用快照（fb-snap）马上能复制，可快照只有账本那几类；格式 meta/copyfmt（活动 meta/promos 也一样）要等 Firebase 读完才到，这几秒里点复制 = 默认格式（没有开头结尾），活动显示「还没有活动」。
  测试复现：旧代码 4/12（第二次打开时让 meta/copyfmt 晚 4 秒到，马上点复制）
- 现在：Firebase 每次给到（或这台手机自己改了）就存进 localStorage `fb-meta:<uid>`（`metaGot(k)`，META_C = copyfmt、promos），打开时同步读出来（`metaKnown`）。
  key 每次现取 fb-last-user（`metaKeyNow`），快照的 snapKey 是脚本开头定死的、第一次登录那次不存。
- 这台手机从没读到过格式（新手机 / 清过数据）：`copyPlain` 先交一个 `ClipboardItem({"text/plain": Promise})`（iPhone 要在点的那一下交剪贴板），`fmtReady()` 等格式到了再填内容（最多 8 秒，到不了按默认并提示）
- tests/mockfb.js 的 `__MOCK_SLOW` 现在也认文档路径（如 "meta/copyfmt"）。测试 `tests/test_copyfmt_cache.py` 12/12（旧/新结构）

## v52：复制口味的系列标题：【系列】口数 | $价钱，按定好的顺序（feat-copy-head，2026-12-05；15:46 Bowen「同步到 APP」）
- Bowen 给的标准答案：【Ali】9K | $60 / 【Ali Plus】12K | $70 / 【Bar Pro】10K | $70 / 【IGET One】12K | $90 / 【Storm】20K | $90 / 【Star】85K | $110（顺序也照这个）。
  他说：价格不写死，照系统里的；几 K 是每个产品（系列）的特征
- **口数存系列资料 `meta/series = { puffs: { 系列: "9K" }, at }`**（S.series；fb-meta 手机缓存、镜像 mirror_shell 也抄），在库存页「系列价格」多一栏口数改（`savePuffs`）。`puffsOf(sr)`
- 标题 `serHead(sr, f, price)` =「【叫法】口数 | $价钱」；没口数 =「【叫法】$价钱」（跟以前一样）；同系列价钱不一样 =「【叫法】口数」、价钱写在每行后面。价钱照旧是口味的 price_aud
- 复制格式 meta/copyfmt 多 `order`（系列先后；没列的排后面，照原来的按价钱）。设置「复制口味的格式」：每个系列一行 ↑↓ / 叫法 / 口数（口数写回 meta/series）；
  上面「粘贴标题」`#cf-hp` → `parseHeads`：括号里 = 叫法 → 哪个系列（系列名一样 > 现在叫法一样 > 叫法里含系列名这个词），】后 | 前 = 口数，$ 后的价钱只核对（跟账上不一样写出来，不改价）
- **系列价格表的样式名改成 `.sprow`**：以前叫 `.serp`，跟订货单「整系列每根」同名，后面那条把这张表盖成一个个竖着叠的框，表头对不上
- **中转站改动可以写 meta，但只限 `series`、`copyfmt`**（shim `INBOX_META`；schema、relay_applied 这些照样跳过「格式不对」），给 Claude 帮 Bowen 记设置用。test_v2_relay 加了这两项
- 测试 `tests/test_series_puffs.py` 34/34（旧/新结构，标题跟 Bowen 发来的逐字比）

## v53：抵掉的写出每个口味是哪天拿的（fix-offset-dates，2026-12-05）
- Bowen（对账单截图）：互相抵掉的那部分还是不清晰，底下抵掉的应该把对应拿的日期标出来。以前一条只写「哪天 · 系列 抵掉 N 根」+「你拿他：A ×5、B ×1」一行，看不出每根是哪天拿的（先到先抵，一条里常是好几天的货）
- `xOffset` 每根货带 `d`（那笔往来 / 拿货的日期），offs 里 ins/outs 按「口味 + 哪天拿的」合并（不同天同口味分开），按日期排。纯计算，不存新字段
- 对账单「抵掉的」：「X月X日 · 系列 抵掉 N 根」下面「你拿他 N 根」「他拿你 N 根」两组（.lg-sg），每个口味一行 `.lg-f`，前面 `.lg-od` 写拿的日期（名字长换行对齐名字那栏）；复制给合伙人的文字同样一行一个、带日期
- 真实数据（12-05）：12-05 Bar Pro 抵掉 6 根里「黑莓冰 ×3」其实是 12-03 的 1 根 + 12-05 的 2 根。golden 只有 offs 的描述变了，钱一处不差。test_offset_fifo 30、test_offset 57

## v53：复制介绍，跟库存联动（feat-guide，2026-12-05 晚；21:11 Bowen「同步到 APP」）
- Bowen：给客户发一条口味、一条介绍；介绍点一下就复制，代替标题右边的「活动」；要跟库存联动——整个系列没货，介绍里就不写这个系列。他给的标准答案见 tests/test_guide.py 的 WANT（📖 Product Guide + 5 个系列各一段）
- **只存每个系列那句介绍**：系列资料 `meta/series.desc = { 系列: "…" }`（跟 puffs 放一起）；第一行标题存复制格式 `meta/copyfmt.ghead`
- `guideText(f, sm)`：每段 = 标题 + 介绍。标题跟复制口味同一套现算（`plainFlavours` 多返回 `heads`；【叫法】口数 | $价钱，价钱照口味售价）
  - 只写「写了介绍」而且「在复制口味里」的系列，也就是扣掉预定还有能卖的（`pf.sers`），顺序也跟复制口味一样
  - 返回 off：写了介绍、但现在没货的系列；复制完的提示、设置那一行都写出来
- 标题右边 `#hd-guide`「介绍」→ `copyGuide`：一点就复制，跟 copyPlain 一样，格式或系列资料还没到时先交剪贴板（`metaReady(k)`，以前的 fmtWait 改成每个 key 一组）；
  还没写介绍 → 打开 `guideForm`。活动挪到 设置 →「活动（图片和话术）」`#set-promo`，Bowen 存过的活动（Storm 那条有 1 张图）都还在
- 设置「复制介绍」`#gd-sum` / `guideForm`：「粘贴整段介绍」`parseGuide`（第一个【】之前 = 标题，每个【系列】下面到下一个【】之前 = 介绍；标题行认系列跟 parseHeads 共用 `headLine`）；
  每个系列一个框（右边写现算的标题、没货的标「现在没货」）；下面实时预览
- 真实数据（12-05）：One 一根都没货，Bowen 的介绍也正好没写 One；粘贴他那段后复制出来跟他发的一字不差
- 测试 `tests/test_guide.py` 40/40（旧/新结构：卖光、被预定占满、到货回来、改价、One 到货插在 Bar Pro 和 Storm 中间、再打开先用手机里存的）；test_promo、test_copyfmt_cache 改成从设置打开活动

## v54：复制口味的开头 / 结尾能写几行；存格式不冲掉介绍标题（fix-foot-lines，2026-12-06）
- Bowen：要在复制口味最后放两行（自取地点 + 配送说明），格式那里没法换行。原因：「开头一行」「结尾一行」是 `<input>`，回车按下去 = 提交弹出页（直接存了、关掉），粘贴进去的换行也被浏览器换成空格
- 改成 `<textarea class="cf-hf">`（「开头 / 结尾（可以写几行）」）；复制本来就原样带换行（plainFlavours 只 trim 两头）；设置那一行 cfSum 把几行写成「A / B」
- **顺手修**：copyFmtForm 保存以前是整份 set 成表单里的那几个字段 → 同一份 meta/copyfmt 里的介绍标题 `ghead` 被冲掉（真实数据 12-05 22:31 Bowen 存了一次格式，「📖 Product Guide」就没了，介绍复制出来没有第一行）。
  现在跟原来的合并（`Object.assign({}, S.copyfmt, read(), {at})`）。**以后往 meta/copyfmt 加字段，所有写它的地方都要合并，不能整份换**
- 测试：test_copy_flavours 19（照真人打字按回车、存、复制、再打开还是两行；旧代码按回车弹出页就关了）、test_guide 44（改格式后介绍标题还在；旧代码 38/44）

## v54：粘贴新口味按选的系列加（fix-nf-series，2026-12-06 01:13）
- Bowen：新增口味时它说有些口味已经有了不加，但没考虑系列——选了的系列里没有，就应该加上。
- 复现（真实数据 12-06）：Ali Plus 只有 3 个口味；选 Ali Plus、粘贴复制口味里 Ali 那段（第一行「【Ali】9K | $60」）→ parseNew 跟着【Ali】走（标题管下面几行），10 个全算 Ali 已有的「不加」，还多出一个叫「9K」的新口味；粘贴整份复制口味，「In Stock」「Pickup In …」「Delivery Starts At …」也成了新口味（默认勾上）
- `parseNew(text, items, { series, byHead, alias, ignore })`：
  - 给了 series（界面上选的）且没开 byHead：**都加到这个系列**，清单里的【系列】标题 / 只写系列名的行 / 「X:」/ 开头是系列名，只记在每个结果的 `sec`（哪一段）；没给 series 或 byHead：照以前，标题管下面几行
  - 【…】开头的行 = 标题（括号里认系列名或复制口味的叫法 alias，如【IGET One】→ One），后面接着写的口味照认（12-02 的 Storm 清单）
  - 口数（9K / 12k / 9000 puffs）不当名字；ignore 里的整行跳过（界面传复制格式的 head、foot、ghead）；表情开头、冒号结尾的一行（📦In Stock:）当标题
- 界面 pasteFlavors：下拉改叫「加到哪个系列」；清单里有跟选的不一样的标题 → `.nf-secs`「现在都加到 X。不要的那段点掉」+ 每段一个 `[data-nfsec]`（Ali 10 · Bar Pro 16…，点了划掉、不加）+ `#f-nfbyh`「不对，按标题分到各自的系列」（再点「都加到 X」切回）
- 测试：parsenew_test 新 6 条（旧代码 6 条全不过；真实口味表盲测照旧全过）、test_paste_flavors 84（旧测试里粘几个系列的，先点「按标题分」再照旧查；新加「选 Ali、粘【Bar Pro】那段 + 开头结尾」）

## v54：订货单口味格子按盒点（feat-po-box，2026-12-06 01:14）
- Bowen：订货那里选了口味之后，底下应该能直接点几盒几盒（跟快速下单一样）
- poForm 的 renderTiles：选了的口味底下 `[data-pbox]`「整盒」（不到 10 根 → 补成 10）/「+1盒」（再加 10），右上角 `.t-n` 整盒时写「2盒」；`[data-psub]`「−」整盒时一次减一盒（30 → 20 → 10 → 0），不是整盒减一根。PO_BOX = 10
- 测试 test_po_quick 42（旧/新结构）

## v55：换新版换不上（fix-sw-update，2026-12-06 02:06 Bowen：v54 发布十几分钟手机还是没更新）
- 真 Service Worker 模拟（tests/test_update_sw.py）复现：sw.js 装新版时 `addAll(SHELL)` 走浏览器缓存——GitHub Pages 每个文件 `max-age=600`、CDN 也可能给 10 分钟内的旧文件
  → 新版本号的壳里装进旧 index.html / shim.js / orderparse.js，以后一直从这里打开旧版；「有新版」点了也没用（v54 代码：点了等 20 秒还是旧版）
- **sw.js install**：SHELL 里 App 本身的文件 `?v=CACHE` + `cache:"reload"` 找服务器要（浏览器缓存、CDN 里都没有这个地址），存回不带 ?v= 的地址；`./`、`index.html` 里 `app-version` 不等于 CACHE（服务器只换了一半）→ 删掉这份、install 失败，旧版照常用，下次再试。vendor/ 照常拿
- sw.js fetch：`/sw.js` 不经过 Service Worker、不存；网络优先那一支存 App 本身的文件时去掉查询参数
- **shim 查新版**：`fetch("sw.js?t=时间")`（绕开 CDN）；`check(force)` 返回 same / new / fail / skip；`upgrade(to)`：① reg.update() 等新 Service Worker 生效 ② 存的 index.html 还不是 to → 这一页自己带 ?v= 下载 FILES、核对版本号、换进存的那份 → 刷新。
  `window.__fbCheckUpdate()`（强制查）、`__fbUpgrade()`、`__fbVersion()`
- **设置 →「版本」**：`#ver-sum`「这台手机现在是 v55」+ `#ver-chk`「检查新版」（最新的写「已经是最新的」，有新版直接换，查不到写没网）；镜像里没有 __fbCheckUpdate，按钮藏起来
- 测试 `tests/test_update_sw.py` 13（开着真 Service Worker、服务器 max-age=600、几次发布文件时间错开——**同一秒写的文件 SimpleHTTPRequestHandler 按秒比会回 304，测出来是假的**）：
  缓存 / CDN 给旧文件时点「有新版」变新版、只留一份缓存、壳坏了点一下修好、服务器只换一半不装、换好再打开是下一版；v54 代码卡在「点了还是旧版」。test_update 10（Playwright 拦 `**/sw.js*`）
- 浏览器自己什么时候去查 sw.js 不一定（iPhone 也一样），测试里显式 reg.update()；手机上靠打开 8 秒后 / 切回前台的「有新版」→ 点一下

## v56：删掉口味、拼错一两个字母的提醒（feat-item-del，2026-12-06 02:59）
- Bowen：拼写拼错了、其实是同一个香型的会同时存在，想删也没有删除按钮。真实数据（12-06 02:59）：Ali Plus 02:58 粘贴加的「Chuppa Chupps Strawberry」= 已有的「Chupa Chupa Strawberry」，没有任何记录；
  别的系列名字相近的几对（Blackberry / Blueberry Ice、FTP / WTF、Strawberry Kiwi / Ice）都是真的不同口味
- `itemRefs(sku)`：流水 / 订单（lines、pick_split）/ 订货（lines、swaps）/ 往来（out、in）/ 客人问过（followups 的 sku、wants）有几条。编辑香型最下面 `.it-del`：
  一条都没有 → `#f-idel`「删掉这个口味」（点两下；删前再查一次，另一台手机刚记了就不让删）；delete items 文档（shim 软删除），五个购物车里有它就拿掉；有记录 → 不给删，写出有哪些记录，提示改成停售
  - 有记录的拼错重复口味要「合并」（把记录搬到对的那个），这次没做：真实数据里没有这种情况
- parseNew「很像」多一条：词数一样、按顺序每个词一样或差 ≤2 个字母（短词 ≤1）、至少一个不是 ice 这种的词一模一样 → like（界面「很像已有的 X，是同一个就取消勾」，照样勾上，不当成已有）。
  以前每个词只容一处拼错，Chupps ↔ Chupa 差两个字母，连提醒都没有。Lemon Ice / Melon Ice 只有 Ice 一样，不提醒。拿 Bowen 02:58 那次粘贴重放：现在 Chuppa Chupps Strawberry 标「很像已有的 Chupa Chupa Strawberry」
- 测试 `tests/test_item_del.py` 24（旧/新结构）、parsenew_test 新 1 条（真实口味表盲测照旧全过）

## v57：系列标签按复制口味的顺序（feat-ser-order，2026-12-06 15:46）
- Bowen：快速下单的系列标签按复制出去的清单的顺序排。`allSeries()`（所有系列标签共用：快速下单、订货口味格子、合伙人点口味、补货、排行、新增香型的下拉…）= 复制格式 `meta/copyfmt.order` 里排好的在前，剩下的照旧（SERIES + 口味出现的先后）。
  copyFmt 在脚本后面才定义，刚开始跑时 try 取不到就先照旧；格式到了，快速下单标签的 data-k 变了会重画
- 真实数据：标签变成 Ali、Ali Plus、Bar Pro、One、Storm、Star、Cig（以前 Bar Pro、Ali 在前）
- 测试 test_inv_mode 40（复制格式改了顺序，标签跟着变、选着的系列不变）
- 同一天的数据改动：Ali Plus 跟 Ali 统一口味——XF-124 改名 Chupa Chups Strawberry、4 个补中文名 / 括号说明，新加 Ali 在售的另外 17 个（XF-133…149，库存 0，$70 / $33）。
  第一份 `Claude改动-20261206-1549.json` 之后 Bowen 自己加了 XF-132 Watermelon Ice、编号撞了 → 换成 `Claude改动-20261207-0323.json`（12-07 已确认，口味数 135）
  golden 改前改后只有口味数 +18 和这 18 个的成本价不同，库存 / 卖出 / 钱一分不差

## v58：预定「复制给客人」（feat-resv-copy，2026-12-07 23:21 Bowen）
- Bowen：已经记好的预定里，一键复制给客人「会拿到什么」的清单。预定卡片点开 → 「复制给客人」`[data-copy-cust]` → `copyOrderCust` → `orderCustText(o)`，一点就复制（复制不了才弹出文字框）
- 英文（客人看的，跟复制口味一样）：「Hi 名! Here's your order:」→ 口味按系列分组（【叫法】、括号说明、系列先后都照复制口味的格式 copyFmt；同口味几行合成一行、×根数；只知道系列的写 Flavour TBC）
  →「💰 Total: $」（orderTotal；有配送费写 incl. $X delivery）→ 付过「✅ Paid」→「📅 Mon 7 Dec, 4:45pm」（没定时间只写日子）→ 自取「📍 地点库里那段话」（placeCopyText）/ 配送「🚗 Delivery to 区」
- 不写成本、合伙人、备注、中文名、谁记的。
- **格式能改**（12-08 10:58 Bowen「复制给客人的格式能不能编辑」）：设置 →「复制给客人的格式」(custFmtForm)：一段模板，`{名字}{口味}{总价}{已付}{时间}{配送}{地点}` 换成这一单的（orderCustVals → fillCust）；
  一行里的 {…} 这一单都没有（没付钱、没定时间、不是配送）整行不要；没写名字时开头「Hi {名字}!👋」这种称呼去掉。点 {…} 插在光标那里，下面拿一单真的预定实时预览，「恢复默认」。
  存 meta/custfmt { tpl }（默认 = 空 → CUST0，跟原来逐字一样）；META_C 里，iPhone 没读到格式时跟复制口味一样先交 ClipboardItem(Promise)。测试 tests/test_resv_copy.py 26（旧/新结构，逐字比）
- test_promo 两处「加图片」原来固定等 600/500ms，全套一起跑时偶尔不够（12-08 一次）→ 改成等到出现两张图（最多 5 秒）
- **顺手修粘贴客人清单（parseSale）**：12-07 真实口味表盲测出现「没标猜的认错」——「黑莓冰 1 pcs / One Raspberry Grape Ice x3 / Blackberry Yogurt Ice Berry 2支」：第三行先被主系列 One 猜成 Blackberry Ice，
  再按「名字写全了」换回 Bar Pro 的 Blackberry Yogurt Ice Berry，可 Bar Pro 没货 → 又被「没货换成有货的系列」换成 Ali Plus 的 Blackberry Ice，跟第一行合成 3 根。
  现在「没货换系列」只换成**同一个口味名**的别的系列。parsesale_test 加一条（旧代码不过）；12-07 / 12-01 真实口味表盲测都是 0。
  注意：盲测的随机数（LCG 用浮点乘）会掉进短循环，同一份清单重复出好多次（这次 75 = 一份清单 × 75 次），数字看着大其实是一个例子
## v59：口味格子按水果分组（feat-fruit-group，2026-12-08 15:54）
- Bowen：快速下单里名字按字母或按水果放在一起会更方便；这类改动应该在设计时就想到。
- **重放真实数据**（12-08，过去 897 次点口味，在当时的库存下算格子位置；脚本在仓库外 /home/claude/ux1208）：
  以前（有货的按剩几根排）平均第 6.8 格、75% 在第一屏（前 9 格），但同一个口味两次之间 64% 换了位置（平均挪 2.3 格）；
  全部按水果固定位置 13.1 格 / 36% / 3%；**有货的先按水果分组、没货的跟后面 7.0 格 / 73% / 38%（平均挪 1.3 格）← 用这个**
- `fruitGroup(i)`：英文名 + 括号说明里**第一个出现的水果词**定组（Chupa Chups Strawberry → 草莓；Grapefruit → 柑橘不算葡萄 `grape(?!fruit)`）；没有水果词才看 薄荷 / 糖果·饮料 / 烟草；都没有 =「其他」（California Sunset、Double Drive，补了括号说明就会自己归进去）。
  组的先后固定 FG_ORDER：草莓 → 莓果 → 西瓜·瓜 → 葡萄 → 桃 → 苹果 → 热带水果 → 柠檬·柑橘 → 薄荷 → 糖果·饮料 → 烟草 → 其他。`byFruit` = 组 → 英文名字母 → 编号
- **试过、不要**：每组上面一行组名（`grid-column: 1/-1`）——一两个口味的组也独占一行，Ali 有货 9 个从 3 行拉成 7 行。现在格子连着排，同组左边一条同色细条（`fgCls` → `.tile.fgN .t-main { box-shadow: inset 4px 0 0 var(--fg) }`）
- 用在（v63 起快速下单改成跟复制口味一样按售价、字母，见 v63）：快速下单（有货 → 「没货 · 点了找合伙人拿」一行 → 没货 → 停售；搜的时候、「在全部系列里找」不分段，`groupedTiles`）、订货单口味格子（只按组，不分有货没货）、合伙人点口味（选了系列时有货 / 没货分段）、库存一览（有货在前，组内按水果字母，不加色条）。
  到货分配照旧按字母（11-29 Bowen 要的）
- 测试 `tests/test_fruit_group.py` 12（旧/新结构：分组顺序、Grapefruit、卖掉几根不换位置、搜的时候不分段、订货单）；test_po_quick 改成新顺序（莓果 → 葡萄 → 热带）

## v63：库存复制、预定里就处理上次少给多给、优惠（feat-1213，2026-12-13 10:22 Bowen）
- 12-12 另一个改法（直接卖掉被预定的货不记找合伙人拿）Bowen 看完说不改：他照旧记找合伙人拿，预定取消了就把同口味还给合伙人（记往来「他拿」，同系列一根抵一根）。分支 resv-steal 没合进来
- **库存一览每个系列一个「复制」**（`.sb-cp[data-sbcp]`，能卖的 > 0 才有）→ `copyStockList(sr)` / `stockListText(sr)`：「系列叫法 口数」一行（copySer + puffsOf），下面「English Name ×N」，最后「Total: N」。
  数字跟库存一览一样 = 扣掉预定还能卖的，0 根不列；`noCJK()` 去掉所有中文（Bowen：不要中文）。copySer / puffsOf 定义在后面，只在点的时候用
- **上次少给 / 多给（下次核对）在记预定时就处理**：saleForm 的 wireBal take 一律 true；提醒 `#f-balold` 在 layout() 里挪到客户名字下面（交货那块上面）。
  勾「这单少收 $X 抵掉 / 这单一起收回来」→ 存在预定上（bal 里 kind back；custBal 不算预定）；合计下面「到时候收 $X（合计 … − 上次多给的 …）」。
  这个客人别的预定已经说好了 → 只写「已经说好在 X 那单预定里抵掉」，不给再勾（记卖出也一样）。预定卡片「上次多给 $10 · 这单抵掉，收 $50」（`balBack(o)`）；复制给客人的总价写到时候收的数「$50 ($10 credit from last time)」/「$65 (incl. $5 owed from last time)」。
  结算：预定上有 back 也先弹出选付款那页（payPickSettle），wireBal 按那时候的数重算——中间点了「不追了」或别的单抵掉了，就不再抵（不会凭空多一笔欠款）
- **优惠**（`#f-discon` 跟「按整单总价」并排，只能选一个）：照单价算，减掉优惠，配送费照收；合计写「$185（货 $180 − 优惠 $15 + 配送费 $20）」。
  存法跟整单总价一样：`lump_total` = 货款 − 优惠、单价按比例摊开（收入、净赚、对账都不变），另外存 `disc`（优惠）、`disc_list`（填的单价，编辑时还原；对不上就按比例放大）。
  改已卖出的单 / 结算要填价只有整单总价：总价没改留着 disc，改了去掉（`discKeep`）。卡片「优惠 $15」；复制给客人「(incl. $20 delivery, $15 off)」
  - 真实数据（12-13）：11-20 以来 306 单里 37 单用整单总价，几乎都是照单价少一个整数，其中 16 单有配送费 → 本来就是在打折
- **快速下单按复制口味清单的顺序**（12-13 11:56 Bowen：按复制列表那样按字母排，带颜色的小点留着）：`byCopy` = 售价低的在前（没填的最后）、同价按英文名字母；plainFlavours 也用它（两边一定一样）。
  有货在前 →「没货 · 点了找合伙人拿」→ 没货 → 停售 照旧；水果小圆点（fgN）照旧。订货单、合伙人点口味的格子还是按水果分组（byFruit）
- **复制给客人最后多出客人名字**（12-13 20:04 Bowen）：不是代码算错，是他 12-09 存的模板最后一行「📍 {地点}{名字}{名字}」（v61 以前点 {名字} 插到了最后、开头的「Hi {名字}!」被删了）。
  v61 只管了没选地点的单（整行不要）；选了地点的单复制出来是「…car park.」后面紧跟两遍客人名字。设置里「复制给客人的格式」的预览以前挑口味最多的那单——正好没选地点，这一行不出来，所以他看不到。
  现在预览挑「填得最全」的一单（总价 / 已付 / 时间 / 配送 / 地点 有几样），模板里多出来的东西一眼看得到。模板本身要 Bowen 点「恢复默认」再保存（中转站改动不让写 custfmt）。test_resv_copy 36（旧代码预览那几项不过）
- **复制给客人写时间段**（12-13 20:23 Bowen：选了几点之前 / 几点到几点也要写出来）：{时间} 以前只有约好几点才写「, 3pm」；现在没约好、写了预定表「还没定」那栏（call_win）的也写：
  「, 3–4:30pm」「, before 6pm」「, after 10:30am」「, 11am–1pm」（跨中午两头都写 am/pm）。约好几点的优先。真实数据 37 单用过这栏（以后 23、之前 5、区间 8）。test_resv_copy 44
- **订货缺货退款**（12-13 21:52 Bowen：订的货差几盒、供货人说没有了，剩下的要退款）：还没到齐的订货单多一个「缺货退款」（还没付 / 代销的叫「没到的不要了」）→ `refundForm(pid)`：
  每行没到的口味 − 数字 ＋（rcvStep、`.al-row.rcv-al`）+「没到的全退」；退款 = 单根成本 × 根数（不能改：供货人退的就是当时付的价；没填单价的按 0 并提示先「编辑」填）。
  付过钱的：「已经退了」（选怎么退的、哪天）/「还没退，先记着」→ 卡片「等 X 退 $ · 收到了 · 撤销」（`refundGotForm`），这张订货单一直算进行中（isOpen 加 `poRefWait`）；还没付的：直接去掉，欠他的跟着少。
  存：lines 减掉（没到过的拿掉，到过的留着，跟换货一样）、total 重算、进货成本支出跟着（`poExpSync`，换货那套）；`po.refunds: [{id, date, at, out:[{k, t, qty, line}], amt, kind: refund|cancel, got, got_date, payment…}]`；
  撤销 `voidRefund`：根数加回去（line 快照用来补回被拿掉的行）。新结构 refunds 跟着订货单源头存（purchases 整份 clone）。
  **现金流**：订货单金额减掉了，付款那天按当时付的算（poPaid + 这张单的退款），收到退款那天算回来（`poBack`），「进货付款」那一周可能是「+$X（退款）」。收入、净赚不变（成本只算到了的货）。
  `poUnpaid`：一行都不剩的订货单不算欠钱（没到的全不要了）。真实数据：12-06 一张 Ali Plus 订货（合伙人那里订的）差 10 根，就是这个情况。测试 `tests/test_po_refund.py` 56（编的数据，旧/新结构）
- **通知（替代活动）**（12-14 01:48 Bowen：节日时要发通告；标题右边已经有地点、复制口味，太挤；设置太远不好找）：活动的东西原样（meta/promos、图片存这台手机、一起复制），名字都改成「通知」。
  入口：**客户页最上面 `#cx-note`**（`renderNotice()`，renderCustomers 和 meta/promos 监听里都画）：在用的每条一行「📢 标题 + 第一行字」+「复制」（有字有图 = promoCopyAll 一起复制，只有字 = 复制文字），点标题打开全部通知；
  一条都没在用 → 一行小字「📢 通知：节日、放假要告诉大家的话…」。设置里那块也改叫「通知」。test_promo 74
- 测试 `tests/test_disc_bal_copy.py` 92（编的数据，旧/新结构；旧代码第一项就不过）；test_cust_bal、test_stock_zero 各改了一项（预定上现在能勾 / 标题多了「复制」）；test_fruit_group 快速下单那项改成按字母

## v64：记预定不带默认时间、老客人地点带上次交易的、点时间框从整点开始（fix-meet-default，2026-12-20 Bowen）
- Bowen：记账时一写客人名字就有一个默认的时间，不要；老客人的地址可以是上次交易的地址；时间取现在的整数比较方便
- 原因：`wireMeetCust` 把客户资料里的 `call`（几点方便联系）填进「还没定」的从几点 / 到几点；这个 `call` 是 `afterMeet` 每次存预定时自动记进去的 → 每次都是上次的时间。
  真实数据（12-19）220 个客人里 46 个有 call（13:06、09:11 这种）。预定卡片在这单没写时间时也拿 cc.call 显示
- 现在：
  - 写了客人名字 → 只带地点：`lastPlace(name)` = 他的单里按 date、at 最新、写了地点的那一单；没有才用资料里的 place。换成没地点的客人，自动选的取消；自己点过地点不动；
    **编辑已有的预定打开时不动地点**（以前配送单没写地点，点编辑再保存会被悄悄填上地点和上次的时间）
  - 时间一律不带；`afterMeet` 不再把这单的 call_win 写进客户资料（资料里的「一般几点方便联系」只在编辑资料时自己填，以前存的照旧留着）；预定卡片这单没写联系时间就不写
  - 空的时间框手指点开（pointerup；滑动页面是 pointercancel 不填）先填下一个整点：14:49 → 15:00，整点不变，最晚 23:00；到几点 = 从几点 + 1 小时，只写了到几点时从几点 = 到几点 − 1 小时。
    打开表单时照旧空着。iPhone 上空时间框一点开本来就会自己填现在几点（真实数据约好几点的 141 单 65 单是零碎分钟），现在从整点开始滚。**还没在真 iPhone 上验证 pointerup 在滚轮弹出之前**
- 测试 `tests/test_meet_default.py` 54/54（编的数据，旧/新结构；旧代码 19 项不过）；test_place_fu「记预定写 Ben」改成联系时间空着、卡片不写资料里的时间

## v65：合伙人手上的货（feat-pstock，2026-12-22 Bowen）
- Bowen：我手上卖完了、合伙人手上有的口味（他看过合伙人的仓库），复制口味照样列出来，客人下单就当场找合伙人拿。他要的是「点选那些口味 = 默认我都有」，根数不是必须的
- 存 `meta/pstock = { list: [{ who, at, have: { sku: 根数 | null } }], at }`（null = 有，不知道几根）。只是「他手上有什么」，不进账、不改我的库存。
  META_C 里（fb-meta 手机缓存，打开马上能复制）；镜像 mirror_shell 抄；中转站改动可以写（INBOX_META 加了 pstock，Bowen 在对话里发合伙人的清单时可以帮他记）；import.html 恢复不管它
- `pStock()` → `{ sku: [{ who, n }] }`（按 S.pstock/moves/orders/transfers/items 引用缓存）：n = 记的根数 − 记了以后（at 之后）从他那拿的（随单拿流水 `-pick` 的 partner/pick_from、往来 in）− 预定里要找他拿还没拿的（resvAlloc().groups；没写找谁的每个人都扣）。null 的一直是 Infinity。`psN / psTxt（「X有 3」）/ psPick(short)`
- 用在：
  - 复制口味 `plainFlavours`：手上能卖的 + 手上 ≤ 0、不是停售、有人有的；整个系列只有他有也列出这个系列。返回 pn，提示「其中 N 个是合伙人手上的」；没读到过 pstock 的手机跟格式一样先交剪贴板再等
  - 库存一览每个系列的复制 `stockListText`：他有的也列，知道几根写 ×N，不知道的只写名字（Total 只加写了数的）；只有他有的系列也出「复制」；零库存那行写「X有 3」（`.sb-ps`）
  - 快速下单：他有的跟有货的排在一起（rank 0，跟复制口味同顺序），格子写「X有 3」（`.t-ps`）；「在全部系列里找」也列
  - 记单缺货：「找谁拿」默认 `psPick`（能补上最多根的那个人），没记才用最近一次找的；提示「葡萄冰 ×2（X有 3）」
- 合伙人页余额下面 `#ps-list`「合伙人手上的货」：每人一行「X 手上有 N 种 / 你没货的 N 种会一起复制 · 哪天记」，3 天以上橙色「记得更新」；「＋ 记一个」/ 点一行 = `pstockForm(w)`：
  系列标签 + 搜索 + 口味格子（点 = 他有，再点取消；写你剩几根）、「粘贴他发来的清单」（FBParse.parseOrder，unit pc、几盒 ×10，没写数 = 不知道几根）、下面按系列列出来每行填几根（可空）/ ×、「全部清掉（他没货了）」。
  打开时是现在还剩的数；存 = 整份换掉这个人的、at = 现在；填 0 = 他没了；一种不留 = 去掉这个人。改已有的人名字不能改
- **v66（同日 21:51 Bowen）：停售的合伙人有也当有货卖**——「有货比停售优先，停售只是因为我没货，所以默认标停售」。复制口味、库存复制、快速下单（不灰、不进「停售」那段）、库存一览零库存行、合伙人页「你没货的 N 种」、记货表单的口味格子都不再看停售
- 测试 `tests/test_pstock.py` 58（编的数据，旧/新结构：复制口味、停售的他有也列、粘贴、默认找谁、卖了扣、预定扣、往来扣、改、清掉、再打开 Firebase 慢 4 秒照样带上）
- 12-22 Bowen 说 v65「App 里看不到」：服务器是 v65、全套测试绿；手机多半是一直开在后台没重新加载。让他看 设置 →「版本」那一行，点「检查新版」

## v67：一单找两个合伙人拿，跟一个人结账不会把另一个人的也结掉（fix-split-settle，2026-12-30）
- Bowen：复制给合伙人甲的对账单 Ali 46 根，过了一会儿只剩 44 根。真实数据：一单客人的货 Ali 两根找甲拿、Storm 一根找乙拿（订单 pick_from = 甲，**没有 pick_split**，每条拿货流水记了 partner）；
  晚上跟乙结账 → 新结构把整单记成「结过了」（partner_settlement_id）→ 甲那两根 Ali 从对账单消失，乙那根 Storm 反而还挂着欠款
- 原因：v2.js `project()` 现算结账反向指针时只看订单有没有 pick_split / partner_settlements，没有就整单记 partner_settlement_id。旧结构 App 写的是按人记（partner_settlements），所以只有新结构错
- 现在一个规则（App 写入、v2 现算两边一样）：这单的拿货流水（picks 的 who，没写用 pick_from）+ pick_split 里的人 = 这单找过谁；
  只找过一个人、而且就是 pick_from → partner_settlement_id；别的情况（几个人、或者只找了一个但不是 pick_from 写的那个人）→ partner_settlements {人: 结账id}，只记这次结账的人
  - migrate() 存 `v2.pss: true`：原来是按人记的单，现算时照样按人记（不然只找一个人的按人记单会被改成整单记）
  - 顺手修的少见情况：订单上 pick_from 写甲、货记的是乙拿的 → 以前两种结构结完乙都还显示没结
- 不用改数据：新结构是现算的，换上新版自动对。真实数据（12-30）：甲 Ali 46 根、合计跟他发出去的那份一字不差，乙两清
- 测试 `tests/test_split_settle.py` 22/22（编的数据，旧/新结构；旧代码两种结构各有不过的）；v2_fuzz 的结账模型改成跟 App 一样（只结这个人的、按人记、已结的拿货不改）；
  真实数据往返、3 个种子 × 2000 步、test_v2_diff 18、test_v2_migrate 12、test_v2_relay 10 都过
- **test_v2_migrate 用真实数据要去掉 log**：假 Firebase 刷新前把数据存 sessionStorage（约 5 MB 上限），12-30 的真实数据存不下，迁移后刷新丢一半 → 卡在「确认迁移后自动刷新」。去掉操作记录（迁移不碰它）就过
- test_mirror：镜像抄 meta/pstock（v65），条数比对给它开例外（以前只有 log、places），不然用真实数据不过

## 已知问题
- 撤销**已卖出**的单（voidOrder）会把这单找合伙人拿的流水和拿货支出一起删掉 → 欠合伙人的钱跟着没了；撤销**预定**走 releasePicks（改记成「他给我货」的往来），已卖出的单没有。还没改（12-30 查账时发现，当天的问题不是它）
- （已修，feat12）以前每个集合 `limit(1000)` 没有 orderBy，按文档 ID 取前 1000 条：超过后先丢 t- 开头的合伙人往来流水，再丢最新的。库存流水 2026-11 每天约 18 条，原本 12 月中旬就会超
- 一单的几条写入还不是一个 batch（中途关掉 App 理论上可能只存一半）—— v2 下一单只写一条源头，基本解决
- （已查，2026-11-10）约 60 处 catch：大部分是记住界面设置（localStorage）、删照片、复制文字的退路，吞掉没事；
  会让账出错的 5 处已改（数据结构版本 ×2、确认迁移、迁移后旧结构改动、中转站「写入过没有」）。写入失败本来就由 shim 的红字计数兜底

## v60：水果分组改成小圆点（fix-fruit-dot，2026-12-09 09:35 Bowen：这些颜色太丑了，完全没质感）
- v59 的样子：12 种高饱和色、格子左边 4px 粗边条（`box-shadow: inset 4px`）。还有一个 bug：颜色变量叫 `--fg`，跟全局文字色重名 → 选中的格子里「整盒」「−」（`color: var(--fg)`）被染成水果色（草莓组是红字）
- 用真实数据截了四种给 Bowen 看（/home/claude/d1209/design，仓库外）：不用颜色 / 中文名前小圆点 / 整块淡底色 / 淡色细边条。
  淡底色在 Bar Pro（一组好几个）区域感最好，但 Ali（每组一两个）变成花布、深色模式发脏；细边条在圆角处弯着、还是条。**选小圆点**：不跟「剩」绿、「订」橙这些状态色抢
- 现在：`.tile.fgN .t-cn::before` 7px 圆点，变量改叫 `--fgc`；12 色同明度同低饱和（OKLCH L .72 C .10；烟草 L .58 偏棕），浅色深色同一套；「其他」（fg11）不画点（灰点像不能点）。没有中文名（t-cn）的格子没有点
- test_fruit_group 16（旧代码 12/16：有边条、按钮红字）

## v61：介绍并进「复制口味」；复制给客人的 {名字} 不算数（feat-copy-desc，2026-12-09 18:16 Bowen）
- Bowen：介绍和口味整合成一个按钮「复制口味」；每个系列下面给一行让我编辑、介绍那个系列；「介绍」按钮去掉。
- `plainFlavours(f, pm, dm)`：每段 =【叫法】口数 | $价钱 → **介绍一行**（meta/series.desc，没写就没有）→ 口味。整个系列没货 = 整段不写，介绍也不写。
  复制格式新选项 `desc`（「系列介绍」，FMT0 默认开）；关掉「【系列】标题」时也不写介绍（介绍跟着标题）
- 「复制口味的格式」每个系列一块 `.cf-sblk[data-cfr]`：↑↓ / 叫法 / 口数 + 下面 `textarea[data-cfd]` 介绍（跟着字长高，↑↓ 整块一起挪）。保存 `saveSeriesDoc({puffs, desc})`（合并，别的字段不动）
- copyPlain：格式**或系列资料**这台手机还没读到过 → 先交 ClipboardItem(Promise)，等两样都到（以前只等格式，口数也可能缺）
- 去掉：标题右边 `#hd-guide`、设置「复制介绍」（gd-sum / guideForm / parseGuide / guideText / copyGuide）。设置里改成一块「活动」放 `#set-promo`。
  `meta/copyfmt.ghead`（以前介绍的第一行「📖 Product Guide」）不再用，数据留着；粘贴新口味照旧拿它当要跳过的行
- **复制给客人「地址不填就有 bug」**（同日 09:35）：真实数据里 Bowen 09:24 存的模板最后一行是 `📍 {地点}{名字}{名字}`（点 {名字} 插到了最后——iPhone 上点按钮时模板框失焦，selectionStart 不可靠），
  「一行里有一个 {…} 有值就留着」→ 配送没选地点的单复制出来「📍 名字名字」。
  - fillCust：**{名字} 不算数**——一行里除 {名字} 以外的 {…} 都空就整行不要；只有 {名字} 的行照旧
  - 插入按钮：记住模板框里光标最后在哪（keyup / click / select / input / blur），pointerdown preventDefault 不让模板框失焦；一次都没点过模板框 → 不插、提示先点位置；插完光标留在后面
  - Bowen 存的模板本身还要他自己去掉末尾的 {名字}{名字}（中转站改动不让写 custfmt）
- **镜像库存算成负数**（顺手查到，main 上也一样）：业务代码每类记录 `limit(1000)` 没有 orderBy，手机 shim 早就不管（feat12），镜像外壳以前照着截 →
  流水过了 1000 条（12-09 真实数据 1376 条）后镜像只读到 1000 条，库存 −1106。mirror_shell 的 wrapQ 现在也是：没排序的 limit 不管，orderBy().limit(n) 照旧。
  test_mirror 用真实 fixture 才测得出（GitHub 上编的数据不到 1000 条）
- 测试：test_guide 40 重写（复制口味带介绍、联动、格式里改介绍 / 挪顺序 / 关选项、再打开先用手机存的、新手机等系列资料）；test_resv_copy 34（Bowen 的模板、插入位置；旧代码 3 项不过）；test_promo 64

## v62：结算预定按记单先后找合伙人拿；记错的「找合伙人拿」能改（fix-settle-pick，2026-12-11 13:32 Bowen）
- Bowen：一个客人的单里一根草莓椰子西瓜账上写找合伙人拿，可他没找合伙人拿、自己手上有；也找不到地方撤销 / 编辑。
- **原因（真实数据 12-11）**：那单预定 12-07 记（带 pick_from，因为 Ali Plus Skittles 没货）；12-10 另有一单 5 根草莓椰子西瓜的预定；手上正好 5 根。
  预定页 resvAlloc 按记单先后分货 → 那单那根有货；可结算的 `commitSale` 用 `reservedQty(oid)` 把**所有**别的预定都排在前面 → 差 1 根 → 记成找合伙人拿。下午那单 12-10 的预定被撤销了，这根拿货记录还挂着
- `resvShort(o, lines)`：跟 resvAlloc 同一个规矩——按 date、at 先后，比它早的预定先用手上的货（各单已拿到的货归各单），比它晚的不算 → {sku: 还差几根}。
  settleNow / settleForm 在把订单改成 paid **之前**算（改了以后 S 里它就不是预定了），传给 `commitSale(…, short)`。直接记一笔卖出照旧（比所有预定都晚，货先留给预定）
- **已卖出的单改掉记错的拿货**：编辑订单（orderEditForm，已卖出）最下面 `#f-opk`「这单找合伙人拿的」：每条拿货流水一行 +「没找他拿，用自己的货」`[data-unpick]`（arm 点两下）→ `unpick(o, mid)`：
  删拿货流水、拿货支出减掉（全没了就删）、这单没有拿货了就清 pick_from / pick_split。跟他结过账的写「已跟 X 结过账」没有按钮；手上顶不上（库存 − 这几根 < 0）不给改。
  合伙人页往来记录里「随单」、没结的那一行多一个「看这单 · 没找他拿？」`[data-pk-order]` → 打开那单的编辑订单、滚到这一块
- 测试 `tests/test_settle_pick.py` 32（编的数据，旧/新结构：早记的预定结算不找人拿、晚记的差几根才找、更早的预定照样优先、改成用自己的货、顶不上不给改、结过账不给改、合伙人页入口）；旧代码第一项就复现 Bowen 的情况
