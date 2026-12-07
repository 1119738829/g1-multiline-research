# Plan A 复现踩坑清单

> 一套 Google Play 多商品订阅「Item 级换购」链路（30 GB + Add-on → AI Ultra）的实测记录。
>
> 2026-12-03 首版（单账号跑通三步）；2026-12-04 补录多账号批量实测的 10 条新坑与 3 条修订。

---

## 0. 一句话结论

**脚本本身没问题，真正的门槛全在 Play 侧：计费国家、付款方式、订阅状态。**
三步都跑通过的判据只有一个：

```
Google One 应用首页「当前方案」= Google AI Ultra
```

Play 订阅页显示有 Ultra **不代表**权益已开通。

**2026-12-04 追加**：第三步能不能落地，取决于**顺序**——先在 Play 关掉「自动续费」（取消订阅），再拉起收银台。
顺序反了这一条挡掉的号，比网络和环境加起来还多。

---

## 1. 环境层

### 1.1 frida 版本必须 16.x，且与设备端完全一致
- 现象：`等待 Frida 事件超时：ready`
- 原因：主机 frida 与 `frida-server` 版本不一致，脚本注入后 BillingClient 无法就绪
- 处理：主机装 `frida==16.x` 到独立 venv（不要动系统那份），设备推同版本 `frida-server`，路径固定为 `/data/local/tmp/frida-server-<version>`

### 1.2 adb 必须是 root
- 现象：`adb: error: failed to get feature set: device offline`、回查 `library.db` 失败
- 原因：`adb root` 会重启 adbd，连接短暂 offline；若脚本运行中触发，后续所有 adb 操作全崩
- 处理：**跑脚本之前先手动 `adb root` 并确认 `id` 为 `uid=0`**，让脚本里的 `ensure_root()` 直接跳过

### 1.3 模拟器联网方式决定能否出网
- 桥接模式：设备直连局域网，需要局域网内有可用代理
- NAT 模式：设备经宿主机出网，宿主机的代理/TUN 自动生效
- 现象：Play 商店一直「请重试」
- 原因：Wi-Fi 配置里写死了失效的静态代理（`ProxySettings=STATIC`）
- 处理：切 NAT，或把代理改成可用地址；`cmd wifi` 在 Android 12 无 proxy 子命令，改配置文件会被服务重写

### 1.4 NAT 模式下必须设置全局代理
```
adb shell settings put global http_proxy <GATEWAY>:<PROXY_PORT>
```
- NAT 模式下 `<GATEWAY>` 通常就是宿主机的回环（如 `10.0.2.2`）
- **注意**：工具原版 `ensure_network()` 会执行 `settings put global http_proxy :0` 把代理清掉，在 NAT 模式下等于立刻断网，Play 收银台拉不起来 → 需要改成本地补丁：保留代理

### 1.5 磁盘
- frida-server 解压后 100 MB+，模拟器镜像十几 GB，别放系统盘

### 1.6 启动器不要提权（双击闪退的元凶）
- 现象：双击 .bat，弹一次 UAC，窗口一闪就没了；或者干脆没有任何输出
- 原因：脚本开头 `fltmc` 发现不是管理员，就 `Start-Process -Verb RunAs "自己"` 再 `exit`。原窗口退出，新窗口是独立进程；UAC 被拒或新窗口因路径带中文/空格没起来时，错误信息全落在那个已经关掉的窗口里
- 处理：**删掉提权**。adb、frida、模拟器管理都不需要管理员权限。改完的样子是：双击就在当前窗口跑，结尾统一 `pause`，出错信息留在屏幕上
- 附带：老工具目录里十几个入口（`00_*.bat` … `99_*.bat`）每个都带这段提权，极易点错文件。把老入口统一加前缀（`_legacy_*.bat`），根目录只留 2~3 个入口

### 1.7 端口探测和设备列表解析
- 现象 A：双击后 90 秒没有任何输出，看着像卡死
  原因：`for 每个端口: adb connect`，6 个端口每个默认等 15 秒，全不通就是 90 秒静默；后面再等 frida-server 20 秒，前两分钟等于全黑
  处理：先用 socket 探活（0.25 秒/个），**只 connect 真正在监听的端口**，连上立刻停
- 现象 B：明明连着却报「没有设备」
  原因：`adb devices` 的解析写死 `\t` 分隔，遇到空格分隔的输出直接解析成空
  处理：按空白切分 + 校验第二列是 `device`
- 现象 C：连了 7555/5555，反而把已经连上的 16384 挤掉
  处理：先读 `adb devices`，**已有设备就直接用**，不要盲目 connect

### 1.8 多端点并存时每条命令都要带 -s
- 现象：`adb: more than one device/emulator`，接着 root 检查、Play 检查、frida attach 全部失效；日志却只写「root 失败」
- 原因：设备同时出现 `127.0.0.1:16384` 和 `emulator-5554`，而所有 `adb shell` 都没带 `-s`
- 处理：adb 调用统一带 `-s <SERIAL>`；`ensure_root()` 里先 `connect()` 把 SERIAL 落实再判断 —— 未连接时它原本会**静默误报 root 失败**

### 1.9 注入期异常速查

| 现象 | 根因 | 处理 |
|---|---|---|
| `frida.NotSupportedError: unable to write to process memory: No such process` | 注入瞬间目标进程自己重启，拿到的 pid 失效 | 重试一次就过，不用改代码 |
| 一直停在 `等待 Frida 事件超时：ready` | Play 被系统回收，`BillingClient.startConnection` 连不上服务 | 注入前先 `pidof com.android.vending`，空了就拉起再注入 |
| `StateError: queryProducts：An internal error occurred.`，画面停在「验证身份」 | 账号被风控，要求重新登录 | 人工过验证；同一设备连续下单、频繁换号最容易触发 |
| 收银台提示「请尝试其他付款方式」 | 默认卡余额不足/被拒 | 在收银台底部换一张卡（实测 6553 被拒、7501 通过） |
| 收银台弹出后瞬间关闭，但 `code=0` | Play 静默丢弃请求 | 看 logcat 的 `responseCode`，不要拿 `code=0` 当成功 |

风控成本最低的做法：一个号跑完三步再换号；换号后先在 Play 里正常浏览几分钟；同一台设备一天别跑太多个。

### 1.10 模拟器「卡死」的恢复动作
- 现象：界面不刷新，注入端一直停在等 `ready`，像是模拟器挂了
- 原因：`adb root` 后 adbd 重启掉出 root，同时 Play 被回收 —— 两件事叠在一起
- 处理：`adb kill-server` → `start-server` → `connect` → `root` → 重开 Play，整套约 10 秒

---

## 2. 账号层（最容易误判的地方）

### 2.1 商品目录由**计费国家**决定，不是账号“国家”
- 判据：目录里有没有 `g1.30gb`
- 没有 = 该账号计费国家不在美区，第一步组不出来
- `g1.30gb` 只在美区目录出现

### 2.2 没有付款方式 → 目录回落到设备侧商店国家
- 现象：同一个账号，网页显示国家是 US，设备上查到的却是本地货币价目、且没有 30 GB
- 原因：Play 的商店国家由**付款方式所在国家**决定；没有付款方式时按设备/账号缓存回落
- 处理：给账号加一张对应国家的卡（账单地址也要对），目录立刻变

### 2.3 Play 的 `country<account>` 是**加号时刻**写下的缓存
- 加号时出口 IP 在哪个国家，就记哪个
- 现象：刚移除旧账号的几分钟内，查询用的是旧账号的价目 → 误判成“美区”
- 处理：换号后**等缓存收敛再查**，别拿第一次结果下结论
- **2026-12-04 补充：这层缓存只有 `pm clear` 清得掉**
  - 位置：`com.android.vending` 的 `shared_prefs`，形如 `country<EMAIL>">SG`
  - **只清 cache 目录（5.5 MB → 4 KB）、重启 Play，全都没用**，再次查询还是老价目
  - 有效做法：`adb shell pm clear com.android.vending`，然后重开 Play。它会按**当前出口 IP + 付款资料**重新判定国家
  - 实测：一个卡在 SG 目录的号，清完后当场变回
    ```
    g1.30gb            | US$0.89/P1M
    g1.workspace_addon | US$2.00/P1M
    g1.ai.pro          | US$199.99/P1M
    ```
  - 代价：清数据会掉该账号在设备上的登录态，需要重新登录 Play

### 2.4 促销/后台授予的权益不出现在 Play 订阅列表
- 现象：Google One 显示某项会员权益，但 `queryPurchasesAsync` 返回空
- 结论：这类权益不影响第一步（Play 认为你无订阅），但会干扰“当前方案”的判断

### 2.5 第一步要求账号**没有**活跃 Google One 订阅

### 2.6 网页显示的国家 ≠ Play 商店国家
- 现象：网页版 `play.google.com` 顶部国家写着 US，设备里查到的却是 SGD 价目、没有 `g1.30gb`
- 原因：网页顶部是**付款资料国家**；Play 客户端用的是**商店国家**，由付款方式 / 加号时 IP 决定。两套值可以长期不一致
- 处理：别拿网页的国家下结论。三个判据互相印证后再动手：
  1. 注入查询的货币前缀 —— 美区是 `US$`，SG 区是 `$` / `SGD`
  2. Google One **官方升级页**的货币符号（`SGD 1.78/月` vs `US$4.99/月`）
  3. `shared_prefs` 里的 `country<EMAIL>` 值
- 价目对照（同一时刻实测）：

| 商品 | 美区 | SG 区 |
|---|---|---|
| `g1.30gb` | US$0.89 / P1M | **不存在** |
| `g1.workspace_addon` | US$2.00 / P1M | $2.70 / P1M |
| `g1.ai.pro` | US$199.99 / P1M | $289.98 / P1M |

### 2.7 多账号设备：计费身份跟「Play 当前活跃账号」，不是 Google One 里的账号
- 现象：切到了 A 号，付款却记到 B 号名下，凭空多出一个 $2.89 的订阅
- 原因：BillingClient 的计费身份由 `com.android.vending` 当前登录的账号决定；Google One 里登录的是谁只影响 UI
- 处理：**一机一号，跑完再换**。换号后先确认设备上只有一个 Google 账号，再查一次 `library.db` 的 `ownership` 确认归属，最后才下单

---

## 3. 脚本层

### 3.1 收银台 `code=0` 只代表“弹窗拉起成功”
不代表 Play 接受你的参数。真正的结果看 `ProxyBillingActivity` 的 `responseCode`。

### 3.2 `library.db` 才是可靠的回查源
- `queryPurchasesAsync` 在注入环境里会超时或返回空列表，别用它做判据
- 回查方式：
```
adb shell cp /data/data/com.android.vending/databases/library.db /data/local/tmp/lib.db
adb pull /data/local/tmp/lib.db
# 表 ownership，字段 inapp_purchase_data 是 JSON
```

### 3.3 library JSON 的两种形态
| 订阅形态 | `productIds` | 说明 |
|---|---|---|
| 多商品 | `['g1.30gb','g1.ai.pro']` | 直接读 |
| 单商品 | `null` | 只能从 `doc_id`（`subs:<pkg>:<sku>`）反推 |

解析函数若强制要求 `productIds`，单项订阅会被过滤掉 → 轮询永远匹配不到。

### 3.4 阶段校验会拦住跨阶段
状态文件要求 `last_stage` 和 `products` 完全匹配，才能进入下一阶段。手工改状态文件恢复时要两个字段一起改。

### 3.5 一个账号一个别名 = 一个状态文件
不同账号的 token 绝不能混用，混了必然 `state 不匹配`。多账号设备上串号的真源头在 2.7，别只盯着状态文件。

### 3.6 状态文件会跟着工作目录跑偏
- 现象：第二步明明成功，进第三步却报「状态不匹配」；`<alias>.json` 跑到工作区根目录去了
- 原因：后台任务的 cwd 是调用侧的工作目录，用相对路径写状态就落错地方
- 处理：状态目录用**绝对路径**，或启动时固定 `workdir`；跑完用 `sync_state` 按实测重建一次

### 3.7 手工付款 / 直接注入会漏记状态
- 现象：用 `inject` 直接发起（没走 `record()`），下一次注入报「状态与 strip-base 不匹配」
- 处理：读一次 `library.db`，按订阅集合自动写回阶段

| 订阅集合 | 判定阶段 | 可执行 |
|---|---|---|
| `[30gb, addon]` | `initial` | `add-ultra` |
| `[30gb, ai.pro]` | `add-ultra` | `strip-base` |
| `[ai.pro]` | `strip-base` | 已完成 |

不用手工拼 JSON，一次补齐。

### 3.8 offer 选择要兼容促销型
- 现象：目录里明明有 30GB，却报「没有可用 offer」
- 原因：选择器只收「单 phase + P1M + 价格 > 0」，`eft-*` 这种「免费首期 → 后续付费」被判成无效
- 处理：三级回退 —— `[regular]`（单 phase 付费）→ `[promo]`（多 phase，末段 P1M 且 > 0）→ `[缺失]`（打印具体原因）
- 注意：要能区分「目录里没有这个商品」和「只有促销版」—— 这两种结论的处置完全相反

---

## 4. Play 行为层（最容易踩的坑）

### 4.1 `WITHOUT_PRORATION` = 立即生效、不立即扣费
账单挂到下一个周期。这是“免费一个月”的来源，不是永久免费。

### 4.2 移除基础项经常被**延后到周期末**
- 现象：第三步提交成功，但商品集合一直不变，下次付款金额里仍含旧项的价钱
- 工具对此有专门的 deferred 分支（同 token + 商品集合不变也算成功）
- **别把这个当成真正的完成**

### 4.3 关键结论：基础项不移除，权益不生效
Google One 的会员等级按订阅的**基础项**判定：

| 订阅内容 | Google One 显示 |
|---|---|
| `g1.30gb` + `g1.ai.pro` | Lite（30 GB），AI 项不生效 |
| 只剩 `g1.ai.pro` | **Google AI Ultra**，权益立即开通 |

所以第三步不是“省钱步骤”，而是**开通权益的必要步骤**。

### 4.4 第三步的顺序：先在 Play 关掉「自动续费」（取消订阅），再拉起收银台

实测能过的顺序是这一个，别反过来：

```
① 第二步确认成功，Play 订阅页显示「30 GB + Google AI Ultra」
② 等 60 秒，让订阅状态稳定
③ Play → 付款和订阅 → 订阅 → 关掉「自动续费」（= 取消该订阅）
④ 回工具重新拉起收银台 → 提交第三步（只留 g1.ai.pro）
⑤ 变更落地后，需要长期用再回订阅页把「自动续费」打开
```

- 为什么要先取消：第三步是 item 级方案变更，Play 提交前会先改写订阅状态。**收银台挂着的时候再去动订阅（点取消 / 点重新订阅），这次变更会被自己打断**，`ProxyBillingActivity` 直接死掉：

  ```
  START ProxyBillingActivity
  WIN DEATH  ProxyBillingActivity
  Activity top resumed state loss timeout
  ```

  表现出来就是 `code=0` 拉起成功、收银台秒退、库里的商品集合一直不变。
- `responseCode 6` 属于同一类时序冲突：变更进行中订阅状态又被改了一次，服务端判定当前状态不接受这次变更。**等状态稳定后重新拉起一次即可，不用重建订阅**（原先记成「取消过就永远不能改」，是误判）
- 判定只有一条：`library.db` 里 `products == ['g1.ai.pro']`，且 Play 订阅页只剩一项

### 4.5 responseCode 速查
| code | 含义 | 常见原因 |
|---|---|---|
| 0 | OK | 正常 |
| 4 | ITEM_UNAVAILABLE | 商品/地区不支持 |
| 5 | DEVELOPER_ERROR | 参数组合非法（如单商品订阅用 item 级替换） |
| 6 | ERROR | 变更过程中订阅状态被再次改写（中途取消/重新订阅）；等状态稳定再拉一次 |
| 7 | ITEM_ALREADY_OWNED | 上一步刚落地就发下一步；**第二步到第三步之间至少等 60 秒** |

### 4.6 item 级替换只对多商品订阅有效
单商品订阅用 `SubscriptionProductReplacementParams` 会直接 `DEVELOPER_ERROR`。
这也是为什么第一步必须有两个 item 作锚点。用单个 add-on 当锚点的变体实测走不通。

### 4.7 第三步收银台的正确操作
- 必须在**底部**点「更换方案 / 确认」提交；点右上角 X 或返回键只是关窗，不会发请求
- 底部只有「取消」和一个 X → 这次变更已经被 Play 拒了，回去查 `autoRenewing` 和 `responseCode`
- 取消完必须**重新拉起一次收银台**，变更才会提交（实测：先取消 + 重新拉起 = 成功；收银台挂着时去取消 = WIN DEATH）

---

## 5. 权益验证（三步都做完后）

按顺序看三处，全对才算成功：

1. **Google One 首页**「当前方案」= Google AI Ultra，按钮为「管理」而不是「升级」
2. **Google One 福利页**列出对应权益（存储空间、Gemini 倍数等）
3. **Play 订阅页**套装只剩一项，下次付款金额等于该单项价格

### 5.1 `library.db` 会读到中间态
- 现象：第三步刚提交完就读库，`ownership` 里 `g1.*` 全空；过一会儿再读，只剩 `g1.ai.pro`
- 原因：方案变更期间 Play 会**先清后写**这张表，读到的是中间态
- 处理：判定流程固定成

```
1. 提交变更
2. am force-stop com.android.vending，然后重开 Play
3. 等 8~10 秒
4. 连续读 3 次，结果完全一致才算数
```

- 教训：当天有 5 个以上的号被「空表」误判成失败，其实已经成功

### 5.2 换号即清库
- 现象：换号后想回头验证上一个号，`ownership` 里已经没有它的记录
- 原因：账号从设备移除时，Play 会清掉该账号的本地订阅记录（**服务器端不受影响**，钱照扣）
- 处理：**换号之前先验证**。已经换掉了只能去网页版 `play.google.com/store/account/subscriptions` 看

---

## 6. 资金与止损

- 每一步都会**真扣款**，没有“模拟下单”
- `WITHOUT_PRORATION` 换购当场不扣，账单挂下周期 —— 不等于免费，下周期按新价续
- 账号从设备移除 **≠ 退订**：订阅跟账号走，服务器照扣
- 退订路径：Play → 付款和订阅 → 订阅 → 取消；或网页版订阅管理页
- 出现异常下单记录时，先查 Play 的「预算与开支」页看是否有「已退款」标记
- 一张卡被拒不等于买不成：收银台会提示换卡，别当成失败退出

---

## 7. 最短可行路径

1. 账号确认：目录里有 `g1.30gb`（美区 + 已绑卡 + 无活跃订阅）
2. 环境确认：`adb root` 通过、frida 16.x 双向一致、设备出网正常
3. 只读查询：能列出全部 offer，才继续
4. 第一步：`30GB + Add-on`，付款后回查 `library.db` 得到 token
5. 第二步：保留基础项，把 Add-on 用 `WITHOUT_PRORATION` 换成目标项
6. **等 60 秒 → 去 Play 关掉「自动续费」（取消订阅）**，然后重新拉起收银台
7. 第三步：移除基础项（可能要重试；成功后方案才切换；想长期用再回订阅页打开续费）
8. 验证：force-stop Play → 等 10 秒 → 连读 3 次一致 → 三处界面核对
9. 记录下次付款金额与日期

---

## 8. 第二版（两步法）新增坑 · 2026-12-07

第一版那套三步在不少机器上直接报 `unknown param type`，所以换成了「锚点单 + 整单 mode=5」。下面这些是新链路里踩到的。

### 8.1 订单被撤，只留下 Pro
- 现象：订单页显示「已退款」，Google One 却是 Pro 5TB，不是 Ultra
- 原因：$0 的试用项会被开通，付费的 Ultra 项跟着整单撤销一起没生效
- 处理：判断权益只看 Google One 首页；想要 Ultra 得重下一单，而且卡要过得了那笔授权

### 8.2 `code 3` / 「无法购买」基本都是卡
- 现象：换号、换设备、换 SKU 全都一样失败
- 原因：付款方式被拒，真机上抓到过 `OR_CCREU_02`
- 处理：先看卡状态，别继续换号试

### 8.3 华为真机上 frida 附加被拒
- 现象：`frida.PermissionDeniedError: unable to access process with pid …`
- 原因：不是 SELinux，是 HISEC（`/vendor/bin/hisecd`）在拦 ptrace，日志里有 `HISEC: ptrace: record updated`
- 处理：Magisk 模块，在 `post-fs-data` 阶段把 `/vendor/bin/hisecd` bind 成空文件，重启后服务起不来。恢复就删模块目录再重启
- 附带：`setenforce 0` 在 EMUI 上直接报 Invalid argument，别在这浪费时间

### 8.4 Play 本地库 0 条是正常的
- 现象：`library.db` 里查不到任何 `g1.*`
- 原因：订阅记录在服务端，本地只在购买瞬间写
- 处理：看 Google One 首页，别拿本地库判断

### 8.5 HeroSMS 取号必须带 maxPrice
- 现象：库存显示十几万，`getNumber` 一直 `NO_NUMBERS`
- 原因：`service=go` 不带 `maxPrice` 不派号
- 处理：请求加 `maxPrice`（如 0.15）

### 8.6 国家下拉别去点
- 现象：键盘选不动，选项 rect 全是 0
- 原因：那是 MDC 组件，不是原生 `<select>`
- 处理：号码框直接填 `+44xxxxxxxxxx`，Google 自己识别

### 8.7 验证码框的 id 和输入方式
- 现象：填了码，页面一直提示 `Enter a code`
- 原因：写进了隐藏的 `identifierId`，而且 JS setter 改 `value` 不生效
- 处理：目标是 `#idvAnyPhonePin`，用真实按键事件（CDP `Input.dispatchKeyEvent`）

### 8.8 15 / 18 个月档，两种说法
- 有教程说这两档会让整单失败，这版把 18 个月留在车里没出问题
- 结论：跟替换模式有关，别照抄，自己拿小号测

### 8.9 真机上的 frida 端口要 forward
- 现象：工具死连 `127.0.0.1:27042`，真机永远超时
- 处理：`adb forward tcp:27042 tcp:27042`；另外工具自己起服务时没走 `su`，跑成 `shell` 用户，attach 一样被拒，要用 root 起好再让工具复用

### 8.10 `dumpsys account` 可能拿到打码账号名
- 现象：`Account {name=XXXXXXXXX`
- 原因：部分 ROM 会脱敏
- 处理：账号匹配用 Play 自己的账号态，别指望 dumpsys

---

## 9. 已知风险

- Play 的服务端策略随时可能变，本文所有行为都是**某一时刻的实测**
- 短时间多次换购容易触发风控复核（验证身份 / 内部错误），极端情况下权益被撤销并退款
- 上述流程只适用于自己的账号与合规支付方式

---

## 10. 更新记录

| 日期 | 变更 |
|---|---|
| 2026-12-03 | 首版：环境 / 账号 / 脚本 / Play 行为四层，单账号三步跑通 |
| 2026-12-07 | 新增第 10 节：两步法（锚点 + 整单 mode=5）的 10 条新坑——订单撤销只留 Pro、code 3 是卡、华为 HISEC 拦 frida、本地库 0 条、HeroSMS maxPrice、国家下拉、验证码框 id、真机端口 forward |
| 2026-12-04 | 新增 1.6~1.10（启动器不提权、端口探活、多端点带 `-s`、注入期异常、卡死恢复）、2.6 国家判据、2.7 串号、3.6~3.8（状态跑偏、漏记状态、offer 促销回退）、4.7 收银台操作、5.1~5.2（中间态、换号清库）；修订 2.3（`pm clear`）、4.4（第三步先关自动续费再拉收银台，并更正「取消过就不能改」的旧结论）、4.5（补 responseCode 7、改 code 6 的解释）、7（加取消续费与三次读数） |
